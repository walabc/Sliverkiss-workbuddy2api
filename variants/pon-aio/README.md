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

## 关于硬件卸载

PE 只对 **forward 路径**的 5 元组流生效。代理在本机终结后，被 TPROXY 拦下的连接变成
本机 socket，既不过 forward hook，PE 也不做 TLS/AEAD，所以：

- 走 mihomo 的连接（含它判定 DIRECT 的）：全程 CPU，PE 帮不上
- 只有 `cn4` 集合里的目的地址（以及保留地址/内网）会被 `return`，继续走 forward + PE

想让 PE 真正吃满，唯一办法是把代理放到另一台设备（光猫只做桥接/转发），或改用内核态
隧道（WireGuard/IPsec，部分 SoC 有 NSS/PPE 卸载与 crypto offload）。

## 容量

- mihomo 二进制与 geosite/mmdb 编进 squashfs；`/etc/mihomo` 只放配置与 providers
- 512MB 内存机型：规则集保持中小规模，常驻目标 < 150MB
