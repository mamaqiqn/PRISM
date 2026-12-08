# -*- coding: utf-8 -*-
"""独立作业服务：与刷课解耦，可单独扫描、单独执行、随时停止。

作业来源是老师在课程里布置的课程作业（学习通课程页「作业」栏目的列表），
不是章节点自带的章节测验。
"""
import threading
import time

from api import homework as hw
from api.logger import logger


def scan(cx, courses, stop_event=None):
    """登录后逐门课抓作业列表，返回 [{id,title,cid,course,status,url}]"""
    out = []
    for course in courses or []:
        if stop_event is not None and stop_event.is_set():
            break
        cid = str(course.get("courseId") or course.get("id") or "")
        title = course.get("title") or cid
        try:
            items = hw.list_homeworks(cx, course)
        except Exception as exc:
            logger.warning(f'课程 {title} 作业列表读取失败: {exc}')
            items = []
        for it in items:
            out.append({
                "id": "%s:%s" % (cid, it.get("work_id")),
                "work_id": it.get("work_id"),
                "cid": cid,
                "course": title,
                "title": it.get("title") or ("作业 %s" % it.get("work_id")),
                "status": it.get("status") or "unknown",
                "url": it.get("url") or "",
            })
        time.sleep(0.4)
    return out


def run(items, get_session, tiku, stop_event, on_progress=None):
    """执行作业；items 为 scan 返回的子集。

    返回 (done, skipped, failed) 三个计数。
    """
    session = get_session()
    done = skipped = failed = 0
    total = len(items)
    for idx, it in enumerate(items, 1):
        if stop_event is not None and stop_event.is_set():
            break
        if on_progress:
            on_progress(idx, total, it)
        try:
            res = hw._do_one(session, _TikuProxy(tiku), {
                "title": it.get("title"),
                "url": it.get("url"),
                "work_id": it.get("work_id"),
                "status": it.get("status"),
            })
        except Exception as exc:
            logger.error(f'作业执行异常 {it.get("title")}: {exc}')
            res = None
        from api.base import StudyResult
        if res == StudyResult.SUCCESS:
            done += 1
        elif res == StudyResult.ERROR or res is None:
            failed += 1
        else:
            skipped += 1
        time.sleep(1.2)
    return done, skipped, failed


class _TikuProxy(object):
    """_do_one 只需要 chaoxing.tiku.query_all，用轻量代理避免依赖完整实例。"""

    def __init__(self, tiku):
        self._tiku = tiku

    def query_all(self, questions, query_delay=0):
        if self._tiku is None:
            return [None] * len(questions)
        return self._tiku.query_all(questions, query_delay=query_delay)

    @property
    def DISABLE(self):
        return bool(getattr(self._tiku, "DISABLE", True)) if self._tiku is not None else True