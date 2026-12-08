# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\captcha.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""\nCaptcha API for Chaoxing\n\n本模块用于通过CX验证码，提供包括验证码获取、识别、验证等接口。\n使用了开源的验证码识别库[DdddOcr](https://github.com/sml2h3/ddddocr)\n\nAuthor: skreon\nEmail: 1340554713@qq.com\nDate: 2025-06-05\nVersion: 1.0.0\n"""
__author__ = 'skreon 1340554713@qq.com'
__version__ = '1.0.0'
from random import randint
from typing import Optional
from loguru import logger
from requests import session
try:
    from ddddocr import DdddOcr
    HAS_DDDDOCR = True
except ImportError:
    DdddOcr = None
    HAS_DDDDOCR = False
def ocr_init() -> Optional[DdddOcr]:
    """\n初始化OCR对象\n\nReturns: DdddOcr对象\n"""
    if not HAS_DDDDOCR:
        logger.warning('未检测到 ddddocr 依赖，自动验证码识别将不可用。如遇403限制请在浏览器端手动完成验证。')
        return
    else:
        try:
            return DdddOcr(show_ad=False)
        except Exception as e:
            logger.warning(f'ddddocr 初始化失败: {e}，自动验证码识别将不可用')
            return None
_MISSING = object()
class CxCaptcha:
    """\nCxCaptcha 类用于处理学习任务中出现的验证码\n\n该类提供了获取、识别和提交验证码的方法，使用 requests 库进行 HTTP 请求，\n并利用 DdddOcr 进行验证码识别。\n\nAttributes:\n    host (str): 超星平台的主机地址。\n    api (dict): 包含获取和提交验证码的 API 路径。\n    user_agent (str): 用户代理字符串。\n    cookies (str): 会话 cookies。\n    s (requests.Session): 用于管理会话的请求对象。\n"""
    host = 'https://mooc1.chaoxing.com'
    api = {'get': '/processVerifyPng.ac', 'submit': '/html/processVerify.ac'}
    def __init__(self, user_agent: str, cookies: str, ocr: Optional[DdddOcr]=_MISSING):
        """\n初始化 CxCaptcha 实例。\n\nArgs:\n    user_agent (str): 用户代理字符串。\n    cookies (str): 会话 cookies。\n    ocr (DdddOcr, optional): 已初始化的 DdddOcr 对象。如果未提供则自动初始化；如果显式传入 None 则禁用 OCR。据DdddOcr官方说明，每次初始化和初始化后的首次识别速度都非常慢，所以推荐传入一个现成的DdddOcr对象实现复用。\n"""
        self.user_agent = user_agent
        self.cookies = cookies
        self.s = session()
        self.s.headers.update({'User-Agent': self.user_agent, 'Cookie': self.cookies, 'Accept': 'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8'})
        self.s.verify = False
        self.ocr = ocr_init() if ocr is _MISSING else ocr
    def getCaptcha(self) -> Optional[bytes]:
        """\n获取验证码图片。\n\nReturns:\n    Optional[bytes]: 返回验证码图片的二进制数据，如果获取失败则返回 None。\n"""
        api = self.host + self.api['get']
        random_t = randint(0, 2147483647)
        res = self.s.get(api, params={'t': random_t}, timeout=10)
        if res.status_code == 200 and res.headers['Content-Type'] == 'image/png':
            return res.content
        else:
            return None
    def submitCaptcha(self, cap_token: str) -> bool:
        """\n提交验证码以完成验证。\n\nArgs:\n    cap_token (str): 验证码 token。\n\nReturns:\n    bool: 如果提交成功并重定向，则返回 True；否则返回 False。\n"""
        api = self.host + self.api['submit']
        params = {'ucode': cap_token, 'app': 0}
        res = self.s.get(api, params=params, timeout=10)
        if res.status_code == 302:
            return True
        else:
            return False
    def recognition(self, img: bytes) -> str:
        """\n使用 DdddOcr 对验证码图片进行识别。\n\nArgs:\n    img (bytes): 验证码图片的二进制数据.\n\nReturns:\n    str: 返回识别出的验证码字符串。\n"""
        if not self.ocr:
            logger.error('ddddocr 实例未成功初始化，无法执行验证码识别')
            raise RuntimeError('ddddocr is not available')
        else:
            res = self.ocr.classification(img)
            return res
    def try_pass(self) -> bool:
        """\n尝试通过验证码验证流程。\n\n该方法会自动获取验证码、识别并提交。\n\nReturns:\n    bool: 如果验证码成功通过验证，则返回 True；否则返回 False。\n"""
        try:
            cap_img = self.getCaptcha()
            if not cap_img:
                return False
            cap_token = self.recognition(cap_img)
            return self.submitCaptcha(cap_token)
        except Exception as e:
            logger.error(f'验证码自动验证时发生异常: {e}')
            return False