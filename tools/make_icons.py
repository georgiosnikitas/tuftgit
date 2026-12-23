"""Convert the simulator's SVG icons (tuftgit.js) into tuftgit/icons.py.

Each icon becomes a list of primitives in its 24x24 viewBox:
  ("L", closed, (x0, y0, x1, y1, ...))   polyline (arcs flattened)
  ("C", cx, cy, r, filled)               circle
  ("R", x, y, w, h, rx, filled)          rounded rectangle
The battery fill rectangle (class battery-fill) is omitted; the app draws it.
"""
import math
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "simulator" / "tuftgit.js"
TARGET = ROOT / "tuftgit" / "icons.py"
TOKEN = re.compile(r"[MmLlHhVvAaZzCcSsQqTt]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")


def numbers(text):
    return [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)", text)]


def arc_points(x1, y1, rx, ry, phi, large, sweep, x2, y2):
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    phi = math.radians(phi)
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    coef = math.sqrt(max(0, num / den)) * (-1 if large == sweep else 1)
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    steps = max(2, int(math.ceil(abs(dt) / (math.pi / 16))))
    out = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        x = cp * rx * math.cos(t) - sp * ry * math.sin(t) + cx
        y = sp * rx * math.cos(t) + cp * ry * math.sin(t) + cy
        out.append((x, y))
    out[-1] = (x2, y2)
    return out


def parse_path(d):
    tokens = TOKEN.findall(d)
    i = 0
    paths = []
    current = None
    x = y = sx = sy = 0.0
    command = None

    def take(n):
        nonlocal i
        values = [float(v) for v in tokens[i:i + n]]
        i += n
        return values

    def flag():
        nonlocal i
        value = tokens[i]
        if len(value) > 1 and value[0] in "01" and value[1] != ".":
            tokens[i] = value[1:]
            return int(value[0])
        i += 1
        return int(float(value))

    while i < len(tokens):
        if re.match(r"[A-Za-z]", tokens[i]):
            command = tokens[i]
            i += 1
        relative = command.islower()
        c = command.upper()
        if c == "Z":
            if current:
                current["closed"] = True
            x, y = sx, sy
            current = None
            continue
        if c == "M":
            nx, ny = take(2)
            if relative:
                nx, ny = x + nx, y + ny
            x, y = sx, sy = nx, ny
            current = {"closed": False, "points": [(x, y)]}
            paths.append(current)
            command = "l" if relative else "L"
            continue
        if current is None:
            current = {"closed": False, "points": [(x, y)]}
            paths.append(current)
        if c == "L":
            nx, ny = take(2)
            if relative:
                nx, ny = x + nx, y + ny
            x, y = nx, ny
            current["points"].append((x, y))
        elif c == "H":
            (nx,) = take(1)
            x = x + nx if relative else nx
            current["points"].append((x, y))
        elif c == "V":
            (ny,) = take(1)
            y = y + ny if relative else ny
            current["points"].append((x, y))
        elif c == "A":
            rx, ry, phi = take(3)
            large = flag()
            sweep = flag()
            nx, ny = take(2)
            if relative:
                nx, ny = x + nx, y + ny
            current["points"].extend(arc_points(x, y, rx, ry, phi, large, sweep, nx, ny))
            x, y = nx, ny
        elif c == "C":
            x1, y1, x2, y2, nx, ny = take(6)
            if relative:
                x1, y1, x2, y2, nx, ny = x + x1, y + y1, x + x2, y + y2, x + nx, y + ny
            for step in range(1, 17):
                t = step / 16
                u = 1 - t
                current["points"].append((
                    u ** 3 * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * nx,
                    u ** 3 * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * ny))
            x, y = nx, ny
        else:
            raise ValueError(f"Unsupported path command {command} in {d}")
    return paths


def attrs(text):
    return dict(re.findall(r'([\w-]+)="([^"]*)"', text))


def convert(markup):
    out = []
    for tag, body in re.findall(r"<(\w+)([^>]*)/>", markup):
        a = attrs(body)
        filled = a.get("fill") == "currentColor"
        if a.get("class") == "battery-fill":
            continue
        if tag == "circle":
            out.append(("C", float(a["cx"]), float(a["cy"]), float(a["r"]), filled))
        elif tag == "rect":
            out.append(("R", float(a["x"]), float(a["y"]), float(a["width"]), float(a["height"]),
                        float(a.get("rx", 0)), filled))
        elif tag == "path":
            for path in parse_path(a["d"]):
                flat = tuple(round(v, 3) for point in path["points"] for v in point)
                out.append(("L", path["closed"], flat))
        else:
            raise ValueError(tag)
    return out


def main():
    source = SOURCE.read_text()
    block = re.search(r"const icons = \{(.*?)\n\};", source, re.S).group(1)
    icons = {name: convert(markup) for name, markup in re.findall(r"(\w+): '([^']*)'", block)}
    lines = ['"""Generated by tools/make_icons.py from simulator/tuftgit.js. Do not edit."""', "ICONS = {"]
    for name, parts in icons.items():
        lines.append(f"    {name!r}: {parts!r},")
    lines.append("}")
    TARGET.write_text("\n".join(lines) + "\n")
    print(f"{len(icons)} icons -> {TARGET}")


if __name__ == "__main__":
    sys.exit(main())
