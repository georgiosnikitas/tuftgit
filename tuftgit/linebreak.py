# Break opportunities next to non-ASCII characters, as ICU's line breaker
# (UAX #14 revision 55, Unicode 17) reports them to Chromium. Spaces and pairs of ASCII
# characters are handled by Blink's own rules in text.py; data comes from
# assets/linebreak.bin (tools/make_linebreak.py).
import struct

PATH = "/system/apps/tuftgit/assets/linebreak.bin"

(AL, BA, B2, BB, BK, CB, CL, CM, CP, CR, EX, GL, HY, ID, IN, IS, LF, NL, NS, NU, OP, PO, PR,
 QU, QI, QF, RI, SP, SY, WJ, ZW, ZWJ, EB, EM, HH, HL, H2, H3, JL, JV, JT, AK, AP, AS, VI,
 VF) = range(46)

_HARD = (BK, CR, LF, NL)
_NO_BASE = (BK, CR, LF, NL, SP, ZW)
_IDEOGRAPHIC = (ID, EB, EM)
_PREFIX = (PR, PO)
_NUMERIC_PUNCT = (SY, IS)
_LB15A = (BK, CR, LF, NL, OP, QU, QI, QF, GL, SP, ZW)
_LB15B = (SP, GL, WJ, CL, QU, QI, QF, CP, EX, IS, SY, BK, CR, LF, NL, ZW)
_LB20A = (BK, CR, LF, NL, SP, ZW, CB, GL)
_ALPHA = (AL, HL)
_HYPHEN = (HY, HH)
_KOREAN = (JL, JV, JT, H2, H3)
_BRAHMIC = (AK, AS)
_DOTTED_CIRCLE = 0x25CC

_data = []


def _load():
    if not _data:
        classes = wide = b""
        try:
            with open(PATH, "rb") as handle:
                if handle.read(4) != b"GPL1":
                    raise OSError
                count = struct.unpack(">H", handle.read(2))[0]
                classes = handle.read(7 * count)
                count = struct.unpack(">H", handle.read(2))[0]
                wide = handle.read(6 * count)
        except OSError:
            pass  # without the data every character is AL and narrow, so text still wraps at spaces
        ascii = bytearray(128)
        for at in range(0, len(classes), 7):
            first = _u24(classes, at)
            if first >= 128:
                break
            for cp in range(first, min(_u24(classes, at + 3), 127) + 1):
                ascii[cp] = classes[at + 6]
        _data.extend((classes, wide, bytes(ascii)))
    return _data


def _u24(data, at):
    return (data[at] << 16) | (data[at + 1] << 8) | data[at + 2]


def _find(table, size, cp):
    lo, hi = 0, len(table) // size
    while lo < hi:
        mid = (lo + hi) // 2
        at = mid * size
        if cp < _u24(table, at):
            hi = mid
        elif cp > _u24(table, at + 3):
            lo = mid + 1
        else:
            return at
    return -1


def line_class(cp):
    classes, _wide, ascii = _load()
    if cp < 128:
        return ascii[cp]
    at = _find(classes, 7, cp)
    return classes[at + 6] if at >= 0 else AL


def east_asian(cp):
    return cp >= 0x1100 and _find(_load()[1], 6, cp) >= 0


class Breaks:
    """UAX #14 decisions for one paragraph; allows(i, start) is the boundary
    before text[i] when ICU's text begins at text[start] (Blink restarts it at
    every line start)."""

    def __init__(self, text):
        n = len(text)
        unit = [0] * n
        cls = []
        cps = []
        joined = []
        for i in range(n):
            cp = ord(text[i])
            c = line_class(cp)
            if (c == CM or c == ZWJ) and cls and cls[-1] not in _NO_BASE:
                unit[i] = -1
                joined[-1] = c == ZWJ
                continue
            unit[i] = len(cls)
            joined.append(c == ZWJ)
            if c == CM or c == ZWJ:
                c = AL
                cp = 0x41
            cls.append(c)
            cps.append(cp)
        self.unit = unit
        self.cls = cls
        self.cps = cps
        self.joined = joined
        self.wide = {}

    def _ea(self, k):
        if k < 0 or k >= len(self.cls):
            return False
        hit = self.wide.get(k)
        if hit is None:
            hit = self.wide[k] = east_asian(self.cps[k])
        return hit

    def _base(self, k, s):
        """AK, AS or U+25CC DOTTED CIRCLE (LB28a's syllable bases)."""
        return s <= k < len(self.cls) and (
            self.cls[k] in _BRAHMIC or self.cps[k] == _DOTTED_CIRCLE)

    def _brahmic(self, k, s):
        c = self.cls
        a = c[k - 1]
        b = c[k]
        if a == AP and (b in _BRAHMIC or self.cps[k] == _DOTTED_CIRCLE):
            return True
        if self._base(k - 1, s) and (b == VF or b == VI):
            return True
        if a == VI and self._base(k - 2, s) and (b == AK or self.cps[k] == _DOTTED_CIRCLE):
            return True
        return self._base(k - 1, s) and self._base(k, s) and k + 1 < len(c) and c[k + 1] == VF

    def allows(self, i, start=0):
        k = self.unit[i]
        while start > 0 and self.unit[start] < 0:
            start -= 1
        s = self.unit[start] if start < len(self.unit) else len(self.cls)
        if k <= s:
            return False
        c = self.cls
        a = c[k - 1]
        b = c[k]
        n = len(c)
        if a in _HARD:
            return not (a == CR and b == LF)
        if b in _HARD or b == SP or b == ZW:
            return False
        if a == ZW:
            return True
        if self.joined[k - 1] or a == WJ or b == WJ or a == GL:
            return False
        if b == GL and a != SP and a != BA and a != HY and a != HH:
            return False
        if b == CL or b == CP or b == EX or b == SY or a == OP:
            return False
        if a == QI and (k - 2 < s or c[k - 2] in _LB15A):
            return False
        if b == QF and (k + 1 >= n or c[k + 1] in _LB15B):
            return False
        if b == IS or (b == NS and (a == CL or a == CP)) or (a == B2 and b == B2):
            return False
        if a == SP:
            return True
        if b == QU or b == QF or a == QU or a == QI:
            return False
        if b == QI and (not self._ea(k - 1) or not self._ea(k + 1)):
            return False
        if a == QF and (not self._ea(k) or k - 2 < s or not self._ea(k - 2)):
            return False
        if a == CB or b == CB:
            return True
        if b in _ALPHA and a in _HYPHEN and (k - 2 < s or c[k - 2] in _LB20A):
            return False
        if b == BA or b == HH or b == HY or b == NS or a == BB:
            return False
        if a in _HYPHEN and k - 2 >= s and c[k - 2] == HL and b != HL:
            return False
        if (a == SY and b == HL) or b == IN:
            return False
        if (a in _ALPHA and b == NU) or (a == NU and b in _ALPHA):
            return False
        if (a == PR and b in _IDEOGRAPHIC) or (a in _IDEOGRAPHIC and b == PO):
            return False
        if (a in _PREFIX and b in _ALPHA) or (a in _ALPHA and b in _PREFIX):
            return False
        if b in _PREFIX:
            j = k - 1
            if c[j] == CL or c[j] == CP:
                j -= 1
            while j >= s and c[j] in _NUMERIC_PUNCT:
                j -= 1
            if j >= s and c[j] == NU:
                return False
        if a in _PREFIX and (b == NU or (b == OP and k + 1 < n and (
                c[k + 1] == NU or (c[k + 1] == IS and k + 2 < n and c[k + 2] == NU)))):
            return False
        if b == NU:
            if a == HY or a == IS:
                return False
            j = k - 1
            while j >= s and c[j] in _NUMERIC_PUNCT:
                j -= 1
            if j >= s and c[j] == NU:
                return False
        if a == JL and (b == JL or b == JV or b == H2 or b == H3):
            return False
        if (a == JV or a == H2) and (b == JV or b == JT):
            return False
        if (a == JT or a == H3) and b == JT:
            return False
        if (a in _KOREAN and b == PO) or (a == PR and b in _KOREAN):
            return False
        if a in _ALPHA and b in _ALPHA:
            return False
        if self._brahmic(k, s):
            return False
        if a == IS and b in _ALPHA:
            return False
        if (a in _ALPHA or a == NU) and b == OP and not self._ea(k):
            return False
        if a == CP and (b in _ALPHA or b == NU) and not self._ea(k - 1):
            return False
        if a == RI and b == RI:
            j = k - 1
            while j >= s and c[j] == RI:
                j -= 1
            return (k - 1 - j) % 2 == 0
        if a == EB and b == EM:
            return False
        return True
