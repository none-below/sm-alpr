#!/usr/bin/env python3
"""Tests for the FAA Part 91 waivers-issued archiver (faa_waivers.py).

A fake FAA listing stands in for the Drupal view; everything lands in tmp_path.
Run with: uv run pytest tests/test_faa_waivers.py
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import faa_waivers as fw  # noqa: E402

REGISTRY = [
    {"agency_id": "smpd", "agency_role": "police", "ori": ["CA0410900"],
     "geo": {"kind": "place", "name": "San Mateo", "state": "CA"}},
    {"agency_id": "smcso", "agency_role": "sheriff", "ori": ["CA0410000"],
     "geo": {"kind": "county", "name": "San Mateo", "state": "CA"}},
    {"agency_id": "charleston-sc", "agency_role": "police", "ori": [],
     "geo": {"kind": "place", "name": "Charleston", "state": "SC"}},
    {"agency_id": "charleston-wv", "agency_role": "police", "ori": [],
     "geo": {"kind": "place", "name": "Charleston", "state": "WV"}},
]


def row_html(issued, holder, loc, number):
    slug = holder.replace(" ", "-")
    return f"""<tr>
<td headers="view-field-issue-date-table-column" class="views-field"><strong><time datetime="{issued}T12:00:00Z">{issued}</time> </strong></td>
<td headers="view-field-expiration-date-table-column" class="views-field"><time>2030-12-31</time></td>
<td headers="view-field-company-name-table-column" class="views-field">{holder} </td>
<td headers="view-field-location-table-column" class="views-field"><span>{loc.split(',')[0]},</span> <span>{loc.split(',')[1].strip()}</span></td>
<td headers="view-field-identification-number-table-column" class="views-field"><a href="/sites/faa.gov/files/{number.replace('.', '-')}-{slug}-CoW.pdf" target="_blank">{number} (pdf)</a></td>
<td headers="view-field-waivered-regulation-table-column" class="views-field">91.113</td>
</tr>"""


def page_html(rows, total):
    return (f'<div class="view-header">Displaying 1 - 25 of {total}</div>'
            f'<table class="table cols-6"><thead><tr><th>x</th></tr></thead><tbody>'
            + "".join(row_html(*r) for r in rows) + "</tbody></table>")


ROWS = [
    ("2026-12-15", "City of Charleston Police Department", "Charleston, SC", "91.113-2026-01524"),
    ("2026-12-14", "San Mateo Police Department", "San Mateo, CA", "91.113-2026-01400"),
    ("2026-12-14", "San Mateo County Sheriff’s Office", "Redwood City, CA", "91.113-2026-01401"),
    ("2026-12-14", "Woodside Fire Protection District", "Woodside, CA", "91.113-2026-01402"),
]


class Resp:
    def __init__(self, text=None, content=None, headers=None):
        self.status_code = 200
        self.text = text
        self.content = content
        self.headers = headers or {}


class FakeFAA:
    """Serves `pages` (lists of row tuples) in turn for each pass: passes[i][page]."""

    def __init__(self, passes, total, page_size=2, search=None):
        self.passes, self.total, self.calls = passes, total, 0
        self.pass_no = 0
        self.search = search or []  # rows a state search can return
        self.searches = []
        fw.PAGE_SIZE = page_size

    def get(self, url, params=None):
        if url.endswith(".pdf"):
            return Resp(content=b"%PDF-1.7 fake " + url.encode(), headers={"last-modified": "x"})
        params = params or {}
        page = params.get("page", 0)
        if "search_api_fulltext" in params:
            st = params["search_api_fulltext"]
            self.searches.append((st, page))
            if st in ("OR", "IN"):  # stopwords on the real site: empty page, no "Displaying"
                return Resp(text="<table><tbody></tbody></table>")
            hits = [r for r in self.search if r[2].endswith(", " + st) or r[2].replace(",", "") == st]
            chunk = hits[page * fw.PAGE_SIZE:(page + 1) * fw.PAGE_SIZE]
            return Resp(text=page_html(chunk, len(hits)))
        if page == 0 and self.calls:
            self.pass_no = min(self.pass_no + 1, len(self.passes) - 1)
        self.calls += 1
        pages = self.passes[self.pass_no]
        rows = pages[page] if page < len(pages) else []
        return Resp(text=page_html(rows, self.total))


def args(**kw):
    base = {"delay": 0, "max_passes": 8, "state": None, "limit": 0, "refetch": False, "wayback": False, "only": None}
    base.update(kw)
    return argparse.Namespace(**base)


def records(tmp):
    return {p.stem: json.loads(p.read_text()) for p in tmp.glob("*.json")}


def test_parse_page_fields():
    total, rows = fw.parse_page(page_html([ROWS[0], ROWS[2]], 2208))
    assert total == 2208
    assert rows[0] == {
        "waiver_number": "91.113-2026-01524", "issued": "2026-12-15", "expires": "2030-12-31",
        "holder": "City of Charleston Police Department", "city": "Charleston", "state": "SC",
        "regulation": "91.113",
        "pdf_url": "https://www.faa.gov/sites/faa.gov/files/91-113-2026-01524-City-of-Charleston-Police-Department-CoW.pdf",
    }
    assert rows[1]["holder"] == "San Mateo County Sheriff’s Office"


def test_unstable_paging_needs_a_second_pass(tmp_path):
    # Pass 1 repeats row 1 on page 2 and never shows row 2; pass 2 does.
    fake = FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[1], ROWS[3]]],
                    [[ROWS[0], ROWS[2]], [ROWS[1], ROWS[3]]]], total=4)
    seen, stats, conflicts = fw.crawl_listing(fake, log=lambda *_: None)
    assert set(seen) == {r[3] for r in ROWS}
    assert stats == {"stated_total": 4, "unique": 4, "passes": 2, "fill_queries": 0,
                     "complete": True, "conflicts": 0}


def test_state_search_fills_rows_paging_never_serves(tmp_path):
    # Plain paging never serves row 2 (SMCSO, CA); a CA search does. SC is never searched
    # because the crawl is complete once CA fills the gap.
    pages = [[ROWS[0], ROWS[1]], [ROWS[1], ROWS[3]]]
    fake = FakeFAA([pages, pages], total=4, search=ROWS)
    seen, stats, _ = fw.crawl_listing(fake, log=lambda *_: None)
    assert set(seen) == {r[3] for r in ROWS}
    assert stats["complete"] and stats["passes"] == 2 and stats["fill_queries"] == 1
    assert fake.searches == [("CA", 0), ("CA", 1)]


def test_incomplete_crawl_never_marks_removed(tmp_path):
    full = FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[2], ROWS[3]]]], total=4)
    fw.cmd_fetch(args(), client=full, data_dir=tmp_path, today="2026-12-17")
    # Next day: one row missing from every pass, stated total unchanged → incomplete.
    short = FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[2]]]], total=4)
    fw.cmd_fetch(args(max_passes=2), client=short, data_dir=tmp_path, today="2026-12-18")
    recs = records(tmp_path)
    assert recs["91.113-2026-01402"]["removed"] is None
    # A complete crawl without it (total dropped) marks it removed, once.
    gone = FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[2]]]], total=3)
    fw.cmd_fetch(args(), client=gone, data_dir=tmp_path, today="2026-12-19")
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[2]]]], total=3),
                 data_dir=tmp_path, today="2026-12-20")
    rec = records(tmp_path)["91.113-2026-01402"]
    assert rec["removed"] == "2026-12-19"
    assert [e["event"] for e in rec["events"]] == ["listed", "removed"]
    lines = (tmp_path / fw.FETCHES_FILE).read_text().splitlines()
    assert [json.loads(x)["complete"] for x in lines] == [True, False, True, True]


def test_links_and_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(fw, "load_registry", lambda: REGISTRY)
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[0], ROWS[1]], [ROWS[2], ROWS[3]]]], total=4),
                 data_dir=tmp_path, today="2026-12-17")
    recs = records(tmp_path)
    assert recs["91.113-2026-01524"]["agency_id"] == "charleston-sc"  # "City of" stripped, state from location
    assert recs["91.113-2026-01400"]["agency_id"] == "smpd"
    assert recs["91.113-2026-01401"]["agency_id"] == "smcso"  # sheriff → county, though the city is Redwood City
    assert recs["91.113-2026-01402"]["agency_id"] is None  # fire district: no role word
    # Expiry edited at the FAA → a changed event with old and new values; file untouched otherwise.
    edited = list(ROWS)
    fake = FakeFAA([[[edited[0], edited[1]], [edited[2], edited[3]]]], total=4)
    orig = fake.get

    def get(url, params=None):
        r = orig(url, params)
        if r.text:
            r.text = r.text.replace("2030-12-31", "2031-01-31", 1)
        return r
    fake.get = get
    fw.cmd_fetch(args(), client=fake, data_dir=tmp_path, today="2026-12-18")
    rec = records(tmp_path)["91.113-2026-01524"]
    assert rec["expires"] == "2031-01-31"
    assert rec["events"][-1] == {"date": "2026-12-18", "event": "changed",
                                 "fields": {"expires": ["2030-12-31", "2031-01-31"]}}
    assert records(tmp_path)["91.113-2026-01400"]["events"][-1]["event"] == "linked"


def test_manual_link_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(fw, "load_registry", lambda: REGISTRY)
    fake = FakeFAA([[[ROWS[3]]]], total=1)
    fw.cmd_fetch(args(), client=fake, data_dir=tmp_path, today="2026-12-17")
    p = tmp_path / "91.113-2026-01402.json"
    rec = json.loads(p.read_text())
    rec.update(agency_id="woodside-fire", match="manual")
    p.write_text(json.dumps(rec))
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[3]]]], total=1), data_dir=tmp_path, today="2026-12-18")
    assert json.loads(p.read_text())["agency_id"] == "woodside-fire"


def test_pdf_hash_recorded_bytes_kept_out_of_data_dir(tmp_path):
    data, store = tmp_path / "data", tmp_path / "store"
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[0], ROWS[1]]]], total=2), data_dir=data, today="2026-12-17")
    fw.cmd_pdf(args(state="CA"), client=FakeFAA([[]], total=0), data_dir=data, store=store, today="2026-12-17")
    recs = {r["waiver_number"]: r for r in records(data).values()}
    assert recs["91.113-2026-01524"]["pdf"] is None  # SC, filtered out
    pdf = recs["91.113-2026-01400"]["pdf"]
    blob = b"%PDF-1.7 fake " + recs["91.113-2026-01400"]["pdf_url"].encode()
    assert pdf["sha256"] == hashlib.sha256(blob).hexdigest() and pdf["bytes"] == len(blob)
    assert [p.read_bytes() for p in store.rglob("*.pdf")] == [blob]
    assert not list(data.rglob("*.pdf"))


class Clock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def sleep(self, n):
        self.sleeps.append(n)
        self.t += n

    def __call__(self):
        return self.t


def test_wayback_records_capture_and_skips_saved(tmp_path):
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[1], ROWS[2]]]], total=2), data_dir=tmp_path, today="2026-12-17")
    submitted = []

    def submit(url):
        submitted.append(url)
        if url.endswith("01400-San-Mateo-Police-Department-CoW.pdf"):
            return {"wayback_job_id": "j1", "wayback_source": "submitted"}
        return {"wayback_source": "submit-failed", "wayback_error": "HTTPError: 503"}

    def poll(job, deadline, poll_interval):
        assert poll_interval == fw.WAYBACK_POLL_INTERVAL
        return {"wayback_url": "https://web.archive.org/web/20261217000000/x", "wayback_timestamp": "20261217000000"}

    clock = Clock()
    wb = fw.Wayback(submit, poll, sleep=clock.sleep, clock=clock)
    fw.wayback_certificates(fw.load_records(tmp_path), tmp_path, state="CA", wayback=wb)
    saved = fw.load_records(tmp_path)
    assert saved["91.113-2026-01400"]["wayback"] == {"url": "https://web.archive.org/web/20261217000000/x",
                                                      "timestamp": "20261217000000"}
    assert "wayback" not in saved["91.113-2026-01401"]  # failed submit: retried next run
    assert clock.sleeps == [fw.WAYBACK_MIN_INTERVAL]  # paced between the two submissions
    fw.wayback_certificates(saved, tmp_path, state="CA", wayback=wb)
    assert len(submitted) == 3  # second run resubmits only the failure


def test_wayback_backs_off_then_stops_the_run(tmp_path):
    fw.cmd_fetch(args(), client=FakeFAA([[[ROWS[1], ROWS[2]]]], total=2), data_dir=tmp_path, today="2026-12-17")
    calls = []

    def submit(url):
        calls.append(url)
        return {"wayback_source": "submit-failed", "wayback_error": "ConnectionError: [Errno 61] Connection refused"}

    clock = Clock()
    wb = fw.Wayback(submit, lambda j, deadline, poll_interval: {}, sleep=clock.sleep, clock=clock)
    fw.wayback_certificates(fw.load_records(tmp_path), tmp_path, state="CA", wayback=wb)
    assert len(calls) == 4 and len(set(calls)) == 1  # never moved on to the second certificate
    backoffs = [s for s in clock.sleeps if s >= fw.WAYBACK_BACKOFF]
    assert backoffs == [300, 600, 900]


def test_wayback_429_then_success():
    calls = []

    def submit(url):
        calls.append(url)
        if len(calls) < 3:
            return {"wayback_source": "submit-failed", "wayback_error": "HTTPError: 429 Client Error"}
        return {"wayback_job_id": "j"}

    clock = Clock()
    wb = fw.Wayback(submit, lambda j, deadline, poll_interval: {"wayback_url": "https://web.archive.org/web/1/u"},
                    sleep=clock.sleep, clock=clock)
    assert wb.save("u")["wayback_url"].endswith("/u") and len(calls) == 3


def test_stopword_state_falls_back_to_city_searches():
    rows = [("2026-01-02", "Portland Police Bureau", "Portland, OR", "91.113-2026-00010"),
            ("2026-01-02", "Eugene Police Department", "Eugene, OR", "91.113-2026-00011"),
            ("2026-01-01", "Bend Police Department", "Bend, OR", "91.113-2026-00012")]
    pages = [[rows[0], rows[1]], [rows[1]]]  # Bend never served by paging
    hidden_by_city = rows + [("2026-01-01", "Bend Police Department", "Bend, OR", "91.113-2026-00012")]
    fake = FakeFAA([pages], total=3, search=hidden_by_city)
    seen, stats, _ = fw.crawl_listing(fake, log=lambda *_: None)
    # Bend is only reachable through a city search, and only cities already seen are tried,
    # so it stays missing: the crawl must say incomplete rather than claim the list is whole.
    assert ("OR", 0) in fake.searches and ("Eugene OR", 0) in fake.searches
    assert not stats["complete"] and stats["unique"] == 2


def test_number_variants_normalised():
    dashed = row_html("2025-08-06", "Schenectady Police Department", "Schenectady, NY", "91.113-2025-00001")
    dashed = dashed.replace(">91.113-2025-00001 (pdf)<", ">91-113-2025-00001 (pdf)<")
    swapped = row_html("2025-12-01", "Sandy Springs Police Department", "Sandy Springs, GA", "91.113-2025-00834")
    swapped = swapped.replace("Sandy Springs Police Department </td>", "91.113-2025-00834 </td>", 1)
    swapped = swapped.replace(">91.113-2025-00834 (pdf)<", ">Sandy Springs Police Department (pdf)<")
    html = f"<div>Displaying 1 - 2 of 2</div><table><tbody>{dashed}{swapped}</tbody></table>"
    _, rows = fw.parse_page(html)
    assert [r["waiver_number"] for r in rows] == ["91.113-2025-00001", "91.113-2025-00834"]
    assert rows[1]["holder"] == "Sandy Springs Police Department"
    assert rows[1]["listing_note"].startswith("holder and waiver number cells swapped")
    assert "listing_note" not in rows[0]


def test_wayback_refused_status_check_backs_off_then_stops():
    clock = Clock()
    polls = []

    def poll(job, deadline, poll_interval):
        polls.append(job)
        return {"wayback_source": "poll-failed", "wayback_error": "ConnectionError: Connection refused"}

    wb = fw.Wayback(lambda u: {"wayback_job_id": "j"}, poll, sleep=clock.sleep, clock=clock)
    try:
        wb.save("u")
    except fw.WaybackUnavailable:
        pass
    else:
        raise AssertionError("expected WaybackUnavailable")
    assert polls == ["j", "j"] and fw.WAYBACK_BACKOFF in clock.sleeps
