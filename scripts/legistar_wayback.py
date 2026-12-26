#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Meeting list and texts for a Legistar portal that refuses scripts, read from
the Internet Archive's existing captures. Nothing here contacts Legistar.

  uv run python scripts/legistar_wayback.py --client sanmateocounty \
      --body-file BOARD_OF_SUPERVISORS --from 2021-09-30 --to 2026-12-08 \
      --mirror <folder outside the repo>

then search what it found:

  uv run python scripts/ab481_meetings.py --list <folder>/list.json --mirror <folder> \
      --body "Board of Supervisors" --portal san-mateo-county --from ... --to ...

What it does:
  1. Asks the Archive's index for every capture under <client>.legistar.com and
     <client>.legistar1.com, and keeps both listings in <mirror>/cdx/ (--reuse-cdx
     reads them back instead of asking again).
  2. Builds the meeting list. Legistar names its files
     <number>_A_<BODY>_<yy-mm-dd>_Agenda.pdf (M for minutes), so a file name gives
     the meeting's number, date and body. Meeting pages (MeetingDetail.aspx?LEGID=<number>)
     add meetings whose agenda was never captured; those get their date from the page.
  3. Downloads the last capture of each agenda, meeting page and minutes in their
     original bytes, one at a time with a pause, into <mirror>/<number>_<date>/
     (agenda.pdf, meeting.html, minutes.pdf). Files already there are kept, so a
     stopped run picks up where it left off. After a refused connection it waits
     five minutes; after several in a row it stops.
  4. Matches minutes the Archive holds under an id no meeting page gave (the page was
     captured before the minutes went up) by the body and date printed on them.
  5. Writes <mirror>/list.json: each meeting, the capture and sha256 of each
     document, and the items the meeting page lists with their action and result.

For a file the Archive lacks, ask it to save the file's own URL, then add a line for the
new capture to <mirror>/cdx/added.txt (timestamp, URL, type, 200) and run again.

The list holds the meetings the Archive saw, which may not be all of them. Many of
these bodies also post video on Granicus, whose index page isn't blocked and lists
every meeting. Save it (https://<client>.granicus.com/ViewPublisher.php?view_id=1) and
pass it as --also-listed, with its address as --also-listed-url: a meeting on a date the
Archive has nothing for is added with no documents, so the search counts it as missing
instead of not knowing about it. The meeting page's action and result columns help find
a vote, but they are not minutes, and the search doesn't count them as minutes.

A capture of exactly 1 MiB (or 5 MiB) is one the Archive cut off; those are marked
`truncated`.
"""

import argparse
import gzip
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "sm-alpr legistar_wayback (public-records research; github.com/none-below/sm-alpr)"
CDX = "https://web.archive.org/cdx/search/cdx"
PAUSE = 5            # seconds between downloads
REFUSED_WAIT = 300   # after a refused connection or a 429
GIVE_UP = 4          # failures in a row
MEETING_FILE = re.compile(r"/meetings/\d+/\d+/(\d+)_([AM])_(.+?)_(\d\d)-(\d\d)-(\d\d)_\w+\.pdf", re.I)
MEETING_PAGE = re.compile(r"MeetingDetail\.aspx\?LEGID=(\d+)&", re.I)
MINUTES_VIEW = re.compile(r"View\.ashx\?M=M&ID=(\d+)&", re.I)
CUT_OFF = {1024 * 1024, 5 * 1024 * 1024}


def captures(lines) -> list[tuple[str, str]]:
    """(timestamp, original url) for each 200 capture in a CDX listing."""
    out = []
    for line in lines:
        p = line.split()
        if len(p) >= 4 and p[0].isdigit() and p[3] == "200":
            out.append((p[0], p[1]))
    return out


def index(caps: list[tuple[str, str]], body_file: str) -> dict:
    """Last capture of each agenda, minutes file, meeting page and minutes view.
    `files` is keyed by (number, A|M) and carries the date; the rest by id."""
    files, pages, minutes = {}, {}, {}
    for ts, url in caps:
        if m := MEETING_FILE.search(url):
            if m[3].upper() != body_file.upper():
                continue
            key, date = (int(m[1]), m[2].upper()), f"20{m[4]}-{m[5]}-{m[6]}"
            if key not in files or ts > files[key][0]:
                files[key] = (ts, url, date)
        elif m := MEETING_PAGE.search(url):
            if int(m[1]) not in pages or ts > pages[int(m[1])][0]:
                pages[int(m[1])] = (ts, url)
        elif m := MINUTES_VIEW.search(url):
            if m[1] not in minutes or ts > minutes[m[1]][0]:
                minutes[m[1]] = (ts, url)
    return {"files": files, "pages": pages, "minutes": minutes}


def parse_granicus(page: str, body: str) -> dict[str, dict]:
    """{date: {title, clip}} for each of the body's meetings on a Granicus index page.
    A title that prints its own date ("... on 2022-04-19 9:00 AM") wins over the row's
    date, which is when the video went up."""
    out = {}
    for row in re.findall(r'<tr[^>]*class="[^"]*listingRow[^"]*"[^>]*>(.*?)</tr>', page, re.S):
        name = re.search(r'headers="Name"[^>]*>(.*?)</td>', row, re.S)
        title = re.sub(r"^Event, ", "", _text(name[1])) if name else ""
        if body.lower() not in title.lower():
            continue
        clip = re.search(r"clip_id=(\d+)", row)
        if m := re.search(r"\bon (\d{4}-\d\d-\d\d)\b", title):
            date = m[1]
        elif m := re.search(r"\b([A-Z][a-z]{2}) (\d{1,2}), (\d{4})\b", _text(row)):
            date = datetime.strptime(" ".join(m.groups()), "%b %d %Y").strftime("%Y-%m-%d")
        else:
            continue
        out.setdefault(date, {"title": title, "clip": clip[1] if clip else None})
    return out


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_meeting_page(page: str) -> dict:
    """Body, date, items and minutes id from a MeetingDetail page."""
    def label(name):
        m = re.search(rf'id="ctl00_ContentPlaceHolder1_{name}"[^>]*>(.*?)</(?:span|a)>', page, re.S)
        return _text(m[1]) if m else None

    date = None
    if m := re.match(r"(\d+)/(\d+)/(\d{4})", label("lblDate") or ""):
        date = f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}"
    # The outer header row nests a table, so match each <th> that opens a column.
    heads = [_text(h) for h in re.findall(r'<th[^>]*class="rgHeader"[^>]*>((?:(?!<th).)*?)</th>', page, re.S)]
    items = []
    for row in re.findall(r'<tr class="rg(?:Alt)?Row"[^>]*>(.*?)</tr>', page, re.S):
        cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        cell = dict(zip(heads, cells))
        link = re.search(r'href="(LegislationDetail\.aspx[^"]+)"', row)
        items.append({
            "file": cell.get("File #") or None, "item": (cell.get("Agenda #") or "").rstrip(".") or None,
            "title": cell.get("Title") or None, "action": cell.get("Action") or None, "result": cell.get("Result") or None,
            "page": html.unescape(link[1]) if link else None,
        })
    minutes = MINUTES_VIEW.search(html.unescape(page))
    return {"body": label("hypName"), "date": date, "items": items, "minutes_id": minutes[1] if minutes else None}


def minutes_date(text: str, body: str) -> str | None:
    """Meeting date printed on the first page of the body's minutes; None for anything else."""
    top = text[:4000]
    if body.lower() not in top.lower() or not re.search(r"^\s*(?:\w+ )?MINUTES\b", top, re.M):
        return None
    m = re.search(r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,\s+([A-Z][a-z]+ \d{1,2}, \d{4})", top)
    return datetime.strptime(m[1], "%B %d, %Y").strftime("%Y-%m-%d") if m else None


class Archive:
    """One request at a time to web.archive.org, with a pause after each."""

    def __init__(self, pause=PAUSE, sleep=time.sleep, opener=urllib.request.urlopen):
        self.pause, self.sleep, self.open, self.failed = pause, sleep, opener, 0

    def get(self, url: str) -> bytes | None:
        """The bytes, or None if the Archive has nothing there. Exits after GIVE_UP failures in a row."""
        while True:
            try:
                with self.open(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=90) as r:
                    data = r.read()
                self.failed = 0
                self.sleep(self.pause)
                return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    self.sleep(self.pause)
                    return None
                why, wait = f"HTTP {e.code}", REFUSED_WAIT if e.code == 429 else 30
            except (urllib.error.URLError, OSError) as e:
                why, wait = str(e), REFUSED_WAIT if "refused" in str(e).lower() else 30
            self.failed += 1
            print(f"  {why}: {url[:120]}", file=sys.stderr)
            if self.failed >= GIVE_UP:
                sys.exit(f"stopping: {self.failed} failures in a row. Run again later; files already saved are kept.")
            self.sleep(wait)

    def save(self, cap: tuple, path: Path) -> dict | None:
        """Save a capture's original bytes to path (kept if already there) and describe it."""
        ts, url = cap[:2]
        if not path.exists():
            data = self.get(f"https://web.archive.org/web/{ts}id_/{url}")
            if data is None:
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return describe(cap, path)


def describe(cap: tuple, path: Path) -> dict:
    data = path.read_bytes()
    out = {"url": cap[1], "wayback": f"https://web.archive.org/web/{cap[0]}/{cap[1]}", "captured": cap[0],
           "sha256": hashlib.sha256(data).hexdigest()}
    if len(data) in CUT_OFF:
        out["truncated"] = True
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", required=True, help="Legistar client name, e.g. sanmateocounty")
    ap.add_argument("--body-file", required=True, help="the body as Legistar's file names spell it, e.g. BOARD_OF_SUPERVISORS")
    ap.add_argument("--from", dest="frm", required=True)
    ap.add_argument("--to", required=True)
    ap.add_argument("--mirror", required=True, type=Path)
    ap.add_argument("--also-listed", type=Path, help="a saved Granicus index page of the same body's meetings")
    ap.add_argument("--also-listed-url", help="the address that page was saved from, for the record")
    ap.add_argument("--reuse-cdx", action="store_true", help="read <mirror>/cdx/ instead of asking the Archive's index again")
    a = ap.parse_args()
    archive = Archive()

    caps = []
    (a.mirror / "cdx").mkdir(parents=True, exist_ok=True)
    listed_from = []
    for host in (f"{a.client}.legistar1.com", f"{a.client}.legistar.com"):
        path = a.mirror / "cdx" / f"{host}.txt"
        query = f"{CDX}?url={host}/*&fl=timestamp,original,mimetype,statuscode,length&filter=statuscode:200&limit=200000"
        if not (a.reuse_cdx and path.exists()):
            data = archive.get(query)
            if not data:
                sys.exit(f"no index listing for {host}")
            path.write_bytes(data)
        lines = path.read_text(errors="replace").splitlines()
        listed_from.append({"url": query, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": len(lines)})
        caps += captures(lines)
    added = a.mirror / "cdx" / "added.txt"  # captures we asked for after the listings were made
    if added.exists():
        caps += captures(added.read_text().splitlines())
    idx = index(caps, a.body_file)

    dates = {n: d for (n, _), (_, _, d) in idx["files"].items()}
    in_window = sorted(n for n, d in dates.items() if a.frm <= d <= a.to)
    if not in_window:
        sys.exit("no captured agenda or minutes in that window; check --body-file")
    # A meeting page with no captured agenda file has no date yet: read those numbered near the window.
    undated = [n for n in idx["pages"] if n not in dates and in_window[0] <= n <= max(in_window) + 50]
    wanted_body = a.body_file.replace("_", " ").lower()
    meetings = []
    for n in in_window + sorted(undated):
        page, info, docs = None, {"date": None, "body": None, "items": [], "minutes_id": None}, {}
        if n in idx["pages"]:
            stash = a.mirror / "pages" / f"{n}.html"
            page = archive.save(idx["pages"][n], stash)
            if page:
                info = parse_meeting_page(stash.read_text(errors="replace"))
        date = dates.get(n) or info["date"]
        if n not in dates and (not date or not a.frm <= date <= a.to or (info["body"] or "").lower() != wanted_body):
            continue
        folder = a.mirror / f"{n}_{date}"
        if page:
            docs["Page"] = page
        if (n, "A") in idx["files"]:
            docs["Agenda"] = archive.save(idx["files"][n, "A"], folder / "agenda.pdf")
        minutes = idx["files"].get((n, "M")) or idx["minutes"].get(info["minutes_id"])
        if minutes:
            docs["Minutes"] = archive.save(minutes, folder / "minutes.pdf")
        meetings.append({"id": n, "date": date, "time": None, "title": info["body"] or a.body_file.replace("_", " ").title(),
                         "documents": {k: v for k, v in docs.items() if v}, "items": info["items"]})
        print(f"{n} {date} {' '.join(meetings[-1]['documents']) or 'nothing'}", flush=True)

    if a.also_listed:
        page = a.also_listed.read_bytes()
        second = {d: v for d, v in parse_granicus(page.decode(errors="replace"), wanted_body).items() if a.frm <= d <= a.to}
        have = {m["date"] for m in meetings}
        for d in sorted(set(second) - have):
            meetings.append({"id": f"clip-{second[d]['clip'] or d}", "date": d, "time": None, "title": second[d]["title"],
                             "documents": {}, "items": []})
        listed_from.append({"url": a.also_listed_url or a.also_listed.name, "sha256": hashlib.sha256(page).hexdigest(), "rows": len(second)})
        print(f"second list: {len(second)} meeting dates. Not captured: {sorted(set(second) - have)}. "
              f"Captured, not on it: {sorted(have - set(second))}")

    used = {m[1] for x in meetings if "Minutes" in x["documents"] and (m := MINUTES_VIEW.search(x["documents"]["Minutes"]["url"]))}
    for mid in sorted((k for k in idx["minutes"] if used and k not in used and int(k) >= min(map(int, used))), key=int):
        path = a.mirror / "minutes" / f"{mid}.pdf"
        doc = archive.save(idx["minutes"][mid], path)
        if not doc:
            continue
        text = subprocess.run(["pdftotext", "-layout", "-l", "1", str(path), "-"], capture_output=True, text=True).stdout
        date = minutes_date(text, wanted_body)
        fits = [m for m in meetings if m["date"] == date and "Minutes" not in m["documents"]]
        print(f"minutes {mid}: {date or 'another body'}{'' if fits else ', not needed'}", flush=True)
        if len(fits) == 1:  # two meetings that day: a person has to say which
            folder = a.mirror / f"{fits[0]['id']}_{date}"
            folder.mkdir(exist_ok=True)
            shutil.copyfile(path, folder / "minutes.pdf")
            fits[0]["documents"]["Minutes"] = doc

    meetings.sort(key=lambda m: (m["date"], str(m["id"])))
    out = {"schema": "legistar-wayback/1", "client": a.client, "run": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "window": {"from": a.frm, "to": a.to}, "listed_from": listed_from, "meetings": meetings}
    (a.mirror / "list.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    have = lambda k: sum(k in m["documents"] for m in meetings)  # noqa: E731
    print(f"{a.mirror / 'list.json'}: {len(meetings)} meetings; agendas {have('Agenda')}, minutes {have('Minutes')}, pages {have('Page')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
