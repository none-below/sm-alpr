#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
The one place that turns AB 481 facts into sentences for the page.

A finding holds facts: numbers, dates, model ids. WORDS maps a rubric element to the
function that says them, and say() writes a finding's `notes` from its `facts` on every
build. So a new document changes the numbers and the sentence follows, and wording can be
changed here for every agency at once. Nothing written here is stored.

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


def _new_drones(c: dict) -> str:
    many = c.get("count")
    return f"{many or ''} new drone{'' if many == 1 else 's'}".strip() + (f", on a {c['years']}-year contract" if c.get("years") else "")


def _contract(c: dict) -> str:
    each = f"{money(c['each_year'])} a year"
    paid = f"{money(c['first'])} the first year and {money(c['each_year'])} each year after" if c.get("first") else each
    if c.get("also"):
        return f"The contract of {us_date(c['date'])} costs {paid} for drones and {c['also']}."
    return f"The drone contract of {us_date(c['date'])} costs {paid}."


def policy_cost(f: dict, names: Names) -> str:
    price, yearly = f.get("price"), f.get("yearly")
    theirs = ", because another agency owns it" if f.get("theirs") else ""
    if price and yearly and price["how"] == yearly["how"] == "none":
        return f"It says there is no cost{theirs}."
    out = []
    if price and yearly and price["how"] == yearly["how"] == "together" and not price.get("types"):
        out.append(f"It gives {cost(price)} to start and {cost(yearly)} a year for all the drones together, and nothing for each model.")
        price = yearly = None
    elif not price:
        out.append("It gives no price.")
    elif price["how"] == "hidden":
        out.append("Its price is only in the file's hidden text, not on the page.")
    elif price["how"] == "together":
        out.append(f"It gives one price, {cost(price)}, for the {series(map(names.model, price['types']))} together.")
    elif price.get("each"):
        out.append("It gives a price for each model.")
    elif price["how"] == "alone":
        out.append(f"It gives {cost(price)} for {_new_drones(price)}." if price["for"] in ("buy", "plan") and price.get("count")
                   else f"It gives {cost(price)} to start." if price.get("about") else f"It gives a price of {cost(price)}.")
    together = f"one figure for {'several' if (yearly or {}).get('types') else 'all the'} drones together, "
    if yearly and yearly["how"] in ("alone", "together"):
        out.append(f"For the yearly cost it gives {together if yearly['how'] == 'together' else ''}"
                   f"{cost(yearly)}{', for ' + yearly['covers'] if yearly.get('covers') else ''}.")
    elif yearly:
        out.append(f"It says there is no yearly cost{theirs}." if yearly["how"] == "none" else "It says the yearly cost is still to be worked out.")
    elif not out[0].endswith("each model."):
        out.append("It gives no yearly cost.")
    if later := f.get("later"):
        out.append(f"The report {'titled' if later.get('titled') else 'for'} {later.get('titled') or later['year']} puts the year's cost at "
                   f"{cost(later)}{', for ' + drones(later['drones']) if later.get('drones') else ''}.")
    if f.get("contract"):
        out.append(_contract(f["contract"]))
    return " ".join(out)


def report_cost(f: dict, names: Names) -> str:
    if f.get("theirs"):
        return "It gives no cost, because another agency owns and runs these drones."
    out, y = [], f.get("yearly")
    if y and "amount" in y:
        text = f"It gives one total for the year, {cost(y)}" if y["for"] == "total" else \
            f"It gives {cost(y)} a year to run {'all the drones together' if y['how'] == 'together' else 'its drones'}"
        if y["for"] == "total":
            text += f", for {y['covers']}" if y.get("covers") else ", and doesn't say what that covers"
        out.append(text + ".")
        if same := f.get("same_as"):
            when = f", when it counted {drones(same['then'])} and not {same['now']}" if same.get("then") else ""
            out.append(f"That is the same as in the {same['policy']} policy." if "policy" in same
                       else f"That is the same as in the report before it{when}.")
    else:
        out.append("It gives no yearly cost." if not y else "It says there is no yearly cost." if y["given"] == "none"
                   else "It says the yearly cost is still to be worked out.")
    buy, plan, training, staff = (f.get(k, {}) for k in ("buy", "plan", "training", "staff"))
    paid = [f"{cost(buy)} for {_new_drones(buy)}"] if buy.get("amount") else []
    paid += [f"{cost(training)} for training"] if "amount" in training else []
    if paid:
        out.append(f"It gives {series(paid)}.")
    if "amount" in plan:
        out.append(f"It expects to spend {cost(plan)} on {_new_drones(plan)}.")
    elif plan:
        out.append("It says the price of new drones is still to come.")
    whose = {}
    for o in f.get("others", []):
        whose.setdefault("the copy on the agency's website" if o["kind"] == "annual_report" else "the staff report with it", []).append(o)
    for who, rows in whose.items():
        if said := [f"{cost(o)} for {'the drones' if o['for'] in ('buy', 'plan') else o['for']}" for o in rows if o["for"] != "funds"]:
            out.append(f"{who[0].upper()}{who[1:]} says {series(said)}.")
        if other := [o["from"] for o in rows if o["for"] == "funds"]:
            out.append(f"It says the money comes from {series(f['funds'])}, and {who} says {series(other)}.")
    if staff.get("only"):
        out.append(f"For staff it gives only {cost(staff)}, for {staff['only']}.")
    if training.get("given") == "unpriced":
        out.append("It calls for training and gives no cost for it.")
    said = {k for k, c in (("staff", staff), ("training", training)) if c}
    if left := [k for k in f["missing"] if k != "funds" and k not in said]:
        out.append(f"It gives no {series(left, 'or')} cost.")
    if "funds" in f["missing"]:
        out.append("It doesn't say where the money for next year will come from.")
    if f.get("contract"):
        out.append(_contract(f["contract"]))
    return " ".join(out)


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
    "policy_fiscal_impact": policy_cost,
    "report_costs": report_cost,
    "report_count_mismatch": count_mismatch,
}


def say(r: dict, names: Names) -> str:
    """The sentences for one finding, from its facts. "" if the page needs none."""
    return WORDS[r["element"]](r["facts"], names) if r["element"] in WORDS and r.get("facts") else ""


def worded(r: dict, names: Names) -> dict:
    """The finding with `notes` written from its facts. One with a typed note keeps it."""
    text = "" if r.get("notes") else say(r, names)
    return {**r, "notes": text} if text else r
