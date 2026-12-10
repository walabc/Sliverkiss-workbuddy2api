# pon-aio 变体

给"PON + PPPoE + 透明代理"单机光猫（Realtek RTL9617C / TYFZA1、PT1500-H01 等）用的文件集，
与主仓 `qualcommax/ipq60xx` 的 znm2 构建彼此独立，不要把两套 profile 混在同一个 workflow 里。

## 内容

| 路径 | 作用 |
|---|---|
| `packages.append` | 单机代理所需的 CONFIG 片段（mihomo / nft-tproxy / fullcone / dnsmasq-full） |
| `files/etc/uci-defaults/99-pon-aio-defaults` | 首启：LAN 192.168.2.1、wan=pppoe over pon0、DNS 指向 mihomo |
| `files/etc/mihomo/config.yaml` | mihomo 主配置（TPROXY + fake-ip，订阅用 proxy-providers） |
| `files/etc/mihomo/tproxy.nft` | nftables 透明代理表（inet mihomo） |
| `files/etc/init.d/mihomo-aio` | procd 拉起 mihomo，就绪后加载 nft 与策略路由，停止时清理 |

## 使用前必改

- `uci-defaults`：`PPPOE_USER` / `PPPOE_PASS` / `IPTV_VLAN`
- `config.yaml`：`SUB_URL`；节点协议优先 `chacha20-ietf-poly1305`
- 光口认证（LOID / SN / 密码 / 光校准）走固件的 PON/ONU 菜单，不在本变体里

## 容量

- mihomo 二进制与 geosite/mmdb 编进 squashfs；`/etc/mihomo` 只放配置与 providers
- 512MB 内存机型：规则集保持中小规模，常驻目标 < 150MB
