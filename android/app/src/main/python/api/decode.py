# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\decode.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""\n超星学习通数据解析模块\n\n该模块负责解析超星学习通平台的课程、章节、任务点等各种数据，\n并转换为程序内部使用的结构化数据格式。\n"""
import json
import re
from typing import List, Dict, Tuple, Any, Optional
from bs4 import BeautifulSoup, NavigableString
from api.font_decoder import FontDecoder
from api.logger import logger
def decode_course_list(html_text: str) -> List[Dict[str, str]]:
    """\n解析课程列表页面，提取课程信息\n\nArgs:\n    html_text: 课程列表页面的HTML内容\n    \nReturns:\n    课程信息列表，每个课程包含id、title、teacher等信息\n"""
    logger.trace('开始解码课程列表...')
    soup = BeautifulSoup(html_text, 'html.parser')
    raw_courses = soup.select('div.course')
    course_list = []
    for course in raw_courses:
        if course.select_one('a.not-open-tip') or course.select_one('div.not-open-tip'):
            continue
        else:
            course_detail = {
                'id': course.attrs['id'],
                'info': course.attrs['info'],
                'roleid': course.attrs['roleid'],
                'clazzId': course.select_one('input.clazzId').attrs['value'],
                'courseId': course.select_one('input.courseId').attrs['value'],
                'cpi': re.findall(r'cpi=(.*?)&', course.select_one('a').attrs['href'])[0],
                'title': course.select_one('span.course-name').attrs['title'],
                'desc': course.select_one('p.margint10').attrs['title'] if course.select_one('p.margint10') else '',
                'teacher': course.select_one('p.color3').attrs['title'],
            }
            course_list.append(course_detail)
    return course_list
def decode_course_folder(html_text: str) -> List[Dict[str, str]]:
    """\n解析二级课程列表页面，提取文件夹信息\n\nArgs:\n    html_text: 二级课程列表页面的HTML内容\n    \nReturns:\n    课程文件夹信息列表\n"""
    logger.trace('开始解码二级课程列表...')
    soup = BeautifulSoup(html_text, 'html.parser')
    raw_courses = soup.select('ul.file-list>li')
    course_folder_list = []
    for course in raw_courses:
        if course.attrs.get('fileid'):
            course_folder_detail = {'id': course.attrs['fileid'], 'rename': course.select_one('input.rename-input').attrs['value']}
            course_folder_list.append(course_folder_detail)
    return course_folder_list
def decode_course_point(html_text: str) -> Dict[str, Any]:
    """\n解析章节列表页面，提取章节点信息\n\nArgs:\n    html_text: 章节列表页面的HTML内容\n    \nReturns:\n    章节信息字典，包含是否锁定状态和章节点列表\n"""
    logger.trace('开始解码章节列表...')
    soup = BeautifulSoup(html_text, 'html.parser')
    course_point = {'hasLocked': False, 'points': []}
    for chapter_unit in soup.find_all('div', class_='chapter_unit'):
        points = _extract_points_from_chapter(chapter_unit)
        for point in points:
            if point.get('need_unlock', False):
                course_point['hasLocked'] = True
        course_point['points'].extend(points)
    return course_point
def _extract_points_from_chapter(chapter_unit) -> List[Dict[str, Any]]:
    """\n从章节单元中提取章节点信息\n\nArgs:\n    chapter_unit: BeautifulSoup对象，表示一个章节单元\n    \nReturns:\n    章节点信息列表\n"""
    point_list = []
    raw_points = chapter_unit.find_all('li')
    for raw_point in raw_points:
        point = raw_point.div
        if 'id' not in point.attrs:
            continue
        else:
            point_id = re.findall('^cur(\\d{1,20})$', point.attrs['id'])[0]
            point_title = point.select_one('a.clicktitle').text.replace('\n', '').strip()
            job_count = 1
            need_unlock = False
            if point.select_one('input.knowledgeJobCount'):
                job_count = point.select_one('input.knowledgeJobCount').attrs['value']
            else:
                if point.select_one('span.bntHoverTips') and '解锁' in point.select_one('span.bntHoverTips').text:
                        need_unlock = True
            is_finished = False
            if point.select_one('span.bntHoverTips') and '已完成' in point.select_one('span.bntHoverTips').text:
                    is_finished = True
            point_detail = {'id': point_id, 'title': point_title, 'jobCount': job_count, 'has_finished': is_finished, 'need_unlock': need_unlock}
            point_list.append(point_detail)
    return point_list
def decode_course_card(html_text: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """\n解析任务点列表页面，提取任务点信息\n\nArgs:\n    html_text: 任务点列表页面的HTML内容\n    \nReturns:\n    任务点列表和任务信息的元组\n"""
    logger.trace('开始解码任务点列表...')
    if '章节未开放' in html_text:
        return [], {'notOpen': True}
    temp = re.findall(r'mArg=\{(.*?)\};', html_text.replace(' ', ''))
    if not temp:
        return [], {}
    cards_data = json.loads('{' + temp[0] + '}')
    if not cards_data:
        return [], {}
    job_info = _extract_job_info(cards_data)
    cards = cards_data.get('attachments', [])
    job_list = _process_attachment_cards(cards)
    job_info['attachment_count'] = len(cards)
    return job_list, job_info
def _extract_job_info(cards_data: Dict[str, Any]) -> Dict[str, Any]:
    """\n从卡片数据中提取任务基本信息\n\nArgs:\n    cards_data: 卡片数据字典\n    \nReturns:\n    任务基本信息字典\n"""
    defaults = cards_data.get('defaults', {})
    if not defaults:
        return {}
    else:
        return {'ktoken': defaults.get('ktoken', ''), 'mtEnc': defaults.get('mtEnc', ''), 'reportTimeInterval': defaults.get('reportTimeInterval', 60), 'defenc': defaults.get('defenc', ''), 'cardid': defaults.get('cardid', ''), 'cpi': defaults.get('cpi', ''), 'qnenc': defaults.get('qnenc', ''), 'knowledgeid': defaults.get('knowledgeid', '')}
def _process_attachment_cards(cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """处理所有附件任务卡片，强化直播任务识别逻辑

    注意: 超星的任务卡片并不都用 job 字段标记任务, 文档/视频卡片常见 job=None。
    因此必须先按 type/module 分发, 只有真正无法归类时才退回按阅读任务处理,
    否则文档任务会被误判为阅读任务并用空 jobid 提交(服务端返回"无效的请求参数")。
    """
    job_list = []
    for index, card in enumerate(cards):
        if card.get('isPassed', False):
            continue
        if 'otherInfo' in card:
            logger.trace('Fixing other info...')
            card['otherInfo'] = card['otherInfo'].split('&')[0]
            logger.trace(f'New info: {card['otherInfo']}')
        card_type = str(card.get('type', '') or '').lower()
        property_data = card.get('property', {}) or {}
        module = str(property_data.get('module', '') or '').lower()
        prop_type = str(property_data.get('type', '') or '').lower()
        resource_type = str(property_data.get('resourceType', '') or '').lower()
        is_live = 'live' in card_type or 'live' in prop_type or 'live' in resource_type or ('livestream' in card_type) or (property_data.get('liveId') is not None) or (property_data.get('streamName') is not None) or (property_data.get('vdoid') is not None)
        if is_live:
            live_job = _process_live_task(card)
            if live_job:
                job_list.append(live_job)
        else:
            if card_type == 'video' or module == 'insertvideo':
                video_job = _process_video_task(card)
                if video_job:
                    job_list.append(video_job)
            else:
                if card_type == 'document' or module == 'insertdoc':
                    doc_job = _process_document_task(card)
                    if doc_job:
                        job_list.append(doc_job)
                else:
                    if card_type == 'workid':
                        work_job = _process_work_task(card)
                        if work_job:
                            job_list.append(work_job)
                    else:
                        if module in ('insertbook', 'readbook', 'book'):
                            book_job = _process_book_task(card)
                            if book_job:
                                job_list.append(book_job)
                        else:
                            if card_type == 'read' or module == 'read':
                                read_job = _process_read_task(card)
                                if read_job:
                                    job_list.append(read_job)
                            else:
                                if card.get('job') is None and (card.get('jobid') or (card.get('property') or {}).get('jobid')):
                                    read_job = _process_read_task(card)
                                    if read_job:
                                        job_list.append(read_job)
                                else:
                                    logger.trace(f'非任务点卡片, 已跳过: type={card_type} module={module}')
    return job_list

def _process_live_task(card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理直播类型任务，提取所有必要参数"""
    try:
        property_data = card.get('property', {})
        return {'type': 'live', 'jobid': card.get('jobid', str(card.get('id', ''))), 'name': property_data.get('title', property_data.get('name', '未知直播')), 'otherinfo': card.get('otherInfo', ''), 'property': property_data, 'mid': card.get('mid', ''), 'objectid': card.get('objectId', ''), 'aid': card.get('aid', ''), 'liveId': property_data.get('liveId'), 'streamName': property_data.get('streamName')}
    except Exception as e:
        logger.error(f'解析直播任务失败: {str(e)}, 任务数据: {str(card)[:200]}')
def _process_read_task(card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理阅读类型任务"""
    property_data = card.get('property', {}) or {}
    if card.get('type') == 'read' and property_data.get('read', False):
        return None
    else:
        jobid = str(card.get('jobid') or property_data.get('jobid') or '')
        if not jobid:
            logger.trace('阅读卡片缺少顶层 jobid, 视为非任务点跳过')
            return None
        return {'title': property_data.get('title', '') or property_data.get('name', '') or property_data.get('bookname', ''), 'type': 'read', 'id': property_data.get('id', ''), 'jobid': jobid, 'jtoken': card.get('jtoken', '') or '', 'mid': card.get('mid', ''), 'otherinfo': card.get('otherInfo', '') or '', 'enc': card.get('enc', ''), 'aid': card.get('aid', ''), 'microTopicId': card.get('microTopicId', 0)}

def _process_book_task(card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理电子书(insertbook)任务, 走 /mooc-ans/job/book 提交"""
    property_data = card.get('property', {}) or {}
    jobid = str(card.get('jobid') or property_data.get('jobid') or property_data.get('_jobid') or '')
    if not jobid:
        logger.trace('电子书卡片缺少 jobid, 视为非任务点跳过')
        return None
    return {'title': property_data.get('title', '') or property_data.get('bookname', '') or property_data.get('name', ''), 'type': 'book', 'id': property_data.get('id', ''), 'jobid': jobid, 'jtoken': card.get('jtoken', '') or '', 'mid': card.get('mid', ''), 'otherinfo': card.get('otherInfo', '') or '', 'enc': card.get('enc', ''), 'aid': card.get('aid', ''), 'microTopicId': card.get('microTopicId', 0)}
def _process_video_task(card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理视频类型任务"""
    try:
        return {'type': 'video', 'jobid': card.get('jobid') or card.get('property', {}).get('jobid') or card.get('property', {}).get('_jobid') or '', 'name': card.get('property', {}).get('name', ''), 'otherinfo': card['otherInfo'], 'mid': card['mid'], 'objectid': card.get('objectId', ''), 'aid': card.get('aid', ''), 'playTime': card.get('playTime', 0), 'rt': card.get('property', {}).get('rt', ''), 'attDuration': card.get('attDuration', ''), 'attDurationEnc': card.get('attDurationEnc', ''), 'videoFaceCaptureEnc': card.get('videoFaceCaptureEnc', '')}
    except KeyError:
        logger.warning('出现转码失败视频，已跳过...')
        return None
def _process_document_task(card: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理文档类型任务

    文档 iframe 的 data 里只有 _jobid 而没有 jobid 时它不是任务点
    (documentJob.js 的 isJob() 要求 data.jobid), 此时提交只会得到"无效的请求参数"。
    """
    property_data = card.get('property', {}) or {}
    jobid = str(card.get('jobid') or '')
    if not jobid:
        logger.trace(f'文档卡片无顶层 jobid, 非任务点跳过 -> {property_data.get("title", "")}')
        return None
    return {'type': 'document', 'jobid': jobid, 'otherinfo': card.get('otherInfo', '') or '', 'jtoken': card.get('jtoken', '') or '', 'mid': card.get('mid', ''), 'enc': card.get('enc', ''), 'aid': card.get('aid', ''), 'objectid': property_data.get('objectid', ''), 'microTopicId': card.get('microTopicId', 0)}

def _process_work_task(card: Dict[str, Any]) -> Dict[str, Any]:
    """处理作业类型任务"""
    return {'type': 'workid', 'jobid': card.get('jobid', ''), 'otherinfo': card.get('otherInfo', ''), 'mid': card.get('mid', ''), 'enc': card.get('enc', ''), 'aid': card.get('aid', '')}
def decode_questions_info(html_content: str) -> Dict[str, Any]:
    """\n解析题目信息，提取表单数据和问题列表\n\nArgs:\n    html_content: 题目页面HTML内容\n    \nReturns:\n    包含表单数据和问题列表的字典\n"""
    soup = BeautifulSoup(html_content, 'html.parser')
    form_data = _extract_form_data(soup)
    has_font_encryption = bool(soup.find('style', id='cxSecretStyle'))
    font_decoder = None
    if has_font_encryption:
        font_decoder = FontDecoder(html_content)
    else:
        logger.warning('未找到字体文件，可能是未加密的题目不进行解密')
    questions = []
    question_form = _find_question_form(soup)
    if question_form is None:
        logger.warning('页面中没有可作答的提交表单(可能已提交/已批阅), 按无题目处理')
    for div_tag in (question_form.find_all('div', class_='singleQuesId') if question_form is not None else []):
        question = _process_question(div_tag, font_decoder)
        if question:
            questions.append(question)
    form_data['questions'] = questions
    form_data['answerwqbid'] = ','.join([q['id'] for q in questions]) + ','
    return form_data
def _find_question_form(soup: BeautifulSoup):
    """返回真正承载题目的提交表单(含 singleQuesId 的 form)。

    页面上的第一个 form 往往是每题一个的"题目纠错"表单(questionErrorFormN),
    直接取 soup.find("form") 会得到它, 从而把整页题目解析成 0 道题。
    """
    for form_tag in soup.find_all("form"):
        if form_tag.find("div", class_="singleQuesId"):
            return form_tag
    return None


_WORK_SCORE_RE = re.compile("本次成绩\\s*<i>\\s*([\\d.]+)\\s*</i>")


def decode_work_page_meta(html_content: str) -> Dict[str, Any]:
    """识别章节检测页面形态: 是否已提交(已批阅视图)、成绩、是否有重做入口。"""
    text = html_content or ""
    score = None
    match = _WORK_SCORE_RE.search(text)
    if match:
        try:
            score = float(match.group(1))
        except (TypeError, ValueError):
            score = None
    has_answer_form = ('id="form1"' in text) or ("addStudentWorkNew" in text)
    reviewed = ("查看已批阅作业" in text) or ("已批阅" in text)
    # 只有"读到本次成绩"或"明确是已批阅视图"才算已提交, 避免把空页/异常页误判为已提交
    submitted = (score is not None) or reviewed
    can_redo = bool(re.search("重做|重新做题|再做一次", text))
    return {"submitted": bool(submitted), "score": score, "can_redo": can_redo,
            "has_answer_form": bool(has_answer_form), "reviewed": bool(reviewed)}

def _extract_form_data(soup: BeautifulSoup) -> Dict[str, Any]:
    """从BeautifulSoup对象中提取表单数据"""
    form_data = {}
    form_tag = _find_question_form(soup)
    if not form_tag:
        return form_data
    else:
        for input_tag in form_tag.find_all('input'):
            name_attr = input_tag.attrs.get('name')
            if name_attr is None:
                continue
            else:
                if isinstance(name_attr, list):
                    name_str = str(name_attr[0]) if name_attr else ''
                else:
                    name_str = str(name_attr)
                if not name_str or 'answer' in name_str:
                    continue
                else:
                    val_attr = input_tag.attrs.get('value', '')
                    if isinstance(val_attr, list):
                        val_str = ''.join((str(v) for v in val_attr))
                    else:
                        val_str = str(val_attr)
                    form_data[name_str] = val_str
        return form_data
def _process_question(div_tag, font_decoder=None) -> Dict[str, Any]:
    """处理单个问题"""
    question_id = div_tag.attrs.get('data', '')
    q_type_code = div_tag.find('div', class_='TiMu').attrs.get('data', '')
    q_type = _get_question_type(q_type_code)
    title_div = div_tag.find('div', class_='Zy_TItle')
    options_list = div_tag.find('ul').find_all('li') if div_tag.find('ul') else []
    q_title = _extract_title(title_div, font_decoder)
    q_options = []
    for li in options_list:
        q_options.append(_extract_choices(li, font_decoder))
    q_options.sort()
    q_options = '\n'.join(q_options)
    blank_count = _count_blank_slots(q_title, div_tag) if q_type == 'completion' else 0
    return {'id': question_id, 'title': q_title, 'options': q_options, 'type': q_type, 'typeCode': str(q_type_code).strip(), 'blankCount': blank_count, 'answerField': {f'answer{question_id}': '', f'answertype{question_id}': str(q_type_code).strip()}}
_BLANK_SLOT_RE = re.compile('（\\s*）|\\(\\s*\\)|_{2,}|＿{2,}|【\\s*】')
def _count_blank_slots(title: str, div_tag=None) -> int:
    """统计填空题题干中的空位数量，无法识别时按 1 个空处理"""
    text = title or ''
    try:
        count = len(_BLANK_SLOT_RE.findall(text))
    except Exception:
        count = 0
    if count <= 0 and div_tag is not None:
        try:
            count = len(div_tag.select('input[type="text"], textarea, span.blank, i.blank'))
        except Exception:
            count = 0
    return max(1, count)
def _get_question_type(type_code: str) -> str:
    """根据题型代码返回题型名称"""
    type_code = str(type_code or '').strip()
    type_map = {'0': 'single', '1': 'multiple', '2': 'completion', '3': 'judgement', '4': 'shortanswer', '10': 'completion'}
    if type_code in type_map:
        return type_map[type_code]
    else:
        logger.info(f'未知题型代码 -> {type_code}')
        return 'unknown'
def _safe_decode(font_decoder, text: str) -> str:
    """解密失败时退回原文，避免因字体映射不可用导致整道题解析中断"""
    if not font_decoder or not text:
        return text
    try:
        return font_decoder.decode(text)
    except Exception as e:
        logger.debug(f'字体解密失败，保留原文: {e}')
        return text


def _extract_title(element, font_decoder=None) -> str:
    """提取标题内容，支持解码加密字体"""
    if not element:
        return ''
    else:
        content = []
        for item in element.descendants:
            if isinstance(item, NavigableString):
                content.append(item.string or '')
            else:
                if item.name == 'img':
                    img_url = item.get('src', '')
                    content.append(f'<img src=\"{img_url}\">')
        raw_content = ''.join(content)
        cleaned_content = raw_content.replace('\r', '').replace('\t', '').replace('\n', '')
        if font_decoder:
            return _safe_decode(font_decoder, cleaned_content)
        else:
            return cleaned_content
def _extract_choices(element, font_decoder=None) -> str:
    """提取选项内容，支持解码加密字体"""
    if not element:
        return ''
    else:
        choice = element.get('aria-label') or element.get_text()
        if not choice:
            return ''
        else:
            cleaned_content = re.sub('[\\r\\t\\n]', '', choice)
            if font_decoder:
                cleaned_content = _safe_decode(font_decoder, cleaned_content)
            cleaned_content = cleaned_content.strip()
            if cleaned_content.endswith('选择'):
                cleaned_content = cleaned_content[:(-2)].rstrip()
            return cleaned_content
