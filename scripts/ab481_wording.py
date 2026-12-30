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

A function gets the finding's facts and a Names, and returns plain sentences. It may only
use what the facts hold. If a sentence needs something more, add it to the facts.
"""

from dataclasses import dataclass, field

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


def _row(label: str, says: str, ok: bool | None = None) -> dict:
    """One line of a finding's table. ok: whether that is what the law asks for, None for a figure to compare with."""
    return {"label": label, "says": says, **({} if ok is None else {"ok": ok})}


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
}


def say(r: dict, names: Names) -> str:
    """The sentences for one finding, from its facts. "" if the page needs none."""
    return WORDS[r["element"]](r["facts"], names) if r["element"] in WORDS and r.get("facts") else ""


def worded(r: dict, names: Names) -> dict:
    """The finding with its `rows` and `gaps`, or its `notes`, written from its facts. One with a typed note keeps it."""
    if r.get("notes") or not r.get("facts"):
        return r
    if r["element"] in TABLES:
        rows, gaps = TABLES[r["element"]](r["facts"], names)
        return {**r, "rows": rows, **({"gaps": gaps} if gaps else {})}
    text = say(r, names)
    return {**r, "notes": text} if text else r
