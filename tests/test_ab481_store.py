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
CITY = "agencies/example/example-city-pd.json"


@pytest.fixture
def tree(tmp_path):
    """A store root: the real rubric and schemas, the fixture's records."""
    shutil.copy(store.AB481 / "rubric.json", tmp_path / "rubric.json")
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
     "does not match file name"),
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
     "'nowhere-pd' has no agency file"),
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
    (tree / "agencies/example/example-county-so.json").unlink()
    errors = run(tree)
    assert any("contracting_agency 'example-county-so' has no agency file" in e for e in errors), errors


def test_equipment_id_matches_file(tree):
    edit(tree, "equipment/acme-nest.json", lambda r: r.update(id="acme-nest-2"))
    assert any("does not match file name" in e for e in run(tree))


def test_registry_id_must_exist(tree):
    reg = tree / "registry.json"
    reg.write_text(json.dumps([{"agency_id": "00000000-0000-0000-0000-000000000001"}]))
    edit(tree, CITY, lambda r: r["agency"].update(agency_id="00000000-0000-0000-0000-000000000002"))
    errors = store.check_all(tree, registry_path=reg)
    assert any("is not in agency_registry.json" in e for e in errors), errors
