#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
FAA Part 91 waivers-issued archiver (14 CFR 91.113 public-aircraft drone waivers).

Since 2025-04-15 the FAA has issued an expedited 91.113 Certificate of Waiver to
public-safety drone programs that fly beyond visual line of sight (drone as first
responder and similar). The FAA lists every one issued on a public page:

  https://www.faa.gov/uas/advanced_operations/part_91_waivers/waivers_issued

One row per waiver: issue date, expiry, holder name, city/state, waiver number
(linking the certificate PDF), regulation. It is the only vendor-neutral list of
who flies drones under such a waiver, and it dates the authorization. The
certificate names no aircraft model or serial; it requires the holder to keep a
pilot list and a list of sUA registration numbers, and says the application is
attached and made part of it (request targets, not on this page).

The page is a Drupal view, 25 rows a page, newest first. Rows that share an
issue date come back in an unstable order from one request to the next, so a
single pass over the pages repeats some rows and skips others, and re-paging
stops gaining well short of the total (2,186 of 2,208 on 2026-12-17). `fetch`
pages through, keyed on waiver number, then searches each state on its own
(search_api_fulltext=<state>): a result set that small is served whole, and is
re-paged until its unique count matches the count it states. The crawl is
complete when the unique count reaches the total the page states
("Displaying 1 - 25 of N").
Waivers are only marked removed after a complete crawl (unique == stated total).

Layout (dates are the FAA's; first_seen/removed are UTC fetch dates):
  assets/faa.gov/part91_waivers/
    <waiver number>.json   one per waiver: the row as listed, the agency link,
                           events (listed | changed | removed | linked),
                           and the certificate PDF's sha256 once fetched
    fetches.ndjson         append-only: one line per fetch (stated total,
                           unique rows, passes, complete or not)

Certificate PDFs stay out of git (sha256 only). `pdf` downloads them for a
state into $FAA_WAIVER_PDF_DIR or <primary checkout>/.claude/local_evidence/faa_waivers/;
`pdf --wayback` also saves each one to the Wayback Machine and records the
capture URL in the waiver's file, so a third party holds a dated copy.

Agency linking uses the same parser as drone_flights.py (role word + place +
the row's state). A human fix is agency_id + "match": "manual", which later
runs leave alone. Fire, federal and state holders stay unlinked.

Usage:
  uv run python scripts/faa_waivers.py fetch
  uv run python scripts/faa_waivers.py link
  uv run python scripts/faa_waivers.py pdf --state CA [--wayback]
  uv run python scripts/faa_waivers.py report --state CA
"""

import functools
print = functools.partial(print, flush=True)

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin

sys.path.insert(0, str(Path(__file__).parent))
from lib import load_registry  # noqa: E402
from drone_flights import parse_agency_name  # noqa: E402

DATA_DIR = Path("assets/faa.gov/part91_waivers")
FETCHES_FILE = "fetches.ndjson"
BASE = "https://www.faa.gov"
LIST_URL = f"{BASE}/uas/advanced_operations/part_91_waivers/waivers_issued"
USER_AGENT = "sm-alpr faa_waivers (public-records research; github.com/none-below/sm-alpr)"
PAGE_SIZE = 25
DEFAULT_DELAY = 1.0
MAX_PASSES = 2
WAYBACK_MIN_INTERVAL = 20   # seconds between Save Page Now submissions
WAYBACK_BACKOFF = 300       # seconds; x1, x2, x3 on a 429 or refused connection
WAYBACK_POLL_INTERVAL = 15  # seconds between status checks of one capture
FILL_PASSES = 3
# Fields that come from the listing. A change to any of them is an event.
LISTED_FIELDS = ("issued", "expires", "holder", "city", "state", "regulation", "pdf_url")

TOTAL_RE = re.compile(r"Displaying\s+[\d,]+\s*-\s*[\d,]+\s+of\s+([\d,]+)")
ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
CELL_RE = re.compile(r'<td[^>]*headers="view-field-([a-z-]+)-table-column"[^>]*>(.*?)</td>', re.S)
HREF_RE = re.compile(r'href="([^"]+)"')
# The list mostly writes 91.113-2026-01524; a few rows use dashes (91-113-2025-00001).
WAIVER_NO_RE = re.compile(r"\b(\d{2,3})[.-](\d{2,3}[A-Z]?)-(\d{4})-(\d{3,6})\b")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]")
HOLDER_PREFIX_RE = re.compile(r"^\s*(?:the\s+)?(?:city|town|village|county|borough)\s+of\s+", re.I)


def utc_today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── HTTP ────────────────────────────────────────────────────────

class Client:
    def __init__(self, session=None, delay=DEFAULT_DELAY, backoff=5.0, retries=4):
        if session is None:
            import requests
            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
        self.session = session
        self.delay = delay
        self.backoff = backoff
        self.retries = retries

    def get(self, url, params=None):
        err = None
        for attempt in range(self.retries):
            if self.delay:
                time.sleep(self.delay)
            try:
                r = self.session.get(url, params=params, timeout=120)
            except Exception as e:  # connection reset, timeout, TLS
                err = e
            else:
                if r.status_code < 400:
                    return r
                err = RuntimeError(f"HTTP {r.status_code} for {url} {params or ''}")
                if r.status_code < 500 and r.status_code != 429:
                    raise err
            time.sleep(self.backoff * (attempt + 1))
        raise err


# ── parsing ─────────────────────────────────────────────────────

def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_page(page_html):
    """(stated total or None, [row dicts in served order])."""
    m = TOTAL_RE.search(page_html)
    total = int(m.group(1).replace(",", "")) if m else None
    rows = []
    body = page_html[page_html.find("<tbody"): page_html.find("</tbody>")]
    for tr in ROW_RE.findall(body):
        cells = {name: frag for name, frag in CELL_RE.findall(tr)}
        if "identification-number" not in cells:
            continue
        idcell = cells["identification-number"]
        holder = _text(cells.get("company-name", ""))
        href = HREF_RE.search(idcell)
        pdf_url = urljoin(BASE, html.unescape(href.group(1))) if href else None
        note = None
        n = WAIVER_NO_RE.search(_text(idcell))
        if not n and WAIVER_NO_RE.search(holder):
            # Holder and number cells swapped in the FAA's own table.
            n = WAIVER_NO_RE.search(holder)
            holder = re.sub(r"\s*\(pdf\)\s*$", "", _text(idcell))
            note = "holder and waiver number cells swapped in the listing"
        if not n and pdf_url:
            n = WAIVER_NO_RE.search(unquote(pdf_url.rsplit("/", 1)[-1]))
            note = "waiver number taken from the certificate file name"
        number = f"{n.group(1)}.{n.group(2)}-{n.group(3)}-{n.group(4)}" if n else _text(idcell)
        loc = _text(cells.get("location", ""))
        city, _, state = loc.rpartition(",")
        row = {
            "waiver_number": number,
            "issued": _text(cells.get("issue-date", "")) or None,
            "expires": _text(cells.get("expiration-date", "")) or None,
            "holder": holder,
            "city": city.strip() or None,
            "state": state.strip() or None,
            "regulation": _text(cells.get("waivered-regulation", "")) or None,
            "pdf_url": pdf_url,
        }
        if note:
            row["listing_note"] = note
        if not city:  # no comma: keep the whole cell as the city
            row["city"], row["state"] = (loc or None), None
        rows.append(row)
    return total, rows


def _page_through(client, params, seen, conflicts):
    """One pass over a query's pages. Adds rows to `seen`; returns (stated, pages, numbers served)."""
    stated, page, served = None, 0, set()
    while True:
        q = dict(params)
        if page:
            q["page"] = page
        total, rows = parse_page(client.get(LIST_URL, params=q or None).text)
        if total is not None:
            stated = total
        if not rows:
            break
        for row in rows:
            served.add(row["waiver_number"])
            prev = seen.get(row["waiver_number"])
            if prev is None:
                seen[row["waiver_number"]] = row
            elif prev != row and row not in conflicts:
                conflicts.append(row)
        page += 1
        if stated is not None and page * PAGE_SIZE >= stated:
            break
    return stated, page, served


def crawl_listing(client, max_passes=MAX_PASSES, fill_passes=FILL_PASSES, log=print):
    """Page through until every waiver is seen. Returns (rows by number, stats, conflicts).

    Plain paging skips rows (unstable order within a date), so after the plain
    passes stop gaining, each state seen is searched on its own: a smaller result
    set, re-paged until it serves as many unique rows as it states. A number
    listed twice with different fields keeps the first and counts a conflict."""
    seen, conflicts, stated, passes = {}, [], None, 0
    while passes < max_passes:
        passes += 1
        before = len(seen)
        total, pages, _ = _page_through(client, {}, seen, conflicts)
        stated = total if total is not None else stated
        gained = len(seen) - before
        log(f"pass {passes}: {pages} pages, +{gained} new, {len(seen)} unique of {stated} stated")
        if stated is not None and len(seen) >= stated:
            break
        if passes > 1 and gained == 0:
            break
    fill_queries = 0
    if stated is not None and len(seen) < stated:
        before = len(seen)
        by_state = {}
        for r in seen.values():
            if r.get("state"):
                by_state.setdefault(r["state"], set()).add(r.get("city") or "")
        for state in sorted(by_state):
            # Two-letter codes the search treats as stopwords (OR, IN) return an
            # empty page; search each city already seen in that state instead.
            terms = [state]
            got_any = False
            for term in terms:
                got = set()
                for _ in range(fill_passes):
                    fill_queries += 1
                    q_stated, _, served = _page_through(client, {"search_api_fulltext": term}, seen, conflicts)
                    got |= served
                    if q_stated is None or len(got) >= q_stated:
                        break
                got_any = got_any or bool(got)
            if not got_any:
                for city in sorted(c for c in by_state[state] if c):
                    fill_queries += 1
                    _page_through(client, {"search_api_fulltext": f"{city} {state}"}, seen, conflicts)
            log(f"fill {state}: {len(seen)} unique of {stated}")
            if len(seen) >= stated:
                break
        log(f"fill: {fill_queries} searches, +{len(seen) - before} new, {len(seen)} unique of {stated} stated")
    complete = stated is not None and len(seen) >= stated
    return seen, {"stated_total": stated, "unique": len(seen), "passes": passes,
                  "fill_queries": fill_queries, "complete": complete,
                  "conflicts": len(conflicts)}, conflicts


# ── agency link ─────────────────────────────────────────────────

def link_holder(holder, state, registry):
    """Registry entry for a waiver holder, or (None, reason). Role word + place
    name + the listing's state; 'City of X Police Department' → 'X'."""
    name = HOLDER_PREFIX_RE.sub("", (holder or "").replace("’", "'"))  # the list writes Sheriff’s
    parsed = parse_agency_name(name)
    if not parsed:
        return None, "unparsed"
    place, role, _, kind = parsed
    if not state:
        return None, "no state"
    cands = []
    for e in registry:
        geo = e.get("geo") or {}
        if e.get("agency_role") != role or (geo.get("name") or "").lower() != place.lower():
            continue
        if geo.get("state") != state or (geo.get("kind") and geo.get("kind") != kind):
            continue
        cands.append(e)
    if len(cands) == 1:
        return cands[0], "name+role+state"
    return None, f"{len(cands)} candidates"


def apply_link(rec, today, registry):
    if rec.get("match") == "manual":
        return None
    entry, basis = link_holder(rec.get("holder"), rec.get("state"), registry)
    if entry is None:
        if not rec.get("agency_id"):
            rec["match"] = None
        return None
    if entry["agency_id"] != rec.get("agency_id"):
        rec["agency_id"] = entry["agency_id"]
        rec["ori"] = list(entry.get("ori") or [])
        rec["match"] = basis
        ev = {"date": today, "event": "linked", "agency_id": entry["agency_id"], "basis": basis}
        rec["events"].append(ev)
        return ev
    return None


# ── store ───────────────────────────────────────────────────────

def record_path(data_dir, number):
    return data_dir / f"{SAFE_NAME_RE.sub('_', number)}.json"


def load_records(data_dir):
    out = {}
    for p in sorted(data_dir.glob("*.json")):
        rec = json.loads(p.read_text())
        out[rec["waiver_number"]] = rec
    return out


def save_record(data_dir, rec):
    p = record_path(data_dir, rec["waiver_number"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n")


def new_record(row, today):
    rec = {"waiver_number": row["waiver_number"]}
    rec.update({k: row[k] for k in LISTED_FIELDS})
    if row.get("listing_note"):
        rec["listing_note"] = row["listing_note"]
    rec.update({"first_seen": today, "removed": None, "agency_id": None, "ori": [],
                "match": None, "pdf": None, "events": [{"date": today, "event": "listed"}]})
    return rec


def merge(records, listed, *, today, complete, registry):
    """Apply one crawl's rows to the stored records. Returns {kind: [numbers]}."""
    touched = {"listed": [], "changed": [], "removed": [], "relisted": [], "linked": []}
    dirty = set()
    for number, row in listed.items():
        rec = records.get(number)
        if rec is None:
            rec = records[number] = new_record(row, today)
            touched["listed"].append(number)
            dirty.add(number)
        else:
            diff = {k: [rec.get(k), row[k]] for k in LISTED_FIELDS if rec.get(k) != row[k]}
            if diff:
                rec.update({k: row[k] for k in diff})
                rec["events"].append({"date": today, "event": "changed", "fields": diff})
                touched["changed"].append(number)
                dirty.add(number)
            if rec.get("removed"):
                rec["removed"] = None
                rec["events"].append({"date": today, "event": "relisted"})
                touched["relisted"].append(number)
                dirty.add(number)
        if apply_link(rec, today, registry):
            touched["linked"].append(number)
            dirty.add(number)
    if complete:
        for number, rec in records.items():
            if number not in listed and not rec.get("removed"):
                rec["removed"] = today
                rec["events"].append({"date": today, "event": "removed"})
                touched["removed"].append(number)
                dirty.add(number)
    return touched, dirty


def cmd_fetch(args, client=None, data_dir=DATA_DIR, today=None):
    client = client or Client(delay=args.delay)
    today = today or utc_today()
    listed, stats, conflicts = crawl_listing(client, max_passes=args.max_passes)
    if not listed:
        sys.exit("no rows parsed: page layout changed?")
    for c in conflicts:
        print(f"CONFLICT {c['waiver_number']}: listed twice with different fields; kept the first")
    records = load_records(data_dir)
    touched, dirty = merge(records, listed, today=today, complete=stats["complete"],
                           registry=load_registry())
    for number in sorted(dirty):
        save_record(data_dir, records[number])
    line = {"fetched": utc_now(), **stats, **{k: len(v) for k, v in touched.items()}}
    with open(data_dir / FETCHES_FILE, "a") as f:
        f.write(json.dumps(line, sort_keys=True) + "\n")
    print(json.dumps(line, sort_keys=True))
    if not stats["complete"]:
        print(f"INCOMPLETE: {stats['unique']} of {stats['stated_total']}; nothing marked removed")


def cmd_link(args, data_dir=DATA_DIR, today=None):
    """Re-link stored records against the current registry, without fetching."""
    today = today or utc_today()
    registry = load_registry()
    n = 0
    for rec in load_records(data_dir).values():
        if apply_link(rec, today, registry):
            save_record(data_dir, rec)
            n += 1
    print(f"{n} newly linked")


# ── certificate PDFs (local store, sha256 in git) ───────────────

def primary_checkout():
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(out).parent


def pdf_dir():
    env = os.environ.get("FAA_WAIVER_PDF_DIR")
    return Path(env) if env else primary_checkout() / ".claude" / "local_evidence" / "faa_waivers"


def cmd_pdf(args, client=None, data_dir=DATA_DIR, store=None, today=None):
    client = client or Client(delay=args.delay)
    store = store or pdf_dir()
    today = today or utc_today()
    records = load_records(data_dir)
    only = set(args.only or [])
    todo = [r for r in records.values()
            if r.get("pdf_url") and (not args.state or r.get("state") == args.state)
            and (not only or r["waiver_number"] in only)
            and (args.refetch or not r.get("pdf"))]
    print(f"{len(todo)} certificates to fetch into {store}")
    for rec in todo[: args.limit or None]:
        try:
            r = client.get(rec["pdf_url"])
        except Exception as e:
            print(f"FAIL {rec['waiver_number']}: {e}")
            continue
        data = r.content
        if not data.startswith(b"%PDF"):
            print(f"FAIL {rec['waiver_number']}: not a PDF ({r.headers.get('content-type')})")
            continue
        sha = hashlib.sha256(data).hexdigest()
        name = unquote(rec["pdf_url"].rsplit("/", 1)[-1])
        dest = store / SAFE_NAME_RE.sub("_", rec["waiver_number"]) / f"{sha[:12]}_{SAFE_NAME_RE.sub('_', name)}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_bytes(data)
        prev = rec.get("pdf")
        if not prev or prev.get("sha256") != sha:
            if prev:
                rec["events"].append({"date": today, "event": "pdf_changed", "from": prev["sha256"], "to": sha})
            rec["pdf"] = {"sha256": sha, "bytes": len(data), "fetched": today,
                          "last_modified": r.headers.get("last-modified")}
            save_record(data_dir, rec)
        print(f"OK {rec['waiver_number']} {sha[:12]} {len(data)}")
    if args.wayback:
        wayback_certificates(records, data_dir, state=args.state, only=set(args.only or []), limit=args.limit)


def _spn():
    """(submit, poll) from article_crawl's authenticated Save Page Now client.
    Needs IA_ACCESS_KEY / IA_SECRET_KEY in the environment."""
    import article_crawl
    if not article_crawl._ia_keys():
        sys.exit("--wayback needs IA_ACCESS_KEY and IA_SECRET_KEY in the environment")
    return article_crawl.wayback_submit, article_crawl.wayback_poll


class WaybackUnavailable(RuntimeError):
    """Save Page Now kept refusing (429 or no connection) after every backoff."""


class Wayback:
    """Gentle Save Page Now client: one capture at a time, at least
    `min_interval` seconds between submissions, status checks every
    `poll_interval` seconds (article_crawl's default of 3 s trips the Archive's
    limits), and a long backoff (5, 10, 15 minutes) on a 429 or a refused
    connection, whether on submit or on a status check. If it is still refusing after
    that, raise WaybackUnavailable so the run stops instead of moving on to
    the next URL. The Archive blocks an IP that keeps pushing."""

    def __init__(self, submit, poll, *, min_interval=WAYBACK_MIN_INTERVAL, backoff=WAYBACK_BACKOFF,
                 retries=3, job_timeout=180, poll_interval=WAYBACK_POLL_INTERVAL,
                 sleep=time.sleep, clock=time.monotonic):
        self.submit, self.poll = submit, poll
        self.min_interval, self.backoff, self.retries = min_interval, backoff, retries
        self.job_timeout, self.poll_interval = job_timeout, poll_interval
        self.sleep, self.clock = sleep, clock
        self._last = None

    def _pace(self):
        if self._last is not None:
            gap = self.min_interval - (self.clock() - self._last)
            if gap > 0:
                self.sleep(gap)
        self._last = self.clock()

    @staticmethod
    def _refused(res):
        err = str(res.get("wayback_error") or "")
        return "429" in err or "ConnectionError" in err or "Connection refused" in err

    def save(self, url):
        """One capture, start to finish. Returns the submit/poll result dict."""
        for attempt in range(self.retries + 1):
            self._pace()
            res = self.submit(url)
            if not self._refused(res):
                break
            if attempt == self.retries:
                raise WaybackUnavailable(f"{url}: {res.get('wayback_error')}")
            self.sleep(self.backoff * (attempt + 1))
        if res.get("wayback_job_id"):
            job = res["wayback_job_id"]
            res = self.poll(job, deadline=time.time() + self.job_timeout, poll_interval=self.poll_interval)
            if self._refused(res):
                # Status checks count against the same limits; a refused poll
                # means the Archive is pushing back, so wait before going on.
                self.sleep(self.backoff)
                res = self.poll(job, deadline=time.time() + self.job_timeout, poll_interval=self.poll_interval)
                if self._refused(res):
                    raise WaybackUnavailable(f"{url}: status check refused ({res.get('wayback_error')})")
        return res


def wayback_certificates(records, data_dir, *, state=None, only=None, limit=0, spn=None, wayback=None):
    """Save each certificate PDF not yet in the record's `wayback` to the Wayback
    Machine, so a third party holds a dated copy of what the FAA served."""
    wayback = wayback or Wayback(*(spn or _spn()))
    todo = [r for r in records.values()
            if r.get("pdf_url") and (not state or r.get("state") == state)
            and (not only or r["waiver_number"] in only) and not r.get("wayback")]
    todo = todo[: limit or None]
    print(f"wayback: {len(todo)} certificates to save")
    for rec in todo:
        try:
            res = wayback.save(rec["pdf_url"])
        except WaybackUnavailable as e:
            print(f"WAYBACK-STOP: {e}; {len(todo) - todo.index(rec)} left for the next run")
            return
        if res.get("wayback_url", "").startswith("https://web.archive.org/web/"):
            rec["wayback"] = {"url": res["wayback_url"], "timestamp": res.get("wayback_timestamp")}
            save_record(data_dir, rec)
            print(f"WAYBACK {rec['waiver_number']} {res['wayback_url']}")
        else:
            print(f"WAYBACK-FAIL {rec['waiver_number']}: {res.get('wayback_source')} {res.get('wayback_error') or res.get('wayback_url')}")


# ── report ──────────────────────────────────────────────────────

def cmd_report(args, data_dir=DATA_DIR):
    records = load_records(data_dir)
    rows = [r for r in records.values() if not args.state or r.get("state") == args.state]
    rows.sort(key=lambda r: (r.get("state") or "", r.get("issued") or "", r["waiver_number"]))
    for r in rows:
        print("\t".join(str(x or "") for x in (
            r["issued"], r["expires"], r["waiver_number"], r["holder"], r.get("city"),
            r.get("state"), r.get("agency_id"), "removed " + r["removed"] if r.get("removed") else "")))
    linked = sum(1 for r in rows if r.get("agency_id"))
    print(f"# {len(rows)} waivers, {linked} linked to a registry agency", file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="crawl the list and update the per-waiver records")
    f.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    f.add_argument("--max-passes", type=int, default=MAX_PASSES)
    sub.add_parser("link", help="re-link stored waivers to registry agencies (no fetch)")
    p = sub.add_parser("pdf", help="download certificate PDFs to the local store, record sha256")
    p.add_argument("--state", help="two-letter state (default: all)")
    p.add_argument("--only", nargs="+", metavar="NUMBER", help="only these waiver numbers")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--refetch", action="store_true", help="re-download and record a changed hash")
    p.add_argument("--wayback", action="store_true",
                   help="also save each certificate to the Wayback Machine (needs IA_ACCESS_KEY/IA_SECRET_KEY)")
    p.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    r = sub.add_parser("report", help="TSV of stored waivers")
    r.add_argument("--state")
    args = ap.parse_args(argv)
    {"fetch": cmd_fetch, "link": cmd_link, "pdf": cmd_pdf, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
