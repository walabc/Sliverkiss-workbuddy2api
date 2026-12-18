# pon-aio-hp 变体（PT1500-H10 / RTL9617C + homeproxy 修复版）

## 组成

- 主树：`crysister/rtl9617c-immortalwrt`（ImmortalWrt，Linux 6.18.64，已内置 rtl9617c feed）
- 设备：`youhua_pt1500_h10_2p5g`（1×2.5G + 3×GE，无 WiFi，FXS 不启用）
- 代理：`luci-app-homeproxy` + `sing-box`，对它施加 `patches/homeproxy/001-walabc-homeproxy-fixes.patch`
- 协处理器：`rtl9617c-pe-offload` + `luci-app-rtl9617c-pe`（替代高通 NSS）
- 其余：easytier、lucky、fullcone、BBR、IPv6

## homeproxy 来源

homeproxy 使用独立维护项目 **`walabc/homeproxy-w`**（默认分支 `main`，已与上游
`immortalwrt/homeproxy` 断开）。

构建工作流 `Install homeproxy-w (walabc/homeproxy-w @ main)` 会 clone
`walabc/homeproxy-w@main` 并直接替换 `feeds/luci/applications/luci-app-homeproxy`
（不再使用 `patches/homeproxy/001-*.patch`），并断言：

- `dns_hijack_wait.sh` / 延迟 DNS 劫持（`/etc/init.d/homeproxy`）
- `hysteria_hopping_port`（`update_subscriptions.uc`）
- `wGET(url, ua, insecure)`（`homeproxy.uc`）
- `function ruleset_spec` 已提到顶层（`generate_client.uc`）
- sing-box 1.14 DNS 迁移：`match_response` 与 `action: 'evaluate'` 存在
- 本地 ruleset `geosite-cn.srs` 存在

包含的维护修复：延迟 DNS 劫持、hy2 mport、订阅拉取 allow_insecure、hy2 跳过证书校验、
本地 ruleset 优先并在 jail 挂载、ruleset_spec 顶层化、sing-box 1.14 DNS 规则迁移
（`evaluate` + `match_response`）。

## sing-box 核心

构建工作流固定 **sing-box v1.14.9**：更新 feeds 后把
`feeds/packages/net/sing-box/Makefile` 的 `PKG_VERSION` / `PKG_HASH` 改成 1.14.9
（codeload tarball sha256 `0ab5b568826632ee4e38354b269bf30d6737ac20639c48da03d4bc8c191beef3`）。
feed 的 golang1.27 满足 1.14.9 的 go 1.26.0 要求；`100-use-system-libcronet.patch` 可打。
构建后断言 manifest 为 `sing-box - 1.14.9-r*` 且 `dl/sing-box-1.14.9.tar.gz` 已下载。

## 文件

| 路径 | 作用 |
|---|---|
| `packages.append` | target 与软件包选择 |
| `files/etc/homeproxy/ruleset/*.srs` | 本地规则集（homeproxy 修复版读本地 srs） |
| `files/etc/sysctl.d/13-default-qdisc.conf` | BBR 配套 `fq` |
| `files/etc/uci-defaults/99-pon-aio-hp` | 主机名/时区/qdisc 首启设置 |

## 默认网络与 IPTV（当前版本）

- `lan1 lan2 lan3` 在 `br-lan`（普通上网 + WiFi 接入）
- `lan4` 为 IPTV 专用口，与 `pon0.3300`、`pon0.4075` 一起桥接到 `br-iptv`（dedicated / L2 HW）
- `pon.iptv.mode=dedicated`，`upstream_pcp=5`，两个 VLAN 的 `egress_qos_mapping` 均为 `0:5…7:5`
- `br-iptv` 关闭 IGMP snooping；`pon0.3300` isolate + multicast_router=2；`pon0.4075` isolate + learning=0 + unicast/broadcast flood=0 + multicast_router=0
- `udpxy`、`luci-app-udpxy`、`luci-i18n-udpxy-zh-cn` 已安装；因为当前为 L2 专用口模式，udpxy 默认 `disabled=1`，可在 LuCI 手动启用（切回 L3 时用）
- Lucky、EasyTier 默认停用（`enabled=0`），保留安装与配置
- homeproxy IPv6 支持等用户配置由用户自行在 LuCI 设置，固件默认不写入
