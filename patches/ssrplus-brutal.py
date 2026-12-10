#!/usr/bin/env python3
"""在 luci-app-ssr-plus 的 init 脚本里注入 hysteria2 Brutal 带宽注入逻辑（幂等）。

用法: python3 ssrplus-brutal.py [init脚本路径]
默认路径: openwrt/feeds/helloworld/luci-app-ssr-plus/root/etc/init.d/shadowsocksr
"""
import pathlib
import sys

BLOCK = (
    '\t# 注入 hysteria2 Brutal 带宽参数（/etc/ssrplus/brutal_up、brutal_down）\n'
    '\tif [ -f "$runtime_file" ]; then\n'
    '\t\tBRUTAL_UP="$(cat /etc/ssrplus/brutal_up 2>/dev/null)"\n'
    '\t\tBRUTAL_DOWN="$(cat /etc/ssrplus/brutal_down 2>/dev/null)"\n'
    '\t\tif [ -n "$BRUTAL_UP" ] && [ -n "$BRUTAL_DOWN" ]; then\n'
    '\t\t\tawk -v up="$BRUTAL_UP" -v down="$BRUTAL_DOWN" '
    "'/^- type: hysteria2$/{print; printf \"  up: %c%s%c\\n  down: %c%s%c\\n\", 34, up, 34, 34, down, 34; next} {print}' "
    '"$runtime_file" > "$runtime_file.brutal" 2>/dev/null && mv "$runtime_file.brutal" "$runtime_file"\n'
    '\t\tfi\n'
    '\tfi\n'
)

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
                    "openwrt/feeds/helloworld/luci-app-ssr-plus/root/etc/init.d/shadowsocksr")
text = path.read_text()

if "brutal_up" in text:
    print("already patched, skip")
    raise SystemExit(0)

lines = text.splitlines(keepends=True)
target = None
for i, line in enumerate(lines):
    if line.lstrip().startswith("merge_stats=") and "CLASH_YAML_HELPER" in line:
        target = i
        break

if target is None:
    print("anchor line not found", file=sys.stderr)
    raise SystemExit(1)

lines.insert(target + 1, BLOCK)
path.write_text("".join(lines))
print(f"patched after line {target + 1}")
