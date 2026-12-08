# -*- coding: utf-8 -*-
"""题库文件导入：把 JSON / CSV / TXT 里的「题目 -> 答案」并入共享题库缓存。

共享缓存由工作进程通过环境变量 CHAOXING_SHARED_CACHE 指向, 与 api.answer.CacheDAO
使用的格式一致（普通题目键 + 归一化键前缀 n:）。
"""
import csv
import io
import json
import os

NORM_PREFIX = "n:"


def normalize(text):
    try:
        from api.answer import normalize_question
        return normalize_question(text)
    except Exception:
        out = []
        for ch in str(text or ""):
            if ch.isalnum() or "\u4e00" <= ch <= "\u9fff":
                out.append(ch.lower())
        return "".join(out)


def _clean(value):
    return str(value or "").strip().replace("\r", "")


def _from_json(text):
    data = json.loads(text)
    pairs = []
    if isinstance(data, dict):
        for q, a in data.items():
            pairs.append((q, a))
    elif isinstance(data, list):
        for row in data:
            if isinstance(row, dict):
                q = row.get("question") or row.get("q") or row.get("题目") or row.get("title")
                a = row.get("answer") or row.get("a") or row.get("答案")
                if q and a:
                    pairs.append((q, a))
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                pairs.append((row[0], row[1]))
    return pairs


def _from_csv(text):
    pairs = []
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if len(row) >= 2:
            pairs.append((row[0], row[1]))
    return pairs


def _from_txt(text):
    """支持三种常见写法：
    1) 题目<TAB>答案
    2) 题目|答案
    3) 题目一行, 随后出现「答案：xxx」一行
    """
    pairs = []
    pending = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if "\t" in line:
            q, a = line.split("\t", 1)
            pairs.append((q, a))
            pending = ""
            continue
        if "|" in line and line.count("|") == 1:
            q, a = line.split("|", 1)
            if _clean(a):
                pairs.append((q, a))
                pending = ""
                continue
        low = line.replace(" ", "")
        for mark in ("答案：", "答案:", "答案为：", "答案为:", "答:"):
            if low.startswith(mark):
                if pending:
                    pairs.append((pending, line.split(mark, 1)[1] if mark in line else
                                  line[line.find("：") + 1:]))
                pending = ""
                break
        else:
            if len(line) >= 4:
                pending = line
    return pairs


def parse_file(path):
    if not path or not os.path.isfile(path):
        raise RuntimeError("题库文件不存在")
    ext = os.path.splitext(path)[1].lower()
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        text = f.read()
    if ext == ".json":
        pairs = _from_json(text)
    elif ext in (".csv", ".tsv"):
        pairs = _from_csv(text)
    else:
        pairs = _from_txt(text)
    out = []
    for q, a in pairs:
        q, a = _clean(q), _clean(a)
        if q and a:
            out.append((q, a))
    return out


def merge_into_cache(pairs, cache_path):
    data = {}
    if cache_path and os.path.isfile(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    added = 0
    for q, a in pairs:
        if data.get(q) != a:
            data[q] = a
            added += 1
        norm = normalize(q)
        if norm:
            key = NORM_PREFIX + norm
            if data.get(key) != a:
                data[key] = a
    if cache_path:
        parent = os.path.dirname(cache_path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        tmp = cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, cache_path)
    plain = len([k for k in data if not k.startswith(NORM_PREFIX)])
    return {"added": added, "total": plain}


def import_file(path, cache_path):
    pairs = parse_file(path)
    if not pairs:
        raise RuntimeError("没有解析到题目，请检查文件格式（题目与答案需成对）")
    res = merge_into_cache(pairs, cache_path)
    res["parsed"] = len(pairs)
    return res