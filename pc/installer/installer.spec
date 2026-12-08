# -*- mode: python ; coding: utf-8 -*-
import os

try:
    HERE = os.path.abspath(SPECPATH)
    if os.path.isfile(HERE):
        HERE = os.path.dirname(HERE)
except NameError:
    HERE = os.path.abspath(os.getcwd())
HERE = HERE if os.path.isfile(os.path.join(HERE, 'installer.py')) else os.path.abspath(os.getcwd())
ICON = os.path.join(HERE, '..', 'app', 'icon.ico')

a = Analysis(
    [os.path.join(HERE, 'installer.py')],
    pathex=[HERE],
    binaries=[],
    datas=[(os.path.join(HERE, 'payload.zip'), '.')],
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['unittest', 'test', 'pydoc'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='PRISM_Setup_v6',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=[ICON] if os.path.isfile(ICON) else None,
)
