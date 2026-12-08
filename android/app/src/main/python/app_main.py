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


APP_DATA = os.environ.get("CHAOXING_DATA_DIR") or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "chaoxing")
os.makedirs(APP_DATA, exist_ok=True)

# ---------------- worker 子进程模式 ----------------
import queue as _queue
import traceback as _traceback

# Chaquopy: 由 Java 调用 start_server()，不经过命令行
# ---------------- 工作进程（线程版，安卓无法 fork 子进程） ----------------
class _LineWriter:
    def __init__(self, q):
        self.q = q
    def write(self, data):
        if not data:
            return 0
        for line in str(data).splitlines():
            self.q.put(line)
        return len(data)
    def flush(self):
        pass
    def isatty(self):
        return False

def _attach_log_sink(q):
    """把 loguru 日志按行推进队列，返回 sink id（失败返回 None）。"""
    try:
        from loguru import logger as _lg

        def _sink(message):
            try:
                text = str(message)
            except Exception:
                return
            for ln in text.splitlines():
                q.put(ANSI_RE.sub('', ln))

        return _lg.add(_sink, level="INFO", colorize=False)
    except Exception:
        return None


def _detach_log_sink(sink_id):
    if sink_id is None:
        return
    try:
        from loguru import logger as _lg

        _lg.remove(sink_id)
    except Exception:
        pass


class LocalProc:
    """模拟 subprocess.Popen：在子线程里跑 main.main()，stdout 按行流出。"""
    def __init__(self, cmd):
        self._q = _queue.Queue()
        self.rc = None
        self._stop = threading.Event()
        def run():
            old_out, old_err = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = _LineWriter(self._q)
            argv_old = list(sys.argv)
            try:
                cfg = "config.ini"
                if "-c" in cmd:
                    cfg = cmd[cmd.index("-c") + 1]
                import main as _worker
                # worker 的进度全部走 loguru，而 loguru 的 handler 绑的是原始 stderr，
                # 替换 sys.stderr 对它无效（安卓无子进程，队列永远收不到行）。
                # 这里额外挂一个把日志推进队列的 sink，读取线程才能真正拿到进度。
                sink_id = _attach_log_sink(self._q)
                sys.argv = ["main", "-c", cfg]
                try:
                    self.rc = _worker.main() or 0
                except SystemExit as e:
                    self.rc = e.code if isinstance(e.code, int) else 0
                except BaseException:
                    _traceback.print_exc()
                    self.rc = 1
            finally:
                sys.argv = argv_old
                sys.stdout, sys.stderr = old_out, old_err
                _detach_log_sink(locals().get("sink_id"))
                self._q.put(None)
        self.stdout = self._iter()
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
    def _iter(self):
        while True:
            line = self._q.get()
            if line is None:
                return
            yield line + chr(10)
    def poll(self):
        return None if self._thread.is_alive() else (self.rc if self.rc is not None else 0)
    def terminate(self):
        try:
            from api import ctl
            ctl.request_stop()
        except BaseException:
            pass
        return True
    def wait(self, timeout=None):
        self._thread.join(timeout)
        return self.poll()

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
RUN_LOCK = threading.Lock()   # v3.21 全局只允许一门课程在刷
WATCH_STATE = {}              # uid -> {"sig", "ts"} 卡死检测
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
        self.stop_by_user = False   # v3.21 手动停止时不自动重连
        self.restart_tries = 0      # v3.21 断线自动重连次数
        self.stage = ""              # 启动阶段文案：登录/读取课程/读取章节…
        self.run_started = 0.0       # 本轮开始时间，用于界面显示已运行秒数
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
                "stage": self.stage,
                "elapsed": int(time.time() - self.run_started) if (self.running and self.run_started) else 0,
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
    # 界面进度把「已完成 / 已跳过 / 图标已完成」都算作已处理，
    # 否则整门课都是图标已完成时进度条会一直停在 0%，看起来像没在刷
    finished = done + skip + icon
    cp["done_raw"] = done
    cp["done"] = finished
    cp["skip"] = skip
    cp["fail"] = fail
    cp["icon"] = icon
    cp["unverified"] = unverified
    cp["total"] = total
    cp["pct"] = round(finished / total * 100) if total else 0
    jobs_total = sum(_safe_int(c.get("j", 1)) for c in chs)
    jobs_done = sum(_safe_int(c.get("j", 1)) for c in chs if c.get("s") == "done")
    cp["jobs_total"] = jobs_total
    cp["jobs_done"] = jobs_done
    return cp


# ---------------- 全局默认配置 ----------------
def load_global():
    g = {"speed": 2.0, "jobs": 3, "quiz_only": False, "auto_check": True, "api_key": "",
         "start_at": "", "queue": False,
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
        g["start_at"] = (cfg.get("common", "start_at", fallback="") or "").strip()
        g["queue"] = (cfg.get("common", "queue", fallback="false") or "false").lower() == "true"
    if cfg.has_section("tiku"):
        g["api_key"] = cfg.get("tiku", "key", fallback="") or ""
        g["endpoint"] = cfg.get("tiku", "endpoint", fallback=TIKU_DEFAULTS["endpoint"]) or TIKU_DEFAULTS["endpoint"]
        g["model"] = cfg.get("tiku", "model", fallback=TIKU_DEFAULTS["model"]) or TIKU_DEFAULTS["model"]
    return g


def save_global(g):
    cfg = configparser.ConfigParser()
    cfg.add_section("common")
    try:
        speed = max(1.0, min(4.0, float(g.get("speed", 2))))
    except Exception:
        speed = 2.0
    try:
        jobs = max(1, min(10, int(g.get("jobs", 3))))
    except Exception:
        jobs = 3
    cfg.set("common", "speed", str(speed))
    cfg.set("common", "jobs", str(jobs))
    cfg.set("common", "quiz_only", "true" if g.get("quiz_only") else "false")
    cfg.set("common", "auto_check", "true" if g.get("auto_check", True) else "false")
    cfg.set("common", "start_at", str(g.get("start_at") or "").strip())
    cfg.set("common", "queue", "true" if g.get("queue") else "false")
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
        "start_at": g.get("start_at", ""),
        "queue": bool(g.get("queue")),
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
    if "start_at" in data:
        g["start_at"] = (data.get("start_at") or "").strip()
    if "queue" in data:
        g["queue"] = bool(data.get("queue"))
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
    """在当前进程内登录并返回 Chaoxing 实例（调用方需持有 LIST_LOCK）

    v3.1：先用本地 cookie 复用登录（避免频繁触发滑块/风控），失败再走完整登录；
    每次失败都有日志，便于「运行日志」里定位是密码、验证码还是网络问题。
    """
    from api.base import Chaoxing, Account
    from api.answer import Tiku
    last = ""
    for use_cookie in (True, False):
        try:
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
            state = cx.login(login_with_cookies=use_cookie) or {}
            if state.get("status"):
                print("[login] ok cookie=%s user=%s" % (use_cookie, s.username))
                return cx
            last = str(state.get("msg") or "登录返回为空")
            print("[login] fail cookie=%s msg=%s" % (use_cookie, last))
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
            print("[login] error cookie=%s %s" % (use_cookie, last))
        time.sleep(0.8)
    raise RuntimeError("登录失败：%s" % (last or "未知原因"))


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
    """v3.22：每个账号同一时间只刷一门；不同账号可同时各刷一门。"""
    ids = [str(x) for x in (course_ids or []) if str(x).strip()][:1]
    if not ids:
        raise RuntimeError("请先选择要刷的课程")
    with RUN_LOCK:
        return _start_account_locked(s, password, ids, overrides, chapter_map)


def _start_account_locked(s, password, course_ids, overrides, chapter_map=None):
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
        # 先把已选课程预置到进度里：worker 登录/解析章节需要时间，
        # 这期间界面也能显示课程名与“正在登录…”，不会只剩一条空进度条
        titles = {str(c.get("id")): c.get("title", str(c.get("id"))) for c in s.courses}
        for cid in s.selected:
            # 章节任务数量要等 worker 的 INIT 才能确定；这里先只放课程名，
            # 避免用缓存里的 33 个章节点冒充 worker 实际的 20 个任务，导致永远 0/33
            s.course_progress[cid] = {
                "title": titles.get(cid, cid), "total": 0, "done": 0, "finished": 0,
                "chapter": "正在登录并读取课程…", "pct": 0,
                "skip": 0, "fail": 0, "seed": True, "chapters": [],
            }
        s.stop_by_user = False
        s.stage = "正在启动刷课…"
        s.run_started = time.time()
        s.last_error = ""
        env = dict(os.environ)
        env["CHAOXING_DATA_DIR"] = s.data_dir
        env["CHAOXING_SHARED_CACHE"] = SHARED_CACHE
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        # 安卓没有子进程/独立工作目录：必须传绝对配置路径，否则 worker 读不到账号密码
        cmd = ["worker", "-c", s.config_path]
        proc = LocalProc(cmd)
        s.proc = proc
        s.running = True
    threading.Thread(target=reader_account, args=(s.uid, proc), daemon=True).start()


def reader_account(uid, proc):
    s = ACCOUNTS.get(uid)
    if s is None:
        return
    try:
        for line in proc.stdout:
            t = ANSI_RE.sub("", line.rstrip("\r\n"))
            with s.lock:
                stage = ""
                if "正在尝试登录" in t:
                    stage = "正在登录学习通…"
                elif "登录成功" in t:
                    stage = "登录成功，正在读取课程…"
                elif "正在读取课程章节" in t:
                    stage = "正在读取章节列表…"
                elif "课程列表过滤完毕" in t:
                    stage = "正在准备任务…"
                if stage:
                    s.stage = stage
                    for cp in s.course_progress.values():
                        if cp.get("seed") and cp.get("done", 0) == 0:
                            cp["chapter"] = stage
                            cp["updated"] = now_text()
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
                    if cp.get("seed"):
                        cp["chapters"] = []
                    cp["seed"] = False
                    cp["total"] = total
                    cp["chapter"] = "正在开始任务…"
                    cp["updated"] = now_text()
                    s.stage = "刷课进行中"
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
                    cp["total"] = total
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
        _retry_ids = []
        _retry_pw = ""
        with s.lock:
            s.running = False
            _finished = bool(s.course_progress) and all(
                (cp.get("total") or 0) > 0 and (cp.get("done") or 0) >= (cp.get("total") or 0)
                for cp in s.course_progress.values())
            if rc not in (0, None):
                s.last_error = s.last_error or ("进程异常退出（码 %s）" % rc)
            if rc not in (0, None) and not _finished and not s.stop_by_user:
                s.restart_tries = int(getattr(s, "restart_tries", 0) or 0) + 1
                if s.restart_tries <= 6:
                    _retry_ids = list(s.selected)
                    _retry_pw = read_saved_password(s)
                    s.last_error = "断线，%d 秒后自动重连（第 %d 次）" % (8, s.restart_tries)
                else:
                    s.last_error = "多次断线重启失败，请检查网络后手动重新开始"
            else:
                s.restart_tries = 0
        if _retry_ids and _retry_pw:
            def _pending_restart(u=s, pw=_retry_pw, ids=_retry_ids):
                time.sleep(8)
                with u.lock:
                    if u.stop_by_user:
                        return
                try:
                    start_account(u, pw, ids[:1], {})
                    with u.lock:
                        u.stage = "断线重连中（第 %d 次）" % int(getattr(u, "restart_tries", 1) or 1)
                except Exception as e:
                    with u.lock:
                        u.last_error = "自动重连失败：%s" % str(e)[:120]
            threading.Thread(target=_pending_restart, daemon=True).start()


def _watchdog():
    """v3.21：进程还活着但长时间（>8 分钟）无进度 → 杀掉，交给重连逻辑重启。"""
    while True:
        time.sleep(20)
        try:
            for s in list(ACCOUNTS.values()):
                with s.lock:
                    if not s.running:
                        WATCH_STATE.pop(s.uid, None)
                        continue
                    proc = s.proc
                    alive = proc is not None and proc.poll() is None
                    done = sum((cp.get("done") or 0) for cp in s.course_progress.values())
                    sig = (s.stage or "", done)
                st = WATCH_STATE.setdefault(s.uid, {"sig": None, "ts": time.time()})
                if sig != st.get("sig"):
                    st["sig"] = sig
                    st["ts"] = time.time()
                if not alive:
                    continue
                if time.time() - st.get("ts", 0) > 480:
                    st["ts"] = time.time()
                    try:
                        with s.lock:
                            s.last_error = "长时间无进度，自动重启中…"
                            p = s.proc
                            if p is not None and p.poll() is None:
                                p.terminate()
                    except Exception:
                        pass
        except Exception:
            pass


def stop_account(s):
    with s.lock:
        s.stop_by_user = True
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
        print("[load] start uid=%s user=%s" % (uid, s.username))
        courses = login_and_list_account(s, p)
        with s.lock:
            s.courses = [{"id": str(c["courseId"]), "title": c["title"]} for c in courses]
            valid = {str(c["courseId"]) for c in courses}
            s.selected = [x for x in s.selected if x in valid]
            s.course_progress = {k: v for k, v in s.course_progress.items() if k in valid}
            s.chapter_map = {k: v for k, v in s.chapter_map.items() if k in valid}
            s.chapter_cache = {k: v for k, v in s.chapter_cache.items() if k in valid}
            s.last_error = ""
        if not s.courses:
            print("[load] empty uid=%s" % uid)
            return jsonify(ok=False, code="empty",
                           error="登录成功但没有读到课程，请确认该账号本学期已选课、且已绑定学校")
        print("[load] ok uid=%s n=%d" % (uid, len(s.courses)))
        return jsonify(ok=True, courses=s.courses, selected=s.selected)
    except Exception as e:
        msg = str(e)[:600]
        low = msg.lower()
        if ("验证" in msg) or ("滑块" in msg) or ("captcha" in low) or ("verify" in low) or ("verif" in low):
            code = "need_verify"
        elif ("timeout" in low) or ("timed out" in low) or ("connect" in low) or ("ssl" in low) or ("网络" in msg) or ("unreachable" in low):
            code = "network"
        elif ("登录失败" in msg) or ("password" in low) or ("密码" in msg):
            code = "login"
        else:
            code = "error"
        try:
            s.last_error = msg
        except Exception:
            pass
        print("[load] fail uid=%s code=%s msg=%s" % (uid, code, msg))
        return jsonify(ok=False, code=code, error=msg)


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
        # 界面已取消勾选/章节选择：未指定课程时默认该账号全部课程
        with s.lock:
            ids = [str(c.get("id")) for c in (s.courses or []) if str(c.get("id") or "").strip()]
    ids = [str(x) for x in (ids or []) if str(x).strip()]
    if not ids:
        return jsonify(ok=False, error="该账号还没有课程，请先点「加载课程」")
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


# ---------------- 今日天气（开箱即用，无需配置） ----------------
CITY_ZH = {
    "beijing": "北京", "shanghai": "上海", "tianjin": "天津", "chongqing": "重庆",
    "guangzhou": "广州", "shenzhen": "深圳", "wuhan": "武汉", "hangzhou": "杭州",
    "nanjing": "南京", "chengdu": "成都", "xian": "西安", "xi'an": "西安",
    "suzhou": "苏州", "changsha": "长沙", "zhengzhou": "郑州", "jinan": "济南",
    "qingdao": "青岛", "dalian": "大连", "shenyang": "沈阳", "harbin": "哈尔滨",
    "changchun": "长春", "shijiazhuang": "石家庄", "taiyuan": "太原", "hefei": "合肥",
    "fuzhou": "福州", "xiamen": "厦门", "nanchang": "南昌", "kunming": "昆明",
    "guiyang": "贵阳", "nanning": "南宁", "haikou": "海口", "lanzhou": "兰州",
    "xining": "西宁", "yinchuan": "银川", "urumqi": "乌鲁木齐", "lhasa": "拉萨",
    "hohhot": "呼和浩特", "huhehaote": "呼和浩特", "ningbo": "宁波", "wenzhou": "温州",
    "wuxi": "无锡", "foshan": "佛山", "dongguan": "东莞", "zhuhai": "珠海",
    "luoyang": "洛阳", "baoding": "保定", "nanchangshi": "南昌", "wulumuqi": "乌鲁木齐",
}

_WX_LOCK = threading.Lock()
_WX_CACHE = {"ts": 0, "city": "", "data": {}}


def _fx_of(code):
    """把 wttr.in 的 weatherCode 归类成背景特效类型。"""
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
    if c in (179, 227, 230, 323, 326, 329, 332, 335, 338, 368, 371):
        return "snow"
    if c >= 176:
        return "rain"
    return "cloud"


@app.route("/api/weather")
def api_weather():
    city = (request.args.get("city") or "").strip()
    now = time.time()
    with _WX_LOCK:
        if _WX_CACHE["data"] and (now - _WX_CACHE["ts"] < 900) and (_WX_CACHE["city"] == city):
            return jsonify(_WX_CACHE["data"])
    try:
        import urllib.request
        import urllib.parse
        q = urllib.parse.quote(city) if city else ""
        url = "https://wttr.in/%s?format=j1&lang=zh" % q
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8.4.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=9) as r:
            raw = json.loads(r.read().decode("utf-8", "ignore") or "{}")
        cur = (raw.get("current_condition") or [{}])[0]
        area = (((raw.get("nearest_area") or [{}])[0].get("areaName") or [{}])[0].get("value") or "")
        desc = ""
        for k in ("lang_zh", "weatherDesc"):
            v = cur.get(k)
            if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("value"):
                desc = str(v[0]["value"])
                break
        code = cur.get("weatherCode") or 0
        raw_city = (area or city or "").strip()
        zh = ""
        if city and re.search(r"[\u4e00-\u9fa5]", city):
            zh = city
        elif raw_city and re.search(r"[\u4e00-\u9fa5]", raw_city):
            zh = raw_city
        elif raw_city:
            zh = CITY_ZH.get(raw_city.lower(), "")
        data = {
            "ok": True,
            "city": zh or "当前位置",
            "temp": int(float(cur.get("temp_C") or 0)),
            "feels": int(float(cur.get("FeelsLikeC") or cur.get("temp_C") or 0)),
            "desc": desc or "未知",
            "code": int(float(code)),
            "fx": _fx_of(code),
            "humidity": int(float(cur.get("humidity") or 0)),
            "wind": str(cur.get("windspeedKmph") or "0"),
            "winddir": str(cur.get("winddir16Point") or ""),
            "ts": int(now),
        }
        with _WX_LOCK:
            _WX_CACHE.update({"ts": now, "city": city, "data": data})
        print("[weather] ok %s %s℃ %s fx=%s" % (data["city"], data["temp"], data["desc"], data["fx"]))
        return jsonify(data)
    except Exception as e:
        print("[weather] fail %r" % (e,))
        return jsonify(ok=False, error=str(e)[:200])


# ---------------- 关注作者门禁 ----------------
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
        return jsonify(ok=False, error=str(e)[:200])
    print("[gate] unlocked")
    return jsonify(ok=True, unlocked=True)


@app.route("/api/state")
def api_state():
    with META_LOCK:
        return jsonify(accounts=[s.snapshot() for s in ACCOUNTS.values()],
                       cache={"total": CACHE_STAT["total"], "merged": CACHE_STAT["merged"]})


@app.route("/api/start_all", methods=["POST"])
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
    return jsonify(results=results)


@app.route("/api/stop_all", methods=["POST"])
def api_stop_all():
    for s in list(ACCOUNTS.values()):
        try:
            stop_account(s)
        except Exception:
            pass
    return jsonify(ok=True)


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


def start_server(port=None):
    """由 Java 调用：起 Flask 服务并返回端口号。"""
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    p = int(port or find_port(8899))
    t = threading.Thread(target=lambda: app.run(host="127.0.0.1", port=p, threaded=True,
                                                use_reloader=False, debug=False), daemon=True)
    t.start()
    for _ in range(80):
        time.sleep(0.15)
        try:
            import socket
            s = socket.create_connection(("127.0.0.1", p), timeout=0.5)
            s.close()
            break
        except BaseException:
            continue
    load_meta()
    threading.Thread(target=merge_shared_cache, daemon=True).start()
    threading.Thread(target=auto_import_tiku, daemon=True).start()
    threading.Thread(target=_sched_worker, daemon=True).start()
    threading.Thread(target=_watchdog, daemon=True).start()
    return p


def main():
    port = find_port(8899)
    url = "http://127.0.0.1:%d" % port
    threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=port, threaded=True,
                               use_reloader=False, debug=False),
        daemon=True,
    ).start()
    import webview
    webview.create_window(
        "超星学习通 · 刷课助手（多账号）", url,
        width=1080, height=820, resizable=True, background_color="#0a0e1a",
    )
    webview.start()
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
