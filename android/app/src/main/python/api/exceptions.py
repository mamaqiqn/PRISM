# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\exceptions.py'
# Bytecode version: 3.13.0rc3 (3571)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

try:
    from requests.exceptions import JSONDecodeError
except ImportError:
    from json import JSONDecodeError
class LoginError(Exception):
    def __init__(self, *args: object):
        super().__init__(*args)
class InputFormatError(Exception):
    def __init__(self, *args: object):
        super().__init__(*args)
class MaxRollBackExceeded(Exception):
    def __init__(self, *args: object):
        super().__init__(*args)
class MaxRetryExceeded(Exception):
    def __init__(self, *args: object):
        super().__init__(*args)
class FontDecodeError(Exception):
    def __init__(self, *args: object):
        super().__init__(*args)