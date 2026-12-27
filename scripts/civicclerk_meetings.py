#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
List and mirror one body's meetings from a CivicClerk portal.

CivicClerk's public site reads a JSON API at <client>.api.civicclerk.com. This saves the
meeting list from it and the documents of the meetings asked for, in the layout
scripts/primegov_packets.py uses, and writes the meeting list scripts/ab481_meetings.py
takes with --list.

  python3 scripts/civicclerk_meetings.py list   --client dalycityca --mirror DIR --from 2021-09-01
  python3 scripts/civicclerk_meetings.py names  --mirror DIR
  python3 scripts/civicclerk_meetings.py fetch  --client dalycityca --mirror DIR --match "City Council" \
      --from 2021-09-30 --kinds agenda,minutes
  python3 scripts/civicclerk_meetings.py export --mirror DIR --match "City Council" --out LIST.json

One meeting can be listed under any name or category, so `names` prints every pair of them with
its count: read it before choosing --match, a pattern tried on both. Files already saved are
skipped. It waits between requests and gives up when the portal refuses it.

DIR/
  list/<n>.json                   the API's pages as served
  meetings.json                   every meeting of every body, with its published files
  fetch_log.jsonl                 one line per request: URL, time, status, bytes, sha256
  <eventId>_<date>/agenda.pdf     also packet.pdf, minutes.pdf + .txt
"""

import argparse
import hashlib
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
# What the portal calls a published file, and the name it is saved under.
KINDS = {"Agenda": "agenda", "Agenda Packet": "packet", "Minutes": "minutes"}
DELAY = 2


def parse_events(page: dict) -> list[dict]:
    """The meetings on one page of the API's list. Its times are local, though marked as UTC."""
    out = []
    for e in page["value"]:
        files: dict[str, int] = {}
        for f in sorted(e.get("publishedFiles") or [], key=lambda f: f.get("publishOn") or ""):
            files[KINDS.get(f["type"], f["type"].lower().replace(" ", "_"))] = f["fileId"]  # the newest of a kind
        out.append({"id": e["id"], "date": e["startDateTime"][:10], "time": e["startDateTime"][11:16],
                    "name": " ".join(e["eventName"].split()), "category": e.get("categoryName") or "",
                    "agenda_id": e.get("agendaId") or None, "documents": files})
    return out


class Api:
    """Fetches one URL at a time, waiting between requests, and logs each."""

    def __init__(self, client: str, mirror: Path):
        self.base = f"https://{client}.api.civicclerk.com/v1"
        self.log = mirror / "fetch_log.jsonl"
        mirror.mkdir(parents=True, exist_ok=True)

    def get(self, url: str) -> bytes | None:
        time.sleep(DELAY)
        entry = {"url": url, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        body = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = resp.read()
                entry |= {"status": resp.status, "type": resp.headers.get("Content-Type"), "bytes": len(body),
                          "sha256": hashlib.sha256(body).hexdigest()}
        except urllib.error.HTTPError as e:
            entry |= {"status": e.code}
        except OSError as e:
            entry |= {"error": str(e)}
        with self.log.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        if entry.get("status") in (401, 403, 429):
            sys.exit(f"{url}: {entry['status']}. The portal is refusing requests; stopping.")
        return body


def list_url(base: str, start: str) -> str:
    query = {"$orderby": "startDateTime asc", "$filter": f"startDateTime ge {start}T00:00:00Z"}
    return f"{base}/Events?{urllib.parse.urlencode(query, quote_via=urllib.parse.quote, safe='$:')}"


def cmd_list(a: argparse.Namespace) -> None:
    api = Api(a.client, a.mirror)
    pages = a.mirror / "list"
    pages.mkdir(exist_ok=True)
    url, got, meetings = list_url(api.base, a.frm), [], {}
    while url:
        body = api.get(url)
        if body is None:
            sys.exit(f"{url}: no answer; run it again")
        got.append(body)
        page = json.loads(body)
        meetings |= {m["id"]: m for m in parse_events(page)}
        # The API gives the rest of the list as a link, on its own host.
        url = page.get("@odata.nextLink")
        if url and not url.startswith(api.base):
            sys.exit(f"next page is on another host: {url}")
    for old in pages.glob("*.json"):
        old.unlink()
    for n, body in enumerate(got, 1):
        (pages / f"{n:03}.json").write_bytes(body)
    ordered = sorted(meetings.values(), key=lambda m: (m["date"], m["time"], m["id"]))
    (a.mirror / "meetings.json").write_text(json.dumps(ordered, indent=1) + "\n")
    print(f"{len(got)} pages, {len(ordered)} meetings, {ordered[0]['date']} to {ordered[-1]['date']}")


def load(mirror: Path) -> list[dict]:
    return json.loads((mirror / "meetings.json").read_text())


def cmd_names(a: argparse.Namespace) -> None:
    pairs = Counter((m["category"], re.sub(r"\d[\d/.-]*", "#", m["name"])) for m in load(a.mirror))
    for (category, name), n in sorted(pairs.items()):
        print(f"{n:5}  {category} | {name}")


def chosen(a: argparse.Namespace) -> list[dict]:
    match, skip = re.compile(a.match, re.I), re.compile(a.skip, re.I) if a.skip else None
    out = []
    for m in load(a.mirror):
        label = f"{m['category']} | {m['name']}"
        if match.search(label) and not (skip and skip.search(label)):
            out.append(m)
    return out


def cmd_fetch(a: argparse.Namespace) -> None:
    meetings = [m for m in chosen(a) if a.frm <= m["date"] <= a.to]
    todo = []
    for kind in a.kinds.split(","):
        for m in meetings:
            dest = a.mirror / f"{m['id']}_{m['date']}" / f"{kind}.pdf"
            if kind in m["documents"] and not dest.exists():
                todo.append((m, kind, dest))
    print(f"{len(meetings)} meetings, {len(todo)} documents to fetch", flush=True)
    api = Api(a.client, a.mirror)
    for n, (m, kind, dest) in enumerate(todo, 1):
        body = api.get(f"{api.base}/Meetings/GetMeetingFileStream(fileId={m['documents'][kind]},plainText=false)")
        if not body or not body.startswith(b"%PDF"):
            print(f"{n}/{len(todo)} {m['date']} {kind}: no PDF", flush=True)
            continue
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(body)
        subprocess.run(["pdftotext", "-layout", str(dest), str(dest.with_suffix(".txt"))], check=False, capture_output=True)
        print(f"{n}/{len(todo)} {m['date']} {m['name']} {kind}: {len(body):,} bytes", flush=True)


def cmd_export(a: argparse.Namespace) -> None:
    """The meeting list ab481_meetings.py --list reads: the chosen meetings and the pages they came from."""
    logged = [json.loads(x) for x in (a.mirror / "fetch_log.jsonl").read_text().splitlines()]
    urls = {x["sha256"]: x["url"] for x in logged if x.get("sha256")}
    listed_from = []
    for p in sorted((a.mirror / "list").glob("*.json")):
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        listed_from.append({"url": urls[sha], "sha256": sha, "rows": len(json.loads(raw)["value"])})
    meetings = [{"id": m["id"], "committee": None, "date": m["date"], "time": m["time"], "title": m["name"],
                 "meeting_type_id": None, "documents": m["documents"]} for m in chosen(a)]
    a.out.write_text(json.dumps({"listed_from": listed_from, "meetings": meetings}, indent=1) + "\n")
    print(f"{a.out}: {len(meetings)} meetings")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("list", cmd_list), ("names", cmd_names), ("fetch", cmd_fetch), ("export", cmd_export)):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        p.add_argument("--mirror", required=True, type=Path)
        if name in ("list", "fetch"):
            p.add_argument("--client", required=True, help="CivicClerk subdomain, e.g. dalycityca")
        if name in ("fetch", "export"):
            p.add_argument("--match", required=True, help="pattern for the category or name of the body's meetings")
            p.add_argument("--skip", default="", help="pattern for ones to leave out")
    ls, fetch, export = (sub.choices[x] for x in ("list", "fetch", "export"))
    ls.add_argument("--from", dest="frm", required=True, help="first day to list, YYYY-MM-DD")
    fetch.add_argument("--from", dest="frm", default="0000")
    fetch.add_argument("--to", default="9999")
    fetch.add_argument("--kinds", default="agenda,minutes", help="agenda, minutes, packet: all of one kind, then the next")
    export.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
