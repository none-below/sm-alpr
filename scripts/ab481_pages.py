#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Save a picture of every document page the AB 481 records cite.

Many agencies' sites download a whole meeting packet (up to 180 MB) when a reader
clicks a link to one page of it. The report shows the saved page instead, next to a
link to the original.

  python3 scripts/ab481_pages.py               every agency
  python3 scripts/ab481_pages.py san-mateo-pd  one agency
  python3 scripts/ab481_pages.py --check       say what's missing; write nothing
  python3 scripts/ab481_pages.py example-pd --docs <folder> --no-fetch
                                               use copies saved there; download nothing

Documents come from the quote checker's cache (scripts/ab481_verify_quotes.py), so a
picture is only made from a file whose sha256 matches the record. Files are named for
that sha256: docs/img/ab481/pages/<first 12 digits>-p<page>.webp. A picture nothing
cites any more is deleted. Needs pdftoppm (poppler); tesseract, if there is one, turns
sideways pages upright.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab481_policy_text as policy_text  # noqa: E402
import ab481_store as store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "img" / "ab481" / "pages"
WIDTH = {"portrait": 1100, "landscape": 1900}  # landscape pages are mostly dense tables
QUALITY = 55
WORKERS = 4


def page_image(src: dict, page: int) -> str | None:
    """Where a source page's picture goes, relative to docs/. None if the source has no
    fixed PDF to take it from, or its record says not to show that page."""
    arch = src.get("archive") or {}
    sha = arch.get("sha256")
    return f"img/ab481/pages/{sha[:12]}-p{page}.webp" if sha and page not in arch.get("no_picture", []) else None


def cited_pages(rec: dict) -> set[tuple[str, int]]:
    """Every (source id, page) a record cites."""
    out = set()

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("source"), str) and isinstance(o.get("page"), int):
                out.add((o["source"], o["page"]))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(rec)
    return out


def wanted(rec: dict, key: str | None = None) -> dict[str, tuple[dict, int]]:
    """Picture path -> (source, page), for every cited page that can have one. key: the agency's, to
    count the pages its policy comparisons point to."""
    sources = {s["id"]: s for s in rec.get("sources", [])}
    compared = policy_text.comparisons(key, rec) if key else {}
    return {f: (sources[i], p) for i, p in sorted(cited_pages(rec) | cited_pages(compared)) if i in sources and (f := page_image(sources[i], p))}


def read(png: Path, psm: str) -> str:
    return subprocess.run(["tesseract", str(png), "-", "--psm", psm], capture_output=True, text=True).stdout


def upright(png: Path) -> int:
    """Degrees to turn a page clockwise so its text reads the right way up. Tesseract's
    own guess is wrong on some dense tables, so a turn has to make more words readable."""
    from PIL import Image
    if not shutil.which("tesseract") or not (guess := re.search(r"Rotate: ([1-9]\d*)", read(png, "0"))):
        return 0
    turned = png.with_name("turned.png")
    Image.open(png).rotate(-int(guess[1]), expand=True).save(turned)
    common = re.compile(r"\b(the|and|of|to|for|in|is|or|with|from)\b", re.I)
    words = [len(common.findall(read(p, "4"))) for p in (png, turned)]
    return int(guess[1]) if words[1] > words[0] else 0


def render(pdf: Path, page: int, dest: Path) -> None:
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        png = Path(td) / "page.png"
        subprocess.run(["pdftoppm", "-r", "200", "-f", str(page), "-l", str(page), "-singlefile", "-png",
                        str(pdf), str(png.with_suffix(""))], capture_output=True, check=True)
        im, turn = Image.open(png).convert("RGB"), upright(png)
    if turn:
        im = im.rotate(-turn, expand=True)
    width = WIDTH["landscape" if im.width > im.height else "portrait"]
    im.thumbnail((width, im.height), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "WEBP", quality=QUALITY, method=6)


def main() -> int:
    from ab481_verify_quotes import CACHE, Docs
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agencies", nargs="*")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force", action="store_true", help="redo pictures that already exist")
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--docs", type=Path, action="append", default=[], help="folder of saved copies, matched by sha256 (repeatable)")
    ap.add_argument("--no-fetch", action="store_true", help="don't download; use the cache and --docs only")
    a = ap.parse_args()
    records = store.load_with_findings()
    if unknown := [k for k in a.agencies if k not in records]:
        print(f"no agency folder for {', '.join(unknown)}", file=sys.stderr)
        return 2
    want = {f: v for k in a.agencies or records for f, v in wanted(records[k], k).items()}
    todo = {f: v for f, v in want.items() if a.force or not (DOCS / f).is_file()}
    if a.check:
        print("\n".join(f"missing {f}: {s['id']} p. {p}" for f, (s, p) in todo.items()) or f"all {len(want)} pages have a picture")
        return 1 if todo else 0
    docs, failed = Docs(a.cache, a.docs, fetch=not a.no_fetch, ocr=False), []
    found = {s["id"]: docs.locate(s) for s, _ in todo.values()}

    def one(item):
        f, (src, page) = item
        path, status = found[src["id"]]
        if status != "ok" or path.suffix.lower() != ".pdf":
            failed.append(f"{src['id']} p. {page}: {status if status != 'ok' else 'not a PDF'}")
            return
        render(path, page, DOCS / f)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo.items()))
    if not a.agencies:
        for p in OUT.glob("*.webp"):
            if str(p.relative_to(DOCS)) not in want:
                p.unlink()
    size = sum(p.stat().st_size for p in OUT.glob("*.webp")) if OUT.is_dir() else 0
    print(f"{len(want)} cited pages, {len(todo) - len(failed)} drawn now, {size / 1e6:.1f} MB in {OUT.relative_to(ROOT)}")
    for x in failed:
        print("no picture:", x, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
