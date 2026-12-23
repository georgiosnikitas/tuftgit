"""Build Tuftgit's picovector vector fonts (.af, wide format).

The simulator renders with the platform fonts Chromium resolves for its CSS:
`system-ui` (SF Pro) and `ui-monospace` (Courier). Neither may be redistributed,
so the badge ships OFL look-alikes instead:

  sans / sans-bold / sans-black
                     Inter Regular / Bold / Black outlines (CSS 400 / 700 / 900)
  mono / mono-bold   Courier Prime Regular / Bold outlines, with glyphs Courier
                     Prime lacks borrowed from Inter and fitted to the mono cell

When SFNS.ttf is available (macOS), each sans glyph keeps SF Pro's advance
width at the optical size Chromium uses for small text, so line lengths,
wrapping and ellipsis points follow the simulator. Only advance numbers are read
from SF Pro; no outline data is copied.

Output is the picovector wide .af layout (see picovector/font_parse.cpp): coordinates
in font units with units_per_em = 2048, so the badge's `size` argument is the CSS px
font size, and glyph baselines sit at y + size.

Usage: python make_fonts.py <font-cache-dir> <output-dir>
"""

import math
import struct
import sys
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

UPM = 2048
FLATNESS = 6.0  # font units; 0.05px at 16px
MONO_ADVANCE = 1229  # 0.6em, Courier's advance

CODEPOINTS = (
    list(range(0x20, 0x7F))
    + list(range(0xA0, 0x180))
    + list(range(0x370, 0x3D0))
    + list(range(0x400, 0x460))
    + list(range(0x2010, 0x2028))
    + list(range(0x2030, 0x203B))
    + [0x20AC, 0x2122, 0x2190, 0x2191, 0x2192, 0x2193, 0x2212, 0x25A0, 0x2605, 0x2713, 0x2715, 0xFFFD]
)


class FlattenPen(BasePen):
    def __init__(self, glyph_set, transform):
        super().__init__(glyph_set)
        self.transform = transform
        self.contours = []
        self.current = None

    def _point(self, pt):
        return self.transform(pt[0], pt[1])

    def _moveTo(self, pt):
        self.current = [self._point(pt)]
        self._last = pt

    def _lineTo(self, pt):
        self.current.append(self._point(pt))
        self._last = pt

    def _curveToOne(self, p1, p2, p3):
        p0 = self._last
        steps = _steps(p0, p1, p2, p3)
        for i in range(1, steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            self.current.append(self._point((x, y)))
        self._last = p3

    def _qCurveToOne(self, p1, p2):
        p0 = self._last
        steps = _steps(p0, p1, p2)
        for i in range(1, steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            self.current.append(self._point((x, y)))
        self._last = p2

    def _closePath(self):
        if self.current:
            self.contours.append(self.current)
        self.current = None

    _endPath = _closePath


def _steps(*points):
    # Wang's bound on segments needed for a given flatness.
    n = len(points) - 1
    dd = 0.0
    for i in range(len(points) - 2):
        ax = points[i][0] - 2 * points[i + 1][0] + points[i + 2][0]
        ay = points[i][1] - 2 * points[i + 1][1] + points[i + 2][1]
        dd = max(dd, math.hypot(ax, ay))
    if dd == 0:
        return 1
    return max(1, min(64, math.ceil(math.sqrt(n * (n - 1) * dd / (8 * FLATNESS)))))


def clean(contour):
    points = []
    for x, y in contour:
        p = (int(round(x)), int(round(y)))
        if not points or points[-1] != p:
            points.append(p)
    if len(points) > 2 and points[0] != points[-1]:
        points.append(points[0])
    return points if len(points) >= 3 else None


class Source:
    def __init__(self, path):
        self.font = TTFont(path)
        self.scale = UPM / self.font["head"].unitsPerEm
        self.cmap = self.font.getBestCmap()
        self.glyphs = self.font.getGlyphSet()

    def has(self, cp):
        return cp in self.cmap

    def advance(self, cp):
        return self.font["hmtx"][self.cmap[cp]][0] * self.scale

    def outline(self, cp, sx=1.0, dx=0.0):
        s = self.scale
        pen = FlattenPen(self.glyphs, lambda x, y: (x * s * sx + dx, -y * s))
        self.glyphs[self.cmap[cp]].draw(pen)
        return [c for c in (clean(c) for c in pen.contours) if c]


def synthetic(cp):
    """Shapes no source font carries: drawn in a 0.6em cell, centred."""
    if cp == 0x2605:  # black star
        cx, cy, ro, ri = 614, -450, 600, 230
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = ro if i % 2 == 0 else ri
            pts.append((int(round(cx + r * math.cos(a))), int(round(cy + r * math.sin(a)))))
        pts.append(pts[0])
        return [pts], 1229
    if cp == 0x25A0:  # black square
        return [[(164, -164), (1064, -164), (1064, -1064), (164, -1064), (164, -164)]], 1229
    return None


def sf_advances(path, weight):
    from fontTools.varLib.instancer import instantiateVariableFont

    font = TTFont(path)
    inst = instantiateVariableFont(font, {"wght": weight, "opsz": 17, "wdth": 100, "GRAD": 400}, inplace=False)
    cmap = inst.getBestCmap()
    scale = UPM / inst["head"].unitsPerEm
    return {cp: inst["hmtx"][g][0] * scale for cp, g in cmap.items()}


def build(primary, fallback=None, advances=None, mono=False):
    glyphs = []
    for cp in CODEPOINTS:
        contours = None
        if mono and cp == 0x2605:
            # Chromium draws ★ from a small system symbol font; match its size.
            contours, adv = synthetic(cp)
        elif primary.has(cp):
            adv = primary.advance(cp)
            dx = 0.0
            if mono and adv:
                # Courier Prime's cell is 1228/2048; Chromium's Courier is 1229.
                dx = (MONO_ADVANCE - adv) / 2
                adv = MONO_ADVANCE
            elif advances and cp in advances:
                dx = (advances[cp] - adv) / 2
                adv = advances[cp]
            contours = primary.outline(cp, dx=dx)
        elif fallback and fallback.has(cp):
            fadv = fallback.advance(cp)
            if mono:
                sx = min(1.0, MONO_ADVANCE / fadv) if fadv else 1.0
                dx = (MONO_ADVANCE - fadv * sx) / 2
                contours = fallback.outline(cp, sx=sx, dx=dx)
                adv = MONO_ADVANCE
            else:
                contours = fallback.outline(cp)
                adv = fadv
        else:
            synth = synthetic(cp)
            if not synth:
                continue
            contours, adv = synth
            if not mono and advances is None:
                pass
        glyphs.append((cp, contours, int(round(adv))))
    return glyphs


def encode(glyphs):
    records = bytearray()
    counts = bytearray()
    points = bytearray()
    path_total = point_total = 0
    for cp, contours, adv in glyphs:
        xs = [p[0] for c in contours for p in c]
        ys = [-p[1] for c in contours for p in c]
        if xs:
            x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        else:
            x0 = y0 = w = h = 0
        if len(contours) > 255:
            raise ValueError(f"too many contours in U+{cp:04X}")
        records += struct.pack(">HhhHHHB", cp, x0, y0, w, h, adv, len(contours))
        for c in contours:
            if len(c) > 512:
                raise ValueError(f"contour too long in U+{cp:04X}: {len(c)}")
            counts += struct.pack(">H", len(c))
            for x, y in c:
                points += struct.pack(">hh", x, y)
            path_total += 1
            point_total += len(c)
    if point_total > 0xFFFF or path_total > 0xFFFF:
        raise ValueError("font too large for the .af header")
    header = b"af!?" + struct.pack(">HHHHH", 0b11, len(glyphs), path_total, point_total, UPM)
    return header + records + counts + points


def main():
    cache = Path(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    inter = cache / "inter" / "extras" / "ttf"
    sources = {
        "sans": Source(inter / "Inter-Regular.ttf"),
        "sans-bold": Source(inter / "Inter-Bold.ttf"),
        "sans-black": Source(inter / "Inter-Black.ttf"),
        "mono": Source(cache / "CourierPrime-Regular.ttf"),
        "mono-bold": Source(cache / "CourierPrime-Bold.ttf"),
    }
    sfns = Path("/System/Library/Fonts/SFNS.ttf")
    sf = {"sans": None, "sans-bold": None, "sans-black": None}
    if sfns.exists():
        sf = {name: sf_advances(sfns, weight) for name, weight in (("sans", 400), ("sans-bold", 700), ("sans-black", 900))}
    plans = {
        "sans": build(sources["sans"], advances=sf["sans"]),
        "sans-bold": build(sources["sans-bold"], advances=sf["sans-bold"]),
        "sans-black": build(sources["sans-black"], advances=sf["sans-black"]),
        "mono": build(sources["mono"], sources["sans"], mono=True),
        "mono-bold": build(sources["mono-bold"], sources["sans-bold"], mono=True),
    }
    for name, glyphs in plans.items():
        data = encode(glyphs)
        (out / f"{name}.af").write_bytes(data)
        print(f"{name}.af: {len(glyphs)} glyphs, {len(data)} bytes")


if __name__ == "__main__":
    main()
