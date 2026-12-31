#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the findings worked out from the documents (scripts/ab481_findings.py)."""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_findings as fnd  # noqa: E402
import ab481_store as store  # noqa: E402
import build_ab481_report as rep  # noqa: E402
from ab481_wording import FLAGS, TABLES, TYPED, Names, disagrees, fact_errors, typed_lines, worded  # noqa: E402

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
    assert {k[0] for k in set(new) - set(old)} == {"policy_approved", "acquisition_after_approval", *PER_MODEL}
    for key in (("policy_approved", None, None, "acme-nest"), ("acquisition_after_approval", "quote-q9", None, None)):
        assert new[key]["outcome"] == "not_met"
        assert qid in [c["source"] for c in new[key]["evidence"]]
    assert after["checks"]["policy_approved"]["tally"] == {"met": 1, "not_met": 2}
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
    assert r["gaps"] == ["hasn't described every model the agency has since 3/20/2023"]
    assert "3/20/2023: bought the Acme B and Acme C. Not described." in shown(r) and "a policy approved earlier isn't a policy for it" in shown(r)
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
    for e in (event("2023-01-01", line("b"), kind="quote"), {**event("2023-01-01", line("b")), "canceled": "2023-02-01"}, event("2022-03-01", line("b")), event("2026-12-20", line("b"))):
        assert decided(record([e]))["outcome"] == "met", e
    # The next vote on a policy, or a vote of its own on the purchase, has its own decisions.
    rec = record([event("2024-10", line("b"))])
    for vote in ({"adopted": "2024-06-10", "policy_version": "p"}, {"adopted": "2023-03-20", "kind": "purchase"}):
        rec["equipment_events"] = [event("2024-10" if "policy_version" in vote else "2023-03-20", line("b"))]
        rec["approval_events"][1:] = [{"id": "ok2", "instrument": "resolution", "sources": [], **vote}]
        assert decided(rec)["outcome"] == "met", vote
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
    # Another agency's report on the same drones, with both names on one line.
    both = {"year": 2022, "types": ["m2", "m3"], "n": 6, "as_written": "Mavic 2/3", "cite": {"source": "rep", "page": 3}}
    r = report(peers={"the Bay PD": {"key": "bay-pd", "name": "Bay PD", "sources": {}, "reports": [], "either": [both]}})
    assert "The Bay PD's report for that year: has 6 “Mavic 2/3”, both names on one line" in shown(r)
    assert {"source": "bay-pd/rep", "page": 3} in r["evidence"]


def test_a_quote_says_what_it_was_for_and_that_calling_it_a_proposal_is_our_reading():
    r = calc(record([event("2023-02-01", line("b", 2), line("c"), kind="quote")]))["acquisition_after_approval", "buy"]
    assert r["outcome"] == "not_met"
    assert shown(r).startswith("What the quote was for: 2 Acme B and 1 Acme C\n") and "We read a price quote as a proposal." in shown(r)
    assert "quote" not in shown(calc(record([event("2023-02-01", line("b", 2))]))["acquisition_after_approval", "buy"]).replace("price quote", "")
    # The law's own words, so the note stays true if they change.
    law = max((ROOT / "assets/ab481/law").glob("gov_7070-7075_*.txt")).read_text()
    assert "quot" not in law and "Soliciting or responding to a proposal" in law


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


@pytest.mark.parametrize("row,says", [
    (line("b"), "equipment the agency already had"),
    (wants("b"), "equipment the agency wanted to buy"),
])
def test_a_model_only_a_renewal_names_is_partly_approved(row, says):
    r = calc(renewed("2023-05-02", lines=[line("a"), row]))["policy_approved", "b"]
    assert r["outcome"] == "partial" and f"Listed there as: {says}" in shown(r)
    assert {"source": "minutes", "page": 2} in r["evidence"]


@pytest.mark.parametrize("asks,want", [({"for": "continued_use", "source": "staff"}, "partial"), (None, "not_met")])
def test_a_vote_on_the_report_so_the_drones_could_stay_in_use(asks, want):
    """It may have approved the models in that report, or may not. A vote that only took the report didn't."""
    rec = renewed("2023-05-02", lines=[line("a"), line("b")])
    vote = rec["renewal_events"][0]
    del vote["result"]
    vote.update({"asks": asks} if asks else {})
    r = calc(rec)["policy_approved", "b"]
    assert r["outcome"] == want
    assert ("Vote on the yearly report, 5/2/2023" in shown(r)) == (want == "partial")


def test_a_line_that_could_be_two_models_does_not_say_the_agency_had_either():
    rec = renewed("2023-05-02", lines=[line("a"), line(None, could_be=["b", "c"])])
    assert [v["had"] for v in fnd.named_at_renewal(rec).values()] == [False, False]


def test_a_renewal_settles_nothing_without_a_vote_on_that_report():
    rec = renewed("2023-05-02", lines=[line("a"), line("b")])
    rec["renewal_events"] = []
    assert outcome(rec, "policy_approved", "b") == "not_met"


@pytest.mark.parametrize("on,want", [
    ("2023-04-01", "not_met"),   # bought before the renewal that names it
    ("2023-06-01", "partial"),   # and after
])
def test_buying_a_model_only_a_renewal_names(on, want):
    rec = renewed("2023-05-02", lines=[line("b")], events=[event(on, line("b"))])
    assert outcome(rec, "acquisition_after_approval", "buy") == want


def test_a_model_the_agency_only_wants_says_so():
    count = {"id": "plan", "date": "2023-02-01", "says": "plans", "covers": "part", "equipment": [line("b")],
             "sources": [{"source": "invoice"}]}
    says = "Our records: only show plans to buy"
    assert says in shown(calc(record(equipment_counts=[count]))["policy_approved", "b"])
    both = record([event("2023-03-01", line("b"))], equipment_counts=[count])
    assert says not in shown(calc(both)["policy_approved", "b"])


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


def test_a_model_only_a_vote_to_buy_names_is_partly_approved():
    c = calc(bought(events=[event("2023-06-01", line("b"))]))
    b = c["policy_approved", "b"]
    assert b["outcome"] == "partial" and "Vote to buy, 5/2/2023: by resolution." in shown(b)
    assert {"source": "contract", "page": 3} in b["evidence"]
    # The vote isn't a policy, so it isn't on the approved list and isn't scored as one.
    assert list(fnd.approvals(bought())) == ["a"]
    assert c["policy_approved", "a"]["outcome"] == "met"
    assert c["approval_by_ordinance", "to-buy"]["outcome"] == "incorrect"


@pytest.mark.parametrize("on,want", [
    ("2023-04-01", "not_met"),   # bought before the vote
    ("2023-05-02", "partial"),   # that day
    ("2023-06-01", "partial"),   # and after
    ("2023-05", "indeterminate"),  # some time that month
])
def test_buying_a_model_only_a_vote_to_buy_names(on, want):
    r = calc(bought(events=[event(on, line("b"))]))["acquisition_after_approval", "buy"]
    assert r["outcome"] == want
    assert ("voted to buy it on 5/2/2023, without changing the policy" in shown(r)) == (want == "partial")


def test_the_first_vote_that_may_cover_a_model_counts():
    rec = renewed("2024-05-02", lines=[line("b")])
    rec["approval_events"] += bought("2023-05-02")["approval_events"][1:]
    assert fnd.unsettled_votes(rec)["b"]["date"] == "2023-05-02"
    rec["approval_events"][-1]["adopted"] = "2025-05-02"
    assert "purchase" not in fnd.unsettled_votes(rec)["b"]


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
    assert flag["outcome"] == "met" and shown(flag) == "City Council vote on this version: none that we found\nAdded: a section\nwe found no City Council vote to adopt it"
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
    assert next(r for r in fnd.findings(rec, **kw) if fnd.result_key(r) == ("policy_approved", None, None, "b"))["outcome"] == "partial"
    assert fnd.lapsed(rec, **kw) == ["policy_approved b: indeterminate was put in place of not_met, and the documents now say partial"]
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


# --- how many more -------------------------------------------------------------

def plans(report_lines, seeking, events=(), later=None, **more):
    """What the report for 2024, presented 3/1/2025, says about getting more."""
    reports = [count_report(2024, *report_lines, **({"seeking": [{"source": "report-2024", **x} for x in seeking]} if seeking else {}))]
    r = calc(record(events, annual_reports=reports + ([later] if later else []), **more)).get(("report_quantity_sought", "r2024"))
    return r and (r["outcome"], shown(r))


SOUGHT = {"as_written": "Model B", "type": "b", "quantity_sought": 2, "source": "report-2024"}
BUY_C = event("2025-06-01", line("c", 2, source="invoice"))


@pytest.mark.parametrize("lines,seeking,events,want", [
    ([], [{"n": 0}], [], "met"),
    ([], [{"n": 0}], [BUY_C], "not_met"),                                  # said none, then bought
    ([], [{"n": 0}], [event("2027-06-01", line("c", 2))], "met"),          # more than a year later
    ([], [{"n": 0}], [event("2025-06-01", line("c", 2, owner=THEIRS))], "met"),  # someone else's
    ([], [{"n": 2}], [], "incorrect"),                                     # no model, and the law asks for each type
    ([], [{"n": 3, "owner": THEIRS}], [], "incorrect"),
    ([], [{"n": 1}], [BUY_C], "not_met"),                                  # and then bought more than that
    ([], [{"given": "vague"}], [], "not_met"),
    ([SOUGHT], [], [], "met"),
    ([SOUGHT], [], [event("2025-06-01", line("b", 2))], "met"),
    ([SOUGHT], [], [BUY_C], "partial"),                                    # bought a model it didn't name
    ([], [{"given": "bought"}], [], "met"),
    ([], [{"given": "bought"}], [event("2025-01-05", {"as_written": "more drones", "type": None}, kind="donation")], "indeterminate"),
])
def test_what_a_report_says_it_wants_beside_what_came_next(lines, seeking, events, want):
    assert plans([line("a", 1), *lines], seeking, events)[0] == want


def test_a_report_nobody_read_for_its_plans_has_no_finding():
    assert plans([line("a", 1)], []) is None


def test_an_order_that_turns_up_changes_the_table():
    before, after = plans([line("a", 1)], [{"n": 0}]), plans([line("a", 1)], [{"n": 0}], [BUY_C])
    assert before == ("met", "What it says the agency wants: none")
    assert after == ("not_met", "What it says the agency wants: none\nPurchase of 6/1/2025: 2 Acme C\nnames none, but the agency then got 2")


def test_a_plan_it_spoke_of_before_a_report_that_says_none():
    told = {"id": "q", "date": "2025-01-08", "says": "plans", "covers": "unstated", "sources": [{"source": "video", "page": "0:53:09"}]}
    outcome_, text = plans([line("a", 1)], [{"n": 0}], equipment_counts=[told])
    assert outcome_ == "met"  # it bought none
    assert text.endswith("What it told the City Council on 1/8/2025: it was looking at more")


def test_the_next_reports_own_number_counts():
    later = count_report(2025, line("a", 1), bought={"n": 17, "source": "report-2025", "quote": "seventeen"})
    assert plans([line("a", 1)], [{"n": 3}], later=later) == \
        ("not_met", "What it says the agency wants: 3 drones, with no model\nBought by the next report, it says: 17\ndoesn't name a model\nthe agency then got 17")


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
    rows, gaps = {"What was voted on": "the yearly report", "Vote to renew the ordinance": "none"}, ["no vote to renew the ordinance"]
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
MOST_TYPED = {"odd": 7, "also": 59}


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


def test_a_typed_line_can_name_its_document():
    r = worded({"element": "policy_posted", "outcome": "met", "also": [{"about": "The staff report", "text": "says so", "source": "s", "page": 4}, {"about": "Not shown", "text": "x"}]},
               Names({}, "City Council", fnd.finder(record())))
    assert r["rows"] == [{"label": "The staff report", "says": "says so", "links": [{"in": "label", "at": 0, "text": "The staff report", "source": "s", "page": 4}]},
                         {"label": "Not shown", "says": "x"}]
