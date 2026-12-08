# znm2-firmware

ZN M2（Qualcomm IPQ6000，`qualcommax/ipq60xx`，`zn,m2`）的 LibWrt 25.12-nss 云编译仓库。

## 构建内容

- 源码：`LiBwrt/LibWrt` 分支 `25.12-nss`
- 目标：`qualcommax` / `ipq60xx` / `DEVICE_zn_m2`（无 WiFi）
- 科学上网：`luci-app-ssr-plus`（helloworld）+ `mihomo` 内核（Clash 订阅，支持 hysteria2 / vless-reality）
- 其他：`luci-app-lucky`、`luci-app-easytier`
- SOCKS5 服务端：`microsocks`，端口 1081，首启随机密码写 `/root/socks5.txt`
- 加速：内核 BBR + 全锥 NAT（`kmod-nft-fullcone`），不装 Turbo ACC
- IPv6：保留系统默认（PPPoE 双栈 + PD 下发）

## 触发

Actions → build-znm2 → Run workflow，或直接 push 到 `main`。

产物：Release `build-<n>` 下的 `*-sysupgrade.bin`、`*-factory.ubi`、`.manifest`、`build.config`。

## 刷机

```sh
scp *-sysupgrade.bin root@192.168.2.1:/tmp/
ssh root@192.168.2.1 'sysupgrade -n /tmp/*-sysupgrade.bin'
```

刷前请备份 `mtd0`–`mtd18`（含 `art` 校准分区）。
