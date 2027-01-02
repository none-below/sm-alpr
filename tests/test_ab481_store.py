#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 per-agency store (scripts/ab481_store.py).

The fixture under tests/fixtures/ab481/ is a fictional city, county sheriff and
contract town with fictional drone models. It uses every section of the agency
schema, so it doubles as the README's worked example. Each break test changes
one thing in one file and expects the checker to name it.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_findings as fnd  # noqa: E402
import ab481_store as store  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "ab481"
CITY = "agencies/example/example-city-pd"
ORDINANCE = "documents/2022-04-18-ordinance-2022-05.json"
REPORT = "documents/2025-04-01-report-2024.json"
FLIGHTS = "documents/2026-12-01-flights-2025.json"
RENEWAL_MEETING = "documents/2025-04-21-city-council.json"
ANSWER = "documents/2026-11-20-pra-26-101-answer.json"
SEARCH = "documents/2026-12-01-search-{}.json"


@pytest.fixture
def tree(tmp_path):
    """A store root: the real rubric and schemas, the fixture's records."""
    shutil.copy(store.AB481 / "rubric.json", tmp_path / "rubric.json")
    shutil.copy(store.AB481 / "negatives.json", tmp_path / "negatives.json")
    shutil.copytree(store.AB481 / "schema", tmp_path / "schema")
    shutil.copytree(FIXTURE / "agencies", tmp_path / "agencies")
    shutil.copytree(FIXTURE / "equipment", tmp_path / "equipment")
    return tmp_path


def run(root):
    return store.check_all(root, registry_path=root / "no-registry.json")


def edit(root, rel, fn):
    p = root / rel
    rec = json.loads(p.read_text())
    fn(rec)
    p.write_text(json.dumps(rec))


def result(f, element, **subject):
    for r in f["readings"]:
        if r["element"] == element and (r.get("subject") or {}) == subject:
            return r
    raise KeyError(element)


def city():
    """The example city's record."""
    return store.load_agency(FIXTURE / CITY)


def search(rec, sid):
    return next(s for s in rec["searches"] if s["id"] == f"2026-12-01-search-{sid}")


def test_example_is_clean(tree):
    assert run(tree) == []


def test_repo_store_is_clean():
    assert store.check_all() == []


def test_rubric_is_consistent():
    rubric = store.load_rubric()
    ids = [e["id"] for e in rubric["elements"]]
    assert len(ids) == len(set(ids))
    decisions = {d["id"] for d in rubric["decisions"]}
    groups = {g["id"] for g in rubric["groups"]}
    for e in rubric["elements"]:
        assert e["group"] in groups, e["id"]
        assert e["tier"] in rubric["tiers"], e["id"]
        assert e["grain"] in rubric["grains"], e["id"]
        assert e["grain"] in store.GRAIN_SECTION or e["grain"] in ("agency", "equipment_type"), e["id"]
        assert set(e["decisions"]) <= decisions, e["id"]
        assert set(e["evidence"]) <= set(rubric["evidence_kinds"]), e["id"]
    assert set(rubric["headline"]) <= set(ids)
    library = {s["id"] for s in json.loads((store.AB481 / "library.json").read_text())["sources"]}
    for d in rubric["decisions"]:
        assert set(d["basis"]) <= library, d["id"]


def test_sections_cover_schema():
    """Every array of id'd records in the schema is in the checker's id namespace."""
    schema = json.loads((store.AB481 / "schema" / "agency.schema.json").read_text())
    with_ids = {
        name
        for name, prop in schema["properties"].items()
        if prop.get("type") == "array"
        and "id" in schema["$defs"].get(prop["items"].get("$ref", "").split("/")[-1], {}).get("required", [])
    }
    assert with_ids == set(store.SECTIONS)


def says(f, section, i=0):
    return f["says"][section][i]


BREAKS = [
    # (what, file under the city's folder, edit to it, text the error must contain)
    ("not_found without searches", SEARCH.format("complaint-route"),
     lambda f: result(f, "complaint_channel_published").pop("searches"),
     "not_found must cite the searches"),
    ("met without evidence", SEARCH.format("complaint-route"),
     lambda f: result(f, "complaint_channel_published").update(outcome="met", searches=[]),
     "met must cite evidence"),
    ("not_assessed stored", "documents/2026-12-01-ab481-page.json",
     lambda f: result(f, "policy_posted").update(outcome="not_assessed"),
     "leave not_assessed out"),
    ("dangling source", ORDINANCE,
     lambda f: says(f, "policy_versions").update(cites=[{"source": "no-such-doc"}]),
     "'no-such-doc' not found"),
    ("id in the wrong section", REPORT,
     lambda f: says(f, "annual_reports")["submitted"].update(meeting="2025-04-01-report-2024"),
     "is in sources, expected meetings"),
    ("subject outside its grain", RENEWAL_MEETING,
     lambda f: f["readings"][0].update(element="approval_findings"),
     "is in renewal_events, expected approval_events"),
    ("agency-grain result with a subject", ORDINANCE,
     lambda f: next(r for r in f["readings"] if "subject" in r).update(element="policy_posted"),
     "grain agency takes no subject"),
    ("type subject on a non-per-type element", RENEWAL_MEETING,
     lambda f: f["readings"][0]["subject"].update(type="acme-hawk-2"),
     "not per_type"),
    ("type not in the catalog", FLIGHTS,
     lambda f: says(f, "equipment_units").update(type="acme-falcon"),
     "'acme-falcon' is not in the equipment catalog"),
    ("could_be not in the catalog", FLIGHTS,
     lambda f: says(f, "equipment_counts")["equipment"][1].update(could_be=["acme-falcon"]),
     "could_be 'acme-falcon' is not in the equipment catalog"),
    ("could_be on a matched line", FLIGHTS,
     lambda f: says(f, "equipment_counts")["equipment"][0].update(could_be=["acme-nest"]),
     "has both type and could_be"),
    ("a count with neither total nor list", FLIGHTS,
     lambda f: [says(f, "equipment_counts").pop(k) for k in ("total", "equipment")],
     "give the record's total"),
    ("unknown element", "documents/2026-12-01-ab481-page.json",
     lambda f: f["readings"].append({"element": "made_up", "outcome": "met", "checked": "2026-12-01"}),
     "element is not in the rubric"),
    ("same question read twice in one document", "documents/2026-12-01-ab481-page.json",
     lambda f: f["readings"].append(dict(result(f, "policy_posted"))),
     "a second reading of policy_posted"),
    ("id reused across sections", ORDINANCE,
     lambda f: says(f, "policy_versions").update(id="2025-04-01-report-2024"),
     "used twice"),
    ("unknown evidence kind", REPORT,
     lambda f: f["document"].update(kind="rumor"),
     "not in rubric evidence_kinds"),
    ("receipt that is not a receipt", "documents/2026-06-01-concern-email.json",
     lambda f: says(f, "concerns").update(receipt="2025-04-01-report-2024"),
     "is not a submission_receipt source"),
    ("key differs from folder name", "agency.json",
     lambda f: f["agency"].update(key="other-city-pd"),
     "does not match folder name"),
    ("wrong county folder", "agency.json",
     lambda f: f["agency"].update(county="San Mateo"),
     "belongs in agencies/san-mateo/"),
    ("null agency_id without a note", "agency.json",
     lambda f: f["agency"].pop("registry_note"),
     "registry_note"),
    ("two reports for one year", REPORT,
     lambda f: f["says"]["annual_reports"].append(dict(says(f, "annual_reports"), id="report-cy2024-b")),
     "a second report for 2024"),
    ("other agency without a file", FLIGHTS,
     lambda f: says(f, "deployments").update(by_agency="nowhere-pd"),
     "'nowhere-pd' has no agency folder"),
    # Files and what they hold.
    ("file named for another document", REPORT,
     lambda f: f["document"].update(id="2025-04-01-report"),
     "does not match the file name"),
    ("file name without its document's date", REPORT,
     lambda f: f["document"].update(date="2025-04-02"),
     "the name must start with its date, 2025-04-02"),
    ("document with no date", REPORT,
     lambda f: f["document"].pop("date"),
     "give the document's date"),
    ("minutes not named for their meeting's date", RENEWAL_MEETING,
     lambda f: f["documents"][0].update(id="2025-05-05-minutes"),
     "must start with the meeting's date"),
    ("a meeting listing its own sources", RENEWAL_MEETING,
     lambda f: f["meeting"].update(sources=["2025-04-21-minutes"]),
     "worked out from its documents"),
    ("a document on an item the agenda doesn't have", "documents/2022-04-04-staff-report.json",
     lambda f: f["document"].update(item="99"),
     "lists no item '99'"),
    ("a file holding two things", REPORT,
     lambda f: f.update(search={"id": "x", "date": "2025-04-01", "kind": "policy", "looking_for": "x", "places": []}),
     "is valid under each of"),
    ("a meeting file that doesn't say which document", RENEWAL_MEETING,
     lambda f: f["documents"].append({"id": "2025-04-21-video", "kind": "meeting_video", "title": "Video", "date": "2025-04-21"}),
     "name one in source"),
    ("typed sources in place of cites", REPORT,
     lambda f: says(f, "annual_reports").update(sources=[]),
     "should not be valid under"),
    ("a finding typed as calculated", "documents/2026-12-01-ab481-page.json",
     lambda f: result(f, "policy_posted").update(calculated=True),
     "'calculated' was unexpected"),
    ("a reading in a file of several documents that doesn't say which", RENEWAL_MEETING,
     lambda f: (f["documents"].append({"id": "2025-04-21-video", "kind": "meeting_video", "title": "Video", "date": "2025-04-21"}),
                f["says"]["renewal_events"][0].update(source="2025-04-21-minutes"), f["readings"][0].pop("source", None)),
     "name one in source"),
    # Negatives: how a search earns not_found, and absence proving not_met.
    ("search of an unknown kind", SEARCH.format("complaint-route"),
     lambda f: f["search"].update(kind="hunch"),
     "kind 'hunch' is not in negatives.json kinds"),
    ("search element outside its kind", SEARCH.format("complaint-route"),
     lambda f: f["search"]["elements"].append("renewal_vote"),
     "not one of kind 'complaint_channel'"),
    ("period search without a year", SEARCH.format("renewal-2023"),
     lambda f: f["search"].pop("year"),
     "give the year sought"),
    ("not_found on a search missing a required place", SEARCH.format("complaint-route"),
     lambda f: f["search"]["places"].pop(),
     "no answer from agency_site_search"),
    ("not_found on an uncaptured page that showed nothing", SEARCH.format("complaint-route"),
     lambda f: f["search"]["places"][0].pop("capture"),
     "no answer from agency_site"),
    ("not_found on a search missing a term", SEARCH.format("complaint-route"),
     lambda f: f["search"]["terms"].remove("complaint"),
     "terms not run: complaint"),
    ("not_found on a short window", SEARCH.format("report-2023"),
     lambda f: f["search"]["window"].update(to="2025-06"),
     "window ends before"),
    ("not_met by absence for an element absence can't prove", SEARCH.format("report-2023"),
     lambda f: result(f, "report_posted", year=2023).update(outcome="not_met"),
     "needs a search whose kind lets absence prove it"),
    ("pra place disagreeing with the answer", ANSWER,
     lambda f: f["document"].update(pra={"request": "26-101", "response": "pending"}),
     "the answer is pending"),
    ("answer_form on an answer with records", ANSWER,
     lambda f: f["document"]["pra"].update(response="records"),
     "answer_form applies only to response no_records"),
    ("pra place without the answer", SEARCH.format("report-2023"),
     lambda f: f["search"]["places"][-1].pop("capture"),
     "a pra place needs capture"),
    ("year subject for a report on file", REPORT,
     lambda f: says(f, "annual_reports").update(year=2023),
     "a report for 2023 is on file"),
    ("year subject with met", SEARCH.format("report-2023"),
     lambda f: result(f, "report_posted", year=2023).update(outcome="met", evidence=[{"source": "2025-04-01-report-2024"}]),
     "only not_found, not_met or not_due"),
    ("a finding checked before a document it cites was saved", "documents/2022-04-18-ordinance-2022-05.json",
     lambda f: f["readings"][0].update(checked="2026-11-30", evidence=[{"source": "2022-03-01-proposed-policy"}]),
     "checked 2026-11-30, but it cites a document saved 2026-12-01"),
    ("year subject on another grain", SEARCH.format("report-2023"),
     lambda f: result(f, "report_posted", year=2023).update(element="policy_posted"),
     "subject.year is only for grains"),
    ("year and id together", REPORT,
     lambda f: f["readings"][0].update(subject={"id": "report-cy2024", "year": 2023}),
     "not both"),
    ("coverage list that is not a source", SEARCH.format("renewal-2023"),
     lambda f: f["search"]["places"][0]["coverage"].update(listed_from="2022-04-04-city-council"),
     "is in meetings, expected sources"),
    # Shape errors come from the JSON Schema, in the file or once assembled.
    ("bad date", RENEWAL_MEETING, lambda f: f["meeting"].update(date="4/21/2025"), "meeting/date"),
    ("a use the policy doesn't name", "documents/2022-04-18-ordinance-2022-05.json",
     lambda f: says(f, "policy_versions")["authorized_uses"][0]["uses"].append("watching a protest"),
     "'watching a protest' is not in the text it quotes"),
    ("a shared count on one line", REPORT,
     lambda f: says(f, "annual_reports")["equipment_reported"][0].update(quantity=None, quantity_together=3),
     "has quantity_together 3; use quantity"),
    ("a shared count beside a count", REPORT,
     lambda f: says(f, "annual_reports")["equipment_reported"][0].update(quantity=2, quantity_together=3),
     "has both quantity and quantity_together"),
    ("a rough date with a day", "documents/2022-06-01-invoice-77.json",
     lambda f: says(f, "equipment_events").update(date_basis="about"), "is a month or a year"),
    ("the earliest day with no latest one", "documents/2022-06-01-invoice-77.json",
     lambda f: says(f, "equipment_events").update(not_before="2022-05"), "goes with a date marked `by`"),
    ("a price quote from after the order", "documents/2022-06-01-invoice-77.json",
     lambda f: says(f, "equipment_events").update(quoted={"date": "2022-06-02", "page": 1}), "goes with an order and comes before it"),
    ("a price quote on a price quote", "documents/2022-06-01-invoice-77.json",
     lambda f: says(f, "equipment_events").update(kind="quote", quoted={"date": "2022-05-01", "page": 1}), "goes with an order and comes before it"),
    *[(f"{entry} at another body's meeting", f"documents/{meeting}.json", lambda f: f["meeting"].update(body="Council of Example City"),
       f"{entry}: {meeting} is a meeting of the Council of Example City, and the agency's governing body is the City Council")
      for entry, meeting in (("approval_event approve-2022", "2022-04-18-city-council"), ("renewal_event renew-2025", "2025-04-21-city-council"),
                             ("annual_report report-cy2024", "2025-04-21-city-council"))],
    *[(f"a {kind} that doesn't say what it is for", "documents/2022-06-01-invoice-77.json",
       lambda f, kind=kind: says(f, "equipment_events").update(kind=kind) or says(f, "equipment_events").pop("equipment"), "give its equipment")
      for kind in ("purchase", "grant", "quote", "rfp")],
    *[(f"{text!r} for a number", REPORT, lambda f, text=text: says(f, "annual_reports")["equipment_reported"][0].update(quantity_sought=text), f"has quantity_sought {text!r}. Type a number")
      for text in ("N/A", "none", "2", "three (3)", "-", "")],
    ("the body under another name", f"documents/{'2025-04-21-city-council'}.json", lambda f: f["meeting"].update(body="Example City Council"),
     "'Example City Council' looks like the governing body under another name. Write it 'City Council'"),
    *[("an item that isn't on the agenda", rel, lambda f, kind=kind: says(f, kind).update(meeting="2025-04-21-city-council", item="99"), "lists no item '99'")
      for rel, kind in (("documents/2022-06-01-invoice-77.json", "equipment_events"), (FLIGHTS, "equipment_counts"))],
    ("a model it wants that isn't in the catalog", REPORT,
     lambda f: says(f, "annual_reports").update(seeking=[{"n": 2, "type": "no-such-model"}]), "'no-such-model' is not in the equipment catalog"),
    ("a model it wants with no number", REPORT,
     lambda f: says(f, "annual_reports").update(seeking=[{"given": "vague", "type": "dji-avata"}]), "'n' is a dependency of 'type'"),
    ("an order counted twice", "documents/2022-06-01-invoice-77.json",
     lambda f: says(f, "equipment_events")["equipment"].append({"as_written": "two drones", "type": None, "quantity": 2, "source": "2022-04-18-ordinance-2022-05"}),
     "'two drones' (2022-04-18-ordinance-2022-05) names no model, and another document lists this order's models"),
    ("an outside agency named twice", "documents/2026-12-01-flights-2025.json",
     lambda f: says(f, "deployments").update(by="Bay PD", by_agency="example-county-so"),
     "has both by and by_agency"),
    ("unknown field", "agency.json", lambda f: f["agency"].update(slug="x"), "Additional properties"),
    ("unknown field in what a document says", REPORT,
     lambda f: says(f, "annual_reports").update(mailed="yes"), "annual_reports/report-cy2024: Additional properties"),
    ("unknown section", REPORT, lambda f: f["says"].update(results=[]), "Additional properties"),
]


@pytest.mark.parametrize("what,rel,fn,expect", BREAKS, ids=[b[0] for b in BREAKS])
def test_break_is_caught(tree, what, rel, fn, expect):
    edit(tree, f"{CITY}/{rel}", fn)
    errors = run(tree)
    assert any(expect in e for e in errors), errors


def test_what_the_body_check_lets_through(tree):
    """A committee's hearing on the policy, another city's council, and a number in words."""
    edit(tree, f"{CITY}/documents/2022-04-04-city-council.json", lambda f: f["meeting"].update(type="committee", body="Public Safety Committee"))
    edit(tree, f"{CITY}/{REPORT}", lambda f: says(f, "annual_reports")["equipment_reported"][0].update(quantity_sought="several"))
    other = json.loads((tree / CITY / RENEWAL_MEETING).read_text())
    other = {"schema": other["schema"], "meeting": {**other["meeting"], "id": "2025-05-05-city-council", "date": "2025-05-05", "body": "Half Moon Bay City Council"}}
    (tree / CITY / "documents" / "2025-05-05-city-council.json").write_text(json.dumps(other))
    assert run(tree) == []
    # A yearly report or a renewal vote that only went to a committee is still stopped.
    edit(tree, f"{CITY}/{RENEWAL_MEETING}", lambda f: f["meeting"].update(type="committee", body="Public Safety Committee"))
    assert any("renewal_event renew-2025: 2025-04-21-city-council is a meeting of the Public Safety Committee" in e for e in run(tree))


def test_an_order_whose_agenda_item_did_not_pass(tree):
    """A staff report "to buy" shows a plan, not an order, when the item was pulled."""
    pulled = lambda f: f["meeting"]["items"][0].update(action="pulled")
    meeting, invoice = f"{CITY}/{RENEWAL_MEETING}", f"{CITY}/documents/2022-06-01-invoice-77.json"
    says_so = lambda: any("its agenda item didn't pass" in e for e in run(tree))
    edit(tree, meeting, pulled)
    edit(tree, invoice, lambda f: f["document"].update(meeting="2025-04-21-city-council", item="5"))
    assert not says_so()  # the paper reports on a purchase of 2022
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(date="2025-04-21"))
    assert says_so()
    # The minutes of that meeting don't show that it was bought all the same. Those of a later one can.
    minutes = json.loads((tree / invoice).read_text())["says"]["equipment_events"][0]["cites"]
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(cites=[*minutes, {"source": "2025-04-21-minutes"}], meeting="2025-04-21-city-council"))
    assert says_so()
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(cites=[*minutes, {"source": "2025-04-21-minutes"}, {"source": "2022-04-18-minutes"}]))
    assert not says_so()
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(cites=minutes) or says(f, "equipment_events").pop("meeting"))
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(kind="quote"))
    assert not says_so()  # a price quote only shows a plan
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(kind="purchase"))
    receipt = json.loads((tree / invoice).read_text())
    receipt["document"] = {k: v for k, v in receipt["document"].items() if k not in ("meeting", "item")} | {"id": "2025-04-22-receipt", "date": "2025-04-22"}
    (tree / invoice).with_name("2025-04-22-receipt.json").write_text(json.dumps(receipt))
    assert not run(tree)  # another paper shows that it was bought all the same
    (tree / invoice).with_name("2025-04-22-receipt.json").unlink()
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(date_basis="scheduled"))
    assert not says_so()  # still to come, so it only shows a plan
    edit(tree, invoice, lambda f: (says(f, "equipment_events").pop("date_basis"), says(f, "equipment_events").update(meeting="2022-04-18-city-council", item="4c")))
    assert not says_so()  # another meeting passed it
    edit(tree, invoice, lambda f: says(f, "equipment_events").update(meeting="2025-04-21-city-council", item="5"))
    assert says_so()


def test_not_found_needs_a_search_of_that_year(tree):
    edit(tree, f"{CITY}/{SEARCH.format('report-2023')}", lambda f: result(f, "report_posted", year=2023)["subject"].update(year=2022))
    assert any("not_found needs a search of this element" in e for e in run(tree)), run(tree)


def missed(root):
    """What the city's record says about the years with no report or vote on file."""
    rec = store.with_findings(store.load_agency(root / CITY), store.load_rubric(root), store.load_equipment(root), store.load_negatives(root))
    return {(r["element"], r["subject"]["year"]): r for r in rec["results"] if r.get("calculated") and "year" in (r.get("subject") or {})}


def test_a_missed_year_comes_from_its_search(tree):
    got = missed(tree)
    assert {k: r["outcome"] for k, r in got.items()} == {("report_on_time", 2023): "not_met", ("renewal_vote", 2023): "not_met"}
    assert {x["label"]: x["says"] for x in got["renewal_vote", 2023]["rows"]}["In 2024"] == "none that we found, as of 12/1/2026"


@pytest.mark.parametrize("sid,element,place,fn", [
    ("renewal-2023", "renewal_vote", 0, lambda c: c.update(missing=["2024-03-04"])),  # a gap in the meeting list
    ("renewal-2023", "renewal_vote", 0, lambda c: c.pop("checked_against")),          # or nobody looked for one
    ("report-2023", "report_on_time", 2, lambda c: c.pop("checked_against")),
    ("report-2023", "report_on_time", 2, lambda c: c.update(searched=90)),
])
def test_a_search_with_a_hole_proves_no_missed_year(tree, sid, element, place, fn):
    edit(tree, f"{CITY}/{SEARCH.format(sid)}", lambda f: fn(f["search"]["places"][place]["coverage"]))
    assert run(tree) == []
    assert missed(tree)[element, 2023]["outcome"] == "not_found"


def test_a_vote_that_turns_up_ends_the_missed_year(tree):
    old = json.loads((tree / CITY / RENEWAL_MEETING).read_text())
    text = json.dumps(old).replace("2025-04-21", "2024-04-22").replace("renew-2025", "renew-2024").replace("report-cy2024", "report-cy2023")
    doc = json.loads(text)
    doc["says"] = {"renewal_events": [{"id": "renew-2024", "meeting": "2024-04-22-city-council", "instrument": "resolution", "result": "renewed",
                                       **({"source": doc["documents"][0]["id"]} if len(doc.get("documents", [])) > 1 else {}), "cites": [{"page": 1}]}]}
    (tree / CITY / "documents/2024-04-22-city-council.json").write_text(json.dumps(doc))
    assert ("renewal_vote", 2023) not in missed(tree)


def test_contract_city_needs_its_agency(tree):
    shutil.rmtree(tree / "agencies/example/example-county-so")
    errors = run(tree)
    assert any("contracting_agency 'example-county-so' has no agency folder" in e for e in errors), errors


def test_equipment_id_matches_file(tree):
    edit(tree, "equipment/acme-nest.json", lambda r: r.update(id="acme-nest-2"))
    assert any("does not match file name" in e for e in run(tree))


def test_folder_holds_only_the_three_kinds_of_file(tree):
    folder = tree / CITY
    (folder / "notes.json").write_text("{}")
    assert any("holds agency.json, documents/ and findings/" in e for e in run(tree))
    (folder / "notes.json").rename(folder.parent / "example-city-pd.json")
    assert any("agency files go in a folder" in e for e in run(tree))
    (folder.parent / "example-city-pd.json").unlink()
    (folder / "agency.json").unlink()
    assert any("no agency.json" in e for e in run(tree))


def test_documents_add_to_one_entry_and_keep_who_said_what():
    """The approval: the ordinance gives the instrument, each meeting its hearing, the minutes the vote."""
    a = city()["approval_events"][0]
    assert [c["source"] for c in a["sources"]] == ["2022-04-04-minutes", "2022-04-18-minutes", "2022-04-18-ordinance-2022-05"]
    assert [h["action"] for h in a["hearings"]] == ["first_reading", "second_reading"]
    assert a["said_by"]["instrument"]["source"] == "2022-04-18-ordinance-2022-05"
    assert a["said_by"]["vote"]["source"] == "2022-04-18-minutes"
    # A later flight export adds a serial number to a drone an earlier one named.
    unit = next(u for u in city()["equipment_units"] if u["id"] == "unit-hawk-t")
    assert (unit["serial"], unit["said_by"]["serial"]["source"]) == ("AH2T-0007", "2026-12-15-flights-export")
    assert unit["said_by"]["callsign"] == {"source": "2026-12-01-flights-2025", "page": "Vehicle"}


def test_meeting_documents_are_worked_out():
    m = next(m for m in city()["meetings"] if m["id"] == "2022-04-04-city-council")
    assert m["sources"] == ["2022-04-04-minutes"]
    assert m["items"][0]["sources"] == ["2022-04-04-staff-report"]


def doc(name, of="contract", **event):
    """A document that says something about one contract."""
    return f"{name}.json", {"schema": "ab481-document/1",
                            "document": {"id": name, "kind": of, "title": name, "date": name[:10]},
                            "says": {"equipment_events": [{"id": "buy", **event}]}}


def test_a_later_document_fills_in_a_contract_line():
    """A staff report names the model; the quote found later gives the number."""
    staff = doc("2024-03-04-staff", kind="contract", date="2024-03-04", vendor="Acme",
                equipment=[{"as_written": "Hawk II", "type": "acme-hawk-2", "page": 3}], cites=[{"page": 2}])
    quote = doc("2024-04-01-quote", vendor="Acme", equipment=[{"as_written": "HAWK II KIT", "type": "acme-hawk-2", "quantity": 2, "page": 9},
                                                              {"as_written": "NEST", "type": "acme-nest", "quantity": 1}])
    rec, errors = store.assemble({"agency": {}}, [quote, staff], [])  # order given doesn't matter
    assert errors == []
    e = rec["equipment_events"][0]
    assert e["equipment"][0] == {"as_written": "Hawk II", "type": "acme-hawk-2", "page": 3, "source": "2024-03-04-staff",
                                 "quantity": 2, "said_by": {"quantity": {"source": "2024-04-01-quote", "page": 9}}}
    assert e["equipment"][1]["source"] == "2024-04-01-quote"
    assert e["said_by"]["vendor"] == {"source": "2024-03-04-staff", "page": 2}
    assert [c["source"] for c in e["sources"]] == ["2024-03-04-staff", "2024-04-01-quote"]


@pytest.mark.parametrize("staff,contract,want,differ", [
    # Docks' drones and the rest are two lines, in the order they are in or not.
    ([(3, None), (1, None)], [(1, None), (3, None)], [3, 1], 0),
    # One line for all of them in one document. If the totals agree, the document that says more is kept.
    ([(4, None)], [(3, None), (1, None)], [3, 1], 0),
    ([(3, None), (1, None)], [(4, None)], [3, 1], 0),
    ([(None, None)], [(3, None), (1, None)], [3, 1], 0),
    ([(4, None)], [(3, None), (None, None)], [4], 0),
    # If they don't, the contract is right, and the check says so.
    ([(5, None)], [(3, None), (1, None)], [3, 1], 1),
    ([(3, None), (2, None)], [(4, None)], [4], 1),
    ([(3, None), (2, None)], [(3, None), (1, None)], [3, 1], 1),
    # Another agency's drones of the same model stay that agency's.
    ([(3, None), (2, "the county")], [(3, None), (2, "the county")], [3], 0),
    ([(3, None)], [(3, None), (2, "the county")], [3], 0),
])
def test_two_documents_that_list_one_contract_in_different_lines(staff, contract, want, differ):
    """The same number of drones whatever the files are called, so whichever is read first."""
    lines = lambda says: [{"as_written": "Hawk II", "type": "acme-hawk-2", **({"quantity": n} if n else {}), **({"owner": o} if o else {})} for n, o in says]
    for first, second in (("2024-03-04", "2024-04-01"), ("2024-04-01", "2024-03-04")):
        rec, errors = store.assemble({"agency": {}}, [doc(f"{first}-staff", "staff_report", equipment=lines(staff)),
                                                      doc(f"{second}-contract", equipment=lines(contract))], [])
        have = rec["equipment_events"][0]["equipment"]
        assert errors == [] and sorted((ln["quantity"] for ln in have if not ln.get("owner")), reverse=True) == want
        assert sum(ln["quantity"] for ln in have if ln.get("owner")) == sum(n for n, o in contract if o)
        assert len(rec.get("differ", [])) == differ


def costs(name, amount, n, of="staff_report"):
    return doc(name, of, amount=amount, equipment=[{"as_written": "Hawk II", "type": "acme-hawk-2", "quantity": n}])


@pytest.mark.parametrize("docs,want", [
    # Two staff reports: the later one is right.
    ([costs("2024-03-04-staff", 100, 1), costs("2024-04-01-staff", 120, 2)], "2024-04-01-staff"),
    # The contract beats what the agency says about it, before or after.
    ([costs("2024-03-04-contract", 100, 1, "contract"), costs("2024-04-01-staff", 120, 2)], "2024-03-04-contract"),
    ([costs("2024-03-04-staff", 120, 2), costs("2024-04-01-contract", 100, 1, "contract")], "2024-04-01-contract"),
    # A later contract beats an earlier one, with staff reports on both sides.
    ([costs("2024-03-04-contract", 100, 1, "contract"), costs("2024-04-01-contract", 90, 3, "contract"), costs("2024-05-01-staff", 120, 2)],
     "2024-04-01-contract"),
])
def test_which_document_wins_when_two_differ(docs, want):
    """The same whatever order they were added in, and the other's word is kept too."""
    right = next(d for _, d in docs if d["document"]["id"] == want)["says"]["equipment_events"][0]
    for order in (docs, docs[::-1]):
        rec, errors = store.assemble({"agency": {}}, order, [])
        e = rec["equipment_events"][0]
        assert errors == []
        assert (e["amount"], e["said_by"]["amount"]["source"]) == (right["amount"], want)
        assert e["equipment"][0]["quantity"] == right["equipment"][0]["quantity"]
        assert {d["field"] for d in rec["differ"]} == {"amount", "acme-hawk-2 quantity"}
        assert all(d["kept"]["source"] == want for d in rec["differ"][-2:])


BY = {"date": "2025-08-29", "date_basis": "by", "not_before": "2024-10-28"}


@pytest.mark.parametrize("staff,kind,other,want,differ", [
    # The contract has the day itself, so nothing is left of "by".
    (BY, "contract", {"date": "2025-02-14"}, {"date": "2025-02-14"}, 0),
    (BY, "contract", {"date": "2025-02-14", "date_basis": "actual"}, {"date": "2025-02-14", "date_basis": "actual"}, 0),
    # A later report that gives only the year doesn't undo the day we had.
    ({"date": "2025-02-14"}, "staff_report", {"date": "2025", "date_basis": "about"}, {"date": "2025-02-14"}, 0),
    # Both can't be right: the later one wins, and the check says so.
    ({"date": "2025-02-14"}, "staff_report", {"date": "2025-03-14"}, {"date": "2025-03-14"}, 1),
    # An earlier "by" still can't be before what the first one showed.
    (BY, "staff_report", {"date": "2025-06", "date_basis": "by"}, {**BY, "date": "2025-06"}, 1),
])
def test_two_documents_on_the_day_of_one_event(staff, kind, other, want, differ):
    """The day and how exact it is go together, whatever order the documents were added in."""
    docs = [doc("2025-09-15-staff", "staff_report", **staff), doc("2026-03-01-other", kind, **other)]
    for order in (docs, docs[::-1]):
        rec, errors = store.assemble({"agency": {}}, order, [])
        e = rec["equipment_events"][0]
        assert errors == [] and {k: e[k] for k in BY if k in e} == want and BY.keys() & e["said_by"].keys() == want.keys()
        assert len(rec.get("differ", [])) == differ


def test_a_record_and_a_claim():
    """A contract or a flight log is a record of what it says. What the agency says about it is a claim."""
    basis = lambda *docs: store.assemble({"agency": {}}, list(docs), [])[0]["equipment_events"][0]["basis"]
    staff, contract = costs("2024-03-04-staff", 100, 1), costs("2024-04-01-contract", 100, 1, "contract")
    assert (basis(staff), basis(contract), basis(staff, contract)) == ("claim", "record", "record")
    # A staff report with the contract attached, which a person has to say.
    assert basis(doc("2024-03-04-staff", "staff_report", basis="record")) == "record"
    assert fnd.RECORD_KINDS | fnd.VOTE_RECORDS <= set(store.load_rubric()["evidence_kinds"])
    # A total is only as good as its weakest part.
    assert fnd.resting([{"basis": "record"}, {"basis": "claim"}]) == {"basis": "claim"}
    # For a vote, the minutes are the record.
    assert (fnd.basis_of(["minutes"], "approval_events"), fnd.basis_of(["minutes"])) == ("record", "claim")


def page(day, outcome, **more):
    """A capture of the agency's page, and what someone read on it."""
    name = f"{day}-page"
    return f"{name}.json", {"schema": "ab481-document/1", "document": {"id": name, "kind": "web_capture", "title": name, "date": day},
                            "readings": [{"element": "complaint_channel_published", "outcome": outcome, "checked": "2026-12-01", **more}]}


def test_the_latest_document_wins_whatever_order_they_come_in():
    """An older document that turns up slots in behind the newer ones."""
    def now(*docs):
        rec, errors = store.assemble({"agency": {}}, list(docs), [])
        assert errors == []
        return [(r["outcome"], r["read_in"]) for r in rec["results"]]
    a, b, c = page("2023-05-01", "met"), page("2025-01-10", "partial"), page("2026-02-01", "not_met")
    assert now(a) == [("met", "2023-05-01-page")]
    assert now(c, a) == now(a, b, c) == now(c, b, a) == [("not_met", "2026-02-01-page")]
    assert now(b, a) == [("partial", "2025-01-10-page")]


def test_words_for_a_line_need_that_fact(tree):
    """Evidence that names a line is shown there, so the finding has to have that fact."""
    edit(tree, f"{CITY}/{ORDINANCE}", lambda f: f["readings"][0].setdefault("evidence", []).append({"page": 1, "line": "Z"}))
    assert any("evidence for Z" in e for e in run(tree))


def test_a_reading_cites_its_own_document():
    rec, _ = store.assemble({"agency": {}}, [page("2023-05-01", "met"), page("2025-01-10", "met", evidence=[
        {"quote": "Call us"}, {"source": "2023-05-01-page", "page": 2}])], [])
    assert rec["results"][0]["evidence"] == [{"source": "2025-01-10-page", "quote": "Call us"}, {"source": "2023-05-01-page", "page": 2}]
    assert rec["readings"][0]["evidence"] == [{"source": "2023-05-01-page"}]


def policy(day, version, *models, says=None, **more):
    """A policy the Council approved that day, listing models, with what someone read in it on each."""
    name = f"{day}-policy"
    return f"{name}.json", {
        "schema": "ab481-document/1", "document": {"id": name, "kind": "policy", "title": name, "date": day},
        "readings": [{"element": "policy_training", "subject": {"type": m}, "outcome": o, "checked": "2026-12-01"} for m, o in (says or {}).items()],
        "says": {"policy_versions": [{"id": version, "stage": "adopted", "equipment_listed": [{"as_written": m, "type": m} for m in models], **more}],
                 "approval_events": [{"id": f"ok-{version}", "adopted": day, "policy_version": version, "instrument": "ordinance"}]}}


def test_a_new_policy_ends_what_was_read_in_the_last_one():
    """What the 2022 policy said on training isn't shown as what the 2024 one says. It's unchecked until someone reads that."""
    old = policy("2022-05-02", "p1", "hawk", "nest", says={"hawk": "met", "nest": "met"})
    unread = policy("2024-05-06", "p2", "hawk", supersedes="p1")
    read = policy("2024-05-06", "p2", "hawk", supersedes="p1", says={"hawk": "not_met"})

    def now(*docs):
        rec, errors = store.assemble({"agency": {}}, list(docs), [])
        assert errors == []
        return {r["subject"]["type"]: (r["outcome"], r["read_in"][:4]) for r in rec["results"]}, fnd.latest(rec, rec["readings"])[1]
    assert now(old) == ({"hawk": ("met", "2022"), "nest": ("met", "2022")}, [])
    # The nest isn't on the new list, so the old policy is the last word on it.
    got, left = now(old, unread)
    assert got == {"nest": ("met", "2022")}
    assert left == ["policy_training hawk: the policy approved 5/6/2024 lists the hawk, and was last read for this in 2022-05-02-policy"]
    assert now(read, old) == ({"hawk": ("not_met", "2024"), "nest": ("met", "2022")}, [])


def test_nothing_in_the_store_is_waiting_to_be_read_again():
    """A newer document has passed something a person read. Read the newer one for the same points."""
    assert store.to_read() == []


def test_every_document_leads_to_its_file():
    folder = FIXTURE / CITY
    files, rec = store.document_files(folder), city()
    assert set(files) == {x["id"] for sec in ("sources", "meetings", "searches") for x in rec[sec]}
    assert all((folder / f).is_file() for f in files.values())
    assert files["2022-04-18-minutes"] == "documents/2022-04-18-city-council.json"


def test_file_schemas_follow_agency_schema():
    """A document can speak to every section of the record that isn't a file of its own."""
    schemas = {n: json.loads((store.AB481 / "schema" / f"{n}.schema.json").read_text()) for n in ("agency", "document", "info")}
    assert tuple(schemas["document"]["properties"]["says"]["properties"]) == store.SAYS
    assert set(store.SAYS) | {"sources", "meetings", "searches"} == set(store.SECTIONS)
    assert set(schemas["info"]["properties"]) <= set(schemas["agency"]["properties"])
    defs = schemas["agency"]["$defs"]
    lists = {k for d in defs.values() for k, v in d.get("properties", {}).items() if v.get("$ref") == "#/$defs/listings"}
    assert lists == store.LINE_LISTS


def test_registry_id_must_exist(tree):
    reg = tree / "registry.json"
    reg.write_text(json.dumps([{"agency_id": "00000000-0000-0000-0000-000000000001"}]))
    edit(tree, f"{CITY}/agency.json", lambda r: r["agency"].update(agency_id="00000000-0000-0000-0000-000000000002"))
    errors = store.check_all(tree, registry_path=reg)
    assert any("is not in agency_registry.json" in e for e in errors), errors


def grades(rec):
    return {k.removeprefix("2026-12-01-search-"): g for k, g in store.grade_searches(rec, store.load_negatives()).items()}


def test_example_search_grades():
    """The worked example shows each grade: a closed and confirmed report search,
    a closed renewal search, a sweep, and a stopped search kept at low."""
    g = grades(city())
    assert g["report-2023"] == {
        "level": "high", "closed": True, "confirmed": True, "proves_absence": True, "caveat": None, "gaps": []}
    assert g["renewal-2023"]["proves_absence"] and not g["renewal-2023"]["confirmed"]
    assert g["complaint-route"]["level"] == g["approvals"]["level"] == "medium"
    assert g["renewal-2024"]["level"] == "low"
    assert any("no answer from" in x for x in g["renewal-2024"]["gaps"])


def test_confirmation_alone_does_not_close():
    """A no-records determination raises the grade but closes no meeting record,
    so a kind needing a closed set still can't prove absence on it."""
    rec = city()
    search(rec, "report-2023")["places"][2].pop("coverage")
    g = grades(rec)["report-2023"]
    assert (g["level"], g["closed"], g["confirmed"], g["proves_absence"]) == ("high", False, True, False)


def test_closed_set_alone_proves_missing_report_with_caveat():
    """Decision annual_report_absence: a closed agenda and minutes search proves a
    report missing without a records request, and the page shows the caveat."""
    rec = city()
    s = search(rec, "report-2023")
    s["places"] = [pl for pl in s["places"] if pl["where"] != "pra"]
    g = grades(rec)["report-2023"]
    assert (g["level"], g["closed"], g["confirmed"], g["proves_absence"]) == ("high", True, False, True)
    assert g["caveat"] == "annual_report_absence"
    rubric = store.load_rubric()
    assert any(d["id"] == g["caveat"] and d.get("caveat") for d in rubric["decisions"])


def test_negatives_are_consistent():
    neg = store.load_negatives()
    rubric = store.load_rubric()
    ids = {e["id"] for e in rubric["elements"]}
    decisions = {d["id"] for d in rubric["decisions"]}
    assert {"not_found_minimum", "absence_closed_set", "annual_report_absence"} <= decisions
    schema = json.loads((store.AB481 / "schema" / "agency.schema.json").read_text())
    place = schema["$defs"]["search"]["properties"]["places"]["items"]["properties"]
    wheres = set(place["where"]["enum"])
    results = set(place["result"]["enum"])
    responses = set(schema["$defs"]["source"]["properties"]["pra"]["properties"]["response"]["enum"])
    assert set(neg["pra_place_result"]) == responses
    assert set(neg["pra_place_result"].values()) <= results
    assert set(neg["capture_required"]) | set(neg["meeting_places"]) <= wheres
    for name, k in neg["kinds"].items():
        assert set(k["elements"]) <= ids, name
        assert set(k.get("absence_elements", [])) <= set(k["elements"]), name
        assert k["absence"] in (None, "closed", "closed_and_confirmed"), name
        assert k["window"] in neg["windows"], name
        assert set(k["terms"]) <= set(neg["terms"]), name
        for group in k["places"]:
            assert set(group) <= wheres, name
        assert set(k.get("also", [])) <= wheres, name
        if k["absence"]:
            assert any(set(g) & set(neg["meeting_places"]) for g in k["places"]), name


def meeting(mid, on, **docs):
    return {"id": mid, "date": on, "time": "19:00", "title": "City Council Regular Meeting", "documents": docs}


def test_meeting_lists_from_two_portals(tmp_path):
    """A body that changed portals: the old calendar's empty rows for later meetings are dropped."""
    import ab481_meetings as mt

    old = {"listed_from": [{"url": "old"}], "meetings": [
        meeting(1, "2026-09-28", agenda=5), meeting(2, "2026-10-12"), meeting(3, "2026-12-28")]}
    new = {"listed_from": [{"url": "new"}], "meetings": [meeting(191, "2026-10-12", Agenda=950)]}
    for name, x in (("old", old), ("new", new)):
        (tmp_path / name).write_text(json.dumps(x))
    rows, fetched = mt.read_lists([tmp_path / "old", tmp_path / "new"])
    assert [m["id"] for m in rows] == [1, 191, 3]  # 12/28 is on no other list, so it stays
    assert [f["url"] for f in fetched] == ["old", "new"]
    new["meetings"].append(meeting(1, "2026-10-26", Agenda=955))
    (tmp_path / "new").write_text(json.dumps(new))
    with pytest.raises(SystemExit):
        mt.read_lists([tmp_path / "old", tmp_path / "new"])


def test_draft_minutes_printed_in_a_later_agenda():
    """A packet saved as agenda.txt: a page headed Minutes, for the same kind of meeting on that day."""
    import ab481_meetings as mt

    page = "\f".join(["Approve the Draft Special Meeting Minutes for June 23, 2026", "  MINUTES\n SAN BRUNO CITY COUNCIL SPECIAL MEETING\n June 23, 2026"])
    assert mt.prints_minutes(page, "2026-06-23", "City Council Special Meeting")
    assert not mt.prints_minutes(page, "2026-06-23", "City Council Regular Meeting")
    assert not mt.prints_minutes(page, "2026-06-09", "City Council Special Meeting")
    assert not mt.prints_minutes(page.split("\f")[0], "2026-06-23")


@pytest.mark.parametrize("later_text, searched", [("packet.txt", 2), ("agenda.txt", 1)])
def test_draft_minutes_count_only_in_a_packet(tmp_path, monkeypatch, later_text, searched):
    """An agenda that lists earlier minutes for approval doesn't print them; a packet does."""
    import ab481_meetings as mt

    (tmp_path / "list.json").write_text(json.dumps({"listed_from": [], "meetings": [
        meeting(1, "2024-03-25", agenda=1), meeting(2, "2024-04-08", agenda=2)]}))
    for folder, files in {"1_2024-03-25": {"agenda.txt": "Budget"},
                          "2_2024-04-08": {later_text: "Approve the minutes of March 25, 2024. CEQA", "minutes.txt": "x"}}.items():
        (tmp_path / folder).mkdir()
        for name, text in files.items():
            (tmp_path / folder / name).write_text(text)
    monkeypatch.setattr(sys, "argv", ["x", "--list", str(tmp_path / "list.json"), "--mirror", str(tmp_path), "--body", "City Council",
                                      "--portal", "x-ca", "--from", "2024-01-01", "--to", "2024-12-31", "--out", str(tmp_path / "out.json"),
                                      "--cache", str(tmp_path / "cache")])
    mt.main()
    assert json.loads((tmp_path / "out.json").read_text())["coverage"]["searched"] == searched


def test_meeting_search_parsing():
    """scripts/ab481_meetings.py: minutes-approval dates and statute terms as clerks print them."""
    import ab481_meetings as mt

    text = ("Approve the following minutes: the special and regular meetings of May 6, 2024, May 20, 2024, and June 3,\n"
            "2024; and the special meeting minutes of May 22, 2024. CEQA: not a project.")
    assert mt.approved_dates(text, "2024-07-15") == {"2024-05-06", "2024-05-20", "2024-06-03", "2024-05-22"}
    # A bare date takes the next year printed, read back a year if that would be after this meeting.
    text = "Approve the minutes of the special meeting of December 1, 2022; regular meeting of December 5; and January 3, 2023. BUDGET"
    assert mt.approved_dates(text, "2023-02-06") == {"2022-12-01", "2022-12-05", "2023-01-03"}
    # The span ends at the sentence, not in the next agenda item's dates.
    text = "Approve the minutes of the City Council on September 15, 2025. 5. Calendar: relocate the January 12, 2026 meeting."
    assert mt.approved_dates(text, "2025-10-20") == {"2025-09-15"}
    # Another body's minutes printed in the packet don't count.
    assert mt.approved_dates("Approve the minutes of the Planning Commission Regular meeting of March 22, 2022. CEQA", "2023-01-24") == set()
    # --approve: a city that names its minutes another way, in a packet that also prints later dates.
    own = mt.re.compile(r"City/EMID\s+(?:Regular|Special)\s+Meeting\s+Minutes\s+of\s+(\w+\s+\d+,\s+\d{4})", mt.re.I)
    text = "City/EMID Special Meeting\nMinutes of April 20, 2026; City/EMID Regular Meeting Minutes of May 18, 2026"
    assert mt.approved_dates(text, "2026-05-04", own) == {"2026-04-20"}
    # Dates in numbers, as IQM2 names its attachments.
    own = mt.re.compile(r"Attachment\s+[A-Z]:\s*Minutes\s+of\s+([^\n]{0,40}?\d{1,2}-\d{1,2}-\d{4})", mt.re.I)
    text = "Attachment A: Minutes of 11-28-2022 Regular Meeting\nAttachment B: Minutes of City Council Special Meeting on 9-27-2022"
    assert mt.approved_dates(text, "2022-12-12", own) == {"2022-11-28", "2022-09-27"}
    # A page footer in the middle of a date.
    own = mt.re.compile(r"(?s)Special Meeting Minutes for the Meetings of (.*?)\n\s*b\.")
    text = "Special Meeting Minutes for the Meetings of January 24, 2025 and January\n    1 of 305\n28, 2025\n b. Accept"
    assert mt.approved_dates(text, "2025-02-11", own) == {"2025-01-24"}
    assert mt.term_regex("Assembly Bill 481").search("per California State Assembly Bill No. 481.")
    assert mt.term_regex("AB 481").search("AB481 report")
    assert not mt.term_regex("7070").search("ID: 7070f27d-dfb8")
    # A clerk's phone number isn't the statute, with a plain hyphen or a soft one.
    assert not mt.term_regex("7070").search("(650) 616-7070 or 616\u00ad7070")
    assert mt.term_regex("7072").search("Sections 7070, 7071 and 7072")
    assert not mt.term_regex("7070").search("7070 of 11211")
    assert mt.term_regex("7070").search("Government Code section 7070(d)")
