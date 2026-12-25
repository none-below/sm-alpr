#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 per-agency records: load and check.

Layout (see assets/ab481/README.md):
  assets/ab481/
    rubric.json                   elements, outcomes, grains, evidence kinds
    schema/layer.schema.json      shape of one layer file
    schema/agency.schema.json     shape of an agency's merged record
    schema/equipment.schema.json  shape of one equipment type
    agencies/<county>/<key>/<stamp>_<topic>.json
                                  one agency, as dated layers; <county> is the
                                  county name lowercased with hyphens
    equipment/<id>.json           one file per manufacturer model

An agency's record is its layers laid over each other in stamp order
(merge_layers). Entries match by id, results by element and subject, and a
later layer's entry replaces the earlier one whole. So an update is a new small
file, and parallel ingests never edit the same one.

JSON Schema checks each layer's shape and the merged record's. check_agency()
adds what a schema can't see, on the merged record:
every id a record points to exists, and in the right section; values that come
from rubric.json (element ids, outcomes, evidence kinds, agency kinds) are
current; a result's subject matches its element's grain; agency keys and
registry ids resolve.

Searches are graded against negatives.json (assess_search): low, medium (the
sweep) or high (sweep plus a closed meeting record or a no-records
determination). A not_found result needs a sweep-level search; a not_met that
rests only on searches needs one whose kind lets absence prove it. The grade
is computed here and by the page, never stored.

  uv run python scripts/ab481_store.py                      # check everything, exit 1 on errors
  uv run python scripts/ab481_store.py --show san-mateo-pd  # print one merged record
"""

import argparse
import json
import re
import sys
from datetime import date, timedelta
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
    "equipment_counts",
    "equipment_events",
    "deployments",
    "concerns",
    "searches",
)
# Outcomes that claim something about the record need a record to point to.
NEEDS_EVIDENCE = {"met", "partial", "not_met", "indeterminate"}
# Grains whose record can be missing: a result names the year instead of an id.
YEAR_GRAINS = {"annual_report", "renewal_event"}


# YYYY-MM-DD_topic.json, or YYYY-MM-DDTHHMMZ_topic.json (UTC) when a second layer
# of the same day has to land on top of the first.
LAYER_NAME = re.compile(r"(\d{4}-\d{2}-\d{2})(?:T(\d{4})Z)?_([a-z0-9][a-z0-9-]*)\.json")


def county_dir(county: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", county.lower()).strip("-")


def load_json(path: Path):
    return json.loads(path.read_text())


def load_rubric(root: Path = AB481) -> dict:
    return load_json(root / "rubric.json")


def load_negatives(root: Path = AB481) -> dict | None:
    """negatives.json: how searches are graded. None if the store has none."""
    p = root / "negatives.json"
    return load_json(p) if p.exists() else None


def load_equipment(root: Path = AB481) -> dict[str, dict]:
    """Catalog id -> equipment type record."""
    d = root / "equipment"
    return {p.stem: load_json(p) for p in sorted(d.glob("*.json"))} if d.is_dir() else {}


def agency_paths(root: Path = AB481) -> list[Path]:
    """Each agency's folder of layers."""
    d = root / "agencies"
    return sorted(p for p in d.glob("*/*") if p.is_dir()) if d.is_dir() else []


def layer_stamp(name: str) -> str | None:
    """Sort key from a layer's file name; a bare date is the start of that day."""
    m = LAYER_NAME.fullmatch(name)
    return f"{m[1]}T{m[2] or '0000'}Z" if m else None


def entry_key(section: str, item: dict) -> tuple:
    """What makes two entries the same entry, so the later one replaces the earlier."""
    if section == "results":
        subj = item.get("subject") or {}
        return item["element"], subj.get("id"), subj.get("year"), subj.get("type")
    return (item["by"],) if section == "comparison" else (item["id"],)


def merge_layers(layers: list[tuple[str, dict]]) -> tuple[dict, list[str]]:
    """Lay (file name, layer) pairs over each other in stamp order.

    Returns the merged record and any problems: a bad file name, one entry set by
    two layers with the same stamp (their order would be arbitrary), an entry
    listed twice in one layer, or a removal of something that isn't there.
    """
    errors = [f"{n}: name must be YYYY-MM-DD_topic.json or YYYY-MM-DDTHHMMZ_topic.json"
              for n, _ in layers if layer_stamp(n) is None]
    single: dict[str, object] = {}
    sections: dict[str, dict[tuple, dict]] = {}
    set_by: dict[tuple, tuple[str, str]] = {}  # (section, *key) -> (stamp, file) that last set it

    def claim(slot: tuple, stamp: str, name: str):
        prev = set_by.get(slot)
        label = " ".join(str(x) for x in slot if x is not None)
        if prev and prev[1] == name:
            # results: check_agency's wording, so one message covers both cases
            errors.append(f"{name}: {label}: " + ("a second result for the same element and subject"
                          if slot[0] == "results" else "used twice"))
        elif prev and prev[0] == stamp:
            errors.append(f"{name}: {label} is also set by {prev[1]}, which has the same stamp")
        set_by[slot] = (stamp, name)

    for name, layer in sorted(((n, x) for n, x in layers if layer_stamp(n)), key=lambda t: (layer_stamp(t[0]), t[0])):
        stamp = layer_stamp(name)
        for field, value in layer.items():
            if field in ("schema", "about", "remove"):
                continue
            if not isinstance(value, list):
                claim((field,), stamp, name)
                single[field] = value
                continue
            entries = sections.setdefault(field, {})
            for item in value:
                key = entry_key(field, item)
                claim((field, *key), stamp, name)
                entries[key] = item
        for gone in layer.get("remove", []):
            key = entry_key(gone["section"], gone)
            if sections.get(gone["section"], {}).pop(key, None) is None:
                errors.append(f"{name}: remove: no {gone['section']} entry {' '.join(str(k) for k in key if k)}")
            else:
                claim((gone["section"], *key), stamp, name)

    rec = {"schema": "ab481-agency/1", **({"agency": single.pop("agency")} if "agency" in single else {})}
    rec.update({sec: list(items.values()) for sec, items in sections.items()})
    rec.update(single)
    return rec, errors


def load_layers(folder: Path) -> list[tuple[str, dict]]:
    return [(p.name, load_json(p)) for p in sorted(folder.glob("*.json"))]


def load_agency(folder: Path) -> dict:
    """One agency's merged record."""
    rec, errors = merge_layers(load_layers(folder))
    if errors:
        raise ValueError(f"{folder}: " + "; ".join(errors))
    return rec


def load_agencies(root: Path = AB481) -> dict[str, dict]:
    """Agency key -> merged record. Keys are folder names, unique statewide."""
    out = {}
    for p in agency_paths(root):
        if p.name in out:
            raise ValueError(f"agency key {p.name} used twice ({p})")
        out[p.name] = load_agency(p)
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
    negatives: dict | None = None,
) -> list[str]:
    """Cross-reference checks for one agency's merged record; path is its folder.
    Assumes the record already passed the JSON Schema (shape), so fields are the
    right types."""
    c = _Checker(str(path))
    ag = rec["agency"]

    # Identity and placement.
    if ag["key"] != path.name:
        c.err(f"agency.key {ag['key']!r} does not match folder name")
    if county_dir(ag["county"]) != path.parent.name:
        c.err(f"county {ag['county']!r} belongs in agencies/{county_dir(ag['county'])}/")
    if ag["kind"] not in rubric["agency_kinds"]:
        c.err(f"agency.kind {ag['kind']!r} is not in rubric agency_kinds")
    if ag["kind"] == "contract_city" and not ag.get("contracting_agency"):
        c.err("a contract_city needs contracting_agency")
    if ag.get("contracting_agency") and ag["contracting_agency"] not in agency_keys:
        c.err(f"contracting_agency {ag['contracting_agency']!r} has no agency folder")
    if ag["agency_id"] is None:
        if not ag.get("registry_note"):
            c.err("agency_id is null: say why in registry_note")
    elif registry is not None and ag["agency_id"] not in registry:
        c.err(f"agency_id {ag['agency_id']} is not in agency_registry.json")

    # One id namespace per agency, so a bare id is never ambiguous.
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
            for t in ln.get("could_be", []):
                if t not in catalog:
                    c.err(f"{what}: could_be {t!r} is not in the equipment catalog")
            if ln.get("could_be") and ln["type"] is not None:
                c.err(f"{what}: {ln['as_written']!r} has both type and could_be; could_be is for unmatched lines")
            ref(ln.get("source"), "sources", what)

    def agency_ref(value, what):
        if value is not None and value not in agency_keys:
            c.err(f"{what}: agency {value!r} has no agency folder")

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

    for q in rec.get("equipment_counts", []):
        w = f"equipment_count {q['id']}"
        if "total" not in q and not q.get("equipment"):
            c.err(f"{w}: give the record's total, its equipment list, or both")
        listings(q.get("equipment"), w)
        cites(q["sources"], w)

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
    kinds = negatives["kinds"] if negatives else {}
    for s in rec.get("searches", []):
        w = f"search {s['id']}"
        kind = kinds.get(s["kind"])
        if negatives and kind is None:
            c.err(f"{w}: kind {s['kind']!r} is not in negatives.json kinds")
        for el in s.get("elements", []):
            if el not in elements:
                c.err(f"{w}: element {el!r} is not in the rubric")
            elif kind and el not in kind["elements"]:
                c.err(f"{w}: element {el!r} is not one of kind {s['kind']!r}'s elements")
        if kind and kind["window"] == "period" and "year" not in s:
            c.err(f"{w}: kind {s['kind']!r} has a period window; give the year sought")
        for pl in s["places"]:
            ref(pl.get("capture"), "sources", w)
            cov = pl.get("coverage")
            if cov:
                ref(cov["listed_from"], "sources", w)
                if cov["searched"] > cov["meetings"]:
                    c.err(f"{w}: coverage searched {cov['searched']} of {cov['meetings']} meetings")
            if pl["where"] == "pra" and negatives:
                src = sources.get(pl.get("capture"))
                if not (src and src.get("pra")):
                    c.err(f"{w}: a pra place needs capture: the source holding the answer (with pra)")
                else:
                    want = negatives["pra_place_result"][src["pra"].get("response") or "pending"]
                    if pl["result"] != want:
                        c.err(f"{w}: pra place result {pl['result']!r}, but the answer is "
                              f"{src['pra'].get('response') or 'pending'} (result {want!r})")
        refs(s.get("found"), "sources", w)

    for s in rec.get("sources", []):
        pra = s.get("pra") or {}
        if pra.get("answer_form") and pra.get("response") != "no_records":
            c.err(f"source {s['id']}: answer_form applies only to response no_records")

    grades = grade_searches(rec, negatives) if negatives else {}
    searches_by_id = {s["id"]: s for s in rec.get("searches", [])}
    report_years = {r["year"] for r in rec.get("annual_reports", [])}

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
        key = (r["element"], subj.get("id"), subj.get("year"), subj.get("type"))
        if key in seen:
            c.err(f"{w}: a second result for the same element and subject")
        seen.add(key)

        grain = el["grain"]
        year = subj.get("year")
        if year is not None:
            if grain not in YEAR_GRAINS:
                c.err(f"{w}: subject.year is only for grains {', '.join(sorted(YEAR_GRAINS))}")
            elif subj.get("id"):
                c.err(f"{w}: give subject.id or subject.year, not both")
            elif r["outcome"] not in ("not_found", "not_met"):
                c.err(f"{w}: subject.year stands for a missing record; only not_found or not_met")
            elif grain == "annual_report" and year in report_years:
                c.err(f"{w}: a report for {year} is on file; use its id")
        if grain == "agency":
            if subj:
                c.err(f"{w}: grain agency takes no subject")
        elif grain == "equipment_type":
            if not subj.get("type") or subj.get("id") or year is not None:
                c.err(f"{w}: grain equipment_type needs subject.type only")
        else:
            if subj.get("id"):
                ref(subj["id"], GRAIN_SECTION[grain], w)
            elif year is None:
                c.err(f"{w}: grain {grain} needs subject.id")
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
        if not negatives:
            continue

        # Searches that bear on this result: right element, right year.
        cited = [
            (sid, searches_by_id[sid], grades[sid])
            for sid in r.get("searches") or []
            if sid in searches_by_id
            and r["element"] in kinds.get(searches_by_id[sid]["kind"], {}).get("elements", [])
            and (year is None or searches_by_id[sid].get("year") in (None, year))
        ]
        if r["outcome"] == "not_found" and r.get("searches"):
            if not any(g["level"] in ("medium", "high") for _, _, g in cited):
                why = "; ".join(f"{sid}: {g['level']} ({', '.join(g['gaps']) or 'other kind'})" for sid, _, g in cited)
                c.err(f"{w}: not_found needs a search of this element at the sweep or better "
                      f"(decision not_found_minimum){': ' + why if why else ''}")
        if r["outcome"] == "not_met" and not r.get("evidence") and r.get("searches"):
            ok = any(
                g["proves_absence"] and r["element"] in kinds[s["kind"]].get("absence_elements", [])
                for _, s, g in cited
            )
            if not ok:
                c.err(f"{w}: not_met resting only on searches needs a search whose kind lets absence "
                      f"prove it, with a closed record set (decisions absence_closed_set, annual_report_absence)")

    return c.errors


def _window_lo(d: str) -> str:
    return d + "-01-01"[len(d) - 4:] if len(d) < 10 else d


def _window_hi(d: str) -> str:
    return d + "-12-31"[len(d) - 4:] if len(d) < 10 else d


def assess_search(s: dict, negatives: dict, sources: dict) -> dict:
    """Grade one search against its kind in negatives.json.

    Returns level (low / medium / high), whether it closed the record set,
    whether a records-request answer confirmed absence, whether that is enough
    for its kind to prove absence, the rubric decision whose caveat the page
    shows with that proof (or None), and the gaps that kept it from the sweep.
    """
    kind = negatives["kinds"].get(s["kind"])
    if kind is None:
        return {"level": "low", "closed": False, "confirmed": False, "proves_absence": False,
                "caveat": None, "gaps": [f"unknown kind {s['kind']}"]}
    gaps = []

    # Window.
    win = s.get("window") or {}
    if kind["window"] != "current":
        start = negatives["law_window_start"] if kind["window"] == "since_law" else f"{s.get('year', 9999)}-01-01"
        need_to = (date.fromisoformat(s["date"]) - timedelta(days=negatives["portal_lag_days"])).isoformat()
        if not win.get("from") or _window_lo(win["from"]) > start:
            gaps.append(f"window starts after {start}")
        if not win.get("to") or _window_hi(win["to"]) < need_to:
            gaps.append(f"window ends before {need_to}")

    # Terms.
    run = {t.lower() for t in s.get("terms", [])}
    need = [t for g in kind["terms"] for t in negatives["terms"][g]]
    missing = [t for t in need if t.lower() not in run]
    if missing:
        gaps.append("terms not run: " + ", ".join(missing))

    # Places: a group is covered by one place that returned an answer, with a
    # capture when the page can change and showed nothing.
    def counts(pl):
        if pl["result"] not in ("found", "nothing"):
            return False
        return not (pl["where"] in negatives["capture_required"] and pl["result"] == "nothing" and not pl.get("capture"))

    covered = {pl["where"] for pl in s["places"] if counts(pl)}
    for group in kind["places"]:
        if not covered & set(group):
            gaps.append("no answer from " + " or ".join(group))

    closed = not gaps and any(
        pl["where"] in negatives["meeting_places"]
        and counts(pl)
        and (cov := pl.get("coverage"))
        and cov["meetings"] > 0
        and cov["searched"] == cov["meetings"]
        and not cov.get("missing")
        and cov.get("checked_against")
        for pl in s["places"]
    )
    confirmed = False
    for pl in s["places"]:
        pra = (sources.get(pl.get("capture")) or {}).get("pra") or {}
        if pl["where"] == "pra" and pl["result"] == "nothing" and pra.get("response") == "no_records" \
                and pra.get("answer_form") == "determination":
            confirmed = True

    level = "low" if gaps else ("high" if closed or confirmed else "medium")
    absence = kind.get("absence")
    proves = level == "high" and (
        (absence == "closed" and closed) or (absence == "closed_and_confirmed" and closed and confirmed)
    )
    # A kind whose absence proof stands on a reading the page must disclose (decision
    # annual_report_absence) names it, until a no-records determination confirms it.
    caveat = kind.get("absence_caveat") if proves and not confirmed else None
    return {"level": level, "closed": bool(closed), "confirmed": confirmed, "proves_absence": proves,
            "caveat": caveat, "gaps": gaps}


def grade_searches(rec: dict, negatives: dict) -> dict[str, dict]:
    """Search id -> assess_search() for one merged record. The page uses this too."""
    sources = {s["id"]: s for s in rec.get("sources", [])}
    return {s["id"]: assess_search(s, negatives, sources) for s in rec.get("searches", [])}


def _validators(schema_dir: Path) -> dict:
    import jsonschema  # dev dependency; only the checks need it
    from referencing import Registry, Resource  # installed with jsonschema

    schemas = {n: load_json(schema_dir / f"{n}.schema.json") for n in ("agency", "layer", "equipment")}
    # layer.schema.json points into agency.schema.json by $id.
    reg = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    return {n: jsonschema.Draft202012Validator(s, registry=reg) for n, s in schemas.items()}


def _schema_errors(validator, rec, path) -> list[str]:
    return [
        f"{path}: {'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}"
        for e in sorted(validator.iter_errors(rec), key=lambda e: list(map(str, e.absolute_path)))
    ]


def check_all(root: Path = AB481, registry_path: Path = REGISTRY, repo_root: Path = ROOT) -> list[str]:
    """Every error in the store: each file's shape, then the merge, then cross-references."""
    rubric = load_rubric(root)
    negatives = load_negatives(root)
    errors = []
    validators = _validators(root / "schema")

    catalog = {}
    for p in sorted((root / "equipment").glob("*.json")) if (root / "equipment").is_dir() else []:
        rec = load_json(p)
        errs = _schema_errors(validators["equipment"], rec, p)
        errors += errs or check_equipment(rec, p)
        catalog[p.stem] = rec

    for p in sorted((root / "agencies").glob("*/*.json")):
        errors.append(f"{p}: agency files go in a folder: agencies/<county>/<key>/<stamp>_<topic>.json")
    paths = agency_paths(root)
    names = [p.name for p in paths]
    for k in {n for n in names if names.count(n) > 1}:
        errors.append(f"agency key {k!r} is used by more than one folder")
    keys = set(names)
    registry = registry_ids(registry_path) if registry_path.exists() else None
    for p in paths:
        layers = load_layers(p)
        errs = [e for name, layer in layers for e in _schema_errors(validators["layer"], layer, p / name)]
        if not errs:
            rec, problems = merge_layers(layers)
            errors += [f"{p}/{e}" for e in problems]
            errs = _schema_errors(validators["agency"], rec, p)
        if errs:
            errors += errs
            continue
        errors += check_agency(
            rec, p, rubric=rubric, catalog=catalog, agency_keys=keys, registry=registry, repo_root=repo_root,
            negatives=negatives,
        )
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Check the AB 481 per-agency store.")
    ap.add_argument("--show", metavar="KEY", help="print one agency's merged record instead")
    a = ap.parse_args()
    if a.show:
        folder = next((p for p in agency_paths() if p.name == a.show), None)
        if folder is None:
            print(f"no agency folder {a.show!r}", file=sys.stderr)
            return 1
        print(json.dumps(load_agency(folder), ensure_ascii=False, indent=2))
        return 0
    errors = check_all()
    for e in errors:
        print(e, file=sys.stderr)
    n_ag, n_eq = len(agency_paths()), len(load_equipment())
    print(f"{n_ag} agencies, {n_eq} equipment types, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
