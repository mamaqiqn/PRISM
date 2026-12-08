# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\process.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import time
from api.logger import logger
from api.config import GlobalConst as gc
def sec2time(seconds: int) -> str:
    """\n将秒数转换为时分秒格式的字符串。\n\nArgs:\n    seconds: 要转换的秒数\n    \nReturns:\n    格式化的时间字符串，格式为 \"h:mm:ss\" 或 \"mm:ss\"，如果秒数为0则返回\"--:--\"\n"""
    hours = int(seconds / 3600)
    minutes = int(seconds % 3600 / 60)
    secs = int(seconds % 60)
    if hours > 0:
        return f'{hours}:{minutes:02}:{secs:02}'
    else:
        if seconds > 0:
            return f'{minutes:02}:{secs:02}'
        else:
            return '--:--'
def show_progress(task_name: str, start_position: int, duration: int, total_length: int, speed: float) -> None:
    """\n显示任务进度条，模拟任务进度。\n\nArgs:\n    task_name: 当前执行的任务名称\n    start_position: 起始位置（以秒为单位）\n    duration: 任务持续时间（以秒为单位）\n    total_length: 任务总长度（以秒为单位）\n    speed: 任务执行速度\n    \nReturns:\n    None\n"""
    start_time = time.time()
    expected_end_time = start_time + duration / speed
    if time.time() < expected_end_time:
        current_position = start_position + int((time.time() - start_time) * speed)
        percent_complete = min(int(current_position / total_length * 100), 100)
        bar_length = 40
        filled_length = int(percent_complete * bar_length // 100)
        progress_bar = ('#' * filled_length).ljust(bar_length, ' ')
        progress_text = f'\r当前任务: {task_name} |{progress_bar}| {percent_complete}%  {sec2time(current_position)}/{sec2time(total_length)}'
        print(progress_text, end='', flush=True)
        time.sleep(gc.THRESHOLD)
def increase_learning_count_for_course(chaoxing, course, config):
    """\n为单个课程增加章节学习次数。\n\n遍历课程的所有章节，轮询调用 studentstudyAjax，直到总次数达到 target_count。\n\nArgs:\n    chaoxing: Chaoxing 实例\n    course: 课程信息字典\n    config: 配置字典，需包含 target_count 字段\n"""
    target_count = config.get('target_count', 100)
    logger.info(f'开始为课程 [{course['title']}] 增加章节学习次数, 目标总次数: {target_count}')
    point_list = chaoxing.get_course_point(course['courseId'], course['clazzId'], course['cpi'])
    points = point_list.get('points', [])
    if not points:
        logger.warning(f'课程 [{course['title']}] 没有章节, 跳过')
        return
    else:
        logger.info(f'课程 [{course['title']}] 共有 {len(points)} 个章节')
        result = chaoxing.increase_chapter_learning_count(course, points, target_count)
        if result.is_success():
            logger.info(f'课程 [{course['title']}] 章节学习次数增加完成')
        else:
            logger.error(f'课程 [{course['title']}] 章节学习次数增加失败')
