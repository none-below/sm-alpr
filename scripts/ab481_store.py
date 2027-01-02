#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 per-agency records: load and check.

Layout (see assets/ab481/README.md):
  assets/ab481/
    rubric.json                   elements, outcomes, grains, evidence kinds
    schema/                       JSON Schemas for the files below and the record
    equipment/<id>.json           one file per manufacturer model
    agencies/<county>/<key>/      one agency; <county> is lowercase with hyphens
      agency.json                 who the agency is
      documents/<date>-<name>.json  one published document, meeting or search each,
                                  with what it says and what a person read in it
      findings/<subject>.json     what a person puts over or adds to a calculated finding

A document file is named for its document: the date on it, then a short name.
That name is also the id every cite uses, so any claim leads to one file and
that file to the original. assemble() puts an agency's files together into one
record: when several documents describe the same thing (a quote, a staff report
and the minutes for one contract), each adds what it says, and the record keeps
which said what (`sources`, `said_by`). When two disagree on a field, a record of the
thing (a contract, a flight log) beats what the agency says about it, and after that the
later document wins. The order the files were added in makes no difference. The one passed
over is kept in `differ`, and the check prints it. Two days for one event may both be right
("2/14/2025" and "about 2025"), and then the closer one is kept.

Findings that follow from the documents are not stored. ab481_findings.py works
them out on every run.

JSON Schema checks the shape of each file and of the assembled record.
check_agency() adds what a schema can't see:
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
  uv run python scripts/ab481_store.py --show san-mateo-pd  # print one record, findings included
"""

import argparse
import copy
import json
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_findings as fnd  # noqa: E402
import ab481_wording as wording  # noqa: E402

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
NEEDS_EVIDENCE = {"met", "partial", "incorrect", "not_met", "only_planned", "indeterminate"}
# Grains whose record can be missing: a result names the year instead of an id.
YEAR_GRAINS = {"annual_report", "renewal_event"}

# Sections a document's `says` can add to. Meetings, searches and the documents
# themselves are files of their own.
SAYS = tuple(x for x in SECTIONS if x not in ("sources", "meetings", "searches"))
# Lists of equipment lines, and single cites, that name the document they come from.
LINE_LISTS = {"equipment", "equipment_listed", "equipment_reported", "equipment_approved", "types_named", "about"}
CITE_FIELDS = {"complaints", "audits_violations", "response", "bought", "payments", "determination", "asks",
               "first_sent", "quoted", "public_before"}
# Sections that say what there was or what happened to it, so the page shows what each entry rests on.
RESTS_ON = ("equipment_events", "equipment_counts", "deployments")
# Facts each document about a thing adds to, so the page can compare what they say.
ADDED_UP = {"costs", "funds", "seeking", "promises", "vote_records", "posted", "community_meeting_said"}
# Text in place of a number that is one all the same, or a way to say none. It isn't a number in words, such as "several".
NUMBER_OR_NONE = re.compile(r"\W*((\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|no|none|zero|nil|n\W?a|not applicable)\b\W*)*")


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
    """Each agency's folder."""
    d = root / "agencies"
    return sorted(p for p in d.glob("*/*") if p.is_dir()) if d.is_dir() else []


class _Assembly:
    """One agency's record, put together from its files."""

    def __init__(self):
        self.errors: list[str] = []
        self.entries: dict[str, dict[str, dict]] = {}
        self.set_by: dict[tuple, str] = {}  # (section, id, field) -> file
        self.sources: dict[str, dict] = {}  # what each document is, to weigh it against another
        self.differ: list[dict] = []

    def say(self, name: str, sec: str, item: dict, default: str | None):
        """Add what one document says about one entry."""
        where = f"{name}: {sec} {item['id']}"
        src = item.get("source") or default
        if src is None:
            self.errors.append(f"{where}: this file holds no document, or several; name one in source")
            return
        cites = [{"source": src, **c} for c in item.get("cites") or [{}]]
        entry = self.entries.setdefault(sec, {}).setdefault(item["id"], {"id": item["id"]})
        if sec != "concerns":
            entry.setdefault("sources", []).extend(c for c in cites if c not in entry.get("sources", []))
        if sec == "equipment_events" and "date" in item and "date" in entry and any(item.get(k) != entry.get(k) for k in ("date", "date_basis")):
            item = self.one_day(sec, entry, item, src)
        for field, value in copy.deepcopy(item).items():
            if field in ("id", "source", "cites"):
                continue
            slot = (sec, item["id"], field)
            if field in LINE_LISTS:
                for ln in value:
                    ln.setdefault("source", src)
                if field in entry and sec == "equipment_events":
                    self.merge_lines(entry[field], value, slot)
                    continue
            elif field in CITE_FIELDS:
                value.setdefault("source", src)
            elif field == "authorized_uses":
                for passage in value:
                    for c in passage["text"]:
                        c.setdefault("source", src)
            elif field in ADDED_UP:
                for x in value:
                    x.setdefault("source", src)
                entry.setdefault(field, []).extend(value)
                continue
            elif field == "hearings":
                entry.setdefault(field, []).extend(value)
                continue
            elif field == "notes":
                entry[field] = f"{entry[field]} {value}" if field in entry else value
                continue
            elif field not in entry and sec != "concerns":
                entry.setdefault("said_by", {})[field] = fnd.plain(cites[0])
            if field not in entry:
                entry[field] = value
                self.set_by[slot] = name
            elif entry[field] != value:
                held = entry.get("said_by", {}).get(field) or {"source": self.set_by[slot].removesuffix(".json")}
                if self.outranks(sec, src, held["source"]):
                    self.log(sec, item["id"], field, value, src, entry[field], held["source"])
                    entry[field] = value
                    self.set_by[slot] = name
                    if field in entry.get("said_by", {}):
                        entry["said_by"][field] = fnd.plain(cites[0])
                else:
                    self.log(sec, item["id"], field, entry[field], held["source"], value, src)

    def one_day(self, sec: str, entry: dict, item: dict, src: str) -> dict:
        """Two documents give another day for one event. The day and how exact it is are one fact, so one of them replaces
        the other whole: the closer one, if it fits inside the other's time, or else the one that outranks it.
        Returns what is left of the item to add."""
        time, by = lambda x: (fnd.earliest(x), fnd.last_day(x["date"])), entry["said_by"]["date"]["source"]
        closer = lambda a, b: time(b)[0] <= time(a)[0] and time(a)[1] <= time(b)[1] and time(a) != time(b) and "scheduled" not in (a.get("date_basis"), b.get("date_basis"))
        fits, item = [closer(item, entry), closer(entry, item)], dict(item)
        new = fits[0] or not fits[1] and self.outranks(sec, src, by)
        keep, drop = (item, entry) if new else (entry, item)
        if keep["date"] != drop["date"] and not any(fits):
            self.log(sec, entry["id"], "date", keep["date"], src if new else by, drop["date"], by if new else src)
        for k in ("date", "date_basis", *(() if keep.get("date_basis") == "by" else ("not_before",))):
            drop.pop(k, None)
            drop.get("said_by", {}).pop(k, None)
        return item

    def outranks(self, sec: str, new: str, old: str) -> bool:
        """Whether one document's word on a fact replaces another's. A record, such as a contract, beats a
        claim about it, such as a staff report, whichever came first. Between two alike, the later one does."""
        rank = lambda sid: (fnd.basis_of([s["kind"]], sec) == fnd.RECORD, s.get("date", "")) if (s := self.sources.get(sid)) else (False, "")
        return rank(new) > rank(old)

    def log(self, sec: str, eid: str, field: str, kept, by: str, other, other_by: str):
        self.differ.append({"in": sec, "id": eid, "field": field, "kept": {"value": kept, "source": by}, "other": {"value": other, "source": other_by}})

    def merge_lines(self, have: list, new: list, slot: tuple):
        """Two documents list one contract's equipment: a later one fills in what the
        first left out, such as the quantity a staff report doesn't give. A model can be on
        several lines, such as drones with docks and without. Each line goes with one line of
        the other document. If one has more lines for it than the other, their totals are compared."""
        about = lambda ln: (ln["type"] or ln["as_written"], ln.get("owner"))
        total = lambda lines: None if any(not isinstance(ln.get("quantity"), int) for ln in lines) else sum(ln["quantity"] for ln in lines)
        for key in dict.fromkeys(map(about, new)):
            old, add = [ln for ln in have if about(ln) == key], [ln for ln in new if about(ln) == key]
            if not old:
                have += add
            elif len(old) == len(add):
                same = lambda ln: next((o for o in old if o.get("quantity") == ln.get("quantity")), None)
                for ln in sorted(add, key=lambda ln: same(ln) is None):  # the ones that agree first
                    o = same(ln) or old[0]
                    old = [x for x in old if x is not o]
                    self.merge_line(o, ln, slot)
            else:
                was, now, by, src = total(old), total(add), old[0]["source"], add[0]["source"]
                differ = None not in (was, now) and was != now
                better = self.outranks(slot[0], src, by) if differ else (now is not None, len(add)) > (was is not None, len(old))
                if differ:
                    self.log(slot[0], slot[1], f"{key[0]} quantity", *((now, src, was, by) if better else (was, by, now, src)))
                if better:
                    have[:] = [x for ln in have for x in (add if ln is old[0] else [] if about(ln) == key else [ln])]

    def merge_line(self, old: dict, ln: dict, slot: tuple):
        """What a second document's line adds to the one it goes with."""
        for k, v in ln.items():
            if k in ("as_written", "type", "source", "page", "notes"):
                continue
            if k not in old:
                old[k] = v
                old.setdefault("said_by", {})[k] = fnd.cite_of(ln)
            elif old[k] != v:
                by, what = old.get("said_by", {}).get(k, old)["source"], f"{ln['type'] or ln['as_written']} {k}"
                if self.outranks(slot[0], ln["source"], by):
                    self.log(slot[0], slot[1], what, v, ln["source"], old[k], by)
                    old[k] = v
                    old.setdefault("said_by", {})[k] = fnd.cite_of(ln)
                else:
                    self.log(slot[0], slot[1], what, old[k], by, v, ln["source"])


def subject_name(r: dict) -> str:
    """The findings file for what a person puts over or adds to a calculated finding: the id or model it is about."""
    s = r.get("subject") or {}
    return s.get("id") or s.get("type") or (f"missing-{s['year']}" if s.get("year") else "agency")


def assemble(info: dict, documents: list[tuple[str, dict]], findings: list[tuple[str, dict]]) -> tuple[dict, list[str]]:
    """One agency's record from its files, and any problems: a file misnamed for what
    it holds, or two documents that say different things about one field."""
    asm = _Assembly()
    err = asm.errors.append
    sources, meetings, searches, readings = [], [], [], []
    for name, f in sorted(documents, key=lambda t: t[0]):
        head = copy.deepcopy(next(f[k] for k in ("document", "meeting", "search") if k in f))
        day = head.get("date")
        if f"{head['id']}.json" != name:
            err(f"{name}: id {head['id']!r} does not match the file name")
        if not day:
            err(f"{name}: give the document's date (the day it was read, for a page or dashboard)")
        elif not head["id"].startswith(f"{day}-"):
            err(f"{name}: the name must start with its date, {day}")
        own = []
        if "document" in f:
            own = [head]
        elif "search" in f:
            searches.append(head)
        else:
            if head.get("sources") or any(it.get("sources") for it in head.get("items", [])):
                err(f"{name}: a meeting's sources are worked out from its documents; leave them out")
            own = [{**d, "meeting": head["id"]} for d in copy.deepcopy(f.get("documents", []))]
            for d in own:
                if not d["id"].startswith(f"{day}-"):
                    err(f"{name}: document {d['id']!r} must start with the meeting's date, {day}")
            head["sources"] = [d["id"] for d in own]
            meetings.append(head)
        sources += own
        asm.sources.update({d["id"]: d for d in own})
        only = own[0]["id"] if len(own) == 1 else head["id"] if "search" in f else None
        for r in copy.deepcopy(f.get("readings", [])):
            r["read_in"] = r.pop("source", only)
            if r["read_in"] is None:
                err(f"{name}: a reading of {r['element']}: this file holds several documents; name one in source")
                continue
            r["evidence"] = [{"source": r["read_in"], **c} for c in r.get("evidence", [] if "search" in f else [{}])]
            if any(x["read_in"] == r["read_in"] and fnd.result_key(x) == fnd.result_key(r) for x in readings):
                err(f"{name}: a second reading of {r['element']} for the same subject")
            readings.append({k: v for k, v in r.items() if v != []})
        for sec, items in f.get("says", {}).items():
            for item in items:
                asm.say(name, sec, item, own[0]["id"] if len(own) == 1 else None)
                if sec == "concerns" and own and own[0]["kind"] == "submission_receipt":
                    asm.entries[sec][item["id"]].setdefault("receipt", own[0]["id"])

    # A meeting item's documents are the ones that say they belong to it.
    by_id = {m["id"]: m for m in meetings}
    for s in sources:
        m = by_id.get(s.get("meeting"))
        if m is None or s["id"] in m["sources"]:
            continue
        if not s.get("item"):
            m["sources"].append(s["id"])
        elif it := next((it for it in m.get("items", []) if it["item"] == s["item"]), None):
            it.setdefault("sources", []).append(s["id"])
        else:
            err(f"{s['id']}.json: meeting {m['id']} lists no item {s['item']!r}")

    replaced, additions = [], []
    for name, f in sorted(findings, key=lambda t: t[0]):
        for r in f["results"]:
            if f"{subject_name(r)}.json" != name:
                err(f"{name}: a finding about {subject_name(r)} belongs in findings/{subject_name(r)}.json")
            # One with no outcome only adds to a finding the documents settle.
            (replaced if "outcome" in r else additions).append(r)

    rec = {"schema": "ab481-agency/1", **{k: v for k, v in info.items() if k != "schema"},
           "sources": sorted(sources, key=lambda s: s["id"]), "meetings": meetings, "searches": searches}
    rec.update({sec: list(asm.entries[sec].values()) for sec in SAYS if sec in asm.entries})
    kinds = {s["id"]: s["kind"] for s in sources}
    for sec in RESTS_ON:
        for e in rec.get(sec, []):
            e.setdefault("basis", fnd.basis_of((kinds.get(c["source"]) for c in e.get("sources", [])), sec))
    rec["readings"], rec["additions"], rec["differ"] = readings, additions, asm.differ
    rec["results"] = fnd.latest(rec, readings)[0] + replaced
    return {k: v for k, v in rec.items() if v != [] or k == "sources"}, asm.errors


def load_files(folder: Path) -> tuple[dict, list[tuple[str, dict]], list[tuple[str, dict]]]:
    """(agency.json, documents, findings), the last two as (file name, contents)."""
    def read(sub):
        return [(p.name, load_json(p)) for p in sorted((folder / sub).glob("*.json"))]
    return load_json(folder / "agency.json"), read("documents"), read("findings")


def load_agency(folder: Path) -> dict:
    """One agency's record as its files give it: only the findings a person read out of a document."""
    rec, errors = assemble(*load_files(folder))
    if errors:
        raise ValueError(f"{folder}: " + "; ".join(errors))
    return rec


def with_findings(rec: dict, rubric: dict, catalog: dict, negatives: dict, peers: dict | None = None) -> dict:
    """The record with every finding the documents settle worked out and added, and the other
    agencies' documents those findings use. peers: ab481_findings.peer_counts() of every agency."""
    results = fnd.findings(rec, rubric=rubric, catalog=catalog, grades=grade_searches(rec, negatives), peers=peers)
    return {**{k: v for k, v in rec.items() if k not in ("additions", "readings", "differ")}, "results": results,
            "sources": rec.get("sources", []) + peer_sources(results, peers or {})}


def peer_sources(results: list[dict], peers: dict) -> list[dict]:
    """The other agencies' documents a record's findings cite, named as theirs."""
    ids = {fnd.peer_source(p, sid): (p, s) for p in peers.values() for sid, s in p["sources"].items()}
    out = []
    for sid in fnd.cited_sources(results, ids):
        peer, s = ids[sid]
        out.append({**{k: v for k, v in s.items() if k not in ("meeting", "item")}, "id": sid, "from_key": peer["key"],
                    "from_agency": re.sub(r" Police Department$", "", peer["name"])})
    return out


def load_peers(root: Path = AB481, catalog: dict | None = None) -> dict[str, dict]:
    """What each agency's own reports say it has, for the agencies that list its drones."""
    return fnd.peer_counts({p.name: load_agency(p) for p in agency_paths(root)}, catalog or load_equipment(root))


def document_files(folder: Path) -> dict[str, str]:
    """Document, meeting or search id -> the file that records it, relative to the agency's folder."""
    out = {}
    for name, f in load_files(folder)[1]:
        for x in [*(f[k] for k in ("document", "meeting", "search") if k in f), *f.get("documents", [])]:
            out[x["id"]] = f"documents/{name}"
    return out


def load_agencies(root: Path = AB481) -> dict[str, dict]:
    """Agency key -> record. Keys are folder names, unique statewide."""
    out = {}
    for p in agency_paths(root):
        if p.name in out:
            raise ValueError(f"agency key {p.name} used twice ({p})")
        out[p.name] = load_agency(p)
    return out


def load_with_findings(root: Path = AB481) -> dict[str, dict]:
    """Agency key -> record, every finding included: what the page shows, and every page it cites."""
    rubric, catalog, negatives, peers = load_rubric(root), load_equipment(root), load_negatives(root), load_peers(root)
    return {k: with_findings(rec, rubric, catalog, negatives, peers) for k, rec in load_agencies(root).items()}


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
    """Cross-reference checks for one agency's record; path is its folder.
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
    fetched = {i: s.get("archive", {}).get("fetched") or "" for i, s in sources.items()}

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

    def item_of(x, what):
        """The meeting an entry names, and the item on its agenda."""
        ref(x.get("meeting"), "meetings", what)
        items = next((m.get("items", []) for m in rec.get("meetings", []) if m["id"] == x.get("meeting")), [])
        if x.get("item") and x["item"] not in {it["item"] for it in items}:
            c.err(f"{what}: meeting {x.get('meeting')} lists no item {x['item']!r}")

    def listings(items, what):
        for ln in items or []:
            if ln["type"] is not None and ln["type"] not in catalog:
                c.err(f"{what}: type {ln['type']!r} is not in the equipment catalog")
            for t in ln.get("could_be", []):
                if t not in catalog:
                    c.err(f"{what}: could_be {t!r} is not in the equipment catalog")
            if ln.get("could_be") and ln["type"] is not None:
                c.err(f"{what}: {ln['as_written']!r} has both type and could_be; could_be is for unmatched lines")
            for k in ("quantity", "quantity_sought"):
                if isinstance(ln.get(k), str) and NUMBER_OR_NONE.fullmatch(ln[k].lower()):
                    c.err(f"{what}: {ln['as_written']!r} has {k} {ln[k]!r}. Type a number, 0 if the record says none")
            ref(ln.get("source"), "sources", what)
            cites((ln.get("said_by") or {}).values(), what)
        shared = Counter((ln.get("owner"), ln["quantity_together"]) for ln in items or [] if ln.get("quantity_together"))
        for (owner, n), times in shared.items():
            if times < 2:
                c.err(f"{what}: only one line of {owner or 'the agency'}'s has quantity_together {n}; use quantity")
        for ln in items or []:
            if ln.get("quantity_together") and ln.get("quantity") is not None:
                c.err(f"{what}: {ln['as_written']!r} has both quantity and quantity_together")

    def costs(x, lines, what):
        cites([*x.get("costs", []), *x.get("funds", [])], what)
        owners = {ln.get("owner") for ln in lines or []}
        for k in x.get("costs", []):
            if k.get("owner") and k["owner"] not in owners:
                c.err(f"{what}: a cost names owner {k['owner']!r}, and no line of its equipment does")
            for t in k.get("types", []):
                if t not in catalog:
                    c.err(f"{what}: cost type {t!r} is not in the equipment catalog")

    def agency_ref(value, what):
        if value is not None and value not in agency_keys:
            c.err(f"{what}: agency {value!r} has no agency folder")

    cites(ag.get("contract"), "agency.contract")

    for sec in SAYS:
        for x in rec.get(sec, []):
            cites((x.get("said_by") or {}).values(), f"{sec} {x['id']}")

    evidence_kinds = rubric["evidence_kinds"]
    for s in rec.get("sources", []):
        w = f"source {s['id']}"
        if s["kind"] not in evidence_kinds:
            c.err(f"{w}: kind {s['kind']!r} is not in rubric evidence_kinds")
        ref(s.get("meeting"), "meetings", w)
        agency_ref(s.get("published_by"), w)
        agency_ref((s.get("pra") or {}).get("agency"), w)
        refs([*s.get("reports_linked", []), *s.get("reports_not_linked", []), *(x["to"] for x in s.get("old_links", []))], "annual_reports", w)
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
        cites(p["sources"], w)
        ref(p.get("approved_by"), "approval_events", w)
        ref(p.get("supersedes"), "policy_versions", w)
        listings(p.get("equipment_listed"), w)
        costs(p, p.get("equipment_listed"), w)
        for u in p.get("authorized_uses", []):
            cites(u["text"], w)
            text = " ".join(" ".join(x["quote"] for x in u["text"]).split())
            for phrase in (*u["uses"], *u.get("conditions", []), *([u["open_ended"]] if "open_ended" in u else [])):
                if phrase not in text:
                    c.err(f"{w}: authorized_uses {phrase!r} is not in the text it quotes")

    for a in rec.get("approval_events", []):
        w = f"approval_event {a['id']}"
        ref(a.get("policy_version"), "policy_versions", w)
        for h in a["hearings"]:
            ref(h["meeting"], "meetings", w)
        listings(a.get("equipment_approved"), w)
        cites([*a.get("sources", []), *a.get("posted", []), *([a["first_sent"]] if "first_sent" in a else [])], w)
        ref((a.get("first_sent") or {}).get("meeting"), "meetings", w)
        refs([p["file"] for p in a.get("posted", []) if "file" in p], "sources", w)

    for r in rec.get("renewal_events", []):
        w = f"renewal_event {r['id']}"
        ref(r["meeting"], "meetings", w)
        ref(r.get("annual_report"), "annual_reports", w)
        listings(r.get("types_named"), w)
        cites(r.get("sources"), w)

    years = set()
    for r in rec.get("annual_reports", []):
        w = f"annual_report {r['id']}"
        if r["year"] in years:
            c.err(f"{w}: a second report for {r['year']} (record amendments in notes or sources)")
        years.add(r["year"])
        cites(r["sources"], w)
        ref((r.get("submitted") or {}).get("meeting"), "meetings", w)
        ref(r.get("community_meeting"), "meetings", w)
        listings(r.get("equipment_reported"), w)
        costs(r, r.get("equipment_reported"), w)
        cites([x for x in (r.get("complaints"), r.get("audits_violations"), r.get("bought"), r.get("public_before")) if x], w)
        cites(r.get("community_meeting_said"), w)
        for x in r.get("seeking", []):
            if x.get("type") and x["type"] not in catalog:
                c.err(f"{w}: type {x['type']!r} is not in the equipment catalog")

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
        if "total" not in q and not q.get("equipment") and q["says"] != "plans":
            c.err(f"{w}: give the record's total, its equipment list, or both")
        listings(q.get("equipment"), w)
        item_of(q, w)
        cites(q["sources"], w)

    # Votes and yearly reports are at meetings of the governing body. Only a meeting under its own name counts as one (fnd.own_meetings).
    name, held_by = ag["governing_body"]["name"], {m["id"]: m["body"] for m in rec.get("meetings", [])}
    place = set(f"{ag['name']} {ag['county']} the of city town county".lower().split())
    plain_name = lambda body: [x for x in body.lower().split() if x not in place]
    committees = {m["id"] for m in rec.get("meetings", []) if m["type"] == "committee"}
    for m in rec.get("meetings", []):
        if m["type"] not in ("committee", "community") and m["body"] != name and plain_name(m["body"]) == plain_name(name):
            c.err(f"meeting {m['id']}: {m['body']!r} looks like the governing body under another name. Write it {name!r}, or nothing at this meeting counts")
    for w, at in [*((f"approval_event {a['id']}", h["meeting"]) for a in rec.get("approval_events", []) for h in a["hearings"] if h["meeting"] not in committees),
                  *((f"renewal_event {v['id']}", v["meeting"]) for v in rec.get("renewal_events", [])),
                  *((f"annual_report {r['id']}", (r.get("submitted") or {}).get("meeting")) for r in rec.get("annual_reports", []))]:
        if held_by.get(at, name) != name:
            c.err(f"{w}: {at} is a meeting of the {held_by[at]}, and the agency's governing body is the {name}")

    agenda, minutes = fnd.on_agenda(rec), {s: m["date"] for m in rec.get("meetings", []) for s in m.get("sources", [])}
    for e in rec.get("equipment_events", []):
        w = f"equipment_event {e['id']}"
        if "not_before" in e and (e.get("date_basis") != "by" or fnd.first_day(e["not_before"]) > fnd.last_day(e["date"])):
            c.err(f"{w}: not_before goes with a date marked `by`, and comes before it")
        if e.get("date_basis") == "about" and len(e["date"]) == 10:
            c.err(f"{w}: a date marked `about` is a month or a year, so that the real day is inside it")
        if e["kind"] in fnd.SEEKING and "equipment" not in e:
            c.err(f"{w}: give its equipment: an empty list if it brings none, or a line with type null and no quantity if the record doesn't name or count it")
        if e["kind"] in fnd.GETTING and e.get("date_basis") != "scheduled":
            # The item it names itself, else the ones its papers were filed under. Those can also report on an order from before that day.
            # The minutes of a meeting where it didn't pass say nothing else about it.
            own = agenda.get((e.get("meeting"), e.get("item")))
            papers = [own] if own else [agenda.get(ct["source"]) or {"minutes": minutes.get(ct["source"])} for ct in e["sources"]]
            failed = {x["agenda"] for x in papers if "action" in x and fnd.earliest(e) >= x["agenda"]}
            if failed and all((x["agenda"] if "action" in x else x.get("minutes")) in failed for x in papers):
                c.err(f"{w}: its agenda item didn't pass. If it was ordered all the same, give the meeting and item that passed it, or cite the record that shows it. If not, type it as a plan in equipment_counts")
        listings(e.get("equipment"), w)
        named = {ln["source"] for ln in e.get("equipment", []) if ln["type"]}
        for ln in e.get("equipment", []):
            if named and not ln["type"] and ln["source"] not in named:
                c.err(f"{w}: {ln['as_written']!r} ({ln['source']}) names no model, and another document lists this order's models, so its drones would count twice. Leave that line out, or give what it adds an event of its own")
        cites([e["payments"]] if e.get("payments") else [], w)
        if q := e.get("quoted"):
            cites([q], w)
            if e["kind"] not in fnd.ORDERING | {"lease"} or q["date"] > fnd.last_day(e["date"]):
                c.err(f"{w}: quoted is the price quote an order came from, so it goes with an order and comes before it. A quote nothing came of is an event of its own")
        item_of(e, w)
        cites(e["sources"], w)

    for d in rec.get("deployments", []):
        w = f"deployment {d['id']}"
        agency_ref(d.get("by_agency"), w)
        if d.get("by") and d.get("by_agency"):
            c.err(f"{w}: has both by and by_agency; by is for an agency with no folder here")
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
    for r in rec.get("additions", []):
        w = f"addition to {r['element']} {json.dumps(r.get('subject', {}), sort_keys=True)}"
        if r["element"] not in elements:
            c.err(f"{w}: element is not in the rubric")
        cites(r.get("evidence"), w)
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
        key = fnd.result_key(r)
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
            elif r["outcome"] not in ("not_found", "not_met", "not_due"):
                c.err(f"{w}: subject.year stands for a missing record; only not_found, not_met or not_due")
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

        # What a person typed is facts the page has words for, and its table fits its status.
        if not r.get("calculated") and "rows" not in r and not r.get("overrides"):
            for problem in wording.fact_errors(r["element"], r["facts"]) if r.get("facts") else []:
                c.err(f"{w}: {problem}")
        if stray := {c["line"] for c in r.get("evidence", []) if "line" in c} - set(r.get("facts", {})):
            c.err(f"{w}: evidence for {', '.join(sorted(stray))}, which isn't one of its facts")
        if r.get("facts") and r.get("rows") and (problem := wording.disagrees(r)):
            c.err(f"{w}: {problem}")

        cites(r.get("evidence"), w)
        for ln in r.get("rows", []):
            cites(ln.get("links"), f"{w}: {ln['label']}")
        refs(r.get("searches"), "searches", w)
        if r["element"] == "policy_posted":
            refs(r.get("facts", {}).get("lists"), "policy_versions", w)
        if r["outcome"] in ("not_found", "not_due") and not r.get("searches"):
            c.err(f"{w}: {r['outcome']} must cite the searches that found nothing")
        # What a person typed can't have been checked before the documents it cites were saved.
        newer = {fetched[c["source"]] for c in r.get("evidence", []) if fetched.get(c.get("source"), "") > r["checked"]} if r.get("checked") else None
        if newer:
            c.err(f"{w}: checked {r['checked']}, but it cites a document saved {max(newer)}")
        # One that overrules a calculated finding rests on that one's evidence, unless it gives its own.
        if r["outcome"] in NEEDS_EVIDENCE and not (r.get("evidence") or r.get("searches") or r.get("overrides")):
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
        if not win.get("from") or fnd.first_day(win["from"]) > start:
            gaps.append(f"window starts after {start}")
        if not win.get("to") or fnd.last_day(win["to"]) < need_to:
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
    """Search id -> assess_search() for one record. The page uses this too."""
    sources = {s["id"]: s for s in rec.get("sources", [])}
    return {s["id"]: assess_search(s, negatives, sources) for s in rec.get("searches", [])}


def _validators(schema_dir: Path) -> dict:
    import jsonschema  # dev dependency; only the checks need it
    from referencing import Registry, Resource  # installed with jsonschema

    names = ("agency", "info", "document", "findings", "equipment")
    schemas = {n: load_json(schema_dir / f"{n}.schema.json") for n in names}
    # The file schemas point into agency.schema.json by $id.
    reg = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    return {n: jsonschema.Draft202012Validator(s, registry=reg) for n, s in schemas.items()}


def _schema_errors(validator, rec, path) -> list[str]:
    def where(e):
        """The path to the error, naming an entry by id rather than by its place in a list."""
        at, out = rec, []
        for step in e.absolute_path:
            at = at[step]
            out.append(str(at["id"]) if isinstance(step, int) and isinstance(at, dict) and "id" in at else str(step))
        return "/".join(out) or "(top)"
    return [f"{path}: {where(e)}: {e.message}"
            for e in sorted(validator.iter_errors(rec), key=lambda e: list(map(str, e.absolute_path)))]


def check_all(root: Path = AB481, registry_path: Path = REGISTRY, repo_root: Path = ROOT) -> list[str]:
    """Every error in the store: each file's shape, then the assembled record's, then cross-references."""
    import ab481_policy_text as policy_text  # it reads the store too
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

    folder = "agencies/<county>/<key>/"
    for p in sorted((root / "agencies").glob("*/*.json")):
        errors.append(f"{p}: agency files go in a folder: {folder}")
    for p in sorted((root / "agencies").glob("*/*/**/*.json")):
        inside = p.relative_to(root / "agencies").parts[2:]
        if inside != ("agency.json",) and not (len(inside) == 2 and inside[0] in ("documents", "findings")):
            errors.append(f"{p}: {folder} holds agency.json, documents/ and findings/")
    paths = agency_paths(root)
    names = [p.name for p in paths]
    for k in {n for n in names if names.count(n) > 1}:
        errors.append(f"agency key {k!r} is used by more than one folder")
    keys = set(names)
    registry = registry_ids(registry_path) if registry_path.exists() else None
    loaded = []
    for p in paths:
        if not (p / "agency.json").exists():
            errors.append(f"{p}: no agency.json")
            continue
        info, documents, findings = load_files(p)
        errs = _schema_errors(validators["info"], info, p / "agency.json")
        errs += [e for n, f in documents for e in _schema_errors(validators["document"], f, p / "documents" / n)]
        errs += [e for n, f in findings for e in _schema_errors(validators["findings"], f, p / "findings" / n)]
        if not errs:
            rec, problems = assemble(info, documents, findings)
            errs = [f"{p}/{e}" for e in problems] + _schema_errors(validators["agency"], rec, p)
        errors += errs
        if not errs:
            loaded.append((p, rec))
    # An agency can list another's drones, so its findings may use the other's reports.
    peers = fnd.peer_counts({p.name: rec for p, rec in loaded}, catalog)
    for p, rec in loaded:
        kw = dict(rubric=rubric, catalog=catalog, agency_keys=keys, registry=registry, repo_root=repo_root,
                  negatives=negatives)
        errs = check_agency(rec, p, **kw) + policy_text.problems(p.name, rec, root)
        if not errs and negatives:
            # The calculated findings answer to the same rules as the typed ones.
            calc = dict(rubric=rubric, catalog=catalog, grades=grade_searches(rec, negatives), peers=peers)
            errs = [f"{p}: {e}" for e in fnd.override_errors(rec, **calc)] \
                or check_agency(with_findings(rec, rubric, catalog, negatives, peers), p, **kw)
        errors += errs
    return errors


def to_read(root: Path = AB481) -> list[tuple[str, str]]:
    """(agency, what to read again): the points where a newer document has passed what someone read or ruled."""
    rubric, catalog, negatives, peers = load_rubric(root), load_equipment(root), load_negatives(root), load_peers(root)
    out = []
    for key, rec in load_agencies(root).items():
        kw = dict(rubric=rubric, catalog=catalog, grades=grade_searches(rec, negatives), peers=peers)
        out += [(key, x) for x in fnd.latest(rec, rec.get("readings", []))[1] + fnd.lapsed(rec, **kw)]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Check the AB 481 per-agency store.")
    ap.add_argument("--show", metavar="KEY", help="print one agency's record instead, findings included")
    a = ap.parse_args()
    if a.show:
        folder = next((p for p in agency_paths() if p.name == a.show), None)
        if folder is None:
            print(f"no agency folder {a.show!r}", file=sys.stderr)
            return 1
        rec = with_findings(load_agency(folder), load_rubric(), load_equipment(), load_negatives(), load_peers())
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0
    errors = check_all()
    for e in errors:
        print(e, file=sys.stderr)
    for key, line in to_read() if not errors else []:
        print(f"to read, {key}: {line}")
    for key, rec in load_agencies().items() if not errors else []:
        for d in rec.get("differ", []):
            print(f"documents differ, {key}: {d['id']} {d['field']}: kept {d['kept']['value']!r} from {d['kept']['source']}, "
                  f"over {d['other']['value']!r} from {d['other']['source']}")
    n_ag, n_eq = len(agency_paths()), len(load_equipment())
    print(f"{n_ag} agencies, {n_eq} equipment types, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
