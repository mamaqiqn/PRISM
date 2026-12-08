# -*- coding: utf-8 -*-
"""断点续刷: 把已完成章节持久化到数据目录, 重启/中断后可跳过已完成部分。

存储位置: <CHAOXING_DATA_DIR>/resume.json
结构: {"courseId|clazzId": {"pointId": {"title": str, "ts": float}}}
"""
import json
import os
import threading
import time

_LOCK = threading.RLock()
_CACHE = {}
_CACHE_PATH = None


def _path(data_dir=None):
    base = data_dir or os.environ.get("CHAOXING_DATA_DIR") or os.getcwd()
    try:
        if not os.path.isdir(base):
            os.makedirs(base, exist_ok=True)
    except Exception:
        pass
    return os.path.join(base, "resume.json")


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save(path, data):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def course_key(course):
    return "%s|%s" % (course.get("courseId"), course.get("clazzId"))


def point_key(point):
    return str(point.get("id"))


def load(data_dir=None):
    global _CACHE, _CACHE_PATH
    path = _path(data_dir)
    with _LOCK:
        if _CACHE_PATH != path:
            _CACHE = _load(path)
            _CACHE_PATH = path
        return _CACHE


def is_done(course, point, data_dir=None):
    data = load(data_dir)
    with _LOCK:
        bucket = data.get(course_key(course)) or {}
        return point_key(point) in bucket


def mark_done(course, point, data_dir=None):
    data = load(data_dir)
    with _LOCK:
        bucket = data.setdefault(course_key(course), {})
        bucket[point_key(point)] = {"title": point.get("title") or "", "ts": time.time()}
        return _save(_path(data_dir), data)


def mark_undone(course, point, data_dir=None):
    data = load(data_dir)
    with _LOCK:
        bucket = data.get(course_key(course)) or {}
        if bucket.pop(point_key(point), None) is not None:
            return _save(_path(data_dir), data)
    return False


def clear(data_dir=None, course=None):
    data = load(data_dir)
    with _LOCK:
        if course is None:
            data.clear()
        else:
            data.pop(course_key(course), None)
        return _save(_path(data_dir), data)


def count_done(course=None, data_dir=None):
    data = load(data_dir)
    with _LOCK:
        if course is None:
            return sum(len(v or {}) for v in data.values())
        return len(data.get(course_key(course)) or {})


def summary(data_dir=None):
    data = load(data_dir)
    with _LOCK:
        return {k: len(v or {}) for k, v in data.items()}