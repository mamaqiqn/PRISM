# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'main.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import sys
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass


class _SafeStream:
    """容错输出流: 父进程(界面)退出或管道断开时, 写日志不再抛异常打断刷课。"""

    def __init__(self, raw):
        self._raw = raw

    def write(self, data):
        try:
            return self._raw.write(data)
        except BaseException:
            return len(data) if data else 0

    def flush(self):
        try:
            self._raw.flush()
        except BaseException:
            pass

    def __getattr__(self, item):
        return getattr(self._raw, item)


try:
    if sys.stdout is not None and not isinstance(sys.stdout, _SafeStream):
        sys.stdout = _SafeStream(sys.stdout)
    if sys.stderr is not None and not isinstance(sys.stderr, _SafeStream):
        sys.stderr = _SafeStream(sys.stderr)
except BaseException:
    pass
import argparse
import configparser
import enum
import json
import random
import sys
import threading
import time
import traceback
import faulthandler

import requests
from dataclasses import dataclass
from typing import Any
from tqdm import tqdm
from api.answer import Tiku
from api.base import Chaoxing, Account, StudyResult
from api.exceptions import LoginError, InputFormatError
from api.logger import logger
from api.notification import Notification
from api.live import Live
from api.live_process import LiveProcessor
from api.process import increase_learning_count_for_course
from api import resume as resume_store
try:
    from api import ctl as _ctl
except BaseException:
    class _ctl(object):
        @staticmethod
        def stopped():
            return False
try:
    from queue import PriorityQueue, ShutDown, Empty
except ImportError:
    from queue import PriorityQueue, Empty
    class ShutDown(Exception):
        pass
_NETWORK_ERROR_NAMES = {
    'ConnectionError', 'ConnectTimeout', 'ReadTimeout', 'Timeout', 'ProxyError',
    'SSLError', 'ChunkedEncodingError', 'RemoteDisconnected', 'ConnectionResetError',
    'ConnectionAbortedError', 'NewConnectionError', 'MaxRetryError',
}
# 网络长时间不可用时, 单个章节最多等待恢复的轮数(每轮最长 15 分钟)
_MAX_NETWORK_WAIT_ROUNDS = 6


def _is_network_error(exc: BaseException) -> bool:
    """判断异常是否属于"网络不可用"类, 这类故障不应计入章节失败次数。"""
    name = type(exc).__name__
    if name in _NETWORK_ERROR_NAMES:
        return True
    try:
        if isinstance(exc, requests.exceptions.RequestException):
            return True
    except BaseException:
        pass
    cause = getattr(exc, '__cause__', None)
    if isinstance(cause, BaseException):
        return type(cause).__name__ in _NETWORK_ERROR_NAMES
    return False


def wait_for_network(max_wait: float = 900.0, interval: float = 10.0) -> bool:
    """网络不可用(睡眠/切后台/掉线)时等待恢复, 恢复后继续刷课而不是判失败。"""
    deadline = time.time() + max_wait
    log_interval = 0.0
    while time.time() < deadline:
        try:
            requests.get('https://mooc1.chaoxing.com', timeout=8)
            logger.info('网络已恢复, 继续刷课')
            return True
        except BaseException:
            now = time.time()
            if now - log_interval >= 60:
                log_interval = now
                logger.warning(f'网络不可用, 每 {interval:g} 秒重试一次, 最长等待 {max_wait / 60:g} 分钟...')
        time.sleep(interval)
    logger.error(f'网络等待超过 {max_wait / 60:g} 分钟仍未恢复')
    return False


class ChapterResult(enum.Enum):
    SUCCESS = (0,)
    ERROR = (1,)
    NOT_OPEN = (2,)
    PENDING = 3
    ICON_DONE = 4
    UNKNOWN = 5
def log_error(func):
    def wrapper(*args, **kwargs):
        try:
            func(*args, **kwargs)
        except BaseException as e:
            logger.error(f'Error in thread {threading.current_thread().name}: {e}')
            traceback.print_exception(type(e), e, e.__traceback__)
            raise
    return wrapper
def str_to_bool(value):
    if isinstance(value, bool):
        return value
    else:
        return str(value).strip().lower() in {'true', '1', 'y', 'on', 'yes'}
def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description='Samueli924/chaoxing', formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument('--use-cookies', action='store_true', help='使用cookies登录')
    parser.add_argument('-c', '--config', type=str, default=None, help='使用配置文件运行程序')
    parser.add_argument('-u', '--username', type=str, default=None, help='手机号账号')
    parser.add_argument('-p', '--password', type=str, default=None, help='登录密码')
    parser.add_argument('-l', '--list', type=str, default=None, help='要学习的课程ID列表, 以 , 分隔')
    parser.add_argument('-s', '--speed', type=float, default=1.0, help='视频播放倍速 (默认1, 最大2)')
    parser.add_argument('-j', '--jobs', type=int, default=4, help='同时进行的章节数 (默认4, 如果一个章节有多个任务点，不会限制同时处理任务点的数量)')
    parser.add_argument('-v', '--verbose', '--debug', action='store_true', help='启用调试模式, 输出DEBUG级别日志')
    parser.add_argument('-a', '--notopen-action', type=str, default='retry', choices=['retry', 'ask', 'continue'], help='遇到关闭任务点时的行为: retry-重试, ask-询问, continue-继续')
    parser.add_argument('--auto-sign', action='store_true', help='自动签到')
    parser.add_argument('--quiz-only', action='store_true', help='只刷章节测验，跳过视频/文档/阅读')
    parser.add_argument('--retry-interval', type=float, default=1.0, help='重试等待时间, 单位秒 (默认1.0)')
    parser.add_argument('-lc', '--add-learning-count', action='store_true', help='开启章节学习次数增加模式')
    parser.add_argument('-tc', '--target-count', type=int, default=100, help='章节学习次数目标总次数 (默认100)')
    if len(sys.argv) == 2 and sys.argv[1] in {'--help', '-h'}:
            parser.print_help()
            sys.exit(0)
    return parser.parse_args()
def load_config_from_file(config_path):
    """从配置文件加载设置"""
    config = configparser.ConfigParser()
    config.read(config_path, encoding='utf8')
    common_config = {}
    tiku_config = {}
    notification_config = {}
    if config.has_section('common'):
        common_config = dict(config.items('common'))
        if 'course_list' in common_config and common_config['course_list']:
                common_config['course_list'] = [item.strip() for item in common_config['course_list'].split(',') if item.strip()]
        if 'speed' in common_config:
            common_config['speed'] = float(common_config['speed'])
        if 'jobs' in common_config:
            common_config['jobs'] = int(common_config['jobs'])
        if 'quiz_only' in common_config:
            common_config['quiz_only'] = str_to_bool(common_config['quiz_only'])
        if 'auto_check' in common_config:
            common_config['auto_check'] = str_to_bool(common_config['auto_check'])
        else:
            common_config['auto_check'] = True
        if 'notopen_action' not in common_config:
            common_config['notopen_action'] = 'retry'
        if 'retry_interval' in common_config:
            common_config['retry_interval'] = float(common_config['retry_interval'])
        else:
            common_config['retry_interval'] = 1.0
        if 'work_max_retries' in common_config:
            try:
                common_config['work_max_retries'] = int(common_config['work_max_retries'])
            except ValueError:
                common_config['work_max_retries'] = 3
        else:
            common_config['work_max_retries'] = 3
        if 'work_redo_enabled' in common_config:
            common_config['work_redo_enabled'] = str_to_bool(common_config['work_redo_enabled'])
        common_config['resume'] = str_to_bool(common_config.get('resume', 'true'))
        common_config['retry'] = str_to_bool(common_config.get('retry', 'true'))
        common_config['homework'] = str_to_bool(common_config.get('homework', 'false'))
        try:
            common_config['request_interval'] = float(common_config.get('request_interval', 0.8))
        except (TypeError, ValueError):
            common_config['request_interval'] = 0.8
        if 'use_cookies' in common_config:
            common_config['use_cookies'] = str_to_bool(common_config['use_cookies'])
        if 'add_learning_count' in common_config:
            common_config['add_learning_count'] = str_to_bool(common_config['add_learning_count'])
        if 'target_count' in common_config:
            common_config['target_count'] = int(common_config['target_count'])
        if 'username' in common_config and common_config['username'] is not None:
                common_config['username'] = common_config['username'].strip()
        if 'password' in common_config and common_config['password'] is not None:
                common_config['password'] = common_config['password'].strip()
    if config.has_section('chapters'):
        chapter_map = {}
        for cid, ids in config.items('chapters'):
            items = [x.strip() for x in str(ids).split(',') if x.strip()]
            if items and cid.strip():
                chapter_map[cid.strip()] = items
        common_config['chapter_map'] = chapter_map
    if config.has_section('homework'):
        hw_map = {}
        for cid, flag in config.items('homework'):
            if str(flag).strip().lower() in ('true', '1', 'yes', 'on'):
                hw_map[str(cid).strip()] = True
        common_config['homework_map'] = hw_map
    if config.has_section('tiku'):
        tiku_config = dict(config.items('tiku'))
        for key in ['delay', 'cover_rate']:
            if key in tiku_config:
                tiku_config[key] = float(tiku_config[key])
    if config.has_section('notification'):
        notification_config = dict(config.items('notification'))
    return (common_config, tiku_config, notification_config)
def build_config_from_args(args):
    """从命令行参数构建配置"""
    common_config = {'quiz_only': args.quiz_only, 'use_cookies': args.use_cookies, 'username': args.username, 'password': args.password, 'course_list': [item.strip() for item in args.list.split(',') if item.strip()] if args.list else None, 'speed': args.speed, 'jobs': args.jobs, 'notopen_action': args.notopen_action or 'retry', 'retry_interval': args.retry_interval or 1.0, 'add_learning_count': args.add_learning_count, 'target_count': args.target_count} if args.list else None
    return (common_config, {}, {})
def init_config():
    """初始化配置"""
    args = parse_args()
    if args.config:
        common_config, tiku_config, notification_config = load_config_from_file(args.config)
    else:
        common_config, tiku_config, notification_config = build_config_from_args(args)
    return (common_config, tiku_config, notification_config, args.config)
def init_chaoxing(common_config, tiku_config, config_path=None):
    """初始化超星实例"""
    username = common_config.get('username', '')
    password = common_config.get('password', '')
    use_cookies = common_config.get('use_cookies', False)
    if not (username and password) and (not use_cookies):
            try:
                username = input('请输入你的手机号, 按回车确认\n手机号:')
                password = input('请输入你的密码, 按回车确认\n密码:')
            except (EOFError, OSError) as e:
                raise RuntimeError('未读取到账号密码配置，请先在界面填写密码后重新开始') from e
    account = Account(username, password)
    tiku = Tiku.get_tiku_from_config(tiku_config, config_path=config_path)
    tiku.init_tiku()
    provider = tiku_config.get('provider', '')
    provider_list = [name.strip() for name in provider.split(',') if name.strip()]
    if any((name in ['AI', 'SiliconFlow'] for name in provider_list)):
        check_connection = tiku_config.get('check_llm_connection', 'true').lower() == 'true'
        if check_connection:
            logger.info(f'正在验证大模型配置 (provider={provider})...')
            if not tiku.check_llm_connection():
                logger.error('大模型连接检查失败')
                choice = input('大模型连接检查失败，无法准确答题，是否继续运行？(Y/n): ').strip().lower()
                if choice not in ['', 'y', 'yes']:
                    raise RuntimeError('用户取消运行')
                else:
                    logger.info('用户选择继续运行...')
    query_delay = tiku_config.get('delay', 0)
    work_max_retries = common_config.get('work_max_retries', 3)
    work_redo_enabled = common_config.get('work_redo_enabled', False)
    quiz_only = common_config.get('quiz_only', False)
    chaoxing = Chaoxing(account=account, tiku=tiku, query_delay=query_delay, work_max_retries=work_max_retries, work_redo_enabled=work_redo_enabled, quiz_only=quiz_only)
    return chaoxing
def process_job(chaoxing: Chaoxing, course: dict, job: dict, job_info: dict, speed: float) -> StudyResult:
    """处理单个任务点"""
    quiz_only = bool(chaoxing.kwargs.get('quiz_only', False))
    if quiz_only and job['type'] != 'workid':
        logger.trace(f'只刷测验模式，跳过非测验任务: {job['type']}')
        return StudyResult.SUCCESS
    else:
        if job['type'] == 'video':
            logger.trace(f'识别到视频任务, 任务章节: {course['title']} 任务ID: {job['jobid']}')
            video_result = chaoxing.study_video(course, job, job_info, _speed=speed, _type='Video')
            if video_result.is_failure():
                logger.warning('当前任务非视频任务, 正在尝试音频任务解码')
                video_result = chaoxing.study_video(course, job, job_info, _speed=speed, _type='Audio')
            if video_result.is_failure():
                logger.warning(f'出现异常任务 -> 任务章节: {course['title']} 任务ID: {job['jobid']}, 已跳过')
            return video_result
        else:
            if job['type'] == 'document':
                logger.trace(f'识别到文档任务, 任务章节: {course['title']} 任务ID: {job['jobid']}')
                return chaoxing.study_document(course, job, job_info)
            else:
                if job['type'] == 'workid':
                    logger.trace(f'识别到章节检测任务, 任务章节: {course['title']}')
                    return chaoxing.study_work(course, job, job_info)
                else:
                    if job['type'] in ('book', 'read'):
                        if job['type'] == 'book':
                            logger.trace(f'识别到电子书任务, 任务章节: {course['title']} 任务ID: {job['jobid']}')
                            return chaoxing.study_book(course, job, job_info)
                        logger.trace(f'识别到阅读任务, 任务章节: {course['title']}')
                        return chaoxing.study_read(course, job, job_info)
                    else:
                        if job['type'] == 'live':
                            logger.trace(f'识别到直播任务, 任务章节: {course['title']} 任务ID: {job['jobid']}')
                            try:
                                defaults = {'userid': chaoxing.get_uid(), 'clazzId': course.get('clazzId'), 'knowledgeid': job_info.get('knowledgeid')}
                                live = Live(attachment=job, defaults=defaults, course_id=course.get('courseId'))
                                thread = threading.Thread(target=LiveProcessor.run_live, args=(live, speed), daemon=True)
                                thread.start()
                                thread.join()
                                return StudyResult.SUCCESS
                            except Exception as e:
                                logger.error(f'处理直播任务时出错: {str(e)}')
                                return StudyResult.ERROR
                        else:
                            logger.error(f'未知任务类型: {job['type']}')
                            return StudyResult.ERROR
@dataclass
class ChapterTask:
    index: int
    point: dict[str, Any]
    course: dict[str, Any]
    result: ChapterResult = ChapterResult.PENDING
    tries: int = 0
    net_tries: int = 0
    def __lt__(self, other):
        """比较两个任务的索引大小，用于优先级队列排序."""
        if not isinstance(other, ChapterTask):
            return NotImplemented
        else:
            return self.index < other.index
class JobProcessor:
    def __init__(self, chaoxing: Chaoxing, tasks: list[ChapterTask], config: dict[str, Any]):
        """初始化任务处理器."""
        if 'jobs' not in config or not config['jobs']:
            config['jobs'] = 4
        self.chaoxing = chaoxing
        self.speed = config['speed']
        self.max_tries = 5
        self.tasks = tasks
        self.failed_tasks = []
        self.task_queue = PriorityQueue()
        self.retry_queue = PriorityQueue()
        self.wait_queue = PriorityQueue()
        self.threads = []
        self.worker_num = config['jobs']
        self.config = config
        self.retry_interval = config.get('retry_interval', 1.0)
        self.force_check = bool(config.get('force_check', False))
        self.course_done = {}
        self._progress_lock = threading.Lock()
        # ---- 完成状态独立记账: 不依赖队列 unfinished_tasks, 避免重试导致 join 永久阻塞 ----
        self._state_lock = threading.Lock()
        self._total = len(self.tasks)
        self._settled = 0
        self._done = threading.Event()
        self._last_start = 0.0
        self._pace_lock = threading.Lock()
        self.status_count = {}
        if self._total <= 0:
            self._done.set()
        try:
            self.request_interval = float(config.get('request_interval', 0.8) or 0.8)
        except (TypeError, ValueError):
            self.request_interval = 0.8

    def _settle(self, task, status='done'):
        """任务终态计数; 全部任务结束后置位完成事件, 不再依赖 queue.join。"""
        try:
            self.task_queue.task_done()
        except BaseException:
            pass
        with self._state_lock:
            self.status_count[status] = self.status_count.get(status, 0) + 1
            self._settled += 1
            left = self._total - self._settled
            if left <= 0:
                self._done.set()
        return left

    def _pace(self):
        """章节之间的最小请求间隔, 降低被限流/风控的概率。"""
        interval = float(self.request_interval or 0)
        if interval <= 0:
            return
        with self._pace_lock:
            wait = interval - (time.time() - self._last_start)
            if wait > 0:
                time.sleep(min(wait, interval))
            self._last_start = time.time()

    def _backoff(self, task, base=1.0):
        """指数退避: 1s, 2s, 4s ... 上限 60s, 附带随机抖动。"""
        tries = max(1, int(getattr(task, 'tries', 0) or 0))
        delay = base * (2 ** min(tries - 1, 6))
        delay = min(60.0, delay) * (1.0 + random.random() * 0.25)
        return delay

    def _requeue(self, task, delay=0.0):
        """把任务放回重试队列(带最早执行时间), 不占用队列完成计数。"""
        try:
            task.not_before = time.time() + max(0.0, float(delay))
        except BaseException:
            pass
        self.retry_queue.put(task)

    def run(self):
        self._run_started = time.time()
        for task in self.tasks:
            self.task_queue.put(task)
        for i in range(self.worker_num):
            thread = threading.Thread(target=self.worker_thread, daemon=True)
            self.threads.append(thread)
            thread.start()
        threading.Thread(target=self.retry_thread, daemon=True).start()
        threading.Thread(target=self._watchdog_thread, daemon=True).start()
        # 兜底: 即使个别线程异常退出, 也不能永远卡在等待
        # 未显式配置 run_timeout 时不设硬上限（卡死由 watchdog/stop 负责），
        # 否则会被误当成 60 秒，刷一分钟就强制结束
        run_timeout = float(self.config.get('run_timeout', 0) or 0)
        hard_limit = run_timeout if run_timeout > 0 else None
        while not self._done.wait(1.0):
            if _ctl.stopped():
                break
            if hard_limit and time.time() - self._run_started > hard_limit:
                logger.error(f'运行时间超过上限 {hard_limit:.0f} 秒, 强制结束剩余任务')
                break
        try:
            logger.info(f'[PROGRESS_SUMMARY] {json.dumps(self.status_count, ensure_ascii=False)}')
        except BaseException:
            pass
        if hasattr(self.task_queue, 'shutdown'):
            try:
                self.task_queue.shutdown()
            except BaseException:
                pass
    def _emit_progress(self, task, status='done'):
        """输出某门课的实时进度"""
        cid = task.course['courseId']
        with self._progress_lock:
            self.course_done[cid] = self.course_done.get(cid, 0) + 1
            done = self.course_done[cid]
        total = sum(1 for t in self.tasks if t.course['courseId'] == cid)
        logger.info(f'[PROGRESS_DONE] {cid}|{done}|{total}|{task.index}|{status}|{task.point['title']}')
        if status == 'done' and self.config.get('resume', True):
            try:
                resume_store.mark_done(task.course, task.point)
            except BaseException:
                pass
    def _watchdog_thread(self):
        """后台自检: 定时输出心跳; 长时间没有任何章节完成时输出线程栈便于定位卡死。"""
        try:
            stall_limit = float(self.config.get('stall_timeout', 600) or 600)
        except (TypeError, ValueError):
            stall_limit = 600.0
        last_progress = time.time()
        last_done = -1
        last_beat = 0.0
        last_dump = 0.0
        while not self._done.is_set():
            time.sleep(10)
            done = sum(self.course_done.values())
            if done != last_done:
                last_done = done
                last_progress = time.time()
                continue
            if self._done.is_set():
                return
            idle = time.time() - last_progress
            left = max(0, self._total - self._settled)
            # 心跳日志按小时级别节流, 避免卡住时把日志刷爆
            if idle >= 60 and time.time() - last_beat >= 120:
                last_beat = time.time()
                logger.info(f'[PROGRESS_HEARTBEAT] 已 {int(idle)} 秒无章节完成, 剩余 {left} 个任务(仍在运行)')
            if idle >= stall_limit and time.time() - last_dump >= 600:
                last_dump = time.time()
                logger.error(f'[PROGRESS_STALL] 已 {int(idle)} 秒无任何章节完成且仍有 '
                             f'{left} 个任务未结束, 输出线程栈便于排查')
                try:
                    faulthandler.dump_traceback(file=sys.stderr)
                except BaseException:
                    pass

    def worker_thread(self):
        while not self._done.is_set() and not _ctl.stopped():
            try:
                self._worker_once()
            except ShutDown:
                logger.info('Queue shut down')
                return
            except Empty:
                time.sleep(0.2)
            except BaseException as worker_exc:
                logger.error(f'工作线程异常已捕获, 继续处理后续章节: {type(worker_exc).__name__}: {worker_exc}')
                try:
                    traceback.print_exception(type(worker_exc), worker_exc, worker_exc.__traceback__)
                except BaseException:
                    pass
                time.sleep(1)

    def _worker_once(self):
        if _ctl.stopped():
            raise ShutDown()
        task = self.task_queue.get(timeout=0.5)
        # 退避等待: 重试任务带最早可执行时间, 避免瞬间重试把次数烧光
        try:
            wait = float(getattr(task, 'not_before', 0) or 0) - time.time()
        except BaseException:
            wait = 0.0
        if wait > 0:
            time.sleep(min(wait, 60.0))
        # 章节之间的最小间隔(限速)
        self._pace()

        try:
            task.result = process_chapter(self.chaoxing, task.course, task.point, self.speed,
                                          force_check=self.force_check)
        except BaseException as chapter_exc:
            _net_tries = int(getattr(task, 'net_tries', 0))
            if _is_network_error(chapter_exc) and _net_tries < _MAX_NETWORK_WAIT_ROUNDS:
                task.net_tries = _net_tries + 1
                logger.warning(f'网络异常(第 {task.net_tries} 次), 本章不计入失败次数, 网络恢复后再试: '
                               f'{type(chapter_exc).__name__}: {chapter_exc}')
                if wait_for_network():
                    self._requeue(task, 3.0 + 2.0 * task.net_tries)
                    return
                logger.error(f'网络长时间不可用, 放弃该章节: {task.point["title"]}')
            logger.error(
                f'处理章节时发生未捕获异常，按失败进入重试（不中断工作线程）: '
                f'{type(chapter_exc).__name__}: {chapter_exc}')
            task.result = ChapterResult.ERROR

        match task.result:
            case ChapterResult.SUCCESS:
                logger.debug('Task success: {} - {}', task.course['title'], task.point['title'])
                self._emit_progress(task)
                self._settle(task, 'done')

            case ChapterResult.NOT_OPEN:
                if self.config['notopen_action'] == 'continue':
                    logger.warning('章节未开启: {} - {}, 正在跳过', task.course['title'], task.point['title'])
                    self._emit_progress(task, 'skip')
                    self._settle(task, 'skip')
                    return
                else:
                    task.tries += 1
                    if task.tries >= self.max_tries:
                        logger.error(
                            '章节未开启: {} - {} 可能由于上一章节的章节检测未完成, 也可能由于该章节因为时效已关闭，'
                            '请手动检查完成并提交再重试。或者在配置中配置(自动跳过关闭章节/开启题库并启用提交)',
                            task.course['title'], task.point['title'])
                        self._emit_progress(task, 'fail')
                        self._settle(task, 'fail')
                        return
                    else:
                        self._requeue(task, self._backoff(task, base=30.0))

            case ChapterResult.ICON_DONE:
                logger.info('章节图标显示已完成, 等待核查确认: {} - {}',
                            task.course['title'], task.point['title'])
                self._emit_progress(task, 'icon')
                self._settle(task, 'icon')

            case ChapterResult.UNKNOWN:
                logger.warning('核查未通过(接口无任务点数据, 无法核实): {} - {}',
                               task.course['title'], task.point['title'])
                self.failed_tasks.append(task)
                self._emit_progress(task, 'unverified')
                self._settle(task, 'unverified')

            case ChapterResult.ERROR:
                task.tries += 1
                logger.warning('重试任务 {} - {} ({}/{} 次尝试)', task.course['title'], task.point['title'],
                               task.tries, self.max_tries)
                if task.tries >= self.max_tries:
                    logger.error('任务重试次数达到上限: {} - {}', task.course['title'], task.point['title'])
                    self.failed_tasks.append(task)
                    self._emit_progress(task, 'fail')
                    self._settle(task, 'fail')
                    return
                else:
                    delay = self._backoff(task, base=max(2.0, float(self.retry_interval or 1.0) * 2))
                    logger.info(f'等待 {delay:.1f} 秒后重试: {task.course["title"]} - {task.point["title"]}')
                    self._requeue(task, delay)

            case _:
                logger.error('任务 {} 的状态无效 {}', task.result, task.point['title'])
                self.failed_tasks.append(task)
                self._emit_progress(task, 'fail')
                self._settle(task, 'fail')

    @log_error
    def retry_thread(self):
        while not self._done.is_set():
            try:
                task = self.retry_queue.get(timeout=0.5)
            except Empty:
                continue
            except ShutDown:
                return None
            # 到点才放回主队列, 期间不阻塞其他任务
            for _ in range(65):
                due = 0.0
                try:
                    due = float(getattr(task, 'not_before', 0) or 0)
                except BaseException:
                    due = 0.0
                if due - time.time() <= 0:
                    break
                if self._done.is_set():
                    return None
                time.sleep(1.0)
            try:
                self.task_queue.put(task)
            except BaseException as retry_exc:
                logger.error(f'重试调度异常，稍后再试: {type(retry_exc).__name__}: {retry_exc}')
                time.sleep(1.0)
def filter_points_by_chapter_map(points, chapter_map, course):
    """按用户选择的章节点 id 过滤, 未选择任何章节时返回全部"""
    points = list(points or [])
    if not chapter_map:
        return points
    wanted = chapter_map.get(str(course['courseId'])) or []
    if not wanted:
        return points
    wanted_set = {str(x) for x in wanted}
    keep = [p for p in points if str(p.get('id')) in wanted_set]
    if not keep:
        logger.warning(f'课程 {course['title']} 未匹配到所选章节, 已按全部章节处理')
        return points
    logger.info(f'课程 {course['title']} 仅刷所选 {len(keep)} 个章节（共 {len(points)} 个）')
    return keep
def process_chapter(chaoxing: Chaoxing, course: dict[str, Any], point: dict[str, Any], speed: float, force_check: bool=False) -> ChapterResult:
    """处理单个章节

    force_check=True 时即使章节点标记为已完成, 也会重新读取任务点列表核对,
    用于自动核查阶段纠正超星图标与实际任务点不一致导致的误报完成。
    """
    logger.info(f'当前章节: {point['title']}')
    if point['has_finished'] and not force_check:
        logger.info(f'章节：{point['title']} 图标显示已完成, 待自动核查确认')
        return ChapterResult.ICON_DONE
    chaoxing.rate_limiter.limit_rate(random_time=True, random_min=0, random_max=0.2)
    jobs, job_info = chaoxing.get_job_list(course, point)
    if job_info.get('notOpen', False):
        return ChapterResult.NOT_OPEN
    if job_info.get('httpError'):
        logger.error(f'读取任务点列表失败({job_info.get('httpError')}) -> {point['title']}')
        return ChapterResult.ERROR
    if not jobs:
        if point['has_finished']:
            if force_check:
                logger.warning(f'章节：{point['title']} 核查时未读取到任务点数据, 无法确认是否真的完成')
                return ChapterResult.UNKNOWN
            logger.info(f'章节：{point['title']} 已无未完成任务点')
            return ChapterResult.SUCCESS
        logger.warning(f'章节：{point['title']} 平台标记未完成但无待办任务点, 记为未核实')
        return ChapterResult.UNKNOWN
    job_results = []
    for job in jobs:
        result = process_job(chaoxing, course, job, job_info, speed)
        job_results.append(result)
    unknown_jobs = 0
    for result in job_results:
        if result == StudyResult.UNKNOWN:
            # 测验已提交但成绩未达及格线且平台不公布答案: 记为未核实, 不再整章重做浪费作答次数
            unknown_jobs += 1
        elif result.is_failure():
            return ChapterResult.ERROR
    if unknown_jobs:
        logger.warning('章节：{} 有 {} 个任务点已提交但无法核实是否通过, 记为未核实, 请人工检查',
                       point['title'], unknown_jobs)
        return ChapterResult.UNKNOWN
    return ChapterResult.SUCCESS

def process_course(chaoxing: Chaoxing, course: dict[str, Any], config: dict):
    """处理单个课程"""
    logger.info(f'开始学习课程: {course['title']}')
    point_list = chaoxing.get_course_point(course['courseId'], course['clazzId'], course['cpi'])
    _old_format_sizeof = tqdm.format_sizeof
    tqdm.format_sizeof = format_time
    tasks = []
    for i, point in enumerate(point_list['points']):
        task = ChapterTask(point=point, index=i, course=course)
        tasks.append(task)
    p = JobProcessor(chaoxing, tasks, config)
    p.run()
    tqdm.format_sizeof = _old_format_sizeof
def filter_courses(all_course, course_list):
    """过滤要学习的课程

    interactive=True 表示课程号来自终端交互输入（此时允许「全无效则回退全部」）；
    来自 GUI/配置文件时严格按勾选执行，勾选的课程号全部失效则不做任何刷课，
    避免「选了 1 门课却刷了账号全部课程」。
    """
    interactive = not course_list
    if interactive:
        print('**********课程列表**********')
        for course in all_course:
            print(f'ID: {course['courseId']} 班级ID: {course['clazzId']} 课程名: {course['title']}')
        print('****************************')
        print('提示: 同一 courseId 下若存在多个班级, 将分别完成。')
        try:
            course_list = input('请输入想要学习的课程列表,以逗号分隔,例: 2151141,189191,198198\n').split(',')
        except Exception as e:
            raise InputFormatError('输入格式错误') from e
    wanted = {str(x).strip() for x in course_list if str(x).strip()}
    course_task = []
    seen_keys = set()
    for course in all_course:
        key = (course['courseId'], course['clazzId'])
        if str(course['courseId']) in wanted and key not in seen_keys:
                course_task.append(course)
                seen_keys.add(key)
    if not course_task and interactive:
        course_task = all_course
    if not course_task and not interactive:
        logger.warning(f'勾选的课程在账号课程列表中不存在, 本次不执行任何刷课: {sorted(wanted)}')
    return course_task
def format_time(num, suffix='', divisor=''):
    total_time = round(num)
    sec = total_time % 60
    mins = total_time % 3600 // 60
    hrs = total_time // 3600
    if hrs > 0:
        return f'{hrs:02d}:{mins:02d}:{sec:02d}'
    else:
        return f'{mins:02d}:{sec:02d}'
def main():
    """主程序入口"""
    try:
        common_config, tiku_config, notification_config, config_path = init_config()
        common_config['speed'] = min(4.0, max(1.0, common_config.get('speed', 1.0)))
        common_config['notopen_action'] = common_config.get('notopen_action', 'retry')
        add_learning_count = str_to_bool(common_config.get('add_learning_count', False))
        target_count = int(common_config.get('target_count', 100))
        chaoxing = init_chaoxing(common_config, tiku_config, config_path=config_path)
        notification = Notification()
        notification.config_set(notification_config)
        notification = notification.get_notification_from_config()
        notification.init_notification()
        _login_state = chaoxing.login(login_with_cookies=common_config.get('use_cookies', False))
        if not _login_state['status']:
            raise LoginError(_login_state['msg'])
        all_course = chaoxing.get_course_list()
        course_task = filter_courses(all_course, common_config.get('course_list'))
        logger.info(f'课程列表过滤完毕, 当前课程任务数量: {len(course_task)}')
        _old_format_sizeof = tqdm.format_sizeof
        tqdm.format_sizeof = format_time
        resume_enabled = bool(common_config.get('resume', True))
        skipped_resume = 0
        tasks = []
        for course in course_task:
            logger.info(f'正在读取课程章节: {course['title']}')
            point_list = chaoxing.get_course_point(course['courseId'], course['clazzId'], course['cpi'])
            points = filter_points_by_chapter_map(point_list['points'], common_config.get('chapter_map'), course)
            kept = []
            for point in points:
                if resume_enabled:
                    try:
                        if resume_store.is_done(course, point):
                            skipped_resume += 1
                            continue
                    except BaseException:
                        pass
                kept.append(point)
            if resume_enabled and len(kept) != len(points):
                logger.info(f'断点续刷: 课程 {course['title']} 已完成 {len(points) - len(kept)} 个章节, 本次跳过')
            for i, point in enumerate(kept):
                task = ChapterTask(point=point, index=i, course=course)
                tasks.append(task)
        if skipped_resume:
            logger.info(f'断点续刷: 本次共跳过已完成的 {skipped_resume} 个章节')
        from collections import Counter
        course_counts = Counter((t.course['courseId'] for t in tasks))
        for course in course_task:
            cid = course['courseId']
            logger.info(f'[PROGRESS_INIT] {cid}|{course['title']}|{course_counts.get(cid, 0)}')
            chs = [{'i': t.index, 'n': t.point['title']}
                   for t in tasks if t.course['courseId'] == cid]
            logger.info(f'[PROGRESS_LIST] {cid}|{json.dumps(chs, ensure_ascii=False)}')
        p = JobProcessor(chaoxing, tasks, common_config)
        p.run()
        tqdm.format_sizeof = _old_format_sizeof
        logger.info('所有课程学习任务已完成')
        auto_check = common_config.get('auto_check', True)
        if auto_check:
            logger.info('开始自动核查补刷...')
            tasks2 = []
            for course in course_task:
                logger.info(f'正在核查课程章节: {course['title']}')
                point_list2 = chaoxing.get_course_point(course['courseId'], course['clazzId'], course['cpi'])
                points2 = filter_points_by_chapter_map(point_list2['points'], common_config.get('chapter_map'), course)
                for i, point in enumerate(points2):
                    task = ChapterTask(point=point, index=i, course=course)
                    tasks2.append(task)
            verify_config = dict(common_config)
            verify_config['force_check'] = True
            p2 = JobProcessor(chaoxing, tasks2, verify_config)
            p2.run()
            logger.info('自动核查补刷完成')
        notification.send('chaoxing : 所有课程学习任务已完成')
        if add_learning_count:
            logger.info('刷课完成，开始增加章节学习次数...')
            common_config['target_count'] = target_count
            for course in course_task:
                increase_learning_count_for_course(chaoxing, course, common_config)
            logger.info('所有课程章节学习次数增加完成')
            notification.send('chaoxing : 所有课程章节学习次数增加完成')
    except SystemExit as e:
        if e.code != 0:
            logger.error(f'错误: 程序异常退出, 返回码: {e.code}')
        sys.exit(e.code)
    except KeyboardInterrupt as e:
        logger.error(f'错误: 程序被用户手动中断, {e}')
    except BaseException as e:
        logger.error(f'错误: {type(e).__name__}: {e}')
        logger.error(traceback.format_exc())
        try:
            notification.send(f'chaoxing : 出现错误 {type(e).__name__}: {e}\n{traceback.format_exc()}')
        except Exception:
            pass
        raise e
if __name__ == '__main__':
    main()