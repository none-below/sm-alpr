#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
AB 481 findings that follow from the documents alone.

An agency's documents say two things that settle most of the rubric: which
equipment models have been seen (a quote, an annual report, a slide, a flight
log), and which models the governing body approved. calculate() compares them
each time it runs, so a new document changes every finding it bears on and
nothing here is ever stored:

  equipment_in_scope          every model seen, with the first record of it
  policy_approved             each model seen, against the approved lists
  policy_* (per model)        a model in no adopted policy has none of its items
  policy_covers_new_models    each approved policy, against the models the agency got
                              while it was in force
  acquisition_after_approval  each request, quote or purchase, against the date
                              its models were approved
  use_within_approval         flights by models nobody had approved
  approval_by_ordinance       the instrument each approval used
  posted_policy_not_approved  policy text the agency posts that no approval names
  report_on_time              the first report within a year of the approval, then one
                              each calendar year
  report_each_model           whether a report covers every model on the approved list
  report_count_mismatch       a report's drone counts beside the approved list, other
                              records, the report before it plus what was bought since,
                              and the own reports of agencies whose drones it lists
  report_costs                which of the costs the law asks for a report gives, and
  policy_fiscal_impact        whether a policy gives each model's price and yearly cost,
                              each beside what contracts, later reports and other copies say
  renewal_vote                one each calendar year, for a vote that renewed (`result`)
  report_quantity_possessed   whether each line of a report names one model
                              and a number, and whether it leaves out equipment
                              other records name

"Not approved" is a claim that something is missing, so it takes a full search
of the governing body's records (kind approval in negatives.json) that runs up
to the date in question. Short of that the finding is indeterminate. A model has to be in the
policy the body approved. A vote that didn't put it there is an approval done incorrectly: one to renew
on a report that names it (decision renewal_on_report), or one to buy it, in an item that said this
law covers the purchase (decision purchase_vote).

What takes reading, such as whether a report's paragraph is a summary of use, is
typed in the document it was read in (`readings`), so it has that document's date.
latest() picks the ones in force: the newest document wins, and a new policy ends what
was read in the one before. A person can also put an answer in place of a calculated one, in
findings/, naming the one it replaces (`overrides`). It holds while the documents still give that one.

Each finding is facts. ab481_wording.py turns them into the table the page shows.
"""

import sys
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ab481_wording import Names, odd, us_date, worded  # noqa: E402

LAW_IN_FORCE = "2022-01-01"  # AB 481 (Stats. 2021, ch. 406) took effect
# equipment_events kinds that seek or get equipment (§ 7071(a)(1)(A)-(C), (F), (G)).
SEEKING = {"2576a_request", "grant", "donation", "rfp", "quote", "proposal_response", "contract", "purchase",
           "lease", "loan", "trial", "demo", "delivery"}
ORDINANCE = {"ordinance", "urgency_ordinance"}
# What a sighting says: the agency had it, or had agreed to get it.
HOLDING = {"has", "unit", "flights", "delivery", "loan", "lease", "trial", "demo"}
ORDERING = {"contract", "purchase", "donation"}
# What a fact about drones rests on. A record was made by the thing itself, or by someone other than the agency: a
# contract, an invoice, a flight log. Anything else, a staff report as much as a yearly report, is the agency's own account.
RECORD, CLAIM = "record", "claim"
RECORD_KINDS = {"purchase_record", "contract", "grant_record", "federal_property_record", "flight_log", "cad_record", "faa_waiver"}
# For a vote, the record is the body's own.
VOTE_RECORDS = {"ordinance", "resolution", "minutes", "meeting_video"}


def basis_of(kinds, section: str = "") -> str:
    """Whether documents of these kinds are a record of what they say in a section, or a claim."""
    return RECORD if set(kinds) & (VOTE_RECORDS if section in ("approval_events", "renewal_events") else RECORD_KINDS) else CLAIM


def resting(entries) -> dict:
    """{"basis": ...} for facts drawn from several entries: a record only if every one of them is."""
    known = {e["basis"] for e in entries if e.get("basis")}
    return {"basis": CLAIM if CLAIM in known else RECORD} if known else {}


def rough(e: dict) -> dict:
    """{"when": "by" or "about"} for something whose day isn't known: the latest it could be, or roughly when."""
    when = e.get("when") or e.get("date_basis")
    return {"when": when} if when in ("by", "about") else {}


def earliest(e: dict) -> str:
    """The first day something can have happened. A date that is only the latest possible says nothing about that,
    so it takes a record that does (not_before)."""
    return first_day(e.get("not_before", "0001-01-01") if e.get("date_basis") == "by" else e["date"])


# What says only that the agency wants it: a report's or a plan's wish, or asking for a price.
HELD = HOLDING | ORDERING | {"report"}
WANTING = {"sought", "plans", "quote", "rfp", "2576a_request", "grant", "proposal_response", "canceled_order"}
# What a yearly search can show was missed (negatives.json, absence_elements).
YEARLY_DUTY = {"renewal_vote", "renewal_per_type_determination", "report_on_time"}
VOTED = "voted"  # standing(): only a vote that put it in no policy (votes_without_policy)
SETTLED = ("met", "not_met", "incorrect", "only_planned")  # answers on a model that say for sure whether it was approved
THEIRS = "theirs"    # standing(): on the approved list, but as another agency's equipment


def result_key(r: dict) -> tuple:
    """What a result is about: one outcome is allowed per key."""
    s = r.get("subject") or {}
    return r["element"], s.get("id"), s.get("year"), s.get("type")


# --- dates as precise as the record: YYYY, YYYY-MM or YYYY-MM-DD ------------

def first_day(d: str) -> str:
    return d + "-01-01"[len(d) - 4:] if len(d) < 10 else d


def last_day(d: str) -> str:
    return d + "-12-31"[len(d) - 4:] if len(d) < 10 else d


def year_after(d: str) -> date:
    x = date.fromisoformat(d)
    return date(x.year + 1, 2, 28) if (x.month, x.day) == (2, 29) else x.replace(year=x.year + 1)


# --- what the documents say --------------------------------------------------

def model_name(m: str, catalog: dict) -> str:
    return f"{catalog[m]['manufacturer']} {catalog[m]['model']}"


def yearly_due(last: str) -> date:
    """When something the law asks for "annually" is next due: by the end of the next
    calendar year (decision annual_timing)."""
    return date(int(last[:4]) + 1, 12, 31)


def candidates(line: dict) -> list[str]:
    """The catalog models a line may stand for: one when it is matched."""
    return [line["type"]] if line.get("type") else line.get("could_be", [])


def quoted(line: dict) -> str:
    return f"“{line['as_written']}”"


def cite_of(line: dict, fallback: list | None = None) -> dict | None:
    if line.get("source"):
        return {k: line[k] for k in ("source", "page") if k in line}
    return plain(fallback[0]) if fallback else None


def plain(c: dict) -> dict:
    """A cite without its quote, which was picked for another point."""
    return {k: c[k] for k in ("source", "page") if k in c}


def plain_cites(items) -> list[dict]:
    """One plain cite per place, in order."""
    out = []
    for c in items:
        if c and plain(c) not in out:
            out.append(plain(c))
    return out


def quoted_cites(items) -> list[dict]:
    """One cite per place, in order, with its quote if any of them has one."""
    out: dict[tuple, dict] = {}
    for c in items:
        k = (c["source"], c.get("page"))
        out[k] = {**out.get(k, {}), **{x: c[x] for x in ("source", "page", "quote", "line") if x in c and x not in out.get(k, {})}}
    return list(out.values())


def adopted_events(rec: dict) -> list[dict]:
    """The approvals that adopted a policy, oldest first. A vote only to buy isn't one (purchase_votes)."""
    return sorted((a for a in rec.get("approval_events", []) if a.get("adopted") and a.get("kind") != "purchase"),
                  key=lambda a: a["adopted"])


def purchase_votes(rec: dict) -> list[dict]:
    """Votes to buy named equipment, in an item that said this law covers the purchase, that
    changed no policy (decision purchase_vote), oldest first."""
    return sorted((a for a in rec.get("approval_events", []) if a.get("adopted") and a.get("kind") == "purchase"),
                  key=lambda a: a["adopted"])


def voted_versions(rec: dict) -> set[str]:
    """The policy versions an approval names. A version's `stage` only says what kind of
    document it is, so a vote found later settles this without touching the version."""
    return {a["policy_version"] for a in adopted_events(rec) if a.get("policy_version")}


def without_vote(rec: dict) -> list[dict]:
    """Policy text the agency has posted that no approval names, oldest first."""
    return sorted((p for p in rec.get("policy_versions", []) if p["stage"] == "posted" and p["id"] not in voted_versions(rec)),
                  key=lambda p: p["date"])


def newest_without_vote(rec: dict) -> dict | None:
    """The posted text that is newer than every approval, if there is any."""
    last = max((a["adopted"] for a in adopted_events(rec)), default="")
    return next((p for p in reversed(without_vote(rec)) if p["date"] > last), None)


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


def approvals_by_owner(rec: dict) -> dict[tuple, dict]:
    """(model, owner) -> the first approval that lists that owner's: {date, id, cite}, with
    the owner when the list says it is another agency's. The agency's own have owner None."""
    out: dict[tuple, dict] = {}
    for a in adopted_events(rec):
        for ln in approved_lines(a, rec):
            if ln["type"]:
                out.setdefault((ln["type"], ln.get("owner")),
                               {"date": a["adopted"], "id": a["id"], "cite": cite_of(ln, a.get("sources")),
                                **({"owner": ln["owner"]} if ln.get("owner") else {})})
    return out


def approvals(rec: dict, own: bool = False) -> dict[str, dict]:
    """Model -> the first approval that lists it, whoever it belongs to. own: count only
    the agency's own equipment."""
    out: dict[str, dict] = {}
    for (m, owner), a in approvals_by_owner(rec).items():
        if not (own and owner):
            out.setdefault(m, a)
    return out


def policy_list(rec: dict, on: str) -> dict[tuple, dict]:
    """The approved list as it stood on a date: each model's newest line, by model and owner.
    A policy that replaces one voted on before, and has a list of its own, starts the list over."""
    policies, voted = {p["id"]: p for p in rec.get("policy_versions", [])}, voted_versions(rec)
    out: dict[tuple, dict] = {}
    for a in adopted_events(rec):
        if a["adopted"] > on:
            break
        p = policies.get(a.get("policy_version"), {})
        if p.get("equipment_listed") and p.get("supersedes") in voted:
            out = {}
        out |= {(ln["type"] or ln["as_written"], ln.get("owner")): ln for ln in approved_lines(a, rec)}
    return out


def dropped(rec: dict, on: str) -> set[str]:
    """Models approved by a date that the list in force on that date no longer has."""
    now = {m for m, _ in policy_list(rec, on)}
    return {m for m, a in approvals(rec).items() if a["date"] <= on and m not in now}


def meeting_date(rec: dict, meeting: str | None) -> str | None:
    return next((m["date"] for m in rec.get("meetings", []) if m["id"] == meeting), None)


def renewals(rec: dict) -> list[dict]:
    """The votes that renewed the approval, oldest first, each with its date."""
    return sorted(({**v, "date": meeting_date(rec, v["meeting"])} for v in rec.get("renewal_events", [])
                   if v.get("result") == "renewed"), key=lambda v: v["date"])


def votes_to_keep_using(rec: dict) -> list[dict]:
    """The votes that approved a yearly report, not a renewal, when the staff report asked for that so
    the equipment could stay in use."""
    return [{**v, "date": meeting_date(rec, v["meeting"]), "keeps": True} for v in rec.get("renewal_events", [])
            if not v.get("result") and (v.get("asks") or {}).get("for") == "continued_use"]


def lists_own(rec: dict, on: str) -> bool:
    """Whether any list approved by a day has equipment of the agency's own, named or not."""
    return any(not ln.get("owner") for a in adopted_events(rec) if a["adopted"] <= on for ln in approved_lines(a, rec))


def sought_only(line: dict) -> bool:
    """A report line for equipment the agency wants and doesn't say it has."""
    return line.get("quantity_sought") is not None and line.get("quantity") is None


def named_at_renewal(rec: dict) -> dict[str, dict]:
    """Models no approval lists -> the first renewal vote on a report that names them, or vote on
    that report so the equipment could stay in use (keeps). The vote didn't approve them (decision
    renewal_on_report), and the page shows it. had: the report says the agency already had it."""
    reports = {r["id"]: r for r in rec.get("annual_reports", [])}
    listed = approvals(rec)
    out: dict[str, dict] = {}
    for v in sorted([*renewals(rec), *votes_to_keep_using(rec)], key=lambda v: v["date"]):
        r = reports.get(v.get("annual_report"), {})
        for ln in r.get("equipment_reported", []):
            for m in candidates(ln):
                if m in listed or (m in out and out[m]["id"] != v["id"]):
                    continue
                had = (not sought_only(ln) and len(candidates(ln)) == 1) or (m in out and out[m]["had"])
                out[m] = {"date": v["date"], "id": v["id"], "cite": cite_of(ln, r["sources"]),
                          "vote": plain(v["sources"][0]), "had": had, "owner": ln.get("owner"), "keeps": v.get("keeps", False)}
    return out


def votes_without_policy(rec: dict) -> dict[str, dict]:
    """Models no approved policy lists -> the first vote that had them and put them in no policy: a renewal
    on a report that names them, or a vote to buy them (purchase: that vote's instrument)."""
    out, listed = named_at_renewal(rec), approvals(rec)
    for a in reversed(purchase_votes(rec)):
        for ln in a.get("equipment_approved", []):
            m = ln["type"]
            if m and m not in listed and (m not in out or a["adopted"] <= out[m]["date"]):
                out[m] = {"date": a["adopted"], "id": a["id"], "cite": cite_of(ln, a["sources"]), "vote": plain(a["sources"][0]),
                          "had": False, "owner": ln.get("owner"), "purchase": a["instrument"]}
    return out


def report_date(r: dict, rec: dict) -> str | None:
    """When a report reached the governing body, else when it was released."""
    return meeting_date(rec, (r.get("submitted") or {}).get("meeting")) or r.get("released")


def received(r: dict, rec: dict) -> str | None:
    """The day a report reached the governing body: when the agency says it sent it, else its meeting."""
    return r.get("sent") or meeting_date(rec, (r.get("submitted") or {}).get("meeting"))


def report_cite(r: dict) -> dict | None:
    """Where a report's date comes from: what says it was sent, else the report itself."""
    return (r.get("said_by") or {}).get("sent") or cite_of((r.get("equipment_reported") or [{}])[0], r["sources"])


def outside_use(d: dict) -> str | None:
    """The other agency that flew here, for a deployment that isn't this agency's own use."""
    return d.get("by_agency") or d.get("by")


def sightings(rec: dict) -> list[dict]:
    """Every line of every record that names equipment the agency had, used or sought.

    models is what the line may stand for; matched, whether it names exactly one; together,
    the count it shares with other lines. A report line for equipment the agency only wants
    is "sought".
    since, for an event: the first day it can have happened, when its day isn't known.
    An approval's own list is not a sighting: it says what is allowed, not what is there.
    """
    out = []

    def add(lines, on, what, sources, rests=None):
        for ln in lines or []:
            if candidates(ln):
                want = sought_only(ln)
                out.append({"models": candidates(ln), "matched": bool(ln.get("type")), "date": on,
                            "what": "sought" if want else what,
                            "n": ln["quantity_sought"] if want else ln.get("quantity"),
                            "as_written": ln.get("as_written"), "cite": cite_of(ln, sources), **(rests or {}),
                            **{k: ln[to] for k, to in (("together", "quantity_together"), ("owner", "owner")) if ln.get(to)}})

    dates = {s["id"]: s.get("date") for s in rec.get("sources", [])}
    for e in rec.get("equipment_events", []):
        if e["kind"] in SEEKING:
            add(e.get("equipment"), e["date"], "canceled_order" if e.get("canceled") else e["kind"], e["sources"], {**resting([e]), **rough(e), "since": earliest(e)})
    for q in rec.get("equipment_counts", []):
        add(q.get("equipment"), q["date"], q["says"], q["sources"])
    for r in rec.get("annual_reports", []):
        add(r.get("equipment_reported"), report_date(r, rec) or str(r["year"]), "report", r["sources"])
    units = {u["id"]: u for u in rec.get("equipment_units", [])}
    for u in units.values():
        add([u], u.get("first_seen") or dates.get(u["sources"][0]["source"]) or "", "unit", u["sources"])
    for d in rec.get("deployments", []):
        if not outside_use(d):
            add(d.get("equipment"), d["from"], "flights", d["sources"])
    return sorted(out, key=lambda s: s["date"])


def report_gaps(rec: dict) -> list[dict]:
    """Each report that reached the governing body, with the days since the approval or the
    report before it, and when it was due: the first within a year of the approval, then
    one each calendar year (decision annual_timing)."""
    prev = next((a["adopted"] for a in adopted_events(rec)), None)
    since, out = "approval", []
    for r in sorted(rec.get("annual_reports", []), key=lambda r: r["year"]):
        on = received(r, rec)
        if not on:
            continue
        if prev:
            due = year_after(prev) if since == "approval" else yearly_due(prev)
            out.append({"report": r, "date": on, "since": since, "due": due.isoformat(), "last": prev,
                        "days": (date.fromisoformat(on) - date.fromisoformat(prev)).days})
        prev, since = on, "report"
    return out


def renewal_gaps(rec: dict) -> list[dict]:
    """Each renewal vote, with the days since the approval or renewal before it. One is due
    each calendar year (decision annual_timing)."""
    marks = sorted([(a["adopted"], "approval") for a in adopted_events(rec)] + [(v["date"], "renewal") for v in renewals(rec)])
    out = []
    for v in renewals(rec):
        if before := [x for x in marks if x[0] < v["date"]]:
            prev, since = before[-1]
            due = yearly_due(prev).isoformat()
            out.append({"renewal": v, "date": v["date"], "since": since, "due": due, "last": prev,
                        "days": (date.fromisoformat(v["date"]) - date.fromisoformat(prev)).days,
                        "late": max(0, (date.fromisoformat(v["date"]) - date.fromisoformat(due)).days)})
    return out


def yearly_dates(rec: dict, s: dict) -> list[str]:
    """The days the yearly reports or votes a search was for reached the governing body, up to the year it was about."""
    dates = [meeting_date(rec, v["meeting"]) for v in rec.get("renewal_events", [])] if s["kind"] == "renewal" else \
        [received(r, rec) for r in rec.get("annual_reports", [])]
    return [d for d in dates if d and int(d[:4]) <= s["year"]]


def looked_for(rec: dict, s: dict, grade: dict) -> tuple[str, dict]:
    """What a search for a yearly report or vote that found none shows: (outcome, facts). One that wasn't due
    by the day of the search isn't missing (decision annual_timing)."""
    dates, first = yearly_dates(rec, s), next((a["adopted"] for a in adopted_events(rec)), None)
    due = yearly_due(max(dates)) if dates else (yearly_due if s["kind"] == "renewal" else year_after)(first) if first else None
    if due and s["date"] <= due.isoformat():
        return "not_due", {"due": due.isoformat(), "as_of": s["date"], **({"first": True} if s["kind"] != "renewal" and not dates else {})}
    return ("not_met", {"absent": True}) if grade["proves_absence"] else ("not_found", {})


# --- findings ----------------------------------------------------------------

def full_searches(rec: dict, grades: dict, element: str, on: str) -> list[str]:
    """Full searches for an approval that cover the period up to `on`."""
    return [s["id"] for s in rec.get("searches", [])
            if s["kind"] == "approval" and element in s.get("elements", [])
            and grades[s["id"]]["level"] in ("medium", "high")
            and last_day((s.get("window") or {}).get("to") or "0000") >= last_day(on)[:10]]


def policy_on(rec: dict, on: str, end: str | None = None) -> dict:
    """The approved policy in force on a day: the last one approved by then. If the record gives only
    a time from `on` to `end`, also each one approved in it. none_yet: that time starts before the first one."""
    votes, texts = adopted_events(rec), {p["id"]: p for p in rec.get("policy_versions", [])}
    then = [a for a in votes if a["adopted"] <= first_day(on)][-1:] + [a for a in votes if first_day(on) < a["adopted"] <= last_day(end or on)]
    return {"approved": [{"on": a["adopted"], **({"name": n} if (n := texts.get(a.get("policy_version"), {}).get("number")) else {})} for a in then],
            **({"first": votes[0]["adopted"]} if votes and not then else {}), **({"none_yet": True} if then and then[0]["adopted"] > first_day(on) else {})}


def bought_since(r: dict, rec: dict, grades: dict) -> dict:
    """A vote on a policy can skip the decision on cost if nothing is being bought. That stops being
    enough once the agency buys with no vote on a policy in between. A purchase with a vote of its own is
    read there."""
    vote = next((a for a in adopted_events(rec) if a["id"] == (r.get("subject") or {}).get("id")), None)
    if r["element"] != "approval_findings" or r.get("facts", {}).get("C") != "not_needed" or not vote:
        return r
    until = next((a["adopted"] for a in adopted_events(rec) if a["adopted"] > vote["adopted"]), date.max.isoformat())
    own_vote = {a["adopted"] for a in purchase_votes(rec)}
    buys = sorted((e for e in rec.get("equipment_events", []) if e["kind"] in ("contract", "purchase") and not e.get("canceled") and e.get("equipment") != []
                   and vote["adopted"] < earliest(e) and last_day(e["date"]) < until and not any(earliest(e) <= day <= last_day(e["date"]) for day in own_vote)
                   and full_searches(rec, grades, "acquisition_after_approval", e["date"])), key=lambda e: e["date"])
    if not buys:
        return r
    cites = [{**plain((e.get("said_by") or {}).get("date") or e["sources"][0]), "line": "C"} for e in buys]
    return {**r, "outcome": "partial" if r["outcome"] == "met" else r["outcome"], "evidence": [*r.get("evidence", []), *cites],
            "facts": {**r["facts"], "C": "not_since", "bought": [{"date": e["date"], **rough(e)} if rough(e) else e["date"] for e in buys]}}


def calculate(rec: dict, *, rubric: dict, catalog: dict, grades: dict, peers: dict | None = None) -> list[dict]:
    """Every finding the documents settle, each with the records it rests on.
    grades is ab481_store.grade_searches(rec, negatives); peers, peer_counts() of every agency."""
    out: list[dict] = []
    approved, own, by_owner = approvals(rec), approvals(rec, own=True), approvals_by_owner(rec)
    # A person's ruling on a model, which the findings that build on it follow.
    ruled = {r["subject"]["type"]: r["outcome"] for r in rec.get("results", []) if r["element"] == "policy_approved"}
    seen = [s for s in sightings(rec) if last_day(s["date"]) >= LAW_IN_FORCE]
    # A line that could be either of two models is evidence of neither by itself.
    first: dict[str, dict] = {}
    exact = set()
    for s in seen:
        if len(s["models"]) == 1:
            first.setdefault(s["models"][0], s)
            if s["matched"]:
                exact.add(s["models"][0])
    # Models the agency has only said it wants, in a report or a plan.
    held = {m for s in seen if s["what"] not in WANTING for m in s["models"]}

    def name(m):
        return model_name(m, catalog)

    def add(element, subject, outcome, evidence, quotes=False, **more):
        out.append({"element": element, **({"subject": subject} if subject else {}), "outcome": outcome,
                    "calculated": True, **{k: v for k, v in more.items() if v},
                    **({"evidence": quoted_cites(evidence) if quotes else plain_cites(evidence)} if evidence else {})})

    def searched(element: str, on: str) -> list[str]:
        return full_searches(rec, grades, element, on)

    # Where the approved lists are printed, for a claim that they leave something out.
    voted = voted_versions(rec)
    policies = [p for p in rec.get("policy_versions", []) if p["stage"] == "adopted" or p["id"] in voted]
    lists = [cite_of(p["equipment_listed"][0], p["sources"]) for p in policies if p.get("equipment_listed")]
    if not lists:
        lists = [a["cite"] for a in approved.values()]
    gone_now = dropped(rec, date.max.isoformat())
    unnamed = list(dict.fromkeys(quoted(ln) + (f" from {ln['owner']}" if ln.get("owner") else "")
                                 for p in policies for ln in p.get("equipment_listed", []) if not ln["type"]))
    on_lists = {"list": list(approved), **({"unnamed": unnamed} if unnamed and not approved else {}), **({"lists_changed": True} if gone_now else {})}

    # Equipment in scope, and whether each model is approved.
    models = sorted(set(approved) | set(first), key=lambda m: (first[m]["date"] if m in first else "", name(m)))
    if models:
        add("equipment_in_scope", None, "met",
            [first[m]["cite"] if m in first else approved[m]["cite"] for m in models], facts={"types": models})
    unlisted = []
    voted_on = votes_without_policy(rec)
    for m in models:
        if m in approved:
            a, newest = approved[m], adopted_events(rec)[-1]
            add("policy_approved", {"type": m}, "met", [a["cite"], *(lists[-1:] if m in gone_now else [])],
                facts={"listed": "yes", "approval": a["id"], "on": a["date"], **({} if m in own else {"owner": a["owner"]}),
                       **({"dropped": newest["adopted"]} if m in gone_now else {})})
            continue
        looks = searched("policy_approved", first[m]["date"])
        facts = {"listed": "no" if looks else "unsearched", **({} if m in exact else {"as_written": first[m]["as_written"]})}
        if looks:
            v = voted_on.get(m)
            # One it only wants isn't approved either, but nothing has been bought without approval yet (decision only_planned).
            answer = "incorrect" if v and (m in held or v.get("purchase")) else "not_met" if m in held else "only_planned"
            if answer != "only_planned" and ruled.get(m, answer) == answer:
                unlisted.append(m)
            vote = {} if not v else {"vote": {"to": "buy", "on": v["date"], "instrument": v["purchase"]} if v.get("purchase") else
                                     {"to": "keep_using" if v["keeps"] else "renew", "on": v["date"], "had": v["had"], **({"owner": v["owner"]} if v["owner"] else {})}}
            add("policy_approved", {"type": m}, answer, [*lists, *([v["cite"], v["vote"]] if v else [first[m]["cite"]])], searches=looks,
                facts={**facts, **vote, **on_lists, **({"only_wanted": "canceled" if any(s["what"] == "canceled_order" and m in s["models"] for s in seen) else True} if answer == "only_planned" else {})})
        else:
            add("policy_approved", {"type": m}, "indeterminate", [*lists, first[m]["cite"]], facts=facts)

    # The policy's items for a model it doesn't list.
    if policies:
        wide = next((p["class_wide"] for p in reversed(policies) if p.get("class_wide")), None)
        for el in rubric["elements"]:
            if el["group"] == "policy" and el["grain"] == "equipment_type":
                for m in unlisted:
                    add(el["id"], {"type": m}, "not_met", lists or policies[0]["sources"],
                        facts={"unlisted": True, **({"class_wide": wide} if wide else {})})

    # A policy describes each type (§ 7070(d)(1)), so it stops being the policy for what the agency has on the
    # day the agency gets a model it leaves out.
    votes, texts = adopted_events(rec), {p["id"]: p for p in rec.get("policy_versions", [])}
    had = [s for s in seen if s["what"] in HELD and not s.get("owner") and len(s["models"]) == 1 and ruled.get(s["models"][0], "met") in SETTLED]
    for a, after in zip(votes, [*votes[1:], None]):
        until, text = after["adopted"] if after else date.max.isoformat(), texts.get(a.get("policy_version"))
        describes = {m for m, _ in policy_list(rec, a["adopted"])}
        mine = {}  # model -> the first record of it from this policy's time. An event has to be from that time whatever its day was.
        unsearched = set()  # models it got after the last day somebody looked for a newer policy
        for s in had:
            # What it bought before the vote is still its own, though no later record may name it.
            start, end = (s["since"], last_day(s["date"])) if "since" in s else (last_day(s["date"]), first_day(s["date"]))
            if (start >= a["adopted"] or s["what"] in ORDERING) and end < until:
                if after or searched("policy_approved", s["date"]):
                    mine.setdefault(s["models"][0], s)
                else:
                    unsearched.add(s["models"][0])
        out_of_it = {m: s for m, s in mine.items() if m not in describes}
        if not mine or not text or (not out_of_it and unsearched - describes):
            continue
        before = [m for m in out_of_it if any(s["models"] == [m] and last_day(s["date"]) < a["adopted"] for s in had)]
        new: dict[tuple, list] = {}
        for m, s in out_of_it.items():
            if m not in before:
                new.setdefault((s["date"], s["what"], s.get("when", ""), s["cite"]["source"]), []).append(m)
        add("policy_covers_new_models", {"id": a["id"]}, "not_met" if out_of_it else "met",
            [cite_of(text["equipment_listed"][0], text["sources"]) if text.get("equipment_listed") else text["sources"][0]],
            searches=[] if after or not out_of_it else searched("policy_approved", max(s["date"] for s in out_of_it.values())),
            facts={"listed": [m for m in catalog if m in describes], **({"until": until} if after else {}),
                   **({"had": before, "had_in": plain_cites(out_of_it[m]["cite"] for m in before)} if before else {}),
                   "later": [{"on": on, "how": how, "models": ms, "cite": plain(out_of_it[ms[0]]["cite"]), **rough(out_of_it[ms[0]])} for (on, how, *_), ms in sorted(new.items())]})

    def standing(m: str, start: str, end: str, element: str, owner: str | None = None, vote_by: str | None = None):
        """True: approved by `start`. False: not approved by `end`. VOTED: not approved, but by `end`
        (or vote_by) there was a vote that put it in no policy. THEIRS: approved by `start` only as someone else's.
        None: can't tell. owner: whose it was, when the record says it wasn't the agency's."""
        if m in ruled and ruled[m] not in SETTLED:
            return None
        a = by_owner.get((m, owner))
        if a and a["date"] <= first_day(start):
            return True
        if a and a["date"] <= last_day(end):
            return None  # approved in the time the record leaves open
        if m in approved and approved[m]["date"] <= last_day(end):
            return THEIRS if a or searched(element, end) else None
        if a or m in approved:
            return False
        if not searched(element, end):
            return None
        return VOTED if m in voted_on and voted_on[m]["date"] <= (vote_by or last_day(end)) else False

    # Each purchase is one case, from its price quote to its delivery. An empty list: it brings no drones.
    steps = [e for e in rec.get("equipment_events", []) if e["kind"] in SEEKING and last_day(e["date"]) >= LAW_IN_FORCE and e.get("equipment") != []]
    for e in steps:
        if e["kind"] == "delivery" and (mine := [x for x in steps if may_bring(x, e)]):
            ordered = [set(candidates(ln)) for x in mine for ln in x["equipment"]]  # one that also brings a model nobody ordered is judged itself
            if not all(ordered) or all(not candidates(ln) or any(set(candidates(ln)) & o for o in ordered) for ln in e["equipment"]):
                continue  # its order is judged
        # A quote is only a proposal (decision quote_is_proposal), so a reader needs to see what it was for.
        numbers = {}  # one list for each model: it can be on two lines, and a number can be in words ("several")
        for ln in e.get("equipment", []) if e["kind"] == "quote" else []:
            if ln.get("type"):
                numbers.setdefault(ln["type"], []).append(ln.get("quantity"))
        priced = {m: sum(n) if all(isinstance(q, int) for q in n) else n[0] if len(n) == 1 else None for m, n in numbers.items()}
        mine = {c[0]: ln.get("owner") for ln in e.get("equipment", []) if len(c := candidates(ln)) == 1}
        looks = searched("acquisition_after_approval", e["date"])
        before_law = earliest(e) < LAW_IN_FORCE  # only the latest day is known, so it may be older than the law
        if not mine:
            # Nothing says which models. If no list had any of the agency's own by then, that settles it.
            if all(ln.get("owner") for ln in e.get("equipment", [])) and e.get("equipment") or any(candidates(ln) for ln in e.get("equipment", [])):
                continue  # another agency's, or one of two models
            none = looks and not before_law and not lists_own(rec, last_day(e["date"]))
            add("acquisition_after_approval", {"id": e["id"]}, "not_met" if none else "indeterminate", [*e["sources"], *(lists if none else [])],
                searches=looks if none else [], facts={"kind": e["kind"], **resting([e]), **rough(e), "policy": policy_on(rec, earliest(e), e["date"]), **({"none_own": True} if none else {})})
            continue
        ok = {m: standing(m, earliest(e), e["date"], "acquisition_after_approval", o) for m, o in mine.items()}
        old = {m: ok[m] for m in ok if ok[m] in (False, THEIRS)} if before_law else {}
        ok |= dict.fromkeys(old)
        # A price quote is a step of its own (decision quote_is_proposal), so an order can come after the approval and its quote before.
        offer, first_step = e.get("quoted"), {}
        if offer and offer["date"] >= LAW_IN_FORCE:
            first_step = {m: standing(m, offer["date"], offer["date"], "acquisition_after_approval", o) for m, o in mine.items()}
            offer = {"on": offer["date"], "outcome": combine(first_step.values()), "models": {m: "approved" if s is True else "none" if s is False else VOTED if s == VOTED else "unsure" for m, s in first_step.items()}, "cite": plain(offer)}

        def approval(m):
            """How the approval of a model stood when this happened."""
            if m in old:
                return {"approval": "before_law", **({"owner": approved[m].get("owner", "the agency")} if old[m] == THEIRS else {"on": approved[m]["date"]} if m in approved else {})}
            if ok[m] == VOTED:
                v = voted_on[m]
                return {"approval": "buy" if v.get("purchase") else "report", "on": v["date"], **({"open": True} if v["date"] > earliest(e) else {})}
            if m not in approved:
                return {"approval": "none" if ok[m] is False else "unsure"}
            a = own.get(m) or approved[m]
            if ok[m] == THEIRS:
                return {"approval": "theirs", "owner": approved[m].get("owner", "the agency")}
            if ok[m] is None and a.get("owner") and not mine[m]:
                return {"approval": "theirs_so_far", "owner": a["owner"]}  # and nobody has searched for one of its own
            if ok[m] is False:
                return {"approval": "later", "on": a["date"], **({"days": days(e["date"], a["date"])} if len(e["date"]) == 10 and not rough(e) else {}),
                        **({"owner": a["owner"]} if a.get("owner") and not mine[m] else {})}
            return {"approval": "approved" if ok[m] else "unsure", "on": a["date"]}

        never = [m for m in mine if m not in approved]
        add("acquisition_after_approval", {"id": e["id"]}, combine([*ok.values(), *first_step.values()]),
            [*e["sources"], *([offer["cite"]] if first_step else []), *[approved[m]["cite"] for m in mine if m in approved], *(lists if never else []),
             *[voted_on[m]["vote"] for m in mine if ok[m] == VOTED]],
            searches=looks if never or THEIRS in ok.values() else [], facts={"kind": e["kind"], **resting([e]), **rough(e), "policy": policy_on(rec, earliest(e), e["date"]), "models": {m: approval(m) for m in mine},
                                                                                        **({"priced": priced} if priced else {}), **({"quoted": offer} if first_step else {})})

    # Flights by a model nobody had approved. Whether an approved model's flights kept
    # to the approved uses takes reading, so those get no finding here.
    units = {u["id"]: u for u in rec.get("equipment_units", [])}
    shared = {(r.get("subject") or {}).get("id") for r in rec.get("results", []) if r["element"] == "collaboration_approved"}
    first_vote = min((v["date"] for v in voted_on.values() if not v["owner"]), default=None)
    for d in rec.get("deployments", []):
        if outside_use(d) or last_day(d["to"]) < LAW_IN_FORCE:
            continue
        lines = [*d.get("equipment", []), *(units[u] for u in d.get("units", []))]
        mine = {c[0]: ln.get("owner") for ln in lines if len(c := candidates(ln)) == 1}
        ok = {m: standing(m, d["from"], d["to"], "policy_approved", o, vote_by=first_day(d["from"])) for m, o in mine.items()}
        looks = searched("policy_approved", d["to"])
        if {False, VOTED} & set(ok.values()):
            add("use_within_approval", {"id": d["id"]}, combine(ok.values()), [*d["sources"], *lists], searches=looks, facts={"models": ok})
        # Nothing says which models flew, and no list had any of the agency's own. A count that mixes in
        # other agencies' flights is read as collaboration.
        elif not mine and looks and d["id"] not in shared and not all(ln.get("owner") for ln in lines or [{}]) \
                and not lists_own(rec, last_day(d["to"])) and not (first_vote and first_vote <= first_day(d["from"])):
            add("use_within_approval", {"id": d["id"]}, "not_met", [*d["sources"], *lists], searches=looks,
                facts={"none_own": True, **({"began": d["from"], "first_vote": first_vote} if first_vote and first_vote <= last_day(d["to"]) else {})})

    # Policy text the agency posts that no approval names. The approval still stands for
    # the text it adopted, so that finding says which text that was.
    posted = without_vote(rec)
    unvoted = {p["id"]: searched("posted_policy_not_approved", p["date"]) for p in posted}
    for p in posted:
        looks = unvoted[p["id"]]
        add("posted_policy_not_approved", {"id": p["id"]}, "met" if looks else "indeterminate",
            [*p["sources"], *(c for q in policies for c in q["sources"][:1])], searches=looks,
            facts={"vote": "none_found" if looks else "unsearched", **({"differs": p["differs"]} if p.get("differs") else {}),
                   **({"approved": then["on"]} if (then := next(iter(policy_on(rec, p["date"])["approved"]), None)) else {})})
    current = newest_without_vote(rec)

    last = adopted_events(rec)[-1:]
    for a in rec.get("approval_events", []):
        how = a["instrument"]
        newer = current and unvoted[current["id"]] and a in last
        add("approval_by_ordinance", {"id": a["id"]},
            "met" if how in ORDINANCE else "indeterminate" if how == "unknown" else "incorrect",
            [(a.get("said_by") or {}).get("instrument")] if (a.get("said_by") or {}).get("instrument")
            else a.get("sources", []), facts={"instrument": how, **({"number": a["number"]} if a.get("number") else {}),
                                          **({"now_posted": current["id"]} if newer else {})})

    for g in report_gaps(rec):
        r, late = g["report"], g["date"] > g["due"]
        if said := (r.get("said_by") or {}).get("sent"):
            proof = [said]
        else:
            held = next(m for m in rec["meetings"] if m["id"] == r["submitted"]["meeting"])
            kinds = {s["id"]: s["kind"] for s in rec["sources"]}
            proof = [{"source": s} for s in held.get("sources", []) if kinds.get(s) == "minutes"]
        add("report_on_time", {"id": r["id"]}, "not_met" if late else "met", proof or r["sources"],
            facts=timing(g))

    for g in renewal_gaps(rec):
        v = g["renewal"]
        add("renewal_vote", {"id": v["id"]}, "not_met" if g["late"] else "met", v["sources"],
            facts={"instrument": v["instrument"], **timing(g)})

    # A yearly report or vote we looked for and didn't find. It goes away once one is on file.
    have = {"annual_report": {r["year"] for r in rec.get("annual_reports", [])},
            "renewal": {int(d[:4]) - 1 for v in rec.get("renewal_events", []) if (d := meeting_date(rec, v["meeting"]))}}
    for s in rec.get("searches", []):
        g = grades[s["id"]]
        if s["kind"] not in have or not s.get("year") or g["level"] == "low":
            continue
        if s["year"] in have[s["kind"]]:
            # The agency made the report. The search was for whether its governing body got it.
            r = next((r for r in rec.get("annual_reports", []) if r["year"] == s["year"]), None)
            if s["kind"] == "annual_report" and r and not received(r, rec) and "report_on_time" in s.get("elements", []):
                how, more = looked_for(rec, s, g)
                add("report_on_time", {"id": r["id"]}, how, r["sources"][:1], searches=[s["id"]], facts={"not_sent": True, **more})
            continue
        dates = yearly_dates(rec, s)
        how, more = looked_for(rec, s, g)
        for el in s.get("elements", []):
            if el in YEARLY_DUTY:
                add(el, {"year": s["year"]}, how, [], searches=[s["id"]],
                    facts={"none_in": s["year"] + 1, "as_of": s["date"], **({"last": max(dates)} if dates else {}), **more})

    # What the ordinance itself says the body will do each year.
    promised = {p["what"]: p for a in rec.get("approval_events", []) for p in a.get("promises", [])}
    kind_of = {s["id"]: s["kind"] for s in rec.get("sources", [])}
    for v in rec.get("renewal_events", []):
        asks, said = v.get("asks"), v.get("determination")
        if not v.get("result") and v.get("annual_report"):
            keep, own_text = (asks or {}).get("for") == "continued_use", promised.get("yearly_vote")
            votes = [{"by": kind_of.get(x["source"]), **{k: x[k] for k in ("for", "against") if k in x}} for x in v.get("vote_records", [])]
            add("renewal_vote", {"id": v["id"]}, "incorrect" if keep else "not_met",
                [*v["sources"], *([asks] if asks else []), *([own_text] if own_text else []), *v.get("vote_records", [])],
                facts={"instrument": v["instrument"], "instead": "report", "law": "ordinance" if last and last[0]["instrument"] in ORDINANCE else "approval",
                       **({"asks": asks["for"]} if asks else {}), **({"where": own_text["where"]} if own_text else {}),
                       **({"votes": votes} if votes else {})})
        if said:
            named, own_text = [ln["type"] or ln["as_written"] for ln in v.get("types_named", [])], promised.get("each_type")
            how = "each_named" if named else said["says"]
            add("renewal_per_type_determination", {"id": v["id"]},
                {"each_named": "met", "each_type": "partial", "as_a_group": "incorrect", "nothing": "not_met", "title_only": "indeterminate"}[how],
                [said, *([asks] if asks and how == "title_only" else []), *([own_text] if own_text and how == "nothing" else []), *v["sources"]],
                facts={"says": how, "instrument": v["instrument"], **({"asks": asks["for"]} if asks and how == "title_only" else {}),
                       **({"where": own_text["where"]} if own_text and how == "nothing" else {})})

    for r in rec.get("annual_reports", []):
        if not r.get("equipment_reported") or not (owed := owed_models(r, rec)):
            continue
        gone, unnamed = left_out(r, owed)
        again = relisted(r, rec, gone) if gone else None
        other = other_name(r, rec, gone, catalog, peers or {})
        whose = list(dict.fromkeys(ln["owner"] for ln in gone.values() if ln.get("owner")))
        add("report_each_model", {"id": r["id"]},
            "met" if not gone else "not_met" if len(gone) == len(owed) else "partial",
            [*(cite_of(ln, r["sources"]) for ln in r["equipment_reported"]), *(cite_of(ln) for ln in gone.values()),
             *(c for x in other.values() for c in x["cites"])],
            facts={"owed": len(owed), **({"other_name": {m: {k: v for k, v in x.items() if k != "cites"} for m, x in other.items()}} if other else {}), **({"gone": list(gone)} if gone else {}), **({"no_model": [ln["as_written"] for ln in unnamed]} if gone and unnamed else {}),
                   **({"relisted": again} if again else {}), **({"whose": whose} if whose else {}),
                   **({"off_list": extra} if gone and (extra := off_list(r, rec)) else {})})

    # What was on the agency's website, and when.
    def look(el, subject, found, **more):
        add(el, subject, found[0], found[2], facts=found[1], quotes=True, **more)

    posted_reports = {r["id"]: found for r in rec.get("annual_reports", []) if (found := posted_report(r, rec))}
    looks = [s["id"] for s in rec.get("searches", []) if "community_meeting" in s.get("elements", []) and grades[s["id"]]["level"] != "low"]
    for r in rec.get("annual_reports", []):
        if r["id"] in posted_reports:
            look("report_posted", {"id": r["id"]}, posted_reports[r["id"]])
        if found := held_meeting(r, rec, looks):
            look("community_meeting", {"id": r["id"]}, found, searches=looks if found[0] == "not_found" else [])
    for a in rec.get("approval_events", []):
        if not a.get("hearings"):
            continue
        if found := posted_ahead(a, rec):
            look("proposed_policy_posted_30_days", {"id": a["id"]}, found)
        look("approval_regular_meeting", {"id": a["id"]}, heard_at(a, rec))
    for el, found in legacy(rec, any(last_day(s["date"]) < LAW_IN_FORCE for s in sightings(rec))).items():
        look(el, None, found)
    if found := only_in_packet(rec, posted_reports):
        look("posted_only_in_packet", None, found)

    for m in approved:
        if found := policy_costs(m, rec, catalog):
            add("policy_fiscal_impact", {"type": m}, found[0], found[2], facts=found[1])
        found = policy_wants(m, rec)
        add("policy_quantity_sought", {"type": m}, found[0], found[2], facts=found[1])
    for r in rec.get("annual_reports", []):
        if found := yearly_costs(r, rec, catalog):
            add("report_costs", {"id": r["id"]}, found[0], found[2], facts=found[1])
        if found := report_wants(r, rec, catalog):
            add("report_quantity_sought", {"id": r["id"]}, found[0], found[2], facts=found[1])
        if found := count_checks(r, rec, catalog, peers or {}):
            facts, proof = found
            add("report_count_mismatch", {"id": r["id"]}, "met" if mismatched(facts) else "indeterminate" if any(c.get("unsure") for c in facts.get("counts", [])) else "not_met", proof, facts=facts)

    for r in rec.get("annual_reports", []):
        lines = [ln for ln in r.get("equipment_reported", []) if not sought_only(ln)]
        if not lines:
            continue
        vague = [ln for ln in lines if not ln["type"]]
        # How many another agency has isn't something this report has to say.
        blank = [ln for ln in lines if ln["type"] and not ln.get("owner") and not isinstance(ln.get("quantity"), int)]
        pooled = [ln for ln in blank if ln.get("quantity_together")]
        bad = len(vague) + len(blank)
        gone, ordered, newer = unreported(r, rec, seen)
        named = {"no_model": vague, "no_number": [ln for ln in blank if ln not in pooled], "one_number": pooled}
        add("report_quantity_possessed", {"id": r["id"]},
            "met" if not bad and not gone else "not_met" if bad == len(lines) else "partial",
            [*(cite_of(ln, r["sources"]) for ln in lines), *(s["cite"] for x in (gone, ordered, newer) for s in x.values())],
            facts={"lines": len(lines), **{k: [ln["as_written"] for ln in v] for k, v in named.items() if v}, **({"gone": list(gone)} if gone else {}),
                   **({"ordered": {m: {"what": s["what"], "date": s["date"], **resting([s]), **rough(s)} for m, s in ordered.items()}} if ordered else {}),
                   **({"newer": {m: s["n"] for m, s in newer.items()}} if newer else {})})
    return out


# --- on the website, and when ---------------------------------------------------

AHEAD = 30  # days a draft has to be up before its hearing (§ 7071(b)), and days to hold the community meeting (§ 7072(b))
LEGACY_BY, LEGACY_DAYS = "2022-05-01", 180  # § 7071(a)(2)


def days(a: str, b: str) -> int:
    """Days from a to b. Less than zero if b came first."""
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def page_copies(rec: dict, rid: str) -> list[tuple[dict, bool]]:
    """Each saved copy of the agency's page that shows whether it links a yearly report, oldest first."""
    out = []
    for s in sorted(rec.get("sources", []), key=lambda s: s.get("date") or ""):
        if "reports_linked" in s:
            out.append((s, rid in s["reports_linked"]))
        elif rid in s.get("reports_not_linked", []):
            out.append((s, False))
    return out


def web_copy(r: dict, rec: dict) -> tuple[dict, str | None] | None:
    """The report file from the agency's website, and when it was made, if the file says."""
    src = {s["id"]: s for s in rec.get("sources", [])}
    return next((({"source": s["id"], "page": 1}, s.get("file_dates", {}).get("created")) for c in r["sources"]
                 if (s := src[c["source"]])["kind"] == "annual_report" and not s.get("meeting")), None)


def made_public(r: dict, rec: dict) -> tuple[dict, dict] | None:
    """The first day a report was on the agency's website, as far as the records show: ({on, how}, cite).
    how: agency_says, saved_copy or posted (dated by its web address or server) for a date on record,
    else file_made. A copy in the papers of a council or commission meeting doesn't count
    (decision community_meeting_clock)."""
    src = {s["id"]: s for s in rec.get("sources", [])}
    if on := r.get("released"):
        by = r["said_by"]["released"]
        s = src[by["source"]]
        how = "saved_copy" if s["kind"] == "web_capture" else "posted" if s["kind"] == "annual_report" and s.get("date") == on else "agency_says"
        return {"on": on, "how": how}, by
    if (found := web_copy(r, rec)) and found[1]:
        return {"on": found[1], "how": "file_made"}, found[0]
    return None


def copy_at(m: dict, rec: dict) -> dict | None:
    """The cite of the report in a meeting's own papers."""
    kinds = {s["id"]: s["kind"] for s in rec.get("sources", [])}
    return next(({"source": s, "page": 1} for s in m.get("sources", []) if kinds.get(s) == "annual_report"), None)


def posted_report(r: dict, rec: dict) -> tuple[str, dict, list[dict]] | None:
    """Whether the newest saved copy of the agency's page links a report: (outcome, facts, cites).
    None if no saved copy settles it. An old link that still opens is partly right."""
    copies = page_copies(rec, r["id"])
    if not copies:
        return None
    (now, linked), sent, (copy, made) = copies[-1], received(r, rec), web_copy(r, rec) or (None, None)
    facts, cites = {"linked": linked, "as_of": now["date"]}, [{"source": now["id"]}]
    old = [(s, x["opens"]) for s in rec["sources"] for x in s.get("old_links", []) if x["to"] == r["id"]]
    if old and not linked:
        facts["old_link"] = old[-1][1]
        cites.append({"source": old[-1][0]["id"]})
    since = min(d for d in (sent, r.get("released"), made, "9999") if d)  # a copy from before the report says nothing
    had = [s for s, x in copies if x and s is not now]
    lacked = [s for s, x in copies if not x and s is not now and s["date"] >= since]
    if had:
        facts["seen"] = list(dict.fromkeys([had[0]["date"], had[-1]["date"]]))
    if lacked:
        facts["without"] = [s["date"] for s in lacked]
    if copy:
        cites.append(copy)
        facts |= {"file_made": made} if made else {}
    if r.get("released") and not linked and not had and (r.get("said_by") or {}).get("released"):
        facts["said"] = r["released"]
        cites.append(r["said_by"]["released"])
    if sent:
        facts["sent"] = sent
    return "met" if linked else "partial" if facts.get("old_link") else "not_met", facts, [*cites, *({"source": s["id"]} for s in had + lacked)]


def council_item(rec: dict, at: dict | None) -> dict | None:
    """The agenda item something was taken up under: {meeting, item}'s own entry."""
    m = next((m for m in rec.get("meetings", []) if at and m["id"] == at["meeting"]), None)
    return next((it for it in (m or {}).get("items", []) if it["item"] == at.get("item")), None)


def minutes_of(rec: dict, m: dict, item: str | None = None) -> list[dict]:
    """A meeting's minutes, or its video when there are none yet, at the page an agenda item is on."""
    kinds = {s["id"]: s["kind"] for s in rec["sources"]}
    page = next((it.get("minutes_page") for it in m.get("items", []) if it["item"] == item), None)
    at = {"page": page} if page is not None else {}
    return [{"source": s, **at} for k in ("minutes", "meeting_video") for s in m.get("sources", []) if kinds.get(s) == k][:1]


def said_public(r: dict) -> dict:
    """The agency's word that a report was on its website so many days before the meeting, with no day."""
    said = r.get("public_before")
    return {"said_public": {"days": said["days"], "cite": plain(said)}} if said else {}


def held_meeting(r: dict, rec: dict, looks: list[str]) -> tuple[str, dict, list[dict]] | None:
    """Whether there was a community meeting within 30 days of a report coming out:
    (outcome, facts, cites). looks: full searches for one. None if nothing on file speaks to it.

    The 30 days start once the report is on the agency's website and with the governing body, or on the
    day it's posted if the body only got it after the meeting. A meeting held before the body had it counts
    if that came within 30 days too; further apart than that, the law can be read either way. With no sign
    that the report was ever posted, the answer is open, and report_posted says that it's missing. The
    body's own meeting counts when the report was an item of its own; on the consent calendar, where many
    items pass in one vote, it can be read either way."""
    sent, m = received(r, rec), next((m for m in rec.get("meetings", []) if m["id"] == r.get("community_meeting")), None)
    at = r.get("submitted")
    item = council_item(rec, at)
    if not m:
        if not item:
            return ("not_found", {"none": True}, []) if looks else None
        facts = {"council": {"on": report_date(r, rec), "consent": bool(item.get("on_consent"))}, **said_public(r)}
        if looks:
            return "not_found", {"none": True, **facts}, []
        held = next(x for x in rec["meetings"] if x["id"] == at["meeting"])
        return ("indeterminate", facts, minutes_of(rec, held, item["item"])) if item.get("on_consent") else None
    kind = {"community": "own", "committee": "commission"}.get(m["type"], "council")
    on, public = m["date"], made_public(r, rec)
    facts = {"on": on, "kind": kind, **{k: m[k] for k in ("event", "venue", "announced", "announced_proof", "languages") if k in m}, **said_public(r)}
    # A commission took up nothing else; the governing body's item is the report's own.
    heard = at["item"] if kind == "council" else m["items"][0]["item"] if m.get("items") else None
    cites = [*r.get("community_meeting_said", []), *m.get("notice", []), *(minutes_of(rec, m, heard) if kind != "own" else [])]
    if public:
        facts["public"] = {**public[0], "days": days(public[0]["on"], on)}
        cites.append(public[1])
    late = bool(public) and days(max(public[0]["on"], sent if sent and sent <= on else ""), on) > AHEAD
    if public and facts["public"]["days"] > AHEAD and not late:
        facts["started"] = {"on": sent, "days": days(sent, on)}
    if kind == "council":
        facts["consent"] = bool(item and item.get("on_consent"))
    elif sent:
        facts["sent"] = {"on": sent, "days": days(on, sent)}
    if kind == "commission":
        facts["body"] = m["body"]
        if had := copy_at(m, rec):
            facts["had_copy"] = had
            cites.append(had)
    before = bool(public) and public[0]["on"] <= on
    copies = [(s, x) for s, x in page_copies(rec, r["id"]) if s["date"] >= on]
    if copies and not copies[0][1] and not before:
        facts["not_by"] = copies[0][0]["date"]
        cites.append({"source": copies[0][0]["id"]})
        if public or any(x for _, x in copies):  # it did go up, later
            return "not_met", {**facts, "later": True}, cites
    if late:
        return "not_met", facts, cites
    if facts.get("consent") or not before and ("said_public" not in facts or "not_by" in facts):
        return "indeterminate", facts, cites
    return "indeterminate" if sent and days(on, sent) > AHEAD else "met", facts, cites


def first_hearing(a: dict, rec: dict) -> str:
    return min(meeting_date(rec, h["meeting"]) for h in a["hearings"])


def posted_ahead(a: dict, rec: dict) -> tuple[str, dict, list[dict]] | None:
    """Whether the draft an approval adopted was public 30 days before its first hearing:
    (outcome, facts, cites). None if nobody has looked. The date a file was made only says the
    draft wasn't up before then (decision posting_proof)."""
    on = first_hearing(a, rec)
    if a["kind"] == "purchase":
        return "not_met", {"hearing": on, "no_policy": True}, a["sources"]
    if not a.get("posted"):
        return None
    rows = sorted(({**{k: p[k] for k in ("on", "how", "older_text", "without") if k in p}, "days": days(p["on"], on)} for p in a["posted"]),
                  key=lambda p: (bool(p.get("older_text")), p["how"] == "file_made", p["on"]))
    dated = [p["days"] for p in rows if not p.get("older_text") and p["how"] != "file_made"]
    made = [p["days"] for p in rows if not p.get("older_text") and p["how"] == "file_made"]
    outcome = ("met" if max(dated) >= AHEAD else "not_met") if dated else "not_met" if made and max(made) < AHEAD else "indeterminate"
    return outcome, {"hearing": on, "posted": rows}, [*a["posted"], *({"source": p["file"], "page": 1} for p in a["posted"] if "file" in p)]


def heard_at(a: dict, rec: dict) -> tuple[str, dict, list[dict]]:
    """Whether each meeting an approval was on was a regular one: (outcome, facts, cites)."""
    rows, cites = [], []
    for h in a["hearings"]:
        m, item = next(m for m in rec["meetings"] if m["id"] == h["meeting"]), council_item(rec, h) or {}
        rows.append({"on": m["date"], "action": h["action"], "type": m["type"],
                     **{to: item[k] for k, to in (("on_consent", "consent"), ("public_comment", "speakers")) if item.get(k) is not None}})
        cites += minutes_of(rec, m, h.get("item"))
    ok = [x["type"] == "regular" for x in rows]
    return "met" if all(ok) else "partial" if any(ok) else "not_met", {"hearings": rows}, cites


def legacy(rec: dict, had: bool) -> dict[str, tuple[str, dict, list[dict]]]:
    """The two dates for equipment held when the law took effect: when the governing body first got
    the draft, and when it approved it. {element: (outcome, facts, cites)}. A draft that was only posted by
    the first date is partly right (decision legacy_180_days). had: records show some from before."""
    a = next(iter(adopted_events(rec)), None)
    if not a or not a.get("hearings") or not (had or a["adopted"][:4] == LEGACY_BY[:4]):
        return {}
    sent, by_id = a.get("first_sent"), {m["id"]: m for m in rec["meetings"]}
    first = by_id[sent["meeting"]]["date"] if sent else first_hearing(a, rec)

    def at(day):
        h = next(h for h in a["hearings"] if by_id[h["meeting"]]["date"] == day)
        return minutes_of(rec, by_id[h["meeting"]], h.get("item"))
    up = next((p for p in a.get("posted", []) if p["how"] != "file_made" and not p.get("older_text") and p["on"] <= LEGACY_BY), None)
    late = first > LEGACY_BY
    out = {"legacy_process_started": (
        "met" if not late else "partial" if up else "not_met",
        {"sent": first, **({"posted": up["on"]} if up and late else {}), **({"to_set_hearing": first_hearing(a, rec)} if sent else {})},
        [*([sent] if sent else at(first)), *([up] if up and late else [])])}
    took = days(first, a["adopted"])
    if took <= LEGACY_DAYS:  # later than that, the question is whether it was used in between, and that takes reading
        out["legacy_cease_use"] = ("met", {"sent": first, "approved": a["adopted"], "days": took},
                                   at(a["adopted"]))
    return out


def only_in_packet(rec: dict, posted: dict[str, tuple]) -> tuple[str, dict, list[dict]] | None:
    """Reports and policies that are in a meeting packet and not on the agency's website: (outcome, facts,
    cites). posted: what posted_report() says of each report. None if we have no saved copy of its page."""
    if not posted:
        return None
    docs, cites, policies = [], [], {p["id"]: p for p in rec.get("policy_versions", [])}
    for r in rec["annual_reports"]:
        if r["id"] in posted and posted[r["id"]][0] == "not_met":
            docs.append({"report": r["year"], **({"titled": r["titled"]} if r.get("titled") else {}), "packet": report_date(r, rec),
                         "as_of": posted[r["id"]][1]["as_of"]})
            cites += [report_cite(r), *posted[r["id"]][2][:1]]
    for pid in next((x["facts"].get("only_in_packet", []) for x in rec.get("results", []) if x["element"] == "policy_posted"), []):
        a = next(a for a in adopted_events(rec) if a.get("policy_version") == pid)
        docs.append({"policy": a["adopted"], "packet": a["adopted"], "as_of": max(p[1]["as_of"] for p in posted.values())})
        cites += policies[pid]["sources"][:1]
    if docs:
        return "met", {"documents": docs}, cites
    unlinked = [r.get("titled") or r["year"] for r in rec["annual_reports"] if r["id"] in posted and posted[r["id"]][0] == "partial"]
    return "not_met", {"unlinked": unlinked} if unlinked else {"all": len(posted)}, [c for p in posted.values() for c in p[2][:1]]


# --- drone counts, compared ----------------------------------------------------

NEAR = 120  # days between a report and another record's count for the two to be about the same drones


def tallies(lines, catalog: dict) -> dict[str | None, dict]:
    """How many drones each owner has in a list or a report (None: the agency's own).
    n: the total. vague: lines with no number, so n is a minimum. models: each one's number,
    or None. cites: where it says so. Docks launch drones and aren't counted."""
    out: dict[str | None, dict] = {}
    for ln in lines:
        if not {catalog[m]["kind"] for m in candidates(ln)} <= {"aircraft"}:
            continue
        t = out.setdefault(ln.get("owner"), {"n": 0, "vague": 0, "models": {}, "cites": [], "pools": set()})
        q, pool = ln.get("quantity"), ln.get("quantity_together")
        if pool:
            t["n"] += pool if pool not in t["pools"] else 0
            t["pools"].add(pool)
        elif isinstance(q, int):
            t["n"] += q
        else:
            t["vague"] += 1
        key = ln["type"] or ln["as_written"]
        t["models"][key] = (t["models"].get(key) or 0) + q if isinstance(q, int) else None
        t["cites"].append(cite_of(ln))
    return out


def reported(r: dict, catalog: dict) -> dict[str | None, dict]:
    """What a yearly report says there is, by owner. What it says the agency wants is left out."""
    return tallies([ln for ln in r.get("equipment_reported", []) if not sought_only(ln)], catalog)


def peer_counts(recs: dict[str, dict], catalog: dict) -> dict[str, dict]:
    """Each agency under the name other agencies' records use for it as an owner ("the X Police
    Department"): its key, and how many drones of its own each of its yearly reports gives."""
    out = {}
    for key, rec in recs.items():
        rows = []
        for r in rec.get("annual_reports", []):
            t, on = reported(r, catalog).get(None), report_date(r, rec)
            if t and on and not t["vague"]:
                rows.append({"date": on, "n": t["n"], "cite": plain(t["cites"][0] or r["sources"][0])})
        sources = {s["id"]: s for s in rec.get("sources", [])}
        # Lines with two models' names, to tell one name from another in a report on the same drones (other_name).
        either = [{"year": r["year"], "types": ln["could_be"], "n": ln.get("quantity"), "as_written": ln["as_written"], "cite": cite_of(ln, r["sources"])}
                  for r in rec.get("annual_reports", []) for ln in r.get("equipment_reported", []) if len(ln.get("could_be") or []) > 1]
        out[f"the {rec['agency']['name']}"] = {"key": key, "name": rec["agency"]["name"], "county": rec["agency"].get("county"), "sources": sources,
                                               "reports": sorted(rows, key=lambda x: x["date"]), "either": either}
    return out


def peer_source(peer: dict, sid: str) -> str:
    """The id another agency's document goes by in this agency's record."""
    return f"{peer['key']}/{sid}"


def own_report_of(owner: str, on: str, peers: dict) -> dict | None:
    """The newest count an owner's own yearly report gave by a date."""
    peer = peers.get(owner)
    last = next((x for x in reversed(peer["reports"]) if x["date"] <= on), None) if peer else None
    return last and {**last, "cite": {**last["cite"], "source": peer_source(peer, last["cite"]["source"])}}


def may_bring(order: dict, delivery: dict) -> bool:
    """Whether a delivery can be of what an order on file was for."""
    models = [{m for ln in e.get("equipment", []) for m in candidates(ln)} for e in (order, delivery)]
    return order["kind"] in ORDERING | {"lease"} and not order.get("canceled") and earliest(order) <= last_day(delivery["date"]) and (not all(models) or bool(models[0] & models[1]))


def orders(rec: dict, start: str, end: str) -> list[dict]:
    """Orders and donations from start up to, and not on, end."""
    return [e for e in rec.get("equipment_events", []) if e["kind"] in ORDERING and not e.get("canceled")
            and start <= earliest(e) and last_day(e["date"]) < end]


def orders_say(rec: dict, start: str, end: str, catalog: dict) -> dict:
    """The agency's own orders from start to end. n: how many drones they are for. blank: how many of them give no
    number. maybe: the days of the ones that may be from then or not, because their exact day isn't known."""
    count = lambda e: tallies(e["equipment"], catalog).get(None) if "equipment" in e else {"n": 0, "vague": 1}  # an empty list brings none
    sure = orders(rec, start, end)
    own, maybe = [count(e) for e in sure], [e for e in orders(rec, "", "9999") if e not in sure and earliest(e) < end and last_day(e["date"]) >= start and count(e)]
    return {"n": sum(t["n"] for t in own if t), "blank": sum(bool(t and t["vague"]) for t in own),
            **({"maybe": [{"date": e["date"], **rough(e)} for e in maybe]} if maybe else {})}


def bought_between(rec: dict, start: str, end: str, known, wanted, catalog: dict) -> tuple[int, list[dict], dict]:
    """How many drones the orders from start to end were for, with their cites and what that rests on. A model in
    `known` was already counted, so more of it may be too: it is left out. So is an order with a
    model in `wanted`, which the report says hasn't come yet."""
    n, cites, used = 0, [], []
    for e in orders(rec, start, end):
        if wanted & {ln["type"] for ln in e.get("equipment", [])}:
            continue
        for ln in e.get("equipment", []):
            if ln["type"] and ln["type"] not in known and not ln.get("owner") and catalog[ln["type"]]["kind"] == "aircraft" \
                    and isinstance(ln.get("quantity"), int):
                n += ln["quantity"]
                cites.append(cite_of(ln, e["sources"]))
                used.append(e)
    return n, cites, resting(used)


def got_rid_of_any(rec: dict, end: str) -> bool:
    return any(e["kind"] in ("disposal", "transfer_out") and earliest(e) <= end for e in rec.get("equipment_events", []))


def said_counts(rec: dict, catalog: dict) -> list[dict]:
    """Every full count of the agency's own drones in a record that isn't a yearly report."""
    kinds, out = {s["id"]: s["kind"] for s in rec.get("sources", [])}, []
    for q in rec.get("equipment_counts", []):
        t = tallies(q.get("equipment", []), catalog).get(None)
        n = q["total"] if isinstance(q.get("total"), int) else t["n"] if t and not t["vague"] else None
        if q["says"] == "has" and q["covers"] != "part" and n is not None:
            out.append({"id": q["id"], "date": q["date"], "n": n, "covers": q["covers"], "models": t["models"] if t else {},
                        "cite": plain(q["sources"][0]), "kind": kinds.get(q["sources"][0]["source"]), **resting([q])})
    return sorted(out, key=lambda q: q["date"])


def days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(first_day(a)) - date.fromisoformat(first_day(b))).days)


def count_checks(r: dict, rec: dict, catalog: dict, peers: dict) -> tuple[dict, list[dict]] | None:
    """A report's drone counts beside every other count of the same drones: (facts, cites), or
    None when there is nothing to compare.

    counts: the agency's own drones, one entry per comparison. against approved_list, record,
      last_report (plus what was bought since) or order (what the report wants, by model).
    owners: one row per other agency whose drones it lists: what this report, the approved list
      and that agency's own newest report say. A count nobody gives is left out.
    repeats: the year of an older report with the same list, when the last one's was different.

    A report with more drones than its last one is no mismatch by itself: our records of what
    was bought may be short. It is one when the agency says how many it bought (`bought`)."""
    on, mine = report_date(r, rec), reported(r, catalog)
    if not on or not r.get("equipment_reported"):
        return None
    end, own = covers(r)[1], mine.get(None)
    n = own["n"] if own else 0
    counts, proof = [], []
    want = {ln["type"]: ln["quantity_sought"] for ln in r["equipment_reported"]
            if sought_only(ln) and ln["type"] and not ln.get("owner") and isinstance(ln["quantity_sought"], int)}
    # What was ordered by the end of the time it covers, and before the day it was presented.
    until = min(on, (date.fromisoformat(end) + timedelta(days=1)).isoformat())

    def compare(against, other, differs, cites, value=n, **more):
        counts.append({"against": against, "report": value, "other": other, "differs": differs,
                       **{k: v for k, v in more.items() if v not in (None, [], 0) or k in ("said_bought", "on_file")}})
        proof.extend((not differs, c) for c in cites)

    before = [x for x in sorted(rec.get("annual_reports", []), key=lambda x: x["year"]) if x["year"] < r["year"] and x.get("equipment_reported")]
    if not (own and own["vague"]):
        records = said_counts(rec, catalog)
        listed = tallies(policy_list(rec, end).values(), catalog).get(None)
        if own and listed and not got_rid_of_any(rec, end) and (n < listed["n"] or (n == listed["n"] and not listed["vague"])):
            compare("approved_list", listed["n"], n < listed["n"], listed["cites"])
        near = [q for q in records if days_apart(q["date"], on) <= NEAR]
        for q in near:
            ordered = next((e for e in rec.get("equipment_events", []) if q["n"] != n and e["kind"] in ORDERING
                            and tallies([ln for ln in e.get("equipment", [])], catalog).get(None, {}).get("n") == n), None)
            compare("record", q["n"], q["n"] != n, [q["cite"]], date=q["date"], kind=q["kind"], covers=q["covers"], basis=q.get("basis"),
                    ordered={"date": ordered["date"], **resting([ordered]), **rough(ordered)} if ordered else None)
        if own and not got_rid_of_any(rec, end):
            last = before[-1] if before else None
            then = last and reported(last, catalog).get(None)
            if then and not then["vague"]:
                start = min(report_date(last, rec) or covers(last)[1], covers(last)[1])
                k, cites, rests = bought_between(rec, start, until, then["models"], set(want), catalog)
                said = r.get("bought")
                older = [(q, *bought_between(rec, q["date"], until, q["models"], set(want), catalog)) for q in records
                         if q["date"] <= (report_date(last, rec) or start) and q not in near]
                if fits := next(((q, m, c, b) for q, m, c, b in older if q["n"] + m == n != then["n"] + k), None):
                    q, m, c, b = fits
                    compare("record", q["n"], False, [q["cite"], *c], date=q["date"], kind=q["kind"], basis=q.get("basis"), bought=m, bought_basis=b.get("basis"))
                elif n <= then["n"] + k or said:
                    off = n != then["n"] + k if n <= then["n"] + k else n != then["n"] + said["n"]
                    told = bool(said) and n > then["n"] + k  # its own number explains what our records don't
                    ours = orders_say(rec, start, until, catalog)
                    unsure = off and n > then["n"] + k and "maybe" in ours  # an order we have may be from then, and explain it
                    compare("last_report", then["n"], off and not unsure, [then["cites"][0], *cites, *([plain(said)] if said and (off or told) else [])],
                            bought=said["n"] if told and not off else k, bought_basis=CLAIM if told and not off else rests.get("basis") if k else None, **({"said_bought": said["n"]} if said and off else {}), **({"on_file": ours} if told and not off or unsure else {}), unsure=unsure,
                            gone=[m for m in then["models"] if m in catalog and m not in own["models"]] if off and k else [])
        for e in orders(rec, before and report_date(before[-1], rec) or covers(r)[0], on) if want else []:
            got = tallies(e.get("equipment", []), catalog).get(None)
            if got and set(got["models"]) & set(want):
                compare("order", got["models"], got["models"] != want, got["cites"], want, date=e["date"], kind=e["kind"], **resting([e]), **rough(e))

    listed, owners = tallies(policy_list(rec, on).values(), catalog), []
    for o, t in mine.items():
        if o is None or t["vague"]:
            continue
        row, differs = {"owner": o, "report": t["n"]}, {}
        if listed:
            had = listed.get(o, {"n": 0, "vague": 0, "models": {}, "cites": []})
            if not had["vague"]:
                row["approved"], differs["approved"] = had["n"], had["n"] != t["n"]
                # The same number, but not the same models.
                a, b = set(t["models"]) - set(had["models"]), set(had["models"]) - set(t["models"])
                if had["n"] == t["n"] and a and b and a | b <= set(catalog):
                    row["models"], differs["models"] = {"report": sorted(a), "approved": sorted(b)}, True
            proof += [(not any(differs.values()), c) for c in had["cites"][:1]]
        if theirs := own_report_of(o, on, peers):
            row["theirs"], differs["theirs"] = theirs, theirs["n"] != t["n"]
            proof.append((theirs["n"] == t["n"], theirs["cite"]))
        if key := (peers.get(o) or {}).get("key"):
            start = covers(r)[0]
            flew = [d for d in rec.get("deployments", []) if d.get("by_agency") == key and d.get("count")
                    and start <= first_day(d["from"]) and last_day(d["to"]) <= end]
            if flew:
                row["used"] = sum(d["count"] for d in flew)
                proof += [(False, c) for d in flew for c in d["sources"]]
        if differs:
            owners.append({**row, "differs": differs, "cite": t["cites"][0]})
    if not counts and not owners:
        return None
    facts = {**({"counts": counts} if counts else {}), **({"owners": owners} if owners else {})}

    def lines(x):
        return sorted((ln["type"] or ln["as_written"], ln.get("owner") or "", str(ln.get("quantity"))) for ln in x["equipment_reported"])

    if mismatched(facts) and len(before) > 1 and len(lines(r)) > 1 and lines(before[-1]) != lines(r):
        if same := next((x for x in reversed(before[:-1]) if lines(x) == lines(r)), None):
            facts["repeats"] = same["year"]
            proof.append((False, report_cite(same)))
    # What differs comes first, starting with the report's own line for it.
    off = {None} if any(c["differs"] for c in counts) else {o["owner"] for o in owners if any(o["differs"].values())}
    here = [(who not in off, t["cites"][0]) for who, t in mine.items()] or [(False, plain(r["sources"][0]))]
    wrong = [c for c in counts if c["differs"]]
    if wrong and all(c["against"] == "order" for c in wrong):
        first = [cite_of(next(ln for ln in r["equipment_reported"] if ln["type"] in want and sought_only(ln)), r["sources"])]
    else:
        first = ([c for later, c in here if not later] or [here[0][1]])[:1]
    return facts, [*first, *(c for _, c in sorted([*proof, *here], key=lambda x: x[0]))]


def mismatched(facts: dict) -> bool:
    return any(c["differs"] for c in facts.get("counts", [])) or any(any(o["differs"].values()) for o in facts.get("owners", []))


# --- costs --------------------------------------------------------------------

YEARLY = ("total", "upkeep")
FIRST = ("start", "buy", "plan")


def figure(c: dict, how: str | None = None) -> dict:
    """What a cost says, without where it says it."""
    return {**({"how": how} if how else {}), **{k: v for k, v in c.items() if k not in ("source", "page", "quote", "owner", "hidden")}}


def newest_contract(rec: dict, start: str, end: str, m: str | None = None) -> tuple[dict, dict] | None:
    """The newest contract with yearly payments that ran at any time from start to end (for model
    m, if given): (its payments with its date and kind, where that is said)."""
    for e in sorted(rec.get("equipment_events", []), key=lambda e: e["date"], reverse=True):
        pay = e.get("payments")
        if not pay or e.get("canceled") or first_day(e["date"]) > end or (m and m not in {ln["type"] for ln in e.get("equipment", [])}):
            continue
        if pay.get("years") and f"{int(e['date'][:4]) + pay['years']}{first_day(e['date'])[4:]}" < start:
            continue
        return {"date": e["date"], "kind": e["kind"], **resting([e]), **rough(e), **{k: pay[k] for k in ("first", "each_year", "years", "also") if k in pay}}, plain(pay)
    return None


def policy_costs(m: str, rec: dict, catalog: dict) -> tuple[str, dict, list[dict]] | None:
    """Whether the newest approved policy that lists a model gives its price and its yearly
    cost: (outcome, facts, cites). None if nobody has read that policy for costs.
    how: alone, together (one figure for several models), none (it says there is no cost), tbd,
    or hidden (only in the file's hidden text)."""
    policies = {p["id"]: p for p in rec.get("policy_versions", [])}
    a, ln = next((a, ln) for a in reversed(adopted_events(rec)) for ln in approved_lines(a, rec) if ln["type"] == m)
    p, who = policies.get(a.get("policy_version"), {}), ln.get("owner")
    if "costs" not in p:
        return None
    listed = {x["type"] or x["as_written"] for x in p.get("equipment_listed", []) if x.get("owner") == who
              and {catalog[c]["kind"] for c in candidates(x)} <= {"aircraft"}}
    mine = [c for c in p["costs"] if c.get("owner") == who and (not c.get("types") or m in c["types"])]
    if isinstance(ln.get("cost"), (int, float)):
        mine.append({"for": "start", "amount": ln["cost"], "types": [m], **(cite_of(ln) or {})})
    nothing = next((c for c in mine if c["for"] == "total" and c.get("given") == "none"), None)

    def pick(kinds):
        def how(c):
            return "hidden" if c.get("hidden") else c["given"] if c.get("given") in ("none", "tbd") else \
                "alone" if c.get("types") == [m] or (not c.get("types") and len(listed) == 1) else "together"
        rows = [(how(c), c) for c in mine if c["for"] in kinds and c is not nothing]
        order = ["hidden", "alone", "together", "none", "tbd"]
        return min(rows, key=lambda x: order.index(x[0])) if rows else ("none", nothing) if nothing else (None, None)

    (hp, price), (hy, yearly) = pick(FIRST), pick(YEARLY)
    facts = {**({"price": figure(price, hp)} if price else {}), **({"yearly": figure(yearly, hy)} if yearly else {}),
             **({"theirs": True} if who else {})}
    if hp == "alone" and all(isinstance(x.get("cost"), (int, float)) for x in p["equipment_listed"] if x.get("owner") == who) \
            and not any(c.get("hidden") for c in p["costs"]):
        facts["price"]["each"] = True  # every model on the list has a price of its own
    cites = [plain(c) for c in (yearly, price) if c] or [plain(c) for c in p["sources"][:1]]
    if not who:
        if (found := newest_contract(rec, a["adopted"], date.max.isoformat(), None if hy == "together" else m)):
            facts["contract"], cites = found[0], [cites[0], found[1], *cites[1:]]
        for r in sorted(rec.get("annual_reports", []), key=lambda r: r["year"], reverse=True):
            now = next((c for c in own_costs(r, rec)[0] if c["for"] in YEARLY and "amount" in c), None)
            if now and yearly and "amount" in yearly and report_date(r, rec) > a["adopted"]:
                if now["amount"] != yearly["amount"]:
                    n = reported(r, catalog).get(None, {})
                    facts["later"] = {**{k: r[k] for k in ("year", "titled") if k in r}, **figure(now), "drones": n.get("n")}
                    cites.insert(1, plain(now))
                break
    ok = [h in ("alone", "none") for h in (hp, hy)]
    if hp == hy == "together":
        return "incorrect", facts, cites
    return "met" if all(ok) else "partial" if hp or hy not in (None, "tbd") else "not_met", facts, cites


def own_costs(r: dict, rec: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """A report's costs: (what the copy its governing body got says about the agency's own drones,
    the same about another agency's, what every other document says)."""
    src, meeting = {s["id"]: s for s in rec.get("sources", [])}, (r.get("submitted") or {}).get("meeting")
    reports = {c["source"] for c in [*r.get("costs", []), *r.get("funds", [])] if src.get(c["source"], {}).get("kind") == "annual_report"}
    main = {s for s in reports if meeting and src[s].get("meeting") == meeting} or reports
    said = [c for c in r.get("costs", []) if c["source"] in main]
    return ([c for c in said if not c.get("owner")], [c for c in said if c.get("owner")],
            [c for c in [*r.get("costs", []), *r.get("funds", [])] if c["source"] not in main])


def yearly_costs(r: dict, rec: dict, catalog: dict) -> tuple[str, dict, list[dict]] | None:
    """Which of the costs the law asks for a yearly report gives: (outcome, facts, cites).
    None if nobody has read it for costs."""
    if "costs" not in r:
        return None
    own, theirs, others = own_costs(r, rec)
    if theirs and not own and all(c.get("given") == "none" for c in theirs):
        return "met", {"theirs": True}, plain_cites(theirs)
    kinds = {s["id"]: s["kind"] for s in rec.get("sources", [])}
    cites = [c for c in own if c["for"] != "start"] or own[:1]
    held = reported(r, catalog).get(None, {"n": 0, "vague": 0, "models": {}})
    first = {k: next((c for c in own if c["for"] in ks), None) for k, ks in
             (("yearly", YEARLY), ("buy", ("buy",)), ("plan", ("plan",)), ("training", ("training",)), ("staff", ("staff",)))}
    y = first["yearly"]
    facts = {k: figure(c) for k, c in first.items() if c}
    if y and "amount" in y:
        facts["yearly"]["how"] = "alone" if y.get("types") or list(held["models"]) == [m for m in held["models"] if m in catalog][:1] else "together"
        # The same figure as an older document's.
        for a in adopted_events(rec):
            p = next((p for p in rec.get("policy_versions", []) if p["id"] == a.get("policy_version")), {})
            if int(a["adopted"][:4]) < r["year"] and any(c["for"] in YEARLY and c.get("amount") == y["amount"] and not c.get("owner")
                                                         for c in p.get("costs", [])):
                facts["same_as"] = {"policy": int(a["adopted"][:4])}
                break
        else:
            last = next((x for x in sorted(rec["annual_reports"], key=lambda x: -x["year"]) if x["year"] < r["year"]), None)
            if last and any(c["for"] == y["for"] and c.get("amount") == y["amount"] for c in own_costs(last, rec)[0]):
                then = reported(last, catalog).get(None, {}).get("n")
                facts["same_as"] = {"report": last["year"], **({"then": then, "now": held["n"]} if then != held["n"] else {})}
    funds = [f for f in r.get("funds", []) if kinds.get(f["source"]) == "annual_report" and f not in others]
    if funds:
        facts["funds"] = list(dict.fromkeys(f["from"] for f in funds))
        cites = [*cites, *funds]
    # What the law asks for and this doesn't give. One small fee isn't the cost of staff.
    def priced(k):
        c = first[k]
        return bool(c and "amount" in c and not c.get("only"))
    whole = bool(y and y["for"] == "total" and not y.get("covers"))
    facts["missing"] = [k for k in ("training", "staff") if not priced(k) and not whole] + ([] if funds else ["funds"])
    differ = []
    for c in others:
        mine = first.get(c.get("for"))
        if "from" in c:
            if funds and c["from"] not in facts["funds"]:
                differ.append({"for": "funds", "from": c["from"], "kind": kinds[c["source"]]})
            cites.append(c)
        elif mine and "amount" in c and "amount" in mine and c["amount"] != mine["amount"]:
            differ.append({**figure(c), "kind": kinds[c["source"]]})
            cites.append(c)
    if differ:
        facts["others"] = differ
    if found := newest_contract(rec, *covers(r)):
        facts["contract"] = found[0]
        cites = [*cites, found[1]]
    # A price it paid once, or hopes to pay, isn't a cost for the year.
    given = bool(y and y.get("given") != "tbd") or any(first[k] and "amount" in first[k] for k in ("buy", "training", "staff"))
    full = not facts["missing"] and not whole and facts.get("yearly", {}).get("how") == "alone"
    # One figure for everything and nothing else the law asks for: no part of it is right.
    lumped = facts.get("yearly", {}).get("how") == "together" and not (funds or priced("training") or priced("staff"))
    return "met" if full else "incorrect" if lumped else "partial" if given else "not_met", facts, plain_cites(cites)


# --- how many more -------------------------------------------------------------

def policy_wants(m: str, rec: dict) -> tuple[str, dict, list[dict]]:
    """Whether the newest approved list with a model says how many of it the agency wants:
    (outcome, facts, cites). held: how many it says there are; together: how many models share that number."""
    a, ln = next((a, ln) for a in reversed(adopted_events(rec)) for ln in approved_lines(a, rec) if ln["type"] == m)
    if ln.get("quantity_sought") is not None:
        return "met", {"wants": ln["quantity_sought"]}, [cite_of(ln, a["sources"])]
    pool, lines = ln.get("quantity_together"), [x for x in approved_lines(a, rec) if x.get("owner") == ln.get("owner")]
    total = next((p.get("equipment_total") for p in rec.get("policy_versions", []) if p["id"] == a.get("policy_version")), None)
    shared = [x for x in lines if x.get("quantity_together") == pool] if pool else \
        lines if total and all(x.get("quantity") is None for x in lines) else []
    facts = {"held": pool or ln.get("quantity"), **({"theirs": True} if ln.get("owner") else {})}
    if shared:
        facts |= {"held": pool or total, "together": len(shared)}
    return "not_met", facts, [cite_of(ln, a["sources"])]


# Getting it for a while counts too: § 7071(a)(1)(C) has "including by borrowing or leasing" (decision trials_are_acquisition).
TRIED = {"trial", "demo"}
FOR_A_WHILE = TRIED | {"lease", "loan"}
GETTING = ORDERING | FOR_A_WHILE


def aircraft(ln: dict, catalog: dict) -> bool:
    """Whether a line is about drones, and not only their launch docks."""
    return {catalog[m]["kind"] for m in candidates(ln)} <= {"aircraft"}


def drones_in(e: dict, catalog: dict) -> dict:
    """How many of the agency's own drones an order or a plan is for. n: the number, or the smallest it can be if `least`,
    because a line gives none. models: how many of each, None where it doesn't say. blank: it gives no number and no model at all."""
    lines = e.get("equipment") or []
    own, n, models, least, blank, pools = [ln for ln in lines if not ln.get("owner") and aircraft(ln, catalog)], 0, {}, False, True, set()
    for ln in own:
        c, q, pool = candidates(ln), ln.get("quantity"), ln.get("quantity_together")
        if q == 0:
            continue
        if pool:
            n, q = n + (pool if pool not in pools else 0), None
            pools.add(pool)
        elif isinstance(q, int):
            n += q
        else:
            n, least = n + 1, True
        blank &= not (pool or c or isinstance(q, int))
        if len(c) == 1:
            models[c[0]] = models.get(c[0], 0) + q if isinstance(q, int) and models.get(c[0], 0) is not None else None
    if e.get("says") == "plans" and len(own) == len(lines) and e.get("total", 0 if lines else 1) > n:
        n, least, blank = e.get("total", 1), "total" not in e, "total" not in e  # its own total, or only that there is a plan
    return {"n": n, "models": models, **({"least": True} if least else {}), **({"blank": True} if blank and n else {})}


def own_meetings(rec: dict) -> list[dict]:
    """The meetings of the governing body itself: no committee, community meeting or other city's council."""
    body = rec["agency"]["governing_body"]["name"]
    return [m for m in rec.get("meetings", []) if m.get("type") not in ("committee", "community") and m.get("body", body) == body]


def on_agenda(rec: dict) -> dict:
    """Document -> the item it was filed under at a meeting of the governing body: the day, and what became of it if it
    didn't pass. (meeting, item) leads there too, for what only the minutes have."""
    out = {}
    for m in own_meetings(rec):
        for it in m.get("items", []):
            found = {"agenda": m["date"], **({"action": it["action"]} if "action" in it else {})}
            out |= {(m["id"], it["item"]): found, **{s: found for s in it.get("sources", [])}}
    return out


def steps_to_get(rec: dict, catalog: dict) -> list[dict]:
    """What shows that the agency got more drones of its own, or meant to, the surest first and then the newest. counts:
    got      an order, gift, lease, loan or trial, or a delivery with no order on file
    ordered  one that was called off later
    asked    any other paper that went to the governing body, whatever it decided: a plan, a price quote, a grant, an order
             still to come, a policy that says the agency wants more, a vote to buy. One step for each meeting that had it
    None     a paper like that which didn't
    start, end: the days it can have been. passed: the body voted for it. told: the body had it at a meeting. source, page:
    where to read it. The rest is in drones_in() and on_agenda()."""
    agenda, days = on_agenda(rec), {m["id"]: m["date"] for m in own_meetings(rec)}
    heard = {s["id"] for s in rec.get("sources", []) if s.get("meeting") in days} | set(agenda)
    voted = {a["policy_version"]: a["adopted"] for a in reversed(adopted_events(rec)) if a.get("policy_version")}
    wants = lambda p: [{**ln, "quantity": ln["quantity_sought"], "quantity_together": None} for ln in p.get("equipment_listed", []) if ln.get("quantity_sought")]
    papers = [*((e["kind"], e) for e in rec.get("equipment_events", []) if e["kind"] in SEEKING),
              *(("plan", q) for q in rec.get("equipment_counts", []) if q["says"] == "plans"),
              *(("vote", {**a, "equipment": a.get("equipment_approved"), "passed": a["adopted"]}) for a in purchase_votes(rec)),
              *(("policy", {**p, "equipment": wants(p), "passed": voted.get(p["id"])}) for p in rec.get("policy_versions", []))]
    out, order = [], ("got", "ordered", "asked", None)
    for kind, e in papers:
        what, due, sources, items = drones_in(e, catalog), e.get("date_basis") == "scheduled", e.get("sources") or [], {}
        if not what["n"] or not sources:
            continue  # nothing for itself
        wish = due or kind not in GETTING | {"delivery"}
        if wish and kind != "delivery":
            # The day of each meeting that had it -> the item, and the paper.
            items, at = {agenda[s]["agenda"]: (agenda[s], c) for c in sources if (s := c["source"]) in agenda}, (e.get("meeting"), e.get("item"))
            if day := e.get("passed"):
                items[day] = {"agenda": day, "passed": True}, sources[0]
            elif at[0] in days:
                items.setdefault(days[at[0]], (agenda.get(at, {"agenda": days[at[0]]}), sources[0]))
            if kind == "policy" and items:  # up to its first approval: when the same policy comes back a year later, its number is an old one
                items = {d: x for d, x in items.items() if d <= (e["passed"] or min(items))}
        for item, cite in items.values() or [({}, sources[0])]:
            on = item["agenda"] if item and kind not in SEEKING else e.get("date")
            if not on:
                continue
            counts = "asked" if item else None if wish else "ordered" if e.get("canceled") else "got"
            # A delivery had been ordered by then, and nobody knows when.
            start, end = (item["agenda"], item["agenda"]) if item else ("0001-01-01" if kind == "delivery" else earliest(e), last_day(on))
            out.append({"kind": kind, "date": on, **what, **({"counts": counts} if counts else {}), **resting([e]), **({"when": "due"} if due else rough(e)), **item,
                        **({"canceled": True} if e.get("canceled") else {}), **({"amount": e["amount"]} if what.get("blank") and e.get("amount") else {}),
                        **({"told": True} if any(c["source"] in heard for c in sources) else {}), **plain(cite), "start": start, "end": end})
    out.sort(key=lambda s: (s["end"], s["date"], s["kind"], s["source"]), reverse=True)
    out.sort(key=lambda s: order.index(s.get("counts")))
    # A delivery says something new only if no order on file can be the one it brought. A trial brings none to keep.
    brought = lambda s: any(x["start"] <= s["end"] and (not s["models"] or not x["models"] or set(s["models"]) & set(x["models"])) for x in out if x.get("counts") == "got" and x["kind"] in ORDERING | {"lease"})
    return [s for s in out if s["kind"] != "delivery" or not brought(s)]


def says_it_wants(r: dict, catalog: dict) -> dict:
    """What a yearly report says about getting more drones of the agency's own. n: how many. models: how many of each it names.
    others: more, with no model. no_number: models it wants and gives no number for. given: vague or na. silent: nothing of
    that. bought: it lists drones already bought. docks: launch docks it wants. theirs: the same about other agencies' plans,
    by owner."""
    name = lambda x: x["type"] or x["as_written"]  # a line that may be either of two models keeps its own words

    def most(rows):
        """Another paper on the same report, such as its staff report, says the same again. So numbers add up only inside one paper."""
        return max((sum(x["n"] for x in rows if x.get("source") == d) for d in {x.get("source") for x in rows}), default=0)

    def plan(rows):
        counted, given = [x for x in rows if isinstance(x.get("n"), int)], {x.get("given") for x in rows}
        named = [x for x in counted if x["n"] and candidates(x)]  # a 0 on each line says the same as "none"
        models = {k: most([x for x in named if name(x) == k]) for k in dict.fromkeys(map(name, named))}
        n = max(most(counted), sum(models.values()))
        out = {"n": n, "models": models, "others": n - sum(models.values()), "no_number": list(dict.fromkeys(name(x) for x in rows if isinstance(x.get("n"), str))),
               "given": next((g for g in ("vague", "na") if g in given), None), "bought": "bought" in given}
        return {k: v for k, v in out.items() if v or (k == "n" and counted)}

    lines = [{**ln, "n": ln["quantity_sought"], **(cite_of(ln, r["sources"]) or {})} for ln in r.get("equipment_reported", []) if ln.get("quantity_sought") is not None]
    rows = [*lines, *r.get("seeking", [])]
    facts = plan([x for x in rows if not x.get("owner") and aircraft(x, catalog)])
    if not {"n", "no_number", "given"} & set(facts):
        facts["silent"] = True
    if docks := plan([x for x in rows if not x.get("owner") and not aircraft(x, catalog)]).get("n"):
        facts["docks"] = docks
    # The law asks what the agency itself means to get (decision own_plans). Another agency's plan is shown, and isn't judged.
    if theirs := [{"owner": o, **plan([x for x in rows if x.get("owner") == o])} for o in dict.fromkeys(x["owner"] for x in rows if x.get("owner"))]:
        facts["theirs"] = theirs
    return facts


def within(s: dict, base: dict) -> bool:
    """Whether the drones a step is for can all be among those in base: model -> how many."""
    return bool(s["models"]) and all((k or 1) <= base.get(m, 0) for m, k in s["models"].items()) and s["n"] <= sum(base[m] for m in s["models"])


def proposed_none(r: dict, rec: dict) -> dict | None:
    """What the papers for the meeting a report went to say, if it's that the agency isn't proposing to buy any equipment:
    the day, and the words. A vote on a policy can skip the decision on cost then (bought_since), so that is where it's read."""
    on = meeting_date(rec, (r.get("submitted") or {}).get("meeting"))
    votes = {a["id"] for a in adopted_events(rec) if on and a["adopted"] == on}
    said = (c for x in rec.get("results", []) if x["element"] == "approval_findings" and (x.get("subject") or {}).get("id") in votes
            and (x.get("facts") or {}).get("C") == "not_needed" for c in x.get("evidence", []) if c.get("line") == "C" and c.get("quote"))
    return next(({"date": on, "cite": {k: c[k] for k in ("source", "page", "quote") if k in c}} for c in said), None)


def report_wants(r: dict, rec: dict, catalog: dict) -> tuple[str, dict, list[dict]] | None:
    """What a yearly report says about getting more drones, beside what the agency then ordered, or told its governing body
    it wanted: (outcome, facts, cites). None if nobody has read it for that.

    It answers for the year after the body had it (on; released: after it came out, if it never went there), or up to the
    day the body had the next one (next_on). If the body had a newer one by then, it's judged only by what it says (newer).
    says_it_wants() has the facts about the report itself.
    after: steps_to_get() in that time. unnamed: the models in one that the report doesn't name. maybe: it may have been
      before the report, or after that time (later, next). open: so it leaves the answer open.
    said_since: the next report says it wants what one of that same day was for, so it isn't in `after`.
    before: an order for the same number, placed between the time it covers and the day it was presented.
    earlier, blank: for one that says none or nothing, the newest paper since the last report that no order followed and that
      wasn't voted down, and an order since then with no number and no model.
    next_bought: how many the next report says were bought, if none or more than the orders on file. next_when: when some of
      them may have been, if that report covers more than the year after this one.
    next_has: models in it that this one doesn't name. next_more: only more drones (of) than this one lists (from).
    beyond: what shows that it wanted more, when the report names no model and that is more than it says: how many it then
      got, or the next report says it bought (next), or it told the body it wanted (asked), or it ordered.
    told_none: the papers for the vote of that same meeting say that it isn't proposing to buy any equipment. It doesn't
      change the answer, which is about the report.
    unsure: something here leaves the answer open."""
    had_on = lambda x: received(x, rec) or x.get("released")  # the day the body had it, which can be before the meeting
    lines, on = [ln for ln in r.get("equipment_reported", []) if ln.get("quantity_sought") is not None], had_on(r)
    if not on or not (lines or "seeking" in r):
        return None
    newer = [(d, x) for x in rec["annual_reports"] if x["year"] > r["year"] and (d := had_on(x))]
    late, by = any(d <= on for d, _ in newer), year_after(on).isoformat()
    until = min([by, *(d for d, _ in newer if d > on)])
    told = [(says_it_wants(x, catalog), x) for d, x in newer if d == until]  # what it says about plans by then
    facts, steps = says_it_wants(r, catalog), [] if late else steps_to_get(rec, catalog)
    facts |= {"on": on, **({} if (r.get("submitted") or {}).get("meeting") else {"released": True}), **({"newer": True} if late else {"next_on": until} if told else {})}
    if none_asked := proposed_none(r, rec):
        facts["told_none"] = none_asked
    # Where to read it: the report itself, then what the answer can rest on (with what that shows), then the rest.
    cites, proof, aside = [cite_of(ln, r["sources"]) for ln in lines] + plain_cites(r.get("seeking", [])) or r["sources"][:1], [], []
    shown = lambda s: {k: v for k, v in s.items() if k not in ("start", "end")}
    bought = lambda s: s.get("counts") == "got" and s["kind"] not in FOR_A_WHILE
    own = lambda x: [ln for ln in x.get("equipment_reported", []) if not ln.get("owner") and aircraft(ln, catalog)]
    named_in = lambda x: {m for ln in [*own(x), *x.get("seeking", [])] if (ln.get("quantity_sought") or ln.get("n")) and not ln.get("owner") for m in candidates(ln)}
    holds = lambda x: [ln for ln in own(x) if not sought_only(ln)]
    known, no_number = named_in(r), float("inf")

    def listed(x):
        out = Counter()
        for ln in holds(x):
            out.update({m: ln["quantity"] if isinstance(ln.get("quantity"), int) else no_number for m in candidates(ln)})
        return out

    has = listed(r)

    def in_list(s):
        """Whether the report's list can have a step's drones in it. They have to be new there since the last report from before that step."""
        older = [x for x in rec["annual_reports"] if x["year"] < r["year"] and "equipment_reported" in x and (had_on(x) or "9999") < s["start"]]
        had = listed(max(older, key=lambda x: x["year"])) if older else Counter()
        return within(s, {m: n if had[m] == no_number else n - had[m] for m, n in has.items()})

    # --- up to the next one
    first = lambda s: s["end"] if s["kind"] == "delivery" else s["start"]  # nobody knows when a delivery was ordered
    said_since = lambda s: first(s) == until and any((s["models"] and set(s["models"]) <= named_in(x)) or s["n"] <= w.get("others", 0) for w, x in told)
    after, came, papers = [], Counter(), Counter()  # model -> how many it then got, and the most that one other paper is for
    for s in steps:
        if s["end"] < on or first(s) > until:
            continue
        if said_since(s):
            facts |= {"said_since": True} if s.get("counts") else {}
            continue
        got, sure = s.get("counts") == "got", on <= s["start"] and s["end"] <= until
        if (s["start"] < on or (got and s["date"] == on)) and in_list(s):
            continue  # the report lists them, so the agency had them by then
        if not got and within(s, came | papers):
            continue  # an order or a newer paper is for the same drones
        if sure:
            each = Counter({m: k or 1 for m, k in s["models"].items()})
            came, papers = (came + each, papers) if got else (came, papers | each)
        unnamed = {m: k for m, k in s["models"].items() if m not in known} if known else {}
        more = any(k and k > facts.get("models", {}).get(m, k) for m, k in s["models"].items() if m in known)
        if (s.get("counts") in ("got", "ordered") and not s.get("blank")) or not known or unnamed or more:
            step = {**shown(s), **({"unnamed": unnamed} if unnamed else {}), **({"same_day": True} if s["date"] == on and "when" not in s else {}),
                    **({} if sure else {"maybe": "before" if s["start"] < on else "next" if told else "later"})}
            if s.get("counts") and (unnamed or not known):
                if {"maybe", "blank"} & set(step):
                    step["open"] = True  # it may show more, with no telling when or what
                proof.append((None if "open" in step else s["counts"], plain(s)))
            else:
                aside.append(plain(s))
            after.append(step)
    if after:
        facts["after"] = sorted(after, key=lambda x: (x["date"], "canceled" not in x))  # an order that was called off comes before the one in its place
    elif facts.get("others"):
        # An order placed after the time it covers, and before it was presented, can say which models.
        for s in steps:
            if s.get("counts") == "got" and covers(r)[1] <= s["start"] and s["end"] < on and s["n"] == facts["others"] and s["models"]:
                facts["before"] = shown(s)
                aside.append(plain(s))

    # --- the next report, if it covers any of that year
    vague = facts.get("given") == "vague" or "no_number" in facts  # it wants more, and doesn't say how many
    none = not (known or vague or facts.get("n"))  # it says none, or nothing
    later = None if late else next((x for x in sorted(rec["annual_reports"], key=lambda x: x["year"]) if x["year"] > r["year"] and covers(x)[0] <= by and covers(x)[1] >= on), None)
    if later:
        (start, end), said = covers(later), (later.get("bought") or {}).get("n")
        # The orders on file that can be what came by then. One from before this report counts too, unless the report lists its drones.
        ours = sum(s["n"] for s in steps if bought(s) and covers(r)[0] <= s["start"] and s["end"] <= end and not (s["end"] < on and in_list(s)))
        # Its number is for all of the time it covers. It proves something about that year only if all of that time is in it.
        when = [w for w, outside in (("before", start < on), ("later", end > by)) if outside]
        if isinstance(said, int) and (not said or said > ours):
            facts |= {"next_bought": said, **({"next_when": when} if said and when else {})}
            proof.append(("next", plain(later["bought"])))
        # A model there isn't new if this report or an older record has it, or a paper on file is for it. A trial that was over by then explains nothing.
        explained = known | set(has) | {m for a in after if a.get("counts") == "asked" for m in a["models"]} | \
            {m for s in steps if s.get("counts") == "got" and s["start"] <= (had_on(later) or end) and (s["kind"] not in TRIED or s["end"] >= on) for m in s["models"]} | \
            {s["models"][0] for s in sightings(rec) if s["what"] in HELD - TRIED and s["matched"] and not s.get("owner") and last_day(s["date"]) < on}
        # If it says that none were bought in all the time since, a longer list is no sign of new drones. One of the two lists is wrong.
        grew = not (said == 0 and start <= on)
        new = [ln for ln in holds(later) if grew and ln["type"] and ln["type"] not in explained and isinstance(ln.get("quantity"), int)]
        count = lambda x: sum(ln["quantity"] if isinstance(ln.get("quantity"), int) else float("nan") for ln in holds(x))
        if new and all(candidates(ln) for ln in holds(r)):
            facts["next_has"] = {m: sum(ln["quantity"] for ln in new if ln["type"] == m) for m in dict.fromkeys(ln["type"] for ln in new)}
            proof += [("next_has", cite_of(ln, later["sources"])) for ln in new]
        elif none and grew and later.get("equipment_reported") and count(later) - count(r) > max(ours, said or 0):
            facts["next_more"] = {"of": count(later), "from": count(r)}
            proof.append(("next_more", cite_of(holds(later)[0], later["sources"])))

    # --- and since the report before it
    last = max((d for x in rec["annual_reports"] if x["year"] < r["year"] and (d := had_on(x)) and d < on), default=LAW_IN_FORCE)
    since = [s for s in steps if last <= s["start"] and s["end"] < on] if none else []
    over = lambda s: any((bought(x) or x.get("action") == "voted_down") and s["start"] <= x["end"] and (not s["models"] or set(s["models"]) & set(x["models"])) for x in since)
    for key, found in (("earlier", [s for s in since if s.get("counts") in ("asked", None) and not over(s) and not in_list(s)]),
                       ("blank", [s for s in since if s.get("counts") == "got" and s.get("blank")])):
        if found:
            newest = max(found, key=lambda s: s["end"])
            facts[key] = shown(newest)
            aside.append(plain(newest))

    # --- the answer. The law asks for the number of each type, so one with no model doesn't answer it (decision type_is_model).
    wants, models, sure = facts.get("n", 0), facts.get("models"), [a for a in after if a.get("counts") and not {"maybe", "blank"} & set(a)]
    if not known and not vague:
        # Two papers can be for the same drones, and so can a paper and an order, or a trial and the order after it. So only orders add up.
        those = lambda how: [a["n"] for a in sure if a["counts"] == how] or [0]
        shows = {"next": 0 if "next_when" in facts else facts.get("next_bought", 0), "got": max(sum(a["n"] for a in sure if bought(a)), *those("got")), "asked": max(those("asked")), "ordered": max(those("ordered"))}
        if how := next((k for k in shows if shows[k] > wants), None):
            facts["beyond"] = {how: shows[how], **({"least": True} if any(a.get("least") for a in sure if a["counts"] == how) else {})}
            proof.sort(key=lambda p: p[0] != how)
    if "beyond" in facts or (vague and not wants):
        outcome = "not_met"
    elif wants and not models:
        outcome = "incorrect"
    elif models:
        outcome = "partial" if vague or {"others", "next_has"} & set(facts) or any(a.get("unnamed") for a in sure) else "met"
    else:  # one that says nothing only had to say so if the agency had a plan
        outcome = "not_applicable" if "silent" in facts else "met"
    doubt = any(a.get("open") for a in after) or (none and {"blank", "next_has", "next_more", "next_when"} & set(facts))
    if outcome in ("met", "not_applicable") and (doubt or ("silent" in facts and {"after", "earlier"} & set(facts))):
        outcome, facts["unsure"] = "indeterminate", True
    return outcome, facts, plain_cites([*cites, *(c for _, c in proof), *([none_asked["cite"]] if none_asked else []), *aside])


# --- what a report covers and leaves out ---------------------------------------

def covers(r: dict) -> tuple[str, str]:
    """The first and last day a report covers: its own dates, else its calendar year."""
    p = r.get("period") or {"from": f"{r['year']}-01-01", "to": f"{r['year']}-12-31"}
    return p["from"], p["to"]


def timing(g: dict) -> dict:
    """The facts of one report_gaps or renewal_gaps entry. skipped: the calendar years with none, if it was late."""
    late = g["date"] > g["due"]
    years = [str(y) for y in range(int(g["last"][:4]) + 1, int(g["date"][:4]))] if late and g["due"].endswith("-12-31") else []
    return {"on": g["date"], **{k: g[k] for k in ("days", "since", "last", "due")}, **({"late": days(g["due"], g["date"])} if late else {}),
            **({"skipped": years} if years else {})}


def owed_models(r: dict, rec: dict) -> dict[str, dict]:
    """Model -> its line on the approved list, for the models a report has to cover (decision
    report_each_approved_model): approved by the end of the time it covers, still on the list
    when the governing body took it up, and not gotten rid of by then. (The body can have had the report
    before that day, and drop a model from the list at the same meeting.)"""
    end = covers(r)[1]
    on = max(end, report_date(r, rec) or end)
    now = {m for m, _ in policy_list(rec, on)}
    gone = {m for e in rec.get("equipment_events", []) if e["kind"] in ("disposal", "transfer_out") and earliest(e) <= on
            for ln in e.get("equipment", []) for m in candidates(ln)}
    return {m: ln for (m, _), ln in policy_list(rec, end).items() if ln["type"] and m in now and m not in gone}


def left_out(r: dict, owed: dict[str, dict]) -> tuple[dict, list[dict]]:
    """The models owed that no line of a report names or might be, and the lines that name only
    a kind of equipment. The law asks for the numbers on each type, so such a line covers none
    of them."""
    named = {m for ln in r["equipment_reported"] for m in candidates(ln)}
    gone = {m: ln for m, ln in owed.items() if m not in named}
    owners = {ln.get("owner") for ln in gone.values()}
    return gone, [ln for ln in r["equipment_reported"] if not candidates(ln) and ln.get("owner") in owners]


def other_name(r: dict, rec: dict, gone: dict, catalog: dict, peers: dict) -> dict[str, dict]:
    """The models a report leaves out that it may list under a wrong name: a model of the same line (a DJI
    Mavic for a DJI Mavic) that isn't approved, in the same number as the approved list has of the one left
    out. Two or more, since one drone matches any other one. {model: {as_written, n, list, peer, cites}};
    peer: the report of another agency in the same county for the year that puts both names on one line, in that number."""
    on, line_of, out = report_date(r, rec) or covers(r)[1], lambda m: (catalog[m]["manufacturer"], catalog[m]["model"].split()[0]), {}
    listed = policy_list(rec, on)
    day = max((a["adopted"] for a in adopted_events(rec) if a["adopted"] <= on), default=None)
    for m, gap in gone.items():
        want = listed.get((m, gap.get("owner")), gap)
        n = want.get("quantity")
        same = [ln for ln in r["equipment_reported"] if ln["type"] and ln.get("owner") == gap.get("owner") and ln.get("quantity") == n
                and (ln["type"], ln.get("owner")) not in listed and line_of(ln["type"]) == line_of(m)]
        if not isinstance(n, int) or n < 2 or len(same) != 1:
            continue
        ln = same[0]
        both = next(({"name": p["name"], "as_written": x["as_written"], **x["cite"], "source": peer_source(p, x["cite"]["source"])}
                     for p in peers.values() if p.get("county") == rec.get("agency", {}).get("county") for x in p.get("either", []) if x["year"] == r["year"] and x["n"] == n and {m, ln["type"]} <= set(x["types"])), None)
        out[m] = {"as_written": ln["as_written"], "n": n, "list": day, **({"peer": both} if both else {}),
                  "cites": [cite_of(want), *([{k: both[k] for k in ("source", "page") if k in both}] if both else [])]}
    return out


def off_list(r: dict, rec: dict) -> list[str]:
    """The agency's own models a report names that no approved list had by the end of the time it
    covers. One may be an approved drone under another name, so a reader needs to see it."""
    listed = {m for a in adopted_events(rec) if a["adopted"] <= covers(r)[1] for ln in approved_lines(a, rec) for m in candidates(ln)}
    return list(dict.fromkeys(ln["type"] for ln in r["equipment_reported"]
                              if ln["type"] and ln["type"] not in listed and not ln.get("owner") and not sought_only(ln)))


def relisted(r: dict, rec: dict, gone: dict) -> str | None:
    """The day a list adopted after the time a report covers, and by the day it reached the
    governing body, still had every model it leaves out."""
    end, on = covers(r)[1], report_date(r, rec) or ""
    return next((a["adopted"] for a in reversed(adopted_events(rec)) if end < a["adopted"] <= on
                 and set(gone) <= {ln["type"] for ln in approved_lines(a, rec)}), None)


def unreported(r: dict, rec: dict, seen: list[dict]) -> tuple[dict, dict, dict]:
    """Models other records name that a report doesn't list, each with the record:
    held during the report's year; under a purchase from the year before, so due by then
    though nothing shows it arrived; and, for the latest report, held since."""
    listed = {m for ln in r.get("equipment_reported", []) if not sought_only(ln) for m in candidates(ln)}
    start, end = covers(r)
    before = f"{int(start[:4]) - 1}{start[4:]}"
    out = [s for s in seen if len(s["models"]) == 1 and s["models"][0] not in listed]

    def pick(rows):
        got: dict[str, dict] = {}
        for s in rows:
            got.setdefault(s["models"][0], s)
        return got

    gone = pick(s for s in out if s["what"] in HOLDING and s.get("since", first_day(s["date"])) >= start and last_day(s["date"]) <= end)
    ordered = pick(s for s in out if s["what"] in ORDERING and s["models"][0] not in gone
                   and before <= first_day(s["date"]) < start)
    on = report_date(r, rec)
    latest = on and r["year"] == max(x["year"] for x in rec["annual_reports"])
    newer = pick(s for s in out if latest and s["what"] in HOLDING and s.get("since", first_day(s["date"])) > on)
    return gone, ordered, newer


def combine(oks) -> str:
    """One outcome for several models' True / False / VOTED / THEIRS / None."""
    oks = list(oks)
    if VOTED in oks and set(oks) <= {VOTED, False}:
        return "incorrect"  # there was a vote, and not the one the law asks for
    if all(x is True for x in oks):
        return "met"
    if set(oks) == {True, None}:
        return "indeterminate"  # nothing shows a problem with the others
    if any(oks) or {False, None} <= set(oks):
        return "partial"  # not "No" while one of them may have been approved
    return "not_met" if False in oks else "indeterminate"


def latest(rec: dict, readings: list[dict]) -> tuple[list[dict], list[str]]:
    """What each document was read to say (its `readings`), narrowed to what holds now, and what is
    left to read. The latest document wins, whatever order they were added in, so an older one that
    turns up slots in behind the newer. For a model, that is the last approved policy that lists it:
    an answer read in the policy before that one isn't carried over, and the point is unchecked until
    someone reads the new policy. One that rests on a posted policy having no vote stops holding once
    there is a vote or a newer text."""
    day = {s["id"]: s.get("date", "") for s in [*rec.get("sources", []), *rec.get("searches", [])]}
    policies = {p["id"]: p for p in rec.get("policy_versions", [])}
    lists: dict[str, tuple[str, set]] = {}  # model -> when the last policy listing it was approved, and the documents that have that policy
    for a in adopted_events(rec):
        p = policies.get(a.get("policy_version"), {})
        for ln in p.get("equipment_listed", []):
            for m in candidates(ln):
                lists[m] = (a["adopted"], {c["source"] for c in p["sources"]})
    unvoted = (newest_without_vote(rec) or {}).get("id")
    held: dict[tuple, dict] = {}
    passed: dict[tuple, str] = {}
    for r in sorted(readings, key=lambda r: (day.get(r["read_in"], ""), r["read_in"])):
        m, key = (r.get("subject") or {}).get("type"), result_key(r)
        if m in lists and "id" not in r["subject"] and r["read_in"] not in lists[m][1]:
            passed[key] = f"the policy approved {us_date(lists[m][0])} lists the {m}, and was last read for this in {r['read_in']}"
        elif r.get("assumes_no_vote_on", unvoted) != unvoted:
            passed[key] = f"{r['assumes_no_vote_on']} was the newest posted policy and had no vote when {r['read_in']} was read. That changed"
        else:
            held[key] = r
    return list(held.values()), [f"{' '.join(str(x) for x in k if x is not None)}: {why}" for k, why in sorted(passed.items(), key=str) if k not in held]


def merged(a: dict, b: dict) -> dict:
    """Facts with a person's on top. A fact that is itself a set of facts, such as one per model, keeps
    the ones the person said nothing about."""
    return {**a, **{k: {**a[k], **v} if isinstance(v, dict) and isinstance(a.get(k), dict) and not odd(v) else v for k, v in b.items()}}


def added(r: dict, more: dict) -> dict:
    """A calculated finding with what a person added to it: facts of their own, extra lines, more
    evidence. One that overrules it (`overrides`) sets the outcome and, if it gives any, the evidence."""
    over = more.get("overrides")
    cites = more.get("evidence") or r.get("evidence", []) if over else quoted_cites([*r.get("evidence", []), *more.get("evidence", [])])
    return {**{k: v for k, v in r.items() if not (over and k in ("calculated", "searches"))},
            **{k: v for k, v in more.items() if k not in ("facts", "evidence")},
            **({"facts": merged(r.get("facts", {}), more.get("facts", {}))} if "facts" in r or "facts" in more else {}),
            **({"evidence": cites} if cites else {})}


# --- the document behind each thing a table names ---------------------------------------

def policy_page(v: dict, rec: dict, part: str | None = None) -> dict:
    """The page to open for a policy version: where its compared text starts (of its list, if only
    that part is compared), else the first page on file of the council's copy, or of the newest one."""
    if where := v.get("text"):
        return {"source": where["source"], "page": where["pages"][-1 if part == "equipment_list" else 0][0]}
    rank = {s["id"]: ("meeting" in s, last_day(s.get("date") or "0000")) for s in rec["sources"]}
    best = max(rank[c["source"]] for c in v["sources"])
    return min((c for c in v["sources"] if rank[c["source"]] == best), key=lambda c: c.get("page") or 0)


def finder(rec: dict) -> Callable[[str, str, str], dict | None]:
    """Where to read each thing a finding's table names, given its kind, its day and what it is of:
    {source, page}, or None if nothing on file shows it. The kinds, which wording.link() uses:

    policy  the one approved that day: where it lists the model (its list, if it leaves that out),
            or its first page
    vote    the governing body's meeting, at the item for that policy, purchase, renewal or report.
            For a report sent to it outside a meeting, what says so
    report  the yearly report that reached the body that day
    order   a contract, order, price quote or donation, at the model, or at what it costs a year
            (of: cost). plan, count: a record of what it wants or has. ordinance: its text
    copy    a saved copy of the agency's page
    draft   what shows a draft policy was public by then (of: how we know). public: the same for a report
    file    a report on the agency's website, by the day the file was made
    held    a community meeting
    cite    a document and page the facts give"""
    src, meetings = {s["id"]: s for s in rec.get("sources", [])}, rec.get("meetings", [])
    body, reports = rec["agency"]["governing_body"]["name"], rec.get("annual_reports", [])
    line = lambda lines, model, else_: next((cite_of(ln, else_) for ln in lines if model and model in candidates(ln)), None)

    def policy(on, model):
        a = next((a for a in adopted_events(rec) if a["adopted"] == on), None)
        v = a and next((v for v in rec.get("policy_versions", []) if v["id"] == a.get("policy_version")), None)
        lines = approved_lines(a, rec) if a and model else []
        return a and (line(lines, model, a["sources"]) or (cite_of(lines[0], a["sources"]) if lines else policy_page(v, rec) if v else a["sources"][0]))

    def vote(on, of):
        m = next((m for m in meetings if m["date"] == on and m["body"] == body), None)
        if not m:
            return next((r["said_by"]["sent"] for r in reports if r.get("sent") == on), None) if of == "report" else None
        taken_up = {"policy": [h for a in adopted_events(rec) for h in a.get("hearings", [])], "renewal": rec.get("renewal_events", []),
                    "buy": [h for a in purchase_votes(rec) for h in a.get("hearings", [])], "report": [r["submitted"] for r in reports if r.get("submitted")]}
        bought = {c["source"] for e in rec.get("equipment_events", []) if e.get("meeting") == m["id"] for c in e["sources"]} if of == "buy" else set()
        items = m.get("items", [])
        item = next((it for it in items if any(x["meeting"] == m["id"] and x.get("item") == it["item"] for x in taken_up.get(of, []))
                     or bought & set(it.get("sources", []))), items[0] if len(items) == 1 else {})
        papers = [*m.get("sources", []), *item.get("sources", [])]
        return next(iter(minutes_of(rec, m, item.get("item"))), {"source": papers[0]} if papers else None)

    def report(on, _):
        r = next((r for r in reports if on in (received(r, rec), report_date(r, rec))), None)
        own = [c for c in (r or {}).get("sources", []) if src[c["source"]]["kind"] == "annual_report"]
        return min(own, key=lambda c: (not src[c["source"]].get("meeting"), c.get("page") or 0), default=None)

    def record(rows):
        def on_day(on, of):
            e = next((e for e in rows if e["date"] == on), None)
            pay = (e or {}).get("payments") or {}
            return e and (pay if of == "cost" and "source" in pay else line(e.get("equipment", []), of, e["sources"]) or e["sources"][0])
        return on_day

    def ordinance(on, _):
        return next(({"source": s["id"]} for s in src.values() if s["kind"] == "ordinance" and s.get("date") == on), None) or vote(on, "policy")

    def copy(on, _):
        that_day = [s for s in src.values() if s.get("date") == on and s["kind"] == "web_capture"]
        return next(({"source": s["id"]} for s in sorted(that_day, key=lambda s: not {"reports_linked", "reports_not_linked"} & set(s))), None)

    def draft(on, how):
        return next((p for a in rec.get("approval_events", []) for p in a.get("posted", []) if p["on"] == on and how in ("", p["how"])), None)

    def public(on, _):
        found = [f for r in reports if (f := made_public(r, rec))]
        return next((c for f, c in found if f["on"] == on), None)

    def file(on, _):
        return next((c for r in reports if (found := web_copy(r, rec)) and found[1] == on for c in found[:1]), None)

    def cite(source, page):
        return {"source": source, **({"page": int(page) if page.isdigit() else page} if page else {})}

    def held(on, _):
        m = next((m for m in meetings if m["date"] == on and m["body"] != body), {})
        return next((c for c in (*minutes_of(rec, m), *m.get("notice", []))), None)

    said = rec.get("equipment_counts", [])
    find = {"policy": policy, "vote": vote, "report": report, "copy": copy, "draft": draft, "public": public, "file": file, "held": held,
            "cite": cite, "ordinance": ordinance,
            "order": record(rec.get("equipment_events", [])), "plan": record([q for q in said if q["says"] == "plans"]),
            "count": record([q for q in said if q["says"] != "plans"])}
    return lambda kind, on, of: (c := find[kind](on, of)) and plain(c)


def findings(rec: dict, **kw) -> list[dict]:
    """The typed findings and the calculated ones, with what a person added to those or overruled.
    Each gets its table from its facts (ab481_wording.py)."""
    typed = {result_key(r): r for r in rec.get("results", [])}
    more = {result_key(r): r for r in rec.get("additions", [])}
    calc = {result_key(r): r for r in calculate(rec, **kw)}
    names = Names({m: model_name(m, kw["catalog"]) for m in kw["catalog"]}, rec["agency"]["governing_body"]["name"], finder(rec))
    # A person's answer in place of a calculated one holds as long as the documents still give the
    # answer it replaced. Once a new document changes that, the calculated one is back.
    typed = {k: r for k, r in typed.items() if not r.get("overrides") or (k in calc and calc[k]["outcome"] == r["overrides"])}
    out = [added(calc[k], r) if r.get("overrides") else r for k, r in typed.items()]
    out += [added(r, more[k]) if k in more else r for k, r in calc.items() if k not in typed]
    return [worded(bought_since(r, rec, kw["grades"]), names) for r in out]


def override_errors(rec: dict, **kw) -> list[str]:
    """A typed answer on a point the documents settle has to say which calculated answer it
    replaces (`overrides`), and be a different one. An addition has to have a finding to add to."""
    done = {result_key(r): r["outcome"] for r in calculate(rec, **kw)}
    name = lambda r: f"result {' '.join(str(x) for x in result_key(r) if x is not None)}"
    out = [f"{name(r)}: adds to a finding, but nothing is calculated for it" for r in rec.get("additions", []) if result_key(r) not in done]
    for r in rec.get("results", []):
        if result_key(r) in done and not r.get("overrides"):
            out.append(f"{name(r)}: this is calculated from the documents. Remove it, or if it's wrong, put the right answer in findings/ with overrides")
        elif result_key(r) not in done and r.get("overrides"):
            out.append(f"{name(r)}: has overrides, but nothing is calculated for it")
        elif r.get("overrides") == r["outcome"]:
            out.append(f"{name(r)}: has overrides, but the calculated answer is the same. Leave out overrides and outcome, so it only adds to that")
    return out


def lapsed(rec: dict, **kw) -> list[str]:
    """The answers put in place of a calculated one that no longer apply, since the documents now give another."""
    done = {result_key(r): r["outcome"] for r in calculate(rec, **kw)}
    return [f"{' '.join(str(x) for x in k if x is not None)}: {r['outcome']} was put in place of {r['overrides']}, and the documents now say {done[k]}"
            for r in rec.get("results", []) if r.get("overrides") and done.get(k := result_key(r), r["overrides"]) != r["overrides"]]


def cited_sources(obj, known) -> list[str]:
    """Every source id in a piece of data, in order of first use: the documents a
    view built from that data rests on."""
    out: dict[str, None] = {}

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o in known:
            out[o] = None
    walk(obj)
    return list(out)
