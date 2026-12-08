# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\font_decoder.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import re
from typing import Dict, Optional
from bs4 import BeautifulSoup
import api.cxsecret_font as cxfont
from api.exceptions import FontDecodeError
from api.logger import logger
class FontDecoder:
    """超星加密字体解码器。\n\n用于解码超星平台使用特殊字体加密的内容。\n"""
    FONT_BASE64_PATTERN = 'base64,([\\w\\W]+?)\\\''
    FONT_DATA_URL_PREFIX = 'data:application/font-ttf;charset=utf-8;base64,'
    def __init__(self, html_content: Optional[str]=None):
        """初始化字体解码器。\n\nArgs:\n    html_content: 包含加密字体信息的HTML内容\n"""
        self.html_content = html_content
        self.__font_map = None
        if html_content:
            self.__init_font_map(html_content)
    def __init_font_map(self, html_content: str) -> None:
        """从HTML内容中提取字体信息并初始化字体映射。\n\nArgs:\n    html_content: 包含加密字体信息的HTML内容\n"""
        try:
            try:
                soup = BeautifulSoup(html_content, 'html.parser')
            except (ImportError, LookupError, ValueError) as e:
                logger.trace(f'lxml parser not available, falling back to html.parser: {e}')
                soup = BeautifulSoup(html_content, 'html.parser')
            style_tag = soup.find('style', id='cxSecretStyle')
            if not style_tag or not style_tag.text:
                raise FontDecodeError('未找到加密字体样式标签')
            match = re.search(self.FONT_BASE64_PATTERN, style_tag.text)
            if not match:
                raise FontDecodeError('无法从样式标签中提取字体数据')
            font_base64 = match.group(1)
            font_data_url = self.FONT_DATA_URL_PREFIX + font_base64
            self.__font_map = cxfont.font2map(font_data_url)
            try:
                if not cxfont.fonthash_dao.hash_map:
                    cxfont.fonthash_dao.ensure_table()
                hit_count, total_count = cxfont.fonthash_dao.coverage(self.__font_map)
                if total_count and hit_count < total_count:
                    logger.warning(f'字体解密覆盖 {hit_count}/{total_count}，未覆盖字形将保留原样')
                else:
                    logger.debug(f'字体解密覆盖 {hit_count}/{total_count}')
            except Exception as e:
                logger.debug(f'字体解密覆盖率统计失败: {e}')
        except Exception as e:
            logger.warning(f'初始化字体映射失败: {e}')
            self.__font_map = None
    def decode(self, target_str: str) -> str:
        """解码加密字符串。\n\nArgs:\n    target_str: 需要解码的加密字符串\n    \nReturns:\n    解码后的字符串\n    \nRaises:\n    ValueError: 当字体映射未初始化时抛出\n"""
        if not self.__font_map:
            raise FontDecodeError('字体映射未初始化，无法解码')
        else:
            return cxfont.decrypt(self.__font_map, target_str)
    def set_html_content(self, html_content: str) -> None:
        """设置新的HTML内容并重新初始化字体映射。\n\nArgs:\n    html_content: 包含加密字体信息的HTML内容\n"""
        self.html_content = html_content
        self.__init_font_map(html_content)