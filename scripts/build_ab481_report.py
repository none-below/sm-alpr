#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Build docs/data/ab481/ for docs/ab481_report.html, the per-agency AB 481
(military equipment) report.

  docs/data/ab481/index.json   every agency on file with its headline checks,
                               plus the rubric text the page shows
  docs/data/ab481/<key>.json   one agency: its record, its findings and the views
                               worked out from them below
  docs/data/ab481/<key>.ics    the agency's coming due dates, as a calendar file

Input is the store under assets/ab481/ (scripts/ab481_store.py puts each agency's
document files together, scripts/ab481_findings.py works out what they settle),
joined by agency_id to data kept elsewhere in the repo: FAA Part 91 waivers and the
public Skydio flight feeds. Nothing here is a new fact. The store records what
documents say; this script counts and compares:

  fleet     drones approved vs. drones reported at each date, one entry per
            unit, each marked approved / dropped / theirs / not_approved / unclear /
            unstated / before
  checks    each rubric element's outcomes, tallied over its subjects
  years     each year's report, posting, community meeting and renewal vote
  next      when the next report and vote are due, with calendar entries (ab481_calendar.py)
  timeline  the governing body's meetings on the subject, with links
  sections  for each section of the page, the documents its data came from
  posted    the models the policy on the agency's website names, and the ones it leaves out

The page's law view (?view=law) shows the statute with these same findings as margin
notes. scripts/ab481_law_view.py checks its passages; they go in index.json.

Usage:
  uv run python scripts/build_ab481_report.py
"""

import json
import math
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_calendar as cal  # noqa: E402
import ab481_findings as fnd  # noqa: E402
import ab481_law_view as law_view  # noqa: E402
import ab481_pages as pages  # noqa: E402
import ab481_policy_text as policy_text  # noqa: E402
import ab481_store as store  # noqa: E402
from ab481_wording import FATES  # noqa: E402

OUT = ROOT / "docs" / "data" / "ab481"
WAIVERS = ROOT / "assets" / "faa.gov" / "part91_waivers"
WAIVER_TERMS = ROOT / "assets" / "ab481" / "waiver_terms.json"
SKYDIO = ROOT / "assets" / "cloud.skydio.com"
LAW_IN_FORCE = fnd.LAW_IN_FORCE
PAGE_CITES = ("§ 7071(a)(1)(C)",)  # cites the page makes that no rubric element has

# policy_approved outcome -> how a unit of that model is drawn
STATE = {"met": "approved", "not_met": "not_approved", "only_planned": "not_approved"}


def approval_dates(rec: dict) -> dict[str, str]:
    """Model -> date of the first approval that lists it."""
    return {m: a["date"] for m, a in fnd.approvals(rec).items()}


def model_states(rec: dict) -> dict[str, str]:
    """Model -> approved / not_approved / unclear, from the policy_approved results."""
    return {
        r["subject"]["type"]: STATE.get(r["outcome"], "unclear")
        for r in rec.get("results", [])
        if r["element"] == "policy_approved"
    }


def line_state(line: dict, on: str, states: dict, approved_on: dict, unsettled=(), by_owner=None, gone=()) -> str:
    """How to mark the units on one equipment line of a record dated `on`. unsettled: models
    only a vote that can be read either way covers (ab481_findings.unsettled_votes). by_owner: approved_on
    by (model, owner), with owner None for the agency's own. gone: models the list in force
    then had dropped."""
    if on < LAW_IN_FORCE:
        return "before"
    models = fnd.candidates(line)
    found = set()
    for m in models:
        # A model matched only through could_be may have no result of its own; it is
        # not approved if no approval names it.
        st = states.get(m) or default_state(m, approved_on, unsettled)
        if st == "approved" and on < approved_on.get(m, on):
            st = "before"
        elif st == "approved" and by_owner is not None and on < by_owner.get((m, line.get("owner")), "9999"):
            st = "theirs"
        elif st == "approved" and m in gone:
            st = "dropped"
        found.add(st)
    return found.pop() if len(found) == 1 else "unclear"


def default_state(m: str, approved_on: dict, unsettled) -> str:
    """The state of a model with no policy_approved result."""
    return "approved" if m in approved_on else "unclear" if m in unsettled else "not_approved"


def units(lines: list[dict], on: str, states: dict, approved_on: dict, catalog: dict, unsettled=(), **more) -> tuple[list, list]:
    """(aircraft lines, dock lines). Docks launch drones and aren't counted as drones.
    A line for equipment the agency only wants counts the number it wants."""
    air, docks = [], []
    for ln in lines:
        models = fnd.candidates(ln)
        n = ln["quantity_sought"] if fnd.sought_only(ln) else ln.get("quantity")
        row = {
            "as_written": ln["as_written"],
            "n": n if isinstance(n, int) else None,
            "models": models,
            "names": [fnd.model_name(m, catalog) for m in models],
            "matched": ln["type"] is not None,
            "state": line_state(ln, on, states, approved_on, unsettled, **more),
            "cite": fnd.cite_of(ln),
            **({"owner": ln["owner"]} if ln.get("owner") else {}),
            **({"together": ln["quantity_together"]} if ln.get("quantity_together") else {}),
        }
        kinds = {catalog[m]["kind"] for m in models}
        if kinds <= {"aircraft"}:
            air.append(row)
        elif kinds == {"dock"}:
            docks.append(row)
    return air, docks


def policy_total(rec: dict, on: str) -> int | None:
    """The newest approved policy's own total as of a date, when it counts some models together."""
    policies = {p["id"]: p for p in rec.get("policy_versions", [])}
    held = [a for a in fnd.adopted_events(rec) if a["adopted"] <= on]
    if not held or all(ln.get("quantity") is not None for ln in fnd.policy_list(rec, on).values()):
        return None
    return policies.get(held[-1].get("policy_version"), {}).get("equipment_total")


def load_law() -> dict[tuple, str]:
    """The statute's paragraphs, from our copy: ("7070", "d", "1") -> its words."""
    out, path = {}, []
    for line in max((ROOT / "assets" / "ab481" / "law").glob("gov_7070-7075_*.txt")).read_text().replace("\xa0", " ").splitlines():
        if m := re.fullmatch(r"§ (\d+)", line):
            path = [m[1]]
        elif path and (m := re.match(r"((?:\(\w+\) )+)(.+)", line)):
            for mark in re.findall(r"\w+", m[1]):
                path = [*path[:_level(mark)], mark]
            # Leave out the citations in the middle of a sentence.
            out[tuple(path)] = re.sub(r" \((?:Article|Chapter) \d+ \(commencing with Section \d+\)[^()]*\)", " …", m[2])
    return out


def _level(mark: str) -> int:
    """(a) is a subdivision, (1) a paragraph, (A) a subparagraph."""
    return 1 if mark.islower() else 2 if mark.isdigit() else 3


def law_text(cite: str, law: dict[tuple, str]) -> list[str]:
    """The statute's own words for a cite like "§ 7071(a)(1)(A)–(C), (F); § 7070(d)(2)", one
    line per paragraph. An item in a list comes after the sentence that leads into the list."""
    out: list[str] = []
    for part in cite.split("; "):
        path = [re.match(r"§ (\d+)", part)[1]]
        led = None
        for ref in re.sub(r"^§ \d+", "", part).split(", "):
            first, _, last = ref.partition("–")
            for mark in re.findall(r"\w+", first):
                path = [*path[:_level(mark)], mark]
            wanted = [tuple(path)]
            if last:
                wanted += [(*path[:-1], chr(c)) for c in range(ord(path[-1]) + 1, ord(last.strip("()")) + 1)]
                path = list(wanted[-1])
            for p in wanted:
                up = p[:-1]
                if up in law and law[up].endswith(":") and up != led:
                    *cut, lead = re.split(r"(?<=[a-z]\.) (?=[A-Z])", law[up])
                    out.append(f"§ {up[0]}{''.join(f'({m})' for m in up[1:])} {'… ' if cut else ''}{lead}")
                    led = up
                name = f"({p[-1]})" if up == led else f"§ {p[0]}{''.join(f'({m})' for m in p[1:])}"
                out.append(f"{name} {law[p]}{' …' if law[p].endswith(':') else ''}")
    return out


def approved_uses(rec: dict) -> dict | None:
    """What the newest approval's policy says drones may be used for, in its own words."""
    policies = {p["id"]: p for p in rec.get("policy_versions", [])}
    for a in reversed(fnd.adopted_events(rec)):
        for u in policies.get(a.get("policy_version"), {}).get("authorized_uses", []):
            if u["category"] == "c1":
                return {"adopted": a["adopted"], **u}
    return None


def mark_over(air: list[dict], listed: list[dict], states: dict, catalog: dict) -> None:
    """Give each row `over`: how many of its drones can't fit in the number approved,
    whatever models they turn out to be. Sixteen unnamed drones against an approval for
    four are at least twelve over. Drones of unapproved models are marked already and use
    up no room; an approval that gives no number sets no limit. Unnamed drones whose owner
    has none on the list aren't on it."""
    lines = [ln for ln in listed if not ln["type"] or catalog[ln["type"]]["kind"] == "aircraft"]
    left = [ln["quantity"] if isinstance(ln.get("quantity"), int) else math.inf for ln in lines]
    if not left:
        return
    order = {"approved": 0, "unclear": 1, "unstated": 2}
    for u in sorted((u for u in air if u["n"] and u["state"] in order), key=lambda u: (order[u["state"]], len(u["models"]) != 1)):
        # An unnamed drone, or one that may be a listed model by another name, could take any
        # place approved for whoever owns it. A bare total doesn't say whose the drones are.
        anywhere = not u["models"] or any(states.get(m) == "unclear" for m in u["models"])
        bare = not u["models"] and not u.get("as_written")
        places = [i for i, ln in enumerate(lines)
                  if (bare or ln.get("owner") == u.get("owner")) and (anywhere or ln["type"] in u["models"])]
        if anywhere and not places:
            # The list has none of its owner's drones, whatever model these are.
            if not u["models"]:
                u["state"] = "not_approved"
            continue
        need = u["n"]
        for i in places:
            took = min(need, left[i])
            left[i] -= took
            need -= took
        if need:
            u["over"] = need


def count_up(air: list[dict]) -> dict:
    """How many drones a record's rows add up to, by state. Rows that share one number
    (`together`) count it once, under their state if they have the same one."""
    tally, shared = Counter(), {}
    for u in air:
        if u.get("together"):
            shared.setdefault((u.get("owner"), u["together"]), set()).add(u["state"])
            continue
        tally[u["state"]] += (u["n"] or 0) - u.get("over", 0)
        tally["over"] += u.get("over", 0)
    for (_, n), found in shared.items():
        tally[found.pop() if len(found) == 1 else "unclear"] += n
    return {"total": sum(tally.values()), "uncounted": sum(u["n"] is None and not u.get("together") for u in air),
            "tally": {k: n for k, n in tally.items() if n or k != "over"}}


def split_owners(air: list[dict]) -> dict:
    """The agency's own drones and each other agency's, counted apart."""
    owners = dict.fromkeys(u["owner"] for u in air if u.get("owner"))
    return {"own": count_up([u for u in air if not u.get("owner")]),
            "others": [{"owner": o, **count_up([u for u in air if u.get("owner") == o])} for o in owners]}


def fleet(rec: dict, catalog: dict) -> dict:
    states, approved_on, unsettled = model_states(rec), approval_dates(rec), fnd.unsettled_votes(rec)
    listed_on = {k: a["date"] for k, a in fnd.approvals_by_owner(rec).items()}

    def split(lines, on):
        return units(lines, on, states, approved_on, catalog, unsettled, by_owner=listed_on, gone=fnd.dropped(rec, on))

    def point(on, what, lines, cite, **extra):
        air, docks = split(lines, on)
        total = extra.pop("total", None)
        listed = sum(u["n"] or 0 for u in air)
        if total is not None and total > listed:
            air.append({"as_written": None, "n": total - listed, "models": [], "names": [], "matched": False,
                        "state": "before" if on < LAW_IN_FORCE else "unstated"})
        mark_over(air, list(fnd.policy_list(rec, on).values()), states, catalog)
        return {"date": on, "what": what, "units": air, "docks": docks, **count_up(air), "cite": cite, **extra}

    def together(p, total):
        """One number for all the models: no count per model, so none is missing one."""
        if not total:
            return p
        tally = {"tally": {"approved": total}} if "tally" in p else {}
        return p | {"total": total, "uncounted": 0, "together": True, **tally}

    points = []
    for a in fnd.adopted_events(rec):
        lines = fnd.approved_lines(a, rec)
        points.append(together(point(a["adopted"], "approval", lines,
                                     fnd.cite_of(lines[0] if lines else {}, a.get("sources")), id=a["id"]),
                               policy_total(rec, a["adopted"])))
    for r in rec.get("annual_reports", []):
        on = fnd.report_date(r, rec)
        lines = {want: [ln for ln in r.get("equipment_reported", []) if fnd.sought_only(ln) == want] for want in (False, True)}
        # What it has, then what it wants to buy.
        for what, eid, mine in (("report", r["id"], lines[False]), ("plans", f"{r['id']}-sought", lines[True])):
            if on and mine:
                points.append(point(on, what, mine, fnd.cite_of(mine[0], r["sources"]), id=eid, report=r["id"], **named(r)))
    agenda, got = fnd.on_agenda(rec), [s["end"] for s in fnd.steps_to_get(rec, catalog) if s.get("counts") == "got"]
    for q in rec.get("equipment_counts", []):
        if "total" not in q and not q.get("equipment"):
            continue  # a plan with no number has nothing to count
        cite = q["sources"][0]
        # The last meeting that had the plan, what became of it there, and whether the agency may have got drones since.
        heard = sorted((agenda[k] for k in [*(c["source"] for c in q["sources"]), (q.get("meeting"), q.get("item"))] if k in agenda), key=lambda x: x["agenda"]) if q["says"] == "plans" else []
        fate = {**heard[-1], **({"since": True} if any(d >= heard[-1]["agenda"] for d in got) else {})} if heard else {}
        points.append(point(q["date"], q["says"], q.get("equipment", []), cite, id=q["id"],
                            covers=q["covers"], notes=q.get("notes"), total=q.get("total"), **fate))
        if fate:  # the page says how many of its own it asked for
            points[-1].update(split_owners(points[-1]["units"]))
    points.sort(key=lambda p: (p["date"], p["what"] != "approval", p["what"] == "plans"))

    # The policy's list as it stands, and the newest report's.
    today = date.max.isoformat()
    air, _ = split(list(fnd.policy_list(rec, today).values()), today)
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
    approved = {"units": air, **{k: v for k, v in count_up(air).items() if k != "tally"}}
    out = {"approved": together(approved, policy_total(rec, today)),
           "latest": latest and latest["id"], "later": later, "points": points}
    # Other agencies' drones listed beside its own: the page counts them apart. When every
    # drone on the approved list and in the reports is another agency's, the page says that instead.
    held = [u for p in (approved, *(p for p in points if p["what"] == "report")) for u in p["units"]]
    if any(u.get("owner") for p in (approved, *points) for u in p["units"]) and not (air and all(u.get("owner") for u in held)):
        for p in (out["approved"], *points):
            p.update(split_owners(p["units"]))
        out["mixed"] = True
    return out


def named(r: dict) -> dict:
    """What the page calls a report: the year in its title or the one it covers, and its dates."""
    return {k: r[k] for k in ("year", "titled", "period") if k in r}


def models(rec: dict, catalog: dict) -> list[dict]:
    """One row per model named anywhere in the record: when it first appears, and its policy status."""
    states, approved_on, unsettled = model_states(rec), approval_dates(rec), fnd.unsettled_votes(rec)
    gone, listed, own = fnd.dropped(rec, date.max.isoformat()), fnd.approvals(rec), fnd.approvals(rec, own=True)
    rows = [{"models": fnd.candidates(ln), "matched": bool(ln["type"]), "date": a["adopted"], "what": "approval",
             "n": ln.get("quantity"), "as_written": ln["as_written"], "cite": fnd.cite_of(ln, a.get("sources")),
             **{k: ln[to] for k, to in (("together", "quantity_together"), ("owner", "owner")) if ln.get(to)}}
            for a in fnd.adopted_events(rec) for ln in fnd.approved_lines(a, rec)]
    seen: dict[str, list] = {}
    for row in rows + fnd.sightings(rec):
        for m in row["models"]:
            seen.setdefault(m, []).append({k: v for k, v in row.items() if k not in ("models", "since")})

    policy = [r for r in rec.get("results", []) if r["element"].startswith("policy_")
              and r["element"] != "policy_approved" and set(r.get("subject") or {}) == {"type"}]
    planned = {r["subject"]["type"] for r in rec.get("results", []) if r["element"] == "policy_approved" and r["outcome"] == "only_planned"}
    out = []
    for m, rows in seen.items():
        rows.sort(key=lambda r: r["date"])
        mine = [r for r in policy if r["subject"]["type"] == m]
        # The newest annual report that lists it; a later slide may count only one program.
        # A report that has it as the agency's own and as others' shows the agency's own.
        last = max(reversed([r for r in rows if r["what"] == "report"] or rows[-1:]),
                   key=lambda r: (r["date"], not r.get("owner")))
        state = states.get(m) or default_state(m, approved_on, unsettled)
        out.append({
            "id": m, "name": fnd.model_name(m, catalog), "kind": catalog[m]["kind"], "photo": catalog[m].get("photo"),
            "state": "dropped" if state == "approved" and m in gone else state,
            # The agency had it before the first vote on a report naming it.
            **({"had_before_vote": True} if (v := unsettled.get(m)) and v["had"] and not v["owner"] else {}),
            # Whose the approved list says it is, when it isn't the agency's own.
            **({"owner": listed[m]["owner"]} if m in listed and m not in own else {}),
            "assessed": m in states,
            # It only wants it, as far as the records show. One from a line that could be either of two models has no answer of its own.
            **({"planned": True} if m in planned or (state == "not_approved" and m not in states and all(r["what"] in fnd.WANTING for r in rows)) else {}),
            "first": rows[0], "last": last, "matched": any(r["matched"] for r in rows),
            "policy_met": sum(r["outcome"] == "met" for r in mine), "policy_checked": len(mine),
        })
    order = {"approved": 0, "dropped": 1, "unclear": 2, "not_approved": 3}
    return sorted(out, key=lambda r: (order[r["state"]], r["first"]["date"], r["name"]))


def checks(rec: dict) -> dict[str, dict]:
    """Element -> its outcomes counted over subjects, and one dot color for them."""
    by: dict[str, dict] = {}
    for r in rec.get("results", []):
        by.setdefault(r["element"], {})[fnd.result_key(r)] = r["outcome"]
    out = {}
    for el, found in by.items():
        # A report scored as a whole and again for a model or two is still one report.
        whole = {k[:3] for k in found if k[3] is None}
        tally = Counter(o for k, o in found.items() if k[3] is None or k[:3] not in whole)
        out[el] = {"tally": dict(tally), "color": color(tally)}
        if due := [r["facts"]["due"] for r in rec["results"] if r["element"] == el and r["outcome"] == "not_due"]:
            out[el]["due"] = min(due)
    # One step that was only a price quote: the page says so, since nothing may have been bought.
    steps = [r.get("facts", {}).get("kind") for r in rec.get("results", []) if r["element"] == "acquisition_after_approval"]
    if steps == ["quote"]:
        out["acquisition_after_approval"]["only"] = "quote"
    return out


def color(tally: Counter) -> str:
    """One dot for a set of outcomes. Green: all met. Yellow: some met. With none met, grey if at
    least half are unsettled, a ring if at least half were done incorrectly, and red otherwise."""
    n = sum(v for k, v in tally.items() if k not in ("not_applicable", "not_due", "only_planned"))
    unsettled = tally.get("indeterminate", 0)
    some = tally.get("met", 0) + tally.get("partial", 0)
    if not some:
        return "grey" if unsettled * 2 >= n else "ring" if tally.get("incorrect", 0) * 2 >= n else "red"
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
    gaps = {g["report"]["year"]: g for g in fnd.report_gaps(rec)}
    late = {g["renewal"]["id"]: g for g in fnd.renewal_gaps(rec)}

    out = []
    for yr in sorted(set(reports) | set(votes) | missing):
        rep, vote = reports.get(yr), votes.get(yr)
        m = meetings.get(((rep or {}).get("submitted") or {}).get("meeting"))
        row = {"year": yr, **named(rep or {}), "submitted": rep and fnd.received(rep, rec), "meeting": m and m["id"],
               "cite": rep and fnd.report_cite(rep),
               "checks": {}, "evidence": []}
        if yr in gaps:
            row |= {k: gaps[yr][k] for k in ("days", "since")}
        if vote:
            row["vote"] = {"date": meetings[vote["meeting"]]["date"], "cite": fnd.plain(vote["sources"][0]),
                           **{k: vote[k] for k in ("instrument", "number", "result") if k in vote},
                           **{k: late[vote["id"]][k] for k in ("days", "since", "late") if vote["id"] in late}}
        for el, of in (("report_on_time", rep), ("report_posted", rep), ("community_meeting", rep), ("renewal_vote", vote)):
            r = results.get((el, of["id"] if of else yr)) or {}
            row["checks"][el] = r.get("outcome", "not_assessed")
            row["evidence"] += [*r.get("evidence", []), *r.get("searches", [])]
        out.append(row)
    return out


def timeline(rec: dict) -> list[dict]:
    """The body's agenda items on this equipment, oldest first."""
    kinds = {}
    for a in rec.get("approval_events", []):
        if a.get("kind") == "purchase":
            continue  # a vote to buy shows as one, with what it bought
        for h in a["hearings"]:
            kinds[h["meeting"], h.get("item")] = "approval"
    for r in rec.get("annual_reports", []):
        s = r.get("submitted") or {}
        kinds[s.get("meeting"), s.get("item")] = "report"
    bought = {}
    for e in rec.get("equipment_events", []):
        if e.get("meeting") and e["kind"] in fnd.GETTING:
            bought.setdefault(e["meeting"], []).append(e)
    out = []
    for m in rec.get("meetings", []):
        # An order's item: the one it names, else the one its papers are filed under. If nothing says, it goes with any of them.
        filed = {e["id"]: {e["item"]} if "item" in e else {it["item"] for it in m.get("items", []) if set(it.get("sources", [])) & {c["source"] for c in e["sources"]}}
                 for e in bought.get(m["id"], [])}
        for it in m.get("items", []):
            row = {"date": m["date"], "body": m["body"], "type": m["type"], "item": it["item"], "title": it["title"],
                   "on_consent": it.get("on_consent"), "public_comment": it.get("public_comment"),
                   **({"action": it["action"]} if "action" in it else {}),
                   "sources": it.get("sources", []), "minutes": m.get("sources", []),
                   "kind": kinds.get((m["id"], it["item"]), "other")}
            events = [e for e in bought.get(m["id"], []) if "action" not in it and it["item"] in (filed[e["id"]] or {it["item"]})]
            if events and row["kind"] == "other":
                row["kind"] = "purchase"
                row["purchases"] = [{"id": e["id"], "kind": e["kind"], "vendor": e.get("vendor"),
                                     "amount": e.get("amount"), "equipment": e.get("equipment", []), "basis": e.get("basis"),
                                     "cite": (e.get("said_by") or {}).get("amount")} for e in events]
            out.append(row)
    return sorted(out, key=lambda r: r["date"])


def joined_source(rec: dict, dataset: str, new: dict) -> dict:
    """The record's own entry for a dataset kept elsewhere in the repo, or one made for it, so
    that a view built on joined data names its document like any other."""
    return next((s for s in rec.get("sources", []) if s.get("dataset") == dataset), {**new, "dataset": dataset})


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
                | {"wayback": (w.get("wayback") or {}).get("url"), "dataset": str(p.relative_to(ROOT))})
    return out


def waiver_terms(held: list[dict]) -> list[dict]:
    """What the agency's waivers allow and require, for the ones someone has read."""
    numbers = {w["waiver_number"]: w["issued"] for w in held}
    out = []
    for t in json.loads(WAIVER_TERMS.read_text())["terms"]:
        mine = [n for n in t["waivers"] if n in numbers]
        if not mine:
            continue
        def items(key):
            rows = [(i["text"], [n for n in mine if n in i["provisions"]]) for i in t[key]]
            # only: the waivers a term is in, when some of the agency's others lack it
            return [{"text": x, **({"only": ns} if len(ns) < len(mine) else {})} for x, ns in rows if ns]
        out.append({"id": t["id"], "waivers": mine, "summary": t["summary"], "limits": t["limits"],
                    "allows": items("allows"), "requires": items("requires")})
    return out


def with_pictures(sources: dict, rec: dict) -> None:
    """Give each source the saved picture of every page the record cites."""
    for sid, page in sorted(pages.cited_pages(rec)):
        f = sid in sources and pages.page_image(sources[sid], page)
        if f and (ROOT / "docs" / f).is_file():
            sources[sid].setdefault("pages", {})[str(page)] = f


def build_agency(folder: Path, *, rubric: dict, negatives: dict, catalog: dict, waivers: dict, peers: dict | None = None) -> dict:
    typed = store.load_agency(folder)
    rec = store.with_findings(typed, rubric, catalog, negatives, peers)
    aid = rec["agency"]["agency_id"]
    results = rec["results"]
    files = store.document_files(folder)
    base = str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else folder.name
    # Another agency's document is recorded in that agency's folder, under its own id there.
    homes = {p.name: p for p in store.agency_paths(folder.parents[2])}
    theirs = {s["from_key"]: store.document_files(homes[s["from_key"]]) for s in rec["sources"] if "from_key" in s}

    def file_of(s):
        if "from_key" not in s:
            return f"{base}/{files[s['id']]}"
        return f"{base.rsplit('/', 2)[0]}/{homes[s['from_key']].parent.name}/{s['from_key']}/{theirs[s['from_key']][s['id'].split('/', 1)[1]]}"
    sources = {s["id"]: {**s, "file": file_of(s)} for s in rec["sources"]}

    def joined(dataset, **new):
        s = joined_source(rec, dataset, new)
        sources.setdefault(s["id"], {**s, "file": dataset})
        return s["id"]

    feed = skydio_feed(aid)
    if feed:
        feed["source"] = joined(feed["dataset"], id=f"{feed['to']}-skydio-flights", kind="flight_log", date=feed["to"],
                                title=f"{rec['agency']['name']} Skydio flight feed (public ArcGIS layer)")
        # The archive keeps growing after the day a record of the feed was written.
        sources[feed["source"]]["date"] = feed["to"]
    held = sorted(waivers.get(aid, []), key=lambda w: w["issued"] or "")
    held = [{**w, "source": joined(w["dataset"], id=f"{w['issued']}-faa-{w['waiver_number'].lower()}", kind="faa_waiver",
                                   date=w["issued"], url=w["pdf_url"],
                                   title=f"FAA Certificate of Waiver {w['waiver_number']}")} for w in held]
    # Each posted policy no vote covers, beside the one that was approved. Their words go in a file of their own.
    against = policy_text.comparisons(folder.name, rec, folder.parents[2])
    rec["policy_versions"] = [{**{k: x for k, x in v.items() if k != "text"}, **({"against": {k: x for k, x in against[v["id"]].items() if k != "text"}} if v["id"] in against else {})}
                              for v in rec.get("policy_versions", [])]
    with_pictures(sources, {**rec, "compare": against})
    searches = [{**s, "grade": g, "file": f"{base}/{files[s['id']]}"} for s, g in
                zip(rec.get("searches", []), store.grade_searches(rec, negatives).values(), strict=True)]
    used = {ln["type"] for ln in (r for s in rec.values() if isinstance(s, list) for r in _lines(s)) if ln["type"]}
    views = {
        "fleet": fleet(rec, catalog),
        "models": models(rec, catalog),
        "years": years(rec),
        "next": cal.with_entries(rec),
        "timeline": timeline(rec),
        "policy_versions": rec.get("policy_versions", []),
        "approved_uses": approved_uses(rec),
        "approval_events": rec.get("approval_events", []),
        # The feed's own totals are fresher than a count typed into the record.
        "deployments": sorted((d for d in rec.get("deployments", []) if not (feed and _from_skydio(d, rec))),
                              key=lambda d: (d["from"], d["to"])),
        # The feed's own entries in the record, so a finding about one can say what it is.
        "flight_feed": feed and feed | {"deployments": [d["id"] for d in rec.get("deployments", []) if _from_skydio(d, rec)]},
        "waivers": held,
        "searches": searches,
        "results": results,
    }
    # What the agencies whose drones the newest report lists say they have themselves.
    counted = next((r for r in results if r["element"] == "report_count_mismatch"
                    and r["subject"].get("id") == views["fleet"]["latest"]), {}).get("facts", {})
    if own := {o["owner"]: o["theirs"] for o in counted.get("owners", []) if o.get("theirs")}:
        views["fleet"]["own_reports"] = own
    # What each section of the page is built from. Worked out from the very data the
    # section shows, so a section can't use a document it doesn't list.
    headline = [r for r in results if r["element"] in rubric["headline"]]
    per_model = [r for r in results if (r.get("subject") or {}).get("type") and r["element"].startswith("policy_")]
    shown = {
        "drones": views["fleet"],
        "checks": headline,
        "years": [views["years"], views["next"]],
        "models": [views["models"], per_model],
        "policy": [views["policy_versions"], views["approval_events"]],
        "meetings": views["timeline"],
        "flights": [views["approved_uses"], views["deployments"], feed, held],
        "all": results,
        "searches": searches,
    }
    known = {*sources, *(s["id"] for s in searches)}
    return {
        "agency": rec["agency"],
        "notes": rec.get("notes"),
        "checked": rec.get("checked"),
        "folder": base,
        "sources": sources,
        # A search is a source for the findings resting on it, not for the list of searches.
        "sections": {k: fnd.cited_sources(v, set(sources) if k == "searches" else known) for k, v in shown.items()},
        "checks": checks(rec),
        "posted": law_view.posted_models(rec, views["models"], {m: fnd.model_name(m, catalog) for m in catalog}),
        "waiver_terms": waiver_terms(held),
        "model_names": {m: fnd.model_name(m, catalog) for m in sorted(used | set(model_states(rec)))},
        "annual_reports": rec.get("annual_reports", []),
        "renewal_events": [{**v, "date": fnd.meeting_date(rec, v["meeting"])} for v in rec.get("renewal_events", [])],
        "equipment_events": rec.get("equipment_events", []),
        "compare": {i: x["text"] for i, x in against.items() if "text" in x},
        **views,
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


def tally(point: dict) -> dict:
    """The counts the list of agencies shows: the agency's own drones, and any other agencies' beside them."""
    pick = lambda p: {k: p[k] for k in ("total", "uncounted")}
    others = point.get("others") or []
    if (rows := point.get("units")) and all(u.get("owner") for u in rows):  # none of them is its own
        return {**dict.fromkeys(pick(point), 0), "others": [pick(point)]}
    return {**pick(point.get("own") or point), **({"others": [pick(o) for o in others]} if others else {})}


def build(root: Path = store.AB481, out: Path = OUT) -> dict:
    rubric, negatives, catalog = store.load_rubric(root), store.load_negatives(root), store.load_equipment(root)
    waivers, law, peers = load_waivers(), load_law(), store.load_peers(root, catalog)
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare").mkdir(exist_ok=True)
    for old in [*out.glob("*.json"), *out.glob("*.ics"), *out.glob("compare/*.json")]:
        old.unlink()
    agencies = []
    for folder in store.agency_paths(root):
        a = build_agency(folder, rubric=rubric, negatives=negatives, catalog=catalog, waivers=waivers, peers=peers)
        for i, text in a.pop("compare").items():
            _write(out / "compare" / f"{folder.name}.{i}.json", text)
        _write(out / f"{folder.name}.json", a)
        (out / f"{folder.name}.ics").write_text(cal.ics(a, a["next"]), newline="")
        reported = next((p for p in a["fleet"]["points"] if p.get("id") == a["fleet"]["latest"]), None)
        agencies.append({"key": folder.name, "name": a["agency"]["name"], "county": a["agency"]["county"],
                         "kind": a["agency"]["kind"], "checked": a["checked"],
                         "headline": {e: a["checks"].get(e) for e in rubric["headline"]},
                         "approved": tally(a["fleet"]["approved"]), "reported": reported and tally(reported)})
    index = {
        "agencies": sorted(agencies, key=lambda a: (a["county"], a["name"])),
        "groups": rubric["groups"],
        "headline": rubric["headline"],
        "elements": [{k: e[k] for k in ("id", "label", "explain", "statute", "group", "tier", "cite", "grain") if k in e}
                     for e in rubric["elements"]],
        "law": {c: law_text(c, law) for c in sorted({e["cite"] for e in rubric["elements"]} | set(PAGE_CITES))},
        "law_view": law_view.load(root, rubric["elements"]),
        "fates": FATES,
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
