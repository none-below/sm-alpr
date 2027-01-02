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
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_calendar as cal  # noqa: E402
import ab481_findings as fnd  # noqa: E402
import ab481_law_view as law_view  # noqa: E402
import ab481_pages as pages  # noqa: E402
import ab481_store as store  # noqa: E402
import build_ab481_report as rep  # noqa: E402
from ab481_thumbnail import CANVAS, thumbnail  # noqa: E402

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


def _over(rows, listed, states=STATES):
    air = [{"n": n, "models": models, "state": state} for n, models, state in rows]
    rep.mark_over(air, [{"type": k, "quantity": q} for k, q in listed.items()], states, CATALOG)
    return [u.get("over", 0) for u in air]


@pytest.mark.parametrize("rows,listed,want", [
    ([(16, ["a"], "approved")], {"a": 4}, [12]),
    ([(16, [], "unstated")], {"a": 4}, [12]),                                      # whatever they are, 12 don't fit
    ([(4, [], "unstated")], {"a": 4}, [0]),
    ([(6, ["a", "b"], "unclear")], {"a": 1}, [5]),
    ([(2, [], "unstated"), (3, ["a"], "approved")], {"a": 4}, [1, 0]),             # named drones take their places first
    ([(5, ["b"], "not_approved"), (4, [], "unstated")], {"a": 4}, [0, 0]),         # an unapproved model uses no place
    ([(9, ["a"], "approved")], {"a": None}, [0]),                                  # no number approved, no limit
    ([(9, [], "unstated")], {}, [0]),                                              # nothing approved yet
    ([(9, [], "unstated")], {"a": 4, "d": 3}, [5]),                                # a dock is not room for a drone
    ([(3, ["a"], "before")], {"a": 1}, [0]),
])
def test_drones_over_the_number_approved(rows, listed, want):
    assert _over(rows, listed) == want


def test_a_model_that_may_be_a_listed_one_takes_any_place():
    assert _over([(1, ["b"], "unclear"), (2, ["a"], "approved")], {"a": 3}, {"a": "approved", "b": "unclear"}) == [0, 0]
    assert _over([(2, ["b"], "unclear"), (2, ["a"], "approved")], {"a": 3}, {"a": "approved", "b": "unclear"}) == [1, 0]


@pytest.mark.parametrize("tally,want", [
    ({"met": 3}, "green"),
    ({"met": 3, "indeterminate": 1}, "yellow"),
    ({"met": 1, "not_met": 3}, "yellow"),
    ({"partial": 1}, "yellow"),
    ({"not_met": 2, "not_found": 1}, "red"),
    ({"not_met": 1, "indeterminate": 3}, "grey"),
    ({"not_met": 3, "indeterminate": 1}, "red"),
    ({"indeterminate": 1}, "grey"),
    ({"incorrect": 2}, "ring"),
    ({"incorrect": 1, "not_met": 1}, "ring"),
    ({"incorrect": 1, "not_met": 2}, "red"),
    ({"incorrect": 1, "indeterminate": 1}, "grey"),
    ({"incorrect": 3, "partial": 1}, "yellow"),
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
    # 2 Loki; "M3T/M2 Enterprise" x6, when 1 M2 Enterprise was approved; and M30, X10 x5, Mavic Mini x4, Avata x5, Neo
    assert points["report-cy2025"]["tally"] == {"approved": 2, "unclear": 1, "over": 5, "not_approved": 16}
    assert points["count-2023-03"]["tally"] == {"unstated": 4}
    sixteen = next(p for p in a["fleet"]["points"] if p["total"] == 16)
    assert sixteen["tally"] == {"unstated": 4, "over": 12}  # no models named, but only 4 drones were approved
    # The Matrice 300 isn't on the list. The Matrice 210 is, but it's another model number (decision type_is_model).
    assert a["checks"]["policy_approved"]["tally"] == {"met": 3, "not_met": 9}
    assert [(u["names"], u["n"]) for u in a["fleet"]["later"]] == [(["Skydio R10"], 5)]
    assert [y.get("days") for y in a["years"]] == [350, 322, 378, 364]
    x10 = next(m for m in a["models"] if m["id"] == "skydio-x10")
    assert (x10["last"]["what"], x10["last"]["n"]) == ("report", 5)


def test_a_model_on_no_approved_list_is_marked_not_approved():
    assert rep.line_state({"type": "c"}, "2023-01-01", {"c": rep.STATE["incorrect"]}, APPROVED) == "not_approved"
    assert rep.line_state({"type": "c"}, "2023-01-01", {}, APPROVED) == "not_approved"


def test_another_agencys_drones_and_a_dropped_model_are_marked():
    mark = lambda ln, **kw: rep.line_state({"type": "a", **ln}, "2023-01-01", STATES, APPROVED, **kw)  # noqa: E731
    swat, mine = {("a", "SWAT"): "2022-05-02"}, {("a", None): "2022-05-02"}
    assert mark({}, by_owner=swat) == "theirs"                 # the list has it, but as someone else's
    assert mark({"owner": "SWAT"}, by_owner=swat) == "approved"
    assert mark({"owner": "SWAT"}, by_owner=mine) == "theirs"  # and the other way around
    assert mark({}, by_owner=mine) == "approved"
    assert mark({}, gone={"a"}) == "dropped"


def test_an_agencys_own_drones_take_no_place_from_another_agencys():
    air = [{"n": 2, "models": ["a"], "state": "approved"}, {"n": 2, "models": ["a"], "state": "approved", "owner": "SWAT"}]
    rep.mark_over(air, [{"type": "a", "quantity": 1}, {"type": "a", "quantity": 5, "owner": "SWAT"}], STATES, CATALOG)
    assert [u.get("over", 0) for u in air] == [1, 0]


def _fleet(**more):
    return rep.fleet({
        "agency": {"governing_body": {"name": "Council"}}, "sources": [], "meetings": [{"id": "m", "date": "2023-05-02"}],
        "policy_versions": [{"id": "p", "stage": "adopted", "equipment_total": 11, "sources": [{"source": "policy"}],
                             "equipment_listed": [{"as_written": "A", "type": "a"}, {"as_written": "B", "type": "b"}]}],
        "approval_events": [{"id": "ok", "adopted": "2022-05-02", "policy_version": "p", "sources": [{"source": "policy"}]}],
        **more}, CATALOG)


def test_one_number_for_all_the_approved_models():
    f = _fleet()
    assert (f["approved"]["total"], f["approved"]["uncounted"], f["approved"]["together"]) == (11, 0, True)
    assert [u["n"] for u in f["approved"]["units"]] == [None, None]
    # The same when only some of the models share a count.
    f = _fleet(policy_versions=[{"id": "p", "stage": "adopted", "equipment_total": 5, "sources": [{"source": "policy"}],
                                 "equipment_listed": [{"as_written": "A", "type": "a"}, {"as_written": "B", "type": "b", "quantity": 3}]}])
    assert f["approved"]["total"] == 5


def _shared(owner, n, *models):
    return [{"as_written": m, "type": m, "quantity_together": n, **({"owner": owner} if owner else {})} for m in models]


def test_other_agencies_drones_are_counted_apart():
    """The list has two of the agency's own, and one number for each neighbor's models."""
    own = {"as_written": "A", "type": "a", "quantity": 2}
    f = _fleet(
        policy_versions=[{"id": "p", "stage": "adopted", "sources": [{"source": "policy"}],
                          "equipment_listed": [own, *_shared("Bay PD", 3, "a", "b")]}],
        annual_reports=[{"id": "r", "year": 2022, "submitted": {"meeting": "m"}, "sources": [{"source": "report"}],
                         "equipment_reported": [own, *_shared("Bay PD", 5, "a", "b"), *_shared("Cove PD", 7, "a", "b")]}])
    assert f["mixed"] and (f["approved"]["total"], f["approved"]["uncounted"]) == (5, 0)
    assert (f["approved"]["own"]["total"], [(o["owner"], o["total"]) for o in f["approved"]["others"]]) == (2, [("Bay PD", 3)])
    report = next(p for p in f["points"] if p["what"] == "report")
    assert (report["total"], report["own"]["tally"]) == (14, {"approved": 2})
    # Only Bay PD's are on the list. The same models are there, but not as Cove PD's.
    assert [(o["owner"], o["tally"]) for o in report["others"]] == [("Bay PD", {"approved": 5}), ("Cove PD", {"theirs": 7})]


def test_a_list_of_only_another_agencys_drones_is_not_mixed():
    f = _fleet(policy_versions=[{"id": "p", "stage": "adopted", "sources": [{"source": "policy"}],
                                 "equipment_listed": _shared("Bay PD", 3, "a", "b")}])
    assert "mixed" not in f and "own" not in f["approved"] and f["approved"]["total"] == 3


def test_its_own_drones_are_counted_apart_when_the_list_has_only_another_agencys():
    """The approved list has only a neighbor's drones, and a report has some of the agency's own."""
    report = lambda *lines: _fleet(
        policy_versions=[{"id": "p", "stage": "adopted", "sources": [{"source": "policy"}], "equipment_listed": _shared("Bay PD", 3, "a", "b")}],
        annual_reports=[{"id": "r", "year": 2022, "submitted": {"meeting": "m"}, "sources": [{"source": "report"}],
                         "equipment_reported": [*_shared("Bay PD", 3, "a", "b"), *lines]}])
    f = report({"as_written": "A", "type": "a", "quantity": 2})
    assert f["mixed"] and f["approved"]["own"]["total"] == 0
    assert next(p for p in f["points"] if p["what"] == "report")["own"]["total"] == 2
    assert "mixed" not in report()
    # A drone of its own with no model named can't take a place approved for the neighbor's.
    f = report({"as_written": "drones", "type": None, "quantity": 5})
    assert next(p for p in f["points"] if p["what"] == "report")["own"]["tally"] == {"not_approved": 5}


def test_models_that_share_a_count_but_not_a_status():
    air = [{"n": None, "together": 3, "state": s} for s in ("approved", "not_approved")]
    assert rep.count_up(air) == {"total": 3, "uncounted": 0, "tally": {"unclear": 3}}


def test_what_a_report_wants_is_counted_apart():
    f = _fleet(annual_reports=[{
        "id": "r", "year": 2022, "titled": 2023, "submitted": {"meeting": "m"}, "sources": [{"source": "report"}],
        "equipment_reported": [{"as_written": "(2) A", "type": "a", "quantity": 2},
                               {"as_written": "(5) B", "type": "b", "quantity_sought": 5}]}])
    has, wants = f["points"][1:]
    assert (has["what"], has["total"], wants["what"], wants["total"]) == ("report", 2, "plans", 5)
    assert f["latest"] == "r" and wants["report"] == "r" and wants["titled"] == 2023


def test_a_plan_says_what_became_of_its_agenda_item():
    plan = {"id": "q", "date": "2023-05-02", "says": "plans", "covers": "part", "sources": [{"source": "memo"}],
            "equipment": [{"as_written": "B", "type": "b", "quantity": 4}, {"as_written": "A", "type": "a", "quantity": 2, "owner": "Bay PD"}]}
    items = [{"item": "5", "title": "Contract", "action": "tabled", "sources": ["memo"]}]
    f = _fleet(equipment_counts=[plan], meetings=[{"id": "m", "date": "2023-05-16", "items": items}])
    p = f["points"][-1]
    assert (p["action"], p["agenda"], p["own"]["total"]) == ("tabled", "2023-05-16", 4)  # the page says how many of its own it asked for, and when
    assert "action" not in _fleet(equipment_counts=[plan])["points"][-1]
    # It came back and was voted down, which only the minutes say. The last meeting counts, and so do drones it got after that.
    back = {"id": "later", "date": "2023-06-06", "items": [{"item": "7", "title": "Contract", "action": "voted_down"}]}
    again = {"equipment_counts": [{**plan, "meeting": "later", "item": "7"}], "meetings": [{"id": "m", "date": "2023-05-16", "items": items}, back]}
    p = _fleet(**again)["points"][-1]
    assert (p["action"], p["agenda"], "since" in p) == ("voted_down", "2023-06-06", False)
    order = lambda on: {"id": "buy", "kind": "purchase", "date": on, "equipment": [{"as_written": "B", "type": "b", "quantity": 4}], "sources": [{"source": "invoice"}]}
    assert ["since" in _fleet(**again, equipment_events=[order(on)])["points"][-1] for on in ("2023-06-05", "2023-06-06")] == [False, True]


def test_sheriff_page(built):
    """The first report was late. The County hasn't renewed since 10/7/2025."""
    a = built[1]["san-mateo-county-so"]
    points = {p["id"]: p for p in a["fleet"]["points"]}
    assert a["fleet"]["approved"]["total"] == 11
    assert [points[f"report-{y}"]["total"] for y in range(2023, 2027)] == [11, 17, 17, 20]
    assert points["report-2026-sought"]["total"] == 65
    assert points["plan-2026-12"]["action"] == "tabled"
    assert [(y["titled"], (y.get("vote") or {}).get("late")) for y in a["years"]] == [(2023, 0), (2024, 0), (2025, 0), (2026, None)]
    assert [y["checks"]["report_on_time"] for y in a["years"]] == ["not_met", "met", "met", "not_due"]
    # Not due until 12/31/2026, so it is neither missing nor a pass.
    assert a["checks"]["report_on_time"] == {"tally": {"not_met": 1, "met": 2, "not_due": 1}, "color": "yellow", "due": "2026-12-31"}
    assert a["checks"]["renewal_vote"] == {"tally": {"met": 3, "not_due": 1}, "color": "green", "due": "2026-12-31"}
    state = {m["id"]: m["state"] for m in a["models"]}
    assert (state["dji-matrice-300-rtk"], state["dji-avata"], state["skydio-f10"]) == ("approved", "not_approved", "not_approved")


def test_foster_city_page(built):
    """The approved list is all another agency's, and its own drones never came to a vote."""
    page = built[1]["foster-city-pd"]
    f = page["fleet"]
    assert (f["approved"]["total"], len(f["approved"]["units"])) == (24, 7)
    assert {u["owner"] for u in f["approved"]["units"]} == {"the North Central Regional SWAT team (NCR SWAT)"}
    assert [p["total"] for p in f["points"] if p["what"] == "approval"] == [4, 7, 24, 24]
    last = next(p for p in f["points"] if p["id"] == f["latest"])
    assert (last["total"], last["tally"]["dropped"]) == (4, 1)
    plan = next(p for p in f["points"] if p.get("action"))
    assert (plan["total"], plan["action"], plan["tally"]) == (3, "pulled", {"theirs": 2, "not_approved": 1})
    assert {m["id"] for m in page["models"] if m["state"] == "dropped"} == {"dji-matrice-210", "dji-matrice-300-rtk"}
    # A report with it was behind a vote to renew, and it isn't in the policy.
    thermal = next(m for m in page["models"] if m["id"] == "dji-mavic-3-thermal")
    assert thermal["state"] == "not_approved"


def test_daly_city_page(built):
    """The Council approved one model with the policy, and voted three times to buy others."""
    page = built[1]["daly-city-pd"]
    assert page["fleet"]["approved"]["total"] == 2
    assert {m["id"] for m in page["models"] if m["state"] == "approved"} == {"dji-phantom-4-pro-v2"}
    assert {m["id"] for m in page["models"] if m["state"] == "not_approved"} == {t for r in page["results"] if r["element"] == "policy_approved" and r["outcome"] == "incorrect" for t in [r["subject"]["type"]]}
    assert page["checks"]["policy_approved"]["tally"] == {"met": 1, "incorrect": 6}
    assert [a["adopted"] for a in page["approval_events"] if a.get("kind") == "purchase"] == ["2023-10-23", "2025-06-23", "2026-07-13"]
    # On the timeline those votes are purchases, not approvals of the rules.
    assert {t["date"] for t in page["timeline"] if t["kind"] == "approval"}.isdisjoint({"2023-10-23", "2025-06-23", "2026-07-13"})


def test_the_list_of_meetings_has_what_was_bought_at_each():
    """A price quote or a grant isn't a purchase, an item that didn't pass bought nothing, and an order belongs to its own item."""
    def bought(*events, **item):
        meeting = {"id": "m", "date": "2025-08-04", "body": "City Council", "type": "regular", "items": [{"item": "7", "title": "Drones", "sources": ["staff"], **item}, {"item": "8", "title": "Tasers"}]}
        order = lambda e: {"id": "buy", "kind": "contract", "meeting": "m", "sources": [{"source": "contract"}], **e}
        return {t["item"]: [p["kind"] for p in t.get("purchases", [])] for t in rep.timeline({"meetings": [meeting], "equipment_events": [order(e) for e in events]})}
    assert bought({"item": "7"}) == bought({"sources": [{"source": "contract"}, {"source": "staff"}]}) == {"7": ["contract"], "8": []}
    assert bought({"kind": "donation", "item": "8"}) == {"7": [], "8": ["donation"]}
    assert bought({}) == {"7": ["contract"], "8": ["contract"]}  # nothing says which
    for kind in ("quote", "grant", "rfp"):
        assert bought({"kind": kind, "item": "7"}) == {"7": [], "8": []}
    assert bought({"item": "7"}, action="voted_down") == {"7": [], "8": []}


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


def test_the_list_of_agencies_counts_other_agencies_drones_apart():
    own, theirs = {"total": 2, "uncounted": 0}, {"owner": "a neighbor", "total": 7, "uncounted": 1}
    assert rep.tally({"total": 2, "uncounted": 0, "date": "2025-01-01"}) == own
    mixed = {"total": 9, "uncounted": 1, "own": own | {"tally": {"approved": 2}}, "others": [theirs]}
    assert rep.tally(mixed) == own | {"others": [{"total": 7, "uncounted": 1}]}
    # When none of them is its own, the page doesn't count them as if they were.
    borrowed = {"total": 4, "uncounted": 0, "units": [{"n": 4, "owner": "a SWAT team"}]}
    assert rep.tally(borrowed) == {"total": 0, "uncounted": 0, "others": [{"total": 4, "uncounted": 0}]}
    assert rep.tally({**borrowed, "units": [{"n": 2, "owner": "a SWAT team"}, {"n": 2}]}) == {"total": 4, "uncounted": 0}


def test_an_answer_that_rests_on_one_price_quote_says_so():
    found = lambda *kinds: rep.checks({"results": [{"element": "acquisition_after_approval", "subject": {"id": str(n)}, "outcome": "not_met", "facts": {"kind": k}} for n, k in enumerate(kinds)]})
    assert found("quote")["acquisition_after_approval"]["only"] == "quote"
    assert "only" not in found("contract")["acquisition_after_approval"] and "only" not in found("quote", "contract")["acquisition_after_approval"]


def test_sections_list_exactly_the_documents_they_use(built):
    """Read back from the shipped data: whatever a section's data cites is in its list, and nothing else is."""
    data = {
        "drones": ["fleet"], "years": ["years", "next"], "policy": ["policy_versions", "approval_events"], "meetings": ["timeline"],
        "flights": ["approved_uses", "deployments", "flight_feed", "waivers"], "all": ["results"],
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


def test_approved_uses(built):
    """The flights section sets the approved uses beside the flight log, in the policy's words."""
    a = built[1]["san-mateo-pd"]
    u = a["approved_uses"]
    assert (u["adopted"], len(u["uses"]), u["open_ended"]) == ("2022-05-02", 9, "may include but are not limited to")
    assert "2022-05-02-ordinance-2022-5" in a["sections"]["flights"]

    def policy(pid, use, category="c1"):
        return {"id": pid, "authorized_uses": [{"category": category, "uses": [use], "text": []}]}
    rec = {"policy_versions": [policy("old", "x"), policy("new", "y"), policy("draft", "z"), policy("rifles", "w", "c10")],
           "approval_events": [{"id": "2", "adopted": "2024-01-01", "policy_version": "new"},
                               {"id": "1", "adopted": "2022-01-01", "policy_version": "old"},
                               {"id": "3", "adopted": "2025-01-01", "policy_version": "rifles"}]}
    assert rep.approved_uses(rec)["uses"] == ["y"]  # the newest approval that covers drones, never a draft
    assert rep.approved_uses({}) is None


def test_missing_quantity_is_not_zero():
    """An approval that lists a model with no number approves it; it doesn't approve none."""
    line = {"as_written": "A", "type": "a"}
    ev = {"id": "x", "adopted": "2022-05-02", "policy_version": "p", "equipment_approved": [line]}
    rec = {"agency": {"governing_body": {"name": "Council"}}, "approval_events": [ev], "policy_versions": [{"id": "p", "equipment_listed": [line]}],
           "results": [{"element": "policy_approved", "subject": {"type": "a"}, "outcome": "met"}]}
    f = rep.fleet(rec, CATALOG)
    assert (len(f["approved"]["units"]), f["approved"]["total"], f["approved"]["uncounted"]) == (1, 0, 1)
    ev.pop("equipment_approved")
    assert len(rep.fleet(rec, CATALOG)["approved"]["units"]) == 1


def test_page_has_analytics_and_csp():
    page = (ROOT / "docs" / "ab481_report.html").read_text()
    assert "Content-Security-Policy" in page and "gc.zgo.at/count.js" in page
    js = (ROOT / "docs" / "js" / "ab481_report.js").read_text()
    for state in ("approved", "over", "dropped", "theirs", "not_approved", "unclear", "unstated", "before"):
        assert f'id="b-{state}"' in page and re.search(rf"^    {state}: ", js, re.M), state


def test_quoted_statute_is_word_for_word(built):
    """The page shows the law's own words beside each headline question."""
    law = next((ROOT / "assets" / "ab481" / "law").glob("gov_7070-7075_*.txt")).read_text()
    quoted = [e for e in built[0]["elements"] if "statute" in e]
    assert {e["id"] for e in quoted} >= set(built[0]["headline"])
    for e in quoted:
        section = re.match(r"§ (\d+)", e["cite"])[1]
        text = law.split(f"§ {section}\n")[1].split("\n§ ")[0]
        at = 0
        for part in e["statute"].split("…"):
            assert (at := text.find(part.strip(), at)) >= 0, (e["id"], part)


LAW = rep.load_law()


def test_every_cite_shows_the_law(built):
    """Pointing at any Gov. Code link shows that paragraph."""
    law = built[0]["law"]
    js = (ROOT / "docs" / "js" / "ab481_report.js").read_text()
    assert set(re.findall(r'lawLink\("([^"]+)"\)', js)) <= set(law)
    for cite, lines in law.items():
        assert lines and all(len(x) > 25 for x in lines), cite


@pytest.mark.parametrize("cite,starts", [
    ("§ 7070(d)(1)", ["§ 7070(d) “Military equipment use policy” means", "(1) A description of each type"]),
    ("§ 7070(d)(1), (f)", ["§ 7070(d) “Military equipment use policy” means", "(1) A description of each type", "§ 7070(f) “Type” means each item"]),
    ("§ 7072(a)(5)", ["§ 7072(a) … The annual military equipment report shall", "(5) The quantity possessed"]),
    ("§ 7071(a)(1)(A)–(C), (F)", ["§ 7071(a)(1) A law enforcement agency shall", "(A) Req", "(B) Seek", "(C) Acq", "(F) Sol"]),
    ("§ 7071(a)(1), (c)", ["§ 7071(a)(1) A law enforcement agency shall", "§ 7071(c) The governing body shall consider"]),
    ("§ 7071(b), (d)(2); § 7072(a)", ["§ 7071(b) In seeking", "§ 7071(d)(2) In order to", "§ 7072(a) A law enforcement"]),
])
def test_law_text(cite, starts):
    got = rep.law_text(cite, LAW)
    assert len(got) == len(starts) and all(g.startswith(s) for g, s in zip(got, starts)), got


def test_each_model_cites_the_definition_of_type():
    """The law says "type" where the page says "model", so those checks also cite § 7070(f)."""
    rubric = json.loads((ROOT / "assets" / "ab481" / "rubric.json").read_text())
    checked = 0
    for e in rubric["elements"]:
        if e["tier"] != "requirement" or not (e.get("per_type") or "model" in e["label"]):
            continue
        said = [x for x in rep.law_text(e["cite"], LAW) if not x.startswith("§ 7070(f)")]
        if any(re.search(r"\btype\b", x) for x in said):
            assert re.search(r"§ 7070(\(d\)\(\d\), )?\(f\)$", e["cite"]), e["id"]
            checked += 1
    assert checked


def test_every_check_is_a_question_in_plain_words(built):
    """The page is for someone who has never heard of AB 481."""
    jargon = re.compile(r"\b(UAS|governing body|type 1|subdivision|instrument|element|adopted policy|in the policy|named since)\b|§", re.I)
    for e in built[0]["elements"]:
        assert e["label"].endswith("?") != (e["tier"] == "flag"), e["id"]  # a flag is a sign to look at, not a question
        # The law view puts it at the top of a note of its own, with nothing above it to say what "it" is.
        assert not re.match(r"\w+ (it|they|them)\b", e["label"]), e["id"]
        assert e["explain"].endswith("."), e["id"]
        text = f"{e['label']} {e['explain']}".replace("{body}", "City Council")
        assert not jargon.search(text) and "{" not in text, (e["id"], text)


# --- the law view -------------------------------------------------------------

STATUTE = next((ROOT / "assets" / "ab481" / "law").glob("gov_7070-7075_*.txt")).read_text()
VIEW = json.loads((ROOT / "assets" / "ab481" / "law_view.json").read_text())
ELEMENTS = json.loads((ROOT / "assets" / "ab481" / "rubric.json").read_text())["elements"]


def _plain(parts, cut=None):
    """A line's words. cut: what to show for words left out, instead of the words."""
    return "".join(p if isinstance(p, str) else p[0] if isinstance(p, list) else cut or p["cut"] for p in parts)


def _marks(parts):
    return [(spec, p[0]) for p in parts if isinstance(p, list) for spec in p[1]]


def test_law_view_is_word_for_word(built):
    view = built[0]["law_view"]
    # The whole law, uncut: every line of our copy, in order, but § 7073, on state agencies.
    body = STATUTE.replace("\xa0", " ").split("§ 7070\n")[1]
    body = body.split("\n§ 7073\n")[0] + "\n§ 7074\n" + body.split("\n§ 7074\n")[1]
    lines = [x for x in body.splitlines() if x and not re.match(r"§ \d+$|\[", x)]
    assert [re.sub(r"^(\(\w+\) )*", "", x) for x in lines] == [_plain(p["parts"]) for p in view["full"]]
    # The short view: each stretch between cuts is in its paragraph, and marks the same words.
    for g in view["groups"]:
        for ln in (ln for p in g["passages"] for ln in p):
            whole, at = view["full"][ln["i"]], 0
            assert whole["at"] == ln["at"]
            for words in filter(None, (x.strip() for x in _plain(ln["parts"], "…").split("…"))):
                at = _plain(whole["parts"]).index(words, at) + len(words)
            # Opening every … gives the paragraph back.
            assert _plain(ln["parts"]) == _plain(whole["parts"])
            assert all(p["cut"].strip() for p in ln["parts"] if isinstance(p, dict))
            assert set(_marks(ln["parts"])) <= set(_marks(whole["parts"]))


def test_a_list_cut_short_says_what_comes_after(built):
    """The short view can open every line of a list it shows part of: (G), after (F), is one."""
    view = built[0]["law_view"]
    full, seen = view["full"], {}
    for lines in (p for g in view["groups"] for p in g["passages"]):
        last = lines[-1]
        seen[lines[0]["at"]] = [p["name"] for p in full[last["i"] + 1:last["end"]]]
        if lines[0].get("lead"):
            under = [i for i, p in enumerate(full) if p["at"].startswith(lines[0]["at"]) and p["at"] != lines[0]["at"]]
            assert last["end"] > max(under), lines[0]["at"]
    assert seen["7071(a)(1)"] == ["(G)"] and seen["7071(d)(1)"] == [] and seen["7071(b)"] == []


def test_every_check_has_its_words_in_the_law(built):
    view = built[0]["law_view"]
    want = {e["id"] for e in ELEMENTS if e["tier"] in ("requirement", "flag")}
    short = [m for g in view["groups"] for p in g["passages"] for ln in p for m in _marks(ln["parts"])]
    for marks in (short, [m for p in view["full"] for m in _marks(p["parts"])]):
        assert {spec.split("@")[0] for spec, _ in marks} == want
    # A price quote is (F), money or gifts (B), and a purchase (C).
    at = {k: p["at"] for p in view["full"] for spec, _ in _marks(p["parts"]) if "@" in spec for k in spec.split("@")[1].split("+")}
    assert set(at) == fnd.SEEKING
    assert [at[k][-3:] for k in ("2576a_request", "donation", "purchase", "quote")] == ["(A)", "(B)", "(C)", "(F)"]


@pytest.mark.parametrize("old,new,error", [
    ("Within 30 days", "Within 60 days", "not in the statute"),
    ("[[community_meeting|Within 30 days]]", "Within 30 days", "not marked in the law"),
    ("[[community_meeting|", "[[renewal_vote|", "marked twice"),
    ("[[community_meeting|", "[[no_such_check|", "marked but not checks"),
    ("[[legacy_process_started|commence a governing body approval process]] in", "[[legacy_process_started|commence … process]] in", "run over a cut"),
    ("@grant+donation|", "@grant|", "no marks for"),
    ("@grant+donation|", "@grant+donation+quote|", "marked twice"),
])
def test_a_bad_passage_stops_the_build(old, new, error):
    text = json.dumps(VIEW, ensure_ascii=False)
    assert text.count(old) == 1
    with pytest.raises(law_view.LawViewError, match=error):
        law_view.build(json.loads(text.replace(old, new)), STATUTE, ELEMENTS)


def test_every_margin_note_has_something_to_say(built):
    """A note is the finding's `gaps`, else what its table can't settle, else a quote, else that we looked and found nothing."""
    tier = {e["id"]: e["tier"] for e in ELEMENTS}
    for key, a in built[1].items():
        for r in a["results"]:
            if tier[r["element"]] not in ("requirement", "flag") or r["outcome"] in ("not_applicable", "not_due", "only_planned"):
                continue
            if (r["outcome"] == "met") != (tier[r["element"]] == "flag"):
                continue
            unclear = [x for x in r.get("rows", []) if x.get("ok") == "unclear"]
            assert r.get("gaps") or unclear or any(c.get("quote") for c in r.get("evidence", [])) \
                or r["outcome"] == "not_found", (key, r["element"], r.get("subject"))


def test_which_models_the_posted_policy_covers(built):
    posted = {k: a["posted"] for k, a in built[1].items()}
    assert all(posted.values())
    sm = posted["san-mateo-pd"]
    assert sm["names"] == ["DJI Matrice 210", "DJI Mavic 2 Enterprise", "Sky-Hero Loki Mk2"]
    assert sm["never_voted_on"] == []  # what it leaves out is for the check on each model
    # Foster City posts a list with the two models it wants. The Council has voted on the X10
    # only as the SWAT team's, and never on the R10.
    fc = posted["foster-city-pd"]
    assert {"Skydio X10", "Skydio R10"} <= set(fc["names"]) and "DJI Neo" not in fc["names"]
    assert fc["never_voted_on"] == ["Skydio R10"]
    assert posted["south-san-francisco-pd"]["names"] == []  # "2 drones, 4 robots"


# --- what's due next ---------------------------------------------------------

def _due(checked="2024-06-01", **more):
    """Approved 5/2/2022; the year's report went to the Council 4/17/2023."""
    rec = {"agency": {"key": "x-pd", "name": "X Police Department", "website": "https://x.example/ab481",
                      "governing_body": {"name": "City Council", "agendas": "https://x.example/agendas"}},
           "checked": checked, "sources": [{"id": "intro", "date": "2022-04-18"}, {"id": "vote", "date": "2022-05-02"}],
           "meetings": [{"id": "m23", "date": "2023-04-17", "items": [{"item": "9", "title": "Yearly report; drones, etc."}]}],
           "approval_events": [{"id": "ok", "adopted": "2022-05-02", "sources": [{"source": "intro", "page": 6}, {"source": "vote", "page": 1}]}],
           "annual_reports": [{"id": "r22", "year": 2022, "submitted": {"meeting": "m23", "item": "9"}, "sources": [{"source": "r"}]}], **more}
    return {d["duty"]: d for d in cal.next_due(rec)}, rec


def test_next_dates_are_in_the_next_calendar_year():
    due, _ = _due(checked="2023-04-20")
    assert [(k, d["due"], d["since"], d["overdue"]) for k, d in due.items()] == [
        ("report", "2024-12-31", "report", False), ("vote", "2023-12-31", "approval", False)][::-1]
    assert (due["report"]["likely"], due["vote"]["likely"]) == ("2024-04-17", "2023-05-02")  # when a year is up
    assert due["vote"]["cite"] == {"source": "vote", "page": 1}  # the day of the vote, not the introduction
    assert due["report"]["item"] == "Yearly report; drones, etc."
    # No report yet: a year from the approval. A leap day has no anniversary, so the day before.
    assert _due(annual_reports=[])[0]["report"]["due"] == "2023-05-02"
    leap = {"id": "ok", "adopted": "2024-02-29", "sources": [{"source": "vote"}]}
    assert _due(approval_events=[leap], annual_reports=[])[0]["report"]["due"] == "2025-02-28"
    # Nothing is due from an agency with no approval, and a vote only to buy isn't one.
    assert _due(approval_events=[])[0] == {} == _due(approval_events=[{**leap, "kind": "purchase"}])[0]


def test_a_renewal_moves_the_vote_and_only_a_renewal_does():
    vote = {"id": "v", "meeting": "m23", "item": "9", "sources": [{"source": "minutes", "page": 2}]}
    assert _due(renewal_events=[{**vote, "result": "renewed"}])[0]["vote"]["due"] == "2024-12-31"
    assert _due(renewal_events=[vote])[0]["vote"]["due"] == "2023-12-31"  # the report was received, not voted on


def test_a_vote_taken_in_place_of_a_renewal_may_be_overdue():
    vote = {"id": "v", "meeting": "m23", "item": "9", "sources": [{"source": "minutes", "page": 2}]}
    scored = {"element": "renewal_vote", "subject": {"id": "v"}, "outcome": "incorrect"}
    due, rec = _due(renewal_events=[vote], results=[scored])
    assert (due["vote"]["due"], due["vote"]["overdue"]) == ("2023-12-31", True)  # counted from the last clear vote
    assert due["vote"]["partly"] == {"date": "2023-04-17", "due": "2024-12-31", "cite": {"source": "minutes", "page": 2}}
    assert "partly" not in _due(renewal_events=[vote], results=[{**scored, "outcome": "not_met"}])[0]["vote"]
    assert "partly" not in _due(renewal_events=[{**vote, "result": "renewed"}], results=[scored])[0]["vote"]
    # The report's entry says what the vote was, not that there was none.
    rec["checked"] = "2024-04-01"
    text = {d["duty"]: d for d in cal.with_entries(rec)}["report"]["details"]
    assert "On 4/17/2023 it approved the yearly report, but didn't vote on renewing" in text and "found none" not in text


def test_a_date_already_missed_is_overdue_and_gets_no_entry():
    due, rec = _due(checked="2024-12-31")
    assert not due["report"]["overdue"] and due["vote"]["overdue"]  # the due date itself isn't late
    rows = {d["duty"]: d for d in cal.with_entries(rec)}
    assert "entries" not in rows["vote"]
    assert [e["date"] for e in rows["report"]["entries"]] == ["2024-03-18", "2024-12-31"]  # before a year is up, and the due date
    # The report's entry brings up the missed vote, and says where to look.
    text = rows["report"]["details"]
    assert "yearly vote on whether to keep the equipment has been due since 12/31/2023, and we found none through 12/31/2024" in text
    assert "https://x.example/agendas" in text and "https://x.example/ab481" in text and "?agency=x-pd#years" in text


def test_a_report_that_never_reached_the_body_does_not_restart_the_year():
    r23 = {"id": "r23", "year": 2023, "released": "2024-05-20", "sources": [{"source": "r23"}]}
    old = _due()[1]["annual_reports"]
    due = _due(annual_reports=[*old, r23])[0]
    assert (due["report"]["due"], due["report"]["posted"]["date"]) == ("2024-12-31", "2024-05-20")
    # Its public meeting is due 30 days after it came out, until one is on file or that time is up.
    assert (due["meeting"]["due"], due["meeting"]["overdue"]) == ("2024-06-19", False)
    assert "meeting" not in _due(annual_reports=[*old, r23 | {"community_meeting": "held"}])[0]
    assert "meeting" not in _due(annual_reports=[*old, r23], checked="2024-06-20")[0]


def test_calendar_file():
    _, rec = _due(checked="2023-04-20")
    rows = cal.with_entries(rec)
    text = cal.ics(rec, rows)
    assert text == cal.ics(rec, rows) and text.count("BEGIN:VEVENT") == text.count("END:VEVENT") == 4
    assert text.endswith("END:VCALENDAR\r\n") and "\n" not in text.replace("\r\n", "")
    assert all(len(x.encode()) <= 75 for x in text.split("\r\n"))
    lines = text.replace("\r\n ", "").split("\r\n")  # unfolded
    assert len({x for x in lines if x.startswith("UID:")}) == 4
    assert ("DTSTART;VALUE=DATE:20241231", "DTEND;VALUE=DATE:20250101") in zip(lines, lines[1:])
    said = next(x for x in lines if x.startswith("DESCRIPTION:AB 481") and "etc." in x)
    back = said[len("DESCRIPTION:"):].replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";")
    assert back == next(d["details"] for d in rows if d["duty"] == "report")


def test_next_dates_on_the_pages(built, tmp_path):
    """Worked out by hand from the minutes: the calendar year after the last report or vote."""
    due = {k: {d["duty"]: (d["due"], d["overdue"]) for d in a["next"]} for k, a in built[1].items()}
    assert due["foster-city-pd"] == {"report": ("2027-12-31", False), "vote": ("2027-12-31", False)}
    assert due["pacifica-pd"] == {"report": ("2027-12-31", False), "vote": ("2027-12-31", False)}
    assert due["san-mateo-pd"] == {"report": ("2027-12-31", False), "vote": ("2023-12-31", True)}
    assert due["san-mateo-county-so"] == {"report": ("2026-12-31", False), "vote": ("2026-12-31", False)}  # the year wasn't over when last checked
    assert due["san-bruno-pd"] == {"report": ("2027-12-31", False), "vote": ("2027-12-31", False)}
    assert due["south-san-francisco-pd"] == {"report": ("2027-12-31", False), "vote": ("2023-12-31", True)}
    assert {k: d["partly"]["due"] for k, a in built[1].items() for d in a["next"] if "partly" in d} == {"south-san-francisco-pd": "2027-12-31"}
    assert {d["duty"]: d["likely"] for d in built[1]["foster-city-pd"]["next"]} == {"report": "2027-05-04", "vote": "2027-05-04"}
    assert not [k for k, a in built[1].items() if not a["agency"]["governing_body"].get("agendas")]  # the reminders link to it
    rep.build(out=tmp_path)
    for k, a in built[1].items():
        n = sum(len(d.get("entries", [])) for d in a["next"])
        assert (tmp_path / f"{k}.ics").read_text().count("BEGIN:VEVENT") == n, k


# --- pictures ----------------------------------------------------------------

def test_every_cited_page_has_a_saved_picture(built):
    """A cite opens our picture of the page. Run scripts/ab481_pages.py after citing a new page."""
    want = set()
    for key, rec in store.load_with_findings().items():
        for f, (src, page) in pages.wanted(rec, key).items():
            assert (ROOT / "docs" / f).is_file(), f"no picture of {src['id']} p. {page}: run scripts/ab481_pages.py"
            want.add(f)
            if src["id"] in built[1][key]["sources"]:
                assert built[1][key]["sources"][src["id"]]["pages"][str(page)] == f
    assert {str(p.relative_to(ROOT / "docs")) for p in pages.OUT.glob("*.webp")} == want


def test_cited_pages():
    rec = {"sources": [{"id": "doc", "archive": {"sha256": "ab" * 32}}, {"id": "web"}],
           "results": [{"evidence": [{"source": "doc", "page": 8, "quote": "x"}, {"source": "doc"}, {"source": "web", "page": 1}]}],
           "policy_versions": [{"equipment_listed": [{"source": "doc", "page": 9}]}]}
    assert pages.cited_pages(rec) == {("doc", 8), ("doc", 9), ("web", 1)}
    # No fixed file, no picture: a web page's bytes can change under the same address.
    assert set(pages.wanted(rec)) == {f"img/ab481/pages/{'ab' * 6}-p{n}.webp" for n in (8, 9)}
    # Nor for a page the record says to link to only.
    rec["sources"][0]["archive"]["no_picture"] = [9]
    assert set(pages.wanted(rec)) == {f"img/ab481/pages/{'ab' * 6}-p8.webp"}


def test_thumbnails_share_one_size():
    def drone(w, h):
        im = Image.new("RGBA", (1000, 800), (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle((100, 100, 100 + w, 100 + h), fill=(40, 40, 40, 255))
        return thumbnail(im)

    small, large = drone(90, 60), drone(810, 540)
    assert small.size == large.size == CANVAS
    a, b = (sum(im.getchannel("A").histogram()[128:]) for im in (small, large))
    assert abs(a - b) < 0.05 * b
    with pytest.raises(ValueError, match="background"):
        thumbnail(Image.new("RGB", (100, 100)))
    for f in (ROOT / "docs" / "img" / "ab481").glob("*.webp"):
        assert Image.open(f).size == CANVAS, f.name


# --- FAA waivers -------------------------------------------------------------

def test_waiver_terms_name_the_waiver_they_are_in():
    """The two waivers differ, so a term only one has must say which."""
    old, new = "91.113-2025-00163", "91.113-2026-00187"
    held = [{"waiver_number": n, "issued": "2026-01-01"} for n in (old, new)]
    both = rep.waiver_terms(held)[0]
    only = {t["text"]: t.get("only") for t in both["allows"] + both["requires"]}
    assert next(v for k, v in only.items() if "up to 4 drones" in k) == [new]
    assert next(v for k, v in only.items() if "3 miles" in k) == [old]
    assert next(v for k, v in only.items() if "200 feet" in k) is None
    alone = rep.waiver_terms(held[:1])[0]
    assert not any("up to 4 drones" in t["text"] or "only" in t for t in alone["allows"] + alone["requires"])
    assert rep.waiver_terms([{"waiver_number": "not-read", "issued": "2026-01-01"}]) == []


def test_waiver_terms_are_for_waivers_we_hold():
    held = {w["waiver_number"] for rows in rep.load_waivers().values() for w in rows}
    for t in json.loads(rep.WAIVER_TERMS.read_text())["terms"]:
        assert set(t["waivers"]) <= held
        for i in t["allows"] + t["requires"]:
            assert i["provisions"] and set(i["provisions"]) <= set(t["waivers"]), i["text"]
