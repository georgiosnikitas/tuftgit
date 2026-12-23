# QR encoder for the profile share screen: a port of qrcode-generator 2.0.4
# (c) 2009 Kazuhiko Arase, MIT licence, as used by the simulator, so the
# Tufty draws the very same modules (same version and mask choice).
# Supports byte mode at error-correction level M, versions 1-10.

_RS_M = (
    (1, 26, 16), (1, 44, 28), (1, 70, 44), (2, 50, 32), (2, 67, 43), (4, 43, 27),
    (4, 49, 31), (2, 60, 38, 2, 61, 39), (3, 58, 36, 2, 59, 37), (4, 69, 43, 1, 70, 44))
_POSITIONS = ((), (6, 18), (6, 22), (6, 26), (6, 30), (6, 34), (6, 22, 38), (6, 24, 42),
              (6, 26, 46), (6, 28, 50))
_G15 = 0b10100110111
_G18 = 0b1111100100101
_G15_MASK = 0b101010000010010
_EXP = [0] * 256
_LOG = [0] * 256
for _i in range(8):
    _EXP[_i] = 1 << _i
for _i in range(8, 256):
    _EXP[_i] = _EXP[_i - 4] ^ _EXP[_i - 5] ^ _EXP[_i - 6] ^ _EXP[_i - 8]
for _i in range(255):
    _LOG[_EXP[_i]] = _i


def _gexp(n):
    while n < 0:
        n += 255
    while n >= 256:
        n -= 255
    return _EXP[n]


def _poly(num, shift=0):
    offset = 0
    while offset < len(num) and num[offset] == 0:
        offset += 1
    return list(num[offset:]) + [0] * shift


def _multiply(a, b):
    out = [0] * (len(a) + len(b) - 1)
    for i in range(len(a)):
        for j in range(len(b)):
            out[i + j] ^= _gexp(_LOG[a[i]] + _LOG[b[j]])
    return _poly(out)


def _mod(a, e):
    while len(a) - len(e) >= 0:
        ratio = _LOG[a[0]] - _LOG[e[0]]
        num = list(a)
        for i in range(len(e)):
            num[i] ^= _gexp(_LOG[e[i]] + ratio)
        a = _poly(num)
    return a


def _bch_digit(data):
    digit = 0
    while data:
        digit += 1
        data >>= 1
    return digit


def _bch_type_info(data):
    d = data << 10
    while _bch_digit(d) - _bch_digit(_G15) >= 0:
        d ^= _G15 << (_bch_digit(d) - _bch_digit(_G15))
    return ((data << 10) | d) ^ _G15_MASK


def _bch_type_number(data):
    d = data << 12
    while _bch_digit(d) - _bch_digit(_G18) >= 0:
        d ^= _G18 << (_bch_digit(d) - _bch_digit(_G18))
    return (data << 12) | d


def _blocks(version):
    table = _RS_M[version - 1]
    out = []
    for i in range(0, len(table), 3):
        out.extend([(table[i + 1], table[i + 2])] * table[i])
    return out


class _Bits:
    def __init__(self):
        self.buffer = bytearray()
        self.length = 0

    def put(self, num, length):
        for i in range(length):
            self.bit(((num >> (length - i - 1)) & 1) == 1)

    def bit(self, on):
        index = self.length // 8
        if len(self.buffer) <= index:
            self.buffer.append(0)
        if on:
            self.buffer[index] |= 0x80 >> (self.length % 8)
        self.length += 1


def _mask(pattern, i, j):
    if pattern == 0:
        return (i + j) % 2 == 0
    if pattern == 1:
        return i % 2 == 0
    if pattern == 2:
        return j % 3 == 0
    if pattern == 3:
        return (i + j) % 3 == 0
    if pattern == 4:
        return (i // 2 + j // 3) % 2 == 0
    if pattern == 5:
        return (i * j) % 2 + (i * j) % 3 == 0
    if pattern == 6:
        return ((i * j) % 2 + (i * j) % 3) % 2 == 0
    return ((i * j) % 3 + (i + j) % 2) % 2 == 0


def _payload(data, version):
    bits = _Bits()
    bits.put(4, 4)
    bits.put(len(data), 8 if version < 10 else 16)
    for byte in data:
        bits.put(byte, 8)
    return bits


def _codewords(data, version):
    blocks = _blocks(version)
    bits = _payload(data, version)
    total = sum(dc for _, dc in blocks)
    if bits.length > total * 8:
        raise ValueError("code length overflow")
    if bits.length + 4 <= total * 8:
        bits.put(0, 4)
    while bits.length % 8:
        bits.bit(False)
    while True:
        if bits.length >= total * 8:
            break
        bits.put(0xEC, 8)
        if bits.length >= total * 8:
            break
        bits.put(0x11, 8)
    offset = 0
    dcdata = []
    ecdata = []
    for count, dc in blocks:
        ec = count - dc
        block = [bits.buffer[i + offset] for i in range(dc)]
        offset += dc
        rs = [1]
        for i in range(ec):
            rs = _multiply(rs, [1, _gexp(i)])
        mod = _mod(_poly(block, len(rs) - 1), rs)
        ecdata.append([mod[i + len(mod) - ec] if i + len(mod) - ec >= 0 else 0 for i in range(ec)])
        dcdata.append(block)
    out = []
    for i in range(max(len(b) for b in dcdata)):
        for block in dcdata:
            if i < len(block):
                out.append(block[i])
    for i in range(max(len(b) for b in ecdata)):
        for block in ecdata:
            if i < len(block):
                out.append(block[i])
    return out


def _build(version, codewords, test, pattern):
    n = version * 4 + 17
    m = [[None] * n for _ in range(n)]
    for row, col in ((0, 0), (n - 7, 0), (0, n - 7)):
        for r in range(-1, 8):
            if not 0 <= row + r < n:
                continue
            for c in range(-1, 8):
                if not 0 <= col + c < n:
                    continue
                m[row + r][col + c] = ((0 <= r <= 6 and c in (0, 6)) or (0 <= c <= 6 and r in (0, 6))
                                       or (2 <= r <= 4 and 2 <= c <= 4))
    pos = _POSITIONS[version - 1]
    for row in pos:
        for col in pos:
            if m[row][col] is not None:
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    m[row + r][col + c] = r in (-2, 2) or c in (-2, 2) or (r == 0 and c == 0)
    for r in range(8, n - 8):
        if m[r][6] is None:
            m[r][6] = r % 2 == 0
    for c in range(8, n - 8):
        if m[6][c] is None:
            m[6][c] = c % 2 == 0
    bits = _bch_type_info(pattern)  # level M encodes as 0
    for i in range(15):
        on = not test and ((bits >> i) & 1) == 1
        if i < 6:
            m[i][8] = on
        elif i < 8:
            m[i + 1][8] = on
        else:
            m[n - 15 + i][8] = on
    for i in range(15):
        on = not test and ((bits >> i) & 1) == 1
        if i < 8:
            m[8][n - i - 1] = on
        elif i < 9:
            m[8][15 - i] = on
        else:
            m[8][15 - i - 1] = on
    m[n - 8][8] = not test
    if version >= 7:
        bits = _bch_type_number(version)
        for i in range(18):
            on = not test and ((bits >> i) & 1) == 1
            m[i // 3][i % 3 + n - 11] = on
            m[i % 3 + n - 11][i // 3] = on
    inc = -1
    row = n - 1
    bit = 7
    index = 0
    col = n - 1
    while col > 0:
        if col == 6:
            col -= 1
        while True:
            for c in range(2):
                if m[row][col - c] is None:
                    dark = index < len(codewords) and ((codewords[index] >> bit) & 1) == 1
                    if _mask(pattern, row, col - c):
                        dark = not dark
                    m[row][col - c] = dark
                    bit -= 1
                    if bit == -1:
                        index += 1
                        bit = 7
            row += inc
            if row < 0 or n <= row:
                row -= inc
                inc = -inc
                break
        col -= 2
    return m


def _lost_point(m):
    n = len(m)
    lost = 0
    for row in range(n):
        for col in range(n):
            same = 0
            dark = m[row][col]
            for r in (-1, 0, 1):
                if not 0 <= row + r < n:
                    continue
                line = m[row + r]
                for c in (-1, 0, 1):
                    if (r or c) and 0 <= col + c < n and line[col + c] == dark:
                        same += 1
            if same > 5:
                lost += 3 + same - 5
    for row in range(n - 1):
        a = m[row]
        b = m[row + 1]
        for col in range(n - 1):
            count = a[col] + b[col] + a[col + 1] + b[col + 1]
            if count == 0 or count == 4:
                lost += 3
    for row in range(n):
        line = m[row]
        for col in range(n - 6):
            if (line[col] and not line[col + 1] and line[col + 2] and line[col + 3] and line[col + 4]
                    and not line[col + 5] and line[col + 6]):
                lost += 40
    for col in range(n):
        for row in range(n - 6):
            if (m[row][col] and not m[row + 1][col] and m[row + 2][col] and m[row + 3][col]
                    and m[row + 4][col] and not m[row + 5][col] and m[row + 6][col]):
                lost += 40
    dark = sum(sum(1 for v in line if v) for line in m)
    lost += abs(100 * dark / n / n - 50) / 5 * 10
    return lost


def matrix(text):
    """Return the QR modules for text as a list of rows of booleans."""
    data = bytes(ord(ch) & 0xFF for ch in text)
    version = 1
    while version < 10:
        total = sum(dc for _, dc in _blocks(version))
        if _payload(data, version).length <= total * 8:
            break
        version += 1
    codewords = _codewords(data, version)
    best = 0
    best_lost = 0
    for pattern in range(8):
        lost = _lost_point(_build(version, codewords, True, pattern))
        if pattern == 0 or best_lost > lost:
            best_lost = lost
            best = pattern
    return _build(version, codewords, False, best)
