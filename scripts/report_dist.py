"""打印 onedir 产物的体积构成，便于排查体积异常。"""
import os

ROOT = "pc/app/dist/PRISM"

if not os.path.isdir(ROOT):
    raise SystemExit("missing onedir output")

total = 0
rows = []
for name in os.listdir(ROOT):
    path = os.path.join(ROOT, name)
    if os.path.isdir(path):
        sub = sum(os.path.getsize(os.path.join(dp, f))
                  for dp, _dn, fn in os.walk(path) for f in fn)
    else:
        sub = os.path.getsize(path)
    total += sub
    rows.append((sub, name))

print("total %.1f MB" % (total / 1048576))
for size, name in sorted(rows, reverse=True)[:15]:
    print("%8.1fMB %s" % (size / 1048576, name))

font_dir = os.path.join("pc/app/dist/PRISM", "_internal", "font")
if os.path.isdir(font_dir):
    for f in sorted(os.listdir(font_dir)):
        p = os.path.join(font_dir, f)
        if os.path.isfile(p):
            print("font %8.2fMB %s" % (os.path.getsize(p) / 1048576, f))