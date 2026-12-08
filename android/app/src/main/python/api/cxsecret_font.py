# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\cxsecret_font.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

import base64
import hashlib
import json
import os
import sys
from io import BytesIO
from pathlib import Path
from typing import Dict, IO, Optional, Union
from fontTools.ttLib.tables._g_l_y_f import Glyph, table__g_l_y_f
from fontTools.ttLib.ttFont import TTFont
from api.exceptions import FontDecodeError
from api.logger import logger
KX_RADICALS_TAB = str.maketrans('⼀⼁⼂⼃⼄⼅⼆⼇⼈⼉⼊⼋⼌⼍⼎⼏⼐⼑⼒⼓⼔⼕⼖⼗⼘⼙⼚⼛⼜⼝⼞⼟⼠⼡⼢⼣⼤⼥⼦⼧⼨⼩⼪⼫⼬⼭⼮⼯⼰⼱⼲⼳⼴⼵⼶⼷⼸⼹⼺⼻⼼⼽⼾⼿⽀⽁⽂⽃⽄⽅⽆⽇⽈⽉⽊⽋⽌⽍⽎⽏⽐⽑⽒⽓⽔⽕⽖⽗⽘⽙⽚⽛⽜⽝⽞⽟⽠⽡⽢⽣⽤⽥⽦⽧⽨⽩⽪⽫⽬⽭⽮⽯⽰⽱⽲⽳⽴⽵⽶⽷⽸⽹⽺⽻⽼⽽⽾⽿⾀⾁⾂⾃⾄⾅⾆⾇⾈⾉⾊⾋⾌⾍⾎⾏⾐⾑⾒⾓⾔⾕⾖⾗⾘⾙⾚⾛⾜⾝⾞⾟⾠⾡⾢⾣⾤⾥⾦⾧⾨⾩⾪⾫⾬⾭⾮⾯⾰⾱⾲⾳⾴⾵⾶⾷⾸⾹⾺⾻⾼髙⾽⾾⾿⿀⿁⿂⿃⿄⿅⿆⿇⿈⿉⿊⿋⿌⿍⿎⿏⿐⿑⿒⿓⿔⿕⺠⻬⻩⻢⻜⻅⺟⻓', '一丨丶丿乙亅二亠人儿入八冂冖冫几凵刀力勹匕匚匸十卜卩厂厶又口囗土士夂夊夕大女子宀寸小尢尸屮山巛工己巾干幺广廴廾弋弓彐彡彳心戈戶手支攴文斗斤方无日曰月木欠止歹殳毋比毛氏气水火爪父爻爿片牙牛犬玄玉瓜瓦甘生用田疋疒癶白皮皿目矛矢石示禸禾穴立竹米糸缶网羊羽老而耒耳聿肉臣自至臼舌舛舟艮色艸虍虫血行衣襾見角言谷豆豕豸貝赤走足身車辛辰辵邑酉采里金長門阜隶隹雨青非面革韋韭音頁風飛食首香馬骨高高髟鬥鬯鬲鬼魚鳥鹵鹿麥麻黃黍黑黹黽鼎鼓鼠鼻齊齒龍龜龠民齐黄马飞见母长')
def _base_dir() -> str:
    """资源根目录：打包后取 PyInstaller 解包目录，源码运行取工程根目录"""
    try:
        return sys._MEIPASS
    except Exception:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def resource_path(relative_path: str) -> str:
    """获取资源文件的路径，兼容PyInstaller打包后的环境"""
    return os.path.join(_base_dir(), relative_path)

def _data_dir() -> str:
    """用户可写数据目录：优先 CHAOXING_DATA_DIR，其次 %APPDATA%/chaoxing"""
    env_dir = os.environ.get('CHAOXING_DATA_DIR')
    if env_dir:
        return env_dir
    appdata = os.environ.get('APPDATA')
    if appdata:
        return os.path.join(appdata, 'chaoxing')
    return os.path.join(os.path.expanduser('~'), '.chaoxing')

def _user_table_path() -> str:
    """用户目录下的映射表副本（打包不可写时用于持久化/复用）
    映射表是跨账号共享资源，固定放在 %APPDATA%/chaoxing，不跟随账号数据目录
    """
    appdata = os.environ.get('APPDATA')
    if appdata:
        return os.path.join(appdata, 'chaoxing', 'font_map_table.json')
    return os.path.join(_data_dir(), 'font_map_table.json')

def _persisted_table_paths() -> list:
    """按优先级返回可尝试的映射表路径"""
    paths = [_user_table_path(), resource_path('resource/font_map_table.json')]
    uniq = []
    for path in paths:
        if path and path not in uniq:
            uniq.append(path)
    return uniq

_UPSTREAM_TABLE_URLS = ('https://api.github.com/repos/Samueli924/chaoxing/contents/resource/font_map_table.json',
                        'https://raw.githubusercontent.com/Samueli924/chaoxing/main/resource/font_map_table.json')
_REFERENCE_FONTS = (('simsun.ttc', 0), ('simsun.ttc', 1), ('simhei.ttf', None), ('simkai.ttf', None),
                    ('simfang.ttf', None), ('msyh.ttc', 0), ('Deng.ttf', None), ('stsong.ttf', None), ('STSONG.TTF', None))
class FontHashDAO:
    """字体哈希数据访问对象，负责管理字体哈希映射表
    加载顺序：打包内置表 -> 用户目录副本 -> 上游下载 -> 系统参考字体动态构建，任一可用即止
    """
    def __init__(self, file_path: str='resource/font_map_table.json'):
        self.char_map = {}
        self.hash_map = {}
        self.sources = []
        self.persist_path = _user_table_path()
        self._ensured = False
        bundled = resource_path(file_path)
        if not self._merge_file(bundled):
            raise FontDecodeError(f'加载字体映射表失败: {bundled}')
    def _merge_file(self, path) -> bool:
        """合并一个映射表文件，已存在的字符名保持不变"""
        try:
            with open(path, 'r', encoding='utf-8') as fp:
                data = json.load(fp)
        except (FileNotFoundError, json.JSONDecodeError, OSError) as e:
            logger.debug(f'字体映射表不可用: {path} - {e}')
            return False
        if not isinstance(data, dict) or not data:
            return False
        added = self.add_map(data)
        self.sources.append((path, added))
        return True
    def add_map(self, mapping) -> int:
        """把 {字符名: 哈希} 合并进当前表，返回新增数量"""
        added = 0
        for key, value in (mapping or {}).items():
            if not isinstance(key, str) or not isinstance(value, str) or not value:
                continue
            if key in self.char_map:
                continue
            self.char_map[key] = value
            added += 1
        if added:
            self._rebuild_index()
        return added
    def _rebuild_index(self) -> None:
        index = {}
        for char_name, hash_val in self.char_map.items():
            if hash_val not in index:
                index[hash_val] = char_name
        self.hash_map = index
    def coverage(self, font_map) -> tuple:
        """计算当前字体映射被参考表覆盖的程度 (命中数, 总数)"""
        total = len(font_map or {})
        if not total:
            return (0, 0)
        hit = sum(1 for value in (font_map or {}).values() if value in self.hash_map)
        return (hit, total)
    def persist(self) -> Optional[str]:
        """把当前映射表原子写入用户目录，供下次启动直接复用"""
        if not self.char_map:
            return None
        path = self.persist_path
        try:
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            tmp_path = f'{path}.{os.getpid()}.tmp'
            with open(tmp_path, 'w', encoding='utf-8') as fp:
                json.dump(self.char_map, fp, ensure_ascii=False)
            os.replace(tmp_path, path)
            return path
        except Exception as e:
            logger.debug(f'字体映射表持久化失败: {path} - {e}')
            return None
    def ensure_table(self) -> bool:
        """映射表为空时按兜底顺序动态准备，成功后可持久化复用"""
        if self.hash_map:
            return True
        if self._ensured:
            return bool(self.hash_map)
        self._ensured = True
        for path in _persisted_table_paths():
            if self.hash_map:
                break
            self._merge_file(path)
        if not self.hash_map:
            self._download_table()
        if not self.hash_map:
            built = build_table_from_reference_fonts()
            if built:
                added = self.add_map(built)
                logger.info(f'已用系统参考字体动态构建映射表，共 {added} 个字形')
        if self.hash_map:
            saved = self.persist()
            logger.info(f'字体映射表动态就绪，共 {len(self.char_map)} 个字形' + (f'，已保存到 {saved}' if saved else ''))
        else:
            logger.warning('字体映射表仍不可用，加密题干将保持原样（不影响答题提交）')
        return bool(self.hash_map)
    def _download_table(self) -> None:
        """内置表缺失时尝试从上游项目获取（github api 优先，raw 域名在部分网络下不可达）"""
        import urllib.request
        for url in _UPSTREAM_TABLE_URLS:
            try:
                request = urllib.request.Request(url, headers={'User-Agent': 'chaoxing-helper',
                                                               'Accept': 'application/vnd.github.raw'})
                with urllib.request.urlopen(request, timeout=8) as resp:
                    raw = resp.read()
                if not raw or len(raw) < 1000:
                    continue
                data = json.loads(raw.decode('utf-8'))
                if isinstance(data, dict) and data:
                    added = self.add_map(data)
                    logger.info(f'字体映射表已从上游获取，新增 {added} 个字形')
                    return
            except Exception as e:
                logger.debug(f'上游字体映射表获取失败({url}): {e}')
    def find_char(self, font_hash: str) -> Optional[str]:
        """通过字体哈希值查找对应的Unicode字符编码"""
        return self.hash_map.get(font_hash)
    def find_hash(self, char: str) -> Optional[str]:
        """通过Unicode字符编码查找对应的字体哈希值"""
        return self.char_map.get(char)
def build_table_from_reference_fonts(font_paths=None) -> Dict[str, str]:
    """用系统参考字体（宋体/黑体/雅黑等）的字形轮廓计算哈希，生成 {字符名: 哈希} 映射表
    仅在映射表缺失时兜底；字形轮廓不同的字体不会产生误映射（哈希不匹配即跳过）
    """
    table: Dict[str, str] = {}
    candidates = font_paths if font_paths else _REFERENCE_FONTS
    font_dir = os.path.join(os.environ.get('WINDIR', 'C:\\Windows'), 'Fonts')
    for name, font_number in candidates:
        path = name if os.path.isabs(name) else os.path.join(font_dir, name)
        if not os.path.exists(path):
            continue
        font = None
        try:
            kwargs = {} if font_number is None else {'fontNumber': font_number}
            font = TTFont(path, lazy=False, **kwargs)
            glyf = font['glyf']
            cmap = font.getBestCmap() or {}
            added = 0
            for code_point, glyph_name in cmap.items():
                if code_point is None or code_point > 0x10FFFF:
                    continue
                glyph = glyf.glyphs.get(glyph_name)
                if glyph is None:
                    continue
                glyph_hash = hash_glyph(glyph)
                if not glyph_hash:
                    continue
                key = ('uni%04X' % code_point) if code_point <= 0xFFFF else ('u%X' % code_point)
                if key in table:
                    continue
                table[key] = glyph_hash
                added += 1
            logger.debug(f'参考字体 {name}#{font_number} 提供 {added} 个字形哈希')
        except Exception as e:
            logger.debug(f'参考字体解析失败 {path}#{font_number}: {e}')
        finally:
            if font is not None:
                try:
                    font.close()
                except Exception:
                    pass
    return table
def _init_fonthash_dao():
    """优先加载打包内置映射表，失败则回退用户目录副本，并标记为待动态兜底"""
    try:
        dao = FontHashDAO()
        logger.info(f'字体映射表加载成功，共 {len(dao.char_map)} 个字形')
        return dao
    except Exception as e:
        logger.warning(f'初始化字体哈希数据失败 - {e}')
    dao = FontHashDAO.__new__(FontHashDAO)
    dao.char_map = {}
    dao.hash_map = {}
    dao.sources = []
    dao.persist_path = _user_table_path()
    dao._ensured = False
    for path in _persisted_table_paths():
        if dao.hash_map:
            break
        dao._merge_file(path)
    if dao.hash_map:
        logger.info(f'字体映射表使用本地副本，共 {len(dao.char_map)} 个字形')
    return dao
fonthash_dao = _init_fonthash_dao()


def hash_glyph(glyph: Glyph) -> str:
    """\n计算TTF字体字形的哈希值\n\nArgs:\n    glyph: TTF字体字形对象\n\nReturns:\n    字形的MD5哈希值\n"""
    if glyph.numberOfContours <= 0:
        return ''
    else:
        pos_data = []
        last_index = 0
        for i in range(glyph.numberOfContours):
            end_point = glyph.endPtsOfContours[i]
            for j in range(last_index, end_point + 1):
                x, y = glyph.coordinates[j]
                flag = glyph.flags[j] & 1
                pos_data.append(f'{x}{y}{flag}')
            last_index = end_point + 1
        pos_bin = ''.join(pos_data)
        return hashlib.md5(pos_bin.encode()).hexdigest()
def font2map(font_data: Union[IO, Path, str]) -> Dict[str, str]:
    """\n从字体文件或Base64编码的字体数据中提取字形哈希映射表\n\nArgs:\n    font_data: 字体文件路径、文件对象或Base64编码的字体数据\n\nReturns:\n    字形名称到哈希值的映射字典 ({\"uni4E00\": \"hash值\", ...})\n\nRaises:\n    ValueError: 当无法解析字体数据时\n"""
    font_hashmap = {}
    if isinstance(font_data, str) and font_data.startswith('data:application/font-ttf;charset=utf-8;base64,'):
        try:
            font_data = BytesIO(base64.b64decode(font_data[47:]))
        except Exception as e:
            raise FontDecodeError(f'无法解码Base64字体数据: {e}') from e
    try:
        with TTFont(font_data, lazy=False) as font_file:
            table = font_file['glyf']
            for name in table.glyphOrder:
                if name.startswith('uni'):
                    glyph_hash = hash_glyph(table.glyphs[name])
                    if glyph_hash:
                        font_hashmap[name] = glyph_hash
    except Exception as e:
        raise FontDecodeError(f'无法解析字体文件: {e}') from e
    return font_hashmap
def _glyph_name_to_char(glyph_name: str) -> Optional[str]:
    """把字形名还原成字符：'A' 直接使用，'uni4E00' / 'u1F600' 按码位解析"""
    if not isinstance(glyph_name, str) or not glyph_name:
        return None
    try:
        if glyph_name.startswith('uni') and len(glyph_name) >= 7:
            return chr(int(glyph_name[3:], 16))
        if glyph_name.startswith('u') and len(glyph_name) == 6:
            return chr(int(glyph_name[1:], 16))
        if len(glyph_name) == 1:
            return glyph_name
    except (ValueError, IndexError):
        return None
    return None


def decrypt(dst_fontmap: Dict[str, str], encrypted_text: str) -> str:
    """解密超星学习通加密字体的文本

    Args:
        dst_fontmap: 目标字体的字形哈希映射表
        encrypted_text: 加密的文本

    Returns:
        解密后的文本
    """
    if not encrypted_text:
        return encrypted_text
    if not fonthash_dao.hash_map:
        try:
            fonthash_dao.ensure_table()
        except Exception as e:
            logger.warning(f'字体映射表动态初始化失败 - {e}')
    result = []
    for char in encrypted_text:
        char_code = f'uni{ord(char):X}'
        dst_hash = (dst_fontmap or {}).get(char_code)
        if dst_hash:
            original_char_code = fonthash_dao.find_char(dst_hash)
            if original_char_code:
                original_char = _glyph_name_to_char(original_char_code)
                if original_char:
                    result.append(original_char)
                    continue
        result.append(char)
    return ''.join(result).translate(KX_RADICALS_TAB)
