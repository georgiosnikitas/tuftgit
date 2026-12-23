"""Pixel review of a device capture against the simulator reference.

    .cache/venv/bin/python compare.py <name> [ref-name] [--zoom N] [--box x0,y0,x1,y1] [--px x,y ...]

Reads out/ref-<ref-name>.png and out/dev-<name>.png (both 320x240), writes
out/cmp-<name>.png (reference | device | diff, zoomed) and prints the share of
pixels that differ by more than a small tolerance, overall and per region.
"""
import argparse
import pathlib

from PIL import Image, ImageChops

OUT = pathlib.Path(__file__).resolve().parent / "out"
REGIONS = {"header": (0, 0, 320, 25), "body": (0, 25, 320, 216), "footer": (0, 216, 320, 240)}


def load(path):
    return Image.open(path).convert("RGB").crop((0, 0, 320, 240))


def mismatch(a, b, box, tolerance):
    diff = ImageChops.difference(a.crop(box), b.crop(box))
    pixels = diff.get_flattened_data()
    bad = sum(1 for p in pixels if max(p) > tolerance)
    return bad, len(pixels)


def best_shift(ref, dev, box, reach=3):
    """Offset (dx, dy) of the device content relative to the reference in box,
    with the residual error in 1/10 grey levels per pixel."""
    target = ref.crop(box).convert("L")
    scores = []
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            moved = dev.crop((box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)).convert("L")
            diff = ImageChops.difference(target, moved).get_flattened_data()
            scores.append((sum(diff), dx, dy))
    score, dx, dy = min(scores)
    area = (box[2] - box[0]) * (box[3] - box[1])
    return dx, dy, round(10 * score / area)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("ref", nargs="?")
    parser.add_argument("--zoom", type=int, default=3)
    parser.add_argument("--box")
    parser.add_argument("--px", nargs="*", default=[])
    parser.add_argument("--dump", help="x0,y0,x1,y1: print grey levels of both captures")
    parser.add_argument("--align", nargs="*", default=[], help="[label=]x0,y0,x1,y1: best dev offset per box")
    parser.add_argument("--tolerance", type=int, default=24)
    args = parser.parse_args()
    ref = load(OUT / f"ref-{args.ref or args.name}.png")
    dev = load(OUT / f"dev-{args.name}.png")
    box = tuple(int(v) for v in args.box.split(",")) if args.box else (0, 0, 320, 240)
    for label, region in [("all", (0, 0, 320, 240))] + list(REGIONS.items()):
        bad, total = mismatch(ref, dev, region, args.tolerance)
        print(f"{label:7s} {100 * bad / total:6.2f}% ({bad}/{total})")
    for spec in args.px:
        x, y = (int(v) for v in spec.split(","))
        print(f"px {x},{y}: ref {ref.getpixel((x, y))} dev {dev.getpixel((x, y))}")
    if args.dump:
        x0, y0, x1, y1 = (int(v) for v in args.dump.split(","))
        for label, img in (("ref", ref), ("dev", dev)):
            print(label + "     " + " ".join(f"{x:3d}" for x in range(x0, x1)))
            for y in range(y0, y1):
                print(f"{y:3d}     " + " ".join(f"{sum(img.getpixel((x, y))) // 3:3d}" for x in range(x0, x1)))
    for spec in args.align:
        name, _, coords = spec.rpartition("=")
        x0, y0, x1, y1 = (int(v) for v in coords.split(","))
        print(f"align {name or coords}: dx,dy={best_shift(ref, dev, (x0, y0, x1, y1))}")
    diff = ImageChops.difference(ref, dev).point(lambda v: 255 if v > args.tolerance else v * 4)
    parts = [img.crop(box) for img in (ref, dev, diff)]
    w, h = parts[0].size
    sheet = Image.new("RGB", (w * 3 * args.zoom + 8, h * args.zoom), (255, 0, 255))
    for index, part in enumerate(parts):
        sheet.paste(part.resize((w * args.zoom, h * args.zoom), Image.NEAREST), (index * (w * args.zoom + 4), 0))
    sheet.save(OUT / f"cmp-{args.name}.png")


if __name__ == "__main__":
    main()
