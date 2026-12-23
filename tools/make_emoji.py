"""Build Tuftgit's colour emoji pack (tuftgit/assets/emoji.bin).

The simulator draws emoji with the platform colour font Chromium resolves
(Apple Color Emoji on macOS). That artwork may not be redistributed, so the
badge ships the Noto Emoji images (googlefonts/noto-emoji, 2D/png/72) and the
public-domain region-flags set from the same repository instead.

Each emoji is stored once as a strip with every advance Tuftgit's text sizes
produce (8/9/10/11/14/16 px text -> 10/11/13/14/18/20 px emoji) side by side,
downscaled with Lanczos on premultiplied alpha, quantised to a 128-colour
palette with transparency and saved as PNG, so the badge decodes it natively
and blits a window of the strip without scaling.

Skin-tone variants are left out (the badge draws the base emoji at the same
width instead), which halves the pack.

Layout (big-endian):
  b"GPE1"
  u8 n, n x u8               strip sizes, left to right
  u16 n, n x (u32, u32)      Emoji_Presentation=Yes code point ranges
  u16 count, u32 index_len
  count x u16                record offsets into the index, in key order
  index                      per key (UTF-8 bytes, no U+FE0F, sorted):
                             u8 key_len, key, u32 data offset, u16 data length
  PNG strips

Usage: python make_emoji.py <noto-emoji-checkout> <emoji-data.txt> <output>
"""

import io
import struct
import sys
from pathlib import Path

from PIL import Image

SIZES = (10, 11, 13, 14, 18, 20)
COLOURS = 128
TONES = range(0x1F3FB, 0x1F400)
SUBDIVISIONS = {"GB-ENG": "gbeng", "GB-SCT": "gbsct", "GB-WLS": "gbwls"}
FLAG_HEIGHT = 0.75  # flags fit a width x 0.75 box, like the platform emoji


def presentation_ranges(path):
    cps = []
    for raw in Path(path).read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.split(";")[1].strip() != "Emoji_Presentation":
            continue
        span = line.split(";")[0].strip()
        first, _, last = span.partition("..")
        cps.extend(range(int(first, 16), int(last or first, 16) + 1))
    ranges = []
    for cp in sorted(set(cps)):
        if ranges and ranges[-1][1] == cp - 1:
            ranges[-1][1] = cp
        else:
            ranges.append([cp, cp])
    return ranges


def scaled(source, size):
    return source.convert("RGBa").resize((size, size), Image.LANCZOS).convert("RGBA")


def flag(source, size):
    w, h = source.size
    box_w, box_h = size, size * FLAG_HEIGHT
    scale = min(box_w / w, box_h / h)
    fw, fh = max(1, round(w * scale)), max(1, round(h * scale))
    art = source.convert("RGBa").resize((fw, fh), Image.LANCZOS).convert("RGBA")
    cell = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cell.paste(art, ((size - fw) // 2, (size - fh) // 2))
    return cell


def strip(cells):
    out = Image.new("RGBA", (sum(SIZES), max(SIZES)), (0, 0, 0, 0))
    x = 0
    for size, cell in zip(SIZES, cells):
        out.paste(cell, (x, 0))
        x += size
    quantised = out.quantize(COLOURS, method=Image.FASTOCTREE, dither=Image.Dither.NONE)
    data = io.BytesIO()
    quantised.save(data, "PNG", optimize=True)
    return data.getvalue()


def sources(noto):
    for path in sorted((noto / "2D/png/72").glob("emoji_u*.png")):
        cps = [int(part, 16) for part in path.stem[7:].split("_")]
        if len(cps) > 1 and any(cp in TONES for cp in cps):
            continue
        source = Image.open(path).convert("RGBA")
        yield "".join(chr(cp) for cp in cps if cp != 0xFE0F), [scaled(source, size) for size in SIZES]
    for path in sorted((noto / "third_party/region-flags/png").glob("*.png")):
        code = path.stem
        if len(code) == 2 and code.isalpha():
            key = "".join(chr(0x1F1E6 + ord(letter) - 65) for letter in code)
        elif code in SUBDIVISIONS:
            key = "\U0001F3F4" + "".join(chr(0xE0000 + ord(c)) for c in SUBDIVISIONS[code]) + "\U000E007F"
        else:
            continue
        source = Image.open(path).convert("RGBA")
        yield key, [flag(source, size) for size in SIZES]


def main():
    noto, emoji_data, output = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    entries = {}
    for key, cells in sources(noto):
        entries[key.encode()] = strip(cells)
    keys = sorted(entries)
    ranges = presentation_ranges(emoji_data)

    head = b"GPE1" + struct.pack(">B", len(SIZES)) + bytes(SIZES)
    head += struct.pack(">H", len(ranges)) + b"".join(struct.pack(">II", a, b) for a, b in ranges)
    records = []
    index = b""
    for key in keys:
        records.append(len(index))
        index += struct.pack(">B", len(key)) + key + b"\0" * 6
    table = b"".join(struct.pack(">H", offset) for offset in records)
    head += struct.pack(">HI", len(keys), len(index))
    base = len(head) + len(table) + len(index)

    index = bytearray(index)
    blobs = io.BytesIO()
    for key, offset in zip(keys, records):
        data = entries[key]
        struct.pack_into(">IH", index, offset + 1 + len(key), base + blobs.tell(), len(data))
        blobs.write(data)
    output.write_bytes(head + table + bytes(index) + blobs.getvalue())
    print(f"{output}: {len(keys)} emoji, {len(ranges)} presentation ranges, "
          f"index {len(index)} B, {output.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
