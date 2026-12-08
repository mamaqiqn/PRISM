# -*- coding: utf-8 -*-
"""原生界面与 Python 后端之间的桥：复用 Flask 的接口实现，全部返回 JSON 字符串。"""
import json
import os
import threading

_mod = None


def _j(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"ok": False, "error": "序列化失败"})


def _resp(view, *args, body=None, path="/"):
    """在 Flask 请求上下文里直接调用接口函数，避免走 HTTP。"""
    try:
        with _mod.app.test_request_context(path, method="POST" if body is not None else "GET", json=body):
            r = view(*args)
            if hasattr(r, "get_data"):
                return r.get_data(as_text=True)
            return _j(r)
    except Exception as e:
        return _j({"ok": False, "error": str(e)[:300]})


def _loads(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return None
    return v


def init(data_dir):
    global _mod
    os.environ["CHAOXING_DATA_DIR"] = data_dir
    import app_main
    _mod = app_main
    try:
        import importlib
        for _m in ("httpx", "requests", "urllib3", "loguru", "bs4", "fontTools", "tenacity", "openai", "api.answer"):
            try:
                importlib.import_module(_m)
                print("[probe]", _m, "ok")
            except Exception as _e:
                import traceback as _tb
                print("[probe]", _m, "FAIL", repr(_e))
                print("[probe-tb]", _tb.format_exc()[-800:])
    except Exception:
        pass
    app_main.load_meta()
    threading.Thread(target=app_main.merge_shared_cache, daemon=True).start()
    threading.Thread(target=app_main.auto_import_tiku, daemon=True).start()
    threading.Thread(target=app_main._sched_worker, daemon=True).start()
    threading.Thread(target=app_main._watchdog, daemon=True).start()
    return _j({"ok": True, "dir": data_dir})


def state():
    return _resp(_mod.api_state)


def global_get():
    return _j(_mod.global_view())


def global_save(payload):
    return _j(_mod.apply_global_settings(_loads(payload) or {}))


def add_account(username, password, label=""):
    return _resp(_mod.api_accounts, body={"username": username, "password": password, "label": label})


def delete_account(uid):
    return _resp(_mod.api_delete_account, uid)


def load_courses(uid, password=""):
    return _resp(_mod.api_account_load, uid, body={"password": password or ""})


def chapters(uid, password="", courses=None):
    return _resp(_mod.api_account_chapters, uid,
                 body={"password": password or "", "courses": _loads(courses)})


def chapter_select(uid, mapping):
    return _resp(_mod.api_account_chapter_select, uid,
                 body={"chapter_map": _loads(mapping) or {}})


def start(uid, password="", courses=None, chapter_map=None):
    body = {"password": password or "", "courses": _loads(courses)}
    cm = _loads(chapter_map)
    if isinstance(cm, dict):
        body["chapter_map"] = cm
    return _resp(_mod.api_account_start, uid, body=body)


def stop(uid):
    return _resp(_mod.api_account_stop, uid)


def start_all():
    return _resp(_mod.api_start_all, body={})


def stop_all():
    return _resp(_mod.api_stop_all, body={})


def hw_state(uid):
    return _resp(_mod.api_homework_state, uid)


def hw_scan(uid, password=""):
    return _resp(_mod.api_homework_scan, uid, body={"password": password or ""})


def hw_start(uid, ids=None):
    return _resp(_mod.api_homework_start, uid, body={"ids": _loads(ids)})


def hw_stop(uid):
    return _resp(_mod.api_homework_stop, uid)


def merge_cache():
    try:
        _mod.merge_shared_cache()
        return _j({"ok": True})
    except Exception as e:
        return _j({"ok": False, "error": str(e)[:300]})


def log_tail(lines=200):
    p = os.path.join(os.environ.get("CHAOXING_DATA_DIR", "."), "gui", "chaoxing.log")
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            data = f.readlines()[-int(lines):]
        return _j({"ok": True, "text": "".join(data)})
    except Exception as e:
        return _j({"ok": False, "error": str(e)})

def weather(city=""):
    from urllib.parse import quote
    return _resp(_mod.api_weather, path="/api/weather?city=" + quote(city or ""))


def gate_get():
    return _resp(_mod.api_gate)


def gate_unlock():
    return _resp(_mod.api_gate, body={"unlocked": True})

