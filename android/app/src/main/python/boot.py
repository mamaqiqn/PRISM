# -*- coding: utf-8 -*-
"""安卓启动入口：设置数据目录后启动本地 Flask 服务。"""
import os


def start(data_dir, port=0):
    os.environ["CHAOXING_DATA_DIR"] = data_dir
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    import app_main
    return app_main.start_server(int(port) or None)
