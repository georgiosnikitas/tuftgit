"""Build Tuftgit's line-break data (tuftgit/assets/linebreak.bin).

Chromium breaks a pair of ASCII characters with Blink's own table but hands
every boundary next to a non-ASCII character to ICU, which applies the
Unicode line breaking algorithm (UAX #14). The badge does the same, so it
needs each code point's Line_Break class (resolved as LB1 describes, with
quotation marks split by Pi/Pf general category) and East_Asian_Width.
Use the Unicode 17 files: Chromium's ICU 78 follows UAX #14 revision 55
(for instance the HH class, which keeps "\u2013abc" together).

Layout (big-endian):
  b"GPL1"
  u16 n, n x (u24 first, u24 last, u8 class)   ranges whose class is not AL
  u16 m, m x (u24 first, u24 last)             East_Asian_Width F, W or H

Class numbers follow CLASSES below (tuftgit/linebreak.py uses the same order).

Usage: python make_linebreak.py <LineBreak.txt> <EastAsianWidth.txt> <output>
(Python's unicodedata must be Unicode 17 too: Python 3.15+.)
"""

import struct
import sys
import unicodedata
from pathlib import Path

CLASSES = ("AL BA B2 BB BK CB CL CM CP CR EX GL HY ID IN IS LF NL NS NU OP PO PR "
           "QU QI QF RI SP SY WJ ZW ZWJ EB EM HH HL H2 H3 JL JV JT AK AP AS VI VF").split()
RESOLVE = {"AI": "AL", "SG": "AL", "XX": "AL", "CJ": "ID"}  # CJ: CSS line-break: normal


def spans(path):
    """(first, last, value) entries, @missing defaults first so entries override them."""
    defaults, entries = [], []
    for raw in Path(path).read_text().splitlines():
        if raw.startswith("# @missing:"):
            span, value = raw[11:].split(";")
            defaults.append((span.strip(), value.strip()))
            continue
        line = raw.split("#", 1)[0].strip()
        if line:
            span, value = line.split(";")[:2]
            entries.append((span.strip(), value.strip()))
    for span, value in defaults + entries:
        first, _, last = span.partition("..")
        yield int(first, 16), int(last or first, 16), value


def merged(values):
    out = []
    for cp in sorted(values):
        value = values[cp]
        if out and out[-1][1] == cp - 1 and out[-1][2] == value:
            out[-1][1] = cp
        else:
            out.append([cp, cp, value])
    return out


# Defaults LineBreak.txt states in its header for unlisted code points (the first
# five are also East_Asian_Width=W by EastAsianWidth.txt's header).
LINE_DEFAULTS = ((0x3400, 0x4DBF, "ID"), (0x4E00, 0x9FFF, "ID"), (0xF900, 0xFAFF, "ID"),
                 (0x20000, 0x2FFFD, "ID"), (0x30000, 0x3FFFD, "ID"), (0x1F000, 0x1FAFF, "ID"),
                 (0x1FC00, 0x1FFFD, "ID"), (0x20A0, 0x20CF, "PR"))


def line_classes(path):
    values = {}
    for first, last, value in LINE_DEFAULTS:
        for cp in range(first, last + 1):
            values[cp] = value
    for first, last, value in spans(path):
        if value == "XX" and first == 0 and last == 0x10FFFF:
            continue
        for cp in range(first, last + 1):
            values[cp] = value
    out = {}
    for cp, value in values.items():
        if value == "SA":
            value = "CM" if unicodedata.category(chr(cp)) in ("Mn", "Mc") else "AL"
        value = RESOLVE.get(value, value)
        if value == "QU":
            category = unicodedata.category(chr(cp))
            value = "QI" if category == "Pi" else "QF" if category == "Pf" else "QU"
        if value != "AL":
            out[cp] = CLASSES.index(value)
    return merged(out)


def wide(path):
    values = {}
    for first, last, value in LINE_DEFAULTS[:5]:
        for cp in range(first, last + 1):
            values[cp] = "W"
    for first, last, value in spans(path):
        if value == "N" and first == 0 and last == 0x10FFFF:
            continue
        for cp in range(first, last + 1):
            values[cp] = value
    return merged({cp: 1 for cp, value in values.items() if value in ("F", "W", "H")})


def u24(value):
    return struct.pack(">I", value)[1:]


def main():
    assert unicodedata.unidata_version.startswith("17."), unicodedata.unidata_version
    line_break, east_asian, output = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    classes = line_classes(line_break)
    widths = wide(east_asian)
    data = b"GPL1" + struct.pack(">H", len(classes))
    data += b"".join(u24(a) + u24(b) + bytes((c,)) for a, b, c in classes)
    data += struct.pack(">H", len(widths)) + b"".join(u24(a) + u24(b) for a, b, _ in widths)
    output.write_bytes(data)
    print(f"{output}: {len(classes)} class ranges, {len(widths)} wide ranges, {len(data)} B")


if __name__ == "__main__":
    main()
