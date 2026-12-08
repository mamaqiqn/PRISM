# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\answer.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import configparser
import json
import os
import random
import re
import shutil
import tempfile
import threading
import time
import unicodedata
from abc import ABC, abstractmethod
from pathlib import Path
from re import sub
from typing import Optional
import httpx
import requests
from openai import OpenAI
from urllib3 import disable_warnings, exceptions
from api.answer_check import check_answer
from api.logger import logger
disable_warnings(exceptions.InsecureRequestWarning)
__all__ = ['CacheDAO', 'Tiku', 'TikuFallback', 'TikuYanxi', 'TikuGo', 'TikuLike', 'TikuAdapter', 'AI', 'SiliconFlow', 'TikuManual']
_NORM_PUNCT_RE = re.compile('[\\s\u3000，。、；：？！“”‘’（）()《》〈〉【】\\[\\]{}<>·—…\\-\u2014_=+*/\\\\|~`^&%$#@!?,.;:\'"]+')
_NORM_BRACKET_RE = re.compile('[（(【\\[]([^）)】\\]]{0,20})[）)】\\]]')
_NORM_LEAD_RE = re.compile('^\\s*(?:第[一二三四五六七八九十百\\d]+[题章节部分讲]\\s*|[\\d]+[.、)）]\\s*)+')
_CACHE_NORM_PREFIX = '@norm:'
_SHARED_CACHE_ENV = 'CHAOXING_SHARED_CACHE'


def normalize_question(text) -> str:
    """把题干归一化为可跨账号、跨排版匹配的键（去题号/括号注释/标点/空白/大小写）。"""
    if not text:
        return ''
    try:
        t = unicodedata.normalize('NFKC', str(text))
    except Exception:
        t = str(text)
    t = _NORM_LEAD_RE.sub('', t)
    t = _NORM_BRACKET_RE.sub('', t)
    t = _NORM_PUNCT_RE.sub('', t)
    t = t.strip().lower()
    return t[:300]


def merge_cache_into_shared(shared_path, cache_paths) -> dict:
    """把多个账号的 cache.json 合并写入共享题库，返回 {merged, added, total}."""
    merged = {}
    try:
        if os.path.isfile(shared_path):
            with open(shared_path, 'r', encoding='utf8') as fp:
                d = json.load(fp)
            if isinstance(d, dict):
                merged = d
    except Exception as e:
        logger.error(f'读取共享题库失败: {e}')
    added = 0
    for cp in cache_paths:
        try:
            if not os.path.isfile(cp):
                continue
            with open(cp, 'r', encoding='utf8') as fp:
                d = json.load(fp)
        except Exception as e:
            logger.error(f'读取账号缓存失败 {cp}: {e}')
            continue
        if not isinstance(d, dict):
            continue
        for q, a in d.items():
            if not isinstance(a, str) or not a.strip():
                continue
            if not isinstance(q, str) or q.startswith(_CACHE_NORM_PREFIX):
                continue
            key = q
            ans = a.strip()
            if merged.get(key) != ans:
                merged[key] = ans
                added += 1
            norm = normalize_question(key)
            if norm and merged.get(_CACHE_NORM_PREFIX + norm) != ans:
                merged[_CACHE_NORM_PREFIX + norm] = ans
                added += 1
    try:
        parent = os.path.dirname(shared_path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        tmp = shared_path + '.tmp'
        with open(tmp, 'w', encoding='utf8') as fp:
            json.dump(merged, fp, ensure_ascii=False, indent=2)
        os.replace(tmp, shared_path)
    except Exception as e:
        logger.error(f'写入共享题库失败: {e}')
    plain = len([k for k in merged if not k.startswith(_CACHE_NORM_PREFIX)])
    return {'merged': added, 'total': plain}


class CacheDAO:
    """\n@Author: SocialSisterYi\n@Reference: https://github.com/SocialSisterYi/xuexiaoyi-to-xuexitong-tampermonkey-proxy\n"""
    DEFAULT_CACHE_FILE = os.path.join(os.environ.get('CHAOXING_DATA_DIR', '.'), 'cache.json')
    def __init__(self, file: str=DEFAULT_CACHE_FILE):
        self.cache_file = Path(file)
        self._lock = threading.RLock()
        shared = (os.environ.get(_SHARED_CACHE_ENV) or '').strip()
        self.shared_file = Path(shared) if shared else None
        if self.shared_file is not None:
            try:
                if self.shared_file.resolve() == self.cache_file.resolve():
                    self.shared_file = None
            except Exception:
                self.shared_file = None
        if not self.cache_file.is_file():
            self._write_cache({})
    def _read_cache(self) -> dict:
        # 新增缓存文件读取的异常处理
        try:
            with self._lock:
                if not self.cache_file.is_file():
                    return {}
                try:
                    with self.cache_file.open('r', encoding='utf8') as fp:
                        return json.load(fp)
                except json.JSONDecodeError as e:
                    logger.error(f'缓存文件 JSON 解析失败: {e}, 尝试恢复...')
                    # 尝试从原始二进制中以 utf-8 忽略错误地恢复有效 JSON 段
                    try:
                        raw = self.cache_file.read_bytes()
                        text = raw.decode('utf-8', errors='ignore')
                        start = text.find('{')
                        end = text.rfind('}')
                        if start != -1 and end != -1 and start < end:
                            try:
                                return json.loads(text[start:end + 1])
                            except Exception:
                                pass
                    except Exception:
                        pass
                    # 若无法恢复，备份损坏文件并返回空缓存
                    try:
                        bak_name = f'{self.cache_file.name}.bak.{int(time.time())}'
                        bak_path = self.cache_file.with_name(bak_name)
                        shutil.copy2(self.cache_file, bak_path)
                        logger.error(f'缓存文件已损坏，已备份为: {bak_path}，将使用空缓存继续运行')
                    except Exception as ex:
                        logger.error(f'备份损坏缓存失败: {ex}')
                    return {}
                except UnicodeDecodeError as e:
                    logger.error(f'缓存文件编码读取失败: {e}, 采用恢复策略...')
                    try:
                        raw = self.cache_file.read_bytes()
                        text = raw.decode('utf-8', errors='ignore')
                        start = text.find('{')
                        end = text.rfind('}')
                        if start != -1 and end != -1 and start < end:
                            try:
                                return json.loads(text[start:end + 1])
                            except Exception:
                                pass
                    except Exception:
                        pass
                    try:
                        bak_name = f'{self.cache_file.name}.bak.{int(time.time())}'
                        bak_path = self.cache_file.with_name(bak_name)
                        shutil.copy2(self.cache_file, bak_path)
                        logger.error(f'缓存文件编码错误，已备份为: {bak_path}，将使用空缓存继续运行')
                    except Exception as ex:
                        logger.error(f'备份损坏缓存失败: {ex}')
                    return {}
        except Exception as e:
            logger.error(f'读取缓存异常: {e}')
            return {}
    def _write_cache(self, data: dict) -> None:
        with self._lock:
            parent = self.cache_file.parent
            if not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(prefix=self.cache_file.name, dir=str(parent))
            try:
                with os.fdopen(fd, 'w', encoding='utf8') as fp:
                    json.dump(data, fp, ensure_ascii=False, indent=4)
                    fp.flush()
                    os.fsync(fp.fileno())
                os.replace(tmp_path, str(self.cache_file))
            except Exception as e:
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except Exception:
                    pass
                else:
                    pass
                logger.error(f'Failed to write cache atomically: {e}')
            except IOError as e:
                    logger.error(f'Failed to write cache: {e}')
    @staticmethod
    def _lookup(data, question, norm) -> Optional[str]:
        if not isinstance(data, dict) or not data:
            return None
        v = data.get(question)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if norm:
            v = data.get(_CACHE_NORM_PREFIX + norm)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return None

    def _read_shared(self) -> dict:
        if self.shared_file is None:
            return {}
        with self._lock:
            try:
                if not self.shared_file.is_file():
                    return {}
                with self.shared_file.open('r', encoding='utf8') as fp:
                    d = json.load(fp)
                return d if isinstance(d, dict) else {}
            except Exception as e:
                logger.error(f'读取共享题库失败: {e}')
                return {}

    def _write_shared(self, data: dict) -> None:
        if self.shared_file is None:
            return
        with self._lock:
            try:
                parent = self.shared_file.parent
                if not parent.exists():
                    parent.mkdir(parents=True, exist_ok=True)
                fd, tmp_path = tempfile.mkstemp(prefix=self.shared_file.name, dir=str(parent))
                try:
                    with os.fdopen(fd, 'w', encoding='utf8') as fp:
                        json.dump(data, fp, ensure_ascii=False, indent=2)
                        fp.flush()
                        os.fsync(fp.fileno())
                    os.replace(tmp_path, str(self.shared_file))
                except Exception:
                    try:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
                    except Exception:
                        pass
                    raise
            except Exception as e:
                logger.error(f'写入共享题库失败: {e}')

    def get_cache(self, question: str) -> Optional[str]:
        key = (question or '').strip()
        if not key:
            return None
        norm = normalize_question(key)
        data = self._read_cache()
        hit = self._lookup(data, key, norm)
        if hit is not None:
            return hit
        shared = self._read_shared()
        hit = self._lookup(shared, key, norm)
        if hit is not None:
            try:
                data[key] = hit
                if norm:
                    data[_CACHE_NORM_PREFIX + norm] = hit
                self._write_cache(data)
            except Exception as e:
                logger.debug(f'命中共享题库但回写本地失败: {e}')
            logger.info(f'共享题库命中：{key} -> {hit}')
            return hit
        return None

    def add_cache(self, question: str, answer: str) -> None:
        key = (question or '').strip()
        if not key or not isinstance(answer, str):
            return
        ans = answer.strip()
        if not ans:
            return
        norm = normalize_question(key)
        with self._lock:
            data = self._read_cache()
            data[key] = ans
            if norm:
                data[_CACHE_NORM_PREFIX + norm] = ans
            self._write_cache(data)
        if self.shared_file is None:
            return
        lock_path = str(self.shared_file) + '.lock'
        got = False
        deadline = time.time() + 3.0
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                got = True
                break
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(lock_path) > 30:
                        os.remove(lock_path)
                        continue
                except Exception:
                    pass
                if time.time() > deadline:
                    logger.debug('共享题库写锁等待超时，改为直接写入')
                    break
                time.sleep(0.05)
            except Exception:
                break
        with self._lock:
            sdata = self._read_shared()
            stale = sdata.get(key) != ans or (norm and sdata.get(_CACHE_NORM_PREFIX + norm) != ans)
            if stale:
                sdata[key] = ans
                if norm:
                    sdata[_CACHE_NORM_PREFIX + norm] = ans
                self._write_shared(sdata)
        if got:
            try:
                os.remove(lock_path)
            except Exception:
                pass


class Tiku(ABC):
    CONFIG_PATH = os.path.join(os.getcwd(), 'config.ini')
    DISABLE = False
    SUBMIT = False
    COVER_RATE = 0.8
    true_list = None
    false_list = None
    def __init__(self, config_path: Optional[str]=None) -> None:
        """\n初始化题库基类。\n\nArgs:\n    config_path: 配置文件路径，若为 None 则使用默认的 CONFIG_PATH。\n"""
        self._name = None
        self._api = None
        self._conf = None
        self._config_path = config_path or self.CONFIG_PATH
        self.true_list = []
        self.false_list = []
    @property
    def name(self):
        return self._name
    @name.setter
    def name(self, value):
        self._name = value
    @property
    def api(self):
        return self._api
    @api.setter
    def api(self, value):
        self._api = value
    @property
    def token(self):
        return self._token
    @token.setter
    def token(self, value):
        self._token = value
    def init_tiku(self):
        if not self._conf:
            self.config_set(self._get_conf())
        if not self.DISABLE:
            self.SUBMIT = True if self._conf.get('submit', 'true') == 'true' else False
            self.COVER_RATE = float(self._conf.get('cover_rate', '0.8'))
            self.true_list = self._conf.get('true_list', '正确,对,√,是').split(',')
            self.false_list = self._conf.get('false_list', '错误,错,×,否,不对,不正确').split(',')
            self._init_tiku()
    def _init_tiku(self):
        return
    def config_set(self, config):
        self._conf = config
    def _get_conf(self):
        """\n从默认配置文件查询配置, 如果未能查到, 停用题库\n"""
        try:
            config = configparser.ConfigParser()
            config.read(self._config_path, encoding='utf8')
            return config['tiku']
        except (KeyError, FileNotFoundError):
            logger.info('未找到tiku配置, 已忽略题库功能')
            self.DISABLE = True
            return None
    @property
    def _is_manual_mode(self) -> bool:
        return getattr(self, 'is_manual', False) or self.__class__.__name__ == 'TikuManual' or (self.__class__.__name__ == 'TikuFallback' and any((getattr(p, 'is_manual', False) or p.__class__.__name__ == 'TikuManual' for p in getattr(self, 'providers', []))))
    def query(self, q_info: dict) -> Optional[str]:
        if self.DISABLE:
            return
        else:
            if not self._is_manual_mode:
                logger.debug(f'原始标题：{q_info['title']}')
            q_info['title'] = sub('^\\d+', '', q_info['title'])
            q_info['title'] = sub('（\\d+\\.\\d+分）$', '', q_info['title'])
            if not self._is_manual_mode:
                logger.debug(f'处理后标题：{q_info['title']}')
            if not getattr(self, 'work_feedback', None):
                cache_dao = CacheDAO()
                answer = cache_dao.get_cache(q_info['title'])
                if answer:
                    logger.info(f'从缓存中获取答案：{q_info['title']} -> {answer}')
                    return answer.strip()
                else:
                    answer = self._query(q_info)
                    return
            else:
                answer = self._query(q_info)
                if answer:
                    answer = answer.strip()
                    logger.info(f'从{self.name}获取答案：{q_info['title']} -> {answer}')
                    if check_answer(answer, q_info['type'], self):
                        cache_dao.add_cache(q_info['title'], answer)
                        return answer
                    else:
                        logger.info(f'从{self.name}获取到的答案类型与题目类型不符，已舍弃')
                        return
                else:
                    logger.error(f'从{self.name}获取答案失败：{q_info['title']}')
                    return
    def query_all(self, q_list: list[dict], query_delay: float=0.0) -> list[Optional[str]]:
        if self.DISABLE:
            return [None] * len(q_list)
        else:
            results = [None] * len(q_list)
            pending_indices = []
            cache_dao = CacheDAO()
            skip_cache = bool(getattr(self, 'work_feedback', None))
            for idx, q in enumerate(q_list):
                if not self._is_manual_mode:
                    logger.debug(f'原始标题：{q['title']}')
                q['title'] = sub('^\\d+', '', q['title'])
                q['title'] = sub('（\\d+\\.\\d+分）$', '', q['title'])
                if not self._is_manual_mode:
                    logger.debug(f'处理后标题：{q['title']}')
                if skip_cache:
                    pending_indices.append(idx)
                else:
                    answer = cache_dao.get_cache(q['title'])
                    if answer:
                        logger.info(f'从缓存中获取答案：{q['title']} -> {answer}')
                        results[idx] = answer.strip()
                    else:
                        pending_indices.append(idx)
            if not pending_indices:
                return results
            else:
                sub_q_list = [q_list[idx] for idx in pending_indices]
                sub_results = self._query_all(sub_q_list, query_delay=query_delay)
                if not isinstance(sub_results, list):
                    logger.error(f'{self.name} _query_all 返回结果格式异常，期望列表')
                    sub_results = [None] * len(pending_indices)
                else:
                    if len(sub_results) != len(pending_indices):
                        logger.error(f'{self.name} _query_all 返回结果长度不匹配，期望 {len(pending_indices)}，实际 {len(sub_results)}')
                        sub_results = list(sub_results) + [None] * (len(pending_indices) - len(sub_results))
                        sub_results = sub_results[:len(pending_indices)]
                for idx, ans in zip(pending_indices, sub_results):
                    q_info = q_list[idx]
                    if ans:
                        ans = ans.strip()
                        logger.info(f'从{self.name}获取答案：{q_info['title']} -> {ans}')
                        if check_answer(ans, q_info['type'], self):
                            cache_dao.add_cache(q_info['title'], ans)
                            results[idx] = ans
                        else:
                            logger.info(f'从{self.name}获取到的答案类型与题目类型不符，已舍弃')
                    else:
                        logger.error(f'从{self.name}获取答案失败：{q_info['title']}')
                return results
    @abstractmethod
    def _query(self, q_info: dict) -> Optional[str]:
        """\n查询接口, 交由自定义题库实现\n"""
        return
    def set_work_feedback(self, feedback) -> None:
        """\n设置上一轮章节检测的错误反馈，供支持反馈的大模型题库在重新作答时参考。\n\nArgs:\n    feedback: 错误反馈，可以是 str 或 list[str]（描述哪些题目答错、正确答案是什么）\n"""
        return
    def _query_all(self, q_list: list[dict], query_delay: float=0.0) -> list[Optional[str]]:
        """\n批量查询的实现接口，默认循环调用单个查询 _query。\n子类若有批量查询或交互需求（如手动模式），可重写此方法。\n"""
        results = []
        for q in q_list:
            if query_delay > 0:
                time.sleep(query_delay)
            try:
                results.append(self._query(q))
            except Exception as e:
                logger.error(f'{self.name} 查询单个题目发生异常: {e}')
                results.append(None)
        return results
    @staticmethod
    def get_tiku_from_config(config: Optional[dict]=None, config_path: Optional[str]=None):
        """\n从配置文件加载题库, 这个配置可以是用户提供, 可以是默认配置文件\n"""
        conf = config
        path = config_path or Tiku.CONFIG_PATH
        if not conf:
            try:
                config_parser = configparser.ConfigParser()
                config_parser.read(path, encoding='utf8')
                conf = config_parser['tiku']
            except (KeyError, FileNotFoundError):
                logger.error('未找到题库配置, 已忽略题库功能')
                dummy = DummyTiku(config_path=path)
                return dummy
        try:
            cls_name = conf['provider']
            if not cls_name:
                raise KeyError
        except KeyError:
            logger.error('未找到题库配置, 已忽略题库功能')
            dummy = DummyTiku(config_path=path)
            return dummy
        providers = [name.strip() for name in cls_name.split(',') if name.strip()]
        if not providers:
            logger.error('题库provider配置为空, 已忽略题库功能')
            dummy = DummyTiku(config_path=path)
            return dummy
        else:
            invalid_providers = [name for name in providers if name not in PROVIDER_REGISTRY]
            if invalid_providers:
                logger.error(f'题库provider配置无效: {', '.join(invalid_providers)}')
                dummy = DummyTiku(config_path=path)
                return dummy
            else:
                if len(providers) == 1:
                    provider_cls = PROVIDER_REGISTRY[providers[0]]
                    if not isinstance(provider_cls, type) or not issubclass(provider_cls, Tiku):
                        logger.error(f'题库provider配置无效: {providers[0]}')
                        dummy = DummyTiku(config_path=path)
                        return dummy
                    else:
                        new_cls = provider_cls(config_path=path)
                        new_cls.config_set(conf)
                        return new_cls
                else:
                    chain_providers = []
                    for provider_name in providers:
                        provider_cls = PROVIDER_REGISTRY[provider_name]
                        if not isinstance(provider_cls, type) or not issubclass(provider_cls, Tiku):
                            logger.error(f'题库provider配置无效: {provider_name}')
                            dummy = DummyTiku(config_path=path)
                            return dummy
                        else:
                            provider = provider_cls(config_path=path)
                            provider.config_set(conf)
                            chain_providers.append(provider)
                    fallback = TikuFallback(chain_providers, config_path=path)
                    fallback.config_set(conf)
                    return fallback
    def judgement_select(self, answer: str) -> bool:
        """\n这是一个专用的方法, 要求配置维护两个选项列表, 一份用于正确选项, 一份用于错误选项, 以应对题库对判断题答案响应的各种可能的情况\n它的作用是将获取到的答案answer与可能的选项列对比并返回对应的布尔值\n"""
        if self.DISABLE:
            return False
        else:
            answer = answer.strip().lower()
            if answer in ['true', 't', '1', '对', '正确', '√', '是', 'yes', 'y']:
                return True
            else:
                if answer in ['false', 'f', '0', '错', '错误', '×', '否', 'no', 'n', '不对', '不正确']:
                    return False
                else:
                    if answer in [x.lower() for x in self.true_list] or answer in self.true_list:
                        return True
                    else:
                        if answer in [x.lower() for x in self.false_list] or answer in self.false_list:
                            return False
                        else:
                            logger.error(f'无法判断答案 -> {answer} 对应的是正确还是错误, 请自行判断并加入配置文件重启脚本, 本次将会随机选择选项')
                            return random.choice([True, False])
    def get_submit_params(self):
        """\n这是一个专用方法, 用于根据当前设置的提交模式, 响应对应的答题提交API中的pyFlag值\n"""
        if self.SUBMIT:
            return ''
        else:
            return '1'
    def check_llm_connection(self) -> bool:
        """\n检查大模型连接是否可用\n默认返回 True（非大模型题库不需要检查）\n"""
        return True
class TikuFallback(Tiku):
    def __init__(self, providers=None, config_path: Optional[str]=None):
        """初始化多题库回退."""
        super().__init__(config_path)
        self.name = '多题库回退'
        self.providers = providers or []
        self.skip_answer_validation = True
    def _init_tiku(self):
        active = []
        for provider in self.providers:
            try:
                provider.init_tiku()
                if not provider.DISABLE:
                    active.append(provider)
            except Exception as e:
                logger.error(f'初始化题库 {provider.name} 失败: {e}')
        self.providers = active
        if not self.providers:
            logger.error('多题库回退初始化失败: 没有可用题库')
            self.DISABLE = True
        else:
            logger.info(f'多题库回退已启用，查询顺序: {', '.join([p.__class__.__name__ for p in self.providers])}')
    def _query(self, q_info: dict) -> Optional[str]:
        for provider in self.providers:
            try:
                answer = provider._query(q_info)
            except Exception as e:
                provider_id = f'{provider.name}({provider.__class__.__name__})'
                logger.exception(f'{self.name} 查询时 {provider_id} 异常: {e}')
            else:
                if not answer:
                    logger.info(f'{provider.name} 未命中，回退到下一个题库')
                    continue
                else:
                    if check_answer(answer, q_info['type'], provider):
                        logger.info(f'{provider.name} 命中答案')
                        return answer
                    else:
                        logger.info(f'{provider.name} 返回答案类型不符，回退到下一个题库')
        return None
    def _query_all(self, q_list: list[dict], query_delay: float=0.0) -> list[Optional[str]]:
        results = [None] * len(q_list)
        pending_indices = list(range(len(q_list)))
        for provider in self.providers:
            if not pending_indices:
                return results
                break
            else:
                if provider.DISABLE:
                    continue
                else:
                    sub_q_list = [q_list[idx] for idx in pending_indices]
                    try:
                        sub_results = provider.query_all(sub_q_list, query_delay=query_delay)
                    except Exception as e:
                        provider_id = f'{provider.name}({provider.__class__.__name__})'
                        logger.exception(f'{self.name} 批量查询时 {provider_id} 异常: {e}')
                    else:
                        if not isinstance(sub_results, list):
                            logger.error(f'{provider.name} 批量查询返回数据格式异常（非列表），跳过该题库')
                            continue
                        else:
                            if len(sub_results) != len(pending_indices):
                                logger.error(f'{provider.name} 批量查询返回结果长度（{len(sub_results)}）与请求题目数（{len(pending_indices)}）不匹配，跳过该题库以防答案错位')
                                continue
                            else:
                                next_pending_indices = []
                                for orig_idx, ans in zip(pending_indices, sub_results):
                                    if ans:
                                        logger.info(f'{provider.name} 命中答案: {q_list[orig_idx]['title']} -> {ans}')
                                        results[orig_idx] = ans
                                    else:
                                        logger.info(f'{provider.name} 未命中或返回答案无效，将回退')
                                        next_pending_indices.append(orig_idx)
                                pending_indices = next_pending_indices
        else:
            return results
    def set_work_feedback(self, feedback) -> None:
        """将章节检测错误反馈转发给支持反馈的子题库（如 AI 大模型）."""
        for provider in self.providers:
            if hasattr(provider, 'set_work_feedback'):
                try:
                    provider.set_work_feedback(feedback)
                except Exception as e:
                    logger.warning(f'向子题库 {provider.name} 设置错误反馈失败: {e}')
    def check_llm_connection(self) -> bool:
        for provider in self.providers:
            if not provider.check_llm_connection():
                logger.error(f'{provider.name} 连接检查失败')
                return False
        return True
class TikuYanxi(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化言溪题库实例."""
        super().__init__(config_path)
        self.name = '言溪题库'
        self.api = 'https://tk.enncy.cn/query'
        self._token = None
        self._token_index = 0
        self._times = 100
    def _query(self, q_info: dict):
        res = requests.get(self.api, params={'question': q_info['title'], 'token': self._token}, verify=False, timeout=15)
        if res.status_code == 200:
            res_json = res.json()
            if not res_json['code']:
                if self._times == 0 or '次数不足' in res_json['data']['answer']:
                    logger.info('TOKEN查询次数不足, 将会更换并重新搜题')
                    self._token_index += 1
                    self.load_token()
                    return self._query(q_info)
                else:
                    logger.error(f'{self.name}查询失败:\n\t剩余查询数{res_json['data'].get('times', f'{self._times}(仅参考)')}:\n\t消息:{res_json['message']}')
            else:
                self._times = res_json['data'].get('times', self._times)
                return res_json['data']['answer'].strip()
        else:
            logger.error(f'{self.name}查询失败:\n{res.text}')
    def load_token(self):
        token_list = self._conf.get('tokens', '').split(',')
        if self._token_index == len(token_list):
            logger.error('TOKEN用完, 请自行更换再重启脚本')
            raise PermissionError(f'{self.name} TOKEN 已用完, 请更换')
        else:
            self._token = token_list[self._token_index]
    def _init_tiku(self):
        self.load_token()
class TikuGo(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化GO题实例."""
        super().__init__(config_path)
        self.name = 'GO题（网课小工具题库）'
        self.api = 'https://q.icodef.com/wyn-nb?v=4'
        self._headers = {'Authorization': '', 'Content-Type': 'application/x-www-form-urlencoded'}
        self._request_lock = threading.Lock()
        self._last_request_time = 0.0
        self._min_interval = 1.0
        self._retry_times = 3
        self._retry_backoff = 1.2
    def _sleep_for_next_request(self) -> None:
        with self._request_lock:
            now = time.time()
            wait_time = max(0.0, self._last_request_time + self._min_interval - now)
            self._last_request_time = now + wait_time
        if wait_time > 0:
            time.sleep(wait_time)
    def _mark_request_finished(self) -> None:
        with self._request_lock:
            self._last_request_time = time.time()
    def _request_question(self, question: str, attempt: int) -> Optional[requests.Response]:
        try:
            self._sleep_for_next_request()
            res = requests.post(self.api, data={'question': question}, headers=self._headers, verify=True, timeout=15)
            self._mark_request_finished()
            return res
        except requests.exceptions.RequestException as e:
            logger.error(f'{self.name}查询异常 ({attempt}/{self._retry_times}): {e}')
            self._mark_request_finished()
            return None
    def _parse_response(self, res: requests.Response) -> Optional[dict]:
        if res.status_code != 200:
            logger.error(f'{self.name}查询失败: 状态码 {res.status_code}, 响应: {res.text}')
            return
        else:
            try:
                res_json = res.json()
            except ValueError:
                logger.error(f'{self.name}查询失败: 返回内容不是有效JSON, 响应: {res.text}')
                return
            try:
                code = int(str(res_json.get('code', '')).strip())
            except ValueError:
                code = 0
            answer = str(res_json.get('data', '')).strip()
            msg = str(res_json.get('msg', '')).strip()
            raw_text = f'{answer} {msg}'
            is_throttled = any((key in raw_text for key in ['流控限制', '速度太快', '并发限制', '忙不过来']))
            return {'code': code, 'answer': answer, 'msg': msg, 'is_throttled': is_throttled}
    def _sleep_retry(self, attempt: int, reason: str, include_min_interval: bool=False) -> None:
        if include_min_interval:
            sleep_seconds = max(self._min_interval, self._retry_backoff * attempt)
        else:
            sleep_seconds = self._retry_backoff * attempt
        logger.warning(f'{self.name}{reason}，{sleep_seconds:.1f}s 后重试 ({attempt}/{self._retry_times})')
        time.sleep(sleep_seconds)
    @staticmethod
    def _is_placeholder_answer(answer: str, msg: str) -> bool:
        return '李恒雅' in answer or '李恒雅' in msg
    def _query(self, q_info: dict):
        title = q_info.get('title', '')
        candidates = [title, re.sub('^【[^】]+】\\s*', '', title).strip(), re.sub('^\\[[^\\]]+\\]\\s*', '', title).strip()]
        seen = set()
        normalized_titles = []
        for item in candidates:
            if item and item not in seen:
                    seen.add(item)
                    normalized_titles.append(item)
        for query_title in normalized_titles:
            answer = self._query_once(query_title)
            if answer:
                return answer
        return
    def _query_once(self, question: str) -> Optional[str]:
        for attempt in range(1, self._retry_times + 1):
            res = self._request_question(question, attempt)
            if res is None:
                if attempt < self._retry_times:
                    self._sleep_retry(attempt, '查询异常', include_min_interval=True)
                    continue
                else:
                    return None
            else:
                parsed = self._parse_response(res)
                if not parsed:
                    return
                else:
                    code = parsed['code']
                    answer = parsed['answer']
                    msg = parsed['msg']
                    is_throttled = parsed['is_throttled']
                    if code != 1:
                        if is_throttled and attempt < self._retry_times:
                                self._sleep_retry(attempt, '触发流控')
                                continue
                        logger.info(f'{self.name}未命中或失败: {msg or '未知错误'}')
                        return
                    else:
                        if not answer:
                            return
                        else:
                            if self._is_placeholder_answer(answer, msg):
                                if is_throttled and attempt < self._retry_times:
                                    self._sleep_retry(attempt, '命中流控提示')
                                else:
                                    return None
                            else:
                                return answer
        return
    def _init_tiku(self):
        self._headers['Authorization'] = self._conf.get('go_authorization', self._headers['Authorization'])
        try:
            min_interval = float(self._conf.get('go_min_interval', self._min_interval))
            if min_interval < 0:
                raise ValueError('go_min_interval must be non-negative')
            else:
                self._min_interval = min_interval
        except (TypeError, ValueError):
            logger.warning(f'{self.name}配置 go_min_interval 无效，使用默认值 {self._min_interval}')
        try:
            retry_times = int(self._conf.get('go_retry_times', self._retry_times))
            if retry_times < 1:
                raise ValueError('go_retry_times must be >= 1')
            else:
                self._retry_times = retry_times
        except (TypeError, ValueError):
            logger.warning(f'{self.name}配置 go_retry_times 无效，使用默认值 {self._retry_times}')
        try:
            retry_backoff = float(self._conf.get('go_retry_backoff', self._retry_backoff))
            if retry_backoff < 0:
                raise ValueError('go_retry_backoff must be non-negative')
            else:
                self._retry_backoff = retry_backoff
        except (TypeError, ValueError):
            logger.warning(f'{self.name}配置 go_retry_backoff 无效，使用默认值 {self._retry_backoff}')
class TikuLike(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化LIKE知识库实例."""
        super().__init__(config_path)
        self.name = 'LIKE知识库'
        self.ver = '2.0.0'
        self.query_api = 'https://app.datam.site/api/v1/query'
        self.models_api = 'https://app.datam.site/api/v1/query/models'
        self.balance_api = 'https://app.datam.site/api/v1/balance'
        self.homepage = 'https://www.datam.site'
        self._model = None
        self._timeout = 300
        self._retry = True
        self._retry_times = 3
        self._tokens = []
        self._balance = {}
        self._search = False
        self._vision = True
        self._count = 0
        self._headers = {'Content-Type': 'application/json'}
    def _query(self, q_info: dict=None):
        if not q_info:
            logger.error('当前无题目信息，请检查')
            return ''
        q_info_map = {'single': '【单选题】', 'multiple': '【多选题】', 'completion': '【填空题】', 'judgement': '【判断题】'}
        q_info_prefix = q_info_map.get(q_info['type'], '【其他类型题目】')
        options = ', '.join(q_info['options']) if isinstance(q_info['options'], list) else q_info['options']
        question = f'{q_info_prefix}{q_info['title']}\n'
        if q_info['type'] in ['single', 'multiple']:
            question += f'选项为: {options}\n'
        token = random.choice(self._tokens)
        if self._balance.get(token, 0) <= 0:
            logger.error(f'{self.name}当前Token查询次数不足: ...{token[(-5):]}')
            available_tokens = [t for t in self._tokens if self._balance.get(t, 0) > 0]
            if available_tokens:
                token = random.choice(available_tokens)
            else:
                logger.error(f'{self.name}所有Token查询次数都不足')
                return
        ans = None
        try_times = 0
        if not ans and self._retry and (try_times < self._retry_times):
            ans = self._query_single(token, question)
            try_times += 1
            if ans:
                self._balance[token] -= 1
                logger.info(f'使用Token ...{token[(-5):]} 查询成功，剩余次数: {self._balance[token]}')
                if try_times < self._retry_times:
                    logger.warning(f'使用Token ...{token[(-5):]} 查询失败，进行第 {try_times + 1} 次重试...')
        self._count = (self._count + 1) % 10
        if self._count == 0:
            self.update_times()
        return ans
    def _query_single(self, token: str='', query: str='') -> str:
        """\n查询单个问题的答案\n\nArgs:\n    token: API访问令牌\n    query: 查询的问题内容\n    \nReturns:\n    查询到的答案，如果失败则返回None\n"""
        if not token:
            logger.error(f'{self.name}查询失败: 未提供有效的token')
            return
        else:
            if not query:
                logger.error(f'{self.name}查询失败: 查询内容为空')
                return
            else:
                temp_headers = self._headers.copy()
                temp_headers['Authorization'] = f'Bearer {token}'
                request_data = {'query': query, 'model': self._model if self._model else '', 'search': self._search, 'vision': self._vision}
                try:
                    res = requests.post(self.query_api, json=request_data, headers=temp_headers, verify=False, timeout=self._timeout)
                except requests.exceptions.Timeout:
                    logger.error(f'{self.name}查询超时: 请求超过300秒')
                    return None
                except requests.exceptions.ConnectionError:
                    logger.error(f'{self.name}网络连接错误: 无法连接到API服务器')
                    return None
                except requests.exceptions.RequestException as e:
                    logger.error(f'{self.name}查询异常: \n{e}')
                except Exception as e:
                    logger.error(f'{self.name}查询发生未知错误: \n{e}')
                else:
                    if res.status_code == 200:
                        return self._parse_response(res)
                    else:
                        if res.status_code == 401:
                            logger.error(f'{self.name}认证失败: 请检查Token是否正确或已过期')
                            return
                        else:
                            if res.status_code == 429:
                                logger.error(f'{self.name}请求过于频繁: 已达到API速率限制')
                            else:
                                if res.status_code == 500:
                                    logger.error(f'{self.name}服务器内部错误: API服务暂时不可用')
                                else:
                                    if res.status_code == 400:
                                        logger.error(f'{self.name}请求参数错误: 请检查查询内容格式')
                                    else:
                                        if res.status_code == 403:
                                            logger.error(f'{self.name}访问被拒绝: 可能是Token权限不足')
                                        else:
                                            logger.error(f'{self.name}查询失败: 状态码 {res.status_code}, 响应内容: \n{res.text}')
    def _parse_response(self, response):
        """\n解析API响应\n\nArgs:\n    response: HTTP响应对象\n    \nReturns:\n    解析后的答案，如果解析失败则返回None\n"""
        try:
            res_json = response.json()
        except json.JSONDecodeError:
            logger.error(f'{self.name}响应解析失败: 响应不是有效的JSON格式')
            return None
        except Exception as e:
            logger.error(f'{self.name}响应解析异常: {e}')
            return None
        msg = res_json.get('message', '')
        if msg:
            logger.info(f'{self.name}响应消息: {msg}')
        results = res_json.get('results', {})
        if results and (not isinstance(results, dict)):
            logger.error(f'{self.name}查询结果格式错误: API返回结果中results字段格式不正确')
            return
        else:
            output = results.get('output', None)
            if output is None or not isinstance(output, dict):
                logger.error(f'{self.name}查询结果中output字段格式错误或不存在')
                return
            else:
                q_type = output.get('questionType', None)
                if q_type is None:
                    logger.error(f'{self.name}查询结果中questionType字段不存在')
                    return
                else:
                    answer = output.get('answer', None)
                    if answer is None:
                        logger.error(f'{self.name}查询结果中answer字段不存在')
                        return
                    else:
                        return self._extract_answer_by_type(q_type, answer)
    def _extract_answer_by_type(self, q_type: str, answer: dict) -> str:
        """
根据题目类型提取答案

Args:
    q_type: 题目类型
    answer: 答案字典
    
Returns:
    提取的答案文本
"""
        if not isinstance(answer, dict):
            logger.error(f'{self.name}答案格式错误: 不是有效的字典格式')
            return None

        if q_type == 'CHOICE':
            selected_options = answer.get('selectedOptions', None)
            if selected_options is not None:
                if isinstance(selected_options, list) and selected_options:
                    # 过滤掉None和空字符串
                    valid_options = [opt for opt in selected_options if opt is not None and str(opt).strip()]
                    if valid_options:
                        return '\n'.join(str(opt) for opt in valid_options)
                    else:
                        logger.error(f'{self.name}CHOICE类型题目没有有效的选项内容')
                else:
                    logger.error(f'{self.name}CHOICE类型题目没有有效的选项内容')
            else:
                logger.error(f'{self.name}CHOICE类型题目缺少selectedOptions字段')
        elif q_type == 'FILL_IN_BLANK':
            blanks = answer.get('blanks', None)
            if blanks is not None:
                if isinstance(blanks, list) and blanks:
                    # 过滤掉None和空字符串
                    valid_blanks = [blank for blank in blanks if blank is not None and str(blank).strip()]
                    if valid_blanks:
                        return '\n'.join(str(blank) for blank in valid_blanks)
                    else:
                        logger.error(f'{self.name}FILL_IN_BLANK类型题目没有有效的填空内容')
                else:
                    logger.error(f'{self.name}FILL_IN_BLANK类型题目没有有效的填空内容')
            else:
                logger.error(f'{self.name}FILL_IN_BLANK类型题目缺少blanks字段')
        elif q_type == 'JUDGMENT':
            is_correct = answer.get('isCorrect', None)
            if is_correct is not None:
                return '正确' if is_correct else '错误'
            else:
                logger.error(f'{self.name}JUDGMENT类型题目缺少isCorrect字段')
        else:
            otherText = answer.get('otherText', None)
            if otherText is not None:
                return str(otherText)
            else:
                logger.error(f'{self.name}未知题目类型{q_type}且缺少otherText字段')

        return None

    def get_api_balance(self, token: str=''):
        if not token:
            logger.error(f'{self.name}获取余额失败: 未提供有效的token')
            return 0
        else:
            temp_headers = self._headers.copy()
            temp_headers['Authorization'] = f'Bearer {token}'
            try:
                res = requests.get(self.balance_api, headers=temp_headers, verify=False, timeout=self._timeout)
                if res.status_code == 200:
                    res_json = res.json()
                    return int(res_json.get('balance', 0))
                else:
                    logger.error(f'{self.name}请求余额接口失败，状态码: {res.status_code}')
                    return 0
            except requests.exceptions.Timeout:
                logger.error(f'{self.name}获取余额超时: 请求超过30秒')
                return 0
            except requests.exceptions.ConnectionError:
                logger.error(f'{self.name}网络连接错误: 无法连接到余额查询API服务器')
                return 0
            except ValueError:
                logger.error(f'{self.name}余额响应解析失败: 响应格式不正确')
                return 0
            except Exception as e:
                logger.error(f'{self.name}Token余额查询过程中出现错误: {e}')
                return 0
    def update_times(self) -> None:
        if not self._tokens:
            logger.warning(f'{self.name}未加载任何Token, 无法更新余额')
            return
        else:
            for token in self._tokens:
                balance = self.get_api_balance(token)
                self._balance[token] = balance
                logger.info(f'当前LIKE知识库Token: ...{token[(-5):]} 的剩余查询次数为: {balance} (仅供参考, 实际次数以查询结果为准)')
    def load_tokens(self) -> None:
        tokens_str = self._conf.get('tokens')
        if not tokens_str:
            logger.error(f'{self.name}配置中未找到tokens')
            self._tokens = []
            return
        else:
            if ',' in tokens_str:
                tokens = [token.strip() for token in tokens_str.split(',') if token.strip()]
            else:
                tokens = [tokens_str.strip()] if tokens_str.strip() else []
            self._tokens = tokens
            if not self._tokens:
                logger.warning(f'{self.name}未加载任何有效的Token')
    def load_config(self) -> None:
        self._search = self._conf.get('likeapi_search', False)
        self._model = self._conf.get('likeapi_model', None)
        self._vision = self._conf.get('likeapi_vision', True)
        self._retry = self._conf.get('likeapi_retry', True)
        self._retry_times = int(self._conf.get('likeapi_retry_times', 3))
    def _init_tiku(self) -> None:
        self.load_config()
        self.load_tokens()
        if self._tokens:
            self.update_times()
        else:
            logger.error(f'{self.name}初始化失败: 未加载任何有效的Token')
            self.DISABLE = True
class TikuAdapter(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化TikuAdapter题库实例."""
        super().__init__(config_path)
        self.name = 'TikuAdapter题库'
        self.api = ''
    def _query(self, q_info: dict):
        if q_info['type'] == 'single':
            type = 0
        else:
            if q_info['type'] == 'multiple':
                type = 1
            else:
                if q_info['type'] == 'completion':
                    type = 2
                else:
                    if q_info['type'] == 'judgement':
                        type = 3
                    else:
                        type = 4
        options = q_info['options']
        res = requests.post(self.api, json={'question': q_info['title'], 'options': [sub('^[A-Za-z]\\.?、?\\s?', '', option) for option in options.split('\n')], 'type': type}, verify=False, timeout=15)
        if res.status_code == 200:
            res_json = res.json()
            if not len(res_json['answer']['bestAnswer']):
                logger.error('查询失败, 返回：' + res.text)
                return
            else:
                sep = '\n'
                return sep.join(res_json['answer']['bestAnswer']).strip()
        else:
            return None
    def _init_tiku(self):
        self.api = self._conf.get('url', '')
_COMPLETION_PROMPT = (
    '本题为填空题，每个空只填原文或通行说法中的标准词语（人名、地名、书名、篇名、朝代、术语、数字），'
    '每个空最多 8 个字。不要写完整句子，不要加书名号、引号、括号、标点、序号或解释。'
)


def _completion_prompt(q_info: dict) -> str:
    """构造填空题提示词: 按题干识别出的空数给出精确数量约束, 并要求只输出标准词语"""
    try:
        blank_count = int(q_info.get('blankCount') or 0)
    except (TypeError, ValueError):
        blank_count = 0
    prompt = _COMPLETION_PROMPT
    if blank_count > 1:
        prompt += '本题共有 %d 个空，请严格按空的先后顺序输出 %d 个元素。' % (blank_count, blank_count)
    elif blank_count == 1:
        prompt += '本题只有 1 个空，只输出 1 个元素。'
    prompt += '以json格式输出正确的答案，示例回答：{"Answer": ["答案1","答案2"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。'
    return prompt



class AI(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化AI大模型答题实现."""
        super().__init__(config_path)
        self.name = 'AI大模型答题'
        self.last_request_time = None
        self._lock = threading.Lock()
        self.work_feedback = None
    def set_work_feedback(self, feedback) -> None:
        """\n设置章节检测上一轮的错误反馈，供重新作答时参考。\n\nArgs:\n    feedback: str 或 list[str]，描述答错的题目与正确答案\n"""
        self.work_feedback = feedback
    def _build_work_feedback_text(self) -> str:
        """将 work_feedback 转为提示词文本."""
        fb = self.work_feedback
        if not fb:
            return ''
        else:
            if isinstance(fb, str):
                return fb
            else:
                lines = ['你上一次作答的章节检测中有以下题目回答错误，请根据题目与正确答案仔细思考错因，纠正你的判断，本次作答务必保证每道题都正确：']
                for item in fb:
                    lines.append(str(item))
                return '\n'.join(lines)
    def _is_deepseek_v4(self) -> bool:
        return 'api.deepseek.com' in (self.endpoint or '').lower() and (self.model or '').lower().startswith('deepseek-v4')
    def _completion_kwargs(self, **kwargs):
        if self._is_deepseek_v4():
            kwargs['extra_body'] = {'thinking': {'type': 'disabled'}}
        return kwargs
    def _wait_for_interval(self):
        if self.last_request_time:
            interval_time = time.time() - self.last_request_time
            if interval_time < self.min_interval_seconds:
                sleep_time = self.min_interval_seconds - interval_time
                logger.debug(f'API请求间隔过短, 等待 {sleep_time} 秒')
                time.sleep(sleep_time)
    def _query(self, q_info: dict):
        with self._lock:
            return self._query_locked(q_info)
    def _query_locked(self, q_info: dict):
        def remove_md_json_wrapper(md_str):
            pattern = '^\\s*```(?:json)?\\s*(.*?)\\s*```\\s*$'
            match = re.search(pattern, md_str, re.DOTALL)
            if match:
                return match.group(1).strip()
            else:
                return md_str.strip()
        if self.http_proxy:
            proxy = self.http_proxy
            httpx_client = httpx.Client(proxy=proxy)
            client = OpenAI(http_client=httpx_client, base_url=self.endpoint, api_key=self.key)
        else:
            client = OpenAI(base_url=self.endpoint, api_key=self.key)
        options_list = q_info['options'].split('\n')
        cleaned_options = [re.sub('^[A-Z]\\s*', '', option) for option in options_list]
        options = '\n'.join(cleaned_options)
        feedback_text = self._build_work_feedback_text()
        def _make_messages(system_content: str, user_content: str) -> list:
            """构造带反馈上下文的消息列表."""
            messages = [{'role': 'system', 'content': system_content}]
            if feedback_text:
                messages.append({'role': 'system', 'content': feedback_text})
            messages.append({'role': 'user', 'content': user_content})
            return messages
        self._wait_for_interval()
        self.last_request_time = time.time()
        if q_info['type'] == 'single':
            completion = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=_make_messages('本题为单选题，你只能选择一个选项，请根据题目和选项回答问题，以json格式输出正确的选项内容，示例回答：{\"Answer\": [\"答案\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料', f'题目：{q_info['title']}\n选项：{options}')))
        else:
            if q_info['type'] == 'multiple':
                completion = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=_make_messages('本题为多选题，你必须选择两个或以上选项，请根据题目和选项回答问题，以json格式输出正确的选项内容，示例回答：{\"Answer\": [\"答案1\",\n\"答案2\",\n\"答案3\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料', f'题目：{q_info['title']}\n选项：{options}')))
            else:
                if q_info['type'] == 'completion':
                    completion = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=_make_messages(_completion_prompt(q_info), f'题目：{q_info['title']}')))
                else:
                    if q_info['type'] == 'judgement':
                        completion = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=_make_messages('本题为判断题，你只能回答正确或者错误，请根据题目回答问题，以json格式输出正确的答案，示例回答：{\"Answer\": [\"正确\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料', f'题目：{q_info['title']}')))
                    else:
                        completion = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=_make_messages('本题为简答题，请根据题目给出简洁准确的答案，要点明确即可。如果答案分点，请用分号分隔。以json格式输出正确的答案，示例回答：{\"Answer\": [\"答案内容\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。', f'题目：{q_info['title']}')))
        def _parse_llm(comp) -> Optional[str]:
            try:
                response = json.loads(remove_md_json_wrapper(comp.choices[0].message.content))
                ans = response['Answer']
                if isinstance(ans, str):
                    ans = [ans]
                parts = [str(x).strip() for x in ans if str(x).strip()]
                if not parts:
                    return None
                return '\n'.join(parts).strip()
            except Exception:
                return None
        answer = _parse_llm(completion)
        if answer:
            return answer
        logger.error('无法解析大模型输出内容，重试一次')
        try:
            self._wait_for_interval()
            self.last_request_time = time.time()
            hint = '本题为填空题，请按空的顺序给出答案。' if q_info['type'] == 'completion' else ''
            retry = client.chat.completions.create(**self._completion_kwargs(model=self.model, messages=[
                {'role': 'system', 'content': '只输出一个 JSON 对象，格式严格为 {"Answer": ["答案"]}。不要输出任何解释、思考过程、换行或 MD 语法。'},
                {'role': 'user', 'content': (hint + '\n题目：' + q_info['title'] + (('\n选项：' + options) if options else ''))},
            ]))
            answer = _parse_llm(retry)
            if answer:
                logger.info('重试后成功解析大模型输出')
                return answer
        except Exception as e:
            logger.error(f'大模型重试请求失败: {e}')
        return None
    def _init_tiku(self):
        self.endpoint = self._conf.get('endpoint', 'https://api.deepseek.com/v1')
        self.key = self._conf.get('key', '')
        self.model = self._conf.get('model', 'deepseek-chat')
        self.http_proxy = self._conf.get('http_proxy', '')
        self.min_interval_seconds = int(self._conf.get('min_interval_seconds', '1'))
        if not (self.key or '').strip():
            # 没有 Key 时不要在每道题上重试刷屏：一次性停用，视频/文档照常刷
            self.DISABLE = True
            logger.warning('未配置 DeepSeek API Key，AI 答题已停用（视频/文档刷课不受影响）')
    def check_llm_connection(self) -> bool:
        """\n检查大模型连接是否可用\n发送一个简单的测试请求来验证 API 配置\n"""
        with self._lock:
            logger.info(f'正在检查 {self.name} 连接...')
            try:
                # 初始化客户端
                if self.http_proxy:
                    httpx_client = httpx.Client(proxy=self.http_proxy)
                    client = OpenAI(http_client=httpx_client, base_url=self.endpoint, api_key=self.key)
                else:
                    client = OpenAI(base_url=self.endpoint, api_key=self.key)

                # 限流等待
                self._wait_for_interval()
                self.last_request_time = time.time()

                # 发送测试请求
                completion = client.chat.completions.create(**self._completion_kwargs(
                    model=self.model,
                    messages=[
                        {
                            'role': 'user',
                            'content': '你好，请回答：1+1 等于几？只回答数字。'
                        }
                    ],
                    max_tokens=200
                ))

                # 统一检查响应
                if completion.choices:
                    msg = completion.choices[0].message
                    if msg.content or getattr(msg, 'reasoning_content', None):
                        logger.info(f'{self.name} 连接检查成功')
                        return True

                logger.error(f'{self.name} 连接检查失败：未收到响应')
                return False

            except Exception as e:
                logger.error(f'{self.name} 连接检查失败：{e}')
                return False

class SiliconFlow(Tiku):
    def __init__(self, config_path: Optional[str]=None):
        """初始化硅基流动大模型题库."""
        super().__init__(config_path)
        self.name = '硅基流动大模型'
        self.last_request_time = None
        self._lock = threading.Lock()
    def _wait_for_interval(self):
        if self.last_request_time:
            interval = time.time() - self.last_request_time
            if interval < self.min_interval:
                sleep_time = self.min_interval - interval
                logger.debug(f'API请求间隔过短, 等待 {sleep_time} 秒')
                time.sleep(sleep_time)
    def _query(self, q_info: dict):
        with self._lock:
            return self._query_locked(q_info)
    def _query_locked(self, q_info: dict):
        def remove_md_json_wrapper(md_str):
            pattern = '^\\s*```(?:json)?\\s*(.*?)\\s*```\\s*$'
            match = re.search(pattern, md_str, re.DOTALL)
            if match:
                return match.group(1).strip()
            else:
                return md_str.strip()
        headers = {'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json'}
        system_prompt = ''
        if q_info['type'] == 'single':
            system_prompt = '本题为单选题，请根据题目和选项选择唯一正确答案，输出的是选项的具体内容，而不是内容前的ABCD，并以JSON格式输出：示例回答：{\"Answer\": [\"正确选项内容\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料'
        else:
            if q_info['type'] == 'multiple':
                system_prompt = '本题为多选题，请选择所有正确选项，输出的是选项的具体内容，而不是内容前的ABCD，以JSON格式输出：示例回答：{\"Answer\": [\"选项1\",\"选项2\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料'
            else:
                if q_info['type'] == 'completion':
                    system_prompt = '本题为填空题，请根据题目上下文给出最准确的答案。如果有多个空，请按顺序分别填写，每个空的答案作为数组中的一个元素。以JSON格式输出：示例回答：{\"Answer\": [\"答案1\",\"答案2\"]}。如果只有一个空，就只输出一个元素。除此之外不要输出任何多余的内容，也不要使用MD语法。'
                else:
                    if q_info['type'] == 'judgement':
                        system_prompt = '本题为判断题，请回答\'正确\'或\'错误\'，以JSON格式输出：示例回答：{\"Answer\": [\"正确\"]}。除此之外不要输出任何多余的内容，也不要使用MD语法。如果你使用了互联网搜索，也请不要返回搜索的结果和参考资料'
                    else:
                        if q_info['type'] == 'shortanswer':
                            system_prompt = '本题为简答题，请根据题目给出简洁准确的答案，要点明确即可。以JSON格式输出：示例回答：{\"Answer\": [\"答案内容\"]}。如果答案分点，请用分号分隔。除此之外不要输出任何多余的内容，也不要使用MD语法。'
        payload = {'model': self.model_name, 'messages': [{'role': 'system', 'content': system_prompt}, {'role': 'user', 'content': f'题目：{q_info['title']}\n选项：{q_info['options']}'}], 'stream': False, 'max_tokens': 4096, 'temperature': 0.7, 'top_p': 0.7, 'response_format': {'type': 'text'}}
        self._wait_for_interval()
        try:
            response = requests.post(self.api_endpoint, headers=headers, json=payload, timeout=30)
            self.last_request_time = time.time()
            if response.status_code == 200:
                result = response.json()
                content = result['choices'][0]['message']['content']
                parsed = json.loads(remove_md_json_wrapper(content))
                return '\n'.join(parsed['Answer']).strip()
            else:
                logger.error(f'API请求失败：{response.status_code} {response.text}')
                return None
        except Exception as e:
            logger.error(f'硅基流动API异常：{e}')
            return None
    def _init_tiku(self):
        self.api_endpoint = self._conf.get('siliconflow_endpoint', 'https://api.siliconflow.cn/v1/chat/completions')
        self.api_key = self._conf.get('siliconflow_key', '')
        self.model_name = self._conf.get('siliconflow_model', 'deepseek-ai/DeepSeek-V3')
        self.min_interval = int(self._conf.get('min_interval_seconds', 3))
    def check_llm_connection(self) -> bool:
        """\n检查硅基流动大模型连接是否可用\n发送一个简单的测试请求来验证 API 配置\n"""
        with self._lock:
            logger.info(f'正在检查 {self.name} 连接...')
            try:
                headers = {'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json'}
                payload = {'model': self.model_name, 'messages': [{'role': 'user', 'content': '你好，请回答：1+1 等于几？只回答数字。'}], 'stream': False, 'max_tokens': 10, 'temperature': 0.7, 'top_p': 0.7, 'response_format': {'type': 'text'}}
                self._wait_for_interval()
                response = requests.post(self.api_endpoint, headers=headers, json=payload, timeout=30)
                self.last_request_time = time.time()
                if response.status_code == 200:
                    result = response.json()
                    if result.get('choices') and result['choices'][0]['message']['content']:
                        logger.info(f'{self.name} 连接检查成功')
                        return True
                    else:
                        logger.error(f'{self.name} 连接检查失败：未收到有效响应')
                        return False
                else:
                    logger.error(f'{self.name} 连接检查失败：{response.status_code} {response.text}')
                    return False
            except Exception as e:
                logger.error(f'{self.name} 连接检查失败：{e}')
                return False
class TikuManual(Tiku):
    _manual_lock = threading.Lock()
    is_manual = True
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化手动题库实例."""
        super().__init__(config_path)
        self.name = '手动输入题库'
        self.default_mode = 'batch'
        self.skip_answer_validation = True
    @staticmethod
    def _extract_option_letters(ans: str) -> list[str]:
        cleaned = re.sub('[\\s,，;；、]+', '', ans)
        if not cleaned or not re.fullmatch('[A-Za-z]+', cleaned):
            return []
        else:
            return [c.upper() for c in cleaned]
    def _init_tiku(self):
        self.default_mode = self._conf.get('manual_mode_default', 'batch').strip().lower()
        if self.default_mode not in ('batch', 'single'):
            self.default_mode = 'batch'
        self.separator = self._conf.get('manual_mode_separator', ';')
        if self.separator.lower() in ['\\n', 'newline', '换行']:
            self.separator = '\n'
        else:
            if self.separator.lower() in ['space', '空格']:
                self.separator = ' '
            else:
                if self.separator.lower() in ['tab', '制表符']:
                    self.separator = '\t'
    @staticmethod
    def _safe_close_tqdm_bars():
        """安全地清除并关闭所有活动的 tqdm 进度条，防止私有属性变更引发异常."""
        try:
            from tqdm import tqdm
            if hasattr(tqdm, '_instances') and hasattr(tqdm._instances, '__iter__'):
                # 复制一份以防遍历时容器大小发生变化 (WeakSet/list)
                instances = list(tqdm._instances)
                for instance in instances:
                    try:
                        if hasattr(instance, 'leave'):
                            instance.leave = False
                        if hasattr(instance, 'clear'):
                            instance.clear()
                        if hasattr(instance, 'close'):
                            instance.close()
                    except Exception as ie:
                        logger.debug(f'清理单个 tqdm 实例失败: {ie}')
        except Exception as e:
            logger.debug(f'获取/清理 tqdm 实例列表失败: {e}')

    def _query(self, q_info: dict) -> Optional[str]:
        self._safe_close_tqdm_bars()
        with self._manual_lock:
            ans = self._single_query(q_info)
        logger.debug('手动答题结束，冲刷缓存日志')
        return ans
    def _query_all(self, q_list: list[dict], query_delay: float=0.0) -> list[Optional[str]]:
        self._safe_close_tqdm_bars()
        with self._manual_lock:
            print(f'\n{'===================='} 手动输入题库 (共 {len(q_list)} 题) {'===================='}')
            if self.default_mode == 'batch':
                ans_list = self._batch_query_flow(q_list)
            else:
                ans_list = [self._single_query(q) for q in q_list]
        logger.debug('手动答题结束，冲刷缓存日志')
        return ans_list
    @staticmethod
    def _get_type_display(type_str: str) -> str:
        type_map = {'single': '单选题', 'multiple': '多选题', 'completion': '填空题', 'judgement': '判断题'}
        return type_map.get(type_str, '其他类型')
    def _single_query(self, q: dict) -> Optional[str]:
        type_str = self._get_type_display(q['type'])
        if q['type'] in ['single', 'multiple'] and q.get('options'):
            options = q['options']
            parts = []
            if isinstance(options, str):
                parts = [o.strip() for o in options.split('\n') if o.strip()]
                if len(parts) <= 1:
                    from api.answer_check import cut
                    cut_parts = cut(options)
                    if cut_parts:
                        parts = cut_parts
            elif isinstance(options, list):
                parts = [str(o).strip() for o in options if str(o).strip()]

            options_text = '  '.join(parts)
            print(f'\n【{type_str}】 {q['title']} 选项: {options_text}')
        elif q['type'] == 'judgement':
            print(f'\n【{type_str}】 {q['title']} 选项: 正确 / 错误')
        else:
            print(f'\n【{type_str}】 {q['title']}')

        while True:
            ans = input('请输入答案 (直接回车表示跳过/无答案): ').strip()
            if not ans:
                print(f'  [已记录] 题目: {q['title']} ---> 答案: [跳过/随机]')
                return None

            # 即时校验
            ok, err_msg = self._validate_user_input(ans, q)
            if not ok:
                print(f'  \033[31m[输入错误] {err_msg}\033[0m')
                continue

            normalized_ans = self._normalize_user_input(ans, q)
            print(f'  [已记录] 题目: {q['title']} ---> 答案: {normalized_ans}')
            return normalized_ans

    def _validate_user_input(self, ans: str, q: dict) -> tuple[bool, str]:
        """\n验证用户手动输入的答案是否合规.\n"""
        if not ans:
            return (True, '')
        else:
            ans = ans.strip()
            if not ans:
                return (True, '')
            else:
                q_type = q.get('type')
                if q_type == 'judgement':
                    return self._validate_judgement_input(ans)
                else:
                    if q_type in ('single', 'multiple'):
                        return self._validate_choice_input(ans, q)
                    else:
                        return (True, '')
    def _validate_judgement_input(self, ans: str) -> tuple[bool, str]:
        """验证判断题手动输入是否合规."""
        val = ans.lower()
        valid_judgements = ['true', 't', '1', '对', '正确', '√', '是', 'yes', 'y', 'false', 'f', '0', '错', '错误', '×', '否', 'no', 'n', '不对', '不正确']
        if val not in valid_judgements:
            return (False, f'无法识别的判断词 \'{ans}\'，请输入：对/错、正确/错误、T/F、1/0')
        else:
            return (True, '')
    def _validate_choice_input(self, ans: str, q: dict) -> tuple[bool, str]:
        """\n验证选择题手动输入是否合规.\n"""
        options = q.get('options', '')
        parts = self._parse_options(options)
        valid_keys = self._extract_valid_keys(parts)
        if not valid_keys:
            return (True, '')
        else:
            letters = self._extract_option_letters(ans)
            if not letters:
                return self._validate_text_match(ans, parts)
            else:
                invalid_letters = [letter for letter in letters if letter not in valid_keys]
                if invalid_letters:
                    return (False, f'输入包含无效的选项字母 {invalid_letters}，当前题目的可用选项为: {', '.join(valid_keys)}')
                else:
                    if q.get('type') == 'single' and len(letters) > 1:
                        return (False, '当前是单选题，但输入了多个选项字母！')
                    else:
                        return (True, '')
    def _parse_options(self, options) -> list[str]:
        """\n解析选项.\n"""
        parts = []
        if isinstance(options, str):
            parts = [o.strip() for o in options.split('\n') if o.strip()]
            if len(parts) <= 1:
                from api.answer_check import cut
                cut_parts = cut(options)
                if cut_parts:
                    parts = cut_parts
            return parts
        else:
            if isinstance(options, list):
                parts = [str(o).strip() for o in options if str(o).strip()]
            return parts
    def _extract_valid_keys(self, parts: list[str]) -> list[str]:
        """\n提取合法的选项字母.\n"""
        valid_keys = []
        for p in parts:
            first_char = p[:1].upper()
            if first_char.isalpha():
                valid_keys.append(first_char)
        return valid_keys
    def _validate_text_match(self, ans: str, parts: list[str]) -> tuple[bool, str]:
        """\n验证用户输入的文本是否和选项文本匹配.\n"""
        from api.answer_check import cut
        split_ans = cut(ans)
        if split_ans:
            for item in split_ans:
                matched = False
                for p in parts:
                    p_norm = re.sub('^[A-Za-z]\\s*[.、:：)?）]?\\s*', '', p).strip().lower()
                    if item.strip().lower() in p_norm or p_norm in item.strip().lower():
                        matched = True
                        break
                if not matched:
                    return (False, f'输入的文本 \'{item}\' 在所有选项中均无法匹配，请输入合法的选项文本或字母')
        return (True, '')
    def _normalize_user_input(self, ans: str, q: dict) -> Optional[str]:
        """\n规整化用户的手动输入答案.\n"""
        if not ans:
            return
        else:
            ans = ans.strip()
            if not ans:
                return
            else:
                q_type = q.get('type')
                if q_type == 'judgement':
                    return self._normalize_judgement_input(ans)
                else:
                    if q_type in ('single', 'multiple'):
                        return self._normalize_choice_input(ans, q)
                    else:
                        return ans
    def _normalize_judgement_input(self, ans: str) -> str:
        """\n规整化判断题的手动输入.\n"""
        val = ans.lower()
        if val in ['true', 't', '1', '对', '正确', '√', '是', 'yes', 'y']:
            return '正确'
        else:
            if val in ['false', 'f', '0', '错', '错误', '×', '否', 'no', 'n', '不对', '不正确']:
                return '错误'
            else:
                return ans
    def _normalize_choice_input(self, ans: str, q: dict) -> str:
        """\n规整化选择题的手动输入.\n"""
        options = q.get('options', '')
        parts = self._parse_options(options)
        valid_keys = self._extract_valid_keys(parts)
        letters = self._extract_option_letters(ans)
        if letters and all((letter in valid_keys for letter in letters)):
            unique_ordered_letters = []
            for letter in letters:
                if letter not in unique_ordered_letters:
                    unique_ordered_letters.append(letter)
            return '\n'.join(unique_ordered_letters)
        else:
            from api.answer_check import cut
            split_ans = cut(ans)
            if split_ans:
                return '\n'.join(split_ans)
            else:
                return ans
    def _batch_query_flow(self, q_list: list[dict]) -> list[Optional[str]]:
        """\n执行批量手动搜题交互.\n"""
        self._print_batch_questions(q_list)
        sep_desc = self.separator
        if self.separator == '\n':
            sep_desc = '换行 (每题一行)'
        else:
            if self.separator == ' ':
                sep_desc = '空格'
            else:
                if self.separator == '\t':
                    sep_desc = 'Tab制表符'
        self._print_batch_instructions(sep_desc)
        while True:
            answers = []
            if self.separator == '\n':
                print(f'请直接粘贴或依次输入各题答案（每行一个，共 {len(q_list)} 行）：')
                for i in range(len(q_list)):
                    try:
                        ans = input(f'  第 {i + 1} 题答案: ').strip()
                    except EOFError:
                        ans = ''
                    answers.append(ans)
            else:
                raw_input = input(f'\n请一次性输入所有题目的答案 (使用 \'{sep_desc}\' 分割): ').strip()
                answers = self._split_batch_answers(raw_input, len(q_list))
            has_error, temp_answers = self._parse_and_validate_batch(q_list, answers)
            if has_error:
                print('[31m检测到存在不合规的答案，已拒绝确认，请重新输入！[0m')
                continue
            else:
                confirm = input('确认使用上述答案？[Y/n]: ').strip().lower()
                if confirm in ['', 'y', 'yes']:
                    return temp_answers
                else:
                    if confirm == 'switch':
                        return [self._single_query(q) for q in q_list]
                    else:
                        print('已取消，请重新输入，或输入 \'switch\' 切换为单题输入模式。')
    def _print_batch_questions(self, q_list: list[dict]) -> None:
        """批量打印题目内容及选项."""
        for idx, q in enumerate(q_list):
            type_str = self._get_type_display(q['type'])
            if q['type'] in ['single', 'multiple'] and q.get('options'):
                options = q['options']
                parts = []
                if isinstance(options, str):
                    parts = [o.strip() for o in options.split('\n') if o.strip()]
                    if len(parts) <= 1:
                        from api.answer_check import cut
                        cut_parts = cut(options)
                        if cut_parts:
                            parts = cut_parts
                else:
                    if isinstance(options, list):
                        parts = [str(o).strip() for o in options if str(o).strip()]
                options_text = '  '.join(parts)
                print(f'\n[{idx + 1}] 【{type_str}】 {q['title']} 选项: {options_text}')
            else:
                if q['type'] == 'judgement':
                    print(f'\n[{idx + 1}] 【{type_str}】 {q['title']} 选项: 正确 / 错误')
                else:
                    print(f'\n[{idx + 1}] 【{type_str}】 {q['title']}')
    def _print_batch_instructions(self, sep_desc: str) -> None:
        """打印批量输入的使用引导说明."""
        print('\n==================================================')
        print('请依次输入每道题的答案。')
        print(f'格式要求：当前配置要求使用【{sep_desc}】分割各题的答案。')
        print('如果是多选题，答案中的多个选项直接连着写即可（例如：AB 或 AC）。')
        print('直接按回车或输入空格跳过的题，对应的答案将为空（会触发随机答题）。')
        if self.separator == '\n':
            print('粘贴多行时，每行会被解析为对应一题的答案。')
        else:
            print(f'示例输入: A{self.separator} B{self.separator} 正确{self.separator} 答案1, 答案2{self.separator} 错')
        print('==================================================')
    def _split_batch_answers(self, raw_input: str, expected_len: int) -> list[str]:
        """根据配置的分割符将批量的答案进行分拆和补齐."""
        if not raw_input:
            return [''] * expected_len
        else:
            if self.separator in (';', '；'):
                raw_input = raw_input.replace('；', ';')
                answers = [ans.strip() for ans in raw_input.split(';')]
            else:
                if self.separator in (',', '，'):
                    raw_input = raw_input.replace('，', ',')
                    answers = [ans.strip() for ans in raw_input.split(',')]
                else:
                    answers = [ans.strip() for ans in raw_input.split(self.separator)]
            if len(answers) < expected_len:
                answers.extend([''] * (expected_len - len(answers)))
                return answers
            else:
                if len(answers) > expected_len:
                    answers = answers[:expected_len]
                return answers
    def _parse_and_validate_batch(self, q_list: list[dict], answers: list[str]) -> tuple[bool, list[Optional[str]]]:
        """批量解析用户输入并进行合法性校验."""
        print('\n--- 解析答案结果 ---')
        has_error = False
        temp_answers = []
        for idx, (q, ans) in enumerate(zip(q_list, answers)):
            ok, err_msg = self._validate_user_input(ans, q)
            if not ok:
                has_error = True
                print(f'第 {idx + 1} 题: {q['title']} ---> [31m[错误: {err_msg}][0m')
                temp_answers.append(None)
                continue
            else:
                normalized_ans = self._normalize_user_input(ans, q)
                temp_answers.append(normalized_ans)
                print(f'第 {idx + 1} 题: {q['title']} ---> 答案: {(normalized_ans if normalized_ans else '[跳过/随机]')}')
        print('-------------------')
        return (has_error, temp_answers)
class DummyTiku(Tiku):
    def __init__(self, config_path: Optional[str]=None) -> None:
        """初始化空题库."""
        super().__init__(config_path)
        self.name = '空/禁用题库'
        self.DISABLE = True
    def _query(self, q_info: dict) -> Optional[str]:
        return
PROVIDER_REGISTRY = {'TikuYanxi': TikuYanxi, 'TikuGo': TikuGo, 'TikuLike': TikuLike, 'TikuAdapter': TikuAdapter, 'AI': AI, 'SiliconFlow': SiliconFlow, 'TikuManual': TikuManual}
