# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：PRISM 桌面版 4.0

在工程根目录执行：
    python -m PyInstaller --clean --noconfirm PRISM_桌面版.spec
"""
import os
from PyInstaller.utils.hooks import collect_submodules


def _find_app_dir():
    """定位包含 刷课助手.py 的工程目录：优先当前目录，其次 spec 所在目录。"""
    cands = [os.getcwd()]
    try:
        cands.append(os.path.dirname(os.path.abspath(SPECPATH)))
    except NameError:
        pass
    cands.append(os.path.dirname(os.path.abspath(os.getcwd())))
    for cand in cands:
        if os.path.isfile(os.path.join(cand, '刷课助手.py')):
            return cand
    return os.getcwd()


APP_DIR = _find_app_dir()

hiddenimports = ['main']
for pkg in ('api', 'webview', 'flask', 'pyaes', 'openai', 'tenacity', 'httpx', 'loguru', 'tqdm', 'fontTools'):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

a = Analysis(
    [os.path.join(APP_DIR, '刷课助手.py')],
    pathex=[APP_DIR],
    binaries=[],
    datas=[
        (os.path.join(APP_DIR, 'page_multi.html'), '.'),
        (os.path.join(APP_DIR, 'icon.ico'), '.'),
        (os.path.join(APP_DIR, 'background.png'), '.'),
        (os.path.join(APP_DIR, 'avatar.jpg'), '.'),
        (os.path.join(APP_DIR, 'support-qr.png'), '.'),
        (os.path.join(APP_DIR, 'mapdata.js'), '.'),
        (os.path.join(APP_DIR, 'citypy.json'), '.'),
        (os.path.join(APP_DIR, 'fx_engine.js'), '.'),
        (os.path.join(APP_DIR, 'font'), 'font'),
        (os.path.join(APP_DIR, 'wall'), 'wall'),
        (os.path.join(APP_DIR, 'resource'), 'resource'),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'tkinter.test', 'test', 'unittest', 'ddddocr'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='PRISM',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=[os.path.join(APP_DIR, 'icon.ico')],
)