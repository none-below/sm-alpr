#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 per-agency store (scripts/ab481_store.py).

The fixture under tests/fixtures/ab481/ is a fictional city, county sheriff and
contract town with fictional drone models. It uses every section of the agency
schema, so it doubles as the README's worked example. Each break test changes
one thing and expects the checker to name it.
"""

import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_store as store  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "ab481"
CITY = "agencies/example/example-city-pd/2026-12-01_record.json"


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


def result(rec, element, **subject):
    for r in rec["results"]:
        if r["element"] == element and (r.get("subject") or {}) == subject:
            return r
    raise KeyError(element)


def search(rec, sid):
    return next(s for s in rec["searches"] if s["id"] == sid)


def source(rec, sid):
    return next(s for s in rec["sources"] if s["id"] == sid)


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


BREAKS = [
    # (what, edit to the city's record, text the error must contain)
    ("not_found without searches",
     lambda r: result(r, "complaint_channel_published").pop("searches"),
     "not_found must cite the searches"),
    ("met without evidence",
     lambda r: result(r, "policy_posted").pop("evidence"),
     "met must cite evidence"),
    ("not_assessed stored",
     lambda r: result(r, "policy_posted").update(outcome="not_assessed"),
     "leave not_assessed out"),
    ("dangling source",
     lambda r: r["policy_versions"][0]["sources"].append("no-such-doc"),
     "'no-such-doc' not found"),
    ("id in the wrong section",
     lambda r: r["annual_reports"][0]["submitted"].update(meeting="report-2024"),
     "is in sources, expected meetings"),
    ("subject outside its grain",
     lambda r: result(r, "renewal_vote", id="renew-2025")["subject"].update(id="approve-2022"),
     "is in approval_events, expected renewal_events"),
    ("agency-grain result with a subject",
     lambda r: result(r, "policy_posted").update(subject={"id": "p706-2022-adopted"}),
     "grain agency takes no subject"),
    ("type subject on a non-per-type element",
     lambda r: result(r, "renewal_vote", id="renew-2025")["subject"].update(type="acme-hawk-2"),
     "not per_type"),
    ("type not in the catalog",
     lambda r: r["equipment_units"][0].update(type="acme-falcon"),
     "'acme-falcon' is not in the equipment catalog"),
    ("could_be not in the catalog",
     lambda r: r["equipment_counts"][0]["equipment"][1].update(could_be=["acme-falcon"]),
     "could_be 'acme-falcon' is not in the equipment catalog"),
    ("could_be on a matched line",
     lambda r: r["equipment_counts"][0]["equipment"][0].update(could_be=["acme-nest"]),
     "has both type and could_be"),
    ("a count with neither total nor list",
     lambda r: [r["equipment_counts"][0].pop(k) for k in ("total", "equipment")],
     "give the record's total"),
    ("unknown element",
     lambda r: r["results"].append({"element": "made_up", "outcome": "met", "checked": "2026-12-01"}),
     "element is not in the rubric"),
    ("same result twice",
     lambda r: r["results"].append(copy.deepcopy(result(r, "policy_posted"))),
     "a second result for the same element"),
    ("id reused across sections",
     lambda r: r["meetings"][0].update(id="report-2024"),
     "used twice"),
    ("unknown evidence kind",
     lambda r: r["sources"][0].update(kind="rumor"),
     "not in rubric evidence_kinds"),
    ("receipt that is not a receipt",
     lambda r: r["concerns"][0].update(receipt="report-2024"),
     "is not a submission_receipt source"),
    ("key differs from file name",
     lambda r: r["agency"].update(key="other-city-pd"),
     "does not match folder name"),
    ("wrong county folder",
     lambda r: r["agency"].update(county="San Mateo"),
     "belongs in agencies/san-mateo/"),
    ("null agency_id without a note",
     lambda r: r["agency"].pop("registry_note"),
     "registry_note"),
    ("two reports for one year",
     lambda r: r["annual_reports"].append(dict(r["annual_reports"][0], id="report-cy2024-b")),
     "a second report for 2024"),
    ("other agency without a file",
     lambda r: r["deployments"][0].update(by_agency="nowhere-pd"),
     "'nowhere-pd' has no agency folder"),
    # Negatives: how a search earns not_found, and absence proving not_met.
    ("search of an unknown kind",
     lambda r: search(r, "search-complaint-route").update(kind="hunch"),
     "kind 'hunch' is not in negatives.json kinds"),
    ("search element outside its kind",
     lambda r: search(r, "search-complaint-route")["elements"].append("renewal_vote"),
     "not one of kind 'complaint_channel'"),
    ("period search without a year",
     lambda r: search(r, "search-renewal-2023").pop("year"),
     "give the year sought"),
    ("not_found on a search missing a required place",
     lambda r: search(r, "search-complaint-route")["places"].pop(),
     "no answer from agency_site_search"),
    ("not_found on an uncaptured page that showed nothing",
     lambda r: search(r, "search-complaint-route")["places"][0].pop("capture"),
     "no answer from agency_site"),
    ("not_found on a search missing a term",
     lambda r: search(r, "search-complaint-route")["terms"].remove("complaint"),
     "terms not run: complaint"),
    ("not_found on a short window",
     lambda r: search(r, "search-report-2023")["window"].update(to="2025-06"),
     "window ends before"),
    ("not_found on a search for another year",
     lambda r: result(r, "report_posted", year=2023)["subject"].update(year=2022),
     "not_found needs a search of this element"),
    ("not_met by absence with a gap in the meeting list",
     lambda r: search(r, "search-renewal-2023")["places"][0]["coverage"].update(missing=["2024-03-04"]),
     "needs a search whose kind lets absence prove it"),
    ("not_met by absence with an unchecked meeting list",
     lambda r: search(r, "search-renewal-2023")["places"][0]["coverage"].pop("checked_against"),
     "needs a search whose kind lets absence prove it"),
    ("missing report as not_met with the meeting list unchecked for gaps",
     lambda r: search(r, "search-report-2023")["places"][2]["coverage"].pop("checked_against"),
     "needs a search whose kind lets absence prove it"),
    ("missing report as not_met with meetings left unsearched",
     lambda r: search(r, "search-report-2023")["places"][2]["coverage"].update(searched=90),
     "needs a search whose kind lets absence prove it"),
    ("not_met by absence for an element absence can't prove",
     lambda r: r["results"].append({"element": "report_posted", "subject": {"year": 2023}, "outcome": "not_met",
                                    "searches": ["search-report-2023"], "checked": "2026-12-01"}),
     "needs a search whose kind lets absence prove it"),
    ("pra place disagreeing with the answer",
     lambda r: source(r, "pra-26-101-answer").update(pra={"request": "26-101", "response": "pending"}),
     "the answer is pending"),
    ("answer_form on an answer with records",
     lambda r: source(r, "pra-26-101-answer")["pra"].update(response="records"),
     "answer_form applies only to response no_records"),
    ("pra place without the answer",
     lambda r: search(r, "search-report-2023")["places"][-1].pop("capture"),
     "a pra place needs capture"),
    ("year subject for a report on file",
     lambda r: result(r, "report_posted", year=2023)["subject"].update(year=2024),
     "a report for 2024 is on file"),
    ("year subject with met",
     lambda r: result(r, "report_posted", year=2023).update(outcome="met", evidence=[{"source": "report-2024"}]),
     "only not_found or not_met"),
    ("year subject on another grain",
     lambda r: result(r, "complaint_channel_published").update(subject={"year": 2023}),
     "subject.year is only for grains"),
    ("year and id together",
     lambda r: result(r, "report_posted", year=2023)["subject"].update(id="report-cy2024"),
     "not both"),
    ("coverage list that is not a source",
     lambda r: search(r, "search-renewal-2023")["places"][0]["coverage"].update(listed_from="cc-2022-04-04"),
     "is in meetings, expected sources"),
    # Shape errors come from the JSON Schema.
    ("bad date", lambda r: r["meetings"][0].update(date="4/4/2022"), "meetings/0/date"),
    ("unknown field", lambda r: r["agency"].update(slug="x"), "Additional properties"),
    ("boolean instead of reference",
     lambda r: r["policy_versions"][1].update(sources=True),
     "policy_versions/1/sources"),
]


@pytest.mark.parametrize("what,fn,expect", BREAKS, ids=[b[0] for b in BREAKS])
def test_break_is_caught(tree, what, fn, expect):
    edit(tree, CITY, fn)
    errors = run(tree)
    assert any(expect in e for e in errors), errors


def test_contract_city_needs_its_agency(tree):
    shutil.rmtree(tree / "agencies/example/example-county-so")
    errors = run(tree)
    assert any("contracting_agency 'example-county-so' has no agency folder" in e for e in errors), errors


def test_equipment_id_matches_file(tree):
    edit(tree, "equipment/acme-nest.json", lambda r: r.update(id="acme-nest-2"))
    assert any("does not match file name" in e for e in run(tree))


LAYER = {"schema": "ab481-layer/1", "about": "test"}


def test_later_layer_replaces_whole_entries():
    """The fixture's second layer restates one unit; the rest of the record is untouched."""
    base = json.loads((FIXTURE / CITY).read_text())
    rec = store.load_agency((FIXTURE / CITY).parent)
    units = {u["id"]: u for u in rec["equipment_units"]}
    assert units["unit-hawk-t"]["serial"] == "AH2T-0007"
    assert units["unit-hawk-a"] == base["equipment_units"][0]
    assert [u["id"] for u in rec["equipment_units"]] == [u["id"] for u in base["equipment_units"]]
    assert rec["results"] == base["results"]
    assert rec["schema"] == "ab481-agency/1" and "about" not in rec


def test_layers_merge_in_stamp_order():
    def note(x):
        return {**LAYER, "notes": x}

    layers = [("2026-12-02T1830Z_b.json", note("third")), ("2026-12-01_z.json", note("first")),
              ("2026-12-02_c.json", note("second"))]
    assert store.merge_layers(layers) == ({"schema": "ab481-agency/1", "notes": "third"}, [])
    # An entry is replaced whole: a field the later layer leaves out is gone.
    old = {**LAYER, "results": [{"element": "e", "subject": {"id": "x"}, "outcome": "met", "notes": "old"},
                                {"element": "e", "subject": {"id": "y"}, "outcome": "met"}]}
    new = {**LAYER, "results": [{"element": "e", "subject": {"id": "x"}, "outcome": "not_met"}]}
    rec, errors = store.merge_layers([("2026-12-01_a.json", old), ("2026-12-02_a.json", new)])
    assert errors == []
    assert rec["results"] == [{"element": "e", "subject": {"id": "x"}, "outcome": "not_met"}, old["results"][1]]


def test_layer_removes_an_entry():
    a = {**LAYER, "deployments": [{"id": "d1"}, {"id": "d2"}], "results": [{"element": "e", "outcome": "met"}]}
    b = {**LAYER, "remove": [{"section": "deployments", "id": "d1", "why": "counted twice"},
                             {"section": "results", "element": "e", "why": "wrong element"}]}
    rec, errors = store.merge_layers([("2026-12-01_a.json", a), ("2026-12-02_b.json", b)])
    assert errors == [] and rec["deployments"] == [{"id": "d2"}] and rec["results"] == []
    _, errors = store.merge_layers([("2026-12-01_a.json", LAYER), ("2026-12-02_b.json", b)])
    assert any("no deployments entry d1" in e for e in errors), errors


def test_same_stamp_layers_may_not_set_one_entry(tree):
    """Nothing would say which of the two lands on top."""
    folder = (tree / CITY).parent
    rec = json.loads((tree / CITY).read_text())
    clash = {**LAYER, "deployments": rec["deployments"]}
    (folder / "2026-12-01_again.json").write_text(json.dumps(clash))
    assert any("same stamp" in e for e in run(tree)), run(tree)
    (folder / "2026-12-01_again.json").rename(folder / "2026-12-01T2330Z_again.json")
    assert run(tree) == []


def test_layer_file_rules(tree):
    folder = (tree / CITY).parent
    p = folder / "notes.json"
    p.write_text(json.dumps({**LAYER, "notes": "x"}))
    assert any("name must be YYYY-MM-DD_topic.json" in e for e in run(tree))
    p.rename(folder / "2026-12-20_notes.json")
    assert run(tree) == []
    edit(tree, (folder / "2026-12-20_notes.json").relative_to(tree), lambda r: r.pop("about"))
    assert any("'about' is a required property" in e for e in run(tree))
    (folder / "2026-12-20_notes.json").rename(folder.parent / "example-city-pd.json")
    assert any("agency files go in a folder" in e for e in run(tree))


def test_layer_schema_follows_agency_schema():
    """A layer can hold every section of the record, by reference to the one definition."""
    schemas = {n: json.loads((store.AB481 / "schema" / f"{n}.schema.json").read_text()) for n in ("agency", "layer")}
    extra = {"schema", "about", "remove"}
    assert set(schemas["layer"]["properties"]) - extra == set(schemas["agency"]["properties"]) - {"schema"}
    for k in set(schemas["layer"]["properties"]) - extra:
        assert schemas["layer"]["properties"][k] == {"$ref": f"agency.schema.json#/properties/{k}"}
    arrays = {k for k, v in schemas["agency"]["properties"].items() if v.get("type") == "array"}
    assert set(schemas["layer"]["properties"]["remove"]["items"]["properties"]["section"]["enum"]) == arrays


def test_registry_id_must_exist(tree):
    reg = tree / "registry.json"
    reg.write_text(json.dumps([{"agency_id": "00000000-0000-0000-0000-000000000001"}]))
    edit(tree, CITY, lambda r: r["agency"].update(agency_id="00000000-0000-0000-0000-000000000002"))
    errors = store.check_all(tree, registry_path=reg)
    assert any("is not in agency_registry.json" in e for e in errors), errors


def test_example_search_grades():
    """The worked example shows each grade: a closed and confirmed report search,
    a closed renewal search, a sweep, and a stopped search kept at low."""
    rec = json.loads((FIXTURE / CITY).read_text())
    g = store.grade_searches(rec, store.load_negatives())
    assert g["search-report-2023"] | {"gaps": []} == {
        "level": "high", "closed": True, "confirmed": True, "proves_absence": True, "caveat": None, "gaps": []}
    assert g["search-renewal-2023"]["proves_absence"] and not g["search-renewal-2023"]["confirmed"]
    assert g["search-complaint-route"]["level"] == "medium"
    assert g["search-renewal-2024"]["level"] == "low"
    assert any("no answer from" in x for x in g["search-renewal-2024"]["gaps"])


def test_confirmation_alone_does_not_close():
    """A no-records determination raises the grade but closes no meeting record,
    so a kind needing a closed set still can't prove absence on it."""
    rec = json.loads((FIXTURE / CITY).read_text())
    s = search(rec, "search-report-2023")
    s["places"][2].pop("coverage")
    g = store.grade_searches(rec, store.load_negatives())["search-report-2023"]
    assert (g["level"], g["closed"], g["confirmed"], g["proves_absence"]) == ("high", False, True, False)


def test_closed_set_alone_proves_missing_report_with_caveat():
    """Decision annual_report_absence: a closed agenda and minutes search proves a
    report missing without a records request, and the page shows the caveat."""
    rec = json.loads((FIXTURE / CITY).read_text())
    s = search(rec, "search-report-2023")
    s["places"] = [pl for pl in s["places"] if pl["where"] != "pra"]
    g = store.grade_searches(rec, store.load_negatives())["search-report-2023"]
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
    assert mt.term_regex("Assembly Bill 481").search("per California State Assembly Bill No. 481.")
    assert mt.term_regex("AB 481").search("AB481 report")
    assert not mt.term_regex("7070").search("ID: 7070f27d-dfb8")
    assert not mt.term_regex("7070").search("7070 of 11211")
    assert mt.term_regex("7070").search("Government Code section 7070(d)")
