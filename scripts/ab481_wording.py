#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
The one place that turns AB 481 facts into sentences for the page.

A finding holds facts: numbers, dates, model ids. WORDS maps a rubric element to the
function that says them, and say() writes a finding's `notes` from its `facts` on every
build. So a new document changes the numbers and the sentence follows, and wording can be
changed here for every agency at once. Nothing written here is stored. TABLES does the same
for findings that need no sentences: rows, and the gaps counted from them.

The facts a person types have their words in assets/ab481/wording.json: which facts a finding
can hold, what each can be, and how the page says it. typed_lines() reads that map.

A function gets the finding's facts and a Names, and returns plain sentences. It may only
use what the facts hold. If a sentence needs something more, add it to the facts.
"""

import json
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
    """What facts leave as ids: model names, and what the governing body is called."""
    models: dict = field(default_factory=dict)
    body: str = "governing body"

    def model(self, m: str) -> str:
        return self.models.get(m, m)


def series(names, joiner="and") -> str:
    a = list(names)
    return f" {joiner} ".join(a) if len(a) < 3 else f"{', '.join(a[:-1])} {joiner} {a[-1]}"


def us_date(d: str) -> str:
    y, *rest = d.split("-")
    return "/".join([str(int(x)) for x in rest] + [y])


def drones(n: int) -> str:
    return "no drones" if n == 0 else f"{n} drone{'' if n == 1 else 's'}"


# --- report_count_mismatch -----------------------------------------------------

def _by_model(models: dict, names: Names) -> str:
    return series(f"{n} of the {names.model(m)}" for m, n in models.items())


def _own_count(c: dict, names: Names) -> str:
    """One count that differs from the report's."""
    n, other = c["report"], c["other"]
    if c["against"] == "approved_list":
        return f"The approved list has {other}. No record on file shows one lost or retired."
    if c["against"] == "order":
        return (f"It says the agency wants {_by_model(n, names)}. The {c['kind'].replace('_', ' ')} of "
                f"{us_date(c['date'])} is for {_by_model(other, names)}.")
    if c["against"] == "record":
        said = f"{A_DOCUMENT.get(c['kind'], 'another record').capitalize()} dated {us_date(c['date'])} says {other}"
        said += ", and doesn't say whether that's all of them." if c.get("covers") == "unstated" else "."
        if c.get("ordered"):
            said += f" {n} is the number in the {us_date(c['ordered'])} purchase."
        return said
    if c.get("of"):  # uses, not drones
        return f"The report before it said {other}."
    out = [f"The report before it had {other}."]
    if c.get("bought"):
        out.append(f"Records on file show {c['bought']} more bought since, which makes {other + c['bought']}.")
    if "said_bought" in c:
        out.append("The agency says none were bought in between." if not c["said_bought"]
                   else f"It says {c['said_bought']} were bought.")
    if c.get("gone"):
        out.append(f"It no longer lists the {series((names.model(m) for m in c['gone']), 'or the')}, and no record on file "
                   "says what became of them.")
    return " ".join(out)


def _same_count(c: dict) -> str:
    more = f", plus the {c['bought']} bought since" if c.get("bought") else ""
    if c["against"] == "approved_list":
        return "the approved list"
    if c["against"] == "last_report":
        return f"the report before it{more}"
    if c["against"] == "order":
        return f"the order of {us_date(c['date'])}"
    return f"{A_DOCUMENT.get(c['kind'], 'another record')} dated {us_date(c['date'])}{more}"


def _owner_row(o: dict, names: Names) -> str:
    out = []
    if o["differs"].get("approved"):
        out.append(f"It lists {drones(o['report'])} from {o['owner']}. The approved list has {o['approved'] or 'none'}.")
    if swap := o.get("models"):
        out.append(f"For {o['owner']}, it lists the {series(map(names.model, swap['report']))} where the approved list has "
                   f"the {series(map(names.model, swap['approved']))}.")
    if o["differs"].get("theirs"):
        out.append(f"It says {o['owner']} has {drones(o['report'])}. {o['owner'][0].upper()}{o['owner'][1:]}'s own report "
                   f"of {us_date(o['theirs']['date'])} says {o['theirs']['n']}.")
    return " ".join(out)


def count_mismatch(f: dict, names: Names) -> str:
    counts, owners = f.get("counts", []), f.get("owners", [])
    bad = [c for c in counts if c["differs"]]
    out = []
    for of in dict.fromkeys(c.get("of") for c in bad if c.get("of")):  # how often it was used
        mine = [c for c in bad if c.get("of") == of]
        out.append(f"The report says the {of} were used {mine[0]['report']} times.")
        out += [_own_count(c, names) for c in mine]
    mine = [c for c in bad if not c.get("of")]
    if any(c["against"] != "order" for c in mine):
        out.append(f"The report lists {drones(mine[0]['report'])} of the agency's own.")
    out += [_own_count(c, names) for c in mine]
    rows = [o for o in owners if any(o["differs"].values())]
    if len(owners) > 1 and rows:  # the page shows these as a table
        against = [w for k, w in (("approved", "the approved list"), ("models", "the approved list"),
                                  ("theirs", "what those agencies' own reports say")) if any(o["differs"].get(k) for o in rows)]
        out.append(f"Its entries for other agencies' drones don't match {series(dict.fromkeys(against), 'or')}.")
    else:
        out += [_owner_row(o, names) for o in rows]
    if f.get("repeats"):
        out.append(f"Its list is the same as the one in the report for {f['repeats']}, not the one from the year before.")
    if out:
        return " ".join(out)
    same = [_same_count(c) for c in sorted(counts, key=lambda c: (c["against"] != "approved_list", bool(c.get("bought")))) if not c["differs"]]
    if owners:
        if any(o.get("approved") is not None for o in owners):
            same.insert(0, "the approved list")
        if any(o.get("theirs") for o in owners):
            same.append("those agencies' own reports")
    return f"The report's count matches {series(dict.fromkeys(same))}." if same else ""


# --- costs --------------------------------------------------------------------

def money(x) -> str:
    if isinstance(x, list):
        return " to ".join(money(v) for v in x)
    return f"${x:,.2f}" if x != int(x) else f"${int(x):,}"


def cost(c: dict) -> str:
    return ("about " if c.get("about") else "") + money(c["amount"])


def _row(label: str, says: str, ok: bool | str | None = None) -> dict:
    """One line of a finding's table. ok: whether that is what the law asks for, "unclear" if it can be
    read either way, None for a figure to compare with."""
    return {"label": label, "says": says, **({} if ok is None else {"ok": ok})}


def odd(v) -> bool:
    """Whether a fact is an odd case, that has words to show in place of its value."""
    return isinstance(v, dict) and "text" in v


def told(label: str, v: dict) -> dict:
    """The line for an odd case: its own words. right: whether it is what the law asks for."""
    return _row(label, v["text"], v.get("right"))


def _for_drones(c: dict) -> str:
    """" for 2 drones, on a 5-year contract"."""
    return (f" for {drones(c['count'])}" if c.get("count") else "") + (f", on a {c['years']}-year contract" if c.get("years") else "")


def _contract(c: dict) -> dict:
    paid = f"{money(c['first'])} the first year, then {money(c['each_year'])} a year" if c.get("first") else f"{money(c['each_year'])} a year"
    return _row(f"Contract of {us_date(c['date'])}", paid + (f", for drones and {c['also']}" if c.get("also") else ""))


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

def policy_wants(f: dict, names: Names) -> str:
    if "wants" in f:
        return ""
    if f.get("together"):
        return f"It gives one number, {f['held']}, for {f['together']} models together, and doesn't say how many more it wants."
    if f.get("held") is None:
        return "It gives no number for this model."
    return f"It says how many {'another agency' if f.get('theirs') else 'the agency'} has, and not how many more it wants."


def _order(a: dict, names: Names, body: str) -> str:
    """An order, price quote or plan from after a report."""
    what = f"The {'price quote' if a['kind'] == 'quote' else a['kind']} of {us_date(a['date'])}{', the same day,' if a.get('same_day') else ''}"
    if a.get("unnamed") and a["kind"] != "plan":
        also = "also " if len(a["models"]) > len(a["unnamed"]) else ""
        return f"{what} is {also}for {_by_model(a['unnamed'], names)}, which this report doesn't name."
    known = a["models"] and sum(a["models"].values()) == a["n"]
    text = f"{what} is for {_by_model(a['models'], names) if known else drones(a['n'])}."
    return f"{text} The item was {a['action']}, with no vote." if a.get("action") else text


def report_wants(f: dict, names: Names) -> str:
    who, n, models = f.get("owner", "the agency"), f.get("n"), f.get("models", {})
    out, extra = [], [*f.get("after", []), *([1] if f.get("next_has") or f.get("open") or f.get("told") or f.get("next_bought", 0) > (n or 0) else [])]
    given = f.get("given")
    if given == "vague":
        out.append(f"It says {who} may get more drones, with no number or model.")
    elif given == "bought":
        out.append("Where its plans belong, it lists drones already bought.")
    elif given == "na":
        out.append("It says “N/A” for more drones.")
    elif n == 0:
        out.append(f"It says {who} didn't plan to get more drones." if extra else "")
    elif not models:
        out.append(f"It says {who} wanted {n} more drone{'' if n == 1 else 's'}, and names no model.")
        if f.get("policy_names"):
            out.append(f"The policy approved that day names the {series(map(names.model, f['policy_names']))}.")
        if b := f.get("before"):
            out.append(f"The {b['kind']} of {us_date(b['date'])}, before this report, is for {_by_model(b['models'], names)}.")
    elif extra:
        out.append(f"It names {len(models)} models it wanted, {drones(n)} in all." if len(models) > 3 else f"It says {who} wanted {_by_model(models, names)}.")
    if f.get("told"):
        out.append(f"On {us_date(f['told'])}, before this report, it had told the {names.body} it was looking at more.")
    if f.get("next_bought", 0) > sum(a["n"] for a in f.get("after", [])):
        out.append(f"The next report says {f['next_bought']} were bought.")
    else:
        out += [_order(a, names, names.body) for a in f.get("after", [])]
    if f.get("next_has"):
        out.append(f"The next report has {_by_model(f['next_has'], names)}, which this one doesn't name.")
    if o := f.get("open"):
        out.append(f"On {us_date(o['date'])} the agency accepted a {money(o['amount']) + ' ' if o.get('amount') else ''}{o['kind']} for more drones. "
                   "The report doesn't mention it, and we don't know what was bought.")
    return " ".join(x for x in out if x)


# --- on the website, and when ------------------------------------------------------

def off(n: int, before="before", after="after") -> str:
    """How far one day is from another: "6 days after"."""
    return "the same day" if n == 0 else f"{abs(n)} day{'' if abs(n) == 1 else 's'} {after if n > 0 else before}"


def dates(ds) -> str:
    return series(map(us_date, ds))


ON_PAGE, NOT_ON_PAGE = "on the page", "not on the page"
# Where a community meeting was announced (meeting `announced`).
CHANNEL = {"agency_page": "the military equipment page", "website": "its website", "social_media": "social media",
           "city_calendar": "the City's calendar"}


def report_posted(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows = [_row(f"Website, {us_date(f['as_of'])}", ON_PAGE if f["linked"] else NOT_ON_PAGE, f["linked"])]
    if "old_link" in f:
        rows.append(_row("Its old address", "still opens" if f["old_link"] else "no longer opens", f["old_link"]))
    if f.get("seen"):
        first, last = f["seen"][0], f["seen"][-1]
        rows.append(_row("On it before", f"{us_date(first)}{f' to {us_date(last)}' if last != first else ''}, in saved copies"))
    if f.get("without"):
        rows.append(_row("Not on it", f"{dates(f['without'])}, in saved copies"))
    if f.get("said"):
        rows.append(_row("The agency says", f"posted {us_date(f['said'])}"))
    if f.get("file_made"):
        rows.append(_row("File made", us_date(f["file_made"])))
    if f.get("sent"):
        rows.append(_row(f"Went to the {names.body}", us_date(f["sent"])))
    return rows, [] if f["linked"] else ["no link on the page" if f.get("old_link") else "not on the website"]


def community_meeting(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps, council, public, sent = [], [], f.get("council"), f.get("public"), f.get("sent")
    if odd(f.get("held")):
        rows.append(told("Meeting", f["held"]))
    elif f.get("none"):
        rows.append(_row("Meeting", "we found no record of one"))
    if council:
        rows.append(_row(f"At the {names.body}", f"{us_date(council['on'])}, {IN_ONE_VOTE if council['consent'] else OWN_ITEM}",
                         None if f.get("none") else "unclear" if council["consent"] else True))
        if not f.get("none"):
            rows.append(_row("Report public", "we don't know when", "unclear"))
    if "on" not in f:
        return rows, gaps
    if f["kind"] == "council":
        rows.append(_row("Meeting", f"the {names.body}'s own, {us_date(f['on'])}, {IN_ONE_VOTE if f['consent'] else OWN_ITEM}",
                         "unclear" if f["consent"] else True))
    else:
        where = f"at {f['event']}" if f.get("event") else ""
        if f["kind"] == "commission":
            where = f"at the {f['body']}"
        elif f.get("venue"):
            where += f"{', ' if where else 'at '}{f['venue']}"
        rows.append(_row("Meeting", f"{us_date(f['on'])}, {where}", True))
    if odd(public):
        rows.append(told("Report public", public))
    elif f.get("not_by"):
        rows.append(_row("Report public", f"not yet on {us_date(f['not_by'])}", False))
        gaps.append("held before the report was public")
    elif not public:
        rows.append(_row("Report public", "we don't know when", None if f["kind"] == "council" and not f["consent"] else "unclear"))
    elif public["days"] < 0:
        rows.append(_row("Report public", f"by {us_date(public['on'])}, {off(-public['days'])} the meeting, and we don't know if it was sooner", "unclear"))
    else:
        by = {"file_made": "file made ", "commission_copy": "commission's copy made ", "saved_copy": "on the page by ", "packet": "in the packet posted "}.get(public["how"], "")
        rows.append(_row("Report public", f"{by}{us_date(public['on'])}, {off(-public['days'])} the meeting", public["days"] <= 30))
        gaps += [f"{public['days']} days after the report came out, not 30"] if public["days"] > 30 else []
    if sent:
        rows.append(_row(f"Went to the {names.body}", f"{us_date(sent['on'])}, {off(sent['days'])} the meeting" if sent["days"] else f"{us_date(sent['on'])}, the same day",
                         "unclear" if sent["days"] > 30 and not gaps and public and public.get("days", 0) >= 0 else None))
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
    rows = [_row("Hearing", us_date(f["hearing"]))]
    if f.get("no_policy"):
        return [_row("Vote", us_date(f["hearing"])), _row("Draft policy", "none, only a purchase", False)], ["no policy to read"]
    best = next(p for p in f["posted"] if not p.get("older_text"))
    for p in f["posted"]:
        text = f"{us_date(p['on'])}, {off(p['days'], 'after', 'ahead')}{', an older text' if p.get('older_text') else ''}{', without ' + p['without'] if p.get('without') else ''}"
        rows.append(_row(POSTED_HOW[p["how"]], text, p["days"] >= 30 if p is best else None))
    return rows, [f"{best['days']} days ahead, not 30"] if best["days"] < 30 else []


HEARD = {"introduced": "Introduced", "first_reading": "Introduced", "second_reading": "Adopted", "adopted": "Adopted"}
MEETING_TYPE = {"regular": "a regular meeting", "special": "a special meeting", "adjourned": "an adjourned meeting", "study_session": "a study session"}


def regular_meeting(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows = []
    for h in f["hearings"]:
        text = f"{us_date(h['on'])}, at {MEETING_TYPE.get(h['type'], h['type'])}"
        if "consent" in h:
            text += f", {IN_ONE_VOTE if h['consent'] else OWN_ITEM}"
        if h.get("speakers") is not None:
            text += ", no one spoke" if h["speakers"] == 0 else f", {h['speakers']} speaker{'' if h['speakers'] == 1 else 's'}"
        rows.append(_row(HEARD.get(h["action"], h["action"].capitalize()), text, h["type"] == "regular"))
    odd_ones = [h for h in f["hearings"] if h["type"] != "regular"]
    return rows, [f"{HEARD.get(h['action'], h['action']).lower()} at {MEETING_TYPE.get(h['type'], h['type'])}" for h in odd_ones]


def process_started(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    ok, rows = f["sent"] <= "2022-05-01", []
    rows.append(_row(f"Went to the {names.body}", us_date(f["sent"]) + (f", to set the {us_date(f['to_set_hearing'])} hearing" if f.get("to_set_hearing") else ""), ok))
    if f.get("posted"):
        rows.append(_row("Draft posted", us_date(f["posted"]), True))
    return rows, [] if ok else [f"reached the {names.body} {us_date(f['sent'])}, not by 5/1/2022"]


def cease_use(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    return [_row(f"Went to the {names.body}", us_date(f["sent"])), _row("Approved", f"{us_date(f['approved'])}, {off(f['days'], after='later')}", True)], []


def only_in_packet(f: dict, names: Names) -> tuple[list[dict], list[str]]:
    rows, gaps = [], []
    for d in f.get("documents", []):
        what = f"Policy of {us_date(d['policy'])}" if "policy" in d else f"Report {'titled' if d.get('titled') else 'for'} {d.get('titled') or d['report']}"
        rows.append(_row(what, f"in the {us_date(d['packet'])} packet, {NOT_ON_PAGE} {us_date(d['as_of'])}", False))
        gaps.append(what[0].lower() + what[1:])
    if f.get("unlinked"):
        rows.append(_row(f"Older report{'s' if len(f['unlinked']) > 1 else ''}, {series(map(str, f['unlinked']))}", "still open at their old addresses, no link on the page"
                         if len(f["unlinked"]) > 1 else "still opens at its old address, no link on the page"))
    if f.get("all"):
        rows.append(_row("Yearly reports", "all on the page", True))
    return rows, gaps


# --- yearly votes ----------------------------------------------------------------

def missing(f: dict, what: str) -> str:
    """A year with no report or vote on file."""
    last = f"The last {what} was on {us_date(f['last'])}. " if f.get("last") else ""
    return f"{last}We found none in {f['none_in']}, as of {us_date(f['as_of'])}."


def on_time(f: dict, names: Names) -> str:
    if f.get("not_sent"):
        return f"The report is on the agency's website, but we found no record that it went to the {names.body}."
    return missing(f, "report") if "none_in" in f else ""


def renewal(f: dict, names: Names) -> str:
    if "none_in" in f:
        return missing(f, "vote")
    if f.get("instead") != "report":
        return ""
    out = [f"The {names.body} approved the yearly report, and held no vote on renewing the {f['law']}."]
    if f.get("asks") == "continued_use":
        out.append("The staff report asked for that “for continued use” of the equipment.")
    if f.get("where"):
        out.append(f"The ordinance itself, {f['where']}, calls for a yearly vote on renewing it.")
    if votes := f.get("votes"):
        for v in votes:
            who = "The minutes have" if v["by"] == "minutes" else "The meeting site's own record has"
            out.append(f"{who} {v['for']} votes for it{' and ' + str(v['against']) + ' against' if v.get('against') else ''}.")
        out.append(f"The {f['instrument']} has a number, so we count it as passed.")
    return " ".join(out)


def each_type(f: dict, names: Names) -> str:
    if "none_in" in f:
        return missing(f, "vote")
    how = f.get("says")
    if how == "each_type":
        return f"The {names.body} said in one sentence that every type in the report complied. It named no model."
    if how == "as_a_group":
        return f"The {names.body} said the equipment as a whole met the standards. It named no model."
    if how == "title_only":
        asked = " The staff report doesn't ask for a decision on each model." if f.get("asks") == "approve_report" else ""
        return f"We have only the title of the {f['instrument']}, not its text.{asked}"
    if how == "nothing":
        must = f" The ordinance itself, {f['where']}, says it must." if f.get("where") else ""
        return f"The {names.body} approved the yearly report without deciding whether each model met the standards.{must}"
    return ""


# --- facts a person typed ------------------------------------------------------------

def _as_words(spec: dict, v, names: Names) -> str:
    """A fact that is a number, a day, a model or a few words, as the map says it."""
    says = spec.get("says")
    if "count" in spec:
        return spec["count"][min(v, 2)].format(n=v)
    if "each" in spec:
        return series(spec["each"].format(n=n, name=k) for k, n in v.items())
    if "day" in spec:
        return (says or "{day}").format(day=us_date(v))
    if "models" in spec:
        return series(f"the {names.model(m)}" for m in v)
    if "model" in spec:
        return (says or "the {model}").format(model=names.model(v))
    return (says or "{words}").format(words=v)


def typed_lines(element: str, f: dict, names: Names) -> tuple[list[dict], list[str]]:
    """The table for facts a person typed: a line for each, and the gaps."""
    lines, unsettled = {}, set()  # fact -> (line, gaps)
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
        lines[key] = _row(label, series(p["says"] for p in picked).format(body=names.body), ok), [p["gap"] for p in picked if "gap" in p]
        unsettled.update(k for p in picked for k in p.get("unsettles", []))
    for key in unsettled & set(lines):
        lines[key] = {**lines[key][0], "ok": "unclear"}, []
    return [ln for ln, _ in lines.values()], list(dict.fromkeys(g for _, gaps in lines.values() for g in gaps))


def fact_errors(element: str, facts: dict) -> list[str]:
    """Facts the map has no words for."""
    out, specs = [], TYPED.get(element)
    if element in WORDS or element in TABLES:  # typed in the form calculate() gives them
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
    incorrectly have only gaps, and unclear has something unsettled. A flag that is raised has the gap."""
    has = {ok: any(x.get("ok") == ok and "ok" in x for x in r.get("rows", [])) for ok in (True, False, "unclear")}
    right, wrong, unclear, gaps = has[True], has[False], has["unclear"], bool(r.get("gaps"))
    o = {"met": "raised", "not_met": "clear"}.get(r["outcome"], r["outcome"]) if r["element"] in FLAGS else r["outcome"]
    fits = {
        "met": right and not (wrong or gaps), "partial": (right or unclear) and wrong and gaps, "incorrect": wrong and gaps and not right,
        "not_met": wrong and gaps, "indeterminate": unclear and not (wrong or gaps), "raised": wrong and gaps, "clear": not (wrong or gaps),
    }.get(o, not (right or wrong or gaps))
    return "" if fits else f"is {r['outcome']}, but its table has {', '.join(w for w, x in (('right lines', right), ('wrong lines', wrong), ('unclear lines', unclear), ('gaps', gaps)) if x) or 'nothing to show it'}"


WORDS = {
    "policy_quantity_sought": policy_wants,
    "report_quantity_sought": report_wants,
    "report_on_time": on_time,
    "renewal_vote": renewal,
    "renewal_per_type_determination": each_type,
    "report_count_mismatch": count_mismatch,
}

# Findings the page shows as a table: what the law asks for, and what the document gives. The
# function returns the rows and a short name for each gap, so "partly" can say how many there are.
TABLES = {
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
FLAGS = {"exigent_bypass_clause", "no_complaints_no_channel", "open_ended_uses", "posted_only_in_packet",
         "posted_policy_not_approved", "prior_use_finding_unsupported", "report_count_mismatch"}


def say(r: dict, names: Names) -> str:
    """The sentences for one finding, from its facts. "" if the page needs none."""
    return WORDS[r["element"]](r["facts"], names) if r["element"] in WORDS and r.get("facts") else ""


def worded(r: dict, names: Names) -> dict:
    """The finding with its `rows` and `gaps`, or its `notes`, written from its facts and from the lines a
    person added (`also`). One with a typed note keeps it."""
    extra = [told(x["about"], x) for x in r.get("also", [])]
    found = [x["gap"] for x in r.get("also", []) if "gap" in x]
    if r.get("notes") or not r.get("facts"):
        return {**r, "rows": extra} if extra else r
    if r["element"] in TABLES or r["element"] in TYPED:
        rows, gaps = TABLES[r["element"]](r["facts"], names) if r["element"] in TABLES else typed_lines(r["element"], r["facts"], names)
        gaps = gaps + found
        return {**r, "rows": rows + extra, **({"gaps": gaps} if gaps and (r["outcome"] in SHORT) != (r["element"] in FLAGS) else {})}
    text = say(r, names)
    return {**r, **({"notes": text} if text else {}), **({"rows": extra} if extra else {})}
