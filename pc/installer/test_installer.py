# -*- coding: utf-8 -*-
"""安装包全流程验证：安装 → 校验文件/注册表/快捷方式 → 启动冒烟 → 卸载 → 复查清理。

运行：python test_installer.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import winreg

HERE = os.path.dirname(os.path.abspath(__file__))
SETUP = os.path.join(HERE, 'dist', 'PRISM_Setup_v6.exe')
LOCAL = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
APP_DIR = os.path.join(LOCAL, 'Programs', 'PRISM')
UNINST_KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\PRISM'
DESK = os.path.join(os.path.expanduser('~'), 'Desktop', 'PRISM.lnk')
SM = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'),
                  'Microsoft', 'Windows', 'Start Menu', 'Programs', 'PRISM.lnk')
CREATE_NO_WINDOW = 0x08000000


def kill():
    subprocess.run(['taskkill', '/f', '/im', 'PRISM.exe'], capture_output=True, creationflags=CREATE_NO_WINDOW)
    time.sleep(1)


def cleanup_previous():
    kill()
    shutil.rmtree(APP_DIR, ignore_errors=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except OSError:
        pass
    for p in (DESK, SM):
        try:
            os.remove(p)
        except OSError:
            pass


def reg_values():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY) as k:
            return {n: winreg.QueryValueEx(k, n)[0] for n in
                    ('DisplayName', 'DisplayVersion', 'InstallLocation', 'UninstallString')}
    except OSError:
        return {}


def http(url, timeout=20):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, len(r.read())
    except Exception as e:
        return 0, str(e)[:80]


out = {}
cleanup_previous()

r = subprocess.run([SETUP, '/S'], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=600)
out['install_exit'] = r.returncode
time.sleep(2)
files = sum(len(f) for _, _, f in os.walk(APP_DIR))
out['files'] = files
out['exe'] = os.path.isfile(os.path.join(APP_DIR, 'PRISM.exe'))
out['uninst_bat'] = os.path.isfile(os.path.join(APP_DIR, 'uninstall.bat'))
out['desk_lnk'] = os.path.isfile(DESK)
out['start_lnk'] = os.path.isfile(SM)
out['registry'] = reg_values()

kill()
proc = subprocess.Popen([os.path.join(APP_DIR, 'PRISM.exe')], cwd=APP_DIR,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(20)
out['page'] = http('http://127.0.0.1:8899/')
out['weather'] = http('http://127.0.0.1:8899/api/weather')

req = urllib.request.Request('http://127.0.0.1:8899/api/uninstall', data=b'{}',
                             headers={'Content-Type': 'application/json'}, method='POST')
try:
    out['uninstall_api'] = json.loads(urllib.request.urlopen(req, timeout=25).read().decode('utf-8'))
except Exception as e:
    out['uninstall_api'] = str(e)[:120]
time.sleep(10)
out['after_uninstall_dir'] = os.path.isdir(APP_DIR)
out['after_uninstall_files'] = sum(len(f) for _, _, f in os.walk(APP_DIR)) if os.path.isdir(APP_DIR) else 0
out['after_uninstall_reg'] = bool(reg_values())
out['after_uninstall_desk'] = os.path.isfile(DESK)
out['after_uninstall_sm'] = os.path.isfile(SM)

print(json.dumps(out, ensure_ascii=False, indent=1))