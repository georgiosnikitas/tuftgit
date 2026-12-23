# Strict, order-preserving JSON for documents whose key order is observable in
# the simulator (profiles.json validation order, the languages breakdown).
# MicroPython's json module keeps neither key order nor JSON.parse's strictness.
from collections import OrderedDict


class JSONError(ValueError):
    pass


_SPACE = " \t\n\r"
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
_DIGITS = "0123456789"
_HEX = "0123456789abcdefABCDEF"


def loads(text):
    if isinstance(text, (bytes, bytearray, memoryview)):
        try:
            text = str(bytes(text), "utf-8")
        except UnicodeError:
            raise JSONError("invalid UTF-8")
    if text[:1] == "\ufeff":
        text = text[1:]
    value, index = _value(text, _skip(text, 0))
    if _skip(text, index) != len(text):
        raise JSONError("trailing data")
    return value


def _skip(text, index):
    n = len(text)
    while index < n and text[index] in _SPACE:
        index += 1
    return index


def _value(text, index):
    if index >= len(text):
        raise JSONError("unexpected end")
    ch = text[index]
    if ch == "{":
        return _object(text, index + 1)
    if ch == "[":
        return _array(text, index + 1)
    if ch == '"':
        return _string(text, index + 1)
    if ch == "-" or ch in _DIGITS:
        return _number(text, index)
    for word, value in (("true", True), ("false", False), ("null", None)):
        if text.startswith(word, index):
            return value, index + len(word)
    raise JSONError("unexpected character")


def _object(text, index):
    result = OrderedDict()
    index = _skip(text, index)
    if text[index:index + 1] == "}":
        return result, index + 1
    while True:
        if text[index:index + 1] != '"':
            raise JSONError("expected key")
        key, index = _string(text, index + 1)
        index = _skip(text, index)
        if text[index:index + 1] != ":":
            raise JSONError("expected colon")
        value, index = _value(text, _skip(text, index + 1))
        result[key] = value
        index = _skip(text, index)
        ch = text[index:index + 1]
        if ch == "}":
            return result, index + 1
        if ch != ",":
            raise JSONError("expected comma")
        index = _skip(text, index + 1)


def _array(text, index):
    result = []
    index = _skip(text, index)
    if text[index:index + 1] == "]":
        return result, index + 1
    while True:
        value, index = _value(text, index)
        result.append(value)
        index = _skip(text, index)
        ch = text[index:index + 1]
        if ch == "]":
            return result, index + 1
        if ch != ",":
            raise JSONError("expected comma")
        index = _skip(text, index + 1)


def _hex4(text, index):
    chunk = text[index:index + 4]
    if len(chunk) != 4 or any(ch not in _HEX for ch in chunk):
        raise JSONError("bad unicode escape")
    return int(chunk, 16)


def _string(text, index):
    parts = []
    n = len(text)
    while True:
        start = index
        while index < n and text[index] != '"' and text[index] != "\\":
            if ord(text[index]) < 0x20:
                raise JSONError("control character in string")
            index += 1
        if index >= n:
            raise JSONError("unterminated string")
        parts.append(text[start:index])
        if text[index] == '"':
            return "".join(parts), index + 1
        escape = text[index + 1:index + 2]
        if escape in _ESCAPES:
            parts.append(_ESCAPES[escape])
            index += 2
        elif escape == "u":
            code = _hex4(text, index + 2)
            index += 6
            if 0xD800 <= code < 0xDC00 and text[index:index + 2] == "\\u":
                low = _hex4(text, index + 2)
                if 0xDC00 <= low < 0xE000:
                    code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                    index += 6
            if 0xD800 <= code < 0xE000:
                code = 0xFFFD
            parts.append(chr(code))
        else:
            raise JSONError("bad escape")


def _number(text, index):
    start = index
    n = len(text)
    if text[index] == "-":
        index += 1
    if index >= n or text[index] not in _DIGITS:
        raise JSONError("bad number")
    if text[index] == "0":
        index += 1
    else:
        while index < n and text[index] in _DIGITS:
            index += 1
    integral = True
    if index < n and text[index] == ".":
        index += 1
        if index >= n or text[index] not in _DIGITS:
            raise JSONError("bad fraction")
        while index < n and text[index] in _DIGITS:
            index += 1
        integral = False
    if index < n and text[index] in "eE":
        index += 1
        if index < n and text[index] in "+-":
            index += 1
        if index >= n or text[index] not in _DIGITS:
            raise JSONError("bad exponent")
        while index < n and text[index] in _DIGITS:
            index += 1
        integral = False
    literal = text[start:index]
    return (int(literal) if integral else float(literal)), index


def _array_index(key):
    if key == "0":
        return True
    if not key or key[0] not in "123456789" or len(key) > 10:
        return False
    for ch in key:
        if ch not in _DIGITS:
            return False
    return int(key) < 4294967295


def js_keys(obj):
    """Own keys in JavaScript order: array indices ascending, then insertion order."""
    indices = []
    others = []
    for key in obj:
        (indices if _array_index(key) else others).append(key)
    indices.sort(key=int)
    return indices + others


def is_object(value):
    return isinstance(value, dict)


def is_safe_integer(value):
    """Number.isSafeInteger for a parsed JSON value."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return -9007199254740991 <= value <= 9007199254740991
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return False
        return value == int(value) and abs(value) <= 9007199254740991
    return False


def utf16_length(value):
    return len(value) + sum(1 for ch in value if ord(ch) > 0xFFFF)


_JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def js_trim(value):
    """String.prototype.trim: also strips the Unicode spaces str.strip() keeps on MicroPython."""
    start = 0
    end = len(value)
    while start < end and value[start] in _JS_SPACE:
        start += 1
    while end > start and value[end - 1] in _JS_SPACE:
        end -= 1
    return value[start:end]
