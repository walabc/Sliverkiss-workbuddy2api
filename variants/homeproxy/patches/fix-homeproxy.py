#!/usr/bin/env python3
"""homeproxy 加固补丁 v2（幂等）

修复根因：
1. start_service 里"先接管 dnsmasq 再启动 sing-box"的顺序问题。
   注意：procd 是在 init 脚本 *返回之后* 才真正 spawn 实例，所以在 start_service
   内部等待端口一定失败。v2 改为：投递一个后台 waiter，等 5333 就绪后再接管 DNS；
   核心起不来 → waiter 超时退出，dnsmasq 一个字节都不改。
2. ujail 白名单里没有 $HP_DIR/ruleset，本地规则集在 jail 内不可见。
3. generate_client.uc 的 rule-set 远程下载（download_detour=main-out）在本环境
   TLS 校验失败 → 改为读取镜像内置的本地 .srs。

用法: python3 fix-homeproxy.py <init 脚本> <generate_client.uc> [<homeproxy 根目录>]
"""
import os
import sys

WAITER = r'''#!/bin/sh
# 由 homeproxy 的 start_service 后台拉起：等 sing-box 的 DNS 端口就绪后再接管 dnsmasq。
# 核心起不来就什么都不做，保证局域网 DNS 始终可用。
dns_port="$(uci -q get homeproxy.infra.dns_port || echo 5333)"
for _i in $(seq 1 40); do
	if netstat -lnu 2>/dev/null | grep -q ":${dns_port} "; then
		/etc/init.d/homeproxy dns_hijack >/dev/null 2>&1
		exit 0
	fi
	sleep 1
done
logger -t homeproxy "sing-box DNS port ${dns_port} not ready in 40s; DNS hijack skipped"
exit 0
'''

DNS_FUNC = r'''
# [HP_BRUTAL_SAFE_DNS] 把 dnsmasq 指向 sing-box 的 DNS 端口（由后台 waiter 在端口就绪后调用）
apply_dns_hijack() {
	config_load "$CONF"

	local routing_mode ipv6_support dns_port
	config_get routing_mode "config" "routing_mode" "bypass_mainland_china"
	config_get_bool ipv6_support "config" "ipv6_support" "0"
	config_get dns_port "infra" "dns_port" "5333"

	mkdir -p "$DNSMASQ_DIR"
	echo -e "conf-dir=$DNSMASQ_DIR" > "$DNSMASQ_DIR/../dnsmasq-homeproxy.conf"
	case "$routing_mode" in
	"bypass_mainland_china"|"custom"|"global")
		cat <<-EOF >> "$DNSMASQ_DIR/redirect-dns.conf"
			no-poll
			no-resolv
			server=127.0.0.1#$dns_port
		EOF
		;;
	"gfwlist")
		local gfw_nftset_v6
		[ "$ipv6_support" -eq "0" ] || gfw_nftset_v6=",6#inet#fw4#homeproxy_gfw_list_v6"
		sed -r -e "s/(.*)/server=\/\1\/127.0.0.1#$dns_port\nnftset=\/\1\\/4#inet#fw4#homeproxy_gfw_list_v4$gfw_nftset_v6/g" \
			"$HP_DIR/resources/gfw_list.txt" > "$DNSMASQ_DIR/gfw_list.conf"
		;;
	"proxy_mainland_china")
		sed -r -e "s/(.*)/server=\/\1\/127.0.0.1#$dns_port/g" \
			"$HP_DIR/resources/china_list.txt" > "$DNSMASQ_DIR/china_list.conf"
		;;
	esac

	if [ "$routing_mode" != "custom" ] && [ -s "$HP_DIR/resources/proxy_list.txt" ]; then
		local wan_nftset_v6
		[ "$ipv6_support" -eq "0" ] || wan_nftset_v6=",6#inet#fw4#homeproxy_wan_proxy_addr_v6"
		sed -r -e '/^\s*$/d' -e "s/(.*)/server=\/\1\/127.0.0.1#$dns_port\nnftset=\/\1\\/4#inet#fw4#homeproxy_wan_proxy_addr_v4$wan_nftset_v6/g" \
			"$HP_DIR/resources/proxy_list.txt" > "$DNSMASQ_DIR/proxy_list.conf"
	fi

	/etc/init.d/dnsmasq restart >"/dev/null" 2>&1
	log "DNS hijack applied (port $dns_port)"
}

dns_hijack() {
	apply_dns_hijack
}
'''


def patch_init(path, hp_root):
    s = open(path).read()
    if 'HP_BRUTAL_SAFE_DNS' in s:
        print('init: already patched')
        return

    # 1) 摘出 DNS 接管块（mkdir DNSMASQ_DIR ... dnsmasq restart），换成后台 waiter
    start_marker = '\t\tmkdir -p "$DNSMASQ_DIR"\n'
    end_marker = '\t\t/etc/init.d/dnsmasq restart >"/dev/null" 2>&1\n'
    i = s.index(start_marker)
    j = s.index(end_marker, i) + len(end_marker)
    s = s[:i] + s[j:]

    close = '\t\tprocd_close_instance\n'
    k = s.index(close) + len(close)
    spawn = (
        '\n\t\t# [HP_BRUTAL_SAFE_DNS] procd 在 init 返回后才 spawn core，\n'
        '\t\t# 因此把 DNS 接管交给后台 waiter：端口就绪才动 dnsmasq，失败则不动。\n'
        '\t\t( setsid /bin/sh "$HP_DIR/scripts/dns_hijack_wait.sh" >/dev/null 2>&1 & )\n'
    )
    s = s[:k] + spawn + s[k:]

    # 2) jail 里能看到本地规则集
    certs = '\t\t\tprocd_add_jail_mount "$HP_DIR/certs/"\n'
    if certs in s:
        s = s.replace(certs, certs + '\t\t\tprocd_add_jail_mount "$HP_DIR/ruleset/"\n', 1)
    else:
        print('init: WARN jail mount anchor not found', file=sys.stderr)

    # 3) stop 时杀掉 waiter，避免停止后再被接管一次
    stop_head = 'stop_service() {\n'
    if stop_head in s:
        s = s.replace(
            stop_head,
            stop_head + '\tpkill -f "dns_hijack_wait.sh" 2>"/dev/null"\n',
            1,
        )

    # 4) 追加 apply_dns_hijack / dns_hijack 与 EXTRA_COMMANDS 注册
    s = s.rstrip('\n') + '\n' + DNS_FUNC + '\n'
    if 'EXTRA_COMMANDS' not in s:
        s = s.replace('USE_PROCD=1\n', 'USE_PROCD=1\nEXTRA_COMMANDS="dns_hijack"\nEXTRA_HELP="\tdns_hijack\tApply DNS hijack after sing-box is ready"\n', 1)

    open(path, 'w').write(s)
    print('init: patched v2 (background waiter + dns_hijack command)')

    waiter = os.path.join(hp_root, 'scripts', 'dns_hijack_wait.sh')
    os.makedirs(os.path.dirname(waiter), exist_ok=True)
    open(waiter, 'w').write(WAITER)
    os.chmod(waiter, 0o755)
    print('waiter: written', waiter)


def patch_generator(path):
    s = open(path).read()
    if "'/etc/homeproxy/ruleset/" in s:
        print('generator: already patched')
        return

    rules = [
        ('geoip-cn', 'https://fastly.jsdelivr.net/gh/1715173329/IPCIDR-CHINA@rule-set/cn.srs'),
        ('geosite-cn', 'https://fastly.jsdelivr.net/gh/1715173329/sing-geosite@rule-set-unstable/geosite-geolocation-cn.srs'),
        ('geosite-noncn', 'https://fastly.jsdelivr.net/gh/1715173329/sing-geosite@rule-set-unstable/geosite-geolocation-!cn.srs'),
    ]
    for tag, url in rules:
        block = (
            "\t\tpush(config.route.rule_set, {\n"
            "\t\t\ttype: 'remote',\n"
            f"\t\t\ttag: '{tag}',\n"
            "\t\t\tformat: 'binary',\n"
            f"\t\t\turl: '{url}',\n"
            "\t\t\tdownload_detour: 'main-out'\n"
            "\t\t});\n"
        )
        new = (
            "\t\tpush(config.route.rule_set, {\n"
            "\t\t\ttype: 'local',\n"
            f"\t\t\ttag: '{tag}',\n"
            "\t\t\tformat: 'binary',\n"
            f"\t\t\tpath: '/etc/homeproxy/ruleset/{tag}.srs'\n"
            "\t\t});\n"
        )
        if block not in s:
            print(f'generator: WARN block not found: {tag}', file=sys.stderr)
            continue
        s = s.replace(block, new, 1)

    open(path, 'w').write(s)
    print('generator: patched (local rule-sets)')



def patch_updater(path):
    """订阅更新脚本：解析 mport（端口跳跃）+ hy2 强制 insecure。

    机场的 hysteria2 常用端口跳跃（URI 里的 mport=50000-53000），但 homeproxy
    的解析器不认 mport，只连固定端口 → 连接超时；另外这类节点证书只有 CN 没有
    SAN，sing-box 校验必失败，而本插件又不支持证书 pinning（certificate_public_key_sha256），
    所以必须把 hy2 的 tls_insecure 置 1。
    """
    s = open(path).read()
    if 'HP_MPORT' in s:
        print('updater: already patched')
        return

    old = (
        "\t\t\t\thysteria_obfs_type: params.obfs,\n"
        "\t\t\t\thysteria_obfs_password: params['obfs-password'],\n"
        "\t\t\t\ttls: '1',\n"
        "\t\t\t\ttls_insecure: (params.insecure === '1') ? '1' : '0',\n"
        "\t\t\t\ttls_sni: params.sni\n"
    )
    new = (
        "\t\t\t\thysteria_obfs_type: params.obfs,\n"
        "\t\t\t\thysteria_obfs_password: params['obfs-password'],\n"
        "\t\t\t\t/* [HP_MPORT] 端口跳跃 mport=50000-53000 → sing-box server_ports 列表 */\n"
        "\t\t\t\thysteria_hopping_port: (params.mport && index(params.mport, '-'))\n"
        "\t\t\t\t\t? [replace(params.mport, '-', ':')] : null,\n"
        "\t\t\t\ttls: '1',\n"
        "\t\t\t\t/* [HP_INSECURE] hy2 证书无 SAN，插件不支持 pinning，只能跳过校验 */\n"
        "\t\t\t\ttls_insecure: '1',\n"
        "\t\t\t\ttls_sni: params.sni\n"
    )
    if old not in s:
        print('updater: WARN anchor not found', file=sys.stderr)
        return
    open(path, 'w').write(s.replace(old, new, 1))
    print('updater: patched (mport -> server_ports, hy2 insecure)')



def patch_fetch(path):
    """订阅抓取：给 wGET 加 --no-check-certificate。

    机场的订阅服务器常用 IP + 自签/域名证书，uclient-fetch 会直接报
    "Server hostname does not match SSL certificate" 导致整条订阅拉不下来。
    """
    s = open(path).read()
    if '--no-check-certificate' in s:
        print('fetch: already patched')
        return
    old = '-qO- --user-agent'
    if old not in s:
        print('fetch: WARN anchor not found', file=sys.stderr)
        return
    open(path, 'w').write(s.replace(old, '-qO- --no-check-certificate --user-agent', 1))
    print('fetch: patched (skip cert verify for subscriptions)')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    init_path, gen_path = sys.argv[1], sys.argv[2]
    # 第三参数是 homeproxy 配置目录（含 scripts/），默认从 init 路径推导
    hp_root = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.dirname(init_path)), 'etc', 'homeproxy')
    patch_init(init_path, hp_root)
    patch_generator(gen_path)
    patch_updater(os.path.join(hp_root, 'scripts', 'update_subscriptions.uc'))
    patch_fetch(os.path.join(hp_root, 'scripts', 'homeproxy.uc'))
