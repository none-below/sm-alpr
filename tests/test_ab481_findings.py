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

FIXTURE = ROOT / "tests" / "fixtures" / "ab481"
CATALOG = {k: {"manufacturer": "Acme", "model": k.upper(), "kind": "aircraft"} for k in "abc"}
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
    out = fnd.calculate(rec, rubric=RUBRIC, catalog=CATALOG, grades={"look": {"level": level}})
    assert len({fnd.result_key(r) for r in out}) == len(out)
    return {(r["element"], *(r.get("subject") or {}).values()): r for r in out}


def outcome(rec, *key, **kw):
    r = calc(rec, **kw).get(key)
    return r and r["outcome"]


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
    assert b["notes"] == "Named in no policy the City Council approved. The approved list has the Acme A only."
    assert b["evidence"] == [{"source": "ordinance", "page": 8}, {"source": "invoice", "page": 1}]
    assert [c[el, "b"]["outcome"] for el in PER_MODEL] == ["not_met"] * len(PER_MODEL)
    assert not any((el, "a") in c for el in PER_MODEL)  # what the policy says about a takes reading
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
    assert c["policy_approved", "b"]["notes"].endswith("The records name it only as “Model ?”, with no model number.")


def test_records_from_before_the_law_are_left_out():
    c = calc(record([event("2020-06-01", line("b"))]))
    assert ("policy_approved", "b") not in c and ("acquisition_after_approval", "buy") not in c


def test_class_wide_policy_text_is_shown_with_a_missing_model():
    rec = record([event("2023-02-01", line("b"))])
    rec["policy_versions"][0]["class_wide_text"] = "Its training text covers all UAS."
    assert calc(rec)[PER_MODEL[0], "b"]["notes"] == "The model is in no version of the policy. Its training text covers all UAS."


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


def test_late_approval_says_how_late():
    r = calc(record([event("2022-04-01", line("a"), kind="trial")]))["acquisition_after_approval", "buy"]
    assert r["notes"].startswith("The Acme A was approved 31 days later, on 5/2/2022. A trial counts")
    assert "searches" not in r  # nothing is claimed to be missing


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
    (["2023-05-01", "2024-05-01", "2025-05-02"], [(364, "met"), (366, "met"), (366, "not_met")]),  # a leap year
])
def test_report_on_time(dates, want):
    rec = record(
        meetings=[{"id": f"m{i}", "date": d, "sources": ["invoice"]} for i, d in enumerate(dates)],
        annual_reports=[{"id": f"r{i}", "year": 2022 + i, "submitted": {"meeting": f"m{i}"}, "sources": [{"source": "invoice"}]}
                        for i in range(len(dates))])
    c = calc(rec)
    got = [c["report_on_time", f"r{i}"] for i in range(len(dates))]
    assert [(r["facts"]["days"], r["outcome"]) for r in got] == want


@pytest.mark.parametrize("instrument,want", [("ordinance", "met"), ("urgency_ordinance", "met"), ("resolution", "not_met"), ("unknown", "indeterminate")])
def test_approval_by_ordinance(instrument, want):
    assert outcome(record(instrument=instrument), "approval_by_ordinance", "ok") == want


@pytest.mark.parametrize("lines,want", [
    ([line("a", 2)], "met"),
    ([line("a", 2), line(None, 3)], "partial"),
    ([line("a", "several")], "not_met"),
    ([], None),
])
def test_report_quantity_possessed(lines, want):
    rec = record(annual_reports=[{"id": "r", "year": 2024, "equipment_reported": lines, "sources": [{"source": "invoice"}]}])
    assert outcome(rec, "report_quantity_possessed", "r") == want


# --- a person's ruling -------------------------------------------------------

def test_a_typed_finding_overrules_with_a_reason():
    ruling = {"element": "policy_approved", "subject": {"type": "b"}, "outcome": "indeterminate",
              "evidence": [{"source": "invoice"}], "checked": "2026-12-01"}
    rec = record([event("2023-02-01", line("b"))], results=[ruling])
    kw = {"rubric": RUBRIC, "catalog": CATALOG, "grades": {"look": {"level": "medium"}}}
    assert any("calculated from the documents" in e for e in fnd.override_errors(rec, **kw))
    ruling["overrides"] = "It may be the A under another name."
    assert fnd.override_errors(rec, **kw) == []
    final = {fnd.result_key(r): r for r in fnd.findings(rec, **kw)}
    assert final["policy_approved", None, None, "b"] is ruling
    # The findings that build on it follow the ruling.
    assert not any((el, None, None, "b") in final for el in PER_MODEL)
    assert final["acquisition_after_approval", "buy", None, None]["outcome"] == "indeterminate"
    ruling["subject"] = {"type": "c"}
    assert any("nothing is calculated" in e for e in fnd.override_errors(rec, **kw))


def test_repo_stores_no_calculated_finding():
    """What the documents settle is never typed, unless to overrule it."""
    catalog = store.load_equipment()
    for folder in store.agency_paths():
        rec = store.load_agency(folder)
        assert fnd.override_errors(rec, rubric=RUBRIC, catalog=catalog, grades=store.grade_searches(rec, NEGATIVES)) == []
