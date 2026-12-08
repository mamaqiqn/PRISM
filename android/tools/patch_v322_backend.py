# -*- coding: utf-8 -*-
"""v3.22 后端：放开跨账号互斥，每账号只刷一门、多账号可并行。"""
import io, sys

APP = "C:/Users/Administrator/.qianfan/workspace/sessions/ef668dc233594b8280a691ca21637b4d/2026-12-03/new-chat-1/src/android/app/src/main/python/app_main.py"
src = io.open(APP, encoding="utf-8").read()
if "v3.22" in src:
    print("ALREADY")
    sys.exit(0)

# 1) start_account：去掉跨账号拒绝，保留同账号互斥（在 _start_account_locked 内）
old = '''def start_account(s, password, course_ids, overrides, chapter_map=None):
    """v3.21：全局同一时间只允许一门课程在刷；多选时只取第一门。"""
    ids = [str(x) for x in (course_ids or []) if str(x).strip()][:1]
    if not ids:
        raise RuntimeError("请先选择要刷的课程")
    with RUN_LOCK:
        for other in list(ACCOUNTS.values()):
            if other is s:
                continue
            op = getattr(other, "proc", None)
            if other.running and op is not None and op.poll() is None:
                raise RuntimeError("已有课程在刷，请先停止当前课程")
        return _start_account_locked(s, password, ids, overrides, chapter_map)'''
assert src.count(old) == 1, "wrapper"

new = '''def start_account(s, password, course_ids, overrides, chapter_map=None):
    """v3.22：每个账号同一时间只刷一门；不同账号可同时各刷一门。"""
    ids = [str(x) for x in (course_ids or []) if str(x).strip()][:1]
    if not ids:
        raise RuntimeError("请先选择要刷的课程")
    with RUN_LOCK:
        return _start_account_locked(s, password, ids, overrides, chapter_map)'''
src = src.replace(old, new, 1)

# 2) api_start_all：所有账号各起一门
old = '''@app.route("/api/start_all", methods=["POST"])
def api_start_all():
    """v3.21：全局单课程，只启动第一门可刷课程。"""
    for s in list(ACCOUNTS.values()):
        with s.lock:
            if s.running:
                return jsonify(results=[{"uid": s.uid, "ok": True, "skip": True}])
            ids = list(s.selected) or [str(c.get("id")) for c in (s.courses or []) if str(c.get("id") or "").strip()]
            p = read_saved_password(s)
        if not ids or not p:
            continue
        try:
            start_account(s, p, ids[:1], {})
            return jsonify(results=[{"uid": s.uid, "ok": True}])
        except Exception as e:
            return jsonify(results=[{"uid": s.uid, "ok": False, "error": str(e)}])
    return jsonify(results=[], error="没有可启动的课程，请先加载课程")'''
assert src.count(old) == 1, "start_all"

new = '''@app.route("/api/start_all", methods=["POST"])
def api_start_all():
    """v3.22：每个账号各启动一门（可多账号并行）。"""
    results = []
    for s in list(ACCOUNTS.values()):
        with s.lock:
            if s.running:
                results.append({"uid": s.uid, "ok": True, "skip": True})
                continue
            ids = list(s.selected) or [str(c.get("id")) for c in (s.courses or []) if str(c.get("id") or "").strip()]
            p = read_saved_password(s)
        if not ids or not p:
            results.append({"uid": s.uid, "ok": False, "error": "未加载课程或缺少密码"})
            continue
        try:
            start_account(s, p, ids[:1], {})
            results.append({"uid": s.uid, "ok": True})
        except Exception as e:
            results.append({"uid": s.uid, "ok": False, "error": str(e)})
    if not results:
        return jsonify(results=[], error="没有可启动的账号，请先加载课程")
    return jsonify(results=results)'''
src = src.replace(old, new, 1)

io.open(APP, "w", encoding="utf-8", newline="\n").write(src)
chk = io.open(APP, encoding="utf-8").read()
assert "已有课程在刷" not in chk
assert "可多账号并行" in chk
print("BACKEND v3.22 OK")