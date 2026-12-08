# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\logger.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import sys
from loguru import logger
from tqdm import tqdm
tqdm_stream = sys.stderr
log_buffer = []
MAX_LOG_BUFFER_SIZE = 1000
def tqdm_sink(msg):
    manual_locked = False
    try:
        if 'api.answer' in sys.modules:
            TikuManual = getattr(sys.modules['api.answer'], 'TikuManual', None)
            if TikuManual and getattr(TikuManual, '_manual_lock', None):
                    manual_locked = TikuManual._manual_lock.locked()
    except (AttributeError, KeyError, ImportError):
        pass
    if manual_locked:
        if len(log_buffer) < MAX_LOG_BUFFER_SIZE:
            log_buffer.append(msg)
    else:
        if log_buffer:
            for buffered_msg in log_buffer:
                tqdm.write(buffered_msg.rstrip(), file=tqdm_stream)
            log_buffer.clear()
        tqdm.write(msg.rstrip(), file=tqdm_stream)
    tqdm_stream.flush()
logger.remove()
def _android():
    try:
        import java  # noqa: F401  (Chaquopy 提供的桥)
        return True
    except Exception:
        return False

# 安卓端没有 _multiprocessing，loguru 的 enqueue 队列用不了，直接同步写
logger.add(tqdm_sink, colorize=True, enqueue=not _android())
import os as _os
_log_dir = _os.environ.get('CHAOXING_DATA_DIR', '.')
_log_path = _os.path.join(_log_dir, 'chaoxing.log')
logger.add(_log_path, rotation='10 MB', level='TRACE')