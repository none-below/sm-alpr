#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Make a drone thumbnail for the AB 481 page: one canvas size, one apparent size.

  python3 scripts/ab481_thumbnail.py <cutout.png> <equipment id>

The input is a freely licensed photo with its background already removed (on a Mac:
Preview > Tools > Remove Background). Every drone is scaled to cover about the same area,
so a row of thumbnails reads as a count and no model looks bigger than another. Writes
docs/img/ab481/<id>.webp; credit the photo in assets/ab481/equipment/<id>.json.
"""

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img" / "ab481"
CANVAS = (160, 120)
BOX = (156, 112)     # the most a drone may span
AREA = 0.36          # share of the canvas its solid pixels should cover


def thumbnail(cutout: Image.Image) -> Image.Image:
    im = cutout.convert("RGBA")
    alpha = im.getchannel("A")
    box = alpha.point(lambda a: 255 if a > 40 else 0).getbbox()
    if not box or alpha.getextrema()[0] > 0:
        raise ValueError("the background isn't transparent; remove it first")
    im = im.crop(box)
    solid = sum(im.getchannel("A").histogram()[128:])
    want = (AREA * CANVAS[0] * CANVAS[1] / solid) ** 0.5
    scale = min(want, BOX[0] / im.width, BOX[1] / im.height)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    out = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    out.paste(im, ((CANVAS[0] - im.width) // 2, (CANVAS[1] - im.height) // 2))
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    src, eid = argv
    if not (ROOT / "assets" / "ab481" / "equipment" / f"{eid}.json").is_file():
        print(f"no equipment file for {eid}", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{eid}.webp"
    thumbnail(Image.open(src)).save(path, "WEBP", quality=88, method=6)
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
