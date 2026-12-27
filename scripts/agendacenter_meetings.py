#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
List and mirror one body's meetings from a CivicPlus Agenda Center.

Many cities on CivicPlus keep agendas and minutes at <city site>/AgendaCenter, one table of
rows for each body, a year at a time. This saves those tables, saves the documents of the
rows asked for, and writes the meeting list scripts/ab481_meetings.py takes with --list.

  python3 scripts/agendacenter_meetings.py list   --site https://www.sanbruno.ca.gov --category 17 \
      --years 2021-2026 --mirror DIR
  python3 scripts/agendacenter_meetings.py names  --mirror DIR
  python3 scripts/agendacenter_meetings.py fetch  --site https://www.sanbruno.ca.gov --mirror DIR \
      --from 2021-09-30 --skip "public comment"
  python3 scripts/agendacenter_meetings.py export --site https://www.sanbruno.ca.gov --mirror DIR --out LIST.json

--category is the number in the page's changeYear(year, category, ...) links. A row isn't always
a meeting: cities also file slides, letters and cancellation notices under the same body, so
`names` prints every title with its count. Leave those rows in the list, where their text is
searched too, and give ab481_meetings.py a --skip pattern that keeps them out of the count.
Files already saved are skipped. The wait between requests is what robots.txt asks of CivicPlus
sites (Crawl-delay: 10), and a refusal stops the run.

DIR/
  list/<year>.html             each year's table as served
  fetch_log.jsonl              one line per request: URL, time, status, bytes, sha256
  <id>_<date>/agenda.pdf       also minutes.pdf + .txt; .html when the city posted a web page
"""

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "public-records-research/1.0"
DELAY = 10
KINDS = ("agenda", "minutes")

ROW = re.compile(r'<tr\s+id="row', re.I)
ROW_ID = re.compile(r'id="_(\d{2})(\d{2})(\d{4})-(\d+)"')
FILE_LINK = re.compile(r'href="([^"]*/AgendaCenter/ViewFile/(Agenda|Minutes)/_\d{8}-\d+)"', re.I)
POSTED = re.compile(r"Posted\s+([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2}),\s+(\d{4})")


def words(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def parse_rows(page: str) -> list[dict]:
    """The rows of one year's table. The date is in the row's id, so a title without one is fine."""
    out = []
    for row in ROW.split(page)[1:]:
        row = row.split("</tr>")[0]
        m = ROW_ID.search(row)
        if not m:
            continue
        month, day, year, number = m.groups()
        title = re.search(r'<a\s+id="[^"]*"\s+name="[^"]*"[^>]*>(.*?)</a>', row, re.S)
        posted = POSTED.search(words(row))
        docs: dict[str, str] = {}
        for link, kind in FILE_LINK.findall(row):
            docs.setdefault(kind.lower(), html.unescape(link))
        out.append({"id": int(number), "date": f"{year}-{month}-{day}", "title": words(title[1]) if title else "",
                    "posted": datetime.strptime(" ".join(posted.groups()), "%b %d %Y").date().isoformat() if posted else None,
                    "documents": docs})
    return out


def front_table(page: str, category: int, year: int) -> bytes | None:
    """One body's rows from the Agenda Center's front page, if they are for the year asked."""
    panels = re.split(r'(?=id="category-panel-\d+")', page)
    panel = next((p for p in panels if p.startswith(f'id="category-panel-{category}"')), "")
    dates = {r["date"][:4] for r in parse_rows(panel)}
    return f"<div {panel}".encode() if dates == {str(year)} else None


def load(mirror: Path) -> list[dict]:
    rows = {r["id"]: r for p in sorted((mirror / "list").glob("*.html")) for r in parse_rows(p.read_text(errors="replace"))}
    return sorted(rows.values(), key=lambda r: (r["date"], r["id"]))


class Site:
    """Fetches one URL at a time, waiting between requests, and logs each."""

    def __init__(self, root: str, mirror: Path):
        self.root = root.rstrip("/")
        self.log = mirror / "fetch_log.jsonl"
        mirror.mkdir(parents=True, exist_ok=True)

    def get(self, path: str, form: dict | None = None) -> bytes | None:
        time.sleep(DELAY)
        url = urllib.parse.urljoin(self.root + "/", path)
        entry: dict = {"url": url, **({"form": form} if form else {}), "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        body = None
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode() if form else None,
                                         headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = resp.read()
                entry |= {"status": resp.status, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
        except urllib.error.HTTPError as e:
            entry |= {"status": e.code}
        except OSError as e:
            entry |= {"error": str(e)}
        with self.log.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        if entry.get("status") in (401, 403, 429):
            sys.exit(f"{url}: {entry['status']}. The site is refusing requests; stopping.")
        return body


def cmd_list(a: argparse.Namespace) -> None:
    site, pages = Site(a.site, a.mirror), a.mirror / "list"
    pages.mkdir(exist_ok=True)
    first, _, last = a.years.partition("-")
    for year in range(int(first), int(last or first) + 1):
        body = site.get("AgendaCenter/UpdateCategoryList", {"year": year, "catID": a.category})
        # A site can answer 400 for the year its front page already shows.
        if body is None and (front := site.get("AgendaCenter")):
            body = front_table(front.decode(errors="replace"), a.category, year)
        if body is None:
            sys.exit(f"{year}: no answer; run it again")
        (pages / f"{year}.html").write_bytes(body)
        print(f"{year}: {len(parse_rows(body.decode(errors='replace')))} rows")


def cmd_names(a: argparse.Namespace) -> None:
    for title, n in sorted(Counter(re.sub(r"\d[\d/.:-]*", "#", r["title"]) for r in load(a.mirror)).items()):
        print(f"{n:5}  {title}")


def cmd_fetch(a: argparse.Namespace) -> None:
    skip = re.compile(a.skip, re.I) if a.skip else None
    todo = []
    for r in load(a.mirror):
        if not a.frm <= r["date"] <= a.to or (skip and skip.search(r["title"])):
            continue
        folder = a.mirror / f"{r['id']}_{r['date']}"
        todo += [(folder / kind, r["documents"][kind]) for kind in KINDS
                 if kind in r["documents"] and not any((folder / f"{kind}{x}").exists() for x in (".pdf", ".html"))]
    print(f"{len(todo)} documents to fetch", flush=True)
    site = Site(a.site, a.mirror)
    for n, (dest, link) in enumerate(todo, 1):
        body = site.get(link)
        if not body:
            print(f"{n}/{len(todo)} {link}: nothing", flush=True)
            continue
        dest.parent.mkdir(exist_ok=True)
        pdf = body.startswith(b"%PDF")
        saved = dest.with_suffix(".pdf" if pdf else ".html")
        saved.write_bytes(body)
        if pdf:
            subprocess.run(["pdftotext", "-layout", str(saved), str(dest.with_suffix(".txt"))], check=False, capture_output=True)
        print(f"{n}/{len(todo)} {link}: {len(body):,} bytes", flush=True)


def cmd_export(a: argparse.Namespace) -> None:
    """The meeting list ab481_meetings.py --list reads: every row, and the tables they came from."""
    listed_from = []
    for p in sorted((a.mirror / "list").glob("*.html")):
        raw = p.read_bytes()
        listed_from.append({"url": f"{a.site.rstrip('/')}/AgendaCenter", "year": p.stem, "sha256": hashlib.sha256(raw).hexdigest(),
                            "rows": len(parse_rows(raw.decode(errors="replace")))})
    meetings = [{"id": r["id"], "committee": None, "date": r["date"], "time": "", "title": r["title"], "posted": r["posted"],
                 "meeting_type_id": None, "documents": r["documents"]} for r in load(a.mirror)]
    a.out.write_text(json.dumps({"listed_from": listed_from, "meetings": meetings}, indent=1) + "\n")
    print(f"{a.out}: {len(meetings)} rows")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("list", cmd_list), ("names", cmd_names), ("fetch", cmd_fetch), ("export", cmd_export)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--mirror", required=True, type=Path)
        if name != "names":
            p.add_argument("--site", required=True, help="the city's site, e.g. https://www.sanbruno.ca.gov")
    ls, fetch, export = (sub.choices[x] for x in ("list", "fetch", "export"))
    ls.add_argument("--category", required=True, type=int, help="the body's number in the page's changeYear links")
    ls.add_argument("--years", required=True, help="e.g. 2021-2026")
    fetch.add_argument("--from", dest="frm", default="0000")
    fetch.add_argument("--to", default="9999")
    fetch.add_argument("--skip", default="", help="pattern for titles to leave out")
    export.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
