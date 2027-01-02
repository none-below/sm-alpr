#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the findings worked out from the documents (scripts/ab481_findings.py)."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_findings as fnd  # noqa: E402
import ab481_store as store  # noqa: E402
import build_ab481_report as rep  # noqa: E402
from ab481_wording import FATES, FLAGS, TABLES, TYPED, Names, disagrees, fact_errors, link, typed_lines, unmarked, worded  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "ab481"
CATALOG = {k: {"manufacturer": "Acme", "model": k.upper(), "kind": "aircraft"} for k in "abc"}
NAMES = Names({m: f"Acme {m.upper()}" for m in CATALOG}, "City Council")
RUBRIC, NEGATIVES = store.load_rubric(), store.load_negatives()
PER_MODEL = [e["id"] for e in RUBRIC["elements"] if e["group"] == "policy" and e["grain"] == "equipment_type"]


def line(model=None, n=1, **more):
    return {"as_written": f"Model {(model or '?').upper()}", "type": model, "quantity": n, **more}


def event(on, *lines, kind="purchase", eid="buy"):
    return {"id": eid, "kind": kind, "date": on, "equipment": list(lines), "sources": [{"source": "invoice", "page": 1, "quote": "x"}]}


def record(events=(), searched_to="2026-11", approved="2022-05-02", instrument="ordinance", **more):
    """Model a approved on a date, and a full search for any other approval."""
    return {
        "agency": {"governing_body": {"name": "City Council"}},
        "sources": [{"id": "ordinance", "kind": "ordinance"}, {"id": "invoice", "kind": "purchase_record"}],
        "policy_versions": [{"id": "p", "stage": "adopted", "sources": [{"source": "ordinance"}],
                             "equipment_listed": [line("a", source="ordinance", page=8)]}],
        "approval_events": [{"id": "ok", "adopted": approved, "policy_version": "p", "instrument": instrument,
                             "sources": [{"source": "ordinance"}]}],
        "equipment_events": list(events),
        "searches": [{"id": "look", "kind": "approval", "elements": ["policy_approved", "acquisition_after_approval"],
                      "window": {"from": "2021-09", "to": searched_to}}],
        **more,
    }


def calc(rec, level="medium"):
    out = fnd.calculate(rec, rubric=RUBRIC, catalog=CATALOG, grades={s["id"]: {"level": level, "proves_absence": False} for s in rec["searches"]})
    assert len({fnd.result_key(r) for r in out}) == len(out)
    return {(r["element"], *(r.get("subject") or {}).values()): worded(r, NAMES) for r in out}


def outcome(rec, *key, **kw):
    r = calc(rec, **kw).get(key)
    return r and r["outcome"]


def shown(r):
    """Everything a finding's table says, one line each, then its gaps."""
    return "\n".join([f"{x['label']}: {x['says']}" for x in r.get("rows", [])] + r.get("gaps", []))


def table(rec, *key):
    """A finding shown as a table: (outcome, {label: what it says}, gaps)."""
    r = calc(rec)[key]
    return r["outcome"], {x["label"]: x["says"] for x in r["rows"]}, r.get("gaps", [])


# --- a document that turns up later -----------------------------------------

def test_a_found_quote_updates_the_whole_page(tmp_path):
    """The point of one file per document: drop a quote in at its date, change nothing else,
    and the models, findings, counts and sources all follow."""
    folder = tmp_path / "agencies" / "example" / "example-city-pd"
    shutil.copytree(FIXTURE / "agencies/example/example-city-pd", folder)
    kw = {"rubric": RUBRIC, "negatives": NEGATIVES, "catalog": store.load_equipment(FIXTURE), "waivers": {}}
    before = rep.build_agency(folder, **kw)
    assert not any(m["id"] == "acme-nest" for m in before["models"])

    qid = "2024-03-01-quote-q9"
    (folder / "documents" / f"{qid}.json").write_text(json.dumps({
        "schema": "ab481-document/1",
        "document": {"id": qid, "kind": "purchase_record", "title": "Quote Q-9", "date": "2024-03-01",
                     "url": "https://example.primegov.com/item/q9"},
        "says": {"equipment_events": [{"id": "quote-q9", "kind": "quote", "date": "2024-03-01", "vendor": "Acme", "equipment": [
            {"as_written": "NEST DOCK", "type": "acme-nest", "quantity": 2, "page": 4},
            {"as_written": "HAWK II THERMAL", "type": "acme-hawk-2-thermal", "quantity": 1, "page": 4}]}]},
    }))
    shutil.copytree(store.AB481 / "schema", tmp_path / "schema")
    shutil.copytree(FIXTURE / "equipment", tmp_path / "equipment")
    shutil.copy(store.AB481 / "rubric.json", tmp_path)
    shutil.copy(store.AB481 / "negatives.json", tmp_path)
    assert store.check_all(tmp_path, registry_path=tmp_path / "none.json") == []

    after = rep.build_agency(folder, **kw)
    # A model nobody had recorded, and an earlier first record for one we had.
    models = {m["id"]: m for m in after["models"]}
    assert models["acme-nest"]["state"] == "not_approved"
    assert (models["acme-nest"]["first"]["what"], models["acme-nest"]["first"]["cite"]) == ("quote", {"source": qid, "page": 4})
    was = next(m for m in before["models"] if m["id"] == "acme-hawk-2-thermal")
    assert (was["first"]["date"], models["acme-hawk-2-thermal"]["first"]["date"]) == ("2025-01", "2024-03-01")
    # Its findings, each naming the quote.
    new = {fnd.result_key(r): r for r in after["results"]}
    old = {fnd.result_key(r): r for r in before["results"]}
    assert set(old) <= set(new)
    assert {k[0] for k in set(new) - set(old)} == {"policy_approved", "acquisition_after_approval"}
    for key, want in ((("policy_approved", None, None, "acme-nest"), "only_planned"), (("acquisition_after_approval", "quote-q9", None, None), "not_met")):
        assert new[key]["outcome"] == want
        assert qid in [c["source"] for c in new[key]["evidence"]]
    assert after["checks"]["policy_approved"]["tally"] == {"met": 1, "not_met": 1, "only_planned": 1}
    # The sections that used it say so, and the ones that didn't are untouched.
    assert {k for k, ids in after["sections"].items() if qid in ids} == {"checks", "models", "all"}
    for k in ("drones", "years", "policy", "meetings", "flights", "searches"):
        assert after["sections"][k] == before["sections"][k], k
    assert after["sources"][qid]["file"].endswith(f"documents/{qid}.json")
    # A quote is an offer, not a drone in hand.
    assert after["fleet"] == before["fleet"]


# --- approved or not ---------------------------------------------------------

def test_seen_against_approved():
    c = calc(record([event("2023-02-01", line("a"), line("b"))]))
    assert c["policy_approved", "a"]["outcome"] == "met"
    b = c["policy_approved", "b"]
    assert (b["outcome"], b["searches"]) == ("not_met", ["look"])
    assert shown(b) == "On an approved list: no\nThe approved list has: Acme A\nnot on an approved list"
    assert b["evidence"] == [{"source": "ordinance", "page": 8}, {"source": "invoice", "page": 1}]
    assert [c[el, "b"]["outcome"] for el in PER_MODEL] == ["not_met"] * len(PER_MODEL)
    # What the policy says about a takes reading, all but the numbers on its own line.
    assert [el for el in PER_MODEL if (el, "a") in c] == ["policy_quantity_sought"]
    assert c["equipment_in_scope",]["facts"] == {"types": ["a", "b"]}


@pytest.mark.parametrize("kw,level", [({}, "low"), ({"searched_to": "2022-12"}, "medium")])
def test_not_approved_takes_a_full_search_up_to_the_date(kw, level):
    """With no full search, or one that stops before the drone turned up, it's unsettled."""
    rec = record([event("2023-02-01", line("b"))], **kw)
    assert outcome(rec, "policy_approved", "b", level=level) == "indeterminate"
    assert outcome(rec, "acquisition_after_approval", "buy", level=level) == "indeterminate"
    assert outcome(rec, PER_MODEL[0], "b", level=level) is None


def test_a_line_that_could_be_two_models_settles_neither():
    c = calc(record([event("2023-02-01", line(None, could_be=["b", "c"]))]))
    assert ("policy_approved", "b") not in c and ("acquisition_after_approval", "buy") not in c
    c = calc(record([event("2023-02-01", line(None, could_be=["b"]))]))
    assert "Named only as: “Model ?”, with no model number" in shown(c["policy_approved", "b"])


def test_records_from_before_the_law_are_left_out():
    c = calc(record([event("2020-06-01", line("b"))]))
    assert ("policy_approved", "b") not in c and ("acquisition_after_approval", "buy") not in c


def test_class_wide_policy_text_is_shown_with_a_missing_model():
    rec = record([event("2023-02-01", line("b"))])
    rec["policy_versions"][0]["class_wide"] = {"written_for": "UAS", "parts": ["training"]}
    c = calc(rec)
    wide = "Its text for all “UAS”: covers this point, and the agency may say that's enough"
    assert {el for el in PER_MODEL if wide in shown(c[el, "b"])} == {"policy_training"}
    assert all(shown(c[el, "b"]).startswith("Listed in the approved policy: no") for el in PER_MODEL)


# --- dates -------------------------------------------------------------------

@pytest.mark.parametrize("on,lines,want", [
    ("2022-05-02", "a", "met"),              # the same day
    ("2022-04-01", "a", "not_met"),
    ("2022-05", "a", "indeterminate"),       # the month of the approval, day unknown
    ("2022-06", "a", "met"),
    ("2023-01-01", "ab", "partial"),
    ("2023-01-01", "b", "not_met"),
    ("2022-04-01", "ab", "not_met"),
])
def test_acquisition_after_approval(on, lines, want):
    assert outcome(record([event(on, *map(line, lines))]), "acquisition_after_approval", "buy") == want


# --- whose equipment, and which list is in force ----------------------------

SWAT = "the county SWAT team"


def lists(*versions, **more):
    """One approval a year from 2022, each adopting a version that replaces the one before."""
    rec = record(**more)
    rec["policy_versions"] = [{"id": f"p{i}", "stage": "adopted", "sources": [{"source": "ordinance"}], "equipment_listed": v,
                               **({"supersedes": f"p{i - 1}"} if i else {})} for i, v in enumerate(versions)]
    rec["approval_events"] = [{"id": f"ok{i}", "adopted": f"{2022 + i}-05-02", "policy_version": f"p{i}", "instrument": "ordinance",
                               "sources": [{"source": "ordinance"}]} for i in range(len(versions))]
    return rec


def test_approval_of_another_agencys_equipment_is_not_for_buying_your_own():
    theirs = lists([line("a", owner=SWAT)], events=[event("2023-01-01", line("a"))])
    found = calc(theirs)
    assert found["policy_approved", "a"]["outcome"] == "met"
    assert f"Listed as belonging to: {SWAT}" in shown(found["policy_approved", "a"])
    buy = found["acquisition_after_approval", "buy"]
    assert buy["outcome"] != "met" and f"Acme A: listed only as {SWAT}'s" in shown(buy)
    # The same when nobody has looked through everything since then.
    far = calc(lists([line("a", owner=SWAT)], events=[event("2023-01-01", line("a"))], searched_to="2022-12"))["acquisition_after_approval", "buy"]
    assert far["outcome"] == "indeterminate" and f"Acme A: listed only as {SWAT}'s, and the City Council's records haven't been fully searched" in shown(far)
    # Listed for both, or bought for the team: the approval covers it.
    assert outcome(lists([line("a", owner=SWAT), line("a")], events=[event("2023-01-01", line("a"))]),
                   "acquisition_after_approval", "buy") == "met"
    assert outcome(lists([line("a", owner=SWAT)], events=[event("2023-01-01", line("a", owner=SWAT))]),
                   "acquisition_after_approval", "buy") == "met"


def test_an_approved_list_with_no_model_is_not_a_missing_list():
    has = lambda *listed: table(lists(list(listed), events=[event("2023-01-01", line("b"))]), "policy_approved", "b")[1]["The approved list has"]
    robots = {"as_written": "2 drones", "type": None, "owner": SWAT, "source": "ordinance", "page": 12}
    assert has(robots) == f"no model named, only “2 drones” from {SWAT}"
    assert has(robots, line("a")) == "Acme A"
    assert has() == "no equipment that we found"


def test_a_purchase_or_flight_with_no_model_named():
    """If no approved list has a drone of the agency's own, no model could have been on it."""
    bare = {"as_written": "a drone", "type": None}
    rec = lambda *listed, **kw: lists(list(listed), events=[event("2023-01-01", bare)], **kw, deployments=[
        {"id": "f", "from": "2023-05-01", "to": "2023-05-01", "equipment": [bare], "sources": [{"source": "invoice"}]}])
    keys = (("acquisition_after_approval", "buy"), ("use_within_approval", "f"))
    then = {"Policy in force": "the one approved 5/2/2022"}
    for key, more in zip(keys, (then, {})):
        assert table(rec(line("a", owner=SWAT)), *key) == (
            "not_met", {**more, "The approved list": "had no drone of the agency's own"}, ["no approval for any drone of its own"])
    # One of its own is on the list, and this may be it.
    assert table(rec(line("a")), *keys[0]) == ("indeterminate", {**then, "Which drones": "the record doesn't say"}, [])
    assert outcome(rec(line("a")), *keys[1]) is None
    # Nobody has looked through that far.
    assert outcome(rec(line("a", owner=SWAT), searched_to="2022-12"), *keys[0]) == "indeterminate"


def test_approval_of_your_own_is_not_for_another_agencys():
    """A drone listed as one agency's doesn't cover the same model flown here by a third."""
    flown = [{"id": "f", "from": "2023-05-01", "to": "2023-05-01", "equipment": [line("a", owner="Bay PD")],
              "sources": [{"source": "invoice"}]}]
    rec = lists([line("a")])
    rec["deployments"] = flown
    assert outcome(rec, "use_within_approval", "f") is None       # not a flight nobody approved, so no finding by itself
    rec["deployments"] = [{**flown[0], "equipment": [line("b", owner="Bay PD")]}]
    assert outcome(rec, "use_within_approval", "f") == "not_met"
    rec["deployments"][0]["by"] = "Bay PD"                        # another agency's own flight is scored on its own page
    assert outcome(rec, "use_within_approval", "f") is None
    assert ("policy_approved", "b") not in calc(rec)


def test_a_new_list_replaces_the_one_before():
    rec = lists([line("a"), line("b")], [line("b", 3)])
    assert {k[0]: ln["quantity"] for k, ln in fnd.policy_list(rec, "2022-12-31").items()} == {"a": 1, "b": 1}
    assert {k[0]: ln["quantity"] for k, ln in fnd.policy_list(rec, "2023-12-31").items()} == {"b": 3}
    assert (fnd.dropped(rec, "2022-12-31"), fnd.dropped(rec, "2023-12-31")) == (set(), {"a"})
    r = calc(rec)["policy_approved", "a"]
    assert r["outcome"] == "met" and "Not on the newer list of: 5/2/2023" in shown(r)
    # An amendment that doesn't replace the policy adds to the list.
    rec["policy_versions"][1].pop("supersedes")
    assert fnd.dropped(rec, "2023-12-31") == set()


def test_late_approval_says_how_late():
    r = calc(record([event("2022-04-01", line("a"), kind="trial")]))["acquisition_after_approval", "buy"]
    assert shown(r) == "Policy in force: none approved yet. The first was approved 5/2/2022\nAcme A: not listed until 5/2/2022, 31 days later\nThe rule covers: a trial too, as we read it\nno approval yet for the Acme A"
    assert "searches" not in r  # nothing is claimed to be missing


def test_a_purchase_is_held_to_the_policy_of_its_day():
    """There can be several approved policies over the years. Each purchase names the one that counted."""
    rec = record()
    rec["policy_versions"][0]["number"] = "Policy 9"
    rec["policy_versions"].append({"id": "p2", "number": "Policy 9", "stage": "adopted", "sources": [{"source": "ordinance"}], "equipment_listed": []})
    rec["approval_events"].append({"id": "ok2", "adopted": "2024-06-10", "policy_version": "p2", "instrument": "resolution", "sources": []})
    then = lambda on: [x["on"] for x in fnd.policy_on(rec, on)["approved"]]
    assert then("2023-01-01") == ["2022-05-02"] and then("2024-06-10") == ["2024-06-10"]
    assert then("2024-06") == ["2022-05-02", "2024-06-10"]  # only the month is known, and a vote was in it
    assert fnd.policy_on(rec, "2022-01-05") == {"approved": [], "first": "2022-05-02"}
    rec["equipment_events"] = [event("2024-06", line("b"))]
    assert table(rec, "acquisition_after_approval", "buy")[1]["Policy in force"] == "Policy 9, approved 5/2/2022 or Policy 9, approved 6/10/2024"


def test_a_purchase_with_only_its_latest_day_may_have_come_first():
    buy = lambda **more: table(record([{**event("2024-06", line("a")), **more}]), "acquisition_after_approval", "buy")
    outcome_, rows, _ = buy(date_basis="by")
    assert outcome_ == "indeterminate" and rows["Acme A"] == "approved 5/2/2022, and we can't tell which came first"
    assert rows["The date"] == "the latest it could be. We don't have the exact day."
    assert buy(date_basis="by", not_before="2023")[0] == buy(date_basis="about")[0] == buy()[0] == "met"
    assert "The date" not in buy()[1]
    assert rows["Policy in force"] == "none yet, or the one approved 5/2/2022"


def test_an_approval_inside_the_time_a_record_leaves_open_settles_nothing():
    """Model a was approved in 2022 and c on 5/2/2023. An order for both is known only to be from between the fall of 2022 and that summer."""
    order = {**event("2023-08-29", line("a"), line("c")), "date_basis": "by", "not_before": "2022-10-28"}
    for first in ([line("a")], [line("a"), line("c", owner=SWAT)]):  # not listed until then, or only as another agency's
        got, rows, gaps = table(lists(first, [line("a"), line("c")], events=[order]), "acquisition_after_approval", "buy")
        assert (got, gaps) == ("indeterminate", []) and "On the approved list by then" not in rows
        assert rows["Acme C"] == "approved 5/2/2023, and we can't tell which came first"
    # Beside a model that no policy lists, it's never a full "No".
    got, rows, _ = table(lists([line("a")], [line("a"), line("c")], events=[{**order, "equipment": [line("b"), line("c")]}]), "acquisition_after_approval", "buy")
    assert got == "partial" and rows["Acme B"] == "not listed, then or since" and rows["Acme C"].endswith("we can't tell which came first")


def test_a_policy_answers_only_for_drones_that_are_surely_from_its_time():
    fits = lambda rec, vote: outcome(rec, "policy_covers_new_models", vote)
    tried = lambda **more: record([{**event("2024-06", line("b"), kind="trial"), **more}])
    assert fits(tried(), "ok") == "not_met" and fits(tried(date_basis="by"), "ok") is None  # it may be older than the policy
    # Bought after the last day somebody looked for a newer policy: the old one doesn't get a "Yes" for the rest.
    later = lambda *days: record([event("2023-01-01", line("a"), eid="first"), *(event(on, line(m), eid=m) for m, on in zip("bc", days))])
    assert fits(later("2026-10"), "ok") == fits(later("2026-10", "2026-12"), "ok") == "not_met" and fits(later("2026-12"), "ok") is None
    assert fits(record([event("2023-01-01", line("a"), eid="first"), event("2026-12", line("a"))]), "ok") == "met"
    # The next one lists it, and the order may have come after that.
    orders = lambda on, **more: lists([line("a")], [line("a"), line("b")], events=[{**event(on, line("b"), kind="contract"), **more}])
    assert fits(orders("2023-03"), "ok0") == "not_met" and fits(orders("2023", date_basis="about"), "ok0") is None
    # One document with an exact day and a rough one that end alike: each keeps its own.
    two = record([event("2023-06-30", line("b"), eid="one"), {**event("2023-06-30", line("c"), eid="two"), "date_basis": "by", "not_before": "2023"}])
    text = shown(calc(two)["policy_covers_new_models", "ok"])
    assert "\n6/30/2023: bought the Acme B. " in f"\n{text}" and "By 6/30/2023: bought the Acme C. " in text


def test_drones_that_may_be_older_than_the_law_needed_no_approval():
    """A staff report of spring 2022 says that the agency has bought some. Before 1/1/2022 nothing had to be approved first."""
    def bought(model, **more):
        r = calc(record([{**event("2022-04", line(model)), "date_basis": "by", **more}]))["acquisition_after_approval", "buy"]
        return r["outcome"], shown(r), r
    outcome_, text, r = bought("a")
    assert outcome_ == "indeterminate" and "Acme A: not listed until 5/2/2022, but it may have been bought before 2022, when no approval was needed" in text
    assert "Acme B: not listed, then or since, but it may" in bought("b")[1] and not disagrees(r)
    assert bought(None)[0] == "indeterminate"
    # A record that shows it was in 2022 settles it.
    assert bought("a", not_before="2022-01")[0] == bought(None, not_before="2022-01")[0] == "not_met"


@pytest.mark.parametrize("how", ["by", "about"])
def test_no_line_gives_a_rough_day_as_if_it_were_exact(how):
    """Whatever a table or a note says about an order, "by 6/2024" and "about 6/2024" keep their word."""
    def order(*lines, **more):
        return {**event("2024-06", *lines, kind="contract"), "date_basis": how, **({"not_before": "2024-06"} if how == "by" else {}), **more}
    a, b, blank = line("a", 2), line("b", 2), line(None, None)
    none, two = ({"seeking": [{"n": n, "source": "report-2024"}]} for n in (0, 2))
    count = {"id": "q", "date": "2025-02-10", "says": "has", "covers": "all", "total": 16, "sources": [{"source": "invoice"}]}
    recs = [record([order(b)]), record([order(blank)]),
            costed([upkeep(300)], events=[order(a, payments={"each_year": 900, "source": "invoice"})]),
            record([order(b)], annual_reports=[count_report(2025, line("a"))]),  # due by then, and not in the report
            record([order(b)], annual_reports=[count_report(2024, line("a"), wants("b", 3))]),
            record([order(a)], annual_reports=[count_report(2024, a)], equipment_counts=[count]),
            record([order(b)], annual_reports=[count_report(2023, line("a"), **none)]),
            record([order(b)], annual_reports=[count_report(2023, line("a"), on="2024-09-01", period={"from": "2023-06-01", "to": "2024-05-31"}, **two)]),
            record([order(blank)], annual_reports=[count_report(2024, line("a"), **none)])]
    found = [r for rec in recs for r in calc(rec).values()] + [decided(record([order(b)]))]
    said = [t for r in found for t in shown(r).split("\n") if "6/2024" in t]
    assert len(said) >= 11
    for text in said:
        for word, after in re.findall(r"(\S+) 6/2024( or earlier)?", f" {text}"):
            assert word.lower() == how or after, text


def test_what_may_be_from_another_time_is_not_counted_either_way():
    by = {"date_basis": "by"}
    said = {"n": 17, "source": "report-2024", "page": 2, "quote": "x"}
    reports = [count_report(2023, line("a", 3)), count_report(2024, line("a", 20), bought=said)]
    text = mismatch(record([{**event("2024-12", line("a", 5)), **by}], annual_reports=reports), "r2024")[2]
    assert "Orders we have for that time: none. One by 12/2024 may be from then too." in text
    # One that was gone by the fall of 2025 may have been gone for the report on 2024.
    fewer = [count_report(2023, line("a", 3)), count_report(2024, line("a", 2))]
    lost = lambda **more: mismatch(record([{**event("2025-09", line("a"), kind="disposal"), **more}], annual_reports=fewer), "r2024")
    assert lost()[0] == "met" and lost(**by) is None
    # Drones it had by June may be ones it had before the report of March.
    r = lambda **more: shown(reported(line("a"), events=[{**event("2025-06", line("b"), kind="delivery"), **more}]))
    assert "Since then" in r() and "Since then" not in r(**by)
    # An order that may explain why there are more drones than it says it had and bought.
    reports[1]["bought"] = {**said, "n": 0}
    more = lambda *orders: mismatch(record(orders, annual_reports=reports), "r2024")
    assert more()[0] == "met" and more({**event("2025-06", line("a", 17)), **by})[0] == "indeterminate"
    assert "Orders we have for that time: none. One by 6/2025 may be from then too." in more({**event("2025-06", line("a", 17)), **by})[2]
    # A service contract brings none, whatever its day.
    for day in ({}, by):
        assert more({**event("2024-06", kind="contract"), **day}) == more()


def test_what_may_be_from_another_year_is_no_mark_against_a_report():
    by = {"date_basis": "by"}
    # Gone by the fall of 2025, so maybe before the report on 2024 was handed in.
    owed = lambda **more: outcome({**lists([line("a"), line("b")]), **_handed_in(line("a"), year=2024, on="2025-03-01"),
                                   "equipment_events": [{**event("2025-09", line("b"), kind="disposal"), **more}]}, "report_each_model", "r")
    assert owed() == "partial" and owed(**by) == owed(**by, not_before="2024-02") == owed(date="2025", date_basis="about") == "met"
    # Tried out or on loan by the summer of 2024, so maybe years before.
    for kind in ("trial", "demo", "loan", "lease", "delivery"):
        had = lambda **more: reported(line("a"), events=[{**event("2024-06", line("b"), kind=kind), **more}])["outcome"]
        assert had() == had(**by, not_before="2024-01") == "partial" and had(**by) == "met", kind


def test_an_old_policy_is_not_a_policy_for_a_new_drone():
    """§ 7070(d)(1): a policy describes each type. So the approved one stops fitting on the day the agency gets a
    model it leaves out."""
    def fits(events, vote="ok", **kw):
        r = calc(record(events, **kw)).get(("policy_covers_new_models", vote))
        return r and (r["outcome"], [(x["on"], x["models"]) for x in r["facts"].get("later", [])], r["facts"].get("had", []))
    assert fits([]) is None  # nothing says what it has
    assert fits([event("2023-01-01", line("a"))]) == ("met", [], [])
    late = [event("2024-10-21", line("b"), eid="two"), event("2023-03-20", line("a"), line("b"), line("c"), eid="one")]
    assert fits(late) == ("not_met", [("2023-03-20", ["b", "c"])], [])
    r = calc(record(late))["policy_covers_new_models", "ok"]
    assert r["gaps"] == ["hasn't described every model the agency got or ordered since 3/20/2023"]
    assert "3/20/2023: bought the Acme B and Acme C. Not described." in shown(r) and "the City Council has to approve an updated policy that describes it, before the agency gets it" in shown(r)
    # A quote or a canceled order isn't getting it, and another agency's drone isn't its own.
    for e in (event("2023-01-01", line("b"), kind="quote"), {**event("2023-01-01", line("b")), "canceled": "2023-02-01"}, event("2023-01-01", line("b", owner="Bay PD"))):
        assert fits([e, event("2023-01-02", line("a"), eid="own")]) == ("met", [], []), e
    # No search reaches that far, so there may be a newer policy.
    assert fits([event("2026-12-20", line("b"))]) is None
    # A new policy that describes it ends the gap. One that doesn't starts out with it.
    for listed, want in (([line("a"), line("b")], ("met", [], [])), ([line("a")], ("not_met", [], ["b"]))):
        rec = record([event("2023-03-20", line("b"))])
        rec["policy_versions"].append({"id": "p2", "stage": "adopted", "supersedes": "p", "sources": [{"source": "ordinance"}],
                                       "equipment_listed": [{**ln, "source": "ordinance", "page": 9} for ln in listed]})
        rec["approval_events"].append({"id": "ok2", "adopted": "2024-06-10", "policy_version": "p2", "instrument": "ordinance", "sources": [{"source": "ordinance"}]})
        old, new = (calc(rec)["policy_covers_new_models", v] for v in ("ok", "ok2"))
        assert old["outcome"] == "not_met" and old["facts"]["until"] == "2024-06-10"
        assert (new["outcome"], new["facts"]["later"] if "later" in new["facts"] else [], new["facts"].get("had", [])) == want


def test_an_ordinance_that_only_sets_rules_approves_nothing():
    rules = {"number": "9", "on": "2022-04-26", "says_by": "resolution"}
    quote = {"source": "ordinance", "page": 3, "line": "rules_ordinance", "quote": "by a resolution"}
    by = lambda how, outcome, **more: worded({"element": "approval_by_ordinance", "outcome": outcome, "evidence": [quote],
                                              "facts": {"instrument": how, "number": "9", "rules_ordinance": {**rules, **more}}}, NAMES)
    motion = by("motion", "incorrect")
    assert "so it isn't a late approval" in shown(motion) and motion["gaps"] == ["a motion, not an ordinance"] and not disagrees(motion)
    assert next(x for x in motion["rows"] if x["label"] == "Ordinance 9, 4/26/2022")["cites"] == [{"source": "ordinance", "page": 3, "quote": "by a resolution"}]
    # The only vote was on it, and staff said it would adopt the policy.
    only = by("ordinance", "indeterminate", staff_says_adopts=True)
    assert only["rows"][0]["ok"] == "unclear" and "said it would adopt the policy" in shown(only) and not disagrees(only)
    assert not any("key" in x for r in (motion, only) for x in r["rows"])


def decided(rec, **facts):
    """The finding on a vote's decisions, as the page gets it."""
    reading = {"element": "approval_findings", "subject": {"id": "ok"}, "outcome": "met", "checked": "2026-12-01",
               "facts": {"A": "made", "B": "made", "C": "not_needed", "D": "made", **facts}, "evidence": [{"source": "ordinance", "page": 2, "line": "C", "quote": "nothing to buy"}]}
    out = fnd.findings({**rec, "results": [reading]}, rubric=RUBRIC, catalog=CATALOG, grades={"look": {"level": "medium"}})
    return next(r for r in out if r["element"] == "approval_findings")


def test_no_decision_on_cost_is_fine_only_until_something_is_bought():
    buys = [event("2023-03-20", line("b"), eid="one"), event("2024-10", line("b"), eid="two")]
    cost = lambda r: next(x for x in r["rows"] if x["label"] == "The cost is reasonable")
    before = decided(record())
    assert before["outcome"] == "met" and "ok" not in cost(before)
    after = decided(record(buys))
    assert (after["outcome"], after["gaps"], cost(after)["ok"]) == ("partial", ["no decision on cost for the drones bought since"], False)
    assert "3/20/2023 and 10/2024" in cost(after)["says"]
    # The words it rests on, then where each purchase is.
    assert cost(after)["cites"] == [{"source": "ordinance", "page": 2, "quote": "nothing to buy"}] + [{"source": "invoice", "page": 1}] * 2
    # It doesn't count a quote, a canceled order, one from before the vote, or one no search reaches.
    for e in (event("2023-01-01", line("b"), kind="quote"), {**event("2023-01-01", line("b")), "canceled": "2023-02-01"}, event("2022-03-01", line("b")), event("2026-12-20", line("b")), event("2023-01-01", kind="contract")):
        assert decided(record([e]))["outcome"] == "met", e
    # The next vote on a policy, or a vote of its own on the purchase, has its own decisions.
    rec = record([event("2024-10", line("b"))])
    for vote in ({"adopted": "2024-06-10", "policy_version": "p"}, {"adopted": "2023-03-20", "kind": "purchase"}):
        rec["equipment_events"] = [event("2024-10" if "policy_version" in vote else "2023-03-20", line("b"))]
        rec["approval_events"][1:] = [{"id": "ok2", "instrument": "resolution", "sources": [], **vote}]
        assert decided(rec)["outcome"] == "met", vote
    # The day of that vote is inside the time the record of the purchase leaves open.
    for day in ({"date": "2023-03"}, {"date": "2023-03", "date_basis": "about"}, {"date": "2023-06", "date_basis": "by", "not_before": "2023-02"}):
        assert decided({**rec, "equipment_events": [{**event("2023-03-20", line("b")), **day}]})["outcome"] == "met", day
    assert decided(record(buys), C="made")["outcome"] == "met"


def test_getting_rid_of_equipment_is_not_acquiring_it():
    assert outcome(record([event("2023-01-01", line("b"), kind="disposal")]), "acquisition_after_approval", "buy") is None


def test_flights_by_an_unapproved_model():
    def flown(*lines, to="2025-12-31"):
        return record(deployments=[{"id": "f", "from": "2025-01-01", "to": to, "equipment": list(lines), "sources": [{"source": "log"}]}])
    assert outcome(flown(line("a"), line("b")), "use_within_approval", "f") == "partial"
    assert outcome(flown(line("b")), "use_within_approval", "f") == "not_met"
    assert outcome(flown(line("a")), "use_within_approval", "f") is None  # the uses take reading


@pytest.mark.parametrize("dates,want", [
    (["2023-05-02"], [(365, "met")]),
    (["2023-05-03"], [(366, "not_met")]),
    # After the first, one each calendar year, however many days apart.
    (["2023-05-01", "2024-05-01", "2025-12-09"], [(364, "met"), (366, "met"), (587, "met")]),
    (["2023-05-01", "2025-01-02"], [(364, "met"), (612, "not_met")]),
])
def test_report_on_time(dates, want):
    rec = record(
        meetings=[{"id": f"m{i}", "date": d, "sources": ["invoice"]} for i, d in enumerate(dates)],
        annual_reports=[{"id": f"r{i}", "year": 2022 + i, "submitted": {"meeting": f"m{i}"}, "sources": [{"source": "invoice"}]}
                        for i in range(len(dates))])
    c = calc(rec)
    got = [c["report_on_time", f"r{i}"] for i in range(len(dates))]
    assert [(r["facts"]["days"], r["outcome"]) for r in got] == want
    # One a year and a half after the last counts, and says how long it was.
    assert [("A long gap" in shown(r)) for r in got] == [r["outcome"] == "met" and r["facts"]["days"] > 548 for r in got]
    if want[-1] == (612, "not_met"):
        assert "The report before it: 5/1/2023" in shown(got[-1]) and "1/2/2025, 612 days after" in shown(got[-1]) and got[-1]["gaps"] == ["none in 2024"]


@pytest.mark.parametrize("kind,year,on,want,says", [
    ("renewal", 2024, "2025-12-25", "not_due", ["The last vote: 5/2/2024", "In 2025: none yet, as of 12/25/2025", "Due by: 12/31/2025, once each calendar year"]),
    ("renewal", 2024, "2025-12-31", "not_due", []),
    ("renewal", 2024, "2026-01-01", "not_found", ["In 2025: none that we found, as of 1/1/2026"]),
    ("annual_report", 2024, "2025-12-25", "not_due", ["The last report: 5/2/2024"]),
    # A year with none before it has gone by, so the next one doesn't settle this one.
    ("annual_report", 2023, "2025-12-25", "not_found", []),
])
def test_nothing_is_missing_before_it_is_due(kind, year, on, want, says):
    rec = renewed("2023-05-02", "2024-05-02")
    if year == 2023:
        for k in ("annual_reports", "renewal_events"):
            rec[k].pop()
    el = "renewal_vote" if kind == "renewal" else "report_on_time"
    rec["searches"].append({"id": "yearly", "kind": kind, "year": year, "date": on, "elements": [el]})
    r = calc(rec)[el, year]
    assert (r["outcome"], r.get("gaps")) == (want, None) and all(x in shown(r) for x in says)


def test_a_first_report_has_a_year_from_the_approval():
    def first(on):
        rec = record()
        rec["searches"].append({"id": "yearly", "kind": "annual_report", "year": 2022, "date": on, "elements": ["report_on_time"]})
        return calc(rec)["report_on_time", 2022]
    assert first("2023-05-02")["outcome"] == "not_due" and "Due by: 5/2/2023, within a year of the approval" in shown(first("2023-05-02"))
    assert first("2023-05-03")["outcome"] == "not_found"


def test_a_report_on_the_website_that_is_not_due_at_a_meeting_yet():
    rec = renewed("2023-05-02", "2024-05-02")
    rec["annual_reports"].append({"id": "new", "year": 2024, "sources": [{"source": "report"}]})
    look = {"id": "yearly", "kind": "annual_report", "year": 2024, "elements": ["report_on_time"]}
    for on, want, says in (("2025-12-25", "not_due", "Went to the City Council: not yet, as of 12/25/2025"), ("2026-01-02", "not_found", "we found no record of it")):
        r = calc({**rec, "searches": [*rec["searches"], {**look, "date": on}]})["report_on_time", "new"]
        assert r["outcome"] == want and says in shown(r)


LINES = {"m2": ("Acme", "Mavic 2"), "m3": ("Acme", "Mavic 3"), "x": ("Acme", "Matrice 30"), "other": ("Bolt", "Mavic 9")}


@pytest.mark.parametrize("n,lines,maybe", [
    (6, [("m3", 6)], "m3"),
    (6, [("m3", 5)], None),               # another number
    (1, [("m3", 1)], None),               # one drone matches any other one
    (6, [("x", 6)], None),                # another line of drones
    (6, [("other", 6)], None),            # another maker
])
def test_a_report_that_may_have_a_models_name_wrong(n, lines, maybe):
    """It still doesn't name the approved model, so it is a gap, but the note says what it may be."""
    catalog = {k: {"manufacturer": a, "model": b, "kind": "aircraft"} for k, (a, b) in LINES.items()}
    rec = record(meetings=[{"id": "m", "date": "2023-04-03"}],
                 annual_reports=[{"id": "r", "year": 2022, "submitted": {"meeting": "m"}, "sources": [{"source": "invoice"}],
                                  "equipment_reported": [line("a"), *(line(m, k) for m, k in lines)]}])
    rec["policy_versions"][0]["equipment_listed"] = [line("a", source="ordinance", page=8), line("m2", n, source="ordinance", page=9)]
    def report(**kw):
        out = fnd.calculate(rec, rubric=RUBRIC, catalog={**CATALOG, **catalog}, grades={"look": {"level": "medium"}}, **kw)
        return worded(next(r for r in out if r["element"] == "report_each_model"), Names({m: " ".join(x) for m, x in LINES.items()} | {"a": "Acme A"}, "City Council"))
    r = report()
    assert r["outcome"] == "partial" and not disagrees(r)
    if not maybe:
        assert "other_name" not in r["facts"] and r["gaps"] == ["leaves out the Acme Mavic 2"]
        return
    assert r["gaps"] == ["doesn't name the Acme Mavic 2"]
    assert "A possible mix-up: the report's “Model M3” may be the Acme Mavic 2. The report and the list approved 5/2/2022 both have 6." in shown(r)
    # The body can have had it before the meeting. The list is still the one from the day it took the report up.
    rec["policy_versions"][0]["equipment_listed"][1]["quantity"] = 2
    later = {"id": "ok2", "item": "4", "meeting": "m", "adopted": "2023-04-03", "instrument": "ordinance", "policy_version": "p2", "sources": [{"source": "ordinance", "page": 2}]}
    sent = {**rec, "approval_events": [*rec["approval_events"], later], "annual_reports": [{**rec["annual_reports"][0], "sent": "2023-03-01"}],
            "policy_versions": [*rec["policy_versions"], {**rec["policy_versions"][0], "id": "p2", "equipment_listed": [line("a", source="ordinance", page=8), line("m2", n, source="ordinance", page=9)]}]}
    gone = {"m2": line("m2", n)}
    assert fnd.other_name(sent["annual_reports"][0], sent, gone, {**CATALOG, **catalog}, {})["m2"]["list"] == fnd.relisted(sent["annual_reports"][0], sent, gone) == "2023-04-03"
    rec["policy_versions"][0]["equipment_listed"][1]["quantity"] = n
    # Another agency's report on the same drones, with both names on one line.
    both = {"year": 2022, "types": ["m2", "m3"], "n": 6, "as_written": "Mavic 2/3", "cite": {"source": "rep", "page": 3}}
    r = report(peers={"the Bay PD": {"key": "bay-pd", "name": "Bay PD", "sources": {}, "reports": [], "either": [both]}})
    assert "The Bay PD's report for that year: has 6 “Mavic 2/3”, both names on one line" in shown(r)
    assert {"source": "bay-pd/rep", "page": 3} in r["evidence"]


def test_a_quote_says_what_it_was_for_and_that_calling_it_a_proposal_is_our_reading():
    r = calc(record([event("2023-02-01", line("b", 2), line("c"), kind="quote")]))["acquisition_after_approval", "buy"]
    assert r["outcome"] == "not_met"
    assert shown(r).startswith("What the quote was for: 2 Acme B and 1 Acme C\n") and "We read a price quote as a proposal." in shown(r)
    # Drones for docks and for patrol can be on two lines, and a number can be in words.
    quote = lambda *ns: shown(calc(record([event("2023-02-01", *(line("b", n) for n in ns), kind="quote")]))["acquisition_after_approval", "buy"]).split("\n")[0]
    for ns, words in (((2, 3), "5 Acme B"), ((2, None), "Acme B"), ((2, "several"), "Acme B"), (("several",), "several Acme B")):
        assert quote(*ns) == f"What the quote was for: {words}"
    assert "quote" not in shown(calc(record([event("2023-02-01", line("b", 2))]))["acquisition_after_approval", "buy"]).replace("price quote", "")
    # The law's own words, so the note stays true if they change.
    law = max((ROOT / "assets/ab481/law").glob("gov_7070-7075_*.txt")).read_text()
    assert "quot" not in law and "Soliciting or responding to a proposal" in law


@pytest.mark.parametrize("quoted,ordered,model,want,says", [
    ("2022-06-01", "2022-07-01", "a", "met", "came after the approval"),
    ("2022-03-01", "2022-07-01", "a", "partial", "no approval then for the Acme A"),   # approved 5/2/2022, between the two
    ("2022-03-01", "2022-04-01", "a", "not_met", "no approval then for the Acme A"),
    ("2022-06-01", "2022-07-01", "b", "not_met", "no approval then for the Acme B"),
    ("2021-12-01", "2022-07-01", "a", "met", None),                                    # the law wasn't in force yet
])
def test_an_order_and_its_price_quote_are_one_case(quoted, ordered, model, want, says):
    order = {**event(ordered, line(model)), "quoted": {"date": quoted, "source": "invoice", "page": 3}}
    c = calc(record([order]))
    assert len([k for k in c if k[0] == "acquisition_after_approval"]) == 1
    r = c["acquisition_after_approval", "buy"]
    row = next((x for x in r["rows"] if x["label"].startswith("Its price quote")), None)
    assert (r["outcome"], row and row["says"]) == (want, says)
    if want == "partial":
        assert r["gaps"] == ["no approval of the Acme A yet when it got a price quote"]
    if says:
        assert row["cites"] == [{"source": "invoice", "page": 3}]


def test_a_delivery_is_one_case_with_its_order():
    came = event("2023-06-01", line("b"), kind="delivery", eid="came")
    judged = lambda *events: {k[1] for k in calc(record(events)) if k[0] == "acquisition_after_approval"}
    assert judged(came) == {"came"}
    assert judged(event("2023-02-01", line("b")), came) == {"buy"}
    assert judged(event("2023-02-01", line("b")), {**came, "equipment": [line(None)]}) == {"buy"}  # it doesn't say what came
    assert judged(event("2023-02-01", line("b")), {**came, "equipment": [line("b"), line("c")]}) == {"buy", "came"}  # it also brought a model nobody ordered
    # Another model, an order placed later, one that was called off and one from before the law don't explain it.
    for other in (event("2023-02-01", line("c")), event("2023-08-01", line("b")), {**event("2023-02-01", line("b")), "canceled": True}, event("2021-02-01", line("b"))):
        assert "came" in judged(other, came), other


SWAT_ROW = line(None, owner=SWAT)


@pytest.mark.parametrize("listed,lines,want,says", [
    ([line("a"), line("b")], [line("a"), line("b")], "met", ["Approved models it names: all 2"]),
    ([line("a"), line("b")], [line("a")], "partial", ["Approved models it names: 1 of 2", "Leaves out: the Acme B", "we found no record that it was retired"]),
    ([line("a"), line("b")], [line("c")], "not_met", ["Leaves out: the Acme A and Acme B", "that they were retired", "Named, but not on the approved list: the Acme C"]),
    ([line("a"), line("b")], [line("a"), line(None, could_be=["b", "c"])], "met", []),   # the vague name is scored on the count
    # A line with no model covers none: the law asks for the numbers on each type.
    ([line("a"), line("b")], [line("a"), line(None)], "partial", ["Listed with no model: “Model ?”", "Approved models with no numbers of their own: the Acme B"]),
    ([line("a"), line("b")], [line(None)], "not_met", ["Approved models with no numbers of their own: the Acme A and Acme B", "that they were retired"]),
    ([line("a"), line("b")], [line("a"), SWAT_ROW], "partial", ["Leaves out: the Acme B"]),  # their row can't be our drone
    ([line("a", owner=SWAT)], [line("c")], "not_met", [f"Listed as belonging to: {SWAT}"]),
    ([line(None)], [line("a")], None, []),                                               # a list with no models has none to look for
])
def test_a_report_covers_each_approved_model(listed, lines, want, says):
    r = calc({**lists(listed), **_handed_in(*lines)}).get(("report_each_model", "r"))
    assert (r and r["outcome"]) == want
    for s in says:
        assert s in shown(r)


def _handed_in(*lines, year=2022, on="2023-06-01"):
    return {"meetings": [{"id": "m", "date": on, "sources": ["invoice"]}],
            "annual_reports": [{"id": "r", "year": year, "submitted": {"meeting": "m"}, "equipment_reported": list(lines),
                                "sources": [{"source": "invoice"}]}]}


def test_a_report_owes_nothing_on_a_model_that_is_gone():
    """Taken off the list by the time the report went in, or gotten rid of."""
    dropped = {**lists([line("a"), line("b")], [line("a")]), **_handed_in(line("a"))}
    assert outcome(dropped, "report_each_model", "r") == "met"
    sold = {**lists([line("a"), line("b")]), **_handed_in(line("a")), "equipment_events": [event("2022-08-01", line("b"), kind="disposal")]}
    assert outcome(sold, "report_each_model", "r") == "met"
    # Still on the list the body approved that night: no need to wonder if it was retired.
    again = {**lists([line("a"), line("b")], [line("a"), line("b")]), **_handed_in(line("a"))}
    assert table(again, "report_each_model", "r")[1]["Still on the approved list"] == "yes, on the one approved 5/2/2023"


def test_report_sent_before_the_meeting():
    """A report the agency says it sent earlier is timed from that day, on that record's word."""
    said = {"source": "invoice", "page": 3}
    rec = record(meetings=[{"id": "m", "date": "2023-08-28", "sources": ["invoice"]}],
                 annual_reports=[{"id": "r", "year": 2022, "submitted": {"meeting": "m"}, "sent": "2023-04-20",
                                  "said_by": {"sent": said}, "sources": [{"source": "invoice"}]}])
    got = calc(rec)["report_on_time", "r"]
    assert (got["facts"]["days"], got["outcome"], got["evidence"]) == (353, "met", [said])


def test_a_report_sent_early_answers_for_plans_from_that_day():
    """The day it was sent counts everywhere, so two tables on one page can't give two days. What the report has to list is still
    what was approved when the body took it up: it can drop a model at that meeting."""
    early = {"submitted": {"meeting": "m"}, "sent": "2023-04-20", "said_by": {"sent": {"source": "invoice", "page": 3}}}
    at = {"meetings": [{"id": "m", "date": "2023-08-28", "body": "City Council", "type": "regular"}]}
    r = {**count_report(2022, line("a", 1), seeking=[{"n": 0, "source": "report-2022"}]), **early}
    rec = record([event("2024-06-01", line("c", 2))], annual_reports=[r], **at)
    assert outcome(rec, "report_quantity_sought", "r2022") == "met"  # bought more than a year after it was sent, and less than one after the meeting
    assert "Went to the City Council: 4/20/2023" in shown(calc({**rec, "equipment_events": [event("2023-10-01", line("c", 2))]})["report_quantity_sought", "r2022"])
    dropped = {**lists([line("a"), line("b")], [line("a")]), **at, "annual_reports": [{**r, "sent": "2023-04-20"}]}
    dropped["meetings"] = [*at["meetings"], *dropped.get("meetings", [])]
    assert outcome(dropped, "report_each_model", "r2022") == "met"


def test_a_report_sent_early_is_in_the_papers_of_the_meeting():
    """There was no meeting on the day it was sent."""
    rec = record(meetings=[{"id": "m", "date": "2023-08-28"}], annual_reports=[{"id": "r", "year": 2022, "submitted": {"meeting": "m"}, "sent": "2023-04-20", "sources": [{"source": "invoice"}]}])
    found = fnd.only_in_packet(rec, {"r": ("not_met", {"as_of": "2026-12-01"}, [])})
    assert found[1]["documents"] == [{"report": 2022, "packet": "2023-08-28", "as_of": "2026-12-01"}]
    rec["meetings"][0] |= {"type": "regular", "items": [{"item": "3", "on_consent": True}], "sources": []}
    rec["annual_reports"][0]["submitted"]["item"] = "3"
    assert "At the City Council: 8/28/2023, in one vote with other items" in shown(calc(rec)["community_meeting", "r"])


def test_public_before_the_meeting_by_the_agency_s_word():
    """A report the agency says was public "at least 30 days" before, with no day: shown as its word, and no date is counted from it."""
    said = {"days": 30, "source": "staff", "page": 20, "quote": "at least 30 days prior to this meeting"}
    def rows(saved=None, **more):
        m = {"id": "m", "date": "2024-03-04", "body": "City Council", "type": "regular", "items": [{"item": "3", "title": "x", "sources": []}], "sources": []}
        r = {"id": "r", "year": 2023, "submitted": {"meeting": "m", "item": "3"}, "community_meeting": "m", "public_before": said, "sources": [{"source": "invoice"}], **more}
        rec = record(meetings=[m], annual_reports=[r])
        rec["sources"] = [*rec["sources"], *([saved] if saved else [])]
        got = calc(rec)["community_meeting", "r"]
        return got["outcome"], {x["label"]: (x["says"], x.get("cites", [{}])[0].get("page")) for x in got["rows"]}
    outcome_, table_ = rows()
    assert outcome_ == "met" and table_["Report public"] == ("at least 30 days before the meeting, the agency says. We have no saved copy from then.", 20)
    _, table_ = rows(released="2024-02-20", said_by={"released": {"source": "invoice"}})
    assert table_["Report public"][0] == "2/20/2024, 13 days before the meeting" and table_["Public before that, it says"] == ("at least 30 days before the meeting", 20)
    outcome_, table_ = rows(saved={"id": "page", "kind": "web_capture", "date": "2024-03-14", "reports_not_linked": ["r"]})
    assert outcome_ == "indeterminate" and "It wasn't on the website on 3/14/2024." in table_["Report public"][0], "a saved copy of the page speaks against it"


@pytest.mark.parametrize("instrument,want", [("ordinance", "met"), ("urgency_ordinance", "met"), ("resolution", "incorrect"), ("unknown", "indeterminate")])
def test_approval_by_ordinance(instrument, want):
    assert outcome(record(instrument=instrument), "approval_by_ordinance", "ok") == want


@pytest.mark.parametrize("lines,want", [
    ([line("a", 2)], "met"),
    ([line("a", 2), line(None, 3)], "partial"),
    ([line("a", "several")], "not_met"),
    ([line("a", None, quantity_together=3), line("b", None, quantity_together=3)], "not_met"),    # not a count for each
    ([line("a", 2), line("b", None, owner="Bay PD")], "met"),   # how many another agency has isn't asked
    ([], None),
])
def test_report_quantity_possessed(lines, want):
    rec = record(annual_reports=[{"id": "r", "year": 2024, "equipment_reported": lines, "sources": [{"source": "invoice"}]}])
    assert outcome(rec, "report_quantity_possessed", "r") == want


def reported(*lines, events=(), year=2024, **more):
    """A report for one year, handed in the next March."""
    rec = record(events, meetings=[{"id": "m", "date": f"{year + 1}-03-01", "sources": ["invoice"]}],
                 annual_reports=[{"id": "r", "year": year, "submitted": {"meeting": "m"}, "equipment_reported": list(lines),
                                  "sources": [{"source": "invoice"}]}], **more)
    return calc(rec)["report_quantity_possessed", "r"]


def test_a_report_is_checked_against_the_other_records():
    """A tidy report can still leave out drones the agency plainly has."""
    assert reported(line("a"), events=[event("2024-06-01", line("a"), kind="delivery")])["outcome"] == "met"
    r = reported(line("a"), events=[event("2024-06-01", line("b"), kind="delivery")])
    assert r["outcome"] == "partial" and r["gaps"] == ["leaves out drones it had"]
    assert "Not in it, though other records show the agency had it that year: Acme B" in shown(r)
    # A line that might be the missing model isn't proof it was left out, on either side.
    assert "Not in it" not in shown(reported(line(None, could_be=["a", "b"]), events=[event("2024-06-01", line("b"), kind="delivery")]))
    assert reported(line("a"), events=[event("2024-06-01", line(None, could_be=["b", "c"]), kind="delivery")])["outcome"] == "met"


def test_a_canceled_order_is_not_missing_from_the_report():
    order = event("2023-12-09", line("b"), kind="contract")
    says = "the Acme B, which isn't in the report"
    assert says in shown(reported(line("a"), events=[order]))
    order["canceled"] = True
    assert says not in shown(reported(line("a"), events=[order]))
    assert outcome(record([order]), "acquisition_after_approval", "buy") == "not_met"   # it was still ordered without approval


@pytest.mark.parametrize("on,kind,says", [
    ("2023-12-09", "contract", "Contract of 12/9/2023: the Acme B, which isn't in the report"),  # due by then, not proven
    ("2022-12-09", "contract", ""),
    ("2023-12-09", "quote", ""),            # an offer, not a purchase
    ("2025-06-01", "delivery", "Since then, for the next report: 1 Acme B"),
    ("2025-02-01", "delivery", ""),         # after the year it covers, before it was handed in
])
def test_equipment_near_a_report_is_noted_not_faulted(on, kind, says):
    r = reported(line("a"), events=[event(on, line("b"), kind=kind)])
    assert r["outcome"] == "met"
    assert says in shown(r) if says else shown(r) == "Lines with a model and a number: 1 of 1"


# --- the yearly vote -----------------------------------------------------------

def renewed(*votes, lines=(), **more):
    """A record whose body renewed on each date, on a report naming `lines`."""
    return record(
        meetings=[{"id": d, "date": d} for d in votes],
        annual_reports=[{"id": f"r{d}", "year": int(d[:4]) - 1, "submitted": {"meeting": d},
                         "equipment_reported": list(lines), "sources": [{"source": "report", "page": 4}]} for d in votes],
        renewal_events=[{"id": f"v{d}", "meeting": d, "instrument": "resolution", "result": "renewed",
                         "annual_report": f"r{d}", "sources": [{"source": "minutes", "page": 2}]} for d in votes],
        **more)


def wants(model, n=2):
    return {"as_written": f"Model {model.upper()}", "type": model, "quantity_sought": n}


def test_renewal_vote_is_timed_from_the_vote_before_it():
    c = calc(renewed("2023-05-02", "2024-05-12", "2026-01-10"))
    second, late = c["renewal_vote", "v2024-05-12"], c["renewal_vote", "v2026-01-10"]
    assert (second["outcome"], second["facts"]["days"], second["facts"]["since"]) == ("met", 376, "renewal")
    assert "The vote before it: 5/2/2023\nDue by: 12/31/2024, once each calendar year\nVoted to renew: 5/12/2024, 376 days after" in shown(second)
    assert (late["outcome"], late["gaps"]) == ("not_met", ["none in 2025"])


def test_a_vote_that_did_not_renew_is_not_timed():
    rec = renewed("2023-05-02")
    rec["renewal_events"][0]["result"] = "report_received"
    assert ("renewal_vote", "v2023-05-02") not in calc(rec)


@pytest.mark.parametrize("row,says,want", [
    (line("b"), "equipment the agency already had", "incorrect"),
    (wants("b"), "equipment the agency wanted to buy", "only_planned"),
])
def test_a_model_only_a_renewal_names_is_approved_the_wrong_way(row, says, want):
    """A model has to be in the policy. A vote to renew with a report that names it doesn't put it there. One nobody has bought is still only planned."""
    c = calc(renewed("2023-05-02", lines=[line("a"), row]))
    r = c["policy_approved", "b"]
    assert r["outcome"] == want and f"Listed there as: {says}" in shown(r)
    assert "Vote to renew, 5/2/2023: the City Council had a yearly report that lists this model when it voted. The vote didn't add this model to the policy." in shown(r)
    assert {"source": "minutes", "page": 2} in r["evidence"] and not disagrees(r)
    assert r.get("gaps", []) == (["not added to the policy, only named in a yearly report that was voted on"] if want == "incorrect" else [])
    assert all(((el, "b") in c) == (want == "incorrect") for el in PER_MODEL)


@pytest.mark.parametrize("asks", [{"for": "continued_use", "source": "staff"}, None])
def test_a_vote_on_the_report_so_the_drones_could_stay_in_use(asks):
    """It put no model in the policy either, so it's the same. A vote that only took the report is no step toward approval."""
    rec = renewed("2023-05-02", lines=[line("a"), line("b")])
    vote = rec["renewal_events"][0]
    del vote["result"]
    vote.update({"asks": asks} if asks else {})
    r = calc(rec)["policy_approved", "b"]
    assert r["outcome"] == ("incorrect" if asks else "not_met")
    assert ("Vote on the yearly report, 5/2/2023" in shown(r)) == bool(asks)


def test_a_line_that_could_be_two_models_does_not_say_the_agency_had_either():
    rec = renewed("2023-05-02", lines=[line("a"), line(None, could_be=["b", "c"])])
    assert [v["had"] for v in fnd.named_at_renewal(rec).values()] == [False, False]


def test_a_renewal_settles_nothing_without_a_vote_on_that_report():
    rec = renewed("2023-05-02", lines=[line("a"), line("b")])
    rec["renewal_events"] = []
    assert outcome(rec, "policy_approved", "b") == "not_met"


@pytest.mark.parametrize("on,after", [("2023-04-01", False), ("2023-06-01", True)])
def test_buying_or_flying_a_model_only_a_renewal_names(on, after):
    """Before that vote there was no approval of any kind. After it, there was a vote, and not the one the law asks for."""
    quote = {"date": on, "source": "invoice", "page": 9}
    flight = {"id": "f", "from": on, "to": on, "equipment": [line("b")], "sources": [{"source": "invoice"}]}
    c = calc(renewed("2023-05-02", lines=[line("b")], events=[{**event(on, line("b")), "quoted": quote}], deployments=[flight]))
    r = c["acquisition_after_approval", "buy"]
    assert r["outcome"] == c["use_within_approval", "f"]["outcome"] == ("incorrect" if after else "not_met")
    assert ("no approval then for the Acme B" in shown(r)) != after and "can't tell" not in shown(r) and not disagrees(r)
    assert ("the City Council had voted by then, but not to add the Acme B to the policy" in shown(r)) == after
    assert ("It was in the yearly report the City Council had for its vote of 5/2/2023, which didn't add it to the policy." in shown(r)) == after


def test_a_model_the_agency_only_wants_says_so():
    count = {"id": "plan", "date": "2023-02-01", "says": "plans", "covers": "part", "equipment": [line("b")],
             "sources": [{"source": "invoice"}]}
    says = "Our records: only show that the agency wants it"
    c = calc(record(equipment_counts=[count]))
    assert c["policy_approved", "b"]["outcome"] == "only_planned" and says in shown(c["policy_approved", "b"])
    # It isn't scored on what the policy leaves out about it, and it doesn't count with the rest.
    assert not [el for el in PER_MODEL if (el, "b") in c]
    assert rep.color({"met": 2, "only_planned": 3}) == "green" and rep.color({"only_planned": 3}) == "grey"
    # A price quote is a step that needs approval, and still not a drone in hand.
    c = calc(record([event("2023-03-01", line("b"), kind="quote")]))
    assert (c["policy_approved", "b"]["outcome"], c["acquisition_after_approval", "buy"]["outcome"]) == ("only_planned", "not_met")
    # It did order one, and called the order off.
    off = calc(record([{**event("2023-03-01", line("b")), "canceled": True}]))["policy_approved", "b"]
    assert off["outcome"] == "only_planned" and "Our records: show an order that was canceled, and not that it has any." in shown(off) and says not in shown(off)
    c = calc(record([event("2023-03-01", line("b"))], equipment_counts=[count]))
    assert c["policy_approved", "b"]["outcome"] == "not_met" and says not in shown(c["policy_approved", "b"])
    assert all(c[el, "b"]["outcome"] == "not_met" for el in PER_MODEL)


def test_the_list_of_models_says_which_are_only_planned():
    def planned(*lines, **more):
        rec = record(equipment_counts=[{"id": "plan", "date": "2023-02-01", "says": "plans", "covers": "part", "equipment": list(lines), "sources": [{"source": "invoice"}]}], **more)
        rec["results"] = fnd.calculate(rec, rubric=RUBRIC, catalog=CATALOG, grades={"look": {"level": "medium"}})
        return {m["id"]: m.get("planned", False) for m in rep.models(rec, CATALOG)}
    assert planned(line("b")) == {"a": False, "b": True}
    # A line that could be either of two models gives neither an answer of its own, and still says it's only wanted.
    assert planned(line(None, could_be=["b", "c"])) == {"a": False, "b": True, "c": True}
    assert planned(line(None, could_be=["b", "c"]), events=[event("2023-03-01", line("c"))]) == {"a": False, "b": True, "c": False}


def test_a_line_for_drones_it_wants_is_not_a_count_of_what_it_has():
    rec = renewed("2023-05-02", lines=[line("a", 3), {**wants("b"), "type": None, "could_be": ["b", "c"]}])
    assert outcome(rec, "report_quantity_possessed", "r2023-05-02") == "met"


# --- a vote only to buy ------------------------------------------------------

def bought(on="2023-05-02", **more):
    """The record, with a vote to buy model b that changed no policy."""
    rec = record(**more)
    rec["sources"].append({"id": "contract", "kind": "resolution"})
    rec["approval_events"].append({"id": "to-buy", "kind": "purchase", "adopted": on, "instrument": "resolution", "hearings": [],
                                   "sources": [{"source": "contract"}],
                                   "equipment_approved": [line("a"), line("b", source="contract", page=3)]})
    return rec


def test_a_model_only_a_vote_to_buy_names_is_approved_the_wrong_way():
    c = calc(bought(events=[event("2023-06-01", line("b"))]))
    b = c["policy_approved", "b"]
    assert b["outcome"] == "incorrect" and "Vote to buy, 5/2/2023: by resolution." in shown(b) and "didn't add this model to the policy" in shown(b)
    assert all(c[el, "b"]["outcome"] == "not_met" for el in PER_MODEL) and not disagrees(b)
    assert b["gaps"] == ["not added to the policy, only named in a vote to buy"]
    assert {"source": "contract", "page": 3} in b["evidence"]
    # The vote isn't a policy, so it isn't on the approved list and isn't scored as one.
    assert list(fnd.approvals(bought())) == ["a"]
    assert c["policy_approved", "a"]["outcome"] == "met"
    assert c["approval_by_ordinance", "to-buy"]["outcome"] == "incorrect"


@pytest.mark.parametrize("on,want", [
    ("2023-04-01", "not_met"),   # bought before the vote
    ("2023-05-02", "incorrect"),   # that day
    ("2023-06-01", "incorrect"),   # and after
    ("2023-05", "incorrect"),  # some time that month
])
def test_buying_a_model_only_a_vote_to_buy_names(on, want):
    r = calc(bought(events=[event(on, line("b"))]))["acquisition_after_approval", "buy"]
    assert r["outcome"] == want
    assert ("not listed. The City Council voted to buy it on 5/2/2023, without adding it to the policy." in shown(r)) == (want != "not_met")
    assert ("We can't tell if that vote came first." in shown(r)) == (on == "2023-05") and not disagrees(r)


def test_a_vote_to_buy_beside_other_models():
    """Approved the wrong way is never a "No", and never a "Yes". Beside an approved model, the answer is "Partly"."""
    buys = lambda *ms, **kw: calc(bought(events=[{**event("2023-06-01", *map(line, ms)), **kw}]))["acquisition_after_approval", "buy"]
    assert [buys(*ms)["outcome"] for ms in ("b", "bc", "ab", "abc")] == ["incorrect", "incorrect", "partial", "partial"]
    # A price quote from before the vote, and one from after it.
    early, late = (buys("b", quoted={"date": on, "source": "invoice", "page": 9}) for on in ("2023-04-01", "2023-05-20"))
    assert early["outcome"] == late["outcome"] == "incorrect" and "no approval then for the Acme B" in shown(early)
    assert "Its price quote, 5/20/2023: the City Council had voted by then, but not to add the Acme B to the policy" in shown(late)
    flight = {"id": "f", "from": "2023-06-01", "to": "2023-06-01", "equipment": [line("b")], "sources": [{"source": "invoice"}]}
    flew = calc(bought(deployments=[flight]))["use_within_approval", "f"]
    assert flew["outcome"] == "incorrect" and "The City Council had voted by then, but not to add it to the policy." in shown(flew)
    # Flights that began before the vote weren't under any.
    assert outcome(bought(deployments=[{**flight, "from": "2023-04-01"}]), "use_within_approval", "f") == "not_met"


@pytest.mark.parametrize("more,want", [
    ({"date": "2023-04-01"}, "not_met"),
    ({"date": "2023-06-01"}, "incorrect"),
    ({"date": "2023-09-01", "date_basis": "by", "not_before": "2023-03-01"}, "incorrect"),
])
def test_an_order_of_a_model_only_the_yearly_report_names(more, want):
    """That vote was on the report or the renewal. Nobody voted on the drone itself, and the page doesn't say so."""
    rec = renewed("2023-05-02", lines=[wants("b")], events=[{**event("2023-06-01", line("b")), **more}])
    r = calc(rec)["acquisition_after_approval", "buy"]
    assert r["outcome"] == want and not disagrees(r)
    assert ("It was in the yearly report the City Council had for its vote of 5/2/2023, which didn't add it to the policy." in shown(r)) == (want == "incorrect")
    assert ("We can't tell if that vote came first." in shown(r)) == ("not_before" in more)
    assert "voted to buy" not in shown(r) and "voted on it" not in shown(r)


def test_the_first_vote_that_had_a_model_counts():
    rec = renewed("2024-05-02", lines=[line("b")])
    rec["approval_events"] += bought("2023-05-02")["approval_events"][1:]
    assert fnd.votes_without_policy(rec)["b"]["date"] == "2023-05-02"
    rec["approval_events"][-1]["adopted"] = "2025-05-02"
    assert "purchase" not in fnd.votes_without_policy(rec)["b"]


def test_a_vote_to_buy_starts_no_yearly_clock():
    """Reports and renewals still run from the vote on the policy."""
    rec = bought("2023-05-02", annual_reports=[{"id": "r1", "year": 2022, "released": "2023-06-01", "sources": [{"source": "invoice"}]}])
    without = {**rec, "approval_events": rec["approval_events"][:1]}
    assert fnd.report_gaps(rec) == fnd.report_gaps(without)
    assert fnd.policy_list(rec, "2026-01-01") == fnd.policy_list(without, "2026-01-01")


# --- a person's ruling -------------------------------------------------------

def posted(on, **kw):
    """The record, with policy text the agency posted later that no approval names."""
    rec = record(**kw)
    rec["policy_versions"].append({"id": "web", "stage": "posted", "date": on, "sources": [{"source": "invoice"}],
                                   "differs": [{"about": "Added", "text": "a section"}], "equipment_listed": [line("a"), line("b")]})
    rec["searches"][0]["elements"].append("posted_policy_not_approved")
    return rec


def test_posted_policy_that_was_never_voted_on():
    out = calc(posted("2026-10-01", events=[event("2025-01-01", line("b"))]))
    flag = out["posted_policy_not_approved", "web"]
    assert flag["outcome"] == "met" and shown(flag) == "What we compared: the version on the website, with the one approved 5/2/2022\nCity Council vote on the website version: none that we found\nAdded on the website: a section\nwe found no City Council vote to adopt it"
    # The vote on the version before it still counts, and says which version that was.
    vote = out["approval_by_ordinance", "ok"]
    assert vote["outcome"] == "met" and shown(vote).endswith("On the website now: a different version, with no vote that we found")
    # Posting a longer list doesn't approve what it adds.
    assert out["policy_approved", "b"]["outcome"] == "not_met"
    assert out["acquisition_after_approval", "buy"]["outcome"] == "not_met"


def test_a_vote_found_later_clears_the_posted_policy():
    """Only the approval is added. Nothing about the posted version is edited."""
    rec = posted("2026-10-01", events=[event("2026-11-01", line("b"))])
    rec["results"] = [{"element": "complaint_channel_published", "outcome": "partial", "assumes_no_vote_on": "web",
                       "evidence": [{"source": "invoice"}], "checked": "2026-10-02", "read_in": "invoice"}]
    assert fnd.latest(rec, rec["results"]) == (rec["results"], [])
    rec["approval_events"].append({"id": "second", "adopted": "2026-10-20", "policy_version": "web", "instrument": "resolution",
                                   "sources": [{"source": "invoice"}]})
    out = calc(rec)
    assert ("posted_policy_not_approved", "web") not in out
    assert "On the website now" not in shown(out["approval_by_ordinance", "ok"])
    assert out["approval_by_ordinance", "second"]["outcome"] == "incorrect"
    assert out["policy_approved", "b"]["outcome"] == "met"  # the version's list now counts
    assert out["acquisition_after_approval", "buy"]["outcome"] == "met"
    # A person's reading that rested on there being no vote has to be read again.
    held, left = fnd.latest(rec, rec["results"])
    assert held == [] and "web was the newest posted policy and had no vote" in left[0]


def test_posted_policy_needs_a_search_up_to_its_date():
    out = calc(posted("2026-12-23", searched_to="2026-11"))
    assert out["posted_policy_not_approved", "web"]["outcome"] == "indeterminate"
    assert "On the website now" not in shown(out["approval_by_ordinance", "ok"])


def test_a_typed_finding_overrules_a_calculated_one():
    odd = {"text": "maybe, if it is the A under another name", "right": "unclear"}
    ruling = {"element": "policy_approved", "subject": {"type": "b"}, "outcome": "indeterminate", "facts": {"listed": odd},
              "evidence": [{"source": "invoice"}], "checked": "2026-12-01"}
    rec = record([event("2023-02-01", line("b"))], results=[ruling])
    kw = {"rubric": RUBRIC, "catalog": CATALOG, "grades": {"look": {"level": "medium"}}}
    assert any("calculated from the documents" in e for e in fnd.override_errors(rec, **kw))
    ruling["overrides"] = "not_met"
    assert fnd.override_errors(rec, **kw) == []
    final = {fnd.result_key(r): r for r in fnd.findings(rec, **kw)}
    got = final["policy_approved", None, None, "b"]
    assert {k: got[k] for k in ("outcome", "evidence", "checked")} == {k: ruling[k] for k in ("outcome", "evidence", "checked")}
    # The person's fact goes on top, and the rest still come from the documents.
    assert shown(got) == "On an approved list: maybe, if it is the A under another name\nThe approved list has: Acme A"
    assert "calculated" not in got and "gaps" not in got
    # The findings that build on it follow the ruling.
    assert not any((el, None, None, "b") in final for el in PER_MODEL)
    assert final["acquisition_after_approval", "buy", None, None]["outcome"] == "indeterminate"
    # Once a new document changes the answer it replaced, the calculated one is back.
    rec["approval_events"] += bought("2022-06-01")["approval_events"][1:]
    assert next(r for r in fnd.findings(rec, **kw) if fnd.result_key(r) == ("policy_approved", None, None, "b"))["outcome"] == "incorrect"
    assert fnd.lapsed(rec, **kw) == ["policy_approved b: indeterminate was put in place of not_met, and the documents now say incorrect"]
    rec["approval_events"].pop()
    assert fnd.lapsed(rec, **kw) == []
    # Saying what the documents say isn't overruling them.
    ruling["outcome"] = "not_met"
    assert any("the calculated answer is the same" in e for e in fnd.override_errors(rec, **kw))
    ruling["subject"] = {"type": "c"}
    assert any("nothing is calculated" in e for e in fnd.override_errors(rec, **kw))


def test_repo_stores_no_calculated_finding():
    """What the documents settle is never typed, unless to overrule it."""
    catalog = store.load_equipment()
    for folder in store.agency_paths():
        rec = store.load_agency(folder)
        assert fnd.override_errors(rec, rubric=RUBRIC, catalog=catalog, grades=store.grade_searches(rec, NEGATIVES)) == []


# --- a report's drone counts beside the others on file ------------------------

def count_report(year, *lines, on=None, **more):
    return {"id": f"r{year}", "year": year, "released": on or f"{year + 1}-03-01", "equipment_reported": list(lines),
            "sources": [{"source": f"report-{year}"}], **more}


def mismatch(rec, rid, peers=None):
    out = fnd.calculate(rec, rubric=RUBRIC, catalog=CATALOG, grades={"look": {"level": "medium"}}, peers=peers)
    r = next((r for r in out if r["element"] == "report_count_mismatch" and r["subject"]["id"] == rid), None)
    return (r["outcome"], r["facts"], shown(worded(r, NAMES))) if r else None


THEIRS = "the Next City Police Department"


def next_city(*counts):
    """Next City's own yearly reports: (year, how many drones)."""
    rec = {"agency": {"name": "Next City Police Department"}, "sources": [{"id": f"report-{y}"} for y, _ in counts],
           "annual_reports": [count_report(y, line("b", n)) for y, n in counts]}
    return fnd.peer_counts({"next-city-pd": rec}, CATALOG)


def test_a_neighbors_new_report_changes_the_comparison():
    """Nothing about it is typed here: the other city's next report is enough."""
    rec = record(annual_reports=[count_report(2025, line("b", 3, owner=THEIRS), on="2026-10-12")])
    rec["policy_versions"][0]["equipment_listed"].append(line("b", 3, owner=THEIRS, source="ordinance"))
    outcome_, facts, _ = mismatch(rec, "r2025", next_city((2024, 3)))
    assert outcome_ == "not_met" and facts["owners"][0]["theirs"]["n"] == 3
    outcome_, facts, text = mismatch(rec, "r2025", next_city((2024, 3), (2025, 9)))
    assert outcome_ == "met" and facts["owners"][0]["theirs"] == {
        "date": "2026-03-01", "n": 9, "cite": {"source": "next-city-pd/report-2025"}}
    assert "That agency's own report, 3/1/2026: 9" in text
    # A report that came out later than this one can't show it was wrong.
    assert mismatch(rec, "r2025", next_city((2024, 3), (2026, 9)))[0] == "not_met"


def test_a_neighbors_drones_beside_the_approved_list():
    rec = record(annual_reports=[count_report(2023, line("b", 14, owner=THEIRS))])
    outcome_, facts, text = mismatch(rec, "r2023")
    assert (outcome_, facts["owners"][0]["approved"]) == ("met", 0)
    assert text == f"Drones it lists from {THEIRS}: 14\nThe approved list: none\ncount differs from the approved list"
    # The same number of another model.
    rec["policy_versions"][0]["equipment_listed"].append(line("c", 14, owner=THEIRS, source="ordinance"))
    outcome_, facts, text = mismatch(rec, "r2023")
    assert outcome_ == "met" and facts["owners"][0]["models"] == {"report": ["b"], "approved": ["c"]}
    assert text == (f"Drones it lists from {THEIRS}: 14\nThis report names: the Acme B\nThe approved list names: the Acme C\n"
                    "models differ from the approved list")


@pytest.mark.parametrize("last,now,bought,said,want", [
    (2, 2, 0, None, "not_met"),
    (2, 5, 3, None, "not_met"),
    (2, 4, 3, None, "met"),      # fewer than it had and bought
    (2, 6, 0, None, None),       # our records of what it bought may be short
    (2, 6, 0, 0, "met"),         # it says it bought none
    (2, 6, 0, 4, "not_met"),
])
def test_a_report_beside_the_last_one_and_what_was_bought(last, now, bought, said, want):
    more = {"bought": {"n": said, "source": "report-2024", "page": 1, "quote": "x"}} if said is not None else {}
    lines = [line("a", now - bought), *([line("b", bought)] if bought else [])]
    rec = record([event("2024-05-01", line("b", bought))] if bought else [],
                 annual_reports=[count_report(2023, line("a", last)), count_report(2024, *lines, **more)])
    rec["policy_versions"][0]["equipment_listed"] = [line("a", None, source="ordinance")]
    got = mismatch(rec, "r2024")
    assert (got and got[0]) == want


@pytest.mark.parametrize("ordered,ours", [
    ([], "none"), ([3], "for 3 drones"), ([1, 16], "for 17 drones"), ([None], "1 that doesn't say how many"), ([3, "several"], "for 3 drones and 1 more that doesn't say how many")])
def test_the_agencys_own_number_stands_beside_the_orders_on_file(ordered, ours):
    """The orders are all of that time, also those for a model the last report already lists, and those that give no number."""
    said = {"n": 17, "source": "report-2024", "page": 2, "quote": "x"}
    rec = record([{**event("2024-06-01", line("a", n)), "id": f"e{i}"} for i, n in enumerate(ordered)],
                 annual_reports=[count_report(2023, line("a", 3)), count_report(2024, line("a", 20), bought=said)])
    text = mismatch(rec, "r2024")[2]
    assert "Bought since then, it says: 17" in text and f"Orders we have for that time: {ours}" in text


def test_a_purchase_on_the_day_of_the_report_is_not_in_it():
    rec = record([event("2025-03-01", line("b", 3))], annual_reports=[
        count_report(2023, line("a", 1)), count_report(2024, line("a", 1), period={"from": "2024-07-01", "to": "2025-06-30"})])
    assert mismatch(rec, "r2024")[0] == "not_met"


def test_a_report_beside_another_records_count():
    q = {"id": "q", "date": "2024-02-10", "says": "has", "covers": "unstated", "total": 16, "sources": [{"source": "invoice"}]}
    rec = record(annual_reports=[count_report(2023, line("a", 24))], equipment_counts=[q])
    outcome_, _, text = mismatch(rec, "r2023")
    assert outcome_ == "met" and "2/10/2024: 16, and it doesn't say if that's all of them" in text
    # A count of one program, or one from another year, is about other drones.
    for other in ({"covers": "part"}, {"date": "2022-10-01"}, {"says": "plans"}):
        got = mismatch(record(annual_reports=rec["annual_reports"], equipment_counts=[{**q, **other}]), "r2023")
        assert got is None or got[0] == "not_met", other


def test_every_finding_with_facts_gets_its_table():
    """The page has no blank finding where there are facts to show."""
    for folder, rec in store.load_with_findings().items():
        for r in rec["results"]:
            if r.get("facts") and r["element"] in {*TABLES, *TYPED}:
                assert r.get("rows"), (folder, fnd.result_key(r))


def test_a_status_says_what_its_rows_say():
    """The store check holds every table to its status (ab481_wording.disagrees)."""
    seen = set()
    for folder, rec in store.load_with_findings().items():
        for r in rec["results"]:
            if r.get("facts") and r.get("rows"):
                assert not disagrees(r), (folder, fnd.result_key(r), r["rows"], r.get("gaps"))
                seen.add(r["outcome"])
    assert {"met", "partial", "incorrect", "indeterminate", "not_found"} <= seen


@pytest.mark.parametrize("outcome,facts,fits", [
    ("met", {"A": "made", "B": "made"}, True),
    ("met", {"A": "made", "B": "not_made"}, False),
    ("partial", {"A": "made", "B": "not_made"}, True),
    ("partial", {"A": "not_made", "B": "not_made"}, False),
    ("not_met", {"A": "not_made"}, True),
    ("indeterminate", {"A": "unknown"}, True),
    ("indeterminate", {"A": "made"}, False),
])
def test_a_status_its_table_does_not_fit(outcome, facts, fits):
    r = worded({"element": "approval_findings", "outcome": outcome, "facts": facts}, Names({}, "City Council"))
    assert bool(disagrees(r)) != fits


def test_typed_facts_read_from_the_map():
    names = Names({"a": "Acme A"}, "City Council")
    rows, gaps = typed_lines("approval_findings", {"looked_in": ["ordinance", "minutes"], "ordinance_requires": "yes", "A": "not_made",
                                                   "C": {"text": "decided out loud", "right": True}}, names)
    assert [(x["label"], x["says"], x.get("ok")) for x in rows] == [
        ("There's no reasonable alternative", "not decided", False), ("The cost is reasonable", "decided out loud", True),
        ("Where we looked", "the ordinance and the minutes", None), ("The ordinance itself", "says the City Council must decide these first", None)]
    assert gaps == ["no decision on alternatives"]
    # A use with no date leaves open whether it had to be on the list.
    rows, gaps = typed_lines("collaboration_approved", {"listed": "own_only", "dates": "not_given"}, names)
    assert ([x["ok"] for x in rows], gaps) == (["unclear", "unclear"], [])
    assert typed_lines("collaboration_approved", {"before": 3}, names)[1] == ["3 of the uses came before the vote"]
    assert typed_lines("policy_manufacturer_description", {"describes": "a"}, names)[0][0]["says"] == "the Acme A"


def test_a_typed_fact_needs_words_for_it():
    assert not fact_errors("approval_findings", {"A": "made", "C": {"text": "x"}, "looked_in": ["minutes"], "drones_since": "2020"})
    assert len(fact_errors("approval_findings", {"A": "maybe", "looked_in": ["attic"], "drones_since": 2020, "Z": "made"})) == 4
    assert fact_errors("equipment_in_scope", {"A": "made"})


def test_the_map_of_facts():
    """Every element in it is in the rubric, each fact has one way to be said, and what the law asks for
    has a gap to name when it is missing."""
    rubric = {e["id"]: e for e in store.load_rubric()["elements"]}
    assert set(TYPED) <= set(rubric) and set(TABLES) <= set(rubric) and not set(TYPED) & set(TABLES)
    assert {e for e, x in rubric.items() if x["tier"] == "flag"} == FLAGS
    kinds = ("values", "count", "each", "day", "model", "models", "words", "hidden")
    for el, facts in TYPED.items():
        for key, spec in facts.items():
            assert sum(k in spec for k in kinds) == 1 and ("label" in spec) != ("hidden" in spec), (el, key)
            for x in [spec, *spec.get("values", {}).values()]:
                assert x.get("ok") is False or "gap" not in x, (el, key)
                assert set(x.get("unsettles", [])) <= set(facts), (el, key)


# --- costs --------------------------------------------------------------------

def upkeep(amount, src="ordinance", **more):
    return {"for": "upkeep", "amount": amount, "source": src, "page": 9, **more}


def costed(policy_costs=None, report_costs=None, funds=(), events=(), report_lines=None, **more):
    rec = record(events, annual_reports=[count_report(2024, *(report_lines or [line("a", 1), line("b", 2)]), costs=report_costs, funds=list(funds))]
                 if report_costs is not None else [], **more)
    rec["sources"] += [{"id": "report-2024", "kind": "annual_report"}, {"id": "posted", "kind": "annual_report"},
                       {"id": "staff", "kind": "staff_report"}]
    if policy_costs is not None:
        rec["policy_versions"][0]["costs"] = policy_costs
    return rec


@pytest.mark.parametrize("costs,price,want", [
    ([], None, "not_met"),                                          # read, and gives none
    ([upkeep(300)], 5000, "met"),
    ([upkeep(300)], None, "partial"),
    ([], 5000, "partial"),
    ([{**upkeep(0), "given": "tbd"}], None, "not_met"),
    ([upkeep(300, hidden=True)], 5000, "partial"),
])
def test_a_policy_has_to_give_a_price_and_a_yearly_cost(costs, price, want):
    costs = [{k: v for k, v in c.items() if not (k == "amount" and "given" in c)} for c in costs]
    rec = costed(costs)
    if price:
        rec["policy_versions"][0]["equipment_listed"][0]["cost"] = price
    assert outcome(rec, "policy_fiscal_impact", "a") == want


def test_a_policy_nobody_read_for_costs_has_no_finding():
    assert outcome(costed(), "policy_fiscal_impact", "a") is None


def test_one_figure_for_several_models_is_partial():
    rec = costed([upkeep([1000, 2500], covers="replacement parts")])
    lines = rec["policy_versions"][0]["equipment_listed"]
    lines[0]["cost"] = 5000
    assert outcome(rec, "policy_fiscal_impact", "a") == "met"  # the only model on the list
    lines.append(line("b", source="ordinance", cost=700))
    assert table(rec, "policy_fiscal_impact", "a") == (
        "partial", {"Price": "one for each model", "Each year": "$1,000 to $2,500 for all the drones together (replacement parts)"},
        ["no yearly cost for each model"])


def test_a_contract_signed_later_shows_beside_the_policys_figure():
    """The policy said $300 a year. Adding the contract's file is all it takes."""
    rec = costed([upkeep(300)])
    assert set(table(rec, "policy_fiscal_impact", "a")[1]) == {"Price", "Each year"}
    rec["equipment_events"] = [{**event("2024-12-09", line("a", 2), kind="contract"),
                                "payments": {"each_year": 200000, "years": 10, "also": "other software", "source": "invoice", "page": 4}}]
    assert table(rec, "policy_fiscal_impact", "a")[1]["Contract of 12/9/2024"] == "$200,000 a year, for drones and other software"


R24 = "report-2024"


@pytest.mark.parametrize("costs,funds,want", [
    ([], [], "not_met"),
    ([{"for": "start", "amount": 40000}, {"for": "plan", "amount": 150000}], [], "not_met"),  # old and hoped-for prices only
    ([{"for": "upkeep", "given": "tbd"}], [{"from": "a grant"}], "not_met"),
    ([upkeep(15000, R24)], [], "incorrect"),                                    # one figure for every drone, and no source
    ([upkeep(15000, R24)], [{"from": "a grant"}], "partial"),                   # the source is right
    ([upkeep(15000, R24), {"for": "training", "amount": 50}], [], "partial"),   # the training cost is right
    ([{"for": "total", "amount": 6900}], [{"from": "a grant"}], "partial"),   # doesn't say what it covers
    ([upkeep(300, R24, types=["a"]), {"for": "training", "amount": 50}, {"for": "staff", "amount": 900}], [{"from": "a grant"}], "met"),
    ([upkeep(300, R24, types=["a"]), {"for": "training", "amount": 50}, {"for": "staff", "amount": 100, "only": "a license"}],
     [{"from": "a grant"}], "partial"),
])
def test_what_a_reports_costs_have_to_cover(costs, funds, want):
    rec = costed(report_costs=[{"source": R24, "page": 5, **c} for c in costs], funds=[{"source": R24, **f} for f in funds])
    assert outcome(rec, "report_costs", "r2024") == want


def test_two_copies_of_a_report_that_differ():
    """A second copy adds its own figures, and the table has both."""
    rec = costed(report_costs=[{"for": "plan", "amount": 61000, "count": 2, "source": R24}, {"for": "training", "amount": 15000, "source": R24}],
                 funds=[{"from": "a state fund", "source": R24}])
    rec["annual_reports"][0]["submitted"] = {"meeting": "m"}
    rec["meetings"] = [{"id": "m", "date": "2025-03-01"}]
    next(s for s in rec["sources"] if s["id"] == R24)["meeting"] = "m"
    assert "copy" not in str(table(rec, "report_costs", "r2024"))
    rec["annual_reports"][0]["costs"] += [{"for": "plan", "amount": 81000, "count": 2, "source": "posted"},
                                          {"for": "training", "amount": 8000, "source": "posted"}]
    rec["annual_reports"][0]["funds"].append({"from": "a federal grant", "source": "staff"})
    outcome_, rows, gaps = table(rec, "report_costs", "r2024")
    assert rows["New drones planned"] == "$61,000 for 2 drones; the copy on the agency's website says $81,000"
    assert rows["Training"] == "$15,000; the copy on the agency's website says $8,000"
    assert rows["Next year's money"] == "from a state fund; the staff report with it says a federal grant"
    assert (outcome_, gaps) == ("partial", ["no yearly cost", "no staff cost"])


def test_an_order_that_brings_no_drones_needs_no_approval():
    """A service contract is typed with an empty list. One line with no model and no number means that the record doesn't say."""
    key = ("acquisition_after_approval", "buy")
    assert key not in calc(record([event("2023-01-01", kind="contract")]))
    assert calc(record([event("2023-01-01", line(None, None), kind="contract")]))[key]["outcome"] == "indeterminate"


# --- how many more -------------------------------------------------------------

def plans(report_lines, seeking, events=(), later=None, **more):
    """What the report for 2024, released 3/1/2025, says about getting more. Its own day, the first row, is left out."""
    reports = [count_report(2024, *report_lines, **({"seeking": [{"source": "report-2024", **x} for x in seeking]} if seeking is not None else {}))]
    r = calc(record(events, annual_reports=reports + ([later] if later else []), **more)).get(("report_quantity_sought", "r2024"))
    return r and (r["outcome"], shown(r).removeprefix("Public by: 3/1/2025\n"))


SOUGHT = {"as_written": "Model B", "type": "b", "quantity_sought": 2, "source": "report-2024"}
BUY_C = event("2025-06-01", line("c", 2, source="invoice"))


@pytest.mark.parametrize("lines,seeking,events,want", [
    ([], [{"n": 0}], [], "met"),
    ([], [{"n": 0}], [BUY_C], "not_met"),                                  # said none, then bought
    ([], [{"n": 0}], [event("2027-06-01", line("c", 2))], "met"),          # more than a year later
    ([], [{"n": 0}], [event("2025-06-01", line("c", 2, owner=THEIRS))], "met"),  # someone else's
    ([], [], [{**BUY_C, "date_basis": "scheduled"}], "indeterminate"),     # due, so nobody knows yet
    ([], [{"n": 2}], [], "incorrect"),                                     # no model, and the law asks for each type
    ([], [{"n": 3, "owner": THEIRS}], [], "not_applicable"),               # nothing about its own plans
    ([], [{"n": 3, "owner": THEIRS}], [BUY_C], "not_met"),                 # and then it bought its own
    ([], [], [], "not_applicable"),                                        # read, and it says nothing
    ([], [], [BUY_C], "not_met"),
    # Getting it for a while counts too, and so does an order that was called off. The rest only shows that it was looking.
    *[([], [], [event("2025-06-01", line("c", 2), kind=k)], "not_met") for k in ("contract", "donation", "lease", "loan", "trial", "demo")],
    ([], [], [{**BUY_C, "canceled": True}], "not_met"),
    *[([], [], [event("2025-06-01", line("c", 2), kind=k)], "indeterminate") for k in ("quote", "rfp", "proposal_response", "grant", "2576a_request")],
    ([], [{"n": 1}], [BUY_C], "not_met"),                                  # and then bought more than that
    ([], [{"given": "vague"}], [], "not_met"),
    ([{**SOUGHT, "quantity_sought": 0}], [], [], "met"),                   # a 0 on its line says the same as "none"
    ([{**SOUGHT, "quantity_sought": 0}], [], [BUY_C], "not_met"),
    ([{**SOUGHT, "quantity_sought": "several"}], [], [], "not_met"),       # a model with no number
    ([{**SOUGHT, "quantity_sought": "several"}, {**SOUGHT, "as_written": "Model C", "type": "c"}], [], [], "partial"),
    ([{"as_written": "Drones", "type": None, "quantity_sought": "several"}], [], [BUY_C], "not_met"),
    ([SOUGHT], [], [], "met"),
    ([SOUGHT], [], [event("2025-06-01", line("b", 2))], "met"),
    ([SOUGHT], [], [BUY_C], "partial"),                                    # bought a model it didn't name
    ([SOUGHT], [], [{**BUY_C, "date_basis": "by"}], "indeterminate"),      # but maybe before the report
    ([SOUGHT], [], [{**BUY_C, "date_basis": "by", "equipment": [line("b", 2)]}], "met"),
    ([SOUGHT], [{"n": 3}], [], "partial"),                                 # names a model for two of five
    ([SOUGHT], [], [event("2025-01-05", {"as_written": "more drones", "type": None}, kind="donation")], "met"),
    ([], [{"given": "bought"}], [], "not_applicable"),                     # what it has bought doesn't say what it wants
    ([SOUGHT], [{"given": "vague"}], [], "partial"),                       # and maybe more
    ([], [{"given": "bought"}], [event("2025-01-05", {"as_written": "more drones", "type": None}, kind="donation")], "indeterminate"),
])
def test_what_a_report_says_it_wants_beside_what_came_next(lines, seeking, events, want):
    assert plans([line("a", 1), *lines], seeking, events)[0] == want


NOTHING = "Drones it then ordered or asked for, within a year: none in our records"


def test_another_agencys_plan_is_shown_and_not_judged():
    says = lambda lines, seeking=(), events=(): plans([line("a", 1), *lines], list(seeking), events)
    either = {**SOUGHT, "as_written": "Model B or C", "type": None, "could_be": ["b", "c"], "owner": THEIRS}
    assert says([either]) == ("not_applicable", f"Drones it wants for itself: none listed\nPlans it mentions for {THEIRS}: 2 Model B or C\n{NOTHING}")
    outcome_, text = says([{**SOUGHT, "owner": THEIRS}], [{"given": "vague", "owner": THEIRS}])
    assert f"Plans it mentions for {THEIRS}: 2 Acme B and more, with no number or model\n" in text
    assert f"for {THEIRS}: 2 Acme B\n" in says([{**SOUGHT, "owner": THEIRS}, {**SOUGHT, "as_written": "Model A", "type": "a", "quantity_sought": 0, "owner": THEIRS}])[1]
    assert f"for {THEIRS}: the Acme B, with no number and 3 drones with no model\n" in says([{**SOUGHT, "quantity_sought": "several", "owner": THEIRS}], [{"n": 3, "owner": THEIRS}])[1]
    # It then bought the model it wants, one the report lists because the agency has it, and one it names for the other agency.
    bought = [event("2025-06-01", line("b", 1), line("a", 1), line("c", 1))]
    outcome_, text = says([SOUGHT, {**SOUGHT, "as_written": "Model C", "type": "c", "owner": THEIRS}], events=bought)
    assert outcome_ == "partial" and "the Acme A or the Acme C." in text


@pytest.mark.parametrize("entry,want", [
    ({"equipment": [line("a", 2), line("b", 1), line("a", 1), line("c", 4, owner=THEIRS), line("dock", 3)]}, {"n": 4, "models": {"a": 3, "b": 1}}),
    ({"equipment": [line("a", None, quantity_together=7), line("b", None, quantity_together=7)]}, {"n": 7, "models": {"a": None, "b": None}}),
    ({"equipment": [line("a", 2), {"as_written": "a drone", "type": None}]}, {"n": 3, "models": {"a": 2}, "least": True}),
    ({"equipment": [line("a", None)]}, {"n": 1, "models": {"a": None}, "least": True}),
    *[({"equipment": lines}, {"n": 3, "models": {"a": None}, "least": True}) for lines in ([line("a", None), line("a", 2)], [line("a", 2), line("a", None)])],
    ({"equipment": [{"as_written": "drones", "type": None}]}, {"n": 1, "models": {}, "least": True, "blank": True}),
    ({"equipment": [line("dock", 3)]}, {"n": 0, "models": {}}),
    ({"equipment": [line("a", 2), line("b", 0)]}, {"n": 2, "models": {"a": 2}}),
    ({"says": "plans", "total": 3}, {"n": 3, "models": {}}),
    ({"says": "plans", "total": 8, "equipment": [line("c", 3)]}, {"n": 8, "models": {"c": 3}}),
    ({"says": "plans", "total": 8, "equipment": [line("c", 3), line("b", 5, owner=THEIRS)]}, {"n": 3, "models": {"c": 3}}),
    ({"says": "plans"}, {"n": 1, "models": {}, "least": True, "blank": True}),
    ({"kind": "contract"}, {"n": 0, "models": {}}),
])
def test_how_many_drones_a_paper_is_for(entry, want):
    assert fnd.drones_in(entry, {**CATALOG, "dock": {"kind": "dock"}}) == want


def test_whether_one_paper_can_be_for_the_drones_of_another():
    step = {"n": 4, "models": {"c": 3, "b": 1}}
    assert fnd.within(step, {"c": 3, "b": 1}) and not fnd.within(step, {"c": 1, "b": 5}) and not fnd.within({**step, "n": 5}, {"c": 3, "b": 1})
    assert fnd.within({"n": 1, "models": {"c": None}}, {"c": 2}) and not fnd.within({"n": 3, "models": {}}, {"c": 3})


def test_a_report_nobody_read_for_its_plans_has_no_finding():
    assert plans([line("a", 1)], None) is None
    assert plans([line("a", 1)], []) == ("not_applicable", f"What it says the agency wants: it doesn't say\n{NOTHING}")


def asks(day, *lines, action="pulled", papers="staff", at="regular"):
    """An item before the City Council that would let the agency get drones. action: what became of it, if it didn't pass."""
    return {"equipment_counts": [{"id": "ask", "date": day, "says": "plans", "covers": "part", "equipment": list(lines), "sources": [{"source": "staff", "page": 1}]}] if lines else [],
            "meetings": [{"id": "m", "date": day, "body": "City Council", "type": at, "items": [{"item": "8", "title": "x", "sources": [papers], **({"action": action} if action else {})}]}]}


def test_an_item_before_the_council_shows_a_plan_as_an_order_does():
    """The report's answer can't depend on what the governing body did with the item."""
    three = line("c", 3)
    says = lambda lines=(), seeking=({"n": 0},), events=(), **kw: plans([line("a", 1), *lines], seeking, events, **kw)
    assert says(**asks("2025-08-04", three)) == ("not_met", "What it says the agency wants: none\nPlan of 8/4/2025: 3 Acme C. The agenda item for the City Council "
                                                 "meeting of 8/4/2025 was taken off the agenda before a vote.\nnames none, but the agency then told the City Council it wanted 3 drones")
    for action, words in (("voted_down", "was voted down.\n"), ("continued", "was put off to a later meeting before a vote.\n"), (None, "It was on the agenda of the City Council meeting of 8/4/2025.\n")):
        outcome_, text = says(**asks("2025-08-04", three, action=action))
        assert outcome_ == "not_met" and words in text
    assert says(**asks("2025-08-04", three, at="committee"))[0] == "met"
    only_total = asks("2025-08-04")  # the paper gives a number and no models
    only_total["equipment_counts"] = [{"id": "ask", "date": "2025-08-04", "says": "plans", "covers": "part", "total": 3, "sources": [{"source": "staff"}]}]
    assert says(**only_total)[1].endswith("the agency then told the City Council it wanted 3 drones")
    assert says(**asks("2026-03-02", three))[0] == "met"               # more than a year later
    assert says(seeking=[], **asks("2025-08-04", three))[0] == "not_met"
    outcome_, text = says([SOUGHT], [], **asks("2025-08-04", three, line("b", 2)))
    assert outcome_ == "partial" and text.endswith("doesn't say the agency wants the Acme C it then told the City Council about")
    # A price quote from before the report counts from the day it was on the agenda.
    quote = event("2025-02-20", three, kind="quote")
    assert says(events=[quote])[0] == "met"
    assert says(events=[quote], **asks("2025-03-17", papers="invoice"))[0] == "not_met"
    # An order is from its own day, wherever its contract was filed.
    assert says(events=[BUY_C], **asks("2025-08-04", papers="invoice", action=None))[1].endswith("Purchase of 6/1/2025: 2 Acme C\nnames none, but the agency then got or ordered 2 drones")
    # An order that may be from another year doesn't take its place either.
    assert says(events=[{**BUY_C, "date": "2025", "equipment": [three]}], **asks("2025-08-04", three))[1].endswith("the agency then told the City Council it wanted 3 drones")
    # One that isn't filed under the item doesn't take its place, whatever the number.
    for n in (1, 3):
        assert says(events=[event("2025-06-10", line("c", n), kind="quote")], **asks("2025-08-04", three))[1].endswith("the agency then told the City Council it wanted 3 drones")
    # In one item with the next yearly report it counts all the same, unless that report says so too.
    later = lambda *seeking: count_report(2025, line("a", 1), on="2025-08-04", submitted={"meeting": "m", "item": "8"}, seeking=list(seeking))
    assert says(later=later(), **asks("2025-08-04", three, action=None))[0] == "not_met"
    assert says(later=later({"n": 3, "type": "c", "source": "staff"}), **asks("2025-08-04", three, action=None))[0] == "met"
    # An order still to come was only asked for. The council of another city isn't this agency's.
    due = {**event("2026-01-15", three), "date_basis": "scheduled", "meeting": "m", "item": "8"}
    assert says(events=[due], **asks("2025-08-04", action=None))[1].endswith("Purchase due 1/15/2026: 3 Acme C. It was on the agenda of the City Council meeting of 8/4/2025.\n"
                                                                              "names none, but the agency then told the City Council it wanted 3 drones")
    elsewhere = asks("2025-08-04", three)
    elsewhere["meetings"][0]["body"] = "Half Moon Bay City Council"
    assert says(**elsewhere)[0] == "met"


def test_what_became_of_an_item_has_words_for_each():
    """The schema's list and the words for it. The page prints them too."""
    schema = json.loads((store.AB481 / "schema" / "agency.schema.json").read_text())
    assert set(schema["$defs"]["meeting"]["properties"]["items"]["items"]["properties"]["action"]["enum"]) == set(FATES)


def test_one_purchase_is_not_counted_twice():
    """Postponed in August and bought in October: that can be one purchase, also when it's another model that it bought."""
    says = lambda bought, asked, n=3: plans([line("a", 1)], [{"n": n}], [event("2025-10-06", bought)], **asks("2025-08-04", asked, action="postponed"))
    some = {"as_written": "drones", "type": None, "quantity": 3}
    assert says(some, line("c", 3))[0] == says(line("c", 3), some)[0] == says(line("c", 3), line("c", 3))[0] == "incorrect"  # the three it said
    assert says(line("b", 3), line("c", 3))[0] == "incorrect"
    assert says(line("b", 4), line("c", 3))[1].endswith("the agency then got or ordered 4 drones")
    assert "Plan of" not in says(line("c", 3), line("c", 3))[1]
    # Bought in June, and the council was asked to approve it in August.
    assert "Plan of" not in plans([line("a", 1)], [{"n": 3}], [event("2025-06-02", line("c", 3))], **asks("2025-08-04", line("c", 3)))[1]
    # Two orders are two purchases.
    assert plans([line("a", 1)], [{"n": 3}], [BUY_C, event("2025-09-01", line("c", 2), eid="again")])[1].endswith("the agency then got or ordered 4 drones")
    # A trial and the order after it can be for the same ones.
    for tried, n in ((2, 2), (5, 5)):
        assert plans([line("a", 1)], [{"n": 1}], [event("2025-04-01", line("c", tried), kind="trial", eid="trial"), BUY_C])[1].endswith(f"the agency then got or ordered {n} drones")
    # Two items can be about the same three, if one doesn't name the model.
    twice = asks("2025-08-04", line("c", 3))
    twice["equipment_counts"].append({**twice["equipment_counts"][0], "id": "again", "equipment": [some]})
    assert plans([line("a", 1)], [{"n": 0}], **twice)[1].endswith("the agency then told the City Council it wanted 3 drones")
    twice["equipment_counts"][0]["equipment"] = [some]
    assert plans([line("a", 1)], [{"n": 0}], **twice)[1].endswith("the agency then told the City Council it wanted 3 drones")
    # It asked for more than it then bought, of the same model or another.
    for asked in ([line("c", 3), line("b", 2)], [line("b", 5)], [line("b", 2), {"as_written": "drones", "type": None, "quantity": 3}]):
        outcome_, text = plans([line("a", 1)], [{"n": 2}], [event("2025-10-06", line("b", 2))], **asks("2025-08-04", *asked))
        assert "Plan of 8/4/2025: " in text and text.endswith("the agency then told the City Council it wanted 5 drones")
    # The page links the first two places: the report, and what the note is about.
    r = calc(record([event("2025-10-06", line("b", 2))], annual_reports=[count_report(2024, seeking=[{"n": 2, "source": "report-2024"}])], **asks("2025-08-04", line("b", 5))))
    assert [c["source"] for c in r["report_quantity_sought", "r2024"]["evidence"]] == ["report-2024", "staff", "invoice"]
    # A delivery is the order's, if there's one on file.
    came = {**event("2025-11-01", line("c", 2), kind="delivery"), "id": "came"}
    for bought in ("2025-02-03", "2025-06-01"):
        assert "Delivery" not in plans([line("a", 1)], [], [event(bought, line("c", 2)), came])[1]
    assert plans([line("a", 1)], [], [event("2025-02-03", line("c", 2)), came])[0] == "not_applicable"
    assert plans([line("a", 1)], [], [event("2026-06-01", line("c", 2)), came])[0] == "indeterminate"  # that order came later
    assert "Delivery" not in plans([line("a", 1)], [], [event("2025-02-03", line("c", 2)), {**came, "equipment": [{"as_written": "the drones", "type": None}]}])[1]


def test_a_report_that_only_says_maybe_gets_one_note():
    outcome_, text = plans([line("a", 1)], [{"given": "vague"}], [event("2025-03-01", line("c", 2))])
    assert outcome_ == "not_met" and text.endswith("Purchase of 3/1/2025, the same day: 2 Acme C\ndoesn't say how many or which model")


def test_an_order_that_turns_up_changes_the_table():
    before, after = plans([line("a", 1)], [{"n": 0}]), plans([line("a", 1)], [{"n": 0}], [BUY_C])
    assert before == ("met", "What it says the agency wants: none")
    assert after == ("not_met", "What it says the agency wants: none\nPurchase of 6/1/2025: 2 Acme C\nnames none, but the agency then got or ordered 2 drones")


def test_the_table_of_a_report_starts_with_its_day_and_links_what_the_answer_rests_on():
    """Everything else in it is before that day or after it. One that has nothing beside it needs no day."""
    def says(*events, n=0, **more):
        seeking = [] if n is None else [{"n": n, "source": "report-2024"}]
        rec = record(events, annual_reports=[count_report(2024, line("a", 1), seeking=seeking, **more)], meetings=[{"id": "m", "date": "2025-03-17", "body": "City Council", "type": "regular"}])
        r = calc(rec)["report_quantity_sought", "r2024"]
        return shown(r), [c["source"] for c in r["evidence"]]
    assert says()[0] == "What it says the agency wants: none"
    assert says(BUY_C)[0].startswith("Public by: 3/1/2025\nWhat it says") and says(BUY_C, submitted={"meeting": "m"})[0].startswith("Went to the City Council: 3/17/2025\nWhat it says")
    # Also when it has no words to cite. Of two orders, the one that settles it comes before a newer one that leaves something open.
    gift = {**event("2026-02-04", {"as_written": "drones", "type": None}, kind="donation", eid="gift"), "sources": [{"source": "ordinance"}]}
    assert says(n=None)[1] == ["report-2024"] and says(gift, BUY_C, n=None)[1] == ["report-2024", "invoice", "ordinance"]
    assert says({**gift, "kind": "quote"}, n=None)[1] == ["report-2024", "ordinance"]  # a paper that counts for nothing is linked too
    # The order in the place of one that was called off, known by the same day.
    first = {**event("2025-06-01", line("b", 2), eid="first"), "canceled": True}
    assert says(BUY_C, first)[0].index("canceled: 2 Acme B") < says(BUY_C, first)[0].index(": 2 Acme C")
    # A trial counts, as we read the law, and the table says so.
    for kind, more, words in (("trial", {}, "a trial"), ("demo", {}, "a demonstration"), ("trial", {"canceled": True}, "a trial")):
        assert f"The rule covers: {words} too, as we read it" in says({**BUY_C, "kind": kind, **more})[0]


def test_a_model_the_report_lists_is_not_left_out_of_it():
    """It lists model A as one the agency has, and doesn't say that the agency wants more. Two orders make one note."""
    orders = [event("2025-06-01", line("a", 1)), {**event("2025-09-01", line("c", 2)), "id": "second"}]
    outcome_, text = plans([line("a", 1), SOUGHT], [], orders)
    assert outcome_ == "partial" and "leaves out" not in text and "doesn't name" not in text
    assert text.endswith("doesn't say the agency wants the Acme A or the Acme C it then got or ordered")
    # An order that was called off later was still an order.
    called_off = {**BUY_C, "canceled": True}
    outcome_, text = plans([line("a", 1), SOUGHT], [], [called_off])
    assert outcome_ == "partial" and text.endswith("doesn't say the agency wants the Acme C it then got or ordered")
    assert plans([line("a", 1)], [{"n": 0}], [called_off])[1].endswith("Purchase of 6/1/2025, canceled: 2 Acme C\nnames none, but the agency then ordered 2 drones")
    # The next report says it bought more than the orders on file. The order that makes it a "partly" stays in the table.
    outcome_, text = plans([line("a", 1), SOUGHT], [], [orders[1]], later=count_report(2025, line("a", 1), line("c", 2), bought={"n": 17, "source": "report-2025", "quote": "x"}))
    assert outcome_ == "partial" and "The next report says it bought: 17. Some may be from before this report.\nPurchase of 9/1/2025: 2 Acme C" in text
    # One it got and one it asked for.
    text = plans([line("a", 1), SOUGHT], [], [orders[0]], **asks("2025-08-04", line("c", 3)))[1]
    assert text.endswith("doesn't say the agency wants the Acme A, which it then got or ordered, or the Acme C, which it then told the City Council about")
    text = plans([line("a", 1), SOUGHT], [], [BUY_C], **asks("2025-08-04", line("c", 5)))[1]
    assert "Plan of 8/4/2025: 5 Acme C." in text and text.endswith("doesn't say the agency wants the Acme C it then got or ordered")


def test_an_order_the_reports_list_can_have_in_it():
    """The council buys more on the night it has the report, or nobody knows if that was earlier. The report can only
    list those drones if it lists more than the one before it did."""
    def says(order, then, now, seeking=({"n": 0},), **more):
        reports = [count_report(2023, line("a", 1), *([line("c", then)] if then else []), on="2024-03-01"),
                   count_report(2024, line("a", 1), line("c", now), on="2025-03-01", seeking=[{"source": "report-2024", **x} for x in seeking], **more)]
        r = calc(record([order], annual_reports=reports))["report_quantity_sought", "r2024"]
        return r["outcome"], shown(r)
    that_night = event("2025-03-01", line("c", 3))
    for then, now, want in ((0, 3, "met"), (2, 5, "met"), ("several", 5, "met"), (5, 5, "not_met"), (4, 5, "not_met")):
        outcome_, text = says(that_night, then, now)
        assert outcome_ == want and ("Purchase of 3/1/2025, the same day: 3 Acme C" in text) == (want == "not_met"), (then, now)
    assert says(that_night, 5, 5, seeking=())[0] == "not_met" and says(that_night, 2, 5, seeking=())[0] == "not_applicable"
    # From before the older report or after it, as far as anybody knows.
    by = {**event("2025-06-01", line("c", 3)), "date_basis": "by"}
    assert says(by, 5, 5)[0] == says({**by, "not_before": "2024-02-01"}, 5, 5)[0] == "met"  # it may be what both of them list
    outcome_, text = says({**by, "not_before": "2024-04-01"}, 5, 5)
    assert outcome_ == "indeterminate" and "Purchase by 6/1/2025: 3 Acme C. That may have been before this report." in text
    assert says({**by, "not_before": "2024-04-01"}, 2, 5)[0] == "met"


def test_a_model_an_older_record_shows_is_not_new_in_the_next_report():
    """One report forgets a model the agency has had for years. That doesn't make it one the report should have asked for."""
    def says(seeking, older, *events):
        reports = [count_report(2024, line("a", 1), seeking=[{"source": "report-2024", **x} for x in seeking]), count_report(2025, line("a", 1), line("b", 2), line("c", 5))]
        r = calc(record(events, annual_reports=[*older, *reports]))["report_quantity_sought", "r2024"]
        return r["outcome"], shown(r)
    names_b, buys_b, had_c = [{"n": 2, "type": "b"}], event("2025-06-01", line("b", 2)), count_report(2023, line("a", 1), line("c", 5))
    assert says(names_b, [], buys_b)[0] == "partial" and "leaves out the Acme C" in says(names_b, [], buys_b)[1]
    assert says(names_b, [had_c], buys_b)[0] == says(names_b, [], event("2024-01-10", line("c", 5), eid="old"), buys_b)[0] == "met"
    assert "Drones in the next report: 8, up from 1 in this one" in says([{"n": 0}], [had_c], buys_b)[1]
    # It tried one out before. That doesn't say how it came to have five.
    for kind, want in (("trial", "partial"), ("demo", "partial"), ("lease", "met"), ("loan", "met")):
        assert says(names_b, [], event("2024-01-10", line("c", 1), kind=kind, eid="old"), buys_b)[0] == want, kind
    assert "New in the next report" not in says(names_b, [], event("2025-04-10", line("c", 1), kind="trial", eid="old"), buys_b)[1]  # it has a line of its own


BEFORE, LATER, ORDERED = ". That may have been before this report.", ". That may have been more than a year after this report.", ". It may have been ordered before this report."


@pytest.mark.parametrize("about_it,row,sure", [
    ({"date": "2025-06", "date_basis": "by"}, "Purchase by 6/2025: 2 Acme C" + BEFORE, False),
    ({"date": "2025-06", "date_basis": "by", "not_before": "2025-04"}, "Purchase by 6/2025: 2 Acme C", True),
    ({"date": "2025-06", "date_basis": "about"}, "Purchase about 6/2025: 2 Acme C", True),
    ({"date": "2025"}, "Purchase of 2025: 2 Acme C" + BEFORE, False),
    ({"date": "2026"}, "Purchase of 2026: 2 Acme C" + LATER, False),
    ({"kind": "delivery"}, "Delivery of 6/1/2025: 2 Acme C" + ORDERED, False),  # nobody knows when
    ({"equipment": [line("b", None, quantity_together=3), line("c", None, quantity_together=3)]}, "Purchase of 6/1/2025: 3 drones (Acme B and Acme C)", True),
    ({"equipment": [line("c", 1), {"as_written": "drones", "type": None, "quantity": 2}]}, "Purchase of 6/1/2025: 1 Acme C, and 2 more with no model", True),
    ({"equipment": [line("c", None)]}, "Purchase of 6/1/2025: the Acme C, with no number", True),
    ({"equipment": [{"as_written": "more drones", "type": None}], "amount": 5000}, "Purchase of 6/1/2025: $5,000 for drones. The record doesn't say how many or which.", False),
])
def test_an_order_that_leaves_something_open(about_it, row, sure):
    """One that may be from another time, or gives no number and no model, can't show that the report was wrong. It has to be seen, though."""
    for seeking in ([{"n": 0}], []):
        outcome_, text = plans([line("a", 1)], seeking, [{**BUY_C, **about_it}])
        assert (outcome_, row in text) == ("not_met" if sure else "indeterminate", True), text
    if row.endswith((BEFORE, ORDERED)):  # the report lists them, so they had been bought by then
        assert plans([line("a", 1), line("c", 2)], [{"n": 0}], [{**BUY_C, **about_it}])[0] == "met"


def test_a_price_quote_for_what_the_report_lists_leaves_nothing_open():
    quote = lambda day, *lines, eid="q": event(day, *lines, kind="quote", eid=eid)
    assert plans([line("a", 1)], [], [quote("2025-01-08", line("a", 1))])[0] == "not_applicable"
    assert plans([line("a", 1)], [], [quote("2025-01-08", line("c", 1))])[0] == "indeterminate"
    assert plans([line("a", 1)], [], [quote("2021-01-08", line("c", 1))])[0] == "not_applicable", "from before the law"
    assert plans([line("a", 1)], [], [quote("2025-05-01", line("c", 1)), quote("2025-06-01", line("c", 2), eid="again")])[1].count("Price quote") == 1


def test_a_table_shows_only_what_adds_to_the_report():
    """It names 2 of model B. Another paper about those two says nothing new, and one about more of them does."""
    says = lambda *lines, **more: plans([line("a", 1), {**SOUGHT, "as_written": "Model A", "type": "a", "quantity_sought": 0}, SOUGHT], [], *lines, **more)
    assert says([event("2025-06-01", line("b", 2), kind="quote")]) == ("met", "What it says the agency wants: 2 Acme B")
    assert "Plan of 8/4/2025: 5 Acme B." in says(**asks("2025-08-04", line("b", 5)))[1]
    # An order with no number and no model can't be compared with it.
    assert says([event("2025-06-01", {"as_written": "drones", "type": None}, kind="trial")]) == ("met", "What it says the agency wants: 2 Acme B")


def test_a_plan_from_before_the_report():
    told = {"id": "q", "date": "2025-01-08", "says": "plans", "covers": "unstated", "sources": [{"source": "video", "page": "0:53:09"}]}
    def says(q, seeking, events=(), at=None):
        rec = record(events, equipment_counts=[q], annual_reports=[count_report(2024, line("a", 1), seeking=[{"source": "report-2024", **x} for x in seeking])],
                     meetings=[{"id": "m", "date": "2025-01-08", "type": "regular"}])
        rec["sources"].append({"id": "video", "kind": "meeting_video", **({"meeting": "m"} if at else {})})
        r = calc(rec)["report_quantity_sought", "r2024"]
        return r["outcome"], shown(r).removeprefix("Public by: 3/1/2025\n")
    # The report that says none answers it. One that says nothing leaves it open.
    assert says(told, [{"n": 0}], at="m") == ("met", "What it says the agency wants: none\nWhat it told the City Council on 1/8/2025: it had plans for drones, with no number")
    assert says(told, []) == ("indeterminate", "What it says the agency wants: it doesn't say\nWhat it said on 1/8/2025: it had plans for drones, with no number. We found no sign that it went to the City Council.")
    assert says(told, [{"n": 3}])[1] == "What it says the agency wants: 3 drones, with no model\ndoesn't name a model"
    # Another agency's plan, and one that an order followed, leave nothing open.
    assert says({**told, "equipment": [line("c", 3, owner=THEIRS)]}, [])[0] == "not_applicable"
    assert says({**told, "equipment": [line("c", 3)]}, [])[0] == "indeterminate"
    assert says({**told, "equipment": [line("c", 3)]}, [], [event("2025-02-03", line("c", 3))])[0] == "not_applicable"
    assert says({**told, "equipment": [line("c", 3)]}, [], [event("2025-02-03", line("c", 1), kind="trial")])[0] == "indeterminate"  # a trial doesn't end a plan
    # One that the council voted down is over, and so is the price quote for it. One that was put off isn't.
    silent = [count_report(2024, line("a", 1), seeking=[])]
    for action, want in (("voted_down", "not_applicable"), ("postponed", "indeterminate"), (None, "indeterminate")):
        for more in ([], [event("2024-12-20", line("c", 3), kind="quote")]):
            assert outcome(record(more, annual_reports=silent, **asks("2025-01-08", line("c", 3), action=action)), "report_quantity_sought", "r2024") == want
    assert outcome(record([event("2025-02-20", line("c", 3), kind="quote")], annual_reports=silent, **asks("2025-01-08", line("c", 3), action="voted_down")), "report_quantity_sought", "r2024") == "indeterminate"


def test_only_the_newest_report_the_council_had_answers_for_what_came_next():
    """One order isn't held against every older report. None of them says that the agency wants any, unless a line says otherwise."""
    wants_c = {**SOUGHT, "as_written": "Model C", "type": "c"}
    def said(old, new, *lines, order=BUY_C):
        r = calc(record([order] if order else [], annual_reports=[count_report(y, line("a", 1), *(lines if y == 2024 else ()), on=on, seeking=[] if lines and y == 2024 else [{"n": 0, "source": f"report-{y}"}])
                                                                  for y, on in ((2023, old), (2024, new))]))
        return [r["report_quantity_sought", y]["outcome"] for y in ("r2023", "r2024")], shown(r["report_quantity_sought", "r2023"])
    # Both on one night, or the older one after the newer: it's judged by what it says.
    for old in ("2025-03-01", "2025-04-01"):
        outcomes, text = said(old, "2025-03-01")
        assert outcomes == ["met", "not_met"] and text.endswith("Drones it then ordered or asked for: not compared. A newer report was out by then.")
    assert said("2025-03-01", "2025-05-01")[0] == ["met", "not_met"]   # the newer one came before the order
    assert said("2025-03-01", "2025-09-01")[0] == ["not_met", "met"]   # and after it
    # On the day of the order: the older one answers too, unless the newer one says it.
    assert said("2025-03-01", "2025-06-01")[0] == ["not_met", "not_met"] and said("2025-03-01", "2025-06-01", wants_c)[0] == ["met", "met"]
    # Nobody knows when a delivery was ordered. The last report before it answers.
    came = {**BUY_C, "kind": "delivery"}
    assert said("2025-03-01", "2025-05-01", order=came)[0] == ["met", "indeterminate"] and said("2025-03-01", "2025-05-01", wants_c, order=came)[0] == ["met", "met"]
    assert said("2023-03-01", "2024-03-01", order={**came, "date": "2029-06-01"})[0] == ["met", "met"]  # years later
    # A trial doesn't explain it, so it stays in the table.
    trial = {**event("2024-10-01", line("c", 1), kind="trial"), "id": "try"}
    r = calc(record([trial, {**came, "equipment": [line("c", 4)]}], annual_reports=[count_report(2024, line("a", 1), seeking=[])]))["report_quantity_sought", "r2024"]
    assert r["outcome"] == "indeterminate" and "Delivery of 6/1/2025: 4 Acme C" in shown(r)
    # Some time that month, and the newer report came on the 15th.
    outcomes, text = said("2025-03-01", "2025-06-15", order={**BUY_C, "date": "2025-06"})
    assert outcomes == ["indeterminate"] * 2 and "Purchase of 6/2025: 2 Acme C. That may have been after the next report." in text


def test_the_next_reports_own_number_counts():
    """It's for all of the time that report covers, so it proves something only if all of that time is in the year after this one."""
    says = lambda seeking, events=(), n=17, year=2025, **more: plans([line("a", 1)], seeking, events, later=count_report(year, line("a", 1), bought={"n": n, "source": f"report-{year}", "quote": "x"}, **more))
    first, period = "What it says the agency wants: 3 drones, with no model\nThe next report says it bought: 17", lambda a, b: {"period": {"from": a, "to": b}}
    assert says([{"n": 3}], **period("2025-03-02", "2025-12-31")) == ("not_met", f"{first}\ngives the number 3 and no model, but the next report says the agency bought 17 drones")
    assert says([{"n": 3}]) == ("incorrect", f"{first}. Some may be from before this report.\ndoesn't name a model")
    assert says([{"n": 3}], [BUY_C])[0] == "incorrect"  # two came after, and nothing shows when the other 15 did
    for seeking in ([{"n": 0}], []):
        assert says(seeking)[0] == "indeterminate"
        assert says(seeking, **period("2024-03-01", "2025-02-28"))[0] == ("met" if seeking else "not_applicable")  # none of it is for that year
        assert "from more than a year after this report." in says(seeking, **period("2025-07-01", "2026-06-30"))[1]
        assert "from before this report or more than a year after it." in says(seeking, **period("2025-01-01", "2026-06-30"))[1]
    assert says([{"n": 0}], year=2026)[0] == "indeterminate" and says([{"n": 0}], year=2027)[0] == "met"  # no report for the year between
    assert "next report" not in says([{"n": 1}], [BUY_C], n=2)[1]  # the orders on file are all of them
    # An order from before this report, for drones it doesn't list yet, explains them too. One for drones it lists doesn't.
    early = event("2024-11-15", line("c", 4))
    for more in ({}, period("2025-03-02", "2026-02-28")):
        assert says([{"n": 0}], [early], n=4, **more)[0] == "met"
        assert plans([line("a", 1), line("c", 4)], [{"n": 0}], [early], later=count_report(2025, line("a", 1), bought={"n": 4, "source": "report-2025", "quote": "x"}, **more))[0] == ("not_met" if more else "indeterminate")
    # One from before the time this report covers doesn't explain them, and neither does one from after the time of the next.
    assert says([{"n": 0}], [event("2023-11-15", line("c", 4))], n=4)[0] == "indeterminate"
    assert "The next report says it bought: 4" in says([{"n": 0}], [event("2026-01-20", line("c", 4))], n=4)[1]
    # A trial or a loan isn't a purchase.
    assert "The next report says it bought: 4" in says([{"n": 0}], [event("2024-11-15", line("c", 4), kind="trial")], n=4)[1]
    # A price quote for more than that doesn't hide it.
    assert says([{"n": 0}], [event("2025-05-01", line("c", 5), kind="quote")], n=3)[1].count("The next report says it bought: 3") == 1


def test_new_drones_in_the_next_report_leave_it_open():
    """They may have come between the time this report covers and the day it was presented."""
    says = lambda lines, seeking, *new: plans([line("a", 1), *lines], seeking, later=count_report(2025, line("a", 1), *new))
    for seeking in ([{"n": 0}], []):
        outcome_, text = says([], seeking, line("c", 5))
        assert outcome_ == "indeterminate" and "New in the next report: 5 Acme C, not in this one" in text
        assert says([], seeking, line("c", 5, owner=THEIRS))[0] == ("met" if seeking else "not_applicable")
        assert says([{"as_written": "drones", "type": None, "quantity": 5}], seeking, line("c", 5))[0] == ("met" if seeking else "not_applicable")  # they can be the same five
    assert says([SOUGHT], [], line("c", 5))[1].endswith("leaves out the Acme C")
    # A model with an order on file isn't news. A price quote or somebody else's order doesn't say where it came from.
    after = lambda bought, *new, n=None, lines=(): plans([line("a", 1), *lines], [{"n": 0}], [bought] if bought else [], later=count_report(2025, *new, **({"bought": {"n": n, "source": "report-2025", "quote": "x"}} if n is not None else {})))
    for day in ("2025-02-03", "2025-06-01"):
        assert "New in" not in after(event(day, line("c", 5)), line("a", 1), line("c", 5))[1]
        for other in (event(day, line("c", 5), kind="quote"), event(day, line("c", 5, owner=THEIRS)), {**event(day, line("c", 5)), "canceled": True, "date": "2025-02-03"}):
            outcome_, text = after(other, line("a", 1), line("c", 5))
            assert outcome_ == "indeterminate" and "New in the next report: 5 Acme C, not in this one" in text
    # Only more of them. If the next report says that it bought none in all the time since, one of the two lists is wrong, and nothing shows new drones.
    assert after(None, line("a", 4)) == ("indeterminate", "What it says the agency wants: none\nDrones in the next report: 4, up from 1 in this one")
    for new in ([line("a", 4)], [line("a", 1), line("c", 5)]):
        assert after(None, *new, n=0) == ("met", "What it says the agency wants: none\nThe next report says it bought: none")
    part = count_report(2025, line("a", 4), bought={"n": 0, "source": "report-2025", "quote": "x"}, period={"from": "2025-06-01", "to": "2026-05-31"})
    assert plans([line("a", 1)], [{"n": 0}], later=part)[0] == "indeterminate"  # it says nothing about March to May
    assert after(event("2025-02-03", line("a", 3)), line("a", 4))[0] == after(None, line("a", 1), n=0)[0] == "met"
    assert "Drones in" not in after(None, line("a", 5), n=4)[1]  # the four it says it bought
    assert "Drones in" not in plans([line("a", 1)], [{"n": 1}], later=count_report(2025, line("a", 4)))[1]
    assert "New in" not in plans([line("a", 1)], [{"n": 0}], later=count_report(2025, line("a", 1), line("c", 3)), **asks("2025-08-04", line("c", 3)))[1]
    assert after(None, line("a", "several"))[0] == after(None, line("a", 4), lines=[line("b", None)])[0] == "met", "no number to compare"


def test_a_report_that_came_in_late_says_nothing_about_an_older_year():
    """The report for 2023 comes in after the one for 2024. What the newer one lists was no news by then, and the older one isn't the one before it."""
    late = lambda on="2025-09-01": count_report(2023, line("a", 1), on=on, seeking=[{"n": 0, "source": "report-2023"}])
    after = count_report(2024, line("a", 1), line("c", 5), seeking=[{"n": 0, "source": "report-2024"}])
    newest = count_report(2025, line("a", 1), bought={"n": 17, "source": "report-2025", "quote": "x"})
    for newer in ([after], [after, newest]):
        assert outcome(record(annual_reports=[late(), *newer]), "report_quantity_sought", "r2023") == "met"
    unknown = event("2024-11-01", {"as_written": "more drones", "type": None}, kind="donation")
    for more in ([], [late()], [late("2025-03-01")]):  # one of the same day isn't the one before it either
        assert outcome(record([unknown], annual_reports=[*more, after]), "report_quantity_sought", "r2024") == "indeterminate"


def test_any_paper_before_the_council_asks():
    """Not only a plan or a price quote: a grant, a policy that says the agency wants more, a vote to buy."""
    says = lambda lines=(), seeking=({"n": 0},), events=(), **kw: plans([line("a", 1), *lines], seeking, events, **kw)
    wants = lambda n, **more: {"id": "later", "stage": "proposed", "sources": [{"source": "staff", "page": 1}], "equipment_listed": [{"as_written": "Model C", "type": "c", "quantity_together": 7, "quantity_sought": n}], **more}
    item = asks("2025-08-04", action="voted_down")
    for kind, called in (("grant", "Grant"), ("rfp", "Request for proposals"), ("quote", "Price quote")):
        paper = {**event("2025-07-01", line("c", 3), kind=kind), "sources": [{"source": "staff", "page": 1}]}
        assert says(events=[paper], **item) == ("not_met", f"What it says the agency wants: none\n{called} of 7/1/2025: 3 Acme C. The agenda item for the City Council meeting of 8/4/2025 was voted down."
                                                "\nnames none, but the agency then told the City Council it wanted 3 drones")
        in_minutes = {**paper, "meeting": "m", "item": "8", "sources": [{"source": "invoice"}]}
        assert says(events=[in_minutes], **item) == says(events=[paper], **item)
        assert says(events=[paper])[0] == "met"
    policies = record()["policy_versions"]
    assert "Policy of 8/4/2025: says the agency wants 3 Acme C. The agenda item for the City Council meeting of 8/4/2025 was voted down.\nnames none" in says(policy_versions=[*policies, wants(3)], **item)[1]
    assert says(policy_versions=[*policies, wants(3, date="2025-08-04")])[0] == "met", "it never went to the council"
    assert says(policy_versions=[*policies, wants("several")], **item)[1].endswith("the agency then told the City Council it wanted at least 1 drone")
    vote = {"id": "vote", "kind": "purchase", "adopted": "2025-08-04", "instrument": "resolution", "equipment_approved": [line("c", 3)], "sources": [{"source": "staff"}]}
    approvals = record()["approval_events"]
    assert says(approval_events=[*approvals, vote])[1].endswith("Purchase vote of 8/4/2025: 3 Acme C. The City Council approved it.\nnames none, but the agency then told the City Council it wanted 3 drones")
    assert "vote" not in says(events=[event("2025-08-05", line("c", 3))], approval_events=[*approvals, vote])[1]
    # Heard before the report and approved after it.
    approved = {"approval_events": [*approvals, {"id": "new", "adopted": "2025-03-17", "instrument": "ordinance", "policy_version": "later", "sources": [{"source": "staff"}]}]}
    assert says(policy_versions=[*policies, wants(3)], **asks("2025-02-18", action=None), **approved)[0] == "not_met"
    # The number in a policy is an old one when the same policy comes back a year later.
    twice = {"meetings": [{"id": doc, "date": day, "body": "City Council", "type": "regular", "items": [{"item": "8", "title": "x", "sources": [doc]}]} for doc, day in (("staff", "2024-08-04"), ("invoice", "2025-08-04"))]}
    assert says(policy_versions=[*policies, wants(3, sources=[{"source": "invoice"}])], **twice)[0] == "not_met"
    old = wants(3, sources=[{"source": "staff"}, {"source": "invoice"}])
    assert says(policy_versions=[*policies, old], **twice)[0] == "met"
    votes = [{"id": day, "adopted": day, "instrument": "ordinance", "policy_version": "later", "sources": [{"source": "staff"}]} for day in ("2024-08-04", "2025-08-04")]
    assert says(policy_versions=[*policies, old], approval_events=[*approvals, *votes], **twice)[0] == "met"


def test_a_paper_that_comes_back_counts_at_each_meeting():
    """Put off two weeks before the report and voted down after it."""
    plan = {"id": "ask", "date": "2025-02-10", "says": "plans", "covers": "part", "equipment": [line("c", 3)], "sources": [{"source": "staff", "page": 1}, {"source": "invoice", "page": 2}]}
    at = lambda *days: {"meetings": [{"id": d, "date": d, "body": "City Council", "type": "regular", "items": [{"item": "8", "title": "x", "sources": [s], "action": a}]} for d, s, a in days]}
    outcome_, text = plans([line("a", 1)], [{"n": 0}], equipment_counts=[plan], **at(("2025-02-10", "staff", "postponed"), ("2025-04-14", "invoice", "voted_down")))
    assert outcome_ == "not_met" and "Plan of 2/10/2025, before this report: 3 Acme C. The agenda item for the City Council meeting of 2/10/2025 was put off" in text
    assert "Plan of 4/14/2025: 3 Acme C. The agenda item for the City Council meeting of 4/14/2025 was voted down." in text
    # After the report, the last one is enough.
    text = plans([line("a", 1)], [{"n": 0}], equipment_counts=[plan], **at(("2025-04-14", "staff", "postponed"), ("2025-12-14", "invoice", "voted_down")))[1]
    assert text.count("Plan of") == 1 and "Plan of 12/14/2025" in text
    # Only the minutes say so.
    assert plans([line("a", 1)], [{"n": 0}], equipment_counts=[{**plan, "meeting": "2025-04-14", "item": "8", "sources": [{"source": "ordinance"}]}], **at(("2025-04-14", "staff", "voted_down")))[1] == \
        "What it says the agency wants: none\nPlan of 4/14/2025: 3 Acme C. The agenda item for the City Council meeting of 4/14/2025 was voted down.\nnames none, but the agency then told the City Council it wanted 3 drones"
    # An item that gives no number and no model shows that it wanted more, and not how many.
    outcome_, text = plans([line("a", 1)], [{"n": 0}], equipment_counts=[{"id": "ask", "date": "2025-08-04", "says": "plans", "covers": "part", "sources": [{"source": "staff"}]}], **at(("2025-08-04", "staff", "voted_down")))
    assert outcome_ == "indeterminate" and "Plan of 8/4/2025: drones. The record doesn't say how many or which. The agenda item for the City Council meeting of 8/4/2025 was voted down." in text


def test_two_papers_on_one_report_are_not_added_up():
    paper = lambda doc, **x: {"source": doc, **x}
    says = lambda lines, *seeking: plans([line("a", 1), *lines], list(seeking))
    wants = "What it says the agency wants: "
    assert says([SOUGHT], paper("staff", n=2)) == says([SOUGHT], paper("staff", n=2, type="b")) == ("met", wants + "2 Acme B")
    assert says([], paper("report-2024", n=4), paper("staff", n=6))[1].startswith(wants + "6 drones, with no model\n")
    assert says([], paper("staff", n=3), paper("report-2024", given="na"))[1].startswith(wants + "3 drones, with no model\n")
    assert says([SOUGHT], paper("report-2024", given="bought")) == ("met", wants + "2 Acme B")
    assert says([SOUGHT], paper("staff", given="vague")) == ("partial", wants + "2 Acme B\nAnd more: with no number or model\ndoesn't say how many more or which model")
    assert says([], paper("report-2024", given="bought"), paper("staff", given="vague"))[0] == says([], paper("staff", given="vague"), paper("report-2024", given="bought"))[0] == "not_met"
    # The staff report can name the model.
    assert says([], paper("report-2024", n=3), paper("staff", n=3, type="c")) == ("met", wants + "3 Acme C")
    assert says([SOUGHT], paper("staff", n=1, type="c")) == ("met", wants + "2 Acme B and 1 Acme C")
    assert plans([line("a", 1)], [{"n": 1, "type": "c"}], [BUY_C])[0] == "met", "it names the model, so the answer doesn't rest on the number"
    assert says([], paper("report-2024", given="na"), paper("staff", given="vague"))[0] == "not_met"
    assert says([], paper("report-2024", given="na")) == ("met", wants + "“N/A”")
    assert says([{**SOUGHT, "quantity_sought": "several"}]) == ("not_met", wants + "the Acme B, with no number\ndoesn't say how many of the Acme B it wants")
    assert says([], paper("report-2024", given="bought"))[1].startswith(wants + "it doesn't say. It lists drones already bought.\n")


def test_the_policy_of_that_night_is_a_paper_like_any_other():
    wants = lambda model, n, **more: {"as_written": f"Model {model}", "type": model, "quantity_sought": n, **more}
    def says(n):
        rec = record(annual_reports=[count_report(2024, line("a", 1), seeking=[{"n": n, "source": "report-2024"}])])
        rec["policy_versions"].append({"id": "new", "stage": "posted", "date": "2025-03-01", "sources": [{"source": "staff", "page": 1}],
                                       "equipment_listed": [wants("c", 3), wants("b", 2, owner=THEIRS), wants("dock", 4), wants("a", None)]})
        rec["approval_events"].append({"id": "that-day", "adopted": "2025-03-01", "instrument": "ordinance", "policy_version": "new", "sources": [{"source": "staff", "page": 1}]})
        outcome_, facts, _ = fnd.report_wants(rec["annual_reports"][0], rec, {**CATALOG, "dock": {"kind": "dock"}})
        return outcome_, "\n".join(f"{x['label']}: {x['says']}" for x in TABLES["report_quantity_sought"](facts, NAMES)[0])
    row = "Policy of 3/1/2025, the same day: says the agency wants 3 Acme C. The City Council approved it."
    assert says(5)[0] == says(3)[0] == "incorrect" and row in unmarked(says(3)[1])
    assert says(2)[0] == "not_met"  # the policy wants more than the report says


def test_what_the_papers_of_that_night_say_about_buying():
    """A report lists no drones it wants, and the papers for that vote say that it isn't proposing to buy any equipment.
    The page shows both. The answer is about the report, so it stays what it was."""
    words = {"source": "staff", "page": 42, "line": "C", "quote": "not proposing to purchase any military equipment"}
    plan = {"id": "ask", "date": "2025-11-16", "says": "plans", "covers": "part", "equipment": [line("c", 3)], "sources": [{"source": "invoice", "page": 2}]}
    def says(voted="2025-05-04", read="again", c="not_needed", evidence=(words,)):
        rec = record(annual_reports=[count_report(2024, line("a", 1), submitted={"meeting": "may"}, seeking=[])], equipment_counts=[plan],
                     meetings=[{"id": d, "date": on, "body": "City Council", "type": "regular", "items": [{"item": "8", "title": "x", "sources": [s], **more}]}
                               for d, on, s, more in (("may", "2025-05-04", "staff", {}), ("nov", "2025-11-16", "invoice", {"action": "pulled"}))],
                     results=[{"element": "approval_findings", "subject": {"id": read}, "outcome": "met", "facts": {"C": c}, "evidence": list(evidence), "checked": "2026-12-01"}])
        rec["approval_events"].append({"id": "again", "adopted": voted, "instrument": "resolution", "sources": [{"source": "staff", "page": 42}]})
        return calc(rec)["report_quantity_sought", "r2024"]
    row = {"label": "What it told the City Council on 5/4/2025", "says": "it wasn't proposing to buy any equipment", "cites": [{k: v for k, v in words.items() if k != "line"}]}
    r, other = says(), says(c="made")
    labels = [x["label"] for x in r["rows"]]
    assert row in r["rows"] and labels.index(row["label"]) < labels.index("Plan of 11/16/2025"), "in the order it happened"
    assert r["outcome"] == other["outcome"] == "not_met" and r["gaps"] == other["gaps"] and [x for x in r["rows"] if x != row] == other["rows"]
    assert {"source": "staff", "page": 42} in r["evidence"]
    # Not from another night's vote, and not without the agency's own words.
    for x in (says(voted="2025-06-01"), says(read="ok"), says(evidence=[{"source": "staff", "page": 42, "line": "C"}]), says(evidence=[{**words, "line": "A"}])):
        assert x["rows"] == other["rows"]


def test_launch_docks_are_counted_apart():
    docks = {**SOUGHT, "as_written": "Dock", "type": "dock", "quantity_sought": 3}
    assert fnd.says_it_wants(count_report(2024, line("a", 1), SOUGHT, docks), {**CATALOG, "dock": {"kind": "dock"}}) == {"n": 2, "models": {"b": 2}, "docks": 3}
    rows = TABLES["report_quantity_sought"]({"on": "2025-03-01", "n": 2, "models": {"b": 2}, "docks": 3}, NAMES)[0]
    assert {"label": "Launch docks it wants", "says": "3"} in rows and rows[0] == {"label": "Went to the City Council", "says": link("vote", "2025-03-01", of="report")}


def test_an_order_from_just_before_the_report_can_say_which_models():
    """It says in March that it wants two, with no model. The order of January was for two."""
    row = "Purchase of 1/20/2025, before this report: 2 Acme C"
    says = lambda *lines, on="2025-01-20": plans([line("a", 1)], [{"n": 2}], [event(on, *lines)])
    assert says(line("c", 2)) == ("incorrect", f"What it says the agency wants: 2 drones, with no model\n{row}\ndoesn't name a model")
    for other in (says(line("c", 3)), says({"as_written": "drones", "type": None, "quantity": 2}), says(line("c", 2), on="2024-11-20"), says(line("c", 2), on="2027-01-20")):
        assert other == ("incorrect", "What it says the agency wants: 2 drones, with no model\ndoesn't name a model")


def test_what_else_a_report_that_says_nothing_has_beside_it():
    says = lambda events=(), lines=(), seeking=(), **more: plans([line("a", 1), *lines], list(seeking), events, **more)
    unknown = event("2024-11-01", {"as_written": "more drones", "type": None}, kind="donation")
    # A 0 on its line, or another agency's plan, doesn't hide an order that nobody can count.
    for lines in ([{**SOUGHT, "quantity_sought": 0}], [{**SOUGHT, "owner": THEIRS}]):
        outcome_, text = says([unknown], lines)
        assert outcome_ == "indeterminate" and "before this report: drones. The record doesn't say how many or which, so we can't tell if this report counts them." in text
    assert says([BUY_C])[1].endswith("doesn't say it wants any, but the agency then got or ordered 2 drones")
    # An order called off before the report isn't a plan for the year after it.
    assert says([{**event("2024-11-01", line("c", 2)), "canceled": True}]) == ("not_applicable", f"What it says the agency wants: it doesn't say\n{NOTHING}")
    # Of two papers from before it, the newer one.
    old = [event("2024-10-01", line("c", 2), kind="quote", eid="old"), event("2025-02-10", line("b", 5), kind="quote")]
    assert "Price quote of 2/10/2025, before this report: 5 Acme B" in says(old)[1] and "10/1/2024" not in says(old)[1]
    # The council votes that night to buy what the report lists.
    assert says([event("2025-03-01", line("c", 2))], [line("c", 2)])[0] == says([event("2025-03-01", line("c", 2))], [line("c", None)])[0] == "not_applicable"
    assert says([event("2025-03-01", line("c", 3))], [line("c", 2)])[0] == "not_met"
    # The next report, of the day of the order or from before it, says it wants them.
    later = lambda on: {**count_report(2025, line("a", 1), {**SOUGHT, "as_written": "Model C", "type": "c", "source": "report-2025"}), "released": on}
    beside = lambda day, e=BUY_C: says([e], later=later(day))[1].split("\n")[-1]
    assert says([BUY_C], later=later("2025-06-01"))[0] == says([BUY_C], later=later("2025-05-01"))[0] == "not_applicable"
    assert says([BUY_C], later=later("2025-07-01"))[0] == "not_met"  # it got them while this one was the newest
    no_model = {**count_report(2025, line("a", 1), seeking=[{"n": 2, "source": "report-2025"}]), "released": "2025-06-01"}
    assert says([BUY_C], later=no_model)[0] == "not_applicable" and says([event("2025-06-01", line("c", 3))], later=no_model)[0] == "not_met"
    assert says([event("2025-06-01", {"as_written": "drones", "type": None, "quantity": 5})], later=later("2025-06-01"))[0] == "not_met"  # five, and it says two
    until = "Drones it then ordered or asked for, before the next report: "
    assert beside("2025-06-01") == f"{until}only what the next report says it wants"
    assert beside("2025-05-01") == beside("2025-06-01", {**BUY_C, "kind": "quote"}) == f"{until}none in our records"


def test_a_policy_line_says_how_many_it_wants_or_only_how_many_there_are():
    rec = record()
    first = rec["policy_versions"][0]["equipment_listed"][0]
    get = lambda: table(rec, "policy_quantity_sought", "a")
    gaps = ["doesn't say how many more the agency wants"]
    assert get() == ("not_met", {"How many it has": "1", "How many more it wants": "not given"}, gaps)
    first.update(quantity=None, quantity_together=7)
    rec["policy_versions"][0]["equipment_listed"].append(line("b", None, quantity_together=7, source="ordinance"))
    assert get() == ("not_met", {"How many it has": "7, for 2 models together", "How many more it wants": "not given"}, gaps)
    del first["quantity_together"]
    first["quantity_sought"] = 2
    assert get() == ("met", {"How many it has": "not given", "How many more it wants": "2"}, [])


# --- yearly votes ----------------------------------------------------------------

def review(**more):
    """A vote on 6/1/2023 that approved the yearly report and renewed nothing."""
    v = {"id": "v", "meeting": "m", "instrument": "resolution", "annual_report": "r2022", "sources": [{"source": "resolution"}], **more}
    rec = record(annual_reports=[count_report(2022, line("a", 1))], renewal_events=[v], meetings=[{"id": "m", "date": "2023-06-01"}])
    rec["sources"] += [{"id": "minutes", "kind": "minutes"}, {"id": "votes", "kind": "web_capture"}]
    return rec


def test_approving_the_report_is_not_a_vote_to_renew():
    rec = review()
    rows, gaps = {"What was voted on": "the yearly report", "Vote to renew the ordinance": "none"}, ["not on renewing the ordinance"]
    assert table(rec, "renewal_vote", "v") == ("not_met", rows, gaps)
    rec["approval_events"][0]["promises"] = [{"what": "yearly_vote", "where": "section 5", "source": "ordinance"}]
    assert table(rec, "renewal_vote", "v")[1] == {**rows, "The ordinance itself, section 5": "calls for a yearly vote on renewing it"}
    # A staff report that asked for it so the equipment could stay in use was after the same thing, another way.
    assert outcome(review(asks={"for": "continued_use", "source": "staff"}), "renewal_vote", "v") == "incorrect"


def test_records_that_disagree_on_a_vote_are_both_given():
    rows = table(review(vote_records=[{"for": 2, "against": 2, "source": "minutes"}, {"for": 4, "source": "votes"}]), "renewal_vote", "v")[1]
    assert (rows["The minutes"], rows["The meeting site's own record"]) == ("2 for, 2 against", "4 for")
    assert rows["The resolution"] == "has a number, so we count it as passed"


@pytest.mark.parametrize("says,named,want", [
    ("each_type", [], "partial"), ("as_a_group", [], "incorrect"), ("nothing", [], "not_met"), ("title_only", [], "indeterminate"),
    ("each_type", [line("a")], "met"),
])
def test_whether_a_vote_decided_on_each_model(says, named, want):
    rec = review(determination={"says": says, "source": "resolution"}, types_named=named)
    assert outcome(rec, "renewal_per_type_determination", "v") == want


# --- facts, not sentences -----------------------------------------------------

# Words a person typed on a finding: odd cases ({"text": ...}) and extra lines (`also`). They can't
# follow a new document, so a fact the map knows is better. Raise this only for a real oddity.
MOST_TYPED = {"odd": 6, "also": 59}


def test_findings_are_facts_not_sentences():
    odd_ones, also = [], []
    for folder in store.agency_paths():
        rec = store.load_agency(folder)
        for r in [*rec["results"], *rec.get("additions", [])]:
            where = (folder.name, *fnd.result_key(r))
            assert "notes" not in r, where
            also += [(where, x["about"]) for x in r.get("also", [])]
            for k, v in r.get("facts", {}).items():
                inner = v.items() if isinstance(v, dict) and "text" not in v else [(k, v)]
                odd_ones += [(where, a) for a, b in inner if isinstance(b, dict) and "text" in b]
    have = {"odd": len(odd_ones), "also": len(also)}
    assert have == MOST_TYPED, "more: store it as a fact with words in assets/ab481/wording.json. Fewer: lower MOST_TYPED"


# --- what a table names, linked to its document -----------------------------------------

def linked(rec, *key):
    """{the words that are links: (document, page)} in one finding's table."""
    r = next(r for r in fnd.findings(rec, rubric=RUBRIC, catalog=CATALOG, grades={"look": {"level": "medium"}})
             if (r["element"], *(r.get("subject") or {}).values()) == key)
    for x in r["rows"]:
        for ln in x.get("links", []):
            assert x[ln["in"]][ln["at"]:ln["at"] + len(ln["text"])] == ln["text"]
    return {ln["text"]: (ln["source"], ln.get("page")) for x in r["rows"] for ln in x.get("links", [])}


def test_the_policy_in_force_opens_that_policy():
    rec = record([event("2023-03-01", line("a"))])
    assert linked(rec, "acquisition_after_approval", "buy") == {"the one approved 5/2/2022": ("ordinance", None), "5/2/2022": ("ordinance", 8)}, \
        "the policy at its start, and the day the model was listed at the page that lists it"
    rec["policy_versions"][0]["number"] = "Policy 9"
    assert "Policy 9, approved 5/2/2022" in linked(rec, "acquisition_after_approval", "buy")


def test_an_approved_policy_opens_the_councils_copy_not_a_later_one_from_the_website():
    v = {"sources": [{"source": "web", "page": 1}, {"source": "council", "page": 9}, {"source": "council", "page": 7}]}
    rec = {"sources": [{"id": "web", "date": "2024-01-01"}, {"id": "council", "date": "2022-05-02", "meeting": "m"}]}
    assert fnd.policy_page(v, rec) == {"source": "council", "page": 7}


def test_a_vote_opens_the_minutes_at_its_own_item():
    rec = record(meetings=[{"id": "m", "date": "2023-05-01", "body": "City Council", "type": "regular", "sources": ["agenda", "minutes"],
                            "items": [{"item": "3", "minutes_page": 2, "sources": ["quote"]}, {"item": "7", "minutes_page": 5}]}],
                 renewal_events=[{"id": "v", "meeting": "m", "item": "7", "result": "renewed", "instrument": "resolution", "sources": [{"source": "minutes"}]}])
    rec["equipment_events"] = [{**event("2023-05-01", line("b")), "meeting": "m", "sources": [{"source": "quote", "page": 4}]}]
    rec["sources"] += [{"id": "agenda", "kind": "agenda"}, {"id": "minutes", "kind": "minutes"}, {"id": "quote", "kind": "purchase_record"}]
    find = fnd.finder(rec)
    assert find("vote", "2023-05-01", "renewal") == {"source": "minutes", "page": 5}
    assert find("vote", "2023-05-01", "buy") == {"source": "minutes", "page": 2}
    assert find("order", "2023-05-01", "b") == {"source": "quote", "page": 4}
    assert find("vote", "2023-05-02", "renewal") is None, "nothing on file for that day, so no link"
    assert find("report", "2023-05-01", "") is None


@pytest.mark.parametrize("public,council,held,want", [
    ("2026-02-12", "2026-03-16", "2026-03-16", "met"),      # public 32 days before, and the council got it that night
    ("2026-02-12", "2026-02-13", "2026-03-16", "not_met"),  # everybody had it for more than 30 days
    ("2026-02-23", "2026-05-04", "2026-04-01", "not_met"),  # the council got it after the meeting, so the day it was public counts
    ("2024-07-31", "2024-06-24", "2024-08-06", "met"),      # the council had it first
])
def test_the_30_days_for_a_community_meeting_start_when_everybody_has_the_report(public, council, held, want):
    at = {"id": "c", "type": "regular", "date": council, "items": [{"item": "1"}], "sources": []}
    own = [] if held == council else [{"id": "m", "type": "community", "date": held, "sources": []}]
    r = {"id": "r", "year": 2025, "released": public, "said_by": {"released": {"source": "web"}}, "submitted": {"meeting": "c", "item": "1"},
         "community_meeting": "m" if own else "c", "sources": [{"source": "report"}]}
    rec = record(annual_reports=[r], meetings=[at, *own])
    rec["sources"] += [{"id": "web", "kind": "web_capture"}, {"id": "report", "kind": "annual_report"}]
    assert outcome(rec, "community_meeting", "r") == want


@pytest.mark.parametrize("kind,pages,want,says", [
    ("committee", {}, "indeterminate", "we don't know when it was posted"),
    ("committee", {"2025-06-13": False}, "indeterminate", "we don't know when it was posted. It wasn't on the website on 6/13/2025."),
    ("committee", {"2025-06-13": False, "2025-11-04": True}, "not_met", "not yet on the website on 6/13/2025"),
    ("committee", {"2025-11-04": True, "2026-02-01": False}, "indeterminate", "we don't know when it was posted"),  # up, then taken down
    ("regular", {"2025-06-13": False}, "indeterminate", "we don't know when it was posted. It wasn't on the website on 6/13/2025."),
])
def test_a_report_in_a_meeting_s_papers_isn_t_posted(kind, pages, want, says):
    """The 30 days need the report on the agency's website. The copy a commission or council had is shown and starts nothing."""
    m = {"id": "m", "type": kind, "date": "2025-03-17", "body": "Safety Commission", "items": [{"item": "1"}], "sources": ["copy"]}
    council = {"id": "c", "type": "regular", "date": "2025-04-09", "items": [{"item": "2"}], "sources": []}
    at = {"meeting": "m", "item": "1"} if kind == "regular" else {"meeting": "c", "item": "2"}
    r = {"id": "r", "year": 2024, "submitted": at, "community_meeting": "m", "sources": [{"source": "copy"}]}
    rec = record(annual_reports=[r], meetings=[m, council])
    rec["sources"] += [{"id": "copy", "kind": "annual_report", "meeting": "m", "file_dates": {"created": "2025-03-13"}},
                       *({"id": f"page-{d}", "kind": "web_capture", "date": d, **({"reports_linked": ["r"]} if up else {"reports_not_linked": ["r"]})} for d, up in pages.items())]
    got = calc(rec)["community_meeting", "r"]
    table_ = {x["label"]: x["says"] for x in got["rows"]}
    assert (got["outcome"], table_["Report public"]) == (want, says)
    assert ("The commission had it" in table_) == (kind == "committee")


def test_the_agency_s_word_on_posting_shows_without_a_community_meeting_on_file():
    m = {"id": "c", "type": "regular", "date": "2024-03-04", "items": [{"item": "1", "on_consent": True}], "sources": []}
    r = {"id": "r", "year": 2023, "submitted": {"meeting": "c", "item": "1"}, "sources": [{"source": "invoice"}],
         "public_before": {"days": 30, "source": "staff", "page": 20, "quote": "at least 30 days prior to this meeting"}}
    got = calc(record(annual_reports=[r], meetings=[m]))["community_meeting", "r"]
    row = next(x for x in got["rows"] if x["label"] == "Report public")
    assert got["outcome"] == "indeterminate" and row["says"].startswith("at least 30 days before the meeting, the agency says") and row["cites"][0]["page"] == 20


def test_a_typed_line_can_name_its_document():
    r = worded({"element": "policy_posted", "outcome": "met", "also": [{"about": "The staff report", "text": "says so", "source": "s", "page": 4}, {"about": "Not shown", "text": "x"}]},
               Names({}, "City Council", fnd.finder(record())))
    assert r["rows"] == [{"label": "The staff report", "says": "says so", "links": [{"in": "label", "at": 0, "text": "The staff report", "source": "s", "page": 4}]},
                         {"label": "Not shown", "says": "x"}]
