#!/usr/bin/env python3
"""homeproxy 加固补丁（幂等）

修复三处根因：
1. start_service 先接管 dnsmasq（LAN DNS → 127.0.0.1:5333）再启动 sing-box，
   核心起不来就会打断全 LAN 的 DNS。改为：先起核心 → 等 DNS 端口监听 → 才接管 dnsmasq。
2. ujail 白名单里没有 $HP_DIR/ruleset，本地规则集在 jail 内不可见。
3. generate_client.uc 的 rule-set 走远程下载且 download_detour=main-out，
   本环境下 TLS 校验失败 → 改为读取镜像内置的本地 .srs。

用法: python3 fix-homeproxy.py <init 脚本> <generate_client.uc>
"""
import re
import sys


def patch_init(path):
    s = open(path).read()
    if 'HP_BRUTAL_SAFE_DNS' in s:
        print('init: already patched')
        return

    # --- 1. 定位并摘出 DNS 接管块（mkdir DNSMASQ_DIR ... dnsmasq restart）---
    start_marker = '\t\tmkdir -p "$DNSMASQ_DIR"\n'
    end_marker = '\t\t/etc/init.d/dnsmasq restart >"/dev/null" 2>&1\n'
    i = s.index(start_marker)
    j = s.index(end_marker, i) + len(end_marker)
    dns_block = s[i:j]
    s = s[:i] + s[j:]

    # 去掉块内的 dnsmasq restart，稍后单独加在等待之后
    dns_block_body = dns_block.replace(end_marker, '')

    # --- 2. 在 procd_close_instance 之后插入「等待端口 → 接管 DNS」---
    close = '\t\tprocd_close_instance\n'
    k = s.index(close) + len(close)
    guard = (
        '\n\t\t# [HP_BRUTAL_SAFE_DNS] 只有 sing-box 的 DNS 端口就绪后才接管 dnsmasq，\n'
        '\t\t# 核心起不来时保持系统默认 DNS，避免整网断网。\n'
        '\t\tlocal dns_ready=0\n'
        '\t\tfor _hp_i in $(seq 1 20); do\n'
        '\t\t\tif netstat -lnu 2>/dev/null | grep -q ":${dns_port} "; then dns_ready=1; break; fi\n'
        '\t\t\tsleep 1\n'
        '\t\tdone\n'
        '\t\tif [ "$dns_ready" != "1" ]; then\n'
        '\t\t\tlog "sing-box DNS port ${dns_port} not listening after 20s; skip DNS hijack"\n'
        '\t\t\treturn 1\n'
        '\t\tfi\n'
    ) + dns_block_body + end_marker
    s = s[:k] + guard + s[k:]

    # --- 3. jail 内可见本地规则集 ---
    certs = '\t\t\tprocd_add_jail_mount "$HP_DIR/certs/"\n'
    if certs in s:
        s = s.replace(
            certs,
            certs + '\t\t\tprocd_add_jail_mount "$HP_DIR/ruleset/"\n',
            1,
        )
    else:
        print('init: WARN jail mount anchor not found', file=sys.stderr)

    open(path, 'w').write(s)
    print('init: patched (deferred DNS hijack + ruleset jail mount)')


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


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    patch_init(sys.argv[1])
    patch_generator(sys.argv[2])
