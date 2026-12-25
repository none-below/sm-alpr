#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 report builder (scripts/build_ab481_report.py)."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_store as store  # noqa: E402
import build_ab481_report as rep  # noqa: E402

CATALOG = {
    "a": {"manufacturer": "Acme", "model": "A", "kind": "aircraft"},
    "b": {"manufacturer": "Acme", "model": "B", "kind": "aircraft"},
    "d": {"manufacturer": "Acme", "model": "Dock", "kind": "dock"},
}
STATES = {"a": "approved", "b": "not_approved", "d": "not_approved"}
APPROVED = {"a": "2022-05-02"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("ab481")
    index = rep.build(out=out)
    return index, {p.stem: json.loads(p.read_text()) for p in out.glob("*.json") if p.stem != "index"}


@pytest.mark.parametrize("line,on,want", [
    ({"type": "a"}, "2023-01-01", "approved"),
    ({"type": "b"}, "2023-01-01", "not_approved"),
    ({"type": "a"}, "2022-02-01", "before"),       # in force, not yet approved
    ({"type": "b"}, "2020-06-01", "before"),       # before the law
    ({"type": None}, "2023-01-01", "unclear"),
    ({"type": None, "could_be": ["a", "b"]}, "2023-01-01", "unclear"),
    ({"type": None, "could_be": ["b"]}, "2023-01-01", "not_approved"),
    ({"type": None, "could_be": ["never-scored"]}, "2023-01-01", "not_approved"),
])
def test_line_state(line, on, want):
    assert rep.line_state(line, on, STATES, APPROVED) == want


def test_docks_are_not_drones():
    lines = [{"as_written": "A", "type": "a", "quantity": 2}, {"as_written": "dock", "type": "d", "quantity": 3}]
    air, docks = rep.units(lines, "2023-01-01", STATES, APPROVED, CATALOG)
    assert [u["n"] for u in air] == [2] and [u["n"] for u in docks] == [3]


@pytest.mark.parametrize("tally,want", [
    ({"met": 3}, "green"),
    ({"met": 3, "indeterminate": 1}, "yellow"),
    ({"met": 1, "not_met": 3}, "yellow"),
    ({"partial": 1}, "yellow"),
    ({"not_met": 2, "not_found": 1}, "red"),
    ({"not_met": 1, "indeterminate": 3}, "grey"),
    ({"not_met": 3, "indeterminate": 1}, "red"),
    ({"indeterminate": 1}, "grey"),
])
def test_color(tally, want):
    assert rep.color(Counter(tally)) == want


def test_report_scored_whole_and_per_model_counts_once():
    rec = {"results": [
        {"element": "q", "subject": {"id": "r1"}, "outcome": "partial"},
        {"element": "q", "subject": {"id": "r1", "type": "a"}, "outcome": "not_met"},
        {"element": "q", "subject": {"id": "r2", "type": "a"}, "outcome": "met"},
    ]}
    assert rep.checks(rec)["q"]["tally"] == {"partial": 1, "met": 1}


def test_san_mateo_counts(built):
    """The page's opening figures, against the numbers in the documents."""
    a = built[1]["san-mateo-pd"]
    points = {p["id"]: p for p in a["fleet"]["points"]}
    assert a["fleet"]["approved"]["total"] == 4  # Ordinance 2022-5, p. 8
    assert [points[f"report-cy{y}"]["total"] for y in (2022, 2023, 2024, 2025)] == [4, 7, 24, 24]
    # 2 Loki; "M3T/M2 Enterprise" x6; and M30, X10 x5, Mavic Mini x4, Avata x5, Neo
    assert points["report-cy2025"]["tally"] == {"approved": 2, "unclear": 6, "not_approved": 16}
    assert points["count-2023-03"]["tally"] == {"unstated": 4}
    assert a["checks"]["policy_approved"]["tally"] == {"met": 3, "not_met": 8, "indeterminate": 1}
    assert [(u["names"], u["n"]) for u in a["fleet"]["later"]] == [(["Skydio R10"], 5)]
    assert [y.get("days") for y in a["years"]] == [350, 322, 378, 364]
    x10 = next(m for m in a["models"] if m["id"] == "skydio-x10")
    assert (x10["last"]["what"], x10["last"]["n"]) == ("report", 5)


def test_every_cited_source_is_shipped(built):
    index, agencies = built
    assert {a["key"] for a in index["agencies"]} == set(agencies)
    elements = {e["id"] for e in index["elements"]}
    for key, a in agencies.items():
        assert {r["element"] for r in a["results"]} <= elements
        cited = set(re.findall(r'"source":"([^"]+)"', json.dumps(a, separators=(",", ":"))))
        assert cited <= set(a["sources"]), key
        for p in a["fleet"]["points"]:
            assert p["total"] == sum(p["tally"].values())
        for m in a["models"]:
            if m["photo"]:
                assert (ROOT / "docs" / m["photo"]["file"]).is_file(), m["id"]


def test_sections_list_exactly_the_documents_they_use(built):
    """Read back from the shipped data: whatever a section's data cites is in its list, and nothing else is."""
    data = {
        "drones": ["fleet"], "years": ["years"], "policy": ["policy_versions", "approval_events"], "meetings": ["timeline"],
        "flights": ["deployments", "flight_feed", "waivers"], "all": ["results"],
    }
    for key, a in built[1].items():
        ids = set(a["sources"]) | {s["id"] for s in a["searches"]}
        for section, parts in data.items():
            text = json.dumps([a[p] for p in parts])
            assert {i for i in ids if f'"{i}"' in text} == set(a["sections"][section]), (key, section)
        used = set().union(*a["sections"].values())
        assert used <= ids and set(a["sources"]) <= used, (key, set(a["sources"]) - used)
        for s in a["sources"].values():
            assert (ROOT / s["file"]).exists() and s["date"] and s["title"], s["id"]


def test_page_names_every_section():
    js = (ROOT / "docs" / "js" / "ab481_report.js").read_text()
    table = js[js.index("const SECTION = {"):]
    named = set(re.findall(r"(\w+): \"", table[:table.index("};")]))
    src = (ROOT / "scripts" / "build_ab481_report.py").read_text()
    block = src[src.index("    shown = {"):]
    assert named == set(re.findall(r'^        "(\w+)":', block[:block.index("\n    }")], re.M))
    for k in named - {"all"}:  # its findings each list their own evidence
        assert f'sourcesFor("{k}")' in js, k


def test_fixture_agencies_build(tmp_path):
    """The worked example uses every section, a missing report year and a contract town."""
    rubric = store.load_rubric()
    fixture = ROOT / "tests" / "fixtures" / "ab481"
    kw = {"rubric": rubric, "negatives": store.load_negatives(), "catalog": store.load_equipment(fixture), "waivers": {}}
    city, sheriff, town = (rep.build_agency(fixture / "agencies" / "example" / k, **kw)
                           for k in ("example-city-pd", "example-county-so", "example-town"))
    years = {y["year"]: y for y in city["years"]}
    assert years[2023]["submitted"] is None and years[2023]["checks"]["report_on_time"] == "not_met"
    assert years[2024]["submitted"] == "2025-04-21"
    assert city["checked"] == "2026-12-01"
    # The approval gives no quantity; the policy version it adopted does.
    assert "quantity" not in city["approval_events"][0]["equipment_approved"][0]
    assert (city["fleet"]["approved"]["total"], city["fleet"]["approved"]["uncounted"]) == (2, 0)
    assert sheriff["checked"] is None and sheriff["fleet"]["points"] == []
    assert set(town["checks"]) <= {e["id"] for e in rubric["elements"]}


def test_missing_quantity_is_not_zero():
    """An approval that lists a model with no number approves it; it doesn't approve none."""
    line = {"as_written": "A", "type": "a"}
    ev = {"id": "x", "adopted": "2022-05-02", "policy_version": "p", "equipment_approved": [line]}
    rec = {"approval_events": [ev], "policy_versions": [{"id": "p", "equipment_listed": [line]}],
           "results": [{"element": "policy_approved", "subject": {"type": "a"}, "outcome": "met"}]}
    f = rep.fleet(rec, CATALOG)
    assert (len(f["approved"]["units"]), f["approved"]["total"], f["approved"]["uncounted"]) == (1, 0, 1)
    ev.pop("equipment_approved")
    assert len(rep.fleet(rec, CATALOG)["approved"]["units"]) == 1


def test_page_has_analytics_and_csp():
    page = (ROOT / "docs" / "ab481_report.html").read_text()
    assert "Content-Security-Policy" in page and "gc.zgo.at/count.js" in page
    js = (ROOT / "docs" / "js" / "ab481_report.js").read_text()
    for state in ("approved", "not_approved", "unclear", "unstated", "before"):
        assert f'id="u-{state}"' in page and re.search(rf"^    {state}: ", js, re.M), state
