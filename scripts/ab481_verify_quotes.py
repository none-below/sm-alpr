#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 quote check: confirm that every `quote` in an agency's record, and every
equipment line's `as_written`, is in the document it cites, on the page it cites.
The findings compare those lines, so a misread model name would carry through.

  uv run python scripts/ab481_verify_quotes.py                 # every agency
  uv run python scripts/ab481_verify_quotes.py san-mateo-pd    # one or more, by key
  uv run python scripts/ab481_verify_quotes.py --docs ~/pdfs   # use local copies first

ab481_store.py checks that a cite names a real source. This checks the text.
For each source a quote cites, it finds one fixed copy of the document:
  1. `dataset`, a file in this repo;
  2. a file whose sha256 is the source's `archive.sha256`: from the cache, from
     a --docs directory, or downloaded from `url` (the bytes must hash to the
     recorded sha256, or the source is reported as changed);
  3. with no sha256, a Wayback capture (`archive.wayback`, or a `url` that is
     one), fetched in its original bytes (the `id_` form). Captures don't change.
A source with only a live URL has no fixed copy and is listed (no_copy), not
checked; so is one with no copy at hand under --no-fetch.

Each quote is then looked for on the cited page (the whole document when the
page is a section name or absent), most exact first:
  exact   the quote's text, ignoring case, spacing and typographic quotes/dashes
  table   the quote's words in order, with other words between them: a table
          cell whose lines pdftotext interleaves with the next columns
  ocr     tesseract on the page image, only when the text layer lacks most of
          the quote's words (a scan, a table printed as an image). A misread
          letter passes; every number must match. With no page cited, documents
          up to OCR_MAX_PAGES long are read whole. A page printed sideways is
          turned. Needs pdftoppm and tesseract;
          --no-ocr to skip.
A quote found only on another page is reported with that page.

Exit status 1 if any quote is missing, on the wrong page, or its source's bytes
no longer match the recorded sha256. Downloads are cached by sha256 under
--cache (default ~/.cache/sm-alpr/ab481-docs), outside the repo.
"""

import argparse
import difflib
import gzip
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

import ab481_store as store

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path.home() / ".cache" / "sm-alpr" / "ab481-docs"
USER_AGENT = "sm-alpr ab481_verify_quotes (public-records research; github.com/none-below/sm-alpr)"

TABLE_GAP = 40  # most other-column words allowed between two quote words
OCR_RATIO = 0.9  # share of the quote's characters OCR text must match
OCR_MAX_PAGES = 20  # with no page cited, OCR documents up to this long
WORKERS = 4  # documents read at once
FAIL = {"missing", "wrong_page", "changed"}

_TRANS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2033": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u00ad": "",
})


def norm(s: str) -> str:
    """Lower case, NFKC (splits ligatures), typographic quotes and dashes made
    plain, line-end hyphens joined, runs of space made one."""
    s = unicodedata.normalize("NFKC", s).translate(_TRANS)
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def words(s: str) -> list[str]:
    return re.findall(r"[\w$%.,'/&-]+", norm(s))


def _bare(w: str) -> str:
    return w.strip(".,;:'\"()")


def table_match(quote: str, text: str, gap: int = TABLE_GAP) -> bool:
    """The quote's words appear in order in `text`, at most `gap` words apart."""
    q = [_bare(w) for w in words(quote) if _bare(w)]
    t = [_bare(w) for w in words(text)]
    if not q:
        return False
    for start, w in enumerate(t):
        if w != q[0]:
            continue
        i, last = 1, start
        for j in range(start + 1, min(len(t), start + 1 + gap * len(q))):
            if i == len(q):
                break
            if j - last > gap + 1:
                break
            if t[j] == q[i]:
                i, last = i + 1, j
        if i == len(q):
            return True
    return False


def fuzzy_match(quote: str, text: str, ratio: float = OCR_RATIO) -> bool:
    """OCR text holds the quote with a few misread characters."""
    q, t = norm(quote), norm(text)
    if not q:
        return False
    if q in t:
        return True
    # a misread letter is OCR; a different number is a different fact
    if any(n not in t for n in re.findall(r"\d[\d,.]*\d|\d", q)):
        return False
    sm = difflib.SequenceMatcher(None, t, q, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    # best run of blocks whose span in `t` stays close to the quote's length
    best = 0
    for i in range(len(blocks)):
        got = 0
        for b in blocks[i:]:
            if b.a + b.size - blocks[i].a > len(q) * 1.3:
                break
            got += b.size
        best = max(best, got)
    return best >= ratio * len(q)


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "td", "th"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def html_text(raw: bytes) -> str:
    p = _Text()
    p.feed(raw.decode("utf-8", "replace"))
    return html.unescape("".join(p.out))


def vtt_text(raw: bytes) -> str:
    """A video's captions as running text, without the cue times that split its sentences."""
    lines = raw.decode("utf-8", "replace").splitlines()
    return " ".join(ln for ln in lines[1:] if ln.strip() and "-->" not in ln)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wayback_raw(url: str) -> str | None:
    """A Wayback capture URL in its original-bytes form, or None."""
    m = re.match(r"https?://web\.archive\.org/web/(\d{14})(?:[a-z_]+)?/(.+)", url)
    return f"https://web.archive.org/web/{m.group(1)}id_/{m.group(2)}" if m else None


def download(url: str, dest: Path) -> None:
    """curl when there is one (it uses the system's certificates; some Python
    builds have none), else urllib."""
    if shutil.which("curl"):
        subprocess.run(["curl", "-sSfL", "--retry", "4", "--retry-delay", "15", "--max-time", "300", "-A", USER_AGENT, "-o", str(dest), url],
                       check=True, capture_output=True, text=True)
        return
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as resp, open(dest, "wb") as f:
        shutil.copyfileobj(resp, f)


def read_bytes(path: Path) -> bytes:
    """A file's bytes, gunzipped if gzip (Wayback's id_ form replays the
    original Content-Encoding)."""
    raw = path.read_bytes()
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


class Docs:
    """Finds one fixed copy of each source, and its text per page."""

    def __init__(self, cache: Path, docs_dirs: list[Path], fetch: bool, ocr: bool):
        self.cache, self.docs_dirs, self.fetch = cache, docs_dirs, fetch
        self.ocr = ocr and bool(shutil.which("pdftoppm") and shutil.which("tesseract"))
        self._by_sha: dict[str, Path] | None = None
        self._text: dict[tuple, str] = {}

    def _index(self) -> dict[str, Path]:
        if self._by_sha is None:
            self._by_sha = {}
            for d in self.docs_dirs:
                for p in d.rglob("*"):
                    if p.is_file() and p.suffix.lower() in (".pdf", ".html", ".htm", ".json", ".txt", ".vtt"):
                        self._by_sha.setdefault(sha256(p), p)
        return self._by_sha

    def locate(self, src: dict) -> tuple[Path | None, str]:
        """(path, status): status is ok, changed, no_copy or error: ..."""
        arch = src.get("archive") or {}
        want = arch.get("sha256")
        if src.get("dataset"):
            p = ROOT / src["dataset"]
            if not p.is_file():
                return None, f"error: dataset {src['dataset']} is not a file"
            if want and sha256(p) != want:
                return p, "changed"
            return p, "ok"
        if want:
            for p in self.cache.glob(want + ".*"):
                return p, "ok"
            if want in self._index():
                return self._index()[want], "ok"
            if not (self.fetch and src.get("url")):
                return None, "no_copy"
            # A Wayback link shows the page with a banner added; the hash is of the original bytes.
            return self._get(wayback_raw(src["url"]) or src["url"], want)
        cap = arch.get("wayback") or src.get("url") or ""
        raw = wayback_raw(cap)
        if not raw:
            return None, "no_copy"
        key = hashlib.sha256(raw.encode()).hexdigest()
        for p in self.cache.glob("wb-" + key + ".*"):
            return p, "ok"
        if not self.fetch:
            return None, "no_copy"
        return self._get(raw, None, name="wb-" + key)

    def _get(self, url: str, want: str | None, name: str | None = None) -> tuple[Path | None, str]:
        self.cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as tmp:
            tmp_path = Path(tmp.name)
        print(f"fetching {url}", file=sys.stderr, flush=True)
        try:
            download(url, tmp_path)
        except subprocess.CalledProcessError as e:
            tmp_path.unlink(missing_ok=True)
            return None, f"error: {url}: {e.stderr.strip() or e}"
        except OSError as e:  # urllib network errors
            tmp_path.unlink(missing_ok=True)
            return None, f"error: {url}: {e}"
        got = sha256(tmp_path)
        ext = ".pdf" if read_bytes(tmp_path)[:5] == b"%PDF-" else ".html"
        if want and got != want:
            dest = self.cache / f"changed-{got}{ext}"
            tmp_path.replace(dest)
            return dest, "changed"
        dest = self.cache / f"{name or got}{ext}"
        tmp_path.replace(dest)
        return dest, "ok"

    def _pdf_pages(self, path: Path, mode: str) -> list[str]:
        """Every page's text, from one pdftotext run (pages end in form feeds)."""
        key = (path, mode)
        if key not in self._text:
            args = ["pdftotext"] + (["-layout"] if mode == "layout" else []) + [str(path), "-"]
            out = subprocess.run(args, capture_output=True, text=True).stdout
            self._text[key] = out.split("\f")[:-1] if out.endswith("\f") else out.split("\f")
        return self._text[key]

    def page_count(self, path: Path) -> int:
        return len(self._pdf_pages(path, "raw"))

    def text(self, path: Path, page: int | None, mode: str) -> str:
        """mode: raw or layout (pdftotext), ocr or turned (tesseract on the page image,
        as printed or set upright first)."""
        if path.suffix.lower() != ".pdf":
            raw = read_bytes(path)
            if raw.startswith(b"WEBVTT"):
                return vtt_text(raw)
            return html_text(raw) if path.suffix.lower() in (".html", ".htm") else raw.decode("utf-8", "replace")
        if mode in ("ocr", "turned"):
            key = (path, page, mode)
            if key not in self._text:
                self._text[key] = self._ocr(path, page, mode == "turned") if page else ""
            return self._text[key]
        pages = self._pdf_pages(path, mode)
        if page is None:
            return "\n".join(pages)
        return pages[page - 1] if 1 <= page <= len(pages) else ""

    def _ocr(self, path: Path, page: int, turn: bool) -> str:
        with tempfile.TemporaryDirectory() as td:
            stem = Path(td) / "page"
            subprocess.run(["pdftoppm", "-r", "300", "-gray", "-png", "-f", str(page), "-l", str(page),
                            "-singlefile", str(path), str(stem)], capture_output=True)
            img = stem.with_suffix(".png")
            if not img.exists():
                return ""
            # 4 keeps a table's rows together; 1 first works out which way up the page is.
            return subprocess.run(["tesseract", str(img), "-", "--psm", "1" if turn else "4"],
                                  capture_output=True, text=True).stdout


def find(docs: Docs, path: Path, page: int | None, quote: str, ocr: bool = True) -> str | None:
    """How the quote matched on this page (exact, table, ocr), or None."""
    q = norm(quote)
    for mode in ("raw", "layout"):
        if q in norm(docs.text(path, page, mode)):
            return "exact"
    if path.suffix.lower() == ".pdf" and table_match(quote, docs.text(path, page, "layout")):
        return "table"
    if path.suffix.lower() != ".pdf" or not (ocr and docs.ocr):
        return None
    # OCR only text the text layer lacks (a scan, a table printed as an image).
    # If the text layer has most of the quote's words, the miss is in the quote.
    qw = {_bare(w) for w in words(quote)} - {""}
    have = {_bare(w) for w in words(docs.text(path, page, "raw"))}
    if qw and len(qw & have) >= 0.5 * len(qw):
        return None
    # OCR the cited page; with no page, every page of a short document
    pages = [page] if page else (range(1, docs.page_count(path) + 1) if docs.page_count(path) <= OCR_MAX_PAGES else [])
    for mode in ("ocr", "turned"):
        if any(fuzzy_match(quote, t) or table_match(quote, t) for t in (docs.text(path, p, mode) for p in pages)):
            return "ocr"
    return None


def cites(rec: dict):
    """(where, cite) for every object with a source and a string quote, and for every
    equipment line matched to a model, whose words are its as_written."""
    def walk(o, where):
        if isinstance(o, dict):
            if isinstance(o.get("source"), str) and isinstance(o.get("quote"), str):
                yield where, o
            elif isinstance(o.get("source"), str) and "as_written" in o and (o.get("type") or o.get("could_be")):
                yield where, {"source": o["source"], "page": o.get("page"), "quote": o["as_written"]}
            for v in o.values():
                yield from walk(v, where)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v, where)

    for sec, items in rec.items():
        if sec in ("sources", "agency") or not isinstance(items, list):
            continue
        for i, x in enumerate(items):
            label = (x.get("id") or x.get("element") or "") if isinstance(x, dict) else ""
            yield from walk(x, f"{sec}[{i}] {label}".strip())


def check_record(key: str, rec: dict, docs: Docs) -> list[dict]:
    sources = {s["id"]: s for s in rec.get("sources", [])}
    located: dict[str, tuple[Path | None, str]] = {}
    rows = []
    by_file: dict[Path, list[dict]] = {}
    for where, c in cites(rec):
        sid = c["source"]
        row = {"agency": key, "where": where, "source": sid, "page": c.get("page"), "quote": c["quote"]}
        rows.append(row)
        if sid not in sources:
            row["status"] = "error: unknown source"
            continue
        if sid not in located:
            located[sid] = docs.locate(sources[sid])
        doc, row["status"] = located[sid]
        if doc:
            by_file.setdefault(doc, []).append(row)
    # One document per worker, so no page is read twice.
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(lambda t: [check_row(docs, t[0], r) for r in t[1]], by_file.items()))
    return rows


def check_row(docs: Docs, doc: Path, row: dict) -> None:
    """Set the row's status from the document, given how it was located (ok or changed)."""
    changed = row["status"] == "changed"
    page, quote = row["page"], row["quote"]
    pg = page if isinstance(page, int) else None
    if how := find(docs, doc, pg, quote):
        row["status"] = "changed" if changed else how
        return
    if pg and doc.suffix.lower() == ".pdf":
        hits = [p for p in range(1, docs.page_count(doc) + 1) if p != pg and find(docs, doc, p, quote, ocr=False)]
        if hits:
            row["status"], row["found_on"] = "wrong_page", hits
            return
    row["status"] = "changed" if changed else "missing"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agencies", nargs="*", help="agency keys, e.g. san-mateo-pd (default: all)")
    ap.add_argument("--cache", type=Path, default=CACHE)
    ap.add_argument("--docs", type=Path, action="append", default=[],
                    help="a directory of local copies, matched by sha256 (repeatable)")
    ap.add_argument("--no-fetch", action="store_true", help="don't download; use the cache and --docs only")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--json", action="store_true", help="print every row as JSON")
    ap.add_argument("-v", "--verbose", action="store_true", help="print passing quotes too")
    a = ap.parse_args()

    if not shutil.which("pdftotext"):
        print("needs pdftotext (poppler)", file=sys.stderr)
        return 2
    docs = Docs(a.cache, a.docs, not a.no_fetch, not a.no_ocr)
    records = store.load_agencies()
    unknown = [k for k in a.agencies if k not in records]
    if unknown:
        print(f"no agency folder for {', '.join(unknown)}", file=sys.stderr)
        return 2
    rows = [r for k in a.agencies or records for r in check_record(k, records[k], docs)]

    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        # one line per distinct (source, page, quote), however many cites repeat it
        groups: dict[tuple, list[dict]] = {}
        for r in rows:
            groups.setdefault((r["agency"], r["source"], str(r["page"]), r["quote"]), []).append(r)
        for (_, sid, page, quote), rs in groups.items():
            st = rs[0]["status"]
            if st in ("exact", "table", "ocr") and not a.verbose:
                continue
            extra = f" (found on p. {', '.join(map(str, rs[0]['found_on']))})" if "found_on" in rs[0] else ""
            where = rs[0]["where"] + (f" and {len(rs) - 1} more" if len(rs) > 1 else "")
            print(f"{st.split(':')[0]:10} {sid} p. {page if page != 'None' else '-'}{extra} | {where} | {quote[:80]}")
            if st.startswith("error:"):
                print(f"{'':10} {st[7:]}")
    counts: dict[str, int] = {}
    for r in rows:
        k = r["status"].split(":")[0]
        counts[k] = counts.get(k, 0) + 1
    print(f"{len(rows)} quotes: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())),
          file=sys.stderr)
    if not docs.ocr and not a.no_ocr:
        print("(OCR skipped: pdftoppm or tesseract not found)", file=sys.stderr)
    return 1 if any(r["status"] in FAIL or r["status"].startswith("error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
