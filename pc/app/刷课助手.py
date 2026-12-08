# -*- coding: utf-8 -*-
"""
超星学习通 · 刷课助手（多账号版）
单窗口统一管理多个账号：每账号独立选课、独立进度、独立开始/停止；
全局设置（DeepSeek Key、倍速、并发、只刷测验、自动核查）默认全局，单个账号可覆盖。
"""
import os
import sys
import re
import json
import uuid
import base64
import socket
import subprocess
import threading
import configparser
import time

# ---------------- 路径 ----------------
BASE = os.path.dirname(os.path.abspath(__file__))


def resource_path(rel):
    root = getattr(sys, "_MEIPASS", BASE)
    return os.path.join(root, rel)


APP_DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "chaoxing")
os.makedirs(APP_DATA, exist_ok=True)

# ---------------- worker 子进程模式 ----------------
if "--worker" in sys.argv:
    sys.argv = [a for a in sys.argv if a != "--worker"]
    import main as _worker
    _code = 0
    try:
        _code = _worker.main()
    except SystemExit as _e:
        _code = _e.code if isinstance(_e.code, int) else (0 if _e.code is None else 1)
    except BaseException:
        import traceback as _tb
        _tb.print_exc()
        _code = 1
    finally:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except BaseException:
            pass
        os._exit(_code or 0)

# ---------------- 网页版自动登录子进程 ----------------
if "--autologin" in sys.argv:
    from api.autologin import main as _autologin_main
    sys.exit(_autologin_main(sys.argv[1:]))

# ---------------- 主进程（GUI）隐藏数据目录 ----------------
# 主进程自身的日志/cookies 统一写到 AppData，绝不落到工作目录（桌面/exe 同级）
GUI_DATA = os.path.join(APP_DATA, "gui")
os.makedirs(GUI_DATA, exist_ok=True)
os.environ.setdefault("CHAOXING_DATA_DIR", GUI_DATA)

# ---------------- Flask ----------------
from flask import Flask, Response, request, jsonify, send_file

app = Flask(__name__)


def _read_page():
    with open(resource_path("page_multi.html"), "r", encoding="utf-8") as f:
        return f.read()


PAGE = _read_page()

# ===================== 多账号后端 =====================

# ---------------- 网页版自动登录（学习通） ----------------
WEB_OPENED = set()


def spawn_web_login(s, password=""):
    """点击刷课后拉起学习通网页版并自动填账号密码登录（每个账号每轮一次）"""
    if s is None or s.uid in WEB_OPENED:
        return
    pw = (password or "").strip() or read_saved_password(s)
    if not pw:
        return
    WEB_OPENED.add(s.uid)
    try:
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--autologin", s.username, pw]
        else:
            cmd = [sys.executable, os.path.join(BASE, "刷课助手.py"), "--autologin", s.username, pw]
        env = dict(os.environ)
        env["CHAOXING_DATA_DIR"] = os.path.join(APP_DATA, "gui")
        env["PYTHONIOENCODING"] = "utf-8"
        subprocess.Popen(cmd, cwd=BASE, env=env)
    except Exception:
        pass


# ---------------- 题库目录自动导入 / 定时开始 / 排队轮刷 ----------------
def auto_import_tiku():
    """把 AppData/chaoxing/tiku 下的题库文件自动并入共享题库（不需要界面改动）"""
    d = os.path.join(APP_DATA, "tiku")
    if not os.path.isdir(d):
        return
    try:
        from api.tikufile import import_file
    except Exception:
        return
    for fn in os.listdir(d):
        if os.path.splitext(fn)[1].lower() not in (".json", ".csv", ".txt", ".tsv"):
            continue
        path = os.path.join(d, fn)
        try:
            import_file(path, SHARED_CACHE)
            os.replace(path, os.path.join(d, "imported_" + fn))
        except Exception:
            pass


def _global_opt(key, default=""):
    ini = configparser.ConfigParser()
    ini.read(GLOBAL_INI, encoding="utf-8")
    if ini.has_section("common"):
        return ini.get("common", key, fallback=default)
    return default


def _sched_worker():
    """定时开始 + 多账号排队轮刷：全部由 global.ini 的 start_at / queue 控制"""
    fired_day = ""
    seen = set()
    while True:
        time.sleep(5)
        try:
            start_at = (_global_opt("start_at", "") or "").strip()
            if start_at:
                today = time.strftime("%Y-%m-%d")
                if fired_day != today and time.strftime("%H:%M") == start_at:
                    fired_day = today
                    for s in list(ACCOUNTS.values()):
                        p = read_saved_password(s)
                        if p and s.selected:
                            try:
                                start_account(s, p, s.selected, {})
                                spawn_web_login(s, p)
                            except Exception:
                                pass
            if (_global_opt("queue", "false") or "false").lower() == "true":
                if any(s.running for s in ACCOUNTS.values()):
                    continue
                for s in list(ACCOUNTS.values()):
                    if s.uid in seen or s.running:
                        continue
                    if not s.selected:
                        seen.add(s.uid)
                        continue
                    seen.add(s.uid)
                    p = read_saved_password(s)
                    if p:
                        try:
                            start_account(s, p, s.selected, {})
                            spawn_web_login(s, p)
                        except Exception:
                            pass
                    break
        except Exception:
            continue


ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
INIT_RE = re.compile(r"\[PROGRESS_INIT\]\s*([^|]+)\|([^|]+)\|(\d+)")
LIST_RE = re.compile(r"\[PROGRESS_LIST\]\s*([^|]+)\|(.+)$")
DONE_RE = re.compile(r"\[PROGRESS_DONE\]\s*([^|]+)\|(\d+)\|(\d+)\|(\d+)\|([^|]+)\|(.+)$")

ACCOUNTS_ROOT = os.path.join(APP_DATA, "accounts")
META_PATH = os.path.join(APP_DATA, "accounts.json")
GLOBAL_INI = os.path.join(APP_DATA, "global.ini")
os.makedirs(ACCOUNTS_ROOT, exist_ok=True)

SHARED_CACHE = os.path.join(APP_DATA, "shared_cache.json")
CACHE_LOCK = threading.Lock()
CACHE_STAT = {"total": 0, "merged": 0}


def count_shared_cache():
    try:
        with open(SHARED_CACHE, "r", encoding="utf8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return len([k for k in d if not str(k).startswith("@norm:")])
    except Exception:
        pass
    return 0


def merge_shared_cache():
    """把各账号独立缓存的答案合并进共享题库（跨账号复用，题量随使用增长）"""
    with CACHE_LOCK:
        try:
            from api.answer import merge_cache_into_shared
        except Exception as e:
            print("[cache] 导入失败:", e)
            return CACHE_STAT
        paths = []
        try:
            for name in os.listdir(ACCOUNTS_ROOT):
                p = os.path.join(ACCOUNTS_ROOT, name, "cache.json")
                if os.path.isfile(p):
                    paths.append(p)
        except Exception:
            pass
        try:
            res = merge_cache_into_shared(SHARED_CACHE, paths)
            CACHE_STAT["merged"] = res.get("merged", 0)
            CACHE_STAT["total"] = res.get("total", 0)
        except Exception as e:
            print("[cache] 合并失败:", e)
        return CACHE_STAT


ACCOUNTS = {}                 # uid -> AccountSession
META_LOCK = threading.Lock()
LIST_LOCK = threading.Lock()  # 主进程内串行登录，避免并发干扰

# tiku 节完整默认模板（不含 key）
TIKU_DEFAULTS = {
    "provider": "AI",
    "check_llm_connection": "false",
    "submit": "true",
    "cover_rate": "0.5",
    "delay": "0.5",
    "tokens": "",
    "likeapi_search": "false",
    "likeapi_vision": "true",
    "likeapi_model": "glm-4.5-air",
    "likeapi_retry": "true",
    "likeapi_retry_times": "3",
    "url": "",
    "go_authorization": "",
    "go_min_interval": "1.0",
    "go_retry_times": "3",
    "go_retry_backoff": "1.2",
    "endpoint": "https://api.deepseek.com/v1",
    "model": "deepseek-chat",
    "min_interval_seconds": "1",
    "http_proxy": "",
    "siliconflow_key": "",
    "siliconflow_model": "deepseek-ai/DeepSeek-R1",
    "siliconflow_endpoint": "https://api.siliconflow.cn/v1/chat/completions",
    "manual_mode_default": "batch",
    "manual_mode_separator": ";",
    "true_list": "正确,对,√,是",
    "false_list": "错误,错,×,否,不对,不正确",
}


def write_tiku_section(cfg, api_key, endpoint=None, model=None):
    if not cfg.has_section("tiku"):
        cfg.add_section("tiku")
    for k, v in TIKU_DEFAULTS.items():
        cfg.set("tiku", k, v)
    cfg.set("tiku", "key", api_key or "")
    if endpoint:
        cfg.set("tiku", "endpoint", endpoint)
    if model:
        cfg.set("tiku", "model", model)


class AccountSession:
    def __init__(self, uid, username, label=""):
        self.uid = uid
        self.username = username
        self.label = label or ""
        self.data_dir = os.path.join(ACCOUNTS_ROOT, uid)
        os.makedirs(self.data_dir, exist_ok=True)
        self.config_path = os.path.join(self.data_dir, "config.ini")
        self.proc = None
        self.lock = threading.RLock()
        self.courses = []            # [{id,title}]
        self.selected = []           # [cid]
        self.course_progress = {}    # cid -> {title,total,done,pct,chapters,...} 仅本轮刷课的实时进度
        self.chapter_cache = {}      # cid -> [{id,title,finished,jobs}] 章节点列表缓存
        self.chapter_map = {}        # cid -> [章节点 id] 只刷这些章节, 空表示全部
        self.homework_map = {}       # cid -> True 表示该课刷完顺带完成作业
        self.running = False
        self.last_error = ""
        # 独立作业状态（与刷课互不影响）
        self.hw = {"items": [], "running": False, "done": 0, "total": 0,
                   "current": "", "error": "", "results": []}
        self.hw_stop = threading.Event()
        self.hw_thread = None
        self.api_key = ""          # 该账号配置里的 tiku.key, 原样保存供界面明文回显

    def to_meta(self):
        return {"uid": self.uid, "username": self.username, "label": self.label,
                "homework_map": {k: bool(v) for k, v in (self.homework_map or {}).items()}}

    def snapshot(self):
        with self.lock:
            return {
                "uid": self.uid,
                "username": self.username,
                "label": self.label,
                "api_key": self.api_key,
                "running": self.running,
                "courses": [dict(c) for c in self.courses],
                "selected": list(self.selected),
                "progress": {k: dict(v) for k, v in self.course_progress.items()},
                "chapter_cache": {k: [dict(x) for x in v] for k, v in self.chapter_cache.items()},
                "chapter_map": {k: list(v) for k, v in self.chapter_map.items()},
                "homework_map": {k: bool(v) for k, v in self.homework_map.items()},
                "homework": dict(self.hw),
                "last_error": self.last_error,
            }


# ---------------- 章节列表缓存 ----------------
def chapter_cache_path(s):
    return os.path.join(s.data_dir, "chapters.json")


def load_chapter_cache(s):
    path = chapter_cache_path(s)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    out = {}
    if isinstance(data, dict):
        for cid, pts in data.items():
            if not isinstance(pts, list):
                continue
            rows = []
            for x in pts:
                if not isinstance(x, dict) or x.get("id") is None:
                    continue
                try:
                    jobs = int(x.get("jobs") or 0)
                except Exception:
                    jobs = 0
                rows.append({"id": str(x.get("id")), "title": str(x.get("title") or ""),
                             "finished": bool(x.get("finished")), "jobs": jobs})
            out[str(cid)] = rows
    return out


def save_chapter_cache(s):
    path = chapter_cache_path(s)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s.chapter_cache, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------------- 运行中实时进度（解析 worker 输出，不读静态完成情况） ----------------
def now_text():
    return time.strftime("%Y-%m-%d %H:%M")


def _safe_int(value, default=1):
    try:
        n = int(str(value).strip())
        return n if n > 0 else default
    except Exception:
        return default


def recalc_progress(cp):
    """根据章节状态重算已完成 / 未完成 / 百分比（仅运行中实时进度使用）。"""
    chs = cp.get("chapters") or []
    done = sum(1 for c in chs if c.get("s") == "done")
    skip = sum(1 for c in chs if c.get("s") == "skip")
    fail = sum(1 for c in chs if c.get("s") == "fail")
    icon = sum(1 for c in chs if c.get("s") == "icon")
    unverified = sum(1 for c in chs if c.get("s") == "unverified")
    total = len(chs)
    cp["done"] = done
    cp["skip"] = skip
    cp["fail"] = fail
    cp["icon"] = icon
    cp["unverified"] = unverified
    cp["total"] = total
    cp["pct"] = round(done / total * 100) if total else 0
    jobs_total = sum(_safe_int(c.get("j", 1)) for c in chs)
    jobs_done = sum(_safe_int(c.get("j", 1)) for c in chs if c.get("s") == "done")
    cp["jobs_total"] = jobs_total
    cp["jobs_done"] = jobs_done
    return cp


# ---------------- 全局默认配置 ----------------
def load_global():
    g = {"speed": 2.0, "jobs": 3, "quiz_only": False, "auto_check": True, "api_key": "",
         "endpoint": TIKU_DEFAULTS["endpoint"], "model": TIKU_DEFAULTS["model"]}
    cfg = configparser.ConfigParser()
    cfg.read(GLOBAL_INI, encoding="utf-8")
    if cfg.has_section("common"):
        try:
            g["speed"] = float(cfg.get("common", "speed", fallback=2))
        except Exception:
            pass
        try:
            g["jobs"] = int(cfg.get("common", "jobs", fallback=3))
        except Exception:
            pass
        g["quiz_only"] = (cfg.get("common", "quiz_only", fallback="false") or "false").lower() == "true"
        g["auto_check"] = (cfg.get("common", "auto_check", fallback="true") or "true").lower() == "true"
    if cfg.has_section("tiku"):
        g["api_key"] = cfg.get("tiku", "key", fallback="") or ""
        g["endpoint"] = cfg.get("tiku", "endpoint", fallback=TIKU_DEFAULTS["endpoint"]) or TIKU_DEFAULTS["endpoint"]
        g["model"] = cfg.get("tiku", "model", fallback=TIKU_DEFAULTS["model"]) or TIKU_DEFAULTS["model"]
    return g


def save_global(g):
    cfg = configparser.ConfigParser()
    try:
        cfg.read(GLOBAL_INI, encoding="utf-8")
    except Exception:
        pass
    if not cfg.has_section("common"):
        cfg.add_section("common")
    try:
        speed = max(1.0, min(4.0, float(g.get("speed", 2))))
    except Exception:
        speed = 2.0
    try:
        jobs = max(1, min(4, int(g.get("jobs", 3))))
    except Exception:
        jobs = 3
    cfg.set("common", "speed", str(speed))
    cfg.set("common", "jobs", str(jobs))
    cfg.set("common", "quiz_only", "true" if g.get("quiz_only") else "false")
    cfg.set("common", "auto_check", "true" if g.get("auto_check", True) else "false")
    write_tiku_section(cfg, g.get("api_key", ""))
    with open(GLOBAL_INI, "w", encoding="utf-8") as f:
        cfg.write(f)


def global_view():
    """界面展示用的全局设置: API Key 原样明文返回, 不做脱敏。"""
    g = load_global()
    key = g.get("api_key") or ""
    return {
        "speed": g.get("speed", 2.0),
        "jobs": g.get("jobs", 3),
        "quiz_only": bool(g.get("quiz_only")),
        "auto_check": bool(g.get("auto_check", True)),
        "api_key": key,                                   # 完整 key, 明文
        "has_key": bool(key),
        "endpoint": g.get("endpoint", ""),
        "model": g.get("model", ""),
    }


def apply_global_settings(data):
    """保存全局设置; 只处理传入的字段, api_key 非空才覆盖（留空表示不修改）。"""
    data = data or {}
    g = load_global()
    if "speed" in data:
        g["speed"] = data["speed"]
    if "jobs" in data:
        g["jobs"] = data["jobs"]
    if "quiz_only" in data:
        g["quiz_only"] = bool(data["quiz_only"])
    if "auto_check" in data:
        g["auto_check"] = bool(data["auto_check"])
    if "api_key" in data and (data.get("api_key") or "").strip():
        g["api_key"] = data["api_key"].strip()
    save_global(g)
    return global_view()


# ---------------- 账号元数据持久化 ----------------
def save_meta():
    data = [s.to_meta() for s in ACCOUNTS.values()]
    tmp = META_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, META_PATH)


def load_meta():
    if not os.path.isfile(META_PATH):
        return
    try:
        with open(META_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    for item in data:
        uid = item.get("uid")
        username = item.get("username", "")
        if not uid:
            continue
        s = AccountSession(uid, username, item.get("label", ""))
        ini = configparser.ConfigParser()
        ini.read(s.config_path, encoding="utf-8")
        if ini.has_section("common"):
            cl = ini.get("common", "course_list", fallback="") or ""
            s.selected = [x.strip() for x in cl.split(",") if x.strip()]
        if ini.has_section("chapters"):
            for cid, ids in ini.items("chapters"):
                vals = [x.strip() for x in (ids or "").split(",") if x.strip()]
                if vals and str(cid).strip():
                    s.chapter_map[str(cid).strip()] = vals
        s.chapter_cache = load_chapter_cache(s)
        hm = item.get("homework_map")
        if isinstance(hm, dict):
            s.homework_map = {str(k): bool(v) for k, v in hm.items() if v}
        if ini.has_section("homework"):
            for cid, flag in ini.items("homework"):
                if str(flag).strip().lower() in ("true", "1", "yes", "on"):
                    s.homework_map[str(cid).strip()] = True
        if ini.has_section("tiku"):
            s.api_key = ini.get("tiku", "key", fallback="") or ""
        ACCOUNTS[uid] = s


# ---------------- 账号配置写入 ----------------
def write_chapters_section(cfg, course_ids, chapter_map):
    """把每门课所选章节写入 [chapters] 段, 值为空表示该课刷全部章节"""
    cfg.add_section("chapters")
    for cid in course_ids:
        ids = (chapter_map or {}).get(str(cid)) or []
        if ids:
            cfg.set("chapters", str(cid), ",".join(str(x) for x in ids))


def write_account_config(s, password, course_ids, overrides, chapter_map=None):
    g = load_global()
    raw_speed = overrides.get("speed")
    raw_jobs = overrides.get("jobs")
    try:
        speed = g["speed"] if raw_speed is None else max(1.0, min(4.0, float(raw_speed)))
    except Exception:
        speed = g["speed"]
    try:
        jobs = g["jobs"] if raw_jobs is None else max(1, min(4, int(raw_jobs)))
    except Exception:
        jobs = g["jobs"]
    quiz_only = bool(overrides.get("quiz_only", g["quiz_only"]))
    auto_check = bool(overrides.get("auto_check", g["auto_check"]))
    api_key = overrides.get("api_key") or g["api_key"]
    endpoint = (overrides.get("endpoint") or "").strip() or g["endpoint"]
    model = (overrides.get("model") or "").strip() or g["model"]

    cfg = configparser.ConfigParser()
    cfg.add_section("common")
    cfg.set("common", "username", s.username)
    cfg.set("common", "password", password)
    cfg.set("common", "course_list", ",".join(str(i) for i in course_ids))
    cfg.set("common", "use_cookies", "false")
    cfg.set("common", "speed", str(speed))
    cfg.set("common", "jobs", str(jobs))
    cfg.set("common", "quiz_only", "true" if quiz_only else "false")
    cfg.set("common", "auto_check", "true" if auto_check else "false")
    cfg.set("common", "notopen_action", "continue")
    cfg.set("common", "retry_interval", "1.0")
    cfg.set("common", "work_redo_enabled", "true")
    cfg.set("common", "work_max_retries", "3")
    cfg.set("common", "add_learning_count", "false")
    cfg.set("common", "target_count", "100")
    cfg.set("common", "resume", "true")
    cfg.set("common", "retry", "true")
    cfg.set("common", "request_interval", "0.8")
    cfg.set("common", "homework",
            "true" if any(s.homework_map.get(str(c)) for c in course_ids) else "false")
    write_tiku_section(cfg, api_key, endpoint, model)
    s.api_key = api_key or ""
    cfg.add_section("notification")
    cfg.set("notification", "provider", "")
    cfg.set("notification", "url", "")
    cfg.set("notification", "tg_chat_id", "")
    write_chapters_section(cfg, course_ids, s.chapter_map if chapter_map is None else chapter_map)
    cfg.add_section("homework")
    for cid in course_ids:
        if s.homework_map.get(str(cid)):
            cfg.set("homework", str(cid), "true")
    with open(s.config_path, "w", encoding="utf-8") as f:
        cfg.write(f)
    return speed, jobs


def save_chapter_map(s):
    """只改写 config.ini 的 [chapters] 段，其余设置原样保留"""
    cfg = configparser.ConfigParser()
    cfg.read(s.config_path, encoding="utf-8")
    if cfg.has_section("chapters"):
        cfg.remove_section("chapters")
    write_chapters_section(cfg, s.selected, s.chapter_map)
    tmp = s.config_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        cfg.write(f)
    os.replace(tmp, s.config_path)


def read_saved_password(s):
    ini = configparser.ConfigParser()
    ini.read(s.config_path, encoding="utf-8")
    if ini.has_section("common"):
        return ini.get("common", "password", fallback="") or ""
    return ""


# ---------------- 读取课程（主进程内） ----------------
def _login_chaoxing(s, password):
    """在当前进程内登录并返回 Chaoxing 实例（调用方需持有 LIST_LOCK）"""
    from api.base import Chaoxing, Account
    from api.answer import Tiku
    tiku = Tiku.get_tiku_from_config({}, config_path=s.config_path)
    try:
        tiku.init_tiku()
    except Exception:
        pass
    cx = Chaoxing(
        account=Account(s.username.strip(), password.strip()),
        tiku=tiku,
        query_delay=1.0,
        work_max_retries=3,
        work_redo_enabled=False,
    )
    state = cx.login(login_with_cookies=False)
    if not state.get("status"):
        raise RuntimeError("登录失败：%s" % state.get("msg"))
    return cx


def login_and_list_account(s, password):
    with LIST_LOCK:
        cx = _login_chaoxing(s, password)
        return cx.get_course_list()


def fetch_chapters_for_account(s, password, course_ids):
    """登录后读取指定课程的章节点列表, 返回 (课程列表, {cid: [章节]}, {cid: 错误})"""
    wanted = [str(x) for x in (course_ids or [])]
    with LIST_LOCK:
        cx = _login_chaoxing(s, password)
        courses = cx.get_course_list()
        by_id = {str(c["courseId"]): c for c in courses}
        targets = wanted or list(by_id.keys())
        points_map, errors = {}, {}
        for cid in targets:
            course = by_id.get(cid)
            if course is None:
                continue
            try:
                point_list = cx.get_course_point(course["courseId"], course["clazzId"], course["cpi"])
                points = (point_list or {}).get("points") or []
            except Exception as exc:
                points_map[cid] = []
                errors[cid] = "%s: %s" % (type(exc).__name__, exc)
                continue
            rows = []
            for p in points:
                try:
                    jobs = int(p.get("jobCount") or 0)
                except Exception:
                    jobs = 0
                rows.append({"id": str(p.get("id") or ""), "title": str(p.get("title") or ""),
                             "finished": bool(p.get("has_finished")), "jobs": jobs})
            points_map[cid] = rows
            errors[cid] = ""
        return courses, points_map, errors


# ---------------- worker 进程 ----------------
def start_account(s, password, course_ids, overrides, chapter_map=None):
    with s.lock:
        if s.proc is not None and s.proc.poll() is None:
            raise RuntimeError("该账号已在运行")
        if chapter_map is not None:
            s.chapter_map = {str(k): [str(x) for x in (v or []) if str(x).strip()]
                             for k, v in chapter_map.items() if v}
        write_account_config(s, password, course_ids, overrides)
        s.selected = list(str(i) for i in course_ids)
        # 每次开始刷课都清空上一轮进度，界面只显示本轮正在刷的课程的实时进度
        s.course_progress = {}
        s.last_error = ""
        env = dict(os.environ)
        env["CHAOXING_DATA_DIR"] = s.data_dir
        env["CHAOXING_SHARED_CACHE"] = SHARED_CACHE
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--worker", "-c", "config.ini"]
        else:
            cmd = [sys.executable, os.path.join(BASE, "刷课助手.py"), "--worker", "-c", "config.ini"]
        proc = subprocess.Popen(
            cmd,
            cwd=s.data_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=flags,
            env=env,
        )
        s.proc = proc
        s.running = True
        s.started_ts = time.time()      # 统计托管时长用
    threading.Thread(target=reader_account, args=(s.uid, proc), daemon=True).start()


def reader_account(uid, proc):
    s = ACCOUNTS.get(uid)
    if s is None:
        return
    try:
        for line in proc.stdout:
            t = ANSI_RE.sub("", line.rstrip("\r\n"))
            with s.lock:
                m = INIT_RE.search(t)
                if m:
                    cid = m.group(1).strip()
                    title = m.group(2).strip()
                    total = int(m.group(3))
                    cp = s.course_progress.get(cid)
                    if cp is None:
                        cp = {"title": title, "total": total, "done": 0,
                              "chapter": "等待开始", "pct": 0,
                              "skip": 0, "fail": 0, "chapters": []}
                        s.course_progress[cid] = cp
                    cp["title"] = title or cp.get("title", "")
                    cp["chapter"] = "等待开始"
                    cp["updated"] = now_text()
                    continue
                m = LIST_RE.search(t)
                if m:
                    cid = m.group(1).strip()
                    cp = s.course_progress.get(cid)
                    if cp is None:
                        cp = {"title": cid, "total": 0, "done": 0, "chapter": "",
                              "pct": 0, "skip": 0, "fail": 0, "chapters": []}
                        s.course_progress[cid] = cp
                    try:
                        items = json.loads(m.group(2).strip())
                    except Exception:
                        items = []
                    old = {c.get("i"): c.get("s") for c in cp["chapters"]}
                    old_j = {c.get("i"): c.get("j", 1) for c in cp["chapters"]}
                    cp["chapters"] = [
                        {"i": int(x.get("i", 0)), "n": str(x.get("n", "")),
                         "s": old.get(int(x.get("i", 0)), "wait"),
                         "j": old_j.get(int(x.get("i", 0)), 1)}
                        for x in items]
                    cp["total"] = len(cp["chapters"]) or cp.get("total", 0)
                    recalc_progress(cp)
                    continue
                m = DONE_RE.search(t)
                if m:
                    cid = m.group(1).strip()
                    wdone = int(m.group(2))
                    total = int(m.group(3))
                    index = int(m.group(4))
                    status = m.group(5).strip()
                    chapter = m.group(6).strip()
                    if cid in s.course_progress:
                        cp = s.course_progress[cid]
                    else:
                        cp = {"title": cid, "total": total, "done": 0, "chapter": "",
                              "pct": 0, "skip": 0, "fail": 0, "chapters": []}
                        s.course_progress[cid] = cp
                    chs = cp["chapters"]
                    target = next((c for c in chs if c["i"] == index), None)
                    if target is None:
                        target = {"i": index, "n": chapter, "s": status}
                        chs.append(target)
                    target["s"] = status
                    target["n"] = target.get("n") or chapter
                    cp["total"] = len(chs) or total
                    cp["chapter"] = chapter
                    cp["updated"] = now_text()
                    recalc_progress(cp)
                    continue
                if "开始自动核查" in t:
                    for cp in s.course_progress.values():
                        cp["chapter"] = "自动核查中..."
                        cp["updated"] = now_text()
    except Exception as e:
        s.last_error = "读取输出异常：%s" % e
    finally:
        try:
            rc = proc.wait()
        except Exception:
            rc = proc.poll()
        with s.lock:
            s.running = False
            if rc not in (0, None):
                s.last_error = s.last_error or ("进程异常退出（码 %s）" % rc)
            started = getattr(s, "started_ts", 0) or 0
            s.started_ts = 0
        if started:
            try:
                stats_add(s.uid, time.time() - started)
            except Exception:
                pass


def stop_account(s):
    with s.lock:
        if s.proc is not None and s.proc.poll() is None:
            s.proc.terminate()
            return True
        return False


# ---------------- 独立作业服务 ----------------
def hw_password(s, password=""):
    return (password or "").strip() or read_saved_password(s)


def hw_scan(uid, password="", courses=None):
    s = ACCOUNTS.get(uid)
    if s is None:
        return {"ok": False, "error": "账号不存在"}
    p = hw_password(s, password)
    if not p:
        return {"ok": False, "error": "请先填写密码"}
    from api import hwservice
    wanted = [str(x) for x in (courses or [])]
    try:
        with LIST_LOCK:
            cx = _login_chaoxing(s, p)
            all_courses = cx.get_course_list()
            picked = [c for c in all_courses
                      if not wanted or str(c["courseId"]) in wanted]
            items = hwservice.scan(cx, picked)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}
    with s.lock:
        s.hw["items"] = items
        s.hw["error"] = ""
        s.courses = [{"id": str(c["courseId"]), "title": c["title"]} for c in all_courses]
    return {"ok": True, "items": items}


def hw_start(uid, ids=None):
    s = ACCOUNTS.get(uid)
    if s is None:
        return {"ok": False, "error": "账号不存在"}
    if s.hw.get("running"):
        return {"ok": False, "error": "作业已经在执行"}
    items = list(s.hw.get("items") or [])
    if ids:
        wanted = {str(x) for x in ids}
        items = [it for it in items if str(it.get("id")) in wanted]
    items = [it for it in items if it.get("status") != "done"]
    if not items:
        return {"ok": False, "error": "没有可做的作业（先刷新列表，或均已提交）"}
    from api.answer import Tiku
    tiku = Tiku.get_tiku_from_config({}, config_path=s.config_path)
    try:
        tiku.init_tiku()
    except Exception:
        pass
    if getattr(tiku, "DISABLE", False):
        return {"ok": False, "error": "未配置题库/API Key，无法自动作答"}
    s.hw_stop.clear()
    with s.lock:
        s.hw.update({"running": True, "done": 0, "total": len(items),
                     "current": "", "error": "", "results": []})

    def _worker():
        from api import hwservice
        from api.base import SessionManager
        done = skipped = failed = 0

        def on_progress(idx, total, it):
            with s.lock:
                s.hw["current"] = "%s / %s" % (it.get("course") or "", it.get("title") or "")

        try:
            done, skipped, failed = hwservice.run(
                items, SessionManager.get_session, tiku, s.hw_stop, on_progress)
        except Exception as exc:
            with s.lock:
                s.hw["error"] = str(exc)[:300]
        finally:
            with s.lock:
                s.hw["running"] = False
                s.hw["done"] = done + skipped + failed
                s.hw["results"] = [{"done": done, "skipped": skipped, "failed": failed}]
                for it in items:
                    if it.get("status") != "done":
                        it["status"] = "done" if done else it.get("status")

    s.hw_thread = threading.Thread(target=_worker, daemon=True)
    s.hw_thread.start()
    return {"ok": True, "total": len(items)}


def hw_stop(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return {"ok": False, "error": "账号不存在"}
    s.hw_stop.set()
    return {"ok": True}


# ===================== 路由 =====================
@app.route("/")
def index():
    return Response(PAGE)


@app.route("/bg.png")
def bg():
    return send_file(resource_path("background.png"), mimetype="image/png")


@app.route("/avatar.jpg")
def avatar_route():
    return send_file(resource_path("avatar.jpg"), mimetype="image/jpeg")


@app.route("/wall/<path:name>")
def wall_asset(name):
    """界面壁纸(极光紫/晨雾/樱花/星云), 只允许图片扩展名, 防止路径穿越。"""
    if os.path.splitext(name)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        return ("", 404)
    path = resource_path(os.path.join("wall", os.path.basename(name)))
    if not os.path.isfile(path):
        return ("", 404)
    return send_file(path)


@app.route("/fx_engine.js")
def fx_engine():
    try:
        return send_file(resource_path("fx_engine.js"), mimetype="application/javascript")
    except Exception:
        return ("", 404)


@app.route("/favicon.ico")
def favicon():
    try:
        return send_file(resource_path("icon.ico"), mimetype="image/x-icon")
    except Exception:
        return ("", 404)


@app.route("/api/global", methods=["GET", "POST"])
def api_global():
    if request.method == "GET":
        return jsonify(global_view())
    data = request.get_json(force=True, silent=True) or {}
    try:
        apply_global_settings(data)
        return jsonify(ok=True)
    except Exception as e:
        return jsonify(ok=False, error=str(e))


@app.route("/api/accounts", methods=["GET", "POST"])
def api_accounts():
    if request.method == "GET":
        with META_LOCK:
            return jsonify(accounts=[s.snapshot() for s in ACCOUNTS.values()])
    data = request.get_json(force=True, silent=True) or {}
    u = (data.get("username") or "").strip()
    p = (data.get("password") or "").strip()
    label = (data.get("label") or "").strip()
    if not u or not p:
        return jsonify(ok=False, error="请填写账号和密码")
    for s in ACCOUNTS.values():
        if s.username == u:
            return jsonify(ok=False, error="该账号已存在")
    uid = uuid.uuid4().hex
    s = AccountSession(uid, u, label)
    write_account_config(s, p, [], {})
    ACCOUNTS[uid] = s
    with META_LOCK:
        save_meta()
    return jsonify(ok=True, uid=uid)


@app.route("/api/accounts/<uid>", methods=["DELETE"])
def api_delete_account(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    try:
        stop_account(s)
    except Exception:
        pass
    ACCOUNTS.pop(uid, None)
    with META_LOCK:
        save_meta()
    return jsonify(ok=True)


@app.route("/api/accounts/<uid>/load", methods=["POST"])
def api_account_load(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    data = request.get_json(force=True, silent=True) or {}
    p = (data.get("password") or "").strip()
    if not p:
        p = read_saved_password(s)
    if not p:
        return jsonify(ok=False, error="请重新输入密码")
    try:
        courses = login_and_list_account(s, p)
        with s.lock:
            s.courses = [{"id": str(c["courseId"]), "title": c["title"]} for c in courses]
            valid = {str(c["courseId"]) for c in courses}
            s.selected = [x for x in s.selected if x in valid]
            s.course_progress = {k: v for k, v in s.course_progress.items() if k in valid}
            s.chapter_map = {k: v for k, v in s.chapter_map.items() if k in valid}
            s.chapter_cache = {k: v for k, v in s.chapter_cache.items() if k in valid}
            s.last_error = ""
        return jsonify(ok=True, courses=s.courses, selected=s.selected)
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:600])


@app.route("/api/accounts/<uid>/chapter_select", methods=["POST"])
def api_account_chapter_select(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    data = request.get_json(force=True, silent=True) or {}
    raw = data.get("chapter_map")
    if not isinstance(raw, dict):
        return jsonify(ok=False, error="参数错误")
    hw = data.get("homework")
    cid = str(data.get("cid") or "").strip()
    with s.lock:
        s.chapter_map = {str(k): [str(x) for x in (v or []) if str(x).strip()]
                         for k, v in raw.items() if v}
        if cid:
            if hw:
                s.homework_map[cid] = True
            else:
                s.homework_map.pop(cid, None)
        try:
            save_chapter_map(s)
            save_meta()
        except Exception as e:
            return jsonify(ok=False, error=str(e)[:300])
        out = {k: list(v) for k, v in s.chapter_map.items()}
    return jsonify(ok=True, chapter_map=out,
                   homework_map={k: bool(v) for k, v in s.homework_map.items()})


@app.route("/api/accounts/<uid>/chapters", methods=["POST"])
def api_account_chapters(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    data = request.get_json(force=True, silent=True) or {}
    p = (data.get("password") or "").strip() or read_saved_password(s)
    if not p:
        return jsonify(ok=False, error="请重新输入密码")
    wanted = [str(x) for x in (data.get("courses") or [])]
    try:
        courses, points_map, errors = fetch_chapters_for_account(s, p, wanted)
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:600])
    with s.lock:
        s.courses = [{"id": str(c["courseId"]), "title": c["title"]} for c in courses]
        valid = {str(c["courseId"]) for c in courses}
        s.selected = [x for x in s.selected if x in valid]
        for cid, rows in points_map.items():
            if rows:
                s.chapter_cache[cid] = rows
            keep_ids = {x["id"] for x in (rows or [])}
            if s.chapter_map.get(cid) and keep_ids:
                kept = [x for x in s.chapter_map[cid] if x in keep_ids]
                if kept:
                    s.chapter_map[cid] = kept
                else:
                    s.chapter_map.pop(cid, None)
        try:
            save_chapter_cache(s)
        except Exception:
            pass
        out_cache = {cid: [dict(x) for x in v] for cid, v in s.chapter_cache.items()}
        out_map = {cid: list(v) for cid, v in s.chapter_map.items()}
        out_courses = [dict(c) for c in s.courses]
    return jsonify(ok=True, courses=out_courses, chapter_cache=out_cache,
                   chapter_map=out_map, errors=errors)


@app.route("/api/accounts/<uid>/start", methods=["POST"])
def api_account_start(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    data = request.get_json(force=True, silent=True) or {}
    p = (data.get("password") or "").strip()
    if not p:
        p = read_saved_password(s)
    if not p:
        return jsonify(ok=False, error="请重新输入密码")
    ids = data.get("courses")
    if not ids:
        return jsonify(ok=False, error="请至少勾选一门课程")
    overrides = {
        "speed": data.get("speed"),
        "jobs": data.get("jobs"),
        "quiz_only": data.get("quiz_only"),
        "auto_check": data.get("auto_check"),
        "api_key": data.get("api_key"),
        "endpoint": data.get("endpoint"),
        "model": data.get("model"),
    }
    chapter_map = data.get("chapter_map")
    if not isinstance(chapter_map, dict):
        chapter_map = None
    try:
        start_account(s, p, ids, overrides, chapter_map=chapter_map)
        spawn_web_login(s, p)
        return jsonify(ok=True)
    except Exception as e:
        return jsonify(ok=False, error=str(e))


@app.route("/api/accounts/<uid>/homework", methods=["GET"])
def api_homework_state(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    with s.lock:
        return jsonify(ok=True, items=list(s.hw.get("items") or []), homework=dict(s.hw))


@app.route("/api/accounts/<uid>/homework/scan", methods=["POST"])
def api_homework_scan(uid):
    data = request.get_json(force=True, silent=True) or {}
    r = hw_scan(uid, data.get("password") or "", data.get("courses"))
    return jsonify(r)


@app.route("/api/accounts/<uid>/homework/start", methods=["POST"])
def api_homework_start(uid):
    data = request.get_json(force=True, silent=True) or {}
    return jsonify(hw_start(uid, data.get("ids")))


@app.route("/api/accounts/<uid>/homework/stop", methods=["POST"])
def api_homework_stop(uid):
    return jsonify(hw_stop(uid))


@app.route("/api/accounts/<uid>/stop", methods=["POST"])
def api_account_stop(uid):
    s = ACCOUNTS.get(uid)
    if s is None:
        return jsonify(ok=False, error="账号不存在")
    stopped = stop_account(s)
    return jsonify(ok=True, msg="已停止" if stopped else "当前未在运行")


@app.route("/api/state")
def api_state():
    with META_LOCK:
        return jsonify(accounts=[s.snapshot() for s in ACCOUNTS.values()],
                       cache={"total": CACHE_STAT["total"], "merged": CACHE_STAT["merged"]})


@app.route("/api/start_all", methods=["POST"])
def api_start_all():
    results = []
    for s in list(ACCOUNTS.values()):
        with s.lock:
            if s.running:
                results.append({"uid": s.uid, "ok": True, "skip": True})
                continue
            ids = list(s.selected)
            p = read_saved_password(s)
        if not ids or not p:
            results.append({"uid": s.uid, "ok": False, "error": "未勾选课程或缺少密码"})
            continue
        try:
            start_account(s, p, ids, {})
            results.append({"uid": s.uid, "ok": True})
        except Exception as e:
            results.append({"uid": s.uid, "ok": False, "error": str(e)})
    return jsonify(results=results)


@app.route("/api/stop_all", methods=["POST"])
def api_stop_all():
    for s in list(ACCOUNTS.values()):
        try:
            stop_account(s)
        except Exception:
            pass
    return jsonify(ok=True)


# ===================== 扩展能力（对齐安卓 PRISM 3.22） =====================
# ---- 今日天气（wttr.in, 无需 Key） ----
_CITY_PY = {}


def _city_zh(name):
    """英文/拼音城市名 -> 中文名；未命中返回空串"""
    s = str(name or "").strip()
    if not s:
        return ""
    if any("\u4e00" <= ch <= "\u9fa5" for ch in s):
        return s
    global _CITY_PY
    if not _CITY_PY:
        try:
            with open(resource_path("citypy.json"), "r", encoding="utf-8") as f:
                _CITY_PY = json.load(f)
        except Exception:
            _CITY_PY = {}
    for c in (s, s.split(",")[0], s.split()[0]):
        p = "".join(ch for ch in c.lower() if ch.isalnum())
        if p and _CITY_PY.get(p):
            return _CITY_PY[p]
    return ""


_IP_CACHE = {"ts": 0.0, "city": "", "lat": 0.0, "lon": 0.0}


def _ip_locate():
    """按出口 IP 取中文城市与经纬度：并行请求、结果缓存 1 小时"""
    import urllib.request
    now = time.time()
    if _IP_CACHE["city"] and (now - _IP_CACHE["ts"] < 3600):
        return _IP_CACHE["city"], _IP_CACHE["lat"], _IP_CACHE["lon"]
    out = {}

    def _myip():
        try:
            req = urllib.request.Request("https://myip.ipip.net",
                                         headers={"User-Agent": "curl/8.4.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                txt = r.read().decode("utf-8", "ignore")
            m = re.search("来自于[:：]\\s*(.+)", txt)
            if m:
                drop = ("中国", "电信", "联通", "移动", "铁通", "广电", "教育网", "长城宽带", "鹏博士")
                parts = [p for p in re.split(r"\s+", m.group(1).strip())
                         if p and p not in drop and not p.endswith("省")]
                if parts:
                    out["city"] = parts[-1]
        except Exception:
            pass

    def _geo():
        try:
            req = urllib.request.Request(
                "http://ip-api.com/json/?lang=zh-CN&fields=status,lat,lon",
                headers={"User-Agent": "curl/8.4.0"})
            with urllib.request.urlopen(req, timeout=3) as r:
                d = json.loads(r.read().decode("utf-8", "ignore") or "{}")
            if d.get("status") == "success":
                out["lat"] = float(d.get("lat") or 0)
                out["lon"] = float(d.get("lon") or 0)
        except Exception:
            pass

    ts = [threading.Thread(target=_myip, daemon=True), threading.Thread(target=_geo, daemon=True)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=4.5)
    city = out.get("city", "")
    lat = float(out.get("lat", 0.0) or 0.0)
    lon = float(out.get("lon", 0.0) or 0.0)
    if city:
        _IP_CACHE.update({"ts": now, "city": city, "lat": lat, "lon": lon})
    return city, lat, lon


_WX_LOCK = threading.Lock()
_WX_CACHE = {"ts": 0, "key": "", "city": "", "data": {}}


def _fx_of(code, desc=""):
    """天气代码 + 中文描述 -> 背景特效类型（sun/cloud/fog/rain/snow/thunder）"""
    d = str(desc or "")
    low = d.lower()

    def has(*ws):
        return any(w in d for w in ws) or any(w in low for w in ws)

    if has("雷", "thunder"):
        return "thunder"
    if has("雪", "sleet", "snow", "冰粒", "冻雨"):
        return "snow"
    if has("雨", "rain", "drizzle", "shower"):
        return "rain"
    if has("雾", "霾", "沙", "尘", "fog", "mist", "haze"):
        return "fog"
    if has("晴", "sunny", "clear"):
        return "sun"
    if has("阴", "多云", "云", "cloud", "overcast", "partly"):
        return "cloud"
    try:
        c = int(code or 0)
    except Exception:
        c = 0
    if c == 113:
        return "sun"
    if c in (116, 119, 122):
        return "cloud"
    if c in (143, 248, 260):
        return "fog"
    if c in (200, 386, 389, 392, 395):
        return "thunder"
    if c in (227, 230, 323, 326, 329, 332, 335, 338, 368, 371, 374, 377):
        return "snow"
    if c >= 176:
        return "rain"
    return "cloud"


@app.route("/api/weather")
def api_weather():
    city = (request.args.get("city") or "").strip()
    try:
        lat = float(request.args.get("lat") or 0)
        lon = float(request.args.get("lon") or 0)
    except Exception:
        lat = lon = 0.0
    has_ll = abs(lat) > 0.01 and abs(lon) > 0.01
    now = time.time()
    cache_key = "%s|%.2f,%.2f" % (city, lat, lon)
    with _WX_LOCK:
        if _WX_CACHE["data"] and (now - _WX_CACHE["ts"] < 300) and (_WX_CACHE.get("key") == cache_key):
            return jsonify(_WX_CACHE["data"])
    try:
        import urllib.parse
        import urllib.request
        ip_res = {"city": "", "lat": 0.0, "lon": 0.0}
        loc_thread = None
        if not city and not has_ll:
            def _loc():
                c, la, lo = _ip_locate()
                ip_res.update({"city": c, "lat": la, "lon": lo})
            loc_thread = threading.Thread(target=_loc, daemon=True)
            loc_thread.start()
        q = ""
        if has_ll:
            q = "%.4f,%.4f" % (lat, lon)
        elif city:
            q = urllib.parse.quote(city)
        url = "https://wttr.in/%s?format=j1&lang=zh" % q
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8.4.0",
                                                   "Accept": "application/json"})
        raw = None
        last_err = None
        for _try in range(2):
            try:
                with urllib.request.urlopen(req, timeout=6) as r:
                    raw = json.loads(r.read().decode("utf-8", "ignore") or "{}")
                break
            except Exception as _e:
                last_err = _e
                time.sleep(0.4)
        if raw is None:
            raise last_err or RuntimeError("weather fetch failed")
        if loc_thread is not None:
            loc_thread.join(timeout=5.5)
        ip_zh = ip_res["city"]
        ip_lat = ip_res["lat"]
        ip_lon = ip_res["lon"]
        qname = city or ip_zh
        cur = (raw.get("current_condition") or [{}])[0]
        area = (((raw.get("nearest_area") or [{}])[0].get("areaName") or [{}])[0].get("value") or "")
        desc = ""
        for k in ("lang_zh", "weatherDesc"):
            v = cur.get(k)
            if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("value"):
                desc = str(v[0]["value"])
                break
        code = cur.get("weatherCode") or 0
        data = {
            "ok": True,
            "city": _city_zh(city) or city or _city_zh(qname) or _city_zh(area) or "自动定位",
            "source": "wttr",
            "lat": lat if has_ll else ip_lat,
            "lon": lon if has_ll else ip_lon,
            "temp": int(float(cur.get("temp_C") or 0)),
            "feels": int(float(cur.get("FeelsLikeC") or cur.get("temp_C") or 0)),
            "desc": desc or "未知",
            "code": int(float(code)),
            "fx": _fx_of(code, desc),
            "windy": 1 if (int(float(cur.get("windspeedKmph") or 0)) >= 18 or "风" in desc) else 0,
            "humidity": int(float(cur.get("humidity") or 0)),
            "wind": str(cur.get("windspeedKmph") or "0"),
            "winddir": str(cur.get("winddir16Point") or ""),
            "ts": int(now),
        }
        with _WX_LOCK:
            _WX_CACHE.update({"ts": now, "key": cache_key, "city": city, "data": data})
        return jsonify(data)
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:160])


# ---- 共享题库缓存 ----
@app.route("/api/cache", methods=["GET", "POST"])
def api_cache():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        action = (data.get("action") or "merge").strip()
        try:
            if action == "rescan":
                auto_import_tiku()
            merge_shared_cache()
        except Exception as e:
            return jsonify(ok=False, error=str(e)[:200], total=count_shared_cache())
    return jsonify(ok=True, total=count_shared_cache(), accounts=len(ACCOUNTS))


# ---- 作业中心：跨账号聚合 ----
@app.route("/api/homework/all")
def api_homework_all():
    out = []
    for s in list(ACCOUNTS.values()):
        with s.lock:
            items = list((s.hw or {}).get("items") or [])
            running = bool((s.hw or {}).get("running"))
            cur = (s.hw or {}).get("current") or ""
        for it in items:
            out.append({"uid": s.uid, "username": s.username, "label": s.label,
                        "id": str(it.get("id")), "title": it.get("title") or "",
                        "course": it.get("course") or "",
                        "status": it.get("status") or "unknown",
                        "running": running, "current": cur})
    out.sort(key=lambda x: (x["status"] == "done", x["course"], x["title"]))
    return jsonify(ok=True, items=out)


# ---- 环境自检 ----
def _probe_url(url, timeout=4):
    """能建立连接并拿到 HTTP 响应即视为连通（403/405 也算，说明服务可达）。"""
    import urllib.error
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return True, "HTTP %s" % getattr(r, "status", 200)
    except urllib.error.HTTPError as e:
        return True, "HTTP %s（服务可达）" % e.code
    except Exception as e:
        return False, str(e)[:70]


@app.route("/api/uninstall", methods=["POST"])
def api_uninstall():
    """调用安装目录下的卸载脚本；源码/便携运行时提示不可用"""
    import subprocess
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    bat = os.path.join(base, "uninstall.bat")
    if not os.path.isfile(bat):
        return jsonify(ok=False, error="当前为源码或便携版运行，请直接删除程序文件")
    try:
        subprocess.Popen(["cmd", "/c", bat], cwd=os.environ.get("TEMP") or base,
                         creationflags=0x08000000)
        return jsonify(ok=True, message="卸载程序已启动")
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:160])


@app.route("/api/selfcheck")
def api_selfcheck():
    import platform
    import tempfile
    items = []

    # 1 数据目录
    try:
        with tempfile.NamedTemporaryFile(dir=APP_DATA, prefix=".probe", delete=True) as f:
            f.write(b"ok")
            f.flush()
        items.append({"k": "dir", "label": "数据目录可写", "ok": True, "detail": APP_DATA})
    except Exception as e:
        items.append({"k": "dir", "label": "数据目录可写", "ok": False, "detail": str(e)[:80]})

    # 2 依赖
    deps = []
    for name in ("flask", "webview", "requests"):
        try:
            __import__(name)
            deps.append(name + " ✓")
        except Exception:
            deps.append(name + " ✗")
    items.append({"k": "deps", "label": "运行依赖", "ok": all("✗" not in d for d in deps),
                  "detail": " / ".join(deps)})

    # 3 网络
    ok_wx, dt_wx = _probe_url("https://wttr.in/?format=%t", timeout=6)
    if not ok_wx:
        ok_wx, dt_wx = _probe_url("https://wttr.in/?format=%t", timeout=6)
    items.append({"k": "net_wx", "label": "天气服务", "ok": ok_wx, "detail": dt_wx})
    ok_cx, dt_cx = _probe_url("https://mooc1.chaoxing.com")
    items.append({"k": "net_cx", "label": "学习通连通", "ok": ok_cx, "detail": dt_cx})

    # 4 WebView2
    paths = [os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\EdgeWebView\Application"),
             os.path.expandvars(r"%ProgramFiles%\Microsoft\EdgeWebView\Application"),
             os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\EdgeWebView\Application")]
    wv = next((p for p in paths if os.path.isdir(p) and os.listdir(p)), "")
    items.append({"k": "webview", "label": "WebView2 运行库", "ok": bool(wv),
                  "detail": wv or "未检测到（将回退系统浏览器）"})

    # 5 端口
    free = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            sk.bind(("127.0.0.1", 8899))
            free = True
    except Exception:
        free = False

    items.append({"k": "env", "label": "运行环境", "ok": True,
                  "detail": "%s · Python %s" % (platform.system(), platform.python_version())})
    return jsonify(ok=True, items=items)


# ---- 学习统计 / 成就 ----
STATS_PATH = os.path.join(APP_DATA, "stats.json")
_STATS_LOCK = threading.Lock()

ACHIEVEMENTS = [
    ("first", "初次托管", "完成第一次托管"),
    ("h10", "十小时", "累计托管满 10 小时"),
    ("h50", "五十小时", "累计托管满 50 小时"),
    ("d3", "连续三天", "连续 3 天使用"),
    ("d7", "连续一周", "连续 7 天使用"),
    ("c50", "五十章节", "累计完成 50 个章节"),
    ("c200", "两百章节", "累计完成 200 个章节"),
    ("multi", "多账号", "两个及以上账号托管过"),
]


def _load_stats():
    try:
        with open(STATS_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("sessions"), list):
            return d
    except Exception:
        pass
    return {"sessions": []}


def _save_stats(d):
    try:
        tmp = STATS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, STATS_PATH)
    except Exception:
        pass


def stats_add(uid, secs):
    """记录一次托管会话（用于今日托管 / 近 7 天 / 连续使用 / 成就）"""
    secs = int(secs or 0)
    if secs < 5:
        return
    with _STATS_LOCK:
        d = _load_stats()
        d["sessions"].append({"date": time.strftime("%Y-%m-%d"), "uid": uid,
                              "secs": secs, "ts": int(time.time())})
        d["sessions"] = d["sessions"][-8000:]
        _save_stats(d)


def _streak_days(days):
    from datetime import date, timedelta
    d = date.today()
    if days.get(d.isoformat(), 0) <= 0:
        d = d - timedelta(days=1)
    n = 0
    while days.get(d.isoformat(), 0) > 0:
        n += 1
        d = d - timedelta(days=1)
    return n


@app.route("/api/stats", methods=["GET", "POST"])
def api_stats():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        if (data.get("action") or "") == "clear":
            with _STATS_LOCK:
                _save_stats({"sessions": []})
            return jsonify(ok=True, msg="本地统计已清空")
        return jsonify(ok=False, error="未知操作")

    from datetime import date, timedelta
    d = _load_stats()
    days = {}
    uids = set()
    for it in d.get("sessions") or []:
        day = it.get("date") or ""
        if not day:
            continue
        days[day] = days.get(day, 0) + int(it.get("secs") or 0)
        if it.get("uid"):
            uids.add(it["uid"])
    today = date.today().isoformat()
    total = sum(days.values())
    week = []
    for i in range(6, -1, -1):
        day = (date.today() - timedelta(days=i)).isoformat()
        week.append({"d": day, "secs": days.get(day, 0)})

    chapters = 0
    try:
        from api import resume as resume_store
        chapters = int(resume_store.count_done())
    except Exception:
        chapters = 0

    accts = []
    for s in list(ACCOUNTS.values()):
        with s.lock:
            done = sum(int((v or {}).get("done") or 0) for v in s.course_progress.values())
            tot = sum(int((v or {}).get("total") or 0) for v in s.course_progress.values())
            running = s.running
        accts.append({"uid": s.uid, "username": s.username, "label": s.label,
                      "done": done, "total": tot, "running": running,
                      "pct": int(done * 100 / tot) if tot else 0})

    hours = total / 3600.0
    streak = _streak_days(days)
    got = {
        "first": total > 0,
        "h10": hours >= 10,
        "h50": hours >= 50,
        "d3": streak >= 3,
        "d7": streak >= 7,
        "c50": chapters >= 50,
        "c200": chapters >= 200,
        "multi": len(uids) >= 2,
    }
    return jsonify(ok=True, today=days.get(today, 0), total=total, week=week,
                   streak=streak, chapters=chapters, accounts=accts,
                   achievements=[{"id": k, "name": n, "desc": ds, "got": bool(got.get(k))}
                                 for k, n, ds in ACHIEVEMENTS])


# ---- 外观 / 提示音设置 ----
UI_DEFAULTS = {"wall": "aurora", "theme": "light", "blur": 22, "alpha": 46,
               "sound": True, "city": ""}


def load_ui():
    out = dict(UI_DEFAULTS)
    cfg = configparser.ConfigParser()
    try:
        cfg.read(GLOBAL_INI, encoding="utf-8")
    except Exception:
        pass
    if cfg.has_section("ui"):
        for k in list(out.keys()):
            v = cfg.get("ui", k, fallback=None)
            if v is not None:
                out[k] = v
    try:
        out["blur"] = max(0, min(40, int(float(out["blur"]))))
    except Exception:
        out["blur"] = 22
    try:
        out["alpha"] = max(10, min(95, int(float(out["alpha"]))))
    except Exception:
        out["alpha"] = 46
    out["sound"] = str(out.get("sound", "true")).lower() in ("1", "true", "yes", "on")
    out["theme"] = "dark" if str(out.get("theme")).lower() == "dark" else "light"
    return out


def save_ui(data):
    cur = load_ui()
    data = data or {}
    for k in list(cur.keys()):
        if k in data:
            cur[k] = data[k]
    cur["theme"] = "dark" if str(cur.get("theme")).lower() == "dark" else "light"
    try:
        cur["blur"] = max(0, min(40, int(float(cur["blur"]))))
        cur["alpha"] = max(10, min(95, int(float(cur["alpha"]))))
    except Exception:
        pass
    cfg = configparser.ConfigParser()
    try:
        cfg.read(GLOBAL_INI, encoding="utf-8")
    except Exception:
        pass
    if not cfg.has_section("ui"):
        cfg.add_section("ui")
    for k in ("wall", "theme", "blur", "alpha", "sound", "city"):
        cfg.set("ui", k, ("true" if cur[k] else "false") if k == "sound" else str(cur[k]))
    try:
        with open(GLOBAL_INI, "w", encoding="utf-8") as f:
            cfg.write(f)
    except Exception as e:
        return {"ok": False, "error": str(e)[:160], **load_ui()}
    return {"ok": True, **load_ui()}


@app.route("/api/ui", methods=["GET", "POST"])
def api_ui():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        return jsonify(save_ui(data))
    return jsonify(ok=True, **load_ui())


# ---- 定时开始 / 排队轮刷（global.ini [common]） ----
@app.route("/api/schedule", methods=["GET", "POST"])
def api_schedule():
    cfg = configparser.ConfigParser()
    try:
        cfg.read(GLOBAL_INI, encoding="utf-8")
    except Exception:
        pass
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        if not cfg.has_section("common"):
            cfg.add_section("common")
        if "start_at" in data:
            cfg.set("common", "start_at", (data.get("start_at") or "").strip()[:5])
        if "queue" in data:
            cfg.set("common", "queue", "true" if data.get("queue") else "false")
        try:
            with open(GLOBAL_INI, "w", encoding="utf-8") as f:
                cfg.write(f)
        except Exception as e:
            return jsonify(ok=False, error=str(e)[:160])
    start_at = cfg.get("common", "start_at", fallback="") if cfg.has_section("common") else ""
    queue = cfg.get("common", "queue", fallback="false") if cfg.has_section("common") else "false"
    return jsonify(ok=True, start_at=(start_at or "").strip(),
                   queue=(queue or "false").lower() == "true")


# ---- 关注作者门禁（与安卓一致：首次开始前引导一次） ----
GATE_PATH = os.path.join(APP_DATA, "gate.json")


def _gate_state():
    try:
        with open(GATE_PATH, "r", encoding="utf-8") as f:
            return bool((json.load(f) or {}).get("unlocked"))
    except Exception:
        return False


@app.route("/api/gate", methods=["GET", "POST"])
def api_gate():
    if request.method == "GET":
        return jsonify(ok=True, unlocked=_gate_state())
    data = request.get_json(force=True, silent=True) or {}
    if not data.get("unlocked"):
        return jsonify(ok=False, unlocked=_gate_state())
    try:
        with open(GATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"unlocked": True, "ts": int(time.time())}, f, ensure_ascii=False)
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:160], unlocked=_gate_state())
    return jsonify(ok=True, unlocked=True)


@app.route("/support-qr.png")
def support_qr():
    return send_file(resource_path("support-qr.png"), mimetype="image/png")


@app.route("/mapdata.js")
def mapdata_js():
    """中国地图 path + 城市经纬度（从安卓 ui_source 提取）"""
    return send_file(resource_path("mapdata.js"), mimetype="application/javascript")


@app.route("/font/<path:name>")
def font_asset(name):
    if os.path.splitext(name)[1].lower() not in (".woff2", ".otf", ".ttf"):
        return ("", 404)
    path = resource_path(os.path.join("font", os.path.basename(name)))
    if not os.path.isfile(path):
        return ("", 404)
    return send_file(path)


OPEN_ALLOW = ("douyin.com", "xunlei.com", "pan.xunlei.com", "bilibili.com", "github.com",
              "deepseek.com", "bigmodel.cn", "siliconflow.cn", "chaoxing.com",
              "xiaohongshu.com", "baidu.com")


@app.route("/api/open", methods=["POST"])
def api_open():
    """用系统默认浏览器打开直达链接（白名单域名），保证桌面端点得开。"""
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return jsonify(ok=False, error="只允许 http/https 链接")
    try:
        host = url.split("/")[2].lower().split(":")[0]
    except Exception:
        return jsonify(ok=False, error="链接格式不正确")
    if not any(host == d or host.endswith("." + d) for d in OPEN_ALLOW):
        return jsonify(ok=False, error="域名不在白名单：%s" % host)
    try:
        import webbrowser
        webbrowser.open(url)
        return jsonify(ok=True, opened=url)
    except Exception as e:
        return jsonify(ok=False, error=str(e)[:160])


# ===================== 启动 =====================
def find_port(preferred):
    for p in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("未找到可用端口")


def _tint_titlebar():
    """Windows 11：把原生标题栏染成浅紫，去掉窗口顶部那条黑边。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        pid = os.getpid()
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, _lparam):
            p = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and u32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        u32.EnumWindows(_cb, 0)
        caption = 0x00FEEEF3  # COLORREF 0x00BBGGRR -> #F3EEFE
        for h in found:
            v = ctypes.c_int(caption)
            dwm.DwmSetWindowAttribute(h, 35, ctypes.byref(v), ctypes.sizeof(v))
            z = ctypes.c_int(0)
            dwm.DwmSetWindowAttribute(h, 20, ctypes.byref(z), ctypes.sizeof(z))
    except Exception:
        pass


def _boot_post_start():
    """GUI 起来后异步上色：窗口句柄要等窗口真正创建。"""
    def _run():
        for _ in range(12):
            _tint_titlebar()
            time.sleep(0.3)
    threading.Thread(target=_run, daemon=True).start()


def main():
    port = find_port(8899)
    url = "http://127.0.0.1:%d" % port
    threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=port, threaded=True,
                               use_reloader=False, debug=False),
        daemon=True,
    ).start()
    try:
        import webview
        webview.create_window(
            "PRISM", url,
            width=1240, height=880, resizable=True, background_color="#f3eefe",
        )
        webview.start(_boot_post_start)
    except BaseException as exc:
        # 缺少 WebView2 运行库时退回系统默认浏览器，保证界面仍可用
        import webbrowser
        webbrowser.open(url)
        logger.warning(f'内置窗口启动失败({type(exc).__name__}: {exc})，已改用系统浏览器打开 {url}')
        while True:
            time.sleep(3600)
    # 窗口关闭后，确保所有 worker 子进程退出
    for s in list(ACCOUNTS.values()):
        stop_account(s)
    os._exit(0)


if __name__ == "__main__":
    load_meta()
    threading.Thread(target=merge_shared_cache, daemon=True).start()
    threading.Thread(target=auto_import_tiku, daemon=True).start()
    threading.Thread(target=_sched_worker, daemon=True).start()
    main()
