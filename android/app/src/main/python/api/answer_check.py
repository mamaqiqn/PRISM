# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\answer_check.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

def check_single(answer):
    if answer is None:
        return False
    else:
        text = str(answer).strip()
        if not text:
            return False
        else:
            strong_delimiters = ['\n', '|', '#', '\t', '\r', '、']
            for sep in strong_delimiters:
                parts = [p.strip() for p in text.split(sep) if p.strip()]
                if len(parts) > 1:
                    return False
            return True
def check_multiple(answer):
    _t = cut(answer)
    if _t is not None and len(_t) > 0:
        return True
    else:
        return False
def check_judgement(answer, true_list, false_list):
    val = str(answer).strip().lower()
    if val in ['true', 't', '1', '对', '正确', '√', '是', 'yes', 'y'] or val in [x.lower() for x in true_list]:
        return 1
    else:
        if val in ['false', 'f', '0', '错', '错误', '×', '否', 'no', 'n', '不对', '不正确'] or val in [x.lower() for x in false_list]:
            return 0
        else:
            return (-1)
def check_completion(answer):
    if len(answer) > 0:
        return True
    else:
        return False
def check_answer(answer, type, tiku):
    if getattr(tiku, 'is_manual', False) or getattr(tiku, 'skip_answer_validation', False):
        return True
    else:
        if type == 'single':
            if check_single(answer) and check_judgement(answer, tiku.true_list, tiku.false_list) == (-1):
                return True
            else:
                return False
        else:
            if type == 'multiple':
                if check_multiple(answer) and check_judgement(answer, tiku.true_list, tiku.false_list) == (-1):
                    return True
                else:
                    return False
            else:
                if type == 'completion':
                    if check_completion(answer):
                        return True
                    else:
                        if False:
                            pass
                        return False
                else:
                    if type == 'judgement':
                        if check_judgement(answer, tiku.true_list, tiku.false_list) != (-1):
                            return True
                        else:
                            if False:
                                pass
                            return False
                    else:
                        return True
def cut(answer):
    cut_char = ['\n', ',', '，', '|', '\r', '\t', '#', '*', '-', '_', '+', '@', '~', '/', '\\', '.', '&', ' ', '、']
    if answer is None:
        return
    else:
        answer = str(answer)
        for char in cut_char:
            if char not in answer:
                continue
            else:
                res = [opt.strip() for opt in answer.split(char) if opt.strip()]
                if res:
                    return res
        stripped = answer.strip()
        return [stripped] if stripped else None