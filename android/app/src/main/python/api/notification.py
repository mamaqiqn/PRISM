# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\notification.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""\n通知服务模块，用于向外部服务发送通知消息。\n支持多种通知服务，如ServerChan、Qmsg和Bark。\n"""
import configparser
from abc import ABC, abstractmethod
from typing import Dict, Optional
import requests
from api.logger import logger
class NotificationService(ABC):
    """\n通知服务基类，定义通知服务的公共接口和实现。\n所有具体的通知服务类应继承此类并实现必要的方法。\n"""
    CONFIG_PATH = 'config.ini'
    def __init__(self):
        """初始化通知服务"""
        self.name = self.__class__.__name__
        self.url = ''
        self.tg_chat_id = ''
        self._conf = None
        self.disabled = False
    def config_set(self, config: Dict[str, str]) -> None:
        """\n设置通知服务的配置\n\nArgs:\n    config: 包含配置参数的字典\n"""
        self._conf = config
    def _load_config_from_file(self) -> Optional[Dict[str, str]]:
        """\n从配置文件中加载通知服务的配置\n\nReturns:\n    成功返回配置字典，失败返回None\n"""
        try:
            config = configparser.ConfigParser()
            config.read(self.CONFIG_PATH, encoding='utf8')
            return config['notification']
        except (KeyError, FileNotFoundError):
            logger.info('未找到notification配置，已忽略外部通知功能')
            self.disabled = True
            return None
    def init_notification(self) -> None:
        """初始化通知服务，加载配置并进行必要的设置"""
        if not self._conf:
            self._conf = self._load_config_from_file()
        if not self.disabled and self._conf:
                self._init_service()
    @abstractmethod
    def _init_service(self) -> None:
        """\n初始化特定的通知服务，由子类实现\n"""
        return
    @abstractmethod
    def _send(self, message: str) -> None:
        """\n发送通知消息，由子类实现\n\nArgs:\n    message: 要发送的消息内容\n"""
        return
    def send(self, message: str) -> None:
        """\n发送通知消息的公共接口\n\nArgs:\n    message: 要发送的消息内容\n"""
        if not self.disabled:
            self._send(message)
class NotificationFactory:
    """\n通知服务工厂类，用于创建和获取通知服务实例\n"""
    @staticmethod
    def create_service(config: Optional[Dict[str, str]]=None) -> NotificationService:
        """\n根据配置创建通知服务实例\n\nArgs:\n    config: 通知服务的配置，如果为None则从配置文件加载\n    \nReturns:\n    通知服务实例\n"""
        service = DefaultNotification()
        if config:
            service.config_set(config)
        service = service.get_notification_from_config()
        service.init_notification()
        return service
class DefaultNotification(NotificationService):
    """\n默认通知服务，当未配置任何通知服务时使用\n"""
    def _init_service(self) -> None:
        return
    def _send(self, message: str) -> None:
        return
    def get_notification_from_config(self) -> NotificationService:
        """\n根据配置创建具体的通知服务实例\n\nReturns:\n    通知服务实例\n"""
        if not self._conf:
            self._conf = self._load_config_from_file()
        if self.disabled:
            return self
        else:
            try:
                provider_name = self._conf['provider']
                if not provider_name:
                    raise KeyError('未指定通知服务提供商')
                else:
                    provider_class = globals().get(provider_name)
                    if not provider_class:
                        logger.error(f'未找到名为 {provider_name} 的通知服务提供商')
                        self.disabled = True
                        return self
                    else:
                        service = provider_class()
                        service.config_set(self._conf)
                        return service
            except KeyError:
                self.disabled = True
                logger.info('未找到外部通知配置，已忽略外部通知功能')
                return self
class ServerChan(NotificationService):
    """\nServer酱通知服务\n"""
    def _init_service(self) -> None:
        """初始化Server酱服务"""
        if not self._conf or not self._conf.get('url'):
            self.disabled = True
            logger.info('未找到Server酱url配置，已忽略该通知服务')
            return
        else:
            self.url = self._conf['url']
            logger.info(f'已初始化Server酱通知服务，URL: {self.url}')
    def _send(self, message: str) -> None:
        """\n通过Server酱发送通知\n\nArgs:\n    message: 要发送的消息内容\n"""
        params = {'text': message, 'desp': message}
        headers = {'Content-Type': 'application/json;charset=utf-8'}
        try:
            response = requests.post(self.url, json=params, headers=headers, timeout=10)
            response.raise_for_status()
            result = response.json()
            logger.info(f'Server酱通知发送成功: {result}')
        except requests.RequestException as e:
            logger.error(f'Server酱通知发送失败: {e}')
        except ValueError as e:
            logger.error(f'Server酱返回数据解析失败: {e}')
class Qmsg(NotificationService):
    """\nQmsg酱通知服务\n"""
    def _init_service(self) -> None:
        """初始化Qmsg酱服务"""
        if not self._conf or not self._conf.get('url'):
            self.disabled = True
            logger.info('未找到Qmsg酱url配置，已忽略该通知服务')
            return
        else:
            self.url = self._conf['url']
            logger.info(f'已初始化Qmsg酱通知服务，URL: {self.url}')
    def _send(self, message: str) -> None:
        """\n通过Qmsg酱发送通知\n\nArgs:\n    message: 要发送的消息内容\n"""
        params = {'msg': message}
        headers = {'Content-Type': 'application/json;charset=utf-8'}
        try:
            response = requests.post(self.url, params=params, headers=headers, timeout=10)
            response.raise_for_status()
            result = response.json()
            logger.info(f'Qmsg酱通知发送成功: {result}')
        except requests.RequestException as e:
            logger.error(f'Qmsg酱通知发送失败: {e}')
        except ValueError as e:
            logger.error(f'Qmsg酱返回数据解析失败: {e}')
class Bark(NotificationService):
    """\nBark通知服务\n"""
    def _init_service(self) -> None:
        """初始化Bark服务"""
        if not self._conf or not self._conf.get('url'):
            self.disabled = True
            logger.info('未找到Bark的url配置，已忽略该通知服务')
            return
        else:
            self.url = self._conf['url']
            logger.info(f'已初始化Bark通知服务，URL: {self.url}')
    def _send(self, message: str) -> None:
        """\n通过Bark发送通知\n\nArgs:\n    message: 要发送的消息内容\n"""
        params = {'body': message}
        try:
            response = requests.post(self.url, params=params, timeout=10)
            response.raise_for_status()
            result = response.json()
            logger.info(f'Bark通知发送成功: {result}')
        except requests.RequestException as e:
            logger.error(f'Bark通知发送失败: {e}')
        except ValueError as e:
            logger.error(f'Bark返回数据解析失败: {e}')
class Telegram(NotificationService):
    """\n通过Telegram发送通知\n"""
    def _init_service(self) -> None:
        """初始化Telegram服务"""
        if not self._conf or not self._conf.get('url') or (not self._conf.get('tg_chat_id')):
            self.disabled = True
            logger.info('未找到Telegram的url或tg_chat_id配置，已忽略该通知服务')
            return
        else:
            self.tg_chat_id = self._conf['tg_chat_id']
            self.url = self._conf['url']
            logger.info(f'已初始化Telegram通知服务，Chat_id: {self.tg_chat_id} URL: {self.url}')
    def _send(self, message: str) -> None:
        """\n通过Telegram发送通知\n\nArgs:\n    message: 要发送的消息内容\n"""
        params = {'chat_id': self.tg_chat_id, 'text': message, 'parse_mode': 'HTML'}
        try:
            response = requests.post(self.url, data=params, timeout=10)
            response.raise_for_status()
            result = response.json()
            if result.get('ok'):
                logger.info(f'Telegram通知发送成功: {result}')
            else:
                logger.error(f'Telegram通知发送失败: {result}')
        except requests.RequestException as e:
            logger.error(f'Telegram通知发送失败: {e}')
        except ValueError as e:
            logger.error(f'Telegram返回数据解析失败: {e}')
Notification = DefaultNotification