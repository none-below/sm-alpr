#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
The one place that turns AB 481 facts into words for the page.

A finding holds facts: numbers, dates, model ids. Here each one becomes a line of the finding's
table: a label, what the documents give, and whether that is what the law asks for. So a new
document changes the facts and the page follows, and wording can be changed here for every
agency at once. Nothing written here is stored.

TABLES maps a rubric element to the function that lays out its facts, for the ones
ab481_findings.py works out. It gets the facts and a Names, and returns the lines and a short name
for each gap, so "partly" can say how many there are. It may only use what the facts hold. If a
line needs something more, add it to the facts.

The facts a person types have their words in assets/ab481/wording.json: which facts a finding
can hold, what each can be, and how the page says it. typed_lines() reads that map.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

# Element id -> fact -> how it reads.
TYPED = json.loads((Path(__file__).resolve().parent.parent / "assets/ab481/wording.json").read_text())["elements"]

# What a document of each kind is called in a sentence (rubric evidence_kinds).
A_DOCUMENT = {
    "staff_report": "a staff report", "council_item": "a staff report", "minutes": "minutes", "policy": "a policy",
    "purchase_record": "a price quote", "contract": "a contract", "pra_response": "a released record",
    "agency_page": "a department publication", "web_capture": "the department's website", "flight_log": "a flight log",
    "meeting_video": "a meeting video",
}


@dataclass
class Names:
    """What facts leave as ids: model names, what the governing body is called, and where to read
    a thing a line names (find, given the kind, day and `of` of a link)."""
    models: dict = field(default_factory=dict)
    body: str = "governing body"
    find: Callable[[str, str, str], dict | None] = lambda kind, on, of: None

    def model(self, m: str) -> str:
        return self.models.get(m, m)


def series(names, joiner="and") -> str:
    a = list(names)
    return f" {joiner} ".join(a) if len(a) < 3 else f"{', '.join(a[:-1])} {joiner} {a[-1]}"


def us_date(d: str) -> str:
    y, *rest = d.split("-")
    return "/".join([str(int(x)) for x in rest] + [y])


def of_day(x: dict) -> str:
    """The day of an order, after its kind: "of 7/9/2025", "by 9/2025" for the latest it could be, "about 11/2024" for a rough one."""
    return f"{x.get('when', 'of')} {us_date(x['date'])}"


# A thing a line names that has a document of its own (a policy, a vote, a contract) carries its kind
# and day between these marks. worded() takes them off and has the page link the words to the document.
MARKED = re.compile("\ue000([^\ue001]*)\ue001([^\ue002]*)\ue002")


def link(kind: str, on: str, words: str | None = None, of: str = "") -> str:
    """Words that name something on record (kinds: ab481_findings.finder), its day if none are given.
    of: what a vote was on, or the model a line is about if it isn't the finding's own."""
    return f"\ue000{kind}|{on}|{of}\ue001{words or us_date(on)}\ue002"


def link_to(c: dict, words: str) -> str:
    """Words that open the document the facts themselves point to: {source, page}, if they do."""
    return link("cite", c["source"], words, str(c.get("page", ""))) if "source" in c else words


def unmarked(s: str) -> str:
    return MARKED.sub(lambda m: m[2], s)


def linked(row: dict, find: Callable[[str, str, str], dict | None], model: str = "") -> dict:
    """A line with its marks taken off, and `links`: the words in it that open a document.
    model: the one the finding is about."""
    links = []
    for part in ("label", "says"):
        for m in MARKED.finditer(row[part]):
            kind, on, of = m[1].split("|")
            if doc := find(kind, on, of or (model if kind == "policy" else "")):
                links.append({"in": part, "at": len(unmarked(row[part][:m.start()])), "text": m[2], **doc})
    return {**row, "label": unmarked(row["label"]), "says": unmarked(row["says"]), **({"links": links} if links else {})}


def drones(n: int) -> str:
    return "no drones" if n == 0 else f"{n} drone{'' if n == 1 else 's'}"


def _row(label: str, says: str, ok: bool | str | None = None, basis: str | None = None) -> dict:
    """One line of a finding's table. ok: whether that is what the law asks for, "unclear" if it can be
    read either way, None for a figure to compare with. basis: whether a figure rests on a record, such
    as a contract, or on what the agency says (ab481_findings.RECORD_KINDS)."""
    return {"label": label, "says": says, **({} if ok is None else {"ok": ok}), **({"basis": basis} if basis else {})}


def odd(v) -> bool:
    """Whether a fact is an odd case, that has words to show in place of its value."""
    return isinstance(v, dict) and "text" in v


def told(label: str, v: dict) -> dict:
    """The line for an odd case: its own words. right: whether it is what the law asks for.
    source, page: the document it is about, which its label opens."""
    return _row(link_to(v, label), v["text"], v.get("right"))


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def by_model(models: dict, names: Names) -> str:
    """ "3 Acme A, and the Acme B, with no number" for {a: 3, b: None}."""
    some, rest = [f"{n} {names.model(m)}" for m, n in models.items() if n is not None], [m for m, n in models.items() if n is None]
    return ", and ".join([*([series(some)] if some else []), *([f"the {all_of(rest, names)}, with no number"] if rest else [])])


def all_of(ms, names: Names, joiner="and") -> str:
    return series(map(names.model, ms), joiner)


# --- a model's approval ----------------------------------------------------------

# The part of a policy each question about a model reads, for text written for all the drones at once.
PART = {"policy_authorized_uses": "uses", "policy_legal_rules": "rules", "policy_training": "training",
        "policy_lifespan": "lifespan", "policy_fiscal_impact": "costs"}


def not_in_policy(element: str, f: dict, names: Names) -> tuple[list[dict], list[str]]:
    """Any question about what the policy says of a model it doesn't list."""
    rows = [_row("Listed in the approved policy", "no", False)]
    wide = f.get("class_wide")
    if wide and PART.get(element) in wide["parts"]:
        rows.append(_row(f"Its text for all “{wide['written_for']}”", "covers this point, and the agency may say that's enough"))
    return rows, ["not in the approved policy"]


def approved_model(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps, label = [], [], "On an approved list"
    if odd(f.get("listed")):
        rows.append(told(label, f["listed"]))
    elif f["listed"] == "unsearched":
        rows.append(_row(label, f"none on file, and the {names.body}'s records haven't been fully searched", "unclear"))
    elif f["listed"] == "no":
        rows.append(_row(label, "no", None if f.get("only_wanted") else False))
        to = (f.get("vote") or {}).get("to")
        gaps += [] if f.get("only_wanted") else ["not added to the policy, only named in a vote to buy" if to == "buy" else "not added to the policy, only named in a yearly report that was voted on" if to else "not on an approved list"]
    else:
        rows.append(_row(label, f"since {link('policy', f['on'])}", True))
    if f.get("owner"):
        rows.append(_row("Listed as belonging to", f["owner"]))
    if f.get("dropped"):
        rows.append(_row("Not on the newer list of", link("policy", f["dropped"])))
    if v := f.get("vote"):
        if v["to"] == "buy":
            rows.append(_row(link("vote", v["on"], f"Vote to buy, {us_date(v['on'])}", "buy"), f"by {v['instrument'].replace('_', ' ')}. The staff report said this law covers the "
                             "purchase, but the vote didn't add this model to the policy.", False))
        elif v["to"] == "keep_using":
            rows.append(_row(link("vote", v["on"], f"Vote on the yearly report, {us_date(v['on'])}", "report"), f"the {names.body} had a yearly report that lists this model, and voted to let the agency keep using its equipment. The vote didn't add this model to the policy.", None if f.get("only_wanted") else False))
        else:
            rows.append(_row(link("vote", v["on"], f"Vote to renew, {us_date(v['on'])}", "renewal"), f"the {names.body} had a yearly report that lists this model when it voted. The vote didn't add this model to the policy.", None if f.get("only_wanted") else False))
        if "had" in v:
            rows.append(_row("Listed there as", f"equipment {v.get('owner', 'the agency')} {'already had' if v['had'] else 'wanted to buy'}"))
    if "list" in f:
        rows.append(_row("The approved lists have" if f.get("lists_changed") else "The approved list has", all_of(f["list"], names) if f["list"] else
                         f"no model named, only {series(f['unnamed'])}" if f.get("unnamed") else "no equipment that we found"))
    if f.get("only_wanted"):
        rows.append(_row("Our records", ("show an order that was canceled, and not that it has any" if f["only_wanted"] == "canceled" else "only show that the agency wants it, not that it has it or ordered it") + ". Approval has to come first."))
    if f.get("as_written"):
        rows.append(_row("Named only as", f"“{f['as_written']}”, with no model number"))
    return rows, gaps


# Why a record that isn't a purchase still needs approval first.
COUNTS_AS = {
    "quote": "asking for or answering a “proposal” to buy, as well as buying. It doesn't use the word “quote”. We read a price quote as a proposal.", "rfp": "asking for proposals to buy, as well as buying",
    "grant": "asking for money for it, as well as buying", "donation": "taking a donation for it, as well as buying",
    "trial": "a trial too, as we read it", "demo": "a demonstration too, as we read it",
}


def policy_then(p: dict, names: Names) -> dict:
    """Which approved policy was in force on the day. There can be several over the years, and
    what counts is the one approved by then, not today's."""
    if not p["approved"]:
        return _row("Policy in force", "none approved yet" + (f". The first was {link('policy', p['first'], 'approved ' + us_date(p['first']))}" if p.get("first") else ""))
    return _row("Policy in force", ("none yet, or " if p.get("none_yet") else "") + series((link("policy", x["on"], f"{x.get('name', 'the one')}{',' if 'name' in x else ''} approved {us_date(x['on'])}") for x in p["approved"]), "or"))


def voted_without_it(to: str, on: str, names: Names) -> str:
    """The vote that had a model and put it in no policy: one to buy it, or the yearly vote with a report that names it."""
    if to == "buy":
        return f"not listed. The {names.body} {link('vote', on, 'voted to buy it on ' + us_date(on), 'buy')}, without adding it to the policy."
    return f"not listed. It was in the yearly report the {names.body} had for its {link('vote', on, 'vote of ' + us_date(on), 'report')}, which didn't add it to the policy."


def bought_after(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps, states = [], [], []
    for m, a in f.get("models", {}).items():
        label, how = names.model(m), a if odd(a) else a["approval"]
        if odd(a):
            rows.append(told(label, a))
            gaps += [a["gap"]] if "gap" in a else []
            continue
        states.append(how)
        if how == "approved":
            rows.append(_row(label, f"listed since {link('policy', a['on'], of=m)}", True))
        elif how == "later":
            whose = f", as {a['owner']}'s" if a.get("owner") else ""
            late = f", {a['days']} day{'' if a['days'] == 1 else 's'} later" if "days" in a else ""
            rows.append(_row(label, f"not listed until {link('policy', a['on'], of=m)}{late}{whose}", False))
            gaps.append(f"no approval yet for the {label}")
        elif how == "none":
            rows.append(_row(label, "not listed, then or since", False))
            gaps.append(f"no approval for the {label}")
        elif how == "before_law":
            listed = f"listed only as {a['owner']}'s" if a.get("owner") else f"not listed until {link('policy', a['on'], of=m)}" if a.get("on") else "not listed, then or since"
            rows.append(_row(label, f"{listed}, but it may have been bought before 2022, when no approval was needed", "unclear"))
        elif how == "theirs":
            rows.append(_row(label, f"listed only as {a['owner']}'s", "unclear"))
        elif how == "theirs_so_far":
            rows.append(_row(label, f"listed only as {a['owner']}'s, and the {names.body}'s records haven't been fully searched", "unclear"))
        elif how in ("buy", "report"):
            rows.append(_row(label, voted_without_it(how, a["on"], names) + (" We can't tell if that vote came first." if a.get("open") else ""), False))
        else:
            rows.append(_row(label, f"approved {link('policy', a['on'], of=m)}, and we can't tell which came first" if a.get("on") else
                             f"no approval on file, and the {names.body}'s records haven't been fully searched", "unclear"))
    if "models" not in f:
        if f.get("none_own"):
            rows.append(_row("The approved list", "had no drone of the agency's own", False))
            gaps.append("no approval for any drone of its own")
        elif odd(f.get("which")):
            rows.append(told("Which drones", f["which"]))
        else:
            rows.append(_row("Which drones", "the record doesn't say", "unclear"))
    elif not gaps and set(states) & {"theirs", "buy", "report"}:
        ok = states.count("approved")
        rows.insert(0, _row("On the approved list by then", f"{ok} of {len(states)} models" if ok else "no", False))
        gaps.append("not on the approved list by then")
    if "policy" in f:
        rows.insert(0, policy_then(f["policy"], names))
    if q := f.get("quoted"):
        said = {x: [m for m, s in q["models"].items() if s == x] for x in ("none", "voted", "unsure")}
        which = "" if len(said["none"]) == len(q["models"]) > 1 else f" for the {all_of(said['none'], names, 'or the')}"
        rows.append({**_row(f"Its price quote, {us_date(q['on'])}", f"no approval then{which or ' for any model in it'}" if said["none"] else
                            f"the {names.body} had voted by then, but not to add the {all_of(said['voted'], names, 'or the')} to the policy" if said["voted"] else
                            f"we can't tell if the {all_of(said['unsure'], names, 'or the')} had been approved" if said["unsure"] else "came after the approval",
                            False if said["none"] or said["voted"] else "unclear" if said["unsure"] else True), "cites": [q["cite"]], "step": "quote"})
        if said["none"]:
            rows.append({**_row("The rule covers", COUNTS_AS["quote"]), "step": "why"})
            gaps += [] if any(g.startswith("no approval") for g in gaps) else [f"no approval of the {all_of(said['none'], names, 'or the')} yet when it got a price quote"]
    if "priced" in f:
        rows.insert(0, _row("What the quote was for", series(f"{f'{n} ' if n else ''}{names.model(m)}" for m, n in f["priced"].items())))
    if any(x.get("ok") is not True for x in rows) and f["kind"] in COUNTS_AS:
        rows.append(_row("The rule covers", COUNTS_AS[f["kind"]]))
    if f.get("when"):
        rows.append(_row("The date", f"{'the latest it could be' if f['when'] == 'by' else 'approximate'}. We don't have the exact day."))
    if f.get("basis"):
        rows.append(_row("How we know of it", "from the contract, order or price quote" if f["basis"] == "record" else
                         "only from what the agency says. We don't have the paperwork."))
    return rows, gaps


def flown(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps = [], []
    if f.get("none_own"):
        rows.append(_row("The approved list", "had no drone of the agency's own", False))
        gaps.append("no approval for any drone of its own")
    for m, ok in f.get("models", {}).items():
        rows.append(_row(names.model(m), "approved by then" if ok is True else "on no approved list when it flew" if ok is False else
                         f"on no approved list when it flew. The {names.body} had voted by then, but not to add it to the policy." if ok == "voted" else "we can't tell if it was approved by then",
                         ok if isinstance(ok, bool) else False if ok == "voted" else "unclear"))
        gaps += [f"no approval for the {names.model(m)}"] if ok is False or ok == "voted" else []
    if f.get("began"):
        rows.append(_row("These flights began", us_date(f["began"])))
    if f.get("first_vote"):
        rows.append(_row("First vote that had its drones", link("vote", f["first_vote"], of="report")))
    return rows, gaps


ORDINANCES = ("ordinance", "urgency_ordinance")


def instrument(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    how, label, gaps, rules = f["instrument"], "How it was approved", [], f.get("rules_ordinance")
    if rules and how in ORDINANCES:
        rows = [_row(label, f"the only vote was on ordinance {f['number']}, and its text approves no policy", "unclear")]
    elif odd(how):
        rows, gaps = [told(label, how)], [how["gap"]] if "gap" in how else []
    elif how in ORDINANCES:
        rows = [_row(label, f"by {how.replace('_', ' ')}{' ' + f['number'] if f.get('number') else ''}", True)]
    elif how == "unknown":
        rows = [_row(label, "we don't know", "unclear")]
    else:
        rows, gaps = [_row(label, f"by {how.replace('_', ' ')}{' ' + f['number'] if f.get('number') else ''}", False)], [f"a {how.replace('_', ' ')}, not an ordinance"]
    if rules:
        # An ordinance that says how a policy gets approved isn't one that approves a policy.
        rows.append({**_row(link("ordinance", rules["on"], f"Ordinance {rules['number']}, {us_date(rules['on'])}"), "sets the rules for approving a policy. It doesn't approve, name or attach one"
                            + (", so it isn't a late approval." if how not in ORDINANCES else ".")
                            + (" The staff report said it would adopt the policy." if rules.get("staff_says_adopts") else ""),
                            None if how in ORDINANCES else False), "key": "rules_ordinance"})
        rows.append(_row("What it asks for", f"approval by a {rules['says_by']}. State law says by an ordinance."))
        if how in ORDINANCES:
            rows.append(_row("How we count it", f"as approval of the policy the {names.body} was given with it"))
    rows[0]["key"] = "instrument"
    if f.get("now_posted"):
        rows.append(_row("On the website now", "a different version, with no vote that we found"))
    return rows, gaps


HOW_GOT = {"contract": "bought", "purchase": "bought", "donation": "was given", "delivery": "received", "trial": "tried out", "demo": "tried out",
       "loan": "borrowed", "lease": "leased"}


def still_describes(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    """An approved policy beside each model the agency got while it was in force."""
    rows = [_row("State law", "the policy has to describe each model"),
            _row("For a new model, as we read it", f"the {names.body} has to approve an updated policy that describes it, before the agency gets it"),
            _row("This policy describes", all_of(f["listed"], names) if f["listed"] else "no model by name")]
    gaps = []
    if f.get("had"):
        rows.append({**_row("Already had or had bought", f"the {all_of(f['had'], names)}. Not described.", False), "cites": f["had_in"]})
        gaps.append("never described every model the agency had or had ordered")
    for x in f.get("later", []):
        what = f"the {all_of(x['models'], names)}"
        rows.append({**_row(cap(f"{x.get('when', '')} {us_date(x['on'])}".strip()), f"{HOW_GOT[x['how']]} {what}. Not described." if x["how"] in HOW_GOT else
                            f"{'its yearly report first lists ' if x['how'] == 'report' else 'its records first show '}{what}. Not described.", False), "cites": [x["cite"]]})
    if f.get("later") and not gaps:
        x = f["later"][0]
        since = {"by": "{} or earlier", "about": "about {}"}.get(x.get("when"), "{}").format(us_date(x["on"]))
        gaps.append(f"hasn't described every model the agency got or ordered since {since}")
    if not gaps:
        rows.append(_row("Models it had by the next vote" if f.get("until") else "Models it has", "all described", True))
    return rows, gaps


# What a posted version did to the approved one. The page's list of versions uses these words too.
CHANGED = {"Added": "Added on the website", "Left out": "Left out on the website", "Reworded": "Reworded on the website"}


def no_vote_on_it(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    label, looked = f"{names.body} vote on the website version", f["vote"] == "none_found"
    rows = [_row("What we compared", f"the version on the website, with the one {link('policy', f['approved'], 'approved ' + us_date(f['approved']))}")] if f.get("approved") else []
    rows.append(_row(label, "none that we found", False) if looked else _row(label, "none on file, and the records haven't been fully searched", "unclear"))
    return rows + [_row(link_to(x, CHANGED.get(x["about"], x["about"])), x["text"]) for x in f.get("differs", [])], [f"we found no {names.body} vote to adopt it"] if looked else []


# --- report_count_mismatch -----------------------------------------------------

AGAINST = {"approved_list": "the approved list", "last_report": "the report before it", "record": "another record", "order": "its order"}


def counts(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    """A report's counts beside every other count of the same drones."""
    rows, gaps, mine = [], [], f.get("counts", [])
    for of in dict.fromkeys(c.get("of") for c in mine):
        group = [c for c in mine if c.get("of") == of]
        what = f"{cap(of)}, times used" if of else "The agency's own drones"
        if any(c["against"] != "order" for c in group):
            rows.append(_row(what, f"{next(c['report'] for c in group if c['against'] != 'order')} in this report", None, "claim"))
        for c in group:
            rows += _beside(c, names)
            if c["differs"]:
                gaps.append(f"{'how many times it used ' + of if of else 'count'} differs from {A_DOCUMENT.get(c.get('kind'), 'another record') if c['against'] == 'record' else AGAINST[c['against']]}")
    others, several = f.get("owners", []), len(f.get("owners", [])) > 1
    if several:  # the page has a table of its own for these
        off = [o for o in others if any(o["differs"].values())]
        rows.append(_row("Other agencies' drones", f"{len(off)} of {len(others)} counts differ, below" if off else "every count matches", not off))
        gaps += ["counts of other agencies' drones differ"] if off else []
    else:
        for o in others:
            rows += _their_count(o, names)
            gaps += [f"count differs from {w}" for k, w in (("approved", "the approved list"), ("theirs", "that agency's own report")) if o["differs"].get(k)]
            gaps += ["models differ from the approved list"] if o["differs"].get("models") else []
    if f.get("repeats"):
        rows.append(_row("Its list is the same as", f"the one in the report for {f['repeats']}, not the one from the year before"))
    return rows, list(dict.fromkeys(gaps))


def _beside(c: dict, names: Names) -> list[dict]:
    """One other count, and what may explain it."""
    n, ok = c["other"], not c["differs"]
    if c["against"] == "approved_list":
        return [_row("The approved list", str(n) if ok else f"{n}, and no record shows one lost or retired", ok, "claim")]
    if c["against"] == "order":
        return [_row("It says it wants", by_model(c["report"], names), None, "claim"),
                _row(link("order", c["date"], f"{cap(c['kind'].replace('_', ' '))} {of_day(c)}"), by_model(n, names), ok, c.get("basis"))]
    if c["against"] == "record":
        kind = cap(A_DOCUMENT.get(c["kind"], "another record").removeprefix("a "))
        rows = [_row(link_to(c, f"{kind}, {us_date(c['date'])}") if "source" in c else link("count", c["date"], f"{kind}, {us_date(c['date'])}"), str(n) + (", and it doesn't say if that's all of them" if c.get("covers") == "unstated" and not ok else ""),
                     ok if ok and not c.get("bought") else None if ok else False, c.get("basis"))]
        if c.get("ordered"):
            rows.append(_row(link("order", c["ordered"]["date"], f"Purchase {of_day(c['ordered'])}"), f"{c['report']}, the report's number", None, c["ordered"].get("basis")))
        return rows + ([_row("Bought since then", str(c["bought"]), None, c.get("bought_basis")), _row("Together", str(n + c["bought"]), True)] if c.get("bought") else [])
    more = c.get("bought", 0)
    ok = "unclear" if c.get("unsure") else ok
    rows = [_row("The report before it", str(n), None if more else ok, "claim")]
    if more:
        rows += [_row("Bought since then, it says" if "on_file" in c and not c.get("unsure") else "Bought since then, by our count", str(more), None, c.get("bought_basis")), _row("Together", str(n + more), ok)]
    if "on_file" in c:
        n, blank = c["on_file"]["n"], c["on_file"]["blank"]
        ours = [*([f"for {drones(n)}"] if n else []), *([f"{blank}{' more' if n else ''} that {'does' if blank == 1 else 'do'}n't say how many"] if blank else [])]
        maybe = [f"one {of_day(x)}" for x in c["on_file"].get("maybe", [])]
        rows.append(_row("Orders we have for that time", (series(ours) or "none") + (f". {cap(series(maybe))} may be from then too." if maybe else "")))
    if "said_bought" in c:
        rows.append(_row("Bought since then, it says", str(c["said_bought"] or "none"), None, "claim"))
    if c.get("gone"):
        rows.append(_row("No longer listed", f"{all_of(c['gone'], names)}. No record says what became of them."))
    return rows


def _their_count(o: dict, names: Names) -> list[dict]:
    rows, d = [_row(f"Drones it lists from {o['owner']}", str(o["report"]), None, "claim")], o["differs"]
    if swap := o.get("models"):
        rows += [_row("This report names", f"the {all_of(swap['report'], names)}"), _row("The approved list names", f"the {all_of(swap['approved'], names)}", False)]
    elif o.get("approved") is not None:
        rows.append(_row("The approved list", str(o["approved"] or "none"), not d.get("approved"), "claim"))
    if o.get("theirs"):
        rows.append(_row(f"That agency's own report, {us_date(o['theirs']['date'])}", str(o["theirs"]["n"]), not d.get("theirs"), "claim"))
    return rows


# --- what a report covers --------------------------------------------------------

NOT_NAMED = "doesn't name"


def each_model(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    gone, rows = f.get("gone", []), []
    label = "Approved models it names"
    if odd(gone):
        return [_row(label, "all the others", True), told("Leaves out", gone)], []
    named, other = f["owed"] - len(gone), f.get("other_name", {})
    if named or not gone:
        rows.append(_row(label, f"all {f['owed']}" if not gone and f["owed"] > 1 else f"{named} of {f['owed']}", True))
    if vague := f.get("no_model"):
        rows.append(_row("Listed with no model", series(f"“{x}”" for x in vague), False))
    if gone:
        rows.append(_row("Approved models with no numbers of their own" if vague else "Doesn't name" if set(gone) <= set(other) else "Leaves out", f"the {all_of(gone, names)}", False))
        for m, x in other.items():
            rows.append(_row("A possible mix-up", f"the report's “{x['as_written']}” may be the {names.model(m)}. The report and {link('policy', x['list'], 'the list approved ' + us_date(x['list']), m)} both have {x['n']}.", "unclear"))
            if p := x.get("peer"):
                rows.append(_row(link_to(p, f"The {p['name']}'s report for that year"), f"has {x['n']} “{p['as_written']}”, both names on one line"))
        rows.append(_row("Still on the approved list", f"yes, on {link('policy', f['relisted'], 'the one approved ' + us_date(f['relisted']), gone[0])}" if f.get("relisted") else "yes, and we found no record that " + (
            "it was" if len(gone) == 1 else "they were") + " retired"))
        if f.get("whose"):
            rows.append(_row("Listed as belonging to", series(f["whose"])))
        if f.get("off_list"):
            rows.append(_row("Named, but not on the approved list", f"the {all_of(f['off_list'], names)}"))
    return rows, [f"{'no numbers for' if vague else NOT_NAMED if m in other else 'leaves out'} the {names.model(m)}" for m in gone]


def quantities(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    quotes = lambda xs: series(f"“{x}”" for x in xs)
    fine, rows, gaps = f["lines"] - len(f.get("no_model", [])) - len(f.get("no_number", [])) - len(f.get("one_number", [])), [], []
    if fine:
        rows.append(_row("Lines with a model and a number", f"{fine} of {f['lines']}", True))
    for key, label, gap in (("no_model", "No exact model", "some lines don't name the exact model" if fine else "no line names the exact model"), ("no_number", "No number", "some models have no number"),
                            ("one_number", "One number for several models", "gives one number for several models")):
        if f.get(key):
            rows.append(_row(label, quotes(f[key]), False))
            gaps.append(gap)
    if f.get("gone"):
        rows.append(_row("Not in it, though other records show the agency had it that year", all_of(f["gone"], names), False))
        gaps.append("leaves out drones it had")
    for m, o in f.get("ordered", {}).items():
        rows.append(_row(link("order", o["date"], f"{cap(o['what'].replace('_', ' '))} {of_day(o)}", m), f"the {names.model(m)}, which isn't in the report", None, o.get("basis")))
    if f.get("newer"):
        rows.append(_row("Since then, for the next report", series(f"{str(n) + ' ' if n else ''}{names.model(m)}" for m, n in f["newer"].items())))
    return rows, gaps


# --- costs --------------------------------------------------------------------

def money(x) -> str:
    if isinstance(x, list):
        return " to ".join(money(v) for v in x)
    return f"${x:,.2f}" if x != int(x) else f"${int(x):,}"


def cost(c: dict) -> str:
    return ("about " if c.get("about") else "") + money(c["amount"])


def _for_drones(c: dict) -> str:
    """" for 2 drones, on a 5-year contract"."""
    return (f" for {drones(c['count'])}" if c.get("count") else "") + (f", on a {c['years']}-year contract" if c.get("years") else "")


def _contract(c: dict) -> dict:
    paid = f"{money(c['first'])} the first year, then {money(c['each_year'])} a year" if c.get("first") else f"{money(c['each_year'])} a year"
    return _row(link("order", c["date"], f"Contract {of_day(c)}", "cost"), paid + (f", for drones and {c['also']}" if c.get("also") else ""), None, c.get("basis"))


NOT_GIVEN, TO_COME, OTHERS_OWN = "not given", "still to be worked out", "none, another agency owns it"


def policy_cost(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    price, yearly, rows, gaps = f.get("price"), f.get("yearly"), [], []
    how = price["how"] if price else None
    if how == "none":
        rows.append(_row("Price", OTHERS_OWN if f.get("theirs") else "none", True))
    elif how == "alone":
        rows.append(_row("Price", "one for each model" if price.get("each") else cost(price) + _for_drones(price), True))
    else:
        whose = f"the {series(map(names.model, price['types']))}" if price and price.get("types") else "all the drones"
        rows.append(_row("Price", NOT_GIVEN if not price else "only in the file's hidden text" if how == "hidden" else f"{cost(price)} for {whose} together", False))
        gaps.append("no price" if not price else "price not on the page" if how == "hidden" else "no price for each model")
    how = yearly["how"] if yearly else None
    if how == "none":
        rows.append(_row("Each year", OTHERS_OWN if f.get("theirs") else "none", True))
    elif how in ("alone", "together"):
        whose = "" if how == "alone" else f" for {'several' if yearly.get('types') else 'all the'} drones together"
        rows.append(_row("Each year", cost(yearly) + whose + (f", for {yearly['covers']}" if yearly.get("covers") and not whose
                                                              else f" ({yearly['covers']})" if yearly.get("covers") else ""), how == "alone"))
        gaps += [] if how == "alone" else ["no yearly cost for each model"]
    else:
        rows.append(_row("Each year", TO_COME if how == "tbd" else NOT_GIVEN, False))
        gaps.append("no yearly cost")
    if later := f.get("later"):
        rows.append(_row(f"Report {'titled' if later.get('titled') else 'for'} {later.get('titled') or later['year']}",
                         f"{cost(later)} for the year{', for ' + drones(later['drones']) if later.get('drones') else ''}"))
    if f.get("contract"):
        rows.append(_contract(f["contract"]))
    return rows, gaps


def report_cost(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    if f.get("theirs"):
        return [_row("Cost for the year", OTHERS_OWN, True)], []
    rows, gaps, y = [], [], f.get("yearly")
    # What a second copy, or the staff report with it, says instead.
    also = {}
    for o in f.get("others", []):
        who = "the copy on the agency's website" if o["kind"] == "annual_report" else "the staff report with it"
        also.setdefault(o["for"], []).append(f"{who} says {o['from'] if o['for'] == 'funds' else cost(o)}")

    def said(k, text):
        return "; ".join([text, *also.get(k, [])])
    whole = bool(y and y["for"] == "total" and not y.get("covers"))  # one total, and no word on what's in it
    if y and "amount" in y:
        together = y["how"] == "together"
        text = cost(y) + (" for all the drones together" if together else "") + (f" ({y['covers']})" if y.get("covers") else "")
        if same := f.get("same_as"):
            text += f", the same as in the {same['policy']} policy" if "policy" in same else ", the same as the year before" + \
                (f", when it had {same['then']} and not {same['now']}" if same.get("then") else "")
        rows.append(_row("Cost for the year" if y["for"] == "total" else "To run them", text, not together))
        gaps += ["no cost for each model"] if together else []
        gaps += ["no word on what the total covers"] if whole else []
    else:
        none = bool(y and y["given"] == "none")
        rows.append(_row("To run them", "none" if none else TO_COME if y else NOT_GIVEN, None if none else False))
        gaps += [] if none else ["no yearly cost"]
    for k in ("staff", "training"):
        c, lacks = f.get(k, {}), k in f["missing"]
        if whole and not c:
            continue
        text = "required, no cost given" if c.get("given") == "unpriced" else NOT_GIVEN if "amount" not in c else \
            cost(c) + (f", for {c['only']} only" if c.get("only") else "")
        rows.append(_row(k.capitalize(), said(k, text), not lacks))
        gaps += [f"no {k} cost"] if lacks else []
    if buy := f.get("buy"):
        rows.append(_row("New drones", said("buy", cost(buy) + _for_drones(buy))))
    if plan := f.get("plan"):
        rows.append(_row("New drones planned", said("plan", cost(plan) + _for_drones(plan) if "amount" in plan else "price still to come")))
    funds = "funds" not in f["missing"]
    rows.append(_row("Next year's money", said("funds", "from " + series(f["funds"]) if funds else "source not given"), funds))
    gaps += [] if funds else ["no source for next year's money"]
    if f.get("contract"):
        rows.append(_contract(f["contract"]))
    return rows, gaps


# --- how many more -------------------------------------------------------------

def policy_wants(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    held, rows = f.get("held"), []
    has = "How many the owner has" if f.get("theirs") else "How many it has"
    rows.append(_row(has, "not given" if held is None else f"{held}{', for ' + str(f['together']) + ' models together' if f.get('together') else ''}"))
    if "wants" in f:
        return [*rows, _row("How many more it wants", str(f["wants"]), True)], []
    return [*rows, _row("How many more it wants", "not given", False)], ["doesn't say how many more the agency wants"]


# What becomes of an agenda item that doesn't pass. The page uses these words too (index.json, fates).
FATES = {"pulled": "taken off the agenda", "postponed": "put off to a later meeting", "continued": "put off to a later meeting",
         "tabled": "set aside", "withdrawn": "withdrawn", "voted_down": "voted down"}
STEP = {"vote": "Purchase vote", "quote": "Price quote", "rfp": "Request for proposals", "proposal_response": "Proposal", "2576a_request": "Request for federal surplus"}
MAY_BE = {"before": "before this report", "later": "more than a year after this report", "next": "after the next report"}
MENTIONS = "it mentions more, with no number or model"


def report_wants(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps, n, models, vague = [], [], f.get("n"), f.get("models", {}), f.get("given") == "vague"
    label = "Drones it wants for itself" if f.get("theirs") and not n and not models else "What it says the agency wants"
    beyond, unsure, silent = f.get("beyond", {}), f.get("unsure"), "silent" in f
    if models:
        rows.append(_row(label, f"{drones(sum(models.values()))}, of {len(models)} models" if len(models) > 3 else by_model(models, names), True))
        if f.get("others"):
            rows.append(_row("And more, with no model named", str(f["others"]), False))
            gaps.append("doesn't name a model for some")
    elif n:
        rows.append(_row(label, f"{drones(n)}, with no model", False))
        gaps += [] if beyond else ["doesn't name a model"]
    elif vague:
        rows.append(_row(label, MENTIONS, False))
        gaps.append("doesn't say how many or which model")
    elif "no_number" not in f:
        rows.append(_row(label, _no_plan(f, "none listed" if f.get("theirs") else "it doesn't say"), False if beyond else ("unclear" if silent else None) if unsure else None if silent else True))
    if vague and n:
        rows.append(_row("And more", "with no number or model", False))
        gaps.append("doesn't say how many more or which model")
    if some := f.get("no_number"):
        rows.append(_row("And more, with no number given" if n else label, f"the {all_of(some, names)}{'' if n else ', with no number'}", False))
        gaps.append(f"doesn't say how many of the {all_of(some, names, 'or the')} it wants")
    if f.get("docks"):
        rows.append(_row("Launch docks it wants", str(f["docks"])))
    for t in f.get("theirs", []):
        parts = [*([by_model({**t.get("models", {}), **dict.fromkeys(t.get("no_number", []))}, names)] if {"models", "no_number"} & set(t) else []),
                 *([f"{drones(t['others'])} with no model"] if t.get("others") else [])]
        if t.get("given") == "vague":
            parts.append("more, with no number or model")
        rows.append(_row(f"Plans it mentions for {t['owner']}", series(parts) or _no_plan(t)))
    if t := f.get("told_none"):
        rows.append({**_row(_told_on(t["date"], names), "it wasn't proposing to buy any equipment"), "cites": [t["cite"]]})
    but = f"gives the number {n} and no model, but " if n else "doesn't say it wants any, but " if silent else "names none, but "
    for how, then in (("next", "the next report says the agency bought"), ("got", "the agency then got or ordered"), ("asked", f"the agency then told the {names.body} it wanted"), ("ordered", "the agency then ordered")):
        if how in beyond:
            gaps.append(f"{but}{then} {'at least ' if beyond.get('least') else ''}{drones(beyond[how])}")
    for a in (f.get("before"), f.get("earlier")):
        if a:
            rows.append(_step(a, names, before=True, unclear=unsure and silent))
    if o := f.get("blank"):
        rows.append(_row(link_to(o, f"{cap(o['kind'])} {of_day(o)}") + ", before this report", _amount(o, names) + ", so we can't tell if this report counts them.", "unclear", o.get("basis")))
    if "next_bought" in f:
        when = f.get("next_when", [])
        may = "before this report or more than a year after it" if len(when) > 1 else MAY_BE[when[0]] if when else ""
        rows.append(_row("The next report says it bought", (str(f["next_bought"]) if f["next_bought"] else "none") + (f". Some may be from {may}." if may else ""), "unclear" if unsure and may else None, "claim"))
    left = {"got": {}, "ordered": {}, "asked": {}}
    for a in f.get("after", []):
        new = {} if "maybe" in a or not a.get("counts") else a.get("unnamed", {})
        rows.append(_step(a, names, new, unclear=unsure and (a.get("open") or silent)))
        if new:
            left[a["counts"]] |= new
    bought = {**left["ordered"], **left["got"]}
    asked = {m: k for m, k in left["asked"].items() if m not in bought}
    if bought and asked:
        gaps.append(f"doesn't say the agency wants the {all_of(bought, names, 'or the')}, which it then got or ordered, or the {all_of(asked, names, 'or the')}, which it then told the {names.body} about")
    elif bought or asked:
        gaps.append(f"doesn't say the agency wants the {all_of(bought or asked, names, 'or the')} it then {'got or ordered' if bought else f'told the {names.body} about'}")
    if f.get("next_has"):
        named = models or f.get("no_number")
        rows.append(_row("New in the next report", f"{by_model(f['next_has'], names)}, not in this one", False if named else "unclear" if unsure else None))
        gaps += [f"leaves out the {all_of(f['next_has'], names)}"] if named else []
    if more := f.get("next_more"):
        rows.append(_row("Drones in the next report", f"{more['of']}, up from {more['from'] or 'none'} in this one", "unclear" if unsure else None))
    if tried := next((a["kind"] for a in f.get("after", []) if a["kind"] in ("trial", "demo")), None):
        rows.append(_row("The rule covers", COUNTS_AS[tried]))
    if f.get("newer"):
        rows.append(_row("Drones it then ordered or asked for", "not compared. A newer report was out by then."))
    elif silent and not beyond and not unsure:
        rows.append(_row(f"Drones it then ordered or asked for, {'before the next report' if 'next_on' in f else 'within a year'}", "only what the next report says it wants" if f.get("said_since") else "none in our records"))
    if len(rows) > 1:  # it's compared with something, so the day counts
        rows.insert(0, _row("Public by", link("report", f["on"])) if f.get("released") else _row(f"Went to the {names.body}", link("vote", f["on"], of="report")))
    return rows, gaps


def _no_plan(f: dict, silent: str = "it doesn't say") -> str:
    """What a report with no plan for more says instead."""
    return "none" if "n" in f else "“N/A”" if f.get("given") == "na" else f"{silent}. It lists drones already bought." if f.get("bought") else silent


def _told_on(day: str, names: Names | None) -> str:
    """The label for what an agency said on a day. names: if it said it to its governing body."""
    return f"What it {'told the ' + names.body if names else 'said'} {'on' if len(day) == 10 else 'in'} {us_date(day)}"


def _amount(a: dict, names: Names) -> str:
    """How many drones a paper is for, and which."""
    models, least = a["models"], "at least " if a.get("least") else ""
    rest = a["n"] - sum(k or 1 for k in models.values())
    if a.get("blank"):
        return f"{money(a['amount']) + ' for ' if a.get('amount') else ''}drones. The record doesn't say how many or which"
    if not models or (None in models.values() and not least):  # one number for several models
        return least + drones(a["n"]) + (f" ({all_of(models, names)})" if models else "")
    return by_model(models, names) + (f", and {least}{rest} more with no model" if rest else "")


def _step(a: dict, names: Names, new: dict | None = None, before: bool = False, unclear: bool | None = False) -> dict:
    """The line for an order, a price quote or a plan: what it was for, what became of it, and the models in it that the
    report doesn't say the agency wants (new)."""
    talk = a["kind"] == "plan" and a.get("blank") and not a.get("agenda")
    text = ["it had plans for drones, with no number" if talk else ("says the agency wants " if a["kind"] == "policy" else "") + _amount(a, names)]
    if new:
        # The report can still list the model, as one the agency has or as one another agency wants.
        text.append(f"The report doesn't say the agency wants the {all_of(new, names, 'or the')}")
    if a.get("action"):
        text.append(f"The agenda item for the {names.body} meeting of {us_date(a['agenda'])} was {FATES[a['action']]}{'' if a['action'] == 'voted_down' else ' before a vote'}")
    elif a.get("agenda"):
        text.append(f"The {names.body} approved it" if a.get("passed") else f"It was on the agenda of the {names.body} meeting of {us_date(a['agenda'])}")
    elif unclear and "counts" not in a and not a.get("told"):
        text.append(f"We found no sign that it went to the {names.body}")
    if a.get("maybe"):
        text.append(f"{'It may have been ordered' if a['kind'] == 'delivery' else 'That may have been'} {MAY_BE[a['maybe']]}")
    told = _told_on(a["date"], names if a.get("told") else None)
    label = link_to(a, told if talk else f"{STEP.get(a['kind'], cap(a['kind']))} {of_day(a)}") + (", canceled" if a.get("canceled") else "")
    if not talk:
        label += ", before this report" if before else ", the same day" if a.get("same_day") else ""
    return _row(label, ". ".join(text) + ("." if len(text) > 1 or (a.get("blank") and not talk) else ""), False if new else "unclear" if unclear else None, a.get("basis"))


# --- on the website, and when ------------------------------------------------------

def off(n: int, before="before", after="after") -> str:
    """How far one day is from another: "6 days after"."""
    return "the same day" if n == 0 else f"{abs(n)} day{'' if abs(n) == 1 else 's'} {after if n > 0 else before}"


def copies(ds) -> str:
    return series(link("copy", d) for d in ds)


ON_PAGE, NOT_ON_PAGE = "on the page", "not on the page"
# Where a community meeting was announced (meeting `announced`).
CHANNEL = {"agency_page": "the military equipment page", "website": "its website", "social_media": "social media",
           "city_calendar": "the City's calendar"}


def report_posted(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows = [_row(link("copy", f["as_of"], f"Website, {us_date(f['as_of'])}"), ON_PAGE if f["linked"] else NOT_ON_PAGE, f["linked"])]
    if "old_link" in f:
        rows.append(_row("Its old address", "still opens" if f["old_link"] else "no longer opens", f["old_link"]))
    if f.get("seen"):
        first, last = f["seen"][0], f["seen"][-1]
        rows.append(_row("On it before", f"{link('copy', first)}{f' to {link('copy', last)}' if last != first else ''}, in saved copies"))
    if f.get("without"):
        rows.append(_row("Not on it", f"{copies(f['without'])}, in saved copies"))
    if f.get("said"):
        rows.append(_row("The agency says", f"posted {link('public', f['said'])}"))
    if f.get("file_made"):
        rows.append(_row("File made", link("file", f["file_made"])))
    if f.get("sent"):
        rows.append(_row(f"Went to the {names.body}", link("vote", f["sent"], of="report")))
    return rows, [] if f["linked"] else ["no link on the page" if f.get("old_link") else "not on the website"]


def community_meeting(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps, council, public, sent = [], [], f.get("council"), f.get("public"), f.get("sent")

    def said_it():
        said = f["said_public"]
        missing = f" It wasn't on the website on {link('copy', f['not_by'])}." if f.get("not_by") else ""
        return {**_row("Report public", f"at least {said['days']} days before the meeting, the agency says. We have no saved copy from then.{missing}", "unclear"), "cites": [said["cite"]]}

    if odd(f.get("held")):
        rows.append(told("Meeting", f["held"]))
    elif f.get("none"):
        rows.append(_row("Meeting", "we found no record of one"))
    if council:
        rows.append(_row(f"At the {names.body}", f"{link('vote', council['on'], of='report')}, {IN_ONE_VOTE if council['consent'] else OWN_ITEM}",
                         None if f.get("none") else "unclear" if council["consent"] else True))
        if not f.get("none"):
            rows.append(said_it() if f.get("said_public") else _row("Report public", "we don't know when it was posted", "unclear"))
    if "on" not in f:
        return rows, gaps
    if f["kind"] == "council":
        rows.append(_row("Meeting", f"the {names.body}'s own, {link('vote', f['on'], of='report')}, {IN_ONE_VOTE if f['consent'] else OWN_ITEM}",
                         "unclear" if f["consent"] else True))
    else:
        where = f"at {f['event']}" if f.get("event") else ""
        if f["kind"] == "commission":
            where = f"at the {f['body']}"
        elif f.get("venue"):
            where += f"{', ' if where else 'at '}{f['venue']}"
        rows.append(_row("Meeting", f"{link('held', f['on'])}, {where}", True))
    if odd(public):
        rows.append(told("Report public", public))
    elif f.get("later"):
        rows.append(_row("Report public", f"not yet on the website on {link('copy', f['not_by'])}", False))
        gaps.append("held before the report was on the website")
    elif not public and f.get("said_public"):
        rows.append(said_it())
    elif not public:
        missing = f". It wasn't on the website on {link('copy', f['not_by'])}." if f.get("not_by") else ""
        rows.append(_row("Report public", f"we don't know when it was posted{missing}", "unclear"))
    elif public["days"] < 0:
        rows.append(_row("Report public", f"by {link('public', public['on'])}, {off(-public['days'])} the meeting, and we don't know if it was sooner", "unclear"))
    else:
        by = {"file_made": "file made ", "saved_copy": "on the page by "}.get(public["how"], "")
        rows.append(_row("Report public", f"{by}{link('public', public['on'])}, {off(-public['days'])} the meeting", None if f.get("started") else public["days"] <= 30))
        if start := f.get("started"):
            rows.append(_row("The 30 days", f"start when it's public and the {names.body} has it: {us_date(start['on'])}, {off(-start['days']) + ' the meeting' if start['days'] else 'the day of the meeting'}", True))
        gaps += [f"held {public['days']} days after the report came out, not within 30"] if public["days"] > 30 and not f.get("started") else []
    if sent:
        rows.append(_row(f"Went to the {names.body}", f"{link('vote', sent['on'], of='report')}, {off(sent['days']) + ' the meeting' if sent['days'] else 'the same day'}",
                         "unclear" if sent["days"] > 30 and not gaps and (not public or public.get("days", 0) >= 0) else None))
    if had := f.get("had_copy"):
        rows.append({**_row("The commission had it", "in the papers for its meeting"), "cites": [had]})
    if (said := f.get("said_public")) and public:
        rows.append({**_row("Public before that, it says", f"at least {said['days']} days before the meeting"), "cites": [said["cite"]]})
    if "announced" in f:
        if f["announced"]:
            on = f"on {series(CHANNEL[x] for x in f['announced'])}{', in ' + series(f['languages']) if f.get('languages') else ''}"
            rows.append(_row("Announced", f"{on}, the agency says. We have no copy." if f.get("announced_proof") else on))
        else:
            rows.append(_row("Announced", "we found no notice"))
    return rows, gaps


IN_ONE_VOTE, OWN_ITEM = "in one vote with other items", "as an item of its own"
POSTED_HOW = {"agency_says": "The agency says", "saved_copy": "In a saved copy", "link_date": "Date in the file's link", "file_made": "File made"}


def posted_30_days(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows = [_row("Hearing", link("vote", f["hearing"], of="policy"))]
    if f.get("no_policy"):
        return [_row("Vote", link("vote", f["hearing"], of="buy")), _row("Draft policy", "none, only a purchase", False)], ["there was no draft policy to read"]
    best = next(p for p in f["posted"] if not p.get("older_text"))
    for p in f["posted"]:
        text = f"{link('draft', p['on'], of=p['how'])}, {off(p['days'], 'after', 'ahead')}{', an older text' if p.get('older_text') else ''}{', without ' + p['without'] if p.get('without') else ''}"
        rows.append(_row(POSTED_HOW[p["how"]], text, p["days"] >= 30 if p is best else None))
    return rows, [f"posted {best['days']} days before the hearing, not 30"] if best["days"] < 30 else []


HEARD = {"introduced": "Introduced", "first_reading": "Introduced", "second_reading": "Adopted", "adopted": "Adopted"}
MEETING_TYPE = {"regular": "a regular meeting", "special": "a special meeting", "adjourned": "an adjourned meeting", "study_session": "a study session"}


def regular_meeting(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows = []
    for h in f["hearings"]:
        text = f"{link('vote', h['on'], of='policy')}, at {MEETING_TYPE.get(h['type'], h['type'])}"
        if "consent" in h:
            text += f", {IN_ONE_VOTE if h['consent'] else OWN_ITEM}"
        if h.get("speakers") is not None:
            text += ", no one spoke" if h["speakers"] == 0 else f", {h['speakers']} speaker{'' if h['speakers'] == 1 else 's'}"
        rows.append(_row(HEARD.get(h["action"], h["action"].capitalize()), text, h["type"] == "regular"))
    odd_ones = [h for h in f["hearings"] if h["type"] != "regular"]
    return rows, [f"{HEARD.get(h['action'], h['action']).lower()} at {MEETING_TYPE.get(h['type'], h['type'])}" for h in odd_ones]


def process_started(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    ok, rows = f["sent"] <= "2022-05-01", []
    rows.append(_row(f"Went to the {names.body}", link("vote", f["sent"]) + (f", to set the {link('vote', f['to_set_hearing'], us_date(f['to_set_hearing']) + ' hearing', 'policy')}" if f.get("to_set_hearing") else ""), ok))
    if f.get("posted"):
        rows.append(_row("Draft posted", link("draft", f["posted"]), True))
    return rows, [] if ok else [f"reached the {names.body} {us_date(f['sent'])}, not by 5/1/2022"]


def cease_use(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    return [_row(f"Went to the {names.body}", link("vote", f["sent"])), _row("Approved", f"{link('vote', f['approved'], of='policy')}, {off(f['days'], after='later')}", True)], []


def only_in_packet(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, missing = [], []
    for d in f.get("documents", []):
        what = f"Policy of {us_date(d['policy'])}" if "policy" in d else f"Report {'titled' if d.get('titled') else 'for'} {d.get('titled') or d['report']}"
        paper = link("policy", d["policy"], what) if "policy" in d else link("report", d["packet"], what)
        rows.append(_row(paper, f"in the papers for the {link('vote', d['packet'], us_date(d['packet']) + ' meeting', 'policy' if 'policy' in d else 'report')}, "
                         f"not on the website as of {link('copy', d['as_of'])}", False))
        missing.append(what[0].lower() + what[1:])
    if f.get("unlinked"):
        rows.append(_row(f"Older report{'s' if len(f['unlinked']) > 1 else ''}, {series(map(str, f['unlinked']))}", "still open at their old addresses, no link on the page"
                         if len(f["unlinked"]) > 1 else "still opens at its old address, no link on the page"))
    if f.get("all"):
        rows.append(_row("Yearly reports", "all on the page", True))
    years = [str(d["report"]) for d in f.get("documents", []) if "report" in d]
    what = f"the reports for {series(years)}" if len(years) == len(missing) > 1 else series(missing)
    return rows, [f"{what} {'is' if len(missing) == 1 else 'are'} only in the papers for a {names.body} meeting"] if missing else []


# --- once a year ------------------------------------------------------------------

EACH_YEAR = "once each calendar year"
LONG_GAP = 548  # a year and a half (decision annual_timing)


def due_by(f: dict) -> dict:
    """When something not due yet is due. first: the first report, which has a year from the approval."""
    return _row("Due by", f"{us_date(f['due'])}, {'within a year of the approval' if f.get('first') else EACH_YEAR}")



def nothing_that_year(f: dict, what: str) -> tuple[list[dict], list[str]]:
    """A year with no report or vote on file. absent: the search shows there was none."""
    rows = [_row(f"The last {what}", link("vote", f["last"], of="report" if what == "report" else "renewal"))] if f.get("last") else []
    if "due" in f:
        return [*rows, _row(f"In {f['none_in']}", f"none yet, as of {us_date(f['as_of'])}"), due_by(f)], []
    ok = False if f.get("absent") else None
    return [*rows, _row(f"In {f['none_in']}", f"none that we found, as of {us_date(f['as_of'])}", ok)], [f"no {what} in {f['none_in']}"] if f.get("absent") else []


def _in_time(f: dict, label: str, says: str, rule: str) -> tuple[list[dict], list[str]]:
    """Something due by a day, and when it came."""
    on_time = f["on"] <= f["due"]
    before = {"approval": "Policy approved", "report": "The report before it", "renewal": "The vote before it"}[f["since"]]
    last = {"approval": link("policy", f["last"]), "report": link("report", f["last"]), "renewal": link("vote", f["last"], of="renewal")}[f["since"]]
    rows = [_row(before, last), _row("Due by", f"{us_date(f['due'])}, {rule}"), _row(label, says, on_time)]
    if on_time and f["days"] > LONG_GAP:
        rows.append(_row("A long gap", f"{f['days']} days is about {round(f['days'] / 30.44)} months. We count it as on time because each calendar year had one. "
                         "If “annually” means every 12 months, it was late.", "unclear"))
    if f.get("skipped"):
        rows.append(_row("None in", series(f["skipped"])))
    return rows, [] if on_time else [f"none in {series(f['skipped'])}" if f.get("skipped") else f"{f['late']} day{'' if f['late'] == 1 else 's'} late"]


def on_time(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    if f.get("not_sent") and "due" in f:
        return [_row("On the agency's website", "yes"), _row(f"Went to the {names.body}", f"not yet, as of {us_date(f['as_of'])}"), due_by(f)], []
    if f.get("not_sent"):
        ok = False if f.get("absent") else None
        return [_row("On the agency's website", "yes"), _row(f"Went to the {names.body}", "we found no record of it", ok)], [f"didn't go to the {names.body}"] if f.get("absent") else []
    if "none_in" in f:
        return nothing_that_year(f, "report")
    return _in_time(f, f"Went to the {names.body}", f"{link('vote', f['on'], of='report')}, {f['days']} days after",
                    "within a year of the approval" if f["since"] == "approval" else EACH_YEAR)


def renewal(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    if "none_in" in f:
        return nothing_that_year(f, "vote")
    if f.get("instead") != "report":
        return _in_time(f, "Voted to renew", f"{link('vote', f['on'], of='renewal')}, {f['days']} days after, by {f['instrument'].replace('_', ' ')}", EACH_YEAR)
    rows = [_row("What was voted on", "the yearly report"), _row(f"Vote to renew the {f['law']}", "none", False)]
    if f.get("asks") == "continued_use":
        rows.append(_row("The staff report", "asks for the vote “for continued use” of the equipment"))
    if f.get("where"):
        rows.append(_row(f"The ordinance itself, {f['where']}", "calls for a yearly vote on renewing it"))
    if votes := f.get("votes"):
        for v in votes:
            rows.append(_row("The minutes" if v["by"] == "minutes" else "The meeting site's own record", f"{v['for']} for{', ' + str(v['against']) + ' against' if v.get('against') else ''}"))
        rows.append(_row(f"The {f['instrument']}", "has a number, so we count it as passed"))
    return rows, [f"not on renewing the {f['law']}"]


def each_type(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    if "none_in" in f:
        return nothing_that_year(f, "vote")
    how, label, rows, gaps = f["says"], "Decided that each model met the rules", [], ["no decision on each model"]
    if how == "each_named":
        return [_row(label, "yes, by name", True)], []
    if how == "each_type":
        return [_row(label, "in one sentence, for every type in the report", True), _row("Models it named", "none", False)], ["one decision for everything, with no model named"]
    if how == "title_only":
        rows, gaps = [_row(label, f"we have only the title of the {f['instrument']}, not its text", "unclear")], []
        if f.get("asks") == "approve_report":
            rows.append(_row("The staff report", "doesn't ask for a decision on each model"))
        return rows, gaps
    rows.append(_row(label, "no, only that the equipment as a whole did" if how == "as_a_group" else "no, it only approved the yearly report", False))
    if f.get("where"):
        rows.append(_row(f"The ordinance itself, {f['where']}", "says it must"))
    return rows, gaps


# --- facts a person typed ------------------------------------------------------------

def _as_words(spec: dict, v, names: Names) -> str:
    """A fact that is a number, a day, a model or a few words, as the map says it."""
    says = spec.get("says")
    if "count" in spec:
        return spec["count"][min(v, 2)].format(n=v)
    if "each" in spec:
        return series(spec["each"].format(n=n, name=k) for k, n in v.items())
    if "day" in spec:
        return (says or "{day}").format(day=link(spec["names"], v, of=spec.get("of", "")) if "names" in spec else us_date(v))
    if "models" in spec:
        return series(f"the {names.model(m)}" for m in v)
    if "model" in spec:
        return (says or "the {model}").format(model=names.model(v))
    return (says or "{words}").format(words=v)


def _fill(element: str, f: dict, names: Names) -> dict:
    """What a line's words can use besides its own fact: {body}, and any other fact of the finding."""
    def days(k, v):
        say = (lambda d: link(TYPED[element][k]["names"], d)) if "names" in TYPED[element][k] else us_date
        exact, others = [d for d in v if isinstance(d, str)], [d for d in v if not isinstance(d, str)]
        return " and ".join([*(["on " + series(map(say, exact))] if exact else []), *(f"{d['when']} {say(d['date'])}" for d in others)])
    return {**{k: days(k, v) if TYPED[element].get(k, {}).get("days") else v for k, v in f.items()}, "body": names.body}


def typed_lines(element: str, f: dict, names: Names, cites: list[dict] = ()) -> tuple[list[dict], list[str]]:
    """The table for facts a person typed: a line for each, with the words it rests on (evidence that
    names the line), and the gaps."""
    lines, unsettled, fill = {}, set(), _fill(element, f, names)  # lines: fact -> (line, gaps)
    for key, spec in TYPED[element].items():
        if key not in f or spec.get("hidden"):
            continue
        v, label = f[key], spec["label"].format(body=names.body)
        if odd(v):
            lines[key] = told(label, v), [v["gap"]] if "gap" in v else []
            continue
        if "values" not in spec:
            none = "count" in spec and not v  # nothing to fault
            lines[key] = (_row(label, _as_words(spec, v, names), None if none else spec.get("ok")),
                          [spec["gap"].format(n=v)] if "gap" in spec and not none else [])
            continue
        picked = [spec["values"][x] for x in (v if isinstance(v, list) else [v])]
        ok = next((p["ok"] for p in picked if "ok" in p), spec.get("ok"))
        lines[key] = _row(label, series(p["says"] for p in picked).format(**fill), ok), [p["gap"].format(**fill) for p in picked if "gap" in p]
        unsettled.update(k for p in picked for k in p.get("unsettles", []))
    for key in unsettled & set(lines):
        lines[key] = {**lines[key][0], "ok": "unclear"}, []
    rows = []
    for key, (ln, _) in lines.items():
        if said := [{k: v for k, v in c.items() if k != "line"} for c in cites if c.get("line") == key]:
            ln = {**ln, "cites": said}  # the document's own words for it
        if first := TYPED[element][key].get("before"):  # what the law says, for the line to be read against
            rows.append(_row(first["label"], first["says"].format(body=names.body)))
        rows.append(ln)
    return rows, list(dict.fromkeys(g for _, gaps in lines.values() for g in gaps))


def fact_errors(element: str, facts: dict) -> list[str]:
    """Facts the map has no words for."""
    out, specs = [], TYPED.get(element)
    if element in TABLES:  # typed in the form calculate() gives them
        return []
    if specs is None:
        return [f"no facts are set out for {element} in wording.json"]
    for key, v in facts.items():
        spec = specs.get(key)
        if spec is None:
            out.append(f"{key} isn't one of its facts in wording.json")
        elif spec.get("hidden") or odd(v):
            continue
        elif "values" in spec:
            out += [f"{key}: {x!r} isn't one of its values in wording.json" for x in (v if isinstance(v, list) else [v]) if x not in spec["values"]]
        elif not isinstance(v, int if "count" in spec else dict if "each" in spec else list if "models" in spec else str) or isinstance(v, bool):
            out.append(f"{key}: {v!r} is the wrong kind of value")
    return out


def disagrees(r: dict) -> str:
    """Why a finding's status doesn't fit its table, or "". Yes has no gap, partly has some of each, no and
    done incorrectly have only gaps, and unclear has something unsettled. A flag that is raised has the gap."""
    has = {ok: any(x.get("ok") == ok and "ok" in x for x in r.get("rows", [])) for ok in (True, False, "unclear")}
    right, wrong, unclear, gaps = has[True], has[False], has["unclear"], bool(r.get("gaps"))
    o = {"met": "raised", "not_met": "clear"}.get(r["outcome"], r["outcome"]) if r["element"] in FLAGS else r["outcome"]
    fits = {
        "met": right and not (wrong or gaps), "partial": (right or unclear) and wrong and gaps, "incorrect": wrong and gaps and not right,
        "not_met": wrong and gaps, "indeterminate": unclear and not (wrong or gaps), "raised": wrong and gaps, "clear": not (wrong or gaps),
    }.get(o, not (right or wrong or gaps))
    return "" if fits else f"is {r['outcome']}, but its table has {', '.join(w for w, x in (('right lines', right), ('wrong lines', wrong), ('unclear lines', unclear), ('gaps', gaps)) if x) or 'nothing to show it'}"


# What each finding's facts look like on the page. The function returns the lines, and a short name for
# each gap.
TABLES = {
    "policy_approved": approved_model,
    "acquisition_after_approval": bought_after,
    "use_within_approval": flown,
    "approval_by_ordinance": instrument,
    "policy_covers_new_models": still_describes,
    "posted_policy_not_approved": no_vote_on_it,
    "policy_quantity_sought": policy_wants,
    "report_quantity_sought": report_wants,
    "report_quantity_possessed": quantities,
    "report_each_model": each_model,
    "report_count_mismatch": counts,
    "report_on_time": on_time,
    "renewal_vote": renewal,
    "renewal_per_type_determination": each_type,
    "policy_fiscal_impact": policy_cost,
    "report_costs": report_cost,
    "report_posted": report_posted,
    "community_meeting": community_meeting,
    "proposed_policy_posted_30_days": posted_30_days,
    "approval_regular_meeting": regular_meeting,
    "legacy_process_started": process_started,
    "legacy_cease_use": cease_use,
    "posted_only_in_packet": only_in_packet,
}
# Outcomes that have gaps to name. For a flag, that is when it is raised.
SHORT = {"partial", "incorrect", "not_met"}
FLAGS = {"exigent_bypass_clause", "ordinance_exigent_bypass", "no_complaints_no_channel", "open_ended_uses", "posted_only_in_packet",
         "posted_policy_not_approved", "prior_use_finding_unsupported", "report_count_mismatch"}


def worded(r: dict, names: Names) -> dict:
    """The finding with its `rows` and `gaps`, written from its facts and from the lines a person
    added (`also`)."""
    el, f, also = r["element"], r.get("facts"), r.get("also", [])
    rows, gaps = [], []
    if f and f.get("unlisted"):
        rows, gaps = not_in_policy(el, f, names)
    elif f and el in TABLES:
        rows, gaps = TABLES[el](f, names)
    elif f and el in TYPED:
        rows, gaps = typed_lines(el, f, names, r.get("evidence", []))
    # A calculated line takes the words that are for it, as a typed one does (typed_lines).
    said = lambda key: [{k: v for k, v in c.items() if k != "line"} for c in r.get("evidence", []) if c.get("line") == key]
    rows = [{**{k: v for k, v in x.items() if k != "key"}, **({"cites": c} if (c := said(x["key"])) else {})} if "key" in x else x for x in rows]
    rows = rows + [told(x["about"], x) for x in also]
    rows = [linked(x, names.find, (r.get("subject") or {}).get("type") or "") for x in rows]
    gaps = [unmarked(g) for g in gaps] + [x["gap"] for x in also if "gap" in x]
    return {**r, **({"rows": rows} if rows else {}), **({"gaps": gaps} if gaps and (r["outcome"] in SHORT) != (el in FLAGS) else {})}
