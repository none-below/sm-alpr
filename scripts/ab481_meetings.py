#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 meeting search: list every meeting of a governing body on a PrimeGov
portal, search each one's agenda and minutes text for the negatives.json
terms, and check the list for gaps. The output is what an agency's
search cites as its meeting place `coverage` (assets/ab481/README.md,
"Proving a negative").

  uv run python scripts/ab481_meetings.py --city sanmateo --committee 1 \
      --body "City Council" --portal san-mateo-ca \
      --mirror assets/san-mateo/council-packets --from 2021-09-30 --to 2026-11-21

What it does:
  1. Lists the body's meetings from PrimeGov's public API
     (ListArchivedMeetings for each year, plus ListUpcomingMeetings), and keeps
     the bytes' sha256 so the list can be re-checked. Cancelled meetings (and
     titles matching --skip) are listed but left out of the count.
  2. Finds each meeting's text in the local mirror that scripts/primegov_packets.py
     keeps (<mirror>/<meetingId>_<date>/): packet.txt or agenda.txt for the
     agenda, minutes.txt for the minutes. A PDF with no text sidecar is read
     with pdftotext. Draft minutes printed in a later meeting's packet count as
     that meeting's minutes text (PrimeGov stopped posting standalone minutes
     in 7/2026; the drafts ride in the next packet).
  3. Runs every term group in negatives.json over each text, tolerant of line
     breaks and of "Assembly Bill No. 481", and keeps the matching lines.
  4. Minutes chain: reads each "Approve the minutes of ..." line, and lists
     approved dates the meeting list lacks (a gap in the list) and listed
     meetings no minutes approval names (reported, not a gap by itself).

A portal that isn't on PrimeGov, or refuses scripts, or a body that changed portals: give
--list a file of meetings made another way (scripts/legistar_wayback.py writes one from the
Internet Archive's captures, scripts/iqm2_meetings.py from an IQM2 calendar) in place of --city and
--committee, or one file for each portal. Its meetings' texts come from --mirror only; nothing is
downloaded.

Writes one JSON file per run (default
assets/ab481/meeting_searches/<portal>/<run date>_<body>.json). The agency
file cites it as a source with `dataset`, and copies the counts into the
search's coverage. Hits are leads for a person to read, not results.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEGATIVES = ROOT / "assets" / "ab481" / "negatives.json"
OUT_DIR = ROOT / "assets" / "ab481" / "meeting_searches"
USER_AGENT = "sm-alpr ab481_meetings (public-records research; github.com/none-below/sm-alpr)"

# A term as negatives.json spells it -> a pattern that also catches the ways
# records print it (line breaks, "No.", "AB481").
TERM_PATTERNS = {
    "military equipment": r"military\s+equipment",
    "ab 481": r"\bA\.?B\.?[\s-]*481\b",
    "assembly bill 481": r"assembly\s+bill\s+(?:no\.?\s*)?481\b",
    "7070": r"(?<![\w$,.])(?<!\d{3}[-\xad])7070(?![\w,]|\s+of\s+\d)",
    "7071": r"(?<![\w$,.])(?<!\d{3}[-\xad])7071(?![\w,]|\s+of\s+\d)",
    "7072": r"(?<![\w$,.])(?<!\d{3}[-\xad])7072(?![\w,]|\s+of\s+\d)",
    "drone": r"\bdrones?\b",
    "uas": r"\bs?UAS\b",
    "uav": r"\bUAVs?\b",
    "unmanned": r"\bunmanned\b",
    "complaint": r"\bcomplaints?\b",
    "concern": r"\bconcerns?\b",
}
CASE_SENSITIVE = {"uas", "uav"}  # "uas" in lower case is noise in OCR text
# Listed but not meetings of the body: cancelled ones by default; --skip adds a city's own
# (San Mateo lists a candidate briefing under the Council). Appointment subcommittees stay in:
# PrimeGov lists them under the Council and the clerk approves their minutes as Council
# special meetings, so leaving them out breaks the minutes chain.
SKIP_DEFAULT = r"\bcancel+ed\b"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# "Approve the minutes of the special and regular meetings of ...", "Approve the following
# minutes: ...", "Approve the special and regular minutes of the City Council meetings of ...".
APPROVE = re.compile(r"approv\w*\s+(?:of\s+)?the\s+[^.:]{0,60}?minutes\b[^.:]{0,60}?(?:of|:)\s+(.{0,420}?)(?:\.\s|CEQA|BUDGET|RECOMMENDATION|\n\s*\n)", re.I | re.S)
OTHER_BODY = re.compile(r"\b(?:commission|board|committee|authority|agency)\b", re.I)
# A page footer can split a date: "January" / "1 of 305" / "28, 2025". The footer's number isn't the day.
DATE_IN = re.compile(rf"({MONTHS})\s+(\d{{1,2}})(?!\d)(?!\s+of\s+\d{{1,3}}\b)(?:\s*,\s*(\d{{4}}))?", re.I)
NUMERIC_DATE = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b")  # "Minutes of 11-28-2022 Regular Meeting"


def term_regex(term: str) -> re.Pattern:
    pat = TERM_PATTERNS.get(term.lower(), re.escape(term).replace(r"\ ", r"\s+"))
    return re.compile(pat, 0 if term.lower() in CASE_SENSITIVE else re.I)


def get_json(url: str) -> tuple[list, str]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def list_meetings(city: str, committee: int, years: range, title_also: re.Pattern | None = None) -> tuple[list[dict], list[dict]]:
    base = f"https://{city}.primegov.com/api/v2/PublicPortal"
    fetched, meetings = [], {}
    urls = [f"{base}/ListArchivedMeetings?year={y}" for y in years] + [f"{base}/ListUpcomingMeetings"]
    for url in urls:
        data, sha = get_json(url)
        fetched.append({"url": url, "sha256": sha, "rows": len(data)})
        for m in data:
            # Some portals file a body's subcommittee meetings under another committee id.
            if m.get("committeeId") == committee or (title_also and title_also.search(m.get("title", ""))):
                meetings[m["id"]] = m
    out = []
    for m in sorted(meetings.values(), key=lambda m: (m["dateTime"], m["id"])):
        docs = {d["templateName"]: d["templateId"] for d in m.get("documentList", []) if d.get("compileOutputType") == 1}
        out.append({
            "id": m["id"], "committee": m.get("committeeId"), "date": m["dateTime"][:10], "time": m["dateTime"][11:16], "title": m["title"].strip(),
            "meeting_type_id": m.get("meetingTypeId"), "documents": docs,
        })
    return out, fetched


def text_of(folder: Path, stem: str, cache: Path) -> tuple[str | None, str | None]:
    """(text, how) for packet/agenda/minutes; reads a PDF when no .txt sidecar exists."""
    txt = folder / f"{stem}.txt"
    if txt.exists():
        return txt.read_text(errors="replace"), f"{stem}.txt"
    pdf = folder / f"{stem}.pdf"
    if pdf.exists():
        out = cache / f"{folder.name}_{stem}.txt"
        if not out.exists():
            cache.mkdir(parents=True, exist_ok=True)
            subprocess.run(["pdftotext", "-layout", str(pdf), str(out)], check=False, capture_output=True)
        if out.exists() and out.stat().st_size > 200:
            return out.read_text(errors="replace"), f"{stem}.pdf (pdftotext)"
    return None, None


def fetch_text(city: str, template_id: int, name: str, cache: Path) -> tuple[str | None, str | None, str | None]:
    """Download a compiled document from PrimeGov and read its text layer: (text, how, sha256).

    The endpoint redirects to a storage blob; urllib follows it. A scan with no
    text layer comes back with almost no text and counts as missing (it needs OCR).
    """
    cache.mkdir(parents=True, exist_ok=True)
    pdf = cache / f"{name}.pdf"
    if not pdf.exists():
        url = f"https://{city}.primegov.com/Public/CompiledDocument?meetingTemplateId={template_id}&compileOutputType=1"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                pdf.write_bytes(resp.read())
        except Exception as e:  # noqa: BLE001 - recorded as missing text
            print(f"  fetch failed {url}: {e}", file=sys.stderr)
            return None, None, None
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    txt = cache / f"{name}.txt"
    if not txt.exists():
        subprocess.run(["pdftotext", "-layout", str(pdf), str(txt)], check=False, capture_output=True)
    if txt.exists() and len(txt.read_text(errors="replace").split()) > 50:
        return txt.read_text(errors="replace"), f"fetched {name.split('_', 1)[1]} (pdftotext)", sha
    return None, None, sha


def in_words(m: re.Match) -> str:
    """11-28-2022 as "November 28, 2022", which DATE_IN reads."""
    month = int(m.group(1))
    return f"{MONTHS.split('|')[month - 1]} {m.group(2)}, {m.group(3)}" if 1 <= month <= 12 else m.group(0)


def read_lists(paths: list[Path]) -> tuple[list[dict], list[dict]]:
    """The meetings of every --list file, for a body that changed portals. The old portal's
    calendar can keep rows for meetings held after the move, with no documents: those are
    dropped when another list has a meeting that day."""
    lists = [json.loads(p.read_text()) for p in paths]
    fetched = [f for x in lists for f in x["listed_from"]]
    rows = []
    for i, x in enumerate(lists):
        elsewhere = {m["date"] for j, y in enumerate(lists) if j != i for m in y["meetings"] if m["documents"]}
        rows += [m for m in x["meetings"] if m["documents"] or m["date"] not in elsewhere]
    if len({m["id"] for m in rows}) != len(rows):
        sys.exit("--list: two lists use the same meeting id")
    return sorted(rows, key=lambda m: (m["date"], m.get("time") or "", m["id"])), fetched


def approved_dates(text: str, meeting_date: str, own: re.Pattern | None = None) -> set[str]:
    """Meeting dates whose minutes this agenda approves. Minutes are always of an
    earlier meeting, so a date that would fall after this one is read a year back
    (bare "December 5" in a February packet, or a typo'd year).
    own: the city's own way of naming minutes (--approve), whose first group holds the date.
    It names one body's meetings and prints the year, so a later date is another meeting, not minutes."""
    default_year = int(meeting_date[:4])
    found = set()
    for m in (own or APPROVE).finditer(text):
        if not own and OTHER_BODY.search(m.group(0)):
            continue  # a commission's minutes printed in the packet, not the body's
        span = NUMERIC_DATE.sub(in_words, m.group(1))
        hits = list(DATE_IN.finditer(span))
        for i, h in enumerate(hits):
            # "May 6, May 20, and June 3, 2024": a bare date takes the next year printed after it.
            y = next((int(x.group(3)) for x in hits[i:] if x.group(3)), default_year)
            try:
                d = date(y, datetime.strptime(h.group(1)[:3], "%b").month, int(h.group(2)))
                if d.isoformat() >= meeting_date:
                    if own:
                        continue
                    d = d.replace(year=d.year - 1)
                found.add(d.isoformat())
            except ValueError:
                pass
    return found


def prints_minutes(text: str, day: str, title: str = "") -> bool:
    """A page headed "Minutes" with that meeting's date: the draft itself, not only the line approving
    it. A special and a regular meeting can share a day, so the page must name the kind the title does."""
    d = date.fromisoformat(day)
    when = re.compile(rf"{d:%B}\s+{d.day}\s*,\s*{d.year}", re.I)
    kind = re.search(r"\b(?:special|regular)\b", title, re.I)
    for page in text.split("\f"):
        top = "\n".join(page.splitlines()[:26])
        if (re.search(r"^\s*(?:DRAFT\s+)?MINUTES\s*$", top, re.M) and when.search(top)
                and (not kind or re.search(rf"\b{kind.group(0)}\b", top, re.I))):
            return True
    return False


def search(text: str, terms: list[str]) -> dict[str, list[str]]:
    hits = {}
    lines = text.splitlines()
    joined = "\n".join(lines)
    for t in terms:
        rx = term_regex(t)
        seen = []
        for m in rx.finditer(joined):
            start = joined.rfind("\n", 0, m.start()) + 1
            end = joined.find("\n", m.end())
            line = " ".join(joined[start:end if end > 0 else None].split())[:240]
            if line not in seen:
                seen.append(line)
        if seen:
            hits[t] = seen
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--city", help="PrimeGov subdomain, e.g. sanmateo")
    ap.add_argument("--committee", type=int, help="PrimeGov committeeId of the governing body")
    ap.add_argument("--list", type=Path, nargs="+", help="meeting lists made by another tool, instead of PrimeGov's")
    ap.add_argument("--body", required=True, help='e.g. "City Council"')
    ap.add_argument("--portal", required=True, help="id in assets/meeting_portals.json, e.g. san-mateo-ca")
    ap.add_argument("--mirror", required=True, type=Path, help="primegov_packets.py folder for the city")
    ap.add_argument("--from", dest="frm", required=True)
    ap.add_argument("--to", required=True)
    ap.add_argument("--terms", default="statute,drone,complaint", help="negatives.json term groups")
    ap.add_argument("--cache", type=Path, help="default /tmp/ab481_meetings_cache/<portal>; meeting numbers repeat between cities")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--title-also", help='regex: also list meetings of other committee ids whose title matches, e.g. "City Council"')
    ap.add_argument("--skip", help="regex of more titles that are not meetings of the body")
    ap.add_argument("--approve", help='regex for how this city names minutes up for approval, when not "Approve the minutes of": '
                                      'group 1 holds the date (use \\s for spaces, since lines wrap)')
    ap.add_argument("--no-fetch", action="store_true", help="use only the local mirror")
    ap.add_argument("--agenda-only", action="store_true",
                    help="download agendas, not full packets (enough to see whether an item was ever on one; "
                         "draft minutes printed in later packets are then missed)")
    a = ap.parse_args()
    if not a.list and not (a.city and a.committee is not None):
        ap.error("give --city and --committee, or --list")
    a.cache = a.cache or Path("/tmp/ab481_meetings_cache") / a.portal
    skip = re.compile(SKIP_DEFAULT + (f"|{a.skip}" if a.skip else ""), re.I)

    own = re.compile(a.approve, re.I) if a.approve else None

    neg = json.loads(NEGATIVES.read_text())
    terms = [t for g in a.terms.split(",") for t in neg["terms"][g]]
    lo, hi = a.frm, a.to
    years = range(int(lo[:4]), int(hi[:4]) + 1)
    # A year early and late, so the minutes chain sees the meetings either side of the window.
    if a.list:
        listed, fetched = read_lists(a.list)
        a.no_fetch = True
    else:
        listed, fetched = list_meetings(a.city, a.committee, range(years.start - 1, years.stop + 1),
                                        re.compile(a.title_also, re.I) if a.title_also else None)
    folders = {}
    for d in a.mirror.iterdir():
        if d.is_dir() and "_" in d.name:
            folders[d.name.split("_")[0]] = d

    fetch_hi = (date.fromisoformat(hi) + timedelta(days=120)).isoformat()
    approvals: dict[str, list[int]] = {}
    rows = []
    for m in listed:
        f = folders.get(str(m["id"]))
        agenda, agenda_how = (None, None)
        minutes, minutes_how = (None, None)
        if f:
            agenda, agenda_how = text_of(f, "packet", a.cache)
            if agenda is None:
                agenda, agenda_how = text_of(f, "agenda", a.cache)
            minutes, minutes_how = text_of(f, "minutes", a.cache)
        fetched_docs = {}
        # Fetch only for the window, and the months after it whose packets approve its minutes.
        fetch = not a.no_fetch and lo <= m["date"] <= fetch_hi
        if agenda is None and fetch:
            for kind in ("Agenda",) if a.agenda_only else ("Packet", "Agenda"):
                if kind in m["documents"]:
                    agenda, agenda_how, sha = fetch_text(a.city, m["documents"][kind], f"{m['id']}_{kind.lower()}", a.cache)
                    if sha:
                        fetched_docs[kind] = sha
                    if agenda:
                        break
        if minutes is None and fetch and "Minutes" in m["documents"]:
            minutes, minutes_how, sha = fetch_text(a.city, m["documents"]["Minutes"], f"{m['id']}_minutes", a.cache)
            if sha:
                fetched_docs["Minutes"] = sha
        if agenda and not skip.search(m["title"]):  # a skipped meeting can be another body's, with its own minutes
            for d in approved_dates(agenda, m["date"], own):
                approvals.setdefault(d, []).append(m["id"])
        m = dict(m, folder=f.name if f else None, agenda_text=agenda_how, minutes_text=minutes_how,
                 counted=not skip.search(m["title"]))
        if fetched_docs:
            m["fetched_sha256"] = fetched_docs
        m["_agenda"], m["_minutes"] = agenda, minutes
        rows.append(m)

    # Draft minutes inside a later packet stand in for missing standalone minutes. An agenda
    # only names the minutes it approves, so it takes the packet's text: a file called a packet, or
    # one that prints the minutes.
    by_id = {r["id"]: r for r in rows}
    for r in rows:
        if r["minutes_text"] is None:
            later = [i for i in approvals.get(r["date"], [])
                     if by_id[i]["date"] > r["date"]
                     and ("packet" in by_id[i]["agenda_text"] or prints_minutes(by_id[i]["_agenda"], r["date"], r["title"]))]
            if later:
                r["minutes_text"] = f"draft in packet of meeting {later[0]}"

    in_window = [r for r in rows if lo <= r["date"] <= hi]
    counted = [r for r in in_window if r["counted"]]
    # Every term is counted; matching lines are kept for the statute and drone terms
    # (complaint and concern hit nearly every meeting's public comment).
    keep_lines = {t for g in ("statute", "drone") for t in neg["terms"].get(g, [])}
    for r in in_window:
        hits = {}
        for which in ("_agenda", "_minutes"):
            for t, lines in search(r[which] or "", terms).items():
                hits.setdefault(t, []).extend(x for x in lines if x not in hits.get(t, []))
        r["hits"] = {t: len(v) for t, v in hits.items()}
        r["lines"] = {t: v[:6] for t, v in hits.items() if t in keep_lines}
    searched = [r for r in counted if r["agenda_text"] and r["minutes_text"]]
    missing = sorted({r["date"] for r in counted if not (r["agenda_text"] and r["minutes_text"])})
    listed_dates = {r["date"] for r in rows if r["counted"]}
    chain_gaps = {d: sorted(set(approvals[d])) for d in sorted(approvals) if lo <= d <= hi and d not in listed_dates}
    not_named = sorted(r["date"] for r in counted if r["date"] not in approvals)

    for r in rows:
        r.pop("_agenda"), r.pop("_minutes")
        r.pop("items", None)  # a --list from Legistar has every item's title; the search is of the full texts
    today = date.today().isoformat()
    out = {
        "schema": "ab481-meeting-search/1",
        "portal": a.portal,
        "body": a.body,
        "run": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window": {"from": lo, "to": hi},
        "terms": terms,
        "listed_from": fetched,
        "coverage": {
            "meetings": len(counted), "searched": len(searched), "missing": missing,
            "text": "mixed" if any("pdftotext" in (r["agenda_text"] or "") + (r["minutes_text"] or "") for r in counted) else "native",
        },
        "minutes_chain": {
            "approved_not_listed": chain_gaps,  # date -> meetings whose packet approves it: a hole in the list, or a typo'd date
            "listed_not_approved": not_named,   # no approval found: closed sessions, or minutes not yet approved
        },
        "meetings": [r for r in rows if lo <= r["date"] <= hi],
    }
    path = a.out or OUT_DIR / a.portal / f"{today}_{a.body.lower().replace(' ', '-')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    for r in out["meetings"]:
        if not r.get("lines"):
            r.pop("lines", None)
    hit_meetings = [r for r in out["meetings"] if r["counted"] and any(t in r["hits"] for t in neg["terms"]["statute"])]
    print(f"{path}: {len(counted)} meetings counted, {len(searched)} searched, {len(missing)} missing text; "
          f"chain gaps {len(chain_gaps)}, never approved {len(not_named)}; statute hits in {len(hit_meetings)} meetings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
