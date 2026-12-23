# Colour emoji for Tuftgit's text, following what the simulator's Chromium does
# with Apple Color Emoji: grapheme clusters picked by emoji presentation rules,
# one square advance per cluster, and the square's placement on the baseline.
# The artwork is the Noto Emoji strip pack built by tools/make_emoji.py.
import struct

PATH = "/system/apps/tuftgit/assets/emoji.bin"

# Advance (= drawn square) for font sizes 5..24 px; the size itself from 25 px.
_ADV = (6, 8, 9, 10, 11, 13, 14, 15, 16, 18, 19, 20, 21, 21, 22, 22, 23, 23, 24, 24)
# Height of the square's top above the baseline for font sizes 5..40 px.
_TOP = (5, 7, 7, 8, 9, 11, 11, 12, 13, 15, 15, 16, 17, 17, 18, 19, 20, 20, 21, 21,
        22, 23, 24, 25, 25, 26, 27, 28, 29, 30, 31, 32, 32, 33, 34, 35)
_KEYCAP = "0123456789#*"
_CACHE = 32

_pack = []
_found = {}
_images = {}
_order = []


def advance(size):
    s = int(size + 0.5)
    if s < 5:
        return max(1, s + 1)
    return _ADV[s - 5] if s < 25 else s


def top(size):
    s = int(size + 0.5)
    if 5 <= s <= 40:
        return _TOP[s - 5]
    return int(s * 0.875 + 0.5)


def _ranges(handle):
    count = struct.unpack(">H", handle.read(2))[0]
    return struct.unpack(">" + "I" * (2 * count), handle.read(8 * count))


def _load():
    if not _pack:
        try:
            with open(PATH, "rb") as handle:
                head = handle.read(5)
                if head[:4] != b"GPE1":
                    raise OSError
                sizes = handle.read(head[4])
                presentation = _ranges(handle)
                count, length = struct.unpack(">HI", handle.read(6))
                table = handle.read(2 * count)
                index = handle.read(length)
            _pack.extend((sizes, presentation, table, index, count))
        except OSError:
            _pack.extend((b"", (), b"", b"", 0))
    return _pack


def _presentation(cp):
    ranges = _load()[1]
    lo, hi = 0, len(ranges) // 2
    while lo < hi:
        mid = (lo + hi) // 2
        if cp < ranges[2 * mid]:
            hi = mid
        elif cp > ranges[2 * mid + 1]:
            lo = mid + 1
        else:
            return True
    return False


def find(key):
    """(offset, length) of a key's strip in the pack, or None."""
    hit = _found.get(key)
    if hit is None:
        table, index, count = _load()[2:]
        want = key.encode()
        hit = False
        lo, hi = 0, count
        while lo < hi:
            mid = (lo + hi) // 2
            at = (table[2 * mid] << 8) | table[2 * mid + 1]
            size = index[at]
            have = index[at + 1:at + 1 + size]
            if have < want:
                lo = mid + 1
            elif have > want:
                hi = mid
            else:
                hit = struct.unpack(">IH", index[at + 1 + size:at + 7 + size])
                break
        if len(_found) > 512:
            _found.clear()
        _found[key] = hit
    return hit or None


def _pictographic(ch):
    return ch >= "\u203c" and (ch <= "\u3299" or ch >= "\U0001f000") or ch == "\xa9" or ch == "\xae"


def _plain(key):
    return "".join(ch for ch in key if not "\U0001f3fb" <= ch <= "\U0001f3ff")


def candidate(ch, keycap):
    """Whether `ch` may start an emoji cluster (keycap: the text has U+20E3)."""
    return ch >= "\u203c" or ch == "\xa9" or ch == "\xae" or (keycap and ch in _KEYCAP)


def cluster(text, i):
    """(end, keys) for an emoji cluster starting at text[i], else None.

    keys holds one pack key per advance Chromium draws: a single key for any
    emoji the platform font supports, one per part for an unsupported ZWJ
    sequence."""
    ch = text[i]
    n = len(text)
    if ch < "\u203c":
        if ch in _KEYCAP:
            j = i + 1
            if j < n and text[j] == "\ufe0f":
                j += 1
            if j < n and text[j] == "\u20e3":
                return j + 1, (ch + "\u20e3",)
            return None
        if ch != "\xa9" and ch != "\xae":
            return None
    elif "\u3299" < ch < "\U0001f000":
        return None
    if "\U0001f1e6" <= ch <= "\U0001f1ff":
        if i + 1 < n and "\U0001f1e6" <= text[i + 1] <= "\U0001f1ff":
            return i + 2, (text[i:i + 2],)
        return i + 1, (ch,)
    parts = [ch]
    selector = ""
    extended = False
    j = i + 1
    while j < n:
        t = text[j]
        if t == "\ufe0f" or t == "\ufe0e":
            if len(parts) == 1 and not selector:
                selector = t
            j += 1
        elif "\U0001f3fb" <= t <= "\U0001f3ff" or "\U000e0020" <= t <= "\U000e007f":
            parts[-1] += t
            extended = True
            j += 1
        elif t == "\u200d" and j + 1 < n and _pictographic(text[j + 1]):
            parts.append(text[j + 1])
            j += 2
        else:
            break
    if len(parts) == 1 and not extended:
        if selector == "\ufe0e":
            return None
        if selector == "\ufe0f":
            return (j, (ch,)) if find(ch) else None
        return (j, (ch,)) if _presentation(ord(ch)) else None
    key = "\u200d".join(parts)
    if find(key):
        return j, (key,)
    plain = _plain(key)
    if plain != key:
        return j, (plain if find(plain) else _plain(parts[0]),)
    if len(parts) == 1:
        return j, (ch,)
    return j, tuple(parts)


def runs(text):
    """[(piece, keys)]: text runs with keys None, emoji clusters with their keys."""
    keycap = "\u20e3" in text
    out = []
    start = i = 0
    n = len(text)
    while i < n:
        if candidate(text[i], keycap):
            hit = cluster(text, i)
            if hit:
                if start < i:
                    out.append((text[start:i], None))
                out.append((text[i:hit[0]], hit[1]))
                i = start = hit[0]
                continue
        i += 1
    if start < n:
        out.append((text[start:], None))
    return out


def _strip(key):
    img = _images.get(key)
    if img is None:
        hit = find(key)
        if not hit:
            return None
        with open(PATH, "rb") as handle:
            handle.seek(hit[0])
            data = handle.read(hit[1])
        try:
            img = image.load(data)  # noqa: F821 - badgeware builtin
        except (ValueError, MemoryError):
            return None
        if len(_order) >= _CACHE:
            _images.pop(_order.pop(0), None)
        _images[key] = img
        _order.append(key)
    return img


def draw(target, key, x, baseline, size):
    """Draw one emoji square with its left edge at x on the given baseline."""
    img = _strip(key)
    if img is None:
        return
    sizes = _load()[0]
    adv = advance(size)
    left = int(x + 0.5)
    y = int(baseline + 0.5) - top(size)
    offset = 0
    for cell in sizes:
        if cell >= adv or cell == sizes[-1]:
            break
        offset += cell
    view = img.window(rect(offset, 0, cell, cell))  # noqa: F821 - badgeware builtin
    if cell == adv:
        target.blit(view, vec2(left, y))  # noqa: F821
    else:
        target.blit(view, rect(left, y, adv, adv), image.BILINEAR)  # noqa: F821
