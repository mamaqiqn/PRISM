# -*- coding: utf-8 -*-
"""运行控制：安卓上没有子进程，用事件通知刷课线程收尾。"""
import threading

_STOP = threading.Event()


def request_stop():
    _STOP.set()


def clear_stop():
    _STOP.clear()


def stopped():
    return _STOP.is_set()
