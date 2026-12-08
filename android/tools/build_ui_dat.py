# 把明文的 ui_source.html 加密成 assets/ui/index.dat（gzip + XOR）
# 用法：python build_ui_dat.py <ui_source.html> <输出 index.dat>
import sys, gzip
src, dst = sys.argv[1], sys.argv[2]
html = open(src, encoding="utf-8").read()
raw = gzip.compress(html.encode("utf-8"), 9)
key = b"LUMEN-3.3" + b"-glass-ui-" + b"guard-2026"
buf = bytearray(raw)
for i in range(len(buf)):
    buf[i] ^= key[i % len(key)]
open(dst, "wb").write(bytes(buf))
print("ok:", len(buf), "bytes")
