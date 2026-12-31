# Text measurement, wrapping and drawing that follows the simulator's
# Chromium layout: SF Pro advances plus the system tracking table for sans,
# Courier's 0.6em cell for mono, CSS letter-spacing, rounded font metrics and
# LayoutNG's half-leading rule. Emoji clusters take the colour emoji font's
# square advance (see emoji.py).
import math
import struct

import emoji
import linebreak

_TRAK = ((6, 82), (9, 38), (10, 24), (11, 12), (12, 0), (13, -12), (14, -22), (15, -32), (16, -40), (17, -52))
ELLIPSIS = "\u2026"
_ATTACH = (linebreak.CM, linebreak.ZWJ)


def _trak(size):
    if size <= _TRAK[0][0]:
        return _TRAK[0][1]
    for i in range(1, len(_TRAK)):
        s1, t1 = _TRAK[i]
        if size <= s1:
            s0, t0 = _TRAK[i - 1]
            return t0 + (t1 - t0) * (size - s0) / (s1 - s0)
    return _TRAK[-1][1]


def _round(value):
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def has_emoji(text):
    """Cheap test for characters that may start an emoji cluster."""
    for ch in text:
        if ch >= "\u203c" or ch == "\xa9" or ch == "\xae":
            return True
    return False


def _pieces(text):
    """Characters, with each emoji cluster kept whole."""
    out = []
    for piece, keys in emoji.runs(text):
        if keys is None:
            out.extend(piece)
        else:
            out.append(piece)
    return out


def _clusters(text):
    """Pieces that keep combining marks and ZWJ on their base, like the
    grapheme clusters Chromium splits at for overflow-wrap and ellipsis."""
    out = []
    for piece in (_pieces(text) if has_emoji(text) else text):
        if out and len(piece) == 1 and piece >= "\u0300" and linebreak.line_class(ord(piece)) in _ATTACH:
            out[-1] += piece
        else:
            out.append(piece)
    return out


def _plain(text):
    """Whether every character is a cluster of its own with no emoji."""
    for ch in text:
        if ch >= "\u0300" or ch == "\xa9" or ch == "\xae":
            return False
    return True


class Face:
    def __init__(self, path, mono):
        self.path = path
        self.mono = mono
        self.font = None
        with open(path, "rb") as handle:
            head = handle.read(14)
            count = struct.unpack(">H", head[6:8])[0]
            self.upm = struct.unpack(">H", head[12:14])[0]
            data = handle.read(13 * count)
        adv = {}
        for i in range(count):
            offset = i * 13
            cp = (data[offset] << 8) | data[offset + 1]
            adv[cp] = (data[offset + 10] << 8) | data[offset + 11]
        # A soft hyphen is invisible unless a line breaks after it; Blink then
        # draws U+2010 if the font has it.
        adv.pop(0xAD, None)
        self.hyphen = "\u2010" if 0x2010 in adv else "-"
        self.adv = adv

    def load(self):
        if self.font is None:
            self.font = font.load(self.path)  # noqa: F821 - badgeware builtin
        return self.font

    def extra(self, size, spacing=0):
        """Per-glyph addition to the advance: system tracking plus letter-spacing (em),
        letter-spacing truncated to Blink's 1/65536 px glyph advance units."""
        return (0 if self.mono else _trak(size) * size / 2048) + int(spacing * size * 65536) / 65536

    def width(self, text, size, spacing=0):
        adv = self.adv
        scale = size / self.upm
        extra = self.extra(size, spacing)
        total = 0.0
        for ch in text:
            if ch >= "\u203c" or ch == "\xa9" or ch == "\xae":
                return self._mixed_width(text, size, spacing)
            a = adv.get(ord(ch))
            if a is not None:
                total += a * scale + extra
        return total

    def _plain_width(self, text, size, spacing):
        adv = self.adv
        scale = size / self.upm
        extra = self.extra(size, spacing)
        total = 0.0
        for ch in text:
            a = adv.get(ord(ch))
            if a is not None:
                total += a * scale + extra
        return total

    def _mixed_width(self, text, size, spacing):
        step = emoji.advance(size) + spacing * size
        total = 0.0
        for piece, keys in emoji.runs(text):
            if keys is None:
                total += self._plain_width(piece, size, spacing)
            else:
                total += len(keys) * step
        return total

    def metrics(self, size):
        """(ascent, descent) in px as Chromium rounds them on macOS."""
        if self.mono:
            ascent = _round(0.754 * size)
            descent = _round(0.246 * size)
            ascent += int((ascent + descent) * 0.15 + 0.5)
        else:
            ascent = _round(0.9668 * size)
            descent = _round(0.2109 * size)
        return ascent, descent

    def normal(self, size):
        ascent, descent = self.metrics(size)
        return ascent + descent

    def baseline(self, size, line):
        """Offset of the baseline from the top of a line box of height `line`."""
        ascent, descent = self.metrics(size)
        half = (line - ascent - descent) / 2
        floor = int(half)
        if floor > half:
            floor -= 1
        return floor + ascent

    def draw(self, image, text, x, baseline, size, pen, spacing=0):
        if has_emoji(text):
            step = emoji.advance(size) + spacing * size
            for piece, keys in emoji.runs(text):
                if keys is None:
                    self._draw(image, piece, x, baseline, size, pen, spacing)
                    x += self._plain_width(piece, size, spacing)
                else:
                    for key in keys:
                        emoji.draw(image, key, x, baseline, size)
                        x += step
            return
        self._draw(image, text, x, baseline, size, pen, spacing)

    def _draw(self, image, text, x, baseline, size, pen, spacing):
        image.font = self.load()
        image.pen = pen
        if "\xad" in text:
            text = text.replace("\xad", "")
        y = baseline - size
        adv = self.adv
        scale = size / self.upm
        extra = self.extra(size, spacing)
        if extra == 0:
            image.text(text, x, y, size)
            return
        for ch in text:
            a = adv.get(ord(ch))
            if a is None:
                continue
            if ch != " ":
                image.text(ch, x, y, size)
            x += a * scale + extra


def ellipsize(face, text, size, width, spacing=0):
    """Single-line clamp with white-space: nowrap and text-overflow: ellipsis
    (Blink's LineTruncator)."""
    text = _collapse(text)
    available = math.floor(width * 64 + 1e-6)
    if _snap(face.width(text, size, spacing)) <= available + 1:
        return text
    budget = (available - _snap(face.width(ELLIPSIS, size))) / 64
    total = 0.0
    cut = 0
    first = 0
    if not _plain(text):
        for piece in _clusters(text):
            total += face.width(piece, size, spacing)
            first = first or len(piece)
            if total > budget:
                break
            cut += len(piece)
        return text[:cut or first] + ELLIPSIS
    adv = face.adv
    scale = size / face.upm
    extra = face.extra(size, spacing)
    for ch in text:
        a = adv.get(ord(ch))
        total += a * scale + extra if a is not None else 0
        if total > budget:
            break
        cut += 1
    return text[:cut or 1] + ELLIPSIS


def _alnum(ch):
    return "0" <= ch <= "9" or "a" <= ch <= "z" or "A" <= ch <= "Z"


def _breakable(before, prev, ch):
    """Blink's break rule between two ASCII characters (its fast table)."""
    if prev == "-" and "0" <= ch <= "9":
        return _alnum(before)
    if prev in "!\"#%&)*+,.:;=>\\]|}~":
        return ch in "(<[{"
    if prev == "-":
        return ch not in "!$),./:;?]}"
    if prev == "?":
        return ch not in "!\"'),./:;?]}"
    return False


_PAIRS = {}
# User content can contain arbitrary Latin-1 pairs; keep this cross-screen cache small.
_PAIR_CACHE_LIMIT = 256


def _fast(before, prev, ch):
    """Blink's ShouldBreakFast: True/False, or None to ask ICU (UAX #14)."""
    if prev < "!" or ch < "!":
        return False
    if prev == "-":
        if ch > "\x7f":
            return None
        if "0" <= ch <= "9":
            return _alnum(before)
    if prev > "\xff" or ch > "\xff":
        return None
    if prev <= "\x7f" and ch <= "\x7f":
        return _breakable(before, prev, ch)
    # The rest of its build-time table is ICU on the isolated pair.
    key = prev + ch
    value = _PAIRS.get(key)
    if value is None:
        if len(_PAIRS) >= _PAIR_CACHE_LIMIT:
            _PAIRS.clear()
        value = _PAIRS[key] = linebreak.Breaks(key).allows(1)
    return value


def _units(text, start, state):
    """Yield the (word, trailing_space) break units of text[start:] for a line
    that begins at `start`.

    Like Blink's LazyLineBreakIterator: a run of spaces and tabs always breaks
    after it,
    pairs of characters up to U+00FF follow its fast table (with the '-'
    special cases), and any other boundary takes ICU's UAX #14 answer for the
    text from the line start on. state[0] caches the paragraph's Breaks;
    state[1], if any, holds indices that never break (see `_preserved`)."""
    n = len(text)
    glue = state[1] if len(state) > 1 else None
    i = word = start
    while i < n:
        ch = text[i]
        if ch == " " or ch == "\t":
            j = i + 1
            while j < n and (text[j] == " " or text[j] == "\t"):
                j += 1
            yield text[word:i], text[i:j]
            i = word = j
            continue
        if i > word:
            split = _fast(text[i - 2] if i - 2 >= start else "\x00", text[i - 1], ch)
            if split is None:
                if state[0] is None:
                    state[0] = linebreak.Breaks(text)
                split = state[0].allows(i, start)
            if split and not (glue and i in glue):
                yield text[word:i], ""
                word = i
        i += 1
    if i > word or start == n:
        yield text[word:], ""


def _segments(text):
    """All break units of text, as if a new line started at every one."""
    units = []
    state = [None]
    at = 0
    while True:
        for unit in _units(text, at, state):
            units.append(unit)
            at += len(unit[0]) + len(unit[1])
            break
        if at >= len(text):
            return units


def _collapse(text):
    """CSS white-space: normal collapsing (spaces, tabs, CR and LF only)."""
    for ch in "\t\n\r":
        if ch in text:
            text = text.replace(ch, " ")
    return " ".join([part for part in text.split(" ") if part])


def _graphemes(text, start):
    """Character-break units of text[start:] (Blink's break-anywhere retry):
    every cluster is a unit and a run of spaces and tabs hangs after the one
    before."""
    rest = text[start:]
    word = space = ""
    for piece in rest if _plain(rest) else _clusters(rest):
        if piece == " " or piece == "\t":
            space += piece
        elif word or space:
            yield word, space
            word, space = piece, ""
        else:
            word = piece
    if word or space or not rest:
        yield word, space


def _snap(x):
    """`x` px rounded up to Blink's LayoutUnit (1/64 px), in LayoutUnits."""
    return math.ceil(x * 64 - 1e-6)


def _tabs(face, size, spacing, position, count):
    """Advance (px) of `count` preserved tabs at `position` px from the line
    start: Blink's Font::TabWidth for tab-size 8, in 1/65536 px glyph units.
    It uses the font's own space and zero advances, without tracking."""
    scale = size / face.upm
    stop = 8 * (face.adv[32] * scale + spacing * size)
    distance = stop - math.fmod(position, stop)
    if distance < face.adv[48] * scale / 2:
        distance += stop
    return (math.floor(distance * 65536 + 0.5) + (count - 1) * math.floor(stop * 65536 + 0.5)) / 65536


class _Pen:
    """Blink's inline position along one line that starts at `start`. Text is
    split into items at tabs and at `cuts` (element boundaries); every item
    advances the line by its width rounded up to LayoutUnits, and a run of
    tabs moves to the next tab stop. A text item ending in a soft hyphen still
    carries its provisional hyphen (`hyphen` LayoutUnits) when a tab after it
    is measured."""

    def __init__(self, face, text, size, spacing, cuts, start=0, hyphen=0):
        self.face = face
        self.text = text
        self.size = size
        self.spacing = spacing
        self.cuts = cuts
        self.start = start
        self.hyphen = hyphen
        self.base = 0
        self.run = 0.0

    def move(self, i, j, pieces=None):
        text = self.text
        cuts = self.cuts
        while i < j:
            if text[i] == "\t":
                k = i + 1
                while k < j and text[k] == "\t" and k not in cuts:
                    k += 1
                self.base += _snap(self.run)
                self.run = 0.0
                at = self.base
                if i > self.start and text[i - 1] == "\xad":
                    at += self.hyphen
                self.base += _snap(_tabs(self.face, self.size, self.spacing, at / 64, k - i))
                i = k
                continue
            k = i + 1
            while k < j and text[k] != "\t" and k not in cuts:
                k += 1
            if pieces is not None:
                pieces.append((self.base / 64 + self.run, i, k))
            self.run += self.face.width(text[i:k], self.size, self.spacing)
            if k in cuts:
                self.base += _snap(self.run)
                self.run = 0.0
            i = k

    def right(self):
        return self.base + _snap(self.run)


def _pen(face, text, size, spacing, cuts):
    hyphen = _snap(face.width(face.hyphen, size, spacing)) if "\xad" in text else 0
    return _Pen(face, text, size, spacing, cuts, 0, hyphen)


def pieces(face, text, size, spacing=0, cuts=()):
    """(x, start, end) for the runs of one laid-out line between its tabs and
    `cuts`, at Blink's positions; tabs themselves draw nothing."""
    out = []
    _pen(face, text, size, spacing, cuts).move(0, len(text), out)
    return out


def advance(face, text, size, spacing=0, cuts=()):
    """Where the line's next item starts after `text` (px), as `pieces` places it."""
    pen = _pen(face, text, size, spacing, cuts)
    pen.move(0, len(text))
    return pen.right() / 64


def _stale(face, text, pos, end, size, spacing, cuts, limit, hyphen_units):
    """Where Blink paints a hyphen on a line broken inside an item that ends
    in a soft hyphen, or None: the item fit whole with its provisional hyphen,
    a later item overflowed and HandleOverflow broke this item again, and
    Rewind restored the hyphen RemoveHyphen had left on it. It follows the
    item's non-hanging end, before trailing spaces split off after it."""
    n = len(text)
    if end >= n or end in cuts or text[end] == "\t" or text[end - 1] == "\t":
        return None
    stop = end + 1
    while stop < n and stop not in cuts and text[stop] != "\t":
        stop += 1
    if text[stop - 1] != "\xad":
        return None
    pen = _Pen(face, text, size, spacing, cuts, pos, hyphen_units)
    pen.move(pos, stop)
    if pen.right() + hyphen_units > limit:
        return None
    start = _item_start(text, pos, end - 1, cuts)
    hang = end
    while hang > 0 and text[hang - 1] in " \t":
        hang -= 1
    if hang > start:
        return hang
    # Only spaces before the break: ShapeLine keeps them all when the width
    # runs out inside them, else it breaks after the first.
    pen = _Pen(face, text, size, spacing, cuts, pos, hyphen_units)
    pen.move(pos, start)
    room = min(limit - pen.right(), _snap(face.width(text[start:stop], size, spacing)) - 1)
    if face.width(text[start:end], size, spacing) * 64 > room:
        return end
    return start + 1


def _shy_cut(text, i, j, cuts):
    """The first item start inside text[i:j] right after a soft hyphen, or 0."""
    if cuts and "\xad" in text[i:j - 1]:
        for k in range(i + 1, j):
            if k in cuts and text[k - 1] == "\xad":
                return k
    return 0


def _item_start(text, pos, at, cuts):
    """Start of the inline item holding text[at] on a line that starts at pos."""
    while at > pos and at not in cuts and text[at - 1] != "\t":
        at -= 1
    return at


def _retry(fits, limit, start, hyphen_units, anywhere=False):
    """Blink's retry when a hyphen overflows: the item breaks again within the
    width less the hyphen, else the line rewinds to before the item. When
    breaking anywhere, ShapeLine instead keeps the item's first cluster."""
    first = None
    for end, right, hyphen, check, _ in reversed(fits):
        if end > start:
            if right <= limit - hyphen_units:
                return end, hyphen
            first = end, hyphen
            continue
        if anywhere and first is not None and not first[1]:
            return first
        if not (check and right + hyphen_units > limit):
            return end, hyphen
    if anywhere and first is not None and not first[1]:
        return first
    return None


def _restored(pen, text, i, j, cuts, limit):
    """Moves `pen` over the white space text[i:j] after an item that ends in
    a soft hyphen, and says whether a break after it shows that hyphen. Blink
    drops the hyphen once the next item fits, and restores it only when it
    rewinds to an item that follows nothing but tabs: either the first of
    these items that overflows, or the word after them."""
    tabs = True
    while i < j:
        tab = text[i] == "\t"
        k = i + 1
        while k < j and (text[k] == "\t") == tab and k not in cuts:
            k += 1
        pen.move(i, k)
        if pen.right() > limit:
            pen.move(k, j)
            return tabs
        tabs = tabs and tab
        i = k
    return tabs


def _break(face, text, pos, units, size, spacing, limit, hyphen_units, cuts=None, anywhere=False):
    """Blink's ShapeLine + BreakText for one line starting at `pos`: the end
    of the furthest unit whose non-hanging width, rounded up to LayoutUnits,
    fits `limit` (LayoutUnits, epsilon included), and whether it ends in a soft
    hyphen. When that hyphen doesn't fit, the furthest unit fitting the width
    without the hyphen's room wins instead. None if nothing fits. With `cuts`
    (a set, possibly empty) the line is measured item by item, with tabs, and
    a soft hyphen that ends an item follows LineBreaker's provisional hyphen."""
    fits = []
    end = pos
    n = len(text)
    line_width = 0.0
    pen = None if cuts is None else _Pen(face, text, size, spacing, cuts, pos, hyphen_units)
    for word, space in units:
        if pen is None:
            line_width += face.width(word, size, spacing)
            right = _snap(line_width)
        else:
            shy = _shy_cut(text, end, end + len(word), cuts)
            if shy:
                # An item ends at a soft hyphen the next item's marks attach
                # to (as a ZWNJ does): its provisional hyphen must fit there.
                pen.move(end, shy)
                if pen.right() <= limit < pen.right() + hyphen_units:
                    return _retry(fits, limit, _item_start(text, pos, shy - 1, cuts), hyphen_units, anywhere)
                pen.move(shy, end + len(word))
            else:
                pen.move(end, end + len(word))
            right = pen.right()
        end += len(word)
        if right > limit:
            break
        hyphen = check = word.endswith("\xad")
        stop = end + len(space)
        if hyphen and pen is not None:
            if end in cuts or (end < n and text[end] == "\t"):
                # The item ends at its soft hyphen: the hyphen must fit now.
                if right + hyphen_units > limit:
                    return _retry(fits, limit, _item_start(text, pos, end - 1, cuts), hyphen_units, anywhere)
                check = False
                if space:
                    hyphen = _restored(pen, text, end, stop, cuts, limit)
            elif space:
                # Spaces that end the item: a line that fits them whole has
                # no break inside the item, so no hyphen.
                edge = stop if stop == n or stop in cuts else 0
                for k in range(end + 1, stop):
                    if k in cuts or text[k] == "\t":
                        edge = k
                        break
                if edge:
                    pen.move(end, edge)
                    if pen.right() <= limit:
                        hyphen = check = False
                    pen.move(edge, stop)
                else:
                    pen.move(end, stop)
        elif space:
            if pen is None:
                line_width += face.width(space, size, spacing)
                # Pre-wrap spaces that end the paragraph's single item: as above.
                if hyphen and stop == n and _snap(line_width) <= limit:
                    hyphen = check = False
            else:
                pen.move(end, stop)
        word_end = end
        end = stop
        if end > pos:
            fits.append((end, right, hyphen, check, word_end))
    if not fits:
        return None
    end, right, hyphen, check, word_end = fits[-1]
    if check and right + hyphen_units > limit:
        return _retry(fits, limit, _item_start(text, pos, word_end - 1, cuts or ()), hyphen_units, anywhere)
    return end, hyphen


def _preserved(text, cuts):
    """Blink's inline items for pre-wrap text: the text without CR and FF, the
    set of indices in it where an item starts, and the set of indices that
    can't break. Items start at `cuts`, the dropped CRs and FFs (control items
    that draw nothing but still end the item before them), each ZWNJ, and the
    end of the spaces that open a paragraph, which AppendPreserveWhitespace
    puts in an item of their own. A CR or FF item only inherits the break
    opportunity before it, and Blink finds one there only after a space or
    tab, so anywhere else the place it was dropped from can't break. Nor can
    a '-' after one break before a digit: the CR is the '-' rule's context."""
    items = set(cuts) if cuts else set()
    glue = set()
    if "\r" not in text and "\x0c" not in text and "\u200c" not in text:
        start = 0
        for paragraph in text.split("\n"):
            lead = len(paragraph) - len(paragraph.lstrip(" "))
            if 0 < lead < len(paragraph):
                items.add(start + lead)
            start += len(paragraph) + 1
        return text, items, glue
    out = []
    n = 0
    head = True
    lead = 0
    dropped = minus = False
    for ch in text:
        if ch == "\r" or ch == "\x0c":
            items.add(n)
            if n and out[-1] not in " \t\n":
                glue.add(n)
            head = False
            dropped = True
            continue
        if minus and "0" <= ch <= "9":
            glue.add(n)
        minus = dropped and ch == "-"
        dropped = False
        if head:
            if ch == " ":
                lead += 1
            else:
                if lead:
                    items.add(n)
                head = False
        if ch == "\u200c":
            items.add(n)
        elif ch == "\n":
            head = True
            lead = 0
        out.append(ch)
        n += 1
    return "".join(out), items, glue


def fit(face, text, size, width, spacing=0, pre=False, cuts=None):
    """The width (px) a shrink-to-fit box with `overflow-wrap: anywhere` gives
    `text` when `width` is available: its max-content width, the LayoutUnit
    widths of its items summed over its longest line, but at least its
    min-content width when that is a soft hyphen's hyphen."""
    hyphen = _snap(face.width(face.hyphen, size, spacing)) if "\xad" in text else 0
    if not pre:
        best = _snap(face.width(_collapse(text), size, spacing))
        return min(width, max(best, hyphen) / 64)
    text, items, _ = _preserved(text, cuts)
    best = hyphen
    start = 0
    for paragraph in text.split("\n"):
        stop = start + len(paragraph)
        pen = _Pen(face, paragraph, size, spacing, set([c - start for c in items if start < c < stop]))
        pen.move(0, len(paragraph))
        best = max(best, pen.right())
        start = stop + 1
    return min(width, best / 64)


def wrap(face, text, size, width, spacing=0, pre=False, cuts=None, marks=None):
    """Lines for `white-space: normal` (or pre-wrap) with `overflow-wrap: anywhere`,
    following Blink's LineBreaker: break opportunities restart at every line
    start, and a line that finds none is retried at grapheme boundaries. A line
    broken right after a soft hyphen ends with the face's hyphen glyph.
    Pre-wrap keeps tabs and drops CR and FF (draw lines with `layout`); `cuts`
    are the indices of text without those where elements split it into
    separate inline items. `marks` collects (start, hyphen) per line: where the
    line starts in that text (the collapsed text for normal) and the index in
    the line of a hyphen Blink added, or -1."""
    glue = None
    if pre:
        text, cuts, glue = _preserved(text, cuts)
    return _wrap(face, text, size, width, spacing, pre, cuts, marks, glue)


def _wrap(face, text, size, width, spacing, pre, cuts, marks, glue=None):
    paragraphs = text.split("\n") if pre else [_collapse(text)]
    # LineBreaker::AvailableWidthToFit: the LayoutUnit width plus one epsilon.
    limit = math.floor(width * 64 + 1e-6) + 1
    hyphen = face.hyphen
    hyphen_units = _snap(face.width(hyphen, size, spacing))
    lines = []
    start = 0
    for paragraph in paragraphs:
        base = start
        items = None
        state = [None]
        if pre:
            stop = start + len(paragraph)
            items = set([c - start for c in cuts if start < c < stop]) if cuts else set()
            if glue:
                state.append(set([c - start for c in glue if start < c < stop]))
            start = stop + 1
            if not items and "\t" not in paragraph:
                items = None
        pos = 0
        while True:
            found = _break(face, paragraph, pos, _units(paragraph, pos, state), size, spacing, limit, hyphen_units, items)
            if found is None:
                found = _break(face, paragraph, pos, _graphemes(paragraph, pos), size, spacing, limit, hyphen_units, items, True)
            if found is None:
                # Not even one cluster fits: it overflows on a line of its own.
                for word, space in _graphemes(paragraph, pos):
                    end = pos + len(word) + len(space)
                    found = end, word.endswith("\xad")
                    break
            end, hyphenated = found
            line = paragraph[pos:end]
            words = line.rstrip(" \t" if pre else " ")
            if end >= len(paragraph):
                # Blink drops the last line's hyphen once it has been fitted.
                lines.append(line if pre else words)
                if marks is not None:
                    marks.append((base + pos, -1))
                break
            at = -1
            if hyphenated:
                # The hyphen follows the soft hyphen, before any hanging spaces.
                at = len(words)
                line = words + hyphen + line[at:]
            elif items is not None:
                stale = _stale(face, paragraph, pos, end, size, spacing, items, limit, hyphen_units)
                if stale is not None:
                    at = stale - pos
                    line = paragraph[pos:stale] + hyphen + paragraph[stale:end]
            lines.append(line if pre else line.rstrip(" "))
            if marks is not None:
                marks.append((base + pos, at))
            pos = end
    return lines


def layout(face, text, size, width, spacing=0, pre=False, cuts=None):
    """`wrap` as runs to draw: per line a list of (x, run, at), x px from the
    line start at Blink's positions (see `pieces`) and `at` the index in the
    wrapped text (for pre-wrap, without CR and FF) of the run's first
    character. Runs split at tabs and items; a hyphen Blink added is an item
    of its own, so it sits at the item's LayoutUnit edge, with `at` naming the
    character before it. Blank runs are left out."""
    marks = []
    out = []
    glue = None
    if pre:
        text, cuts, glue = _preserved(text, cuts)
    for line, (start, at) in zip(_wrap(face, text, size, width, spacing, pre, cuts, marks, glue), marks):
        local = set()
        if cuts:
            stop = start + len(line) - (at >= 0)
            for c in cuts:
                if start < c < stop:
                    c -= start
                    local.add(c + 1 if 0 <= at <= c else c)
        if at >= 0:
            local.add(at)
            local.add(at + 1)
        runs = []
        for x, i, j in pieces(face, line, size, spacing, local):
            run = line[i:j]
            if run.strip(" \xad"):
                runs.append((x, run, start + i - (0 <= at < i) - (i == at)))
        out.append(runs)
    return out
