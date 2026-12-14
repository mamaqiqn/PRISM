"""打包 PC 端与 Android 端源码压缩包。"""
import os
import zipfile

OUT_DIR = "out"
os.makedirs(OUT_DIR, exist_ok=True)

SKIP_DIRS = {"build", "dist", "__pycache__", ".gradle", ".idea"}
SKIP_EXT = (".pyc", ".log")


def add_tree(zf, root, arc_prefix):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(SKIP_EXT) or name == "payload.zip":
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            zf.write(full, os.path.join(arc_prefix, rel))


pc_zip = os.path.join(OUT_DIR, "PRISM_pc_source.zip")
with zipfile.ZipFile(pc_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    add_tree(zf, "pc/app", "pc/app")
    add_tree(zf, "pc/installer", "pc/installer")
print("pc zip", os.path.getsize(pc_zip))

android_zip = os.path.join(OUT_DIR, "PRISM_android_source.zip")
with zipfile.ZipFile(android_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    add_tree(zf, "android", "android")
print("android zip", os.path.getsize(android_zip))