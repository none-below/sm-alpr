#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 per-agency records: load and check.

Layout (see assets/ab481/README.md):
  assets/ab481/
    rubric.json                   elements, outcomes, grains, evidence kinds
    schema/agency.schema.json     shape of one agency file
    schema/equipment.schema.json  shape of one equipment type
    agencies/<county>/<key>.json  one file per agency; <county> is the county
                                  name lowercased with hyphens ("san-mateo")
    equipment/<id>.json           one file per manufacturer model

One file per agency and per model, so parallel ingests never edit the same
file. A build step joins them for the page.

JSON Schema checks each file's shape. check() adds what a schema can't see:
every id a record points to exists, and in the right section; values that come
from rubric.json (element ids, outcomes, evidence kinds, agency kinds) are
current; a result's subject matches its element's grain; a not_found result
cites the searches that found nothing; agency keys and registry ids resolve.

  uv run python scripts/ab481_store.py          # check everything, exit 1 on errors
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AB481 = ROOT / "assets" / "ab481"
REGISTRY = ROOT / "assets" / "agency_registry.json"

# Rubric grain -> the agency-file section that holds its subjects. Grain
# "agency" has no subject; "equipment_type" is subject.type (a catalog id).
GRAIN_SECTION = {
    "policy_version": "policy_versions",
    "approval_event": "approval_events",
    "renewal_event": "renewal_events",
    "annual_report": "annual_reports",
    "acquisition_event": "equipment_events",
    "deployment": "deployments",
}
SECTIONS = (
    "sources",
    "meetings",
    "policy_versions",
    "approval_events",
    "renewal_events",
    "annual_reports",
    "equipment_units",
    "equipment_events",
    "deployments",
    "concerns",
    "searches",
)
# Outcomes that claim something about the record need a record to point to.
NEEDS_EVIDENCE = {"met", "partial", "not_met", "indeterminate"}


def county_dir(county: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", county.lower()).strip("-")


def load_json(path: Path):
    return json.loads(path.read_text())


def load_rubric(root: Path = AB481) -> dict:
    return load_json(root / "rubric.json")


def load_equipment(root: Path = AB481) -> dict[str, dict]:
    """Catalog id -> equipment type record."""
    d = root / "equipment"
    return {p.stem: load_json(p) for p in sorted(d.glob("*.json"))} if d.is_dir() else {}


def agency_paths(root: Path = AB481) -> list[Path]:
    d = root / "agencies"
    return sorted(d.glob("*/*.json")) if d.is_dir() else []


def load_agencies(root: Path = AB481) -> dict[str, dict]:
    """Agency key -> record. Keys are file stems, unique statewide."""
    out = {}
    for p in agency_paths(root):
        if p.stem in out:
            raise ValueError(f"agency key {p.stem} used twice ({p})")
        out[p.stem] = load_json(p)
    return out


def registry_ids(path: Path = REGISTRY) -> set[str]:
    return {e["agency_id"] for e in load_json(path)} if path.exists() else set()


class _Checker:
    def __init__(self, where: str):
        self.where = where
        self.errors: list[str] = []

    def err(self, msg: str):
        self.errors.append(f"{self.where}: {msg}")


def check_equipment(rec: dict, path: Path) -> list[str]:
    c = _Checker(str(path))
    if rec.get("id") != path.stem:
        c.err(f"id {rec.get('id')!r} does not match file name")
    return c.errors


def check_agency(
    rec: dict,
    path: Path,
    *,
    rubric: dict,
    catalog: dict,
    agency_keys: set[str],
    registry: set[str] | None = None,
    repo_root: Path = ROOT,
) -> list[str]:
    """Cross-reference checks for one agency file. Assumes the file already
    passed the JSON Schema (shape), so fields are the right types."""
    c = _Checker(str(path))
    ag = rec["agency"]

    # Identity and placement.
    if ag["key"] != path.stem:
        c.err(f"agency.key {ag['key']!r} does not match file name")
    if county_dir(ag["county"]) != path.parent.name:
        c.err(f"county {ag['county']!r} belongs in agencies/{county_dir(ag['county'])}/")
    if ag["kind"] not in rubric["agency_kinds"]:
        c.err(f"agency.kind {ag['kind']!r} is not in rubric agency_kinds")
    if ag["kind"] == "contract_city" and not ag.get("contracting_agency"):
        c.err("a contract_city needs contracting_agency")
    if ag.get("contracting_agency") and ag["contracting_agency"] not in agency_keys:
        c.err(f"contracting_agency {ag['contracting_agency']!r} has no agency file")
    if ag["agency_id"] is None:
        if not ag.get("registry_note"):
            c.err("agency_id is null: say why in registry_note")
    elif registry is not None and ag["agency_id"] not in registry:
        c.err(f"agency_id {ag['agency_id']} is not in agency_registry.json")

    # One id namespace per file, so a bare id is never ambiguous.
    section_of: dict[str, str] = {}
    for sec in SECTIONS:
        for item in rec.get(sec, []):
            if item["id"] in section_of:
                c.err(f"id {item['id']!r} used twice ({section_of[item['id']]}, {sec})")
            section_of[item["id"]] = sec
    sources = {s["id"]: s for s in rec.get("sources", [])}

    def ref(value, want: str, what: str):
        if value is None:
            return
        got = section_of.get(value)
        if got is None:
            c.err(f"{what}: {value!r} not found")
        elif got != want:
            c.err(f"{what}: {value!r} is in {got}, expected {want}")

    def refs(values, want, what):
        for v in values or []:
            ref(v, want, what)

    def cites(items, what):
        for ct in items or []:
            ref(ct["source"], "sources", what)

    def listings(items, what):
        for ln in items or []:
            if ln["type"] is not None and ln["type"] not in catalog:
                c.err(f"{what}: type {ln['type']!r} is not in the equipment catalog")
            ref(ln.get("source"), "sources", what)

    def agency_ref(value, what):
        if value is not None and value not in agency_keys:
            c.err(f"{what}: agency {value!r} has no agency file")

    cites(ag.get("contract"), "agency.contract")

    evidence_kinds = rubric["evidence_kinds"]
    for s in rec.get("sources", []):
        w = f"source {s['id']}"
        if s["kind"] not in evidence_kinds:
            c.err(f"{w}: kind {s['kind']!r} is not in rubric evidence_kinds")
        ref(s.get("meeting"), "meetings", w)
        agency_ref(s.get("published_by"), w)
        agency_ref((s.get("pra") or {}).get("agency"), w)
        if s.get("dataset") and not (repo_root / s["dataset"]).exists():
            c.err(f"{w}: dataset {s['dataset']!r} does not exist")

    for m in rec.get("meetings", []):
        w = f"meeting {m['id']}"
        refs(m.get("sources"), "sources", w)
        cites(m.get("notice"), w)
        for it in m.get("items", []):
            refs(it.get("sources"), "sources", f"{w} item {it['item']}")

    for p in rec.get("policy_versions", []):
        w = f"policy_version {p['id']}"
        refs(p["sources"], "sources", w)
        ref(p.get("approved_by"), "approval_events", w)
        ref(p.get("supersedes"), "policy_versions", w)
        listings(p.get("equipment_listed"), w)

    for a in rec.get("approval_events", []):
        w = f"approval_event {a['id']}"
        ref(a.get("policy_version"), "policy_versions", w)
        for h in a["hearings"]:
            ref(h["meeting"], "meetings", w)
        listings(a.get("equipment_approved"), w)
        refs(a.get("sources"), "sources", w)

    for r in rec.get("renewal_events", []):
        w = f"renewal_event {r['id']}"
        ref(r["meeting"], "meetings", w)
        ref(r.get("annual_report"), "annual_reports", w)
        listings(r.get("types_named"), w)
        refs(r.get("sources"), "sources", w)

    years = set()
    for r in rec.get("annual_reports", []):
        w = f"annual_report {r['id']}"
        if r["year"] in years:
            c.err(f"{w}: a second report for {r['year']} (record amendments in notes or sources)")
        years.add(r["year"])
        refs(r["sources"], "sources", w)
        ref((r.get("submitted") or {}).get("meeting"), "meetings", w)
        ref(r.get("community_meeting"), "meetings", w)
        listings(r.get("equipment_reported"), w)
        cites([x for x in (r.get("complaints"), r.get("audits_violations")) if x], w)

    for u in rec.get("equipment_units", []):
        w = f"equipment_unit {u['id']}"
        if u["type"] is not None and u["type"] not in catalog:
            c.err(f"{w}: type {u['type']!r} is not in the equipment catalog")
        if u["type"] is None and not u.get("as_written"):
            c.err(f"{w}: an unmatched unit needs as_written")
        ref(u.get("acquired"), "equipment_events", w)
        ref(u.get("disposed"), "equipment_events", w)
        cites(u["sources"], w)

    for e in rec.get("equipment_events", []):
        w = f"equipment_event {e['id']}"
        listings(e.get("equipment"), w)
        ref(e.get("meeting"), "meetings", w)
        cites(e["sources"], w)

    for d in rec.get("deployments", []):
        w = f"deployment {d['id']}"
        agency_ref(d.get("by_agency"), w)
        refs(d.get("units"), "equipment_units", w)
        listings(d.get("equipment"), w)
        cites(d["sources"], w)

    for k in rec.get("concerns", []):
        w = f"concern {k['id']}"
        ref(k["receipt"], "sources", w)
        if k["receipt"] in sources and sources[k["receipt"]]["kind"] != "submission_receipt":
            c.err(f"{w}: receipt {k['receipt']!r} is not a submission_receipt source")
        ref((k.get("response") or {}).get("source"), "sources", w)
        listings(k.get("about"), w)

    elements = {e["id"]: e for e in rubric["elements"]}
    for s in rec.get("searches", []):
        w = f"search {s['id']}"
        for el in s.get("elements", []):
            if el not in elements:
                c.err(f"{w}: element {el!r} is not in the rubric")
        for pl in s["places"]:
            ref(pl.get("capture"), "sources", w)
        refs(s.get("found"), "sources", w)

    outcomes = set(rubric["outcomes"]) - {"not_assessed"}
    seen = set()
    for r in rec.get("results", []):
        el = elements.get(r["element"])
        subj = r.get("subject") or {}
        w = f"result {r['element']} {json.dumps(subj, sort_keys=True) if subj else ''}".rstrip()
        if el is None:
            c.err(f"{w}: element is not in the rubric")
            continue
        if r["outcome"] not in outcomes:
            c.err(f"{w}: outcome {r['outcome']!r} is not allowed (leave not_assessed out)")
        key = (r["element"], subj.get("id"), subj.get("type"))
        if key in seen:
            c.err(f"{w}: a second result for the same element and subject")
        seen.add(key)

        grain = el["grain"]
        if grain == "agency":
            if subj:
                c.err(f"{w}: grain agency takes no subject")
        elif grain == "equipment_type":
            if not subj.get("type") or subj.get("id"):
                c.err(f"{w}: grain equipment_type needs subject.type only")
        else:
            if not subj.get("id"):
                c.err(f"{w}: grain {grain} needs subject.id")
            else:
                ref(subj["id"], GRAIN_SECTION[grain], w)
            if subj.get("type") and not el.get("per_type"):
                c.err(f"{w}: element is not per_type; drop subject.type")
        if subj.get("type") and subj["type"] not in catalog:
            c.err(f"{w}: type {subj['type']!r} is not in the equipment catalog")

        cites(r.get("evidence"), w)
        refs(r.get("searches"), "searches", w)
        if r["outcome"] == "not_found" and not r.get("searches"):
            c.err(f"{w}: not_found must cite the searches that found nothing")
        if r["outcome"] in NEEDS_EVIDENCE and not (r.get("evidence") or r.get("searches")):
            c.err(f"{w}: {r['outcome']} must cite evidence")

    return c.errors


def _schema_errors(validator, rec, path) -> list[str]:
    return [
        f"{path}: {'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}"
        for e in sorted(validator.iter_errors(rec), key=lambda e: list(map(str, e.absolute_path)))
    ]


def check_all(root: Path = AB481, registry_path: Path = REGISTRY, repo_root: Path = ROOT) -> list[str]:
    """Every error in the store: schema shape first, then cross-references."""
    import jsonschema  # dev dependency; only the checks need it

    rubric = load_rubric(root)
    errors = []
    validators = {
        name: jsonschema.Draft202012Validator(load_json(root / "schema" / f"{name}.schema.json"))
        for name in ("agency", "equipment")
    }

    catalog = {}
    for p in sorted((root / "equipment").glob("*.json")) if (root / "equipment").is_dir() else []:
        rec = load_json(p)
        errs = _schema_errors(validators["equipment"], rec, p)
        errors += errs or check_equipment(rec, p)
        catalog[p.stem] = rec

    paths = agency_paths(root)
    stems = [p.stem for p in paths]
    for k in {s for s in stems if stems.count(s) > 1}:
        errors.append(f"agency key {k!r} is used by more than one file")
    keys = set(stems)
    registry = registry_ids(registry_path) if registry_path.exists() else None
    for p in paths:
        rec = load_json(p)
        errs = _schema_errors(validators["agency"], rec, p)
        if errs:
            errors += errs
            continue
        errors += check_agency(
            rec, p, rubric=rubric, catalog=catalog, agency_keys=keys, registry=registry, repo_root=repo_root
        )
    return errors


def main() -> int:
    errors = check_all()
    for e in errors:
        print(e, file=sys.stderr)
    n_ag, n_eq = len(agency_paths()), len(load_equipment())
    print(f"{n_ag} agency files, {n_eq} equipment types, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
