# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\cookies.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import json
import os
from http.cookiejar import Cookie
from pathlib import Path
COOKIE_FILE = Path(os.environ.get('CHAOXING_DATA_DIR', '.')) / 'cookies.json'
def save_cookies(session):
    """保存 session 的 cookies 到文件"""
    cookies = []
    for c in session.cookies:
        cookies.append({'name': c.name, 'value': c.value, 'domain': c.domain, 'path': c.path})
    try:
        with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cookies, f)
    except Exception:
        return None
def use_cookies():
    """从文件读取 cookies 字典"""
    result = {}
    try:
        if COOKIE_FILE.is_file():
            with open(COOKIE_FILE, 'r', encoding='utf-8') as f:
                cookies = json.load(f)
            for c in cookies:
                result[c['name']] = c['value']
    except Exception:
        pass
    return result