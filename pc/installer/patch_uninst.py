# -*- coding: utf-8 -*-
"""把 installer.py 的卸载逻辑改成可靠版本（bat 切到 TEMP 再删目录 + Python 原生卸载）。"""
import re

P = 'installer.py'
s = open(P, encoding='utf-8').read()

new_bat = '''UNINST_BAT = """@echo off
chcp 936 >nul
cd /d "%TEMP%"
echo 正在卸载 PRISM ...
taskkill /f /im PRISM.exe >nul 2>&1
reg delete "HKCU\\\\Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\PRISM" /f >nul 2>&1
del "%USERPROFILE%\\\\Desktop\\\\PRISM.lnk" >nul 2>&1
del "%APPDATA%\\\\Microsoft\\\\Windows\\\\Start Menu\\\\Programs\\\\PRISM.lnk" >nul 2>&1
echo 快捷方式与卸载项已移除，正在删除程序文件 ...
start "" cmd /c "timeout /t 2 >nul & rmdir /s /q "{APP_DIR}""
exit /b 0
"""'''

m = re.search(r'UNINST_BAT = """.*?"""', s, re.S)
assert m, 'UNINST_BAT 未找到'
s = s[:m.start()] + new_bat + s[m.end():]

new_un = '''def uninstall(quiet=True):
    """删除快捷方式、卸载注册表项并移除程序目录（用户数据保留）"""
    target = default_dir()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY) as k:
            target = winreg.QueryValueEx(k, "InstallLocation")[0] or target
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except OSError:
        pass
    for lnk in (desktop_lnk(), startmenu_lnk()):
        try:
            os.remove(lnk)
        except OSError:
            pass
    bat = os.path.join(target, "uninstall.bat")
    if os.path.isfile(bat):
        subprocess.Popen(["cmd", "/c", bat], creationflags=CREATE_NO_WINDOW)
    else:
        subprocess.Popen(["cmd", "/c", 'timeout /t 2 >nul & rmdir /s /q "%s"' % target],
                         creationflags=CREATE_NO_WINDOW)
    return target


'''

m = re.search(r'def uninstall\(quiet=True\):.*?(?=def run_gui\(opt\):)', s, re.S)
assert m, 'uninstall 未找到'
s = s[:m.start()] + new_un + s[m.end():]

s = s.replace('    with open(bat, "w", encoding="gbk", errors="ignore") as f:\n        f.write(UNINST_BAT)',
              '    with open(bat, "w", encoding="gbk", errors="ignore") as f:\n        f.write(UNINST_BAT.replace("{APP_DIR}", target))', 1)

open(P, 'w', encoding='utf-8').write(s)
print('patched:', 'cd /d "%TEMP%"' in s, '| APP_DIR 占位:', s.count('{APP_DIR}'),
      '| 原生卸载:', 'winreg.DeleteKey' in s)