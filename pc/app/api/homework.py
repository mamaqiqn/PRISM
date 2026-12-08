# -*- coding: utf-8 -*-
"""课程「作业」自动完成。

流程：
1. 打开课程作业页（mooc2 课程页 pageHeader=6 的作业栏目），解析作业条目；
2. 跳过已完成 / 待批阅的作业；
3. 逐条打开作业作答页，按题库（含导入题库、AI）作答并提交；
4. 记录结果，失败不中断刷课主流程。

说明：学习通作业与章节测验共用 work 体系（/mooc-ans/api/work 读取、addStudentWorkNew 提交），
但作业是课程级任务，参数来自作业页链接本身，因此这里直接从链接里取参数，不依赖章节上下文。
"""
import json
import random
import re
import time

from api.base import StudyResult, build_submit_fields, random_answer, _html_to_text
from api.decode import decode_questions_info
from api.logger import logger

try:
    from bs4 import BeautifulSoup
except Exception:  # 允许无 bs4 时退回正则
    BeautifulSoup = None

WORK_LIST_PAGES = ("6", "5", "7", "4")

_WORK_LINK_RE = re.compile(r"""href=["']([^"']*(?:work|homework)[^"']*workId=\d+[^"']*)["']""", re.I)
_TITLE_RE = re.compile(r">([^<]{2,80})<")


def _abs_url(base, href):
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return "https://mooc2-ans.chaoxing.com" + href
    return base.rstrip("/") + "/" + href.lstrip("/")


def _parse_params(url):
    out = {}
    for k, v in re.findall(r"[?&]([A-Za-z0-9_]+)=([^&#]*)", url):
        out[k] = v
    return out


def _status_of(text):
    t = _html_to_text(text or "")
    if any(k in t for k in ("待批阅", "待批改", "已提交", "已完成", "已批阅")):
        return "done"
    if any(k in t for k in ("未提交", "待完成", "未开始", "去完成", "开始答题")):
        return "todo"
    return "unknown"


def list_homeworks(chaoxing, course):
    """返回 [{title,url,status,work_id}]；解析不到时返回空列表。"""
    session = chaoxing.get_session() if hasattr(chaoxing, "get_session") else None
    if session is None:
        try:
            from api.base import SessionManager
            session = SessionManager.get_session()
        except Exception:
            return []
    cid = str(course.get("courseId"))
    clazz = str(course.get("clazzId"))
    cpi = str(course.get("cpi"))
    for page in WORK_LIST_PAGES:
        url = ("https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu"
               "?courseid=%s&clazzid=%s&cpi=%s&pageHeader=%s&t=%d"
               % (cid, clazz, cpi, page, int(time.time() * 1000)))
        try:
            resp = session.get(url, timeout=20)
        except Exception as exc:
            logger.warning(f"读取作业列表失败(page={page}): {exc}")
            continue
        html = resp.text or ""
        links = []
        seen = set()
        for m in _WORK_LINK_RE.finditer(html):
            href = m.group(1)
            work_id = _parse_params(href).get("workId") or ""
            if not work_id or work_id in seen:
                continue
            seen.add(work_id)
            start = max(0, m.start() - 400)
            ctx = html[start:m.end() + 400]
            title = ""
            tm = _TITLE_RE.search(ctx)
            if tm:
                title = _html_to_text(tm.group(1)).strip()
            links.append({
                "title": title or ("作业 %s" % work_id),
                "url": _abs_url(url, href),
                "work_id": work_id,
                "status": _status_of(ctx),
            })
        if links:
            logger.info(f"课程 {course.get('title')} 作业列表: {len(links)} 条")
            return links
    logger.warning(f"课程 {course.get('title')} 未解析到作业列表（可能是页面结构调整或该课程没有作业）")
    return []


def _fill_answers(chaoxing, questions, origin_html):
    """按题库作答；返回 (questions, 命中数, 总题数)。"""
    items = questions.get("questions") or []
    if not items:
        return questions, 0, 0
    answers = []
    try:
        answers = chaoxing.tiku.query_all(items, query_delay=0)
    except Exception as exc:
        logger.warning("作业题库查询失败: %s", exc)
    if not isinstance(answers, list) or len(answers) != len(items):
        answers = (list(answers) if isinstance(answers, list) else []) + [None] * len(items)
        answers = answers[:len(items)]
    hit = 0
    for q, res in zip(items, answers):
        answer = ""
        if res:
            hit += 1
            if q.get("type") in ("single", "multiple", "judgement"):
                answer = _pick_option(q, res)
            else:
                answer = str(res).strip()
        if not answer:
            answer = random_answer(q.get("options") or "", q.get("type") or "")
        q.setdefault("answerField", {})["answer%s" % q["id"]] = answer
    return questions, hit, len(items)


def _pick_option(q, res):
    """根据题库答案文本匹配选项字母。"""
    import difflib
    text = str(res).strip()
    options = [o for o in re.split(r"[\n|]+", q.get("options") or "") if o.strip()]
    if not options:
        return text[:1] if len(text) == 1 else text
    if q.get("type") == "multiple":
        letters = []
        for part in re.split(r"[,，;；\s]+", text):
            if not part:
                continue
            best = difflib.get_close_matches(part, options, n=1, cutoff=0.5)
            if best:
                letters.append(best[0][:1])
        return "".join(sorted(set(letters))) or options[0][:1]
    if q.get("type") == "judgement":
        low = text.lower()
        if low in ("对", "正确", "true", "√", "是", "1", "t"):
            return "true"
        if low in ("错", "错误", "false", "×", "否", "0", "f"):
            return "false"
    best = difflib.get_close_matches(text, options, n=1, cutoff=0.5)
    if best:
        return best[0][:1]
    return options[0][:1]


def _submit(session, chaoxing, questions, origin_html):
    questions, hit, total = _fill_answers(chaoxing, questions, origin_html)
    if total and hit / float(total) < 0.5:
        return None, f"题库仅命中 {hit}/{total}，为避免乱答低分跳过"
    questions.update(build_submit_fields(questions.get("questions") or [], save_only=False))
    questions.pop("questions", None)
    resp = session.post("https://mooc1.chaoxing.com/mooc-ans/work/addStudentWorkNew",
                        data=questions, timeout=30,
                        headers={"X-Requested-With": "XMLHttpRequest",
                                 "Referer": "https://mooc1.chaoxing.com/mooc-ans/work/doHomeWorkNew",
                                 "Origin": "https://mooc1.chaoxing.com"})
    if resp.status_code != 200:
        return False, "HTTP %s" % resp.status_code
    try:
        data = resp.json()
    except Exception:
        return False, "返回非 JSON"
    ok = bool(data.get("status"))
    return ok, str(data.get("msg") or "")


def _do_one(session, chaoxing, item):
    resp = session.get(item["url"], timeout=30)
    html = resp.text or ""
    if "该作业已提交" in html or "已批阅" in html:
        return StudyResult.SUCCESS
    questions = decode_questions_info(html)
    if not questions.get("questions"):
        logger.warning(f"作业 {item.get('title')} 未解析到题目（可能已提交或页面结构变化）")
        return StudyResult.UNKNOWN
    ok, msg = _submit(session, chaoxing, questions, html)
    if ok is None:
        logger.warning(f"作业 {item.get('title')} 未提交: {msg}")
        return StudyResult.UNKNOWN
    if ok:
        logger.info(f"作业 {item.get('title')} 提交成功: {msg}")
        return StudyResult.SUCCESS
    logger.warning(f"作业 {item.get('title')} 提交失败: {msg}")
    return StudyResult.ERROR


def run_homework(chaoxing, courses, config, data_dir=None):
    """对勾选了「做作业」的课程执行作业。返回统计 dict。"""
    hw_map = config.get("homework_map") or {}
    if not hw_map:
        return {"total": 0, "done": 0, "fail": 0, "skip": 0}
    if not getattr(chaoxing, "tiku", None) or getattr(chaoxing.tiku, "DISABLE", False):
        logger.warning("未配置题库/API Key，跳过作业（避免乱答）")
        return {"total": 0, "done": 0, "fail": 0, "skip": 0}
    try:
        from api.base import SessionManager
        session = SessionManager.get_session()
    except Exception as exc:
        logger.error(f"作业模块初始化失败: {exc}")
        return {"total": 0, "done": 0, "fail": 0, "skip": 0}
    stats = {"total": 0, "done": 0, "fail": 0, "skip": 0}
    for course in courses or []:
        cid = str(course.get("courseId"))
        if not hw_map.get(cid):
            continue
        logger.info(f"开始处理课程作业: {course.get('title')}")
        items = list_homeworks(chaoxing, course)
        stats["total"] += len(items)
        for item in items:
            if item.get("status") == "done":
                stats["skip"] += 1
                logger.info(f"作业已完成, 跳过: {item.get('title')}")
                continue
            try:
                res = _do_one(session, chaoxing, item)
            except Exception as exc:
                logger.error(f"作业处理异常 {item.get('title')}: {exc}")
                res = StudyResult.ERROR
            if res == StudyResult.SUCCESS:
                stats["done"] += 1
            elif res == StudyResult.UNKNOWN:
                stats["skip"] += 1
            else:
                stats["fail"] += 1
            time.sleep(random.uniform(1.2, 2.4))
    logger.info(f"[PROGRESS_HOMEWORK] {json.dumps(stats, ensure_ascii=False)}")
    return stats