# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

APP_DIR = r"C:\Users\Administrator\.qianfan\workspace\sessions\ad266735c84b43e29e3cc71485be13af\2026-11-25\new-chat\work\app_web"

hiddenimports = ['main']
hiddenimports += collect_submodules('api')
hiddenimports += collect_submodules('webview')
hiddenimports += collect_submodules('flask')

a = Analysis(
    [os.path.join(APP_DIR, '刷课助手.py')],
    pathex=[APP_DIR],
    binaries=[],
    datas=[(os.path.join(APP_DIR, 'page_multi.html'), '.'),
           (os.path.join(APP_DIR, 'icon.ico'), '.'),
           (os.path.join(APP_DIR, 'background.png'), '.'),
           (os.path.join(APP_DIR, 'avatar.jpg'), '.'),
           (os.path.join(APP_DIR, 'resource'), 'resource')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'tkinter.test', 'test', 'unittest'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name='超星刷课助手_多账号',
          debug=False, strip=False, upx=True, console=False,
          icon=[os.path.join(APP_DIR, 'icon.ico')])
