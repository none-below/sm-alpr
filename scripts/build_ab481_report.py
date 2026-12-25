#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Build docs/data/ab481/ for docs/ab481_report.html, the per-agency AB 481
(military equipment) report.

  docs/data/ab481/index.json   every agency on file with its headline checks,
                               plus the rubric text the page shows
  docs/data/ab481/<key>.json   one agency: its merged record and the views
                               worked out from it below

Input is the store under assets/ab481/ (scripts/ab481_store.py merges each
agency's layers), joined by agency_id to data kept elsewhere in the repo: FAA
Part 91 waivers and the public Skydio flight feeds. Nothing here is a new fact.
The store records what documents say; this script counts and compares:

  fleet     drones approved vs. drones reported at each date, one entry per
            unit, each marked approved / not_approved / unclear / unstated / before
  checks    each rubric element's outcomes, tallied over its subjects
  years     each year's report, posting, community meeting and renewal vote
  timeline  the governing body's meetings on the subject, with links

Usage:
  uv run python scripts/build_ab481_report.py
"""

import json
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_store as store  # noqa: E402

OUT = ROOT / "docs" / "data" / "ab481"
WAIVERS = ROOT / "assets" / "faa.gov" / "part91_waivers"
SKYDIO = ROOT / "assets" / "cloud.skydio.com"
LAW_IN_FORCE = "2022-01-01"  # AB 481 (Stats. 2021, ch. 406) took effect

# policy_approved outcome -> how a unit of that model is drawn
STATE = {"met": "approved", "not_met": "not_approved"}


def day(d: str | None) -> date | None:
    """A full date, or None for a year or month alone."""
    return date.fromisoformat(d) if d and len(d) == 10 else None


def approved_lines(a: dict, rec: dict) -> list[dict]:
    """The equipment an approval covers. The policy it adopted fills in a list or a
    quantity the approval's own entry leaves out."""
    policy = next((p.get("equipment_listed", []) for p in rec.get("policy_versions", [])
                   if p["id"] == a.get("policy_version")), [])
    if not a.get("equipment_approved"):
        return policy
    qty = {ln["type"]: ln["quantity"] for ln in policy if ln["type"] and ln.get("quantity") is not None}
    return [ln if ln.get("quantity") is not None or ln["type"] not in qty else {**ln, "quantity": qty[ln["type"]]}
            for ln in a["equipment_approved"]]


def approvals(rec: dict) -> dict[str, str]:
    """Model -> date of the first approval that lists it."""
    out: dict[str, str] = {}
    for a in sorted(rec.get("approval_events", []), key=lambda a: a["adopted"]):
        for ln in approved_lines(a, rec):
            if ln["type"]:
                out.setdefault(ln["type"], a["adopted"])
    return out


def model_states(rec: dict) -> dict[str, str]:
    """Model -> approved / not_approved / unclear, from the policy_approved results."""
    return {
        r["subject"]["type"]: STATE.get(r["outcome"], "unclear")
        for r in rec.get("results", [])
        if r["element"] == "policy_approved"
    }


def line_state(line: dict, on: str, states: dict, approved_on: dict) -> str:
    """How to mark the units on one equipment line of a record dated `on`."""
    if on < LAW_IN_FORCE:
        return "before"
    models = [line["type"]] if line["type"] else line.get("could_be", [])
    found = set()
    for m in models:
        # A model matched only through could_be may have no result of its own; it is
        # not approved if no approval names it.
        st = states.get(m) or ("approved" if m in approved_on else "not_approved")
        if st == "approved" and on < approved_on.get(m, on):
            st = "before"
        found.add(st)
    return found.pop() if len(found) == 1 else "unclear"


def model_name(m: str, catalog: dict) -> str:
    return f"{catalog[m]['manufacturer']} {catalog[m]['model']}"


def units(lines: list[dict], on: str, states: dict, approved_on: dict, catalog: dict) -> tuple[list, list]:
    """(aircraft lines, dock lines). Docks launch drones and aren't counted as drones."""
    air, docks = [], []
    for ln in lines:
        models = [ln["type"]] if ln["type"] else ln.get("could_be", [])
        row = {
            "as_written": ln["as_written"],
            "n": ln["quantity"] if isinstance(ln.get("quantity"), int) else None,
            "models": models,
            "names": [model_name(m, catalog) for m in models],
            "matched": ln["type"] is not None,
            "state": line_state(ln, on, states, approved_on),
        }
        kinds = {catalog[m]["kind"] for m in models}
        if kinds <= {"aircraft"}:
            air.append(row)
        elif kinds == {"dock"}:
            docks.append(row)
    return air, docks


def fleet(rec: dict, catalog: dict) -> dict:
    states, approved_on = model_states(rec), approvals(rec)
    meetings = {m["id"]: m for m in rec.get("meetings", [])}

    def point(on, what, lines, cite, **extra):
        air, docks = units(lines, on, states, approved_on, catalog)
        total = extra.pop("total", None)
        listed = sum(u["n"] or 0 for u in air)
        if total is not None and total > listed:
            air.append({"as_written": None, "n": total - listed, "models": [], "names": [], "matched": False,
                        "state": "before" if on < LAW_IN_FORCE else "unstated"})
        tally = Counter()
        for u in air:
            tally[u["state"]] += u["n"] or 0
        return {"date": on, "what": what, "units": air, "docks": docks, "total": sum(tally.values()),
                "uncounted": sum(u["n"] is None for u in air), "tally": dict(tally), "cite": cite, **extra}

    points = []
    for a in rec.get("approval_events", []):
        src = (a.get("sources") or [None])[0]
        lines = approved_lines(a, rec)
        page = next((ln["page"] for ln in lines if ln.get("source") == src and "page" in ln), None)
        points.append(point(a["adopted"], "approval", lines, {"source": src, "page": page}, id=a["id"]))
    for r in rec.get("annual_reports", []):
        lines = r.get("equipment_reported", [])
        on = (meetings.get((r.get("submitted") or {}).get("meeting")) or {}).get("date") or r.get("released")
        if on and lines:
            points.append(point(on, "report", lines, {k: lines[0].get(k) for k in ("source", "page")},
                                id=r["id"], year=r["year"]))
    for q in rec.get("equipment_counts", []):
        points.append(point(q["date"], q["says"], q.get("equipment", []), q["sources"][0], id=q["id"],
                            covers=q["covers"], notes=q.get("notes"), total=q.get("total")))
    points.sort(key=lambda p: (p["date"], p["what"] != "approval"))

    # The policy's list as it stands, and the newest report's.
    in_policy: dict[str, dict] = {}
    for a in sorted(rec.get("approval_events", []), key=lambda a: a["adopted"]):
        for ln in approved_lines(a, rec):
            in_policy[ln["type"] or ln["as_written"]] = ln
    lines = list(in_policy.values())
    air, _ = units(lines, date.max.isoformat(), states, approved_on, catalog)
    reports = [p for p in points if p["what"] == "report"]
    latest = reports[-1] if reports else None
    # Models a later record names that the newest report leaves out.
    later = []
    if latest:
        known = {m for u in latest["units"] for m in u["models"]}
        for p in points:
            if p["what"] == "has" and p["date"] > latest["date"]:
                later += [{**u, "date": p["date"], "cite": p["cite"]} for u in p["units"]
                          if u["models"] and not set(u["models"]) & known]
    return {"approved": {"units": air, "total": sum(u["n"] or 0 for u in air),
                         "uncounted": sum(u["n"] is None for u in air)},
            "latest": latest and latest["id"], "later": later, "points": points}


def models(rec: dict, catalog: dict) -> list[dict]:
    """One row per model named anywhere in the record: when it first appears, and its policy status."""
    states, approved_on = model_states(rec), approvals(rec)
    meetings = {m["id"]: m for m in rec.get("meetings", [])}
    seen: dict[str, list] = {}

    def add(lines, on, what, cite=None):
        for ln in lines or []:
            for m in [ln["type"]] if ln["type"] else ln.get("could_be", []):
                seen.setdefault(m, []).append({
                    "date": on, "what": what, "n": ln.get("quantity"), "matched": ln["type"] is not None,
                    "as_written": ln["as_written"],
                    "cite": {"source": ln["source"], "page": ln.get("page")} if ln.get("source") else cite})

    for a in rec.get("approval_events", []):
        add(approved_lines(a, rec), a["adopted"], "approval")
    for e in rec.get("equipment_events", []):
        add(e.get("equipment"), e["date"], e["kind"], e["sources"][0])
    for q in rec.get("equipment_counts", []):
        add(q.get("equipment"), q["date"], q["says"], q["sources"][0])
    for r in rec.get("annual_reports", []):
        on = (meetings.get((r.get("submitted") or {}).get("meeting")) or {}).get("date") or r.get("released")
        add(r.get("equipment_reported"), on or str(r["year"]), "report")

    policy = [r for r in rec.get("results", []) if r["element"].startswith("policy_")
              and r["element"] != "policy_approved" and set(r.get("subject") or {}) == {"type"}]
    out = []
    for m, rows in seen.items():
        rows.sort(key=lambda r: (r["date"], r["what"] == "other"))
        mine = [r for r in policy if r["subject"]["type"] == m]
        # The newest annual report that lists it; a later slide may count only one program.
        last = next((r for r in reversed(rows) if r["what"] == "report"), rows[-1])
        out.append({
            "id": m, "name": model_name(m, catalog), "kind": catalog[m]["kind"], "photo": catalog[m].get("photo"),
            "state": states.get(m) or ("approved" if m in approved_on else "not_approved"),
            "assessed": m in states,
            "first": rows[0], "last": last, "matched": any(r["matched"] for r in rows),
            "policy_met": sum(r["outcome"] == "met" for r in mine), "policy_checked": len(mine),
        })
    order = {"approved": 0, "unclear": 1, "not_approved": 2}
    return sorted(out, key=lambda r: (order[r["state"]], r["first"]["date"], r["name"]))


def checks(rec: dict) -> dict[str, dict]:
    """Element -> its outcomes counted over subjects, and one dot color for them."""
    by: dict[str, dict] = {}
    for r in rec.get("results", []):
        by.setdefault(r["element"], {})[store.entry_key("results", r)] = r["outcome"]
    out = {}
    for el, found in by.items():
        # A report scored as a whole and again for a model or two is still one report.
        whole = {k[:3] for k in found if k[3] is None}
        tally = Counter(o for k, o in found.items() if k[3] is None or k[:3] not in whole)
        out[el] = {"tally": dict(tally), "color": color(tally)}
    return out


def color(tally: Counter) -> str:
    """One dot for a set of outcomes. Green: all met. Red: none met. Grey: at least half
    unsettled and none met. Yellow: anything between."""
    n = sum(v for k, v in tally.items() if k != "not_applicable")
    unsettled = tally.get("indeterminate", 0)
    some = tally.get("met", 0) + tally.get("partial", 0)
    if not some:
        return "grey" if unsettled * 2 >= n else "red"
    return "green" if tally.get("met", 0) == n else "yellow"


def years(rec: dict) -> list[dict]:
    """One row per report year, with days since the approval or the previous report."""
    meetings = {m["id"]: m for m in rec.get("meetings", [])}
    results = {(r["element"], (r.get("subject") or {}).get("id") or (r.get("subject") or {}).get("year")): r
               for r in rec.get("results", []) if not (r.get("subject") or {}).get("type")}
    reports = {r["year"]: r for r in rec.get("annual_reports", [])}
    votes = {}
    for v in rec.get("renewal_events", []):
        yr = next((r["year"] for r in reports.values() if r["id"] == v.get("annual_report")), None)
        votes[yr or int(meetings[v["meeting"]]["date"][:4]) - 1] = v
    missing = {r["subject"]["year"] for r in rec.get("results", []) if (r.get("subject") or {}).get("year")}

    prev = min((a["adopted"] for a in rec.get("approval_events", [])), default=None)
    after = "approval"
    out = []
    for yr in sorted(set(reports) | set(votes) | missing):
        rep, vote = reports.get(yr), votes.get(yr)
        m = meetings.get(((rep or {}).get("submitted") or {}).get("meeting"))
        row = {"year": yr, "submitted": m and m["date"], "meeting": m and m["id"], "checks": {}}
        if m and day(prev) and day(m["date"]):
            row["days"], row["since"] = (day(m["date"]) - day(prev)).days, after
        if m:
            prev, after = m["date"], "report"
        for el in ("report_on_time", "report_posted", "community_meeting"):
            r = results.get((el, rep["id"] if rep else yr))
            row["checks"][el] = r["outcome"] if r else "not_assessed"
        r = results.get(("renewal_vote", vote["id"] if vote else yr))
        row["checks"]["renewal_vote"] = r["outcome"] if r else "not_assessed"
        out.append(row)
    return out


def timeline(rec: dict) -> list[dict]:
    """The body's agenda items on this equipment, oldest first."""
    kinds = {}
    for a in rec.get("approval_events", []):
        for h in a["hearings"]:
            kinds[h["meeting"], h.get("item")] = "approval"
    for r in rec.get("annual_reports", []):
        s = r.get("submitted") or {}
        kinds[s.get("meeting"), s.get("item")] = "report"
    bought = {}
    for e in rec.get("equipment_events", []):
        if e.get("meeting"):
            bought.setdefault(e["meeting"], []).append(e)
    out = []
    for m in rec.get("meetings", []):
        for it in m.get("items", []):
            row = {"date": m["date"], "body": m["body"], "type": m["type"], "item": it["item"], "title": it["title"],
                   "on_consent": it.get("on_consent"), "public_comment": it.get("public_comment"),
                   "sources": it.get("sources", []), "minutes": m.get("sources", []),
                   "kind": kinds.get((m["id"], it["item"]), "other")}
            events = [e for e in bought.get(m["id"], []) if e["kind"] != "other"]
            if events and row["kind"] == "other":
                row["kind"] = "purchase"
                row["purchases"] = [{"id": e["id"], "kind": e["kind"], "vendor": e.get("vendor"),
                                     "amount": e.get("amount"), "equipment": e.get("equipment", [])} for e in events]
            out.append(row)
    return sorted(out, key=lambda r: r["date"])


def skydio_feed(agency_id: str | None) -> dict | None:
    """Totals from the agency's archived Skydio flight feed, if it publishes one."""
    for p in sorted(SKYDIO.glob("*/org.json")) if agency_id else []:
        org = json.loads(p.read_text())
        if org.get("agency_id") != agency_id or not (org.get("flights") or {}).get("count"):
            continue
        purposes, times = Counter(), []
        for f in sorted((p.parent / "flights").glob("*.ndjson")):
            for line in f.read_text().splitlines():
                a = json.loads(line)["attributes"]
                purposes[(a.get("flight_purpose") or "").strip() or None] += 1
                times.append(a["takeoff"])
        def iso(ms):
            return datetime.fromtimestamp(ms / 1000, ZoneInfo("America/Los_Angeles")).date().isoformat()
        dash = next((d for d in org.get("dashboards", []) if d.get("access") == "public"), None)
        return {"count": len(times), "from": iso(min(times)), "to": iso(max(times)),
                "purposes": [{"purpose": k, "count": n} for k, n in purposes.most_common()],
                "dashboard": dash and dash["url"], "dataset": str(p.parent.relative_to(ROOT)) + "/"}
    return None


def load_waivers() -> dict[str, list]:
    out: dict[str, list] = {}
    for p in sorted(WAIVERS.glob("*.json")):
        w = json.loads(p.read_text())
        if w.get("agency_id"):
            out.setdefault(w["agency_id"], []).append(
                {k: w.get(k) for k in ("waiver_number", "regulation", "issued", "expires", "pdf_url")}
                | {"wayback": (w.get("wayback") or {}).get("url")})
    return out


def build_agency(folder: Path, *, negatives: dict, catalog: dict, waivers: dict) -> dict:
    rec = store.load_agency(folder)
    aid = rec["agency"]["agency_id"]
    feed = skydio_feed(aid)
    used = {ln["type"] for ln in (r for s in rec.values() if isinstance(s, list) for r in _lines(s)) if ln["type"]}
    return {
        "agency": rec["agency"],
        "notes": rec.get("notes"),
        "checked": max((r["checked"] for r in rec.get("results", [])), default=None),
        "updated": max(store.layer_stamp(p.name)[:10] for p in folder.glob("*.json")),
        "folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else folder.name,
        "sources": {s["id"]: s for s in rec.get("sources", [])},
        "checks": checks(rec),
        "fleet": fleet(rec, catalog),
        "models": models(rec, catalog),
        "model_names": {m: model_name(m, catalog) for m in used | set(model_states(rec))},
        "years": years(rec),
        "timeline": timeline(rec),
        "policy_versions": rec.get("policy_versions", []),
        "approval_events": rec.get("approval_events", []),
        "annual_reports": rec.get("annual_reports", []),
        "renewal_events": rec.get("renewal_events", []),
        "equipment_events": rec.get("equipment_events", []),
        # The feed's own totals are fresher than a count typed into the record.
        "deployments": [d for d in rec.get("deployments", []) if not (feed and _from_skydio(d, rec))],
        "flight_feed": feed,
        "waivers": sorted(waivers.get(aid, []), key=lambda w: w["issued"] or ""),
        "searches": [{**s, "grade": g} for s, g in
                     zip(rec.get("searches", []), store.grade_searches(rec, negatives).values(), strict=True)],
        "results": rec.get("results", []),
    }


def _lines(o):
    """Every equipment line anywhere in a section."""
    if isinstance(o, dict):
        if "as_written" in o and "type" in o:
            yield o
        for v in o.values():
            yield from _lines(v)
    elif isinstance(o, list):
        for v in o:
            yield from _lines(v)


def _from_skydio(d: dict, rec: dict) -> bool:
    data = {s["id"]: s.get("dataset") or "" for s in rec.get("sources", [])}
    return any(data.get(c["source"], "").startswith("assets/cloud.skydio.com/") for c in d["sources"])


def build(root: Path = store.AB481, out: Path = OUT) -> dict:
    rubric, negatives, catalog = store.load_rubric(root), store.load_negatives(root), store.load_equipment(root)
    waivers = load_waivers()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    agencies = []
    for folder in store.agency_paths(root):
        a = build_agency(folder, negatives=negatives, catalog=catalog, waivers=waivers)
        _write(out / f"{folder.name}.json", a)
        reported = next((p for p in a["fleet"]["points"] if p.get("id") == a["fleet"]["latest"]), None)
        agencies.append({"key": folder.name, "name": a["agency"]["name"], "county": a["agency"]["county"],
                         "kind": a["agency"]["kind"], "checked": a["checked"],
                         "headline": {e: a["checks"].get(e) for e in rubric["headline"]},
                         "approved": a["fleet"]["approved"]["total"], "reported": reported and reported["total"]})
    index = {
        "agencies": sorted(agencies, key=lambda a: (a["county"], a["name"])),
        "groups": rubric["groups"],
        "headline": rubric["headline"],
        "elements": [{k: e[k] for k in ("id", "label", "group", "tier", "cite", "grain", "requirement")}
                     for e in rubric["elements"]],
        "caveats": {d["id"]: d["caveat"] for d in rubric["decisions"] if d.get("caveat")},
    }
    _write(out / "index.json", index)
    return index


def _write(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def main():
    index = build()
    size = sum(p.stat().st_size for p in OUT.glob("*.json"))
    print(f"wrote {OUT.relative_to(ROOT)}: {len(index['agencies'])} agencies, {size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
