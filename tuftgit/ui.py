# Layout and painting for Tuftgit's 320x240 screen.
#
# The simulator's CSS (simulator/tuftgit.css) is reproduced as explicit box
# arithmetic: a screen is laid out once into a display list of paint ops in
# content coordinates (y = 0 is the top of the scrollable body), using Chromium's
# rules (1/64 px layout units, rounded font metrics, floored half-leading, pixel
# snapped box edges), then painted through a clip of the 191 px body viewport at
# the current scroll offset.
import math
from array import array

from icons import ICONS
from text import ELLIPSIS, Face, ellipsize, fit, layout
from theme import PALETTES, rgb

APP_DIR = "/system/apps/tuftgit"
BODY_TOP = 25
BODY_BOTTOM = 216
VIEW_H = 191
WIDTH = 320


def _face(name, mono):
    return Face(APP_DIR + "/assets/" + name + ".af", mono)


SANS = _face("sans", False)
BOLD = _face("sans-bold", False)
BLACK = _face("sans-black", False)
MONO = _face("mono", True)
MONO_BOLD = _face("mono-bold", True)

PEN = {}
_alpha = {}
THEME = ["macchiato"]


def set_theme(name):
    THEME[0] = name
    PEN.clear()
    _alpha.clear()
    for key, value in PALETTES[name].items():
        PEN[key] = color.rgb(*rgb(value))  # noqa: F821 - badgeware builtin
    PEN["white"] = color.rgb(255, 255, 255)  # noqa: F821
    PEN["black"] = color.rgb(0, 0, 0)  # noqa: F821
    # Buy Me a Coffee yellow, and `color-mix(in srgb, #ffdd00 25%, transparent)`.
    PEN["bmc"] = color.rgb(255, 221, 0)  # noqa: F821
    PEN["bmc-glow"] = color.rgb(255, 221, 0, 64)  # noqa: F821


def pen_alpha(name, amount):
    level = int(amount * 255 + 0.5)
    key = (name, level)
    pen = _alpha.get(key)
    if pen is None:
        r, g, b = rgb(PALETTES[THEME[0]][name])
        pen = _alpha[key] = color.rgb(r, g, b, level)  # noqa: F821
    return pen


def lu(value):
    """Chromium LayoutUnit (1/64 px, floored)."""
    return math.floor(value * 64) / 64


def lu_ceil(value):
    return math.ceil(value * 64 - 1e-6) / 64


def snap(value):
    return math.floor(value + 0.5)


def line(size, factor):
    return lu(size * factor)


def ease_in_out(t):
    """CSS ease-in-out, cubic-bezier(.42, 0, .58, 1)."""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    lo, hi = 0.0, 1.0
    u = t
    for _ in range(18):
        u = (lo + hi) / 2
        x = 3 * (1 - u) * (1 - u) * u * 0.42 + 3 * (1 - u) * u * u * 0.58 + u * u * u
        if x < t:
            lo = u
        else:
            hi = u
    return 3 * (1 - u) * u * u + u * u * u


# ---------------------------------------------------------------- primitives

def fill(x0, y0, x1, y1, radius, pen):
    if x1 <= x0 or y1 <= y0:
        return
    screen.pen = pen  # noqa: F821
    if radius <= 0:
        screen.rectangle(x0, y0, x1 - x0, y1 - y0)  # noqa: F821
    else:
        radius = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
        screen.shape(shape.rounded_rectangle(x0, y0, x1 - x0, y1 - y0, radius))  # noqa: F821


def box_edges(x, y, w, h, oy):
    return snap(x), snap(y + oy), snap(x + w), snap(y + h + oy)


_icon_cache = {}
_STROKE = 1.75


def _icon_shapes(name):
    shapes = _icon_cache.get(name)
    if shapes is not None:
        return shapes
    shapes = []
    flags_open = shape.PATH_OPEN | shape.JOIN_ROUND | shape.CAP_ROUND | shape.ALIGN_CENTER  # noqa: F821
    flags_closed = shape.PATH_CLOSED | shape.JOIN_ROUND | shape.CAP_ROUND | shape.ALIGN_CENTER  # noqa: F821
    for part in ICONS[name]:
        kind = part[0]
        if kind == "C":
            _, cx, cy, r, filled = part
            item = shape.circle(cx, cy, r)  # noqa: F821
            if not filled:
                item.stroke(_STROKE, flags_closed)
            shapes.append((item, filled))
        elif kind == "R":
            _, x, y, w, h, r, filled = part
            item = shape.rounded_rectangle(x, y, w, h, r) if r else shape.rectangle(x, y, w, h)  # noqa: F821
            if not filled:
                item.stroke(_STROKE, flags_closed)
            shapes.append((item, filled))
        else:
            _, closed, points = part
            item = shape.custom(array("f", points))  # noqa: F821
            item.stroke(_STROKE, flags_closed if closed else flags_open)
            shapes.append((item, False))
    _icon_cache[name] = shapes
    return shapes


def icon(name, x, y, size, pen, part_pens=None):
    """Draw a 24x24 viewBox icon scaled to `size` px with its top-left at x, y."""
    transform = mat3().translate(x, y).scale(size / 24, size / 24)  # noqa: F821
    for index, (item, _filled) in enumerate(_icon_shapes(name)):
        item.transform = transform
        screen.pen = part_pens[index] if part_pens else pen  # noqa: F821
        screen.shape(item)  # noqa: F821


_logo = []


def logo(x, y, large):
    """Blit the Buy Me a Coffee logo (assets/bmc-logo.png, built by tools/make_logo.mjs):
    19x27 when `large`, else 10x14, with its top-left at x, y."""
    if not _logo:
        try:
            with open(APP_DIR + "/assets/bmc-logo.png", "rb") as handle:
                _logo.append(image.load(handle.read()))  # noqa: F821
        except (OSError, ValueError, MemoryError):
            _logo.append(None)
    if _logo[0] is not None:
        view = _logo[0].window(rect(0, 0, 19, 27) if large else rect(19, 0, 10, 14))  # noqa: F821
        screen.blit(view, vec2(x, y))  # noqa: F821


def radial(x0, y0, x1, y1, radius, at_x, at_y, pen_name, strength, stop):
    """CSS radial-gradient(ellipse at X% Y%, color-mix(c S%, transparent), transparent STOP)
    over the padding box (x0, y0)-(x1, y1); farthest-corner sizing."""
    w = x1 - x0
    h = y1 - y0
    cx = x0 + w * at_x
    cy = y0 + h * at_y
    rx = 1.41421356 * max(cx - x0, x1 - cx)
    ry = 1.41421356 * max(cy - y0, y1 - cy)
    if rx <= 0 or ry <= 0:
        return
    r, g, b = rgb(PALETTES[THEME[0]][pen_name])
    stops = [(0, color.rgb(r, g, b, int(255 * strength + 0.5))), (stop, color.rgb(r, g, b, 0)),  # noqa: F821
             (1, color.rgb(r, g, b, 0))]  # noqa: F821
    transform = mat3().translate(cx, cy).scale(rx / ry, 1).translate(-cx, -cy)  # noqa: F821
    screen.pen = brush.gradient(brush.RADIAL, cx, cy, cx + ry, cy, stops, transform)  # noqa: F821
    screen.shape(shape.rounded_rectangle(x0, y0, w, h, radius))  # noqa: F821


# ---------------------------------------------------------------- paint ops
# Each op is a tuple (y0, y1, painter, ...) in content coordinates.

_selected = [-1]
_clock = [0]


def _p_text(op, oy):
    face, value, x, base, size, pen, spacing = op[3:]
    face.draw(screen, value, x, snap(base) + oy, size, PEN[pen], spacing)  # noqa: F821


def _p_fill(op, oy):
    x, y, w, h, radius, pen = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, w, h, oy)
    fill(x0, y0, x1, y1, radius, PEN[pen] if isinstance(pen, str) else pen)


def _p_box(op, oy):
    x, y, w, h, radius, item, background = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, w, h, oy)
    border = "purple" if item is not None and item == _selected[0] else "surface"
    fill(x0, y0, x1, y1, radius, PEN[border])
    fill(x0 + 1, y0 + 1, x1 - 1, y1 - 1, radius - 1, PEN["mantle"])
    if background:
        at_x, at_y, strength, stop = background[:4]
        tint = background[4] if len(background) > 4 else "purple"
        radial(x0 + 1, y0 + 1, x1 - 1, y1 - 1, radius - 1, at_x, at_y, tint, strength, stop)


def _p_reply_box(op, oy):
    x, y, w, h = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, w, h, oy)
    fill(x0, y0, x1, y1, 6, PEN["surface"])
    clip = screen.clip  # noqa: F821
    screen.clip = rect(x0, max(y0, BODY_TOP), 4, max(0, min(y1, BODY_BOTTOM) - max(y0, BODY_TOP)))  # noqa: F821
    fill(x0, y0, x1, y1, 6, PEN["purple"])
    screen.clip = clip  # noqa: F821
    fill(x0 + 2, y0 + 1, x1 - 1, y1 - 1, 4.5, PEN["mantle"])


def _p_lane(op, oy):
    x, y, w, h, item, accent = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, w, h, oy)
    border = "purple" if item == _selected[0] else "surface"
    fill(x0, y0, x1, y1, 6, PEN[border])
    fill(x0 + 1, y0 + 1, x1 - 1, y1 - 1, 5, PEN[accent])
    fill(x0 + 3, y0 + 1, x1 - 1, y1 - 1, 5, PEN["mantle"])


def _p_icon(op, oy):
    name, x, y, size, pen = op[3:]
    icon(name, snap(x), snap(y) + oy, size, PEN[pen])


def _p_logo(op, oy):
    x, y = op[3:]
    logo(snap(x), snap(y) + oy, False)


def _p_coffee_logo(op, oy):
    # `.coffee-logo`: a 40px #ffdd00 circle with a 3px spread shadow, the logo centred in it.
    x, y = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, 40, 40, oy)
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2
    screen.pen = PEN["bmc-glow"]  # noqa: F821
    screen.shape(shape.circle(cx, cy, 23))  # noqa: F821
    screen.pen = PEN["bmc"]  # noqa: F821
    screen.shape(shape.circle(cx, cy, 20))  # noqa: F821
    logo(snap(x + 10.5), snap(y + 6.5) + oy, True)


def _p_avatar(op, oy):
    x, y, size, radius, holder = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, size, size, oy)
    circle = radius is None
    if circle:
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        r = (x1 - x0) / 2
        screen.pen = PEN["purple"]  # noqa: F821
        screen.shape(shape.circle(cx, cy, r))  # noqa: F821
        screen.pen = PEN["surface"]  # noqa: F821
        screen.shape(shape.circle(cx, cy, r - 1))  # noqa: F821
    else:
        fill(x0, y0, x1, y1, radius, PEN["purple"])
        fill(x0 + 1, y0 + 1, x1 - 1, y1 - 1, radius - 1, PEN["surface"])
    picture = holder.get("image") if holder else None
    if picture is None:
        return
    inner = x1 - x0 - 2
    scale = inner / max(1, picture.width)
    transform = mat3().translate(x0 + 1, y0 + 1).scale(scale, scale)  # noqa: F821
    screen.pen = brush.image(picture, transform)  # noqa: F821
    if circle:
        screen.shape(shape.circle((x0 + x1) / 2, (y0 + y1) / 2, inner / 2))  # noqa: F821
    else:
        screen.shape(shape.rounded_rectangle(x0 + 1, y0 + 1, inner, inner, radius - 1))  # noqa: F821


def _p_qr(op, oy):
    x, y, modules, cell, offset = op[3:]
    x0, y0, x1, y1 = box_edges(x, y, 148, 148, oy)
    fill(x0, y0, x1, y1, 6, PEN["white"])
    # The SVG's own square white background overflows the rounded box.
    side = cell * (len(modules) + 8)
    edge = offset - cell * 4
    fill(x0 + edge, y0 + edge, x0 + edge + side, y0 + edge + side, 0, PEN["white"])
    screen.pen = PEN["black"]  # noqa: F821
    left = x0 + offset
    top = y0 + offset
    for r, row in enumerate(modules):
        c = 0
        n = len(row)
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                screen.rectangle(left + start * cell, top + r * cell, (c - start) * cell, cell)  # noqa: F821
            else:
                c += 1


def _p_heat(op, oy):
    x, y, columns, cells = op[3:]
    # Chromium grid: free space in 1/64 px units, leftover units go to the last tracks.
    free = 282 * 64 - (columns - 1) * 64
    base = free // columns
    wide = columns - (free - base * columns)
    pens = (PEN["heat0"], PEN["heat1"], PEN["heat2"], PEN["heat3"], PEN["heat4"])
    for index, level in enumerate(cells):
        if level < 0:
            continue
        col = index // 7
        row = index % 7
        cx = x + (col * (base + 64) + max(0, col - wide)) / 64
        width = (base + (1 if col >= wide else 0)) / 64
        cy = y + row * 4
        x0, y0, x1, y1 = box_edges(cx, cy, width, 3, oy)
        screen.pen = pens[level]  # noqa: F821
        screen.shape(shape.rounded_rectangle(x0, y0, x1 - x0, y1 - y0, 0.6))  # noqa: F821


def _p_connection(op, oy):
    x, y, error, started = op[3:]
    vx0, vy0, vx1, vy1 = box_edges(x, y, 78, 68, oy)
    fill(vx0, vy0, vx1, vy1, 5, PEN["surface"])
    fill(vx0 + 1, vy0 + 1, vx1 - 1, vy1 - 1, 4, PEN["base"])
    clip = screen.clip  # noqa: F821
    top = max(vy0 + 1, BODY_TOP)
    bottom = min(vy1 - 1, BODY_BOTTOM)
    if bottom <= top:
        return
    screen.clip = rect(vx0 + 1, top, vx1 - vx0 - 2, bottom - top)  # noqa: F821
    px0 = vx0 + 1
    py0 = vy0 + 1
    fill(px0 + 19, snap(py0 + 32.5), px0 + 57, snap(py0 + 32.5) + 1, 0, PEN["surface"])
    for left, name, pen in ((5, "user", "purple"), (44, "branch", "red" if error else "teal")):
        nx = px0 + left
        ny = snap(py0 + 19.5)
        fill(nx, ny, nx + 27, ny + 27, 7, PEN["surface"])
        fill(nx + 1, ny + 1, nx + 26, ny + 26, 6, PEN["mantle"])
        icon(name, nx + 7, ny + 7, 13, PEN[pen])
    if not error:
        phase = ((_clock[0] - started) % 1800) / 1800 if started is not None else 0
        shift = 38 * (ease_in_out(phase * 2) if phase < 0.5 else 1 - ease_in_out(phase * 2 - 1))
        cx = px0 + 18 + 3 + shift
        cy = py0 + 30 + 3
        r, g, b = rgb(PALETTES[THEME[0]]["purple"])
        glow = [(0, color.rgb(r, g, b, 61)), (0.25, color.rgb(r, g, b, 49)), (0.33, color.rgb(r, g, b, 40)),  # noqa: F821
                (0.5, color.rgb(r, g, b, 23)), (0.67, color.rgb(r, g, b, 11)), (0.83, color.rgb(r, g, b, 4)),  # noqa: F821
                (1, color.rgb(r, g, b, 0))]  # noqa: F821
        screen.pen = brush.gradient(brush.RADIAL, cx, cy, cx + 12, cy, glow)  # noqa: F821
        screen.shape(shape.circle(cx, cy, 12))  # noqa: F821
        screen.pen = PEN["purple"]  # noqa: F821
        screen.shape(shape.circle(cx, cy, 3))  # noqa: F821
    screen.clip = clip  # noqa: F821


def _p_progress(op, oy):
    x, y, w, error, started = op[3:]
    width = lu((w - 6) / 3)
    for index in range(3):
        bx = x + index * (width + 3)
        x0, y0, x1, y1 = box_edges(bx, y, width, 3, oy)
        if index:
            pen = PEN["surface"]
        elif error:
            pen = PEN["red"]
        else:
            phase = ((_clock[0] - started) % 2400) / 1200 if started is not None else 0
            t = ease_in_out(phase if phase <= 1 else 2 - phase)
            pen = pen_alpha("purple", 1 - 0.65 * t)
        fill(x0, y0, x1, y1, 1.5, pen)


# ---------------------------------------------------------------- layout

SMALL_GAP = 2
P_LINE = line(11, 1.3)      # 14.296875
META_LINE = 13.0
H2_LINE = line(16, 1.12)    # 17.90625


class Layout:
    """Builds the display list for one screen body."""

    def __init__(self, padding=8):
        self.ops = []
        self.items = []          # [top, bottom, action]
        self.y = padding
        self.padding = padding
        self.prev = None
        self.margin = 0
        self.animated = False
        self.height = 0

    # -- helpers
    def op(self, y0, y1, painter, *args):
        self.ops.append((y0, y1, painter) + args)

    def text(self, face, value, x, top, line_box, size, pen, spacing=0):
        base = top + face.baseline(size, line_box)
        ascent, descent = face.metrics(size)
        self.op(base - ascent - 2, base + descent + 2, _p_text, face, value, x, base, size, pen, spacing)

    def runs(self, face, runs, x, top, line_box, size, pen, spacing=0):
        """One line from `layout`."""
        for dx, run, _ in runs:
            self.text(face, run, x + dx, top, line_box, size, pen, spacing)

    def block(self, kind):
        margin = self.margin
        if self.prev == "detail" and kind in ("rows", "detail", "metrics"):
            margin = max(margin, 5)
        elif self.prev == "metrics" and kind == "rows":
            margin = max(margin, 5)
        if self.prev is not None:
            self.y += margin
        self.prev = kind
        self.margin = 0

    def item(self, top, bottom, action):
        self.items.append([top, bottom, action])
        return len(self.items) - 1

    def done(self):
        self.height = self.y + self.padding
        return self

    def max_scroll(self):
        return max(0, snap(self.height) - VIEW_H)

    # -- blocks
    def heading(self, title, hint=None):
        self.block("heading")
        if hint:
            for runs in layout(MONO, hint, 10, 300):
                self.runs(MONO, runs, 10, self.y, 13, 10, "sub")
                self.y += 13
        if title:
            for runs in layout(BOLD, title, 16, 300, -0.035):
                self.runs(BOLD, runs, 10, self.y, H2_LINE, 16, "text", -0.035)
                self.y += H2_LINE
        self.margin = 6

    def panel(self, children):
        self.block("detail")
        self.y += self._detail(10, self.y, 300, children, False)

    def _detail(self, x, y, w, children, reply):
        index = len(self.ops)
        self.ops.append(None)
        left = x + (2 if reply else 1) + 7
        width = w - (3 if reply else 2) - 14
        cy = y + 1 + 7
        previous = None
        for child in children:
            kind = child[0]
            if previous is not None:
                cy += 6
            if kind == "p":
                cy = self._para(SANS, child[1], 11, P_LINE, left, cy, width, "text", True)
            elif kind == "meta":
                cy = self._para(SANS, child[1], 10, META_LINE, left, cy, width, "sub", True)
            elif kind == "h3":
                cy = self._para(BOLD, child[1], 11, P_LINE, left, cy, width, "text", False)
            elif kind == "pill":
                label = child[1]
                pen = child[2] if len(child) > 2 else "sub"
                tw = lu_ceil(MONO_BOLD.width(label, 8))
                self.op(cy, cy + 13, _p_fill, left, cy, tw + 10, 13, 4, "surface")
                self.text(MONO_BOLD, label, left + 5, cy + 2, 9, 8, pen)
                cy += 13
            elif kind == "reply":
                if previous == "reply":
                    cy += 5
                cy += self._detail(left + 8, cy, width - 8, child[1], True)
            previous = kind
        height = cy + 7 + 1 - y
        if reply:
            self.ops[index] = (y, y + height, _p_reply_box, x, y, w, height)
        else:
            self.ops[index] = (y, y + height, _p_box, x, y, w, height, 6, None, None)
        return height

    def _para(self, face, value, size, line_box, x, y, width, pen, pre):
        for runs in layout(face, value, size, width, 0, pre):
            self.runs(face, runs, x, y, line_box, size, pen)
            y += line_box
        return y

    def rows(self, entries):
        """entries: (title, hint, icon, action, tag, accent[, lane])"""
        self.block("rows")
        first = True
        for entry in entries:
            if not first:
                self.y += 4
            first = False
            self.y += self.row(10, self.y, 300, *entry)

    def row(self, x, y, w, title, hint, symbol, action, tag=None, accent=None, lane=False,
            height=None, small=10):
        small_line = line(small, 1.3)
        copy_h = 13 + (SMALL_GAP + small_line if hint else 0)
        tag_value = None if tag is None else str(tag)
        tag_h = (16 if lane else 10) if tag_value is not None else 0
        chevron_w = lu_ceil(SANS.width("\u203a", 11))
        inner = max(22, copy_h, tag_h, P_LINE)
        if height is None:
            height = max(inner + 10, 40 if lane else 30)
        index = len(self.items)
        self.item(y, y + height, action)
        if lane:
            self.op(y, y + height, _p_lane, x, y, w, height, index, accent or "purple")
        else:
            self.op(y, y + height, _p_box, x, y, w, height, 6, index, None)
        top = y + 1 + 4
        space = height - 10
        icon_x = x + 1 + (8 if lane else 6)
        icon_y = top + (space - 22) / 2
        self.op(icon_y, icon_y + 22, _p_fill, icon_x, icon_y, 22, 22, 5, "surface")
        if symbol == "bmc":
            # `.row-icon img`: the 10x14 logo centred in the 22px tile.
            self.op(icon_y, icon_y + 22, _p_logo, icon_x + 6, icon_y + 4)
        else:
            self.op(icon_y, icon_y + 22, _p_icon, symbol, icon_x + 4.5, icon_y + 4.5, 13, accent or "purple")
        right = x + w - 1 - 6
        chevron_x = right - chevron_w
        chevron_y = top + (space - P_LINE) / 2
        self.text(SANS, "\u203a", chevron_x, chevron_y, P_LINE, 11, "purple")
        copy_right = chevron_x - 7
        if tag_value is not None:
            tw = lu_ceil(MONO_BOLD.width(tag_value, 9))
            box_w = tw + (10 if lane else 0)
            tag_x = chevron_x - 7 - box_w
            tag_y = top + (space - tag_h) / 2
            if lane:
                self.op(tag_y, tag_y + 16, _p_fill, tag_x, tag_y, box_w, 16, 4, "surface")
                self.text(MONO_BOLD, tag_value, tag_x + 5, tag_y + 3, 10, 9, accent or "teal")
            else:
                self.text(MONO_BOLD, tag_value, tag_x, tag_y, 10, 9, accent or "teal")
            copy_right = tag_x - 7
        copy_x = icon_x + 22 + 7
        copy_w = copy_right - copy_x
        copy_y = top + (space - copy_h) / 2
        self.text(BOLD, ellipsize(BOLD, title, 10, copy_w), copy_x, copy_y, 13, 10, "text")
        if hint:
            self.text(SANS, ellipsize(SANS, hint, small, copy_w), copy_x, copy_y + 13 + SMALL_GAP, small_line, small, "sub")
        return height

    def metrics(self, values):
        self.block("metrics")
        columns = 2 if len(values) == 2 else 3
        width = lu((300 - 4 * (columns - 1)) / columns)
        strong_line = line(14, 1.3)
        y = self.y
        for start in range(0, len(values), columns):
            chunk = values[start:start + columns]
            laid = []
            tallest = 0
            for value, label in chunk:
                strong = layout(BOLD, str(value), 14, width - 12)
                hint = layout(SANS, str(label), 10, width - 12)
                h = 12 + len(strong) * strong_line + 2 + len(hint) * 13
                laid.append((strong, hint))
                tallest = max(tallest, h)
            for column, (strong, hint) in enumerate(laid):
                x = 10 + column * (width + 4)
                self.op(y, y + tallest, _p_box, x, y, width, tallest, 6, None, None)
                strong_h = len(strong) * strong_line
                # The tile's grid stretches both auto rows equally to the tallest tile.
                stretch = lu((tallest - (12 + strong_h + 2 + len(hint) * 13)) / 2)
                cy = y + 6
                for runs in strong:
                    self.runs(BOLD, runs, x + 6, cy, strong_line, 14, "teal")
                    cy += strong_line
                cy += stretch + 2
                for runs in hint:
                    self.runs(SANS, runs, x + 6, cy, 13, 10, "sub")
                    cy += 13
            y += tallest + 4
        self.y = y - 4

    def code(self, lines, language):
        self.block("other")
        top = self.y
        index = len(self.ops)
        self.ops.append(None)
        row_line = line(9, 1.65)
        y = top + 1 + 6
        for number, value in enumerate(lines):
            label = str(number + 1)
            # `.line-number`: 21px wide less 5px padding, text right-aligned.
            self.text(MONO, label, 10 + 1 + 16 - lu_ceil(MONO.width(label, 9)), y, row_line, 9, "sub")
            tokens = tokenize(value, language)
            free = value
            if "\r" in value or "\x0c" in value:
                free, tokens = _drop_ignored(value, tokens)
            # `code` is a flex item at most 300 - 2 border - 21 number - 5
            # padding wide, shrunk to fit; each token span is an inline item.
            cuts = [token[0] for token in tokens[1:]]
            laid = layout(MONO, value, 9, fit(MONO, value, 9, 272, 0, True, cuts), 0, True, cuts) if free else ()
            k = 0
            for runs in laid:
                for dx, run, at in runs:
                    while tokens[k][1] <= at:
                        k += 1
                    self.text(MONO, run, 10 + 1 + 21 + dx, y, row_line, 9, tokens[k][2])
                y += row_line
            if not laid:
                y += row_line
        height = y + 6 + 1 - top
        self.ops[index] = (top, top + height, _p_box, 10, top, 300, height, 6, None, None)
        self.y = top + height

    # -- overview
    def overview(self, data):
        """data: dict with name, login, descriptions, location, time, followers,
        following, avatar(holder), year, total, cells, calendar_hint, actions."""
        self.padding = 7
        self.y = 7
        self.prev = "grid"
        card = self.item(7, 87, data["open_profile"])
        self.op(7, 87, _p_box, 10, 7, 300, 80, 6, card, (0.08, 0.10, 0.21, 0.70))
        self.op(7, 87, _p_avatar, 19, 7 + 1 + 4 + 14, 42, 8, data["avatar"])
        chevron_w = lu_ceil(SANS.width("\u203a", 14))
        chevron_line = line(14, 1.3)
        copy_x = 70
        copy_w = 301 - chevron_w - 9 - copy_x
        self.text(SANS, "\u203a", 301 - chevron_w, 12 + (70 - chevron_line) / 2, chevron_line, 14, "purple")
        name_line = line(16, 1.1)
        small_line = line(9, 1.3)
        place_h = 13 if data["time"] is None else small_line
        lines = [name_line, 13] + [small_line] * len(data["descriptions"]) + [place_h, small_line]
        copy_h = sum(lines) + (len(lines) - 1)
        y = 12 + (70 - copy_h) / 2
        self.text(BOLD, ellipsize(BOLD, data["name"], 16, copy_w, -0.05), copy_x, y, name_line, 16, "text", -0.05)
        y += name_line + 1
        self.text(SANS, ellipsize(SANS, "@" + data["login"], 10, copy_w), copy_x, y, 13, 10, "sub")
        y += 14
        for value in data["descriptions"]:
            self.text(SANS, ellipsize(SANS, value, 9, copy_w), copy_x, y, small_line, 9, "text")
            y += small_line + 1
        location = data["location"]
        if data["time"] is None:
            hint = "Time zone not set"
            hint_w = lu_ceil(SANS.width(hint, 10))
            loc_w = min(lu_ceil(SANS.width(location, 9)), copy_w - 5 - hint_w)
            self.text(SANS, ellipsize(SANS, location, 9, loc_w), copy_x, y + (13 - small_line) / 2, small_line, 9, "sub")
            self.text(SANS, hint, copy_x + loc_w + 5, y, 13, 10, "sub")
        else:
            time_w = lu_ceil(SANS.width(data["time"], 9))
            loc_w = min(lu_ceil(SANS.width(location, 9)), copy_w - 5 - time_w)
            self.text(SANS, ellipsize(SANS, location, 9, max(0, loc_w)), copy_x, y, small_line, 9, "sub")
            self.text(SANS, data["time"], copy_x + copy_w - time_w, y, small_line, 9, "teal")
            self.time_op = len(self.ops) - 1
        y += place_h + 1
        x = copy_x
        for value, pen, face in ((data["followers"], "teal", BOLD), ("followers", "text", SANS),
                                 (data["following"], "teal", BOLD), ("following", "text", SANS)):
            self.text(face, value, x, y, small_line, 9, pen)
            x += lu_ceil(face.width(value, 9)) + 8
        # Contribution tile
        tile = self.item(92, 151, data["open_years"])
        self.op(92, 151, _p_box, 10, 92, 300, 59, 6, tile, None)
        head_h = P_LINE
        if data["cells"] is None:
            content = head_h + 3 + 13
        else:
            content = head_h + 3 + 27 + 3 + 8
        y = 96 + (51 - content) / 2
        if data["total"] is None:
            self.text(BOLD, "Contributions", 19, y, P_LINE, 11, "text")
        else:
            total = data["total"]
            self.text(BLACK, total, 19, y, P_LINE, 11, "green")
            self.text(BOLD, " contributions", 19 + BLACK.width(total, 11), y, P_LINE, 11, "text")
        switch = str(data["year"]) + " \u00b7 Switch year"
        switch_w = lu_ceil(MONO_BOLD.width(switch, 9))
        self.text(MONO_BOLD, switch, 301 - switch_w, y + (P_LINE - 10) / 2, 10, 9, "purple")
        y += head_h + 3
        if data["cells"] is None:
            self.text(SANS, data["calendar_hint"], 19, y, 13, 10, "sub")
        else:
            cells = data["cells"]
            columns = len(cells) // 7
            self.op(y, y + 27, _p_heat, 19, y, columns, cells)
            y += 30
            self.text(MONO_BOLD, "JAN \u00b7 MAR \u00b7 MAY \u00b7 JUL \u00b7 SEP \u00b7 NOV", 19, y, 8, 8, "sub")
            legend_w = lu_ceil(MONO_BOLD.width("LESS", 8)) * 2 + 25 + 12
            lx = 301 - legend_w
            self.text(MONO_BOLD, "LESS", lx, y, 8, 8, "sub")
            lx += lu_ceil(MONO_BOLD.width("LESS", 8)) + 2
            for level in range(5):
                self.op(y, y + 8, _p_fill, lx, y + 1.5, 5, 5, 1, "heat" + str(level))
                lx += 7
            self.text(MONO_BOLD, "MORE", lx, y, 8, 8, "sub")
        self.y = 156
        self.prev = "grid"
        self.row(10, 156, 300, "Contribution activity", str(data["year"]) + " \u00b7 Recent public events", "pulse",
                 data["open_activity"], None, "teal", False, 28, 9)
        self.y = 184
        return self

    # -- profile share card
    def share(self, name, handle, avatar, modules):
        self.block("other")
        top = self.y
        height = max(175, 0)
        content_h = height - 18
        self.op(top, top + height, _p_box, 10, top, 300, height, 6, None, (0.0, 0.0, 0.18, 0.65))
        identity = []
        identity_h = 70
        # `.screen h2` (16px/1.12) comes later in the CSS and overrides `.share-identity h2`.
        # `.share-identity` is a grid with `justify-items: start`: each item
        # shrinks to fit its text.
        title_line = line(16, 1.12)
        title_lines = layout(BOLD, name, 16, fit(BOLD, name, 16, 126, -0.035), -0.035)
        identity_h += 5 + len(title_lines) * title_line
        handle_lines = layout(SANS, handle, 10, fit(SANS, handle, 10, 126)) if handle else []
        if handle:
            identity_h += 5 + len(handle_lines) * 13
        hint_lines = layout(SANS, "Scan to open on GitHub", 10, 126)
        identity_h += 5 + len(hint_lines) * 12.5
        y = top + 9 + (content_h - identity_h) / 2
        self.op(y, y + 70, _p_avatar, 19 + 28, y, 70, None, avatar)
        y += 75
        for runs in title_lines:
            identity.append((BOLD, runs, y, title_line, 16, "text", -0.035))
            y += title_line
        y += 5
        if handle:
            for runs in handle_lines:
                identity.append((SANS, runs, y, 13, 10, "sub", 0))
                y += 13
            y += 5
        for runs in hint_lines:
            identity.append((SANS, runs, y, 12.5, 10, "sub", 0))
            y += 12.5
        for face, runs, ty, lh, size, pen, spacing in identity:
            self.runs(face, runs, 19, ty, lh, size, pen, spacing)
        self.qr(top + 9, modules)
        self.y = top + height

    def qr(self, top, modules):
        """`.profile-qr`: the 148px code in the card's right column."""
        if modules is not None:
            count = len(modules)
            cell = 148 // (count + 8)
            offset = (148 - cell * (count + 8)) // 2 + cell * 4
            self.op(top, top + 148, _p_qr, 153, top, modules, cell, offset)
        else:
            self.text(SANS, "QR encoder missing. Run npm ci and reload.", 153, top, 13, 10, "sub")

    # -- Buy Me a Coffee card
    def coffee(self, title, pitch, modules):
        self.block("other")
        top = self.y
        # `.coffee-card { height: 100% }`: it fills the 191px body, which never scrolls.
        height = VIEW_H - 2 * self.padding
        self.op(top, top + height, _p_box, 10, top, 300, height, 6, None, (0.0, 0.0, 0.22, 0.65, "peach"))
        # `.share-identity` is a 148px grid level with the QR code, rows `minmax(0,1fr) auto auto`
        # with 5px gaps: the title and pitch sit at the bottom, and the logo's -5px bottom margin
        # centres it between the top of the code and the title.
        title_lines = layout(BOLD, title, 16, fit(BOLD, title, 16, 126, -0.035), -0.035)
        pitch_line = line(10, 1.3)
        pitch_lines = layout(SANS, pitch, 10, fit(SANS, pitch, 10, 126))
        free = 148 - len(title_lines) * H2_LINE - len(pitch_lines) * pitch_line - 10
        y = top + 9
        logo_y = y + (free - 35) / 2
        self.op(logo_y - 3, logo_y + 43, _p_coffee_logo, 19 + (126 - 40) / 2, logo_y)
        y += free + 5
        for runs in title_lines:
            self.runs(BOLD, runs, 19, y, H2_LINE, 16, "text", -0.035)
            y += H2_LINE
        y += 5
        for runs in pitch_lines:
            self.runs(SANS, runs, 19, y, pitch_line, 10, "text")
            y += pitch_line
        self.qr(top + 9, modules)
        self.y = top + height

    # -- connection panel
    def connection(self, title, message, error, started):
        self.block("other")
        top = self.y
        title_line = line(11, 1.2)
        text_line = line(9, 1.35)
        width = 195
        title_lines = layout(BOLD, title, 11, width)
        message_lines = layout(SANS, message, 9, width)
        copy_h = len(title_lines) * title_line + 5 + len(message_lines) * text_line + 5 + 1 + 3
        content = max(68, copy_h)
        height = max(94, content + 18)
        self.op(top, top + height, _p_box, 10, top, 300, height, 6, None, (0.0, 0.5, 0.15, 0.72))
        inner = height - 18
        vy = top + 9 + (inner - 68) / 2
        self.op(vy, vy + 68, _p_connection, 19, vy, error, started)
        y = top + 9 + (inner - copy_h) / 2
        for runs in title_lines:
            self.runs(BOLD, runs, 106, y, title_line, 11, "text")
            y += title_line
        y += 5
        for runs in message_lines:
            self.runs(SANS, runs, 106, y, text_line, 9, "sub")
            y += text_line
        y += 6
        self.op(y, y + 3, _p_progress, 106, y, width, error, started)
        self.animated = not error
        self.y = top + height


def _drop_ignored(value, tokens):
    """The line without its CRs and FFs (as text.layout lays it out), spans
    moved to match."""
    kept = [0]
    for ch in value:
        kept.append(kept[-1] + (ch != "\r" and ch != "\x0c"))
    spans = []
    for start, stop, pen in tokens:
        if kept[start] < kept[stop]:
            spans.append((kept[start], kept[stop], pen))
    return value.replace("\r", "").replace("\x0c", ""), spans


_KEYWORDS = ("def", "from", "import", "return", "if", "True", "False", "export", "function", "const")


# JavaScript's `\s`, and the line terminators its `.` doesn't match.
_JS_SPACE = "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_JS_EOL = "\n\r\u2028\u2029"


def _line_end(value, i):
    """Where `.*` from `i` stops."""
    n = len(value)
    while i < n and value[i] not in _JS_EOL:
        i += 1
    return i


def _word(ch):
    return "a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9" or ch == "_"


def _digit(ch):
    return "0" <= ch <= "9"


def tokenize(value, language):
    """Spans (start, end, pen) matching the simulator's highlighting regexes."""
    spans = []
    n = len(value)
    plain = 0

    def flush(upto):
        if upto > plain:
            spans.append((plain, upto, "text"))

    if language == "Diff":
        if n:
            pen = "sub" if value.startswith(("+++", "---")) else \
                "green" if value.startswith("+") else "red" if value.startswith("-") else \
                "purple" if value.startswith("@@") else "text"
            return [(0, n, pen)]
        return []

    i = 0
    if language == "Markdown":
        hashes = 0
        while hashes < n and hashes < 7 and value[hashes] == "#":
            hashes += 1
        if 1 <= hashes <= 6 and hashes < n and value[hashes] in _JS_SPACE and _line_end(value, hashes + 1) == n:
            return [(0, n, "purple")]
        while i < n:
            if value[i] == "`":
                close = value.find("`", i + 1)
                if close > i + 1:
                    flush(i)
                    spans.append((i, close + 1, "green"))
                    i = close + 1
                    plain = i
                    continue
            i += 1
        flush(n)
        return spans
    while i < n:
        ch = value[i]
        if ch == "#" or (ch == "/" and i + 1 < n and value[i + 1] == "/"):
            flush(i)
            end = _line_end(value, i)
            spans.append((i, end, "sub"))
            i = plain = end
            continue
        if ch in "'\"`":
            j = i + 1
            while j < n:
                if value[j] == "\\":
                    # `\\.` takes any character but a line terminator.
                    if j + 1 < n and value[j + 1] not in _JS_EOL:
                        j += 2
                        continue
                    j = n
                    break
                if value[j] == ch:
                    break
                j += 1
            if j < n:
                flush(i)
                spans.append((i, j + 1, "green"))
                i = j + 1
                plain = i
                continue
        boundary = i == 0 or not _word(value[i - 1])
        if boundary and _word(ch):
            j = i
            while j < n and _word(value[j]):
                j += 1
            word = value[i:j]
            if word in _KEYWORDS:
                flush(i)
                spans.append((i, j, "purple"))
                i = j
                plain = i
                continue
            k = i
            while k < n and _digit(value[k]):
                k += 1
            if k > i and (k == n or not _word(value[k])):
                flush(i)
                spans.append((i, k, "peach"))
                i = k
                plain = i
                continue
            i = j
            continue
        i += 1
    flush(n)
    return spans


# ---------------------------------------------------------------- frame

def paint_body(layout, scroll, selected, now):
    _selected[0] = selected
    _clock[0] = now
    screen.clip = rect(0, BODY_TOP, WIDTH, VIEW_H)  # noqa: F821
    screen.pen = PEN["base"]  # noqa: F821
    screen.rectangle(0, BODY_TOP, WIDTH, VIEW_H)  # noqa: F821
    oy = BODY_TOP - scroll
    for op in layout.ops:
        if op[1] + oy > BODY_TOP and op[0] + oy < BODY_BOTTOM:
            op[2](op, oy)
    screen.clip = rect(0, 0, WIDTH, 240)  # noqa: F821


def paint_header(location, online, bars, battery, clock):
    screen.pen = PEN["mantle"]  # noqa: F821
    screen.rectangle(0, 0, WIDTH, 24)  # noqa: F821
    screen.pen = PEN["surface"]  # noqa: F821
    screen.rectangle(0, 24, WIDTH, 1)  # noqa: F821
    icon("branch", 10, 6, 13, PEN["purple"])
    MONO_BOLD.draw(screen, "tuftgit", 27, 16, 11, PEN["purple"], -0.06)  # noqa: F821
    label = location.upper()
    width = lu_ceil(MONO_BOLD.width(label, 9, 0.12))
    MONO_BOLD.draw(screen, label, 10 + (300 - width) / 2, 15, 9, PEN["sub"], 0.12)  # noqa: F821
    time_w = lu_ceil(MONO_BOLD.width(clock, 9))
    level = "--%" if battery is None else str(battery) + "%"
    level_w = lu_ceil(MONO_BOLD.width(level, 9))
    time_x = 310 - time_w
    battery_x = time_x - 5 - (14 + 2 + level_w)
    wifi_x = battery_x - 5 - 11
    MONO_BOLD.draw(screen, clock, time_x, 15, 9, PEN["text"])  # noqa: F821
    MONO_BOLD.draw(screen, level, battery_x + 16, 15, 9, PEN["green"])  # noqa: F821
    bx = snap(battery_x)
    icon("battery", bx, 5, 14, PEN["green"])
    if battery:
        scale = 14 / 24
        fill_w = battery / 100 * 12 * scale
        screen.pen = PEN["green"]  # noqa: F821
        screen.shape(shape.rounded_rectangle(bx + 5 * scale, 5 + 9 * scale, fill_w, 6 * scale, 0.5 * scale))  # noqa: F821
    wx = snap(wifi_x)
    if online:
        dim = pen_alpha("sub", 0.5)
        dot = PEN["teal"]
        # The icon's arcs run outermost first; `bars` lights them from the dot outwards.
        arcs = [dim] * 3 if bars is None else [dot if bars >= 3 - index else dim for index in range(3)]
    else:
        arcs = [pen_alpha("sub", 0.25)] * 3
        dot = pen_alpha("sub", 0.5)
    icon("wifi", wx, 7, 11, None, arcs + [dot])


def paint_footer(a_label, c_label):
    screen.pen = PEN["mantle"]  # noqa: F821
    screen.rectangle(0, 217, WIDTH, 23)  # noqa: F821
    screen.pen = PEN["surface"]  # noqa: F821
    screen.rectangle(0, 216, WIDTH, 1)  # noqa: F821
    kbd_w = lu_ceil(MONO_BOLD.width("A", 9)) + 6
    x = 10
    for index, (key, label, face) in enumerate((("A", a_label, MONO_BOLD), ("B", "Back", MONO_BOLD),
                                                ("C", c_label, MONO_BOLD))):
        x0 = snap(x)
        fill(x0, 222, snap(x + kbd_w), 236, 3, PEN["purple"] if index == 0 else PEN["surface"])
        MONO_BOLD.draw(screen, key, x + 3, 231, 9, PEN["kbd"] if index == 0 else PEN["text"])  # noqa: F821
        face.draw(screen, label, x + kbd_w + 4, 231, 9, PEN["sub"])  # noqa: F821
        x += kbd_w + 4 + lu_ceil(face.width(label, 9)) + 12
    move_w = lu_ceil(MONO_BOLD.width("Move", 9))
    arrows = "\u2191 \u2193 "
    arrows_w = MONO_BOLD.width(arrows, 9)
    MONO_BOLD.draw(screen, arrows, 310 - move_w - arrows_w, 231, 9, PEN["sub"])  # noqa: F821
    MONO_BOLD.draw(screen, "Move", 310 - move_w, 231, 9, PEN["sub"])  # noqa: F821


__all__ = ["Layout", "paint_body", "paint_header", "paint_footer", "set_theme", "ELLIPSIS", "PEN", "lu", "snap"]
