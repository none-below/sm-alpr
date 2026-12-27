#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
List and mirror one body's meetings from an IQM2 (Granicus MinuteTraq) portal.

IQM2 has no JSON API, but its calendar page prints every meeting of a year with
links to each document. This reads those pages, saves the documents in the same
layout scripts/primegov_packets.py uses, and writes the meeting list
scripts/ab481_meetings.py takes with --list.

  python3 scripts/iqm2_meetings.py list  --client pacificacityca --mirror DIR --years 2021-2026
  python3 scripts/iqm2_meetings.py fetch --client pacificacityca --mirror DIR \
      --board "City Council" --from 2021-09-30 --kinds agenda,minutes --first 2022-04-11:packet
  python3 scripts/iqm2_meetings.py export --client pacificacityca --mirror DIR --board "City Council" --out LIST.json
  python3 scripts/iqm2_meetings.py pages  --client pacificacityca --mirror DIR

IQM2's robots.txt asks for 60 seconds between requests. The delay is read from
there and kept across runs, so a full fetch takes hours. Files already saved are
skipped: stop it and restart it with another --first to change the order. It gives up
when the portal refuses it, or drops two connections in a row.

DIR/
  calendar/<year>.html            the calendar page as served
  meetings.json                   every meeting of every board, with its document links
  fetch_log.jsonl                 one line per request: URL, time, status, bytes, sha256
  <meetingId>_<date>/agenda.pdf   also minutes.pdf, packet.pdf, minutes_packet.pdf + .txt
  <meetingId>_<date>/detail.html  the meeting's page, which prints the agenda: every item and
                                  the name of every attachment. Saved some other way; `pages`
                                  writes its text as agenda.txt where there is no agenda file.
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
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "public-records-research/1.0"
# FileOpen.aspx?Type=N, as the calendar page links them.
KINDS = {"14": "agenda", "1": "packet", "15": "minutes", "12": "minutes_packet"}
DEFAULT_DELAY = 60

ROW = re.compile(r'<div class="Row MeetingRow')
LINK = re.compile(r'Detail_Meeting\.aspx\?ID=(\d+)" title="([^"]*)"')
DOC = re.compile(r"FileOpen\.aspx\?Type=(\d+)&(?:amp;)?ID=(\d+)")


def parse_calendar(page: str) -> list[dict]:
    """Every meeting on a calendar page. The link's tooltip holds the board, type and status."""
    out = []
    for row in ROW.split(page)[1:]:
        m = LINK.search(row)
        if not m:
            continue
        lines = [" ".join(x.split()) for x in html.unescape(m.group(2)).splitlines()]
        fields = dict(x.split(":", 1) for x in lines[1:] if re.match(r"(Board|Type|Status):", x))
        when = datetime.strptime(lines[0], "%A, %B %d, %Y %I:%M %p")
        out.append({
            "id": int(m.group(1)), "date": when.date().isoformat(), "time": when.strftime("%H:%M"),
            "board": fields.get("Board", "").strip(), "type": fields.get("Type", "").strip(),
            "status": fields.get("Status", "").strip(),
            "documents": {KINDS[t]: int(i) for t, i in DOC.findall(row) if t in KINDS},
        })
    return out


class Portal:
    """Fetches one URL at a time, waiting out the portal's crawl delay between requests."""

    def __init__(self, client: str, mirror: Path):
        self.base = f"https://{client}.iqm2.com"
        self.log = mirror / "fetch_log.jsonl"
        mirror.mkdir(parents=True, exist_ok=True)
        self.delay = DEFAULT_DELAY
        self.dropped = 0
        robots = self.get("/robots.txt")
        found = re.search(rb"crawl-delay:\s*(\d+)", robots or b"", re.I)
        self.delay = int(found.group(1)) if found else DEFAULT_DELAY

    def get(self, path: str) -> bytes | None:
        if self.log.exists():
            time.sleep(max(0, self.delay - (time.time() - self.log.stat().st_mtime)))
        url = self.base + path
        entry = {"url": url, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        body = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = resp.read()
                entry |= {"status": resp.status, "type": resp.headers.get("Content-Type"), "bytes": len(body),
                          "sha256": hashlib.sha256(body).hexdigest()}
            self.dropped = 0
        except urllib.error.HTTPError as e:
            entry |= {"status": e.code}
        except OSError as e:
            entry |= {"error": str(e)}
            self.dropped += 1
        with self.log.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        if entry.get("status") in (401, 403, 429):
            sys.exit(f"{url}: {entry['status']}. The portal is refusing requests; stopping.")
        if self.dropped > 1:
            sys.exit(f"{url}: two dropped connections in a row; stopping.")
        return body


def calendar_path(year: int | str) -> str:
    return f"/Citizens/Calendar.aspx?From=1/1/{year}&To=12/31/{year}"


def cmd_list(a: argparse.Namespace) -> None:
    portal = Portal(a.client, a.mirror)
    (a.mirror / "calendar").mkdir(exist_ok=True)
    lo, _, hi = a.years.partition("-")
    for year in range(int(lo), int(hi or lo) + 1):
        page = a.mirror / "calendar" / f"{year}.html"
        if page.exists() and not a.refresh:
            continue
        body = portal.get(calendar_path(year))
        if body:
            page.write_bytes(body)
    meetings = {}
    for page in sorted((a.mirror / "calendar").glob("*.html")):
        rows = parse_calendar(page.read_text(errors="replace"))
        print(f"{page.name}: {len(rows)} meetings")
        meetings |= {m["id"]: m for m in rows}
    ordered = sorted(meetings.values(), key=lambda m: (m["date"], m["time"], m["id"]))
    (a.mirror / "meetings.json").write_text(json.dumps(ordered, indent=1) + "\n")


def cmd_fetch(a: argparse.Namespace) -> None:
    meetings = [m for m in json.loads((a.mirror / "meetings.json").read_text())
                if m["board"] == a.board and a.frm <= m["date"] <= a.to]
    first = [tuple(x.split(":")) for x in a.first.split(",") if x]
    want = [(m, k) for d, k in first for m in meetings if m["date"] == d]
    want += [(m, k) for k in a.kinds.split(",") if k for m in meetings]
    todo = []
    for m, kind in want:
        dest = a.mirror / f"{m['id']}_{m['date']}" / f"{kind}.pdf"
        if kind in m["documents"] and not dest.exists() and (m, kind, dest) not in todo:
            todo.append((m, kind, dest))
    print(f"{len(meetings)} meetings, {len(todo)} documents to fetch", flush=True)
    if not todo:
        return
    portal = Portal(a.client, a.mirror)
    types = {v: k for k, v in KINDS.items()}
    for n, (m, kind, dest) in enumerate(todo, 1):
        body = portal.get(f"/Citizens/FileOpen.aspx?Type={types[kind]}&ID={m['documents'][kind]}&Inline=True")
        if not body or not body.startswith(b"%PDF"):
            print(f"{n}/{len(todo)} {m['date']} {kind}: no PDF", flush=True)
            continue
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(body)
        subprocess.run(["pdftotext", "-layout", str(dest), str(dest.with_suffix(".txt"))], check=False, capture_output=True)
        print(f"{n}/{len(todo)} {m['date']} {m['type']} {kind}: {len(body):,} bytes", flush=True)


def cmd_export(a: argparse.Namespace) -> None:
    """The meeting list ab481_meetings.py --list reads: one board's meetings and the pages they came from."""
    listed_from, rows = [], []
    for page in sorted((a.mirror / "calendar").glob("*.html")):
        raw = page.read_bytes()
        found = [m for m in parse_calendar(raw.decode(errors="replace")) if m["board"] == a.board]
        listed_from.append({"url": f"https://{a.client}.iqm2.com{calendar_path(page.stem)}",
                            "sha256": hashlib.sha256(raw).hexdigest(), "rows": len(found)})
        rows += found
    with_documents = {m["date"] for m in rows if m["documents"]}
    meetings = []
    for m in sorted(rows, key=lambda m: (m["date"], m["time"], m["id"])):
        title = f"{m['board']} {m['type']}"
        if m["status"] == "Cancelled":
            title += " (cancelled)"
        elif not m["documents"] and m["date"] in with_documents:
            title += " (empty duplicate entry)"  # a second row for the day; the documents are on the other one
        meetings.append({"id": m["id"], "committee": None, "date": m["date"], "time": m["time"], "title": title,
                         "meeting_type_id": None, "documents": m["documents"]})
    a.out.write_text(json.dumps({"listed_from": listed_from, "meetings": meetings}, indent=1) + "\n")
    print(f"{a.out}: {len(meetings)} meetings")


def page_text(page: str) -> str:
    """What a meeting page prints, one line per piece of text."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>|<!--.*?-->", " ", page)
    lines = (" ".join(x.split()) for x in html.unescape(re.sub(r"<[^>]+>", "\n", page)).splitlines())
    return "\n".join(x for x in lines if x) + "\n"


def cmd_pages(a: argparse.Namespace) -> None:
    done = 0
    for page in sorted(a.mirror.glob("*/detail.html")):
        if not any((page.parent / f"agenda.{x}").exists() for x in ("txt", "pdf")):
            (page.parent / "agenda.txt").write_text(page_text(page.read_text(errors="replace")))
            done += 1
    print(f"{done} meeting pages written as agenda.txt")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("list", cmd_list), ("fetch", cmd_fetch), ("export", cmd_export), ("pages", cmd_pages)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--client", required=True, help="IQM2 subdomain, e.g. pacificacityca")
        p.add_argument("--mirror", required=True, type=Path)
    ls, fetch, export = (sub.choices[x] for x in ("list", "fetch", "export"))
    ls.add_argument("--years", required=True, help="2022 or 2021-2026")
    ls.add_argument("--refresh", action="store_true", help="fetch calendar pages already saved")
    fetch.add_argument("--board", required=True, help='as the calendar names it, e.g. "City Council"')
    fetch.add_argument("--from", dest="frm", default="0000")
    fetch.add_argument("--to", default="9999")
    fetch.add_argument("--kinds", default="", help="agenda,minutes,packet,minutes_packet: fetched for every meeting")
    fetch.add_argument("--first", default="", help="date:kind pairs to fetch before the rest")
    export.add_argument("--board", required=True)
    export.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
