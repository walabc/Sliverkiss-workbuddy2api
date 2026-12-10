# pon-aio-singbox 变体

同一台光猫（Realtek RTL9617C / TYFZA1、PT1500-H01）上的 sing-box 版本，
与 `pon-aio`（mihomo）二选一，不要同时安装。

## 与 mihomo 版本的差异

| | mihomo 版 | sing-box 版 |
|---|---|---|
| 数据面 | nft TPROXY → 本机 socket | TUN + auto_route（system stack）→ 本机 socket |
| 国内直连是否走 PE | 否（被 tproxy 拦下） | **可以**：`route_exclude_address_set` 让排除段不进 tun，继续 forward |
| 订阅 | Clash YAML + providers | 无原生订阅，靠 homeproxy 转换，或手写 outbounds |
| 常驻内存 | 80–150 MB | 60–110 MB（srs 规则集） |
| 单流吞吐 | 300–450 Mbps | 350–500 Mbps（splice + system stack） |

## 关键点

`tun.route_exclude_address_set: ["cn4"]` 让 `cn4` 集合里的目的地址**不进 tun**，
留在主路由表走 `forward`，这部分才由 PE 硬件转发。集合由 init 脚本用
`/etc/sing-box/cn.cidr` 灌入。

注意两点：

1. 被排除的网段是**完全不代理**，不是"直连但可回退代理"——fake-ip 与 sing-box
   内部 `GEOSITE,cn` 规则对它们不起作用；
2. `route_exclude_address_set` 依赖 nftables 集合真实存在，所以 init 里必须先建
   `inet singbox` 表和 `cn4` 集合，再启动 sing-box。

## 版本

`config.json` 按 sing-box 1.11.x 语法写；1.12 起 DNS 段改为 `dns.servers[].type` 新格式，
升级内核时要同步改，否则起不来。
