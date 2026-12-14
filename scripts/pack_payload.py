"""把 onedir 产物打成安装器需要的 payload.zip。"""
import os
import zipfile

SRC = os.path.abspath(os.path.join("pc", "app", "dist", "PRISM"))
OUT = os.path.join("pc", "installer", "payload.zip")

if not os.path.isdir(SRC):
    raise SystemExit("missing onedir output: " + SRC)

count = 0
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for dirpath, _dirnames, filenames in os.walk(SRC):
        for name in filenames:
            full = os.path.join(dirpath, name)
            zf.write(full, os.path.relpath(full, SRC))
            count += 1

print("payload.zip files=%d bytes=%d" % (count, os.path.getsize(OUT)))