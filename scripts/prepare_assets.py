"""准备构建所需的字体与可选资源。

优先使用 adobe-fonts 官方 release 包中的原版思源黑体 OTF（转 woff2），
失败时回退到 CDN 的 Noto Sans SC 子集，保证构建不会因字体缺失而中断。
"""
import os
import shutil
import subprocess
import tempfile
import zipfile

APP = "pc/app"
FONT = os.path.join(APP, "font")
RES = os.path.join(APP, "resource")
os.makedirs(FONT, exist_ok=True)
os.makedirs(RES, exist_ok=True)

ZIP_URLS = [
    "https://github.com/adobe-fonts/source-han-sans/releases/download/2.004R/SourceHanSansCN.zip",
    "https://github.com/adobe-fonts/source-han-sans/releases/download/2.005R/SourceHanSansCN.zip",
]
CDN = ("https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-sc@5.0.18/files/"
       "noto-sans-sc-chinese-simplified-400-normal.woff2")
WANTED = ("SourceHanSansCN-Regular.otf", "SourceHanSansCN-Medium.otf")


def size(path):
    return os.path.getsize(path) if os.path.exists(path) else 0


def download(url, dst, min_size=1_000_000, timeout="900"):
    if size(dst) >= min_size:
        return True
    subprocess.run(["curl", "-fL", "--retry", "3", "-m", timeout, "-o", dst, url],
                   check=False, capture_output=True)
    ok = size(dst) >= min_size
    print(("ok   " if ok else "fail ") + url + " -> " + dst + " " + str(size(dst)))
    return ok


def extract_otf(zip_path, target_dir):
    found = []
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for info in zf.infolist():
                base = os.path.basename(info.filename)
                if base in WANTED:
                    tmp_dir = tempfile.mkdtemp()
                    zf.extract(info, tmp_dir)
                    src = os.path.join(tmp_dir, info.filename)
                    dst = os.path.join(target_dir, base)
                    shutil.copyfile(src, dst)
                    found.append((base, size(dst)))
                    print("extracted", base, size(dst))
    except Exception as exc:  # noqa: BLE001
        print("extract failed", zip_path, exc)
    return found


def to_woff2(otf, woff2):
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(otf)
        f.flavor = "woff2"
        f.save(woff2)
        print("converted", woff2, size(woff2))
        return size(woff2) > 1_000_000
    except Exception as exc:  # noqa: BLE001
        print("convert failed", otf, exc)
        return False


missing = []
for name in WANTED:
    otf = os.path.join(FONT, name)
    woff2 = os.path.join(FONT, name.replace(".otf", ".woff2"))
    if size(woff2) >= 5_000_000:
        print("original font present", woff2, size(woff2))
        continue
    if size(otf) < 5_000_000:
        missing.append(name)

if missing:
    zip_path = os.path.join(tempfile.gettempdir(), "SourceHanSansCN.zip")
    for url in ZIP_URLS:
        if not download(url, zip_path, 10_000_000):
            continue
        if extract_otf(zip_path, FONT):
            break

for name in WANTED:
    otf = os.path.join(FONT, name)
    woff2 = os.path.join(FONT, name.replace(".otf", ".woff2"))
    if size(woff2) >= 5_000_000:
        continue
    if size(otf) >= 5_000_000:
        if to_woff2(otf, woff2):
            continue
    print("fallback cdn subset for", name)
    download(CDN, woff2, 500_000)

bg = os.path.join(APP, "background.png")
if size(bg) < 10_000:
    try:
        from PIL import Image
        Image.open(os.path.join(APP, "wall", "aurora.jpg")).convert("RGB") \
            .resize((1920, 1080)).save(bg)
        print("generated placeholder background", size(bg))
    except Exception as exc:  # noqa: BLE001
        print("background fallback failed", exc)

table = os.path.join(RES, "font_map_table.json")
if size(table) < 10:
    with open(table, "w", encoding="utf-8") as fh:
        fh.write("{}")
    print("placeholder font_map_table written")

print("--- final assets ---")
for folder in (FONT, RES):
    for f in sorted(os.listdir(folder)):
        p = os.path.join(folder, f)
        if os.path.isfile(p):
            print("%8.2fMB %s" % (size(p) / 1048576, p))
print("%8.2fMB %s" % (size(bg) / 1048576, bg))