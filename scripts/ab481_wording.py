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


WORDS = {
    "report_count_mismatch": count_mismatch,
}


def say(r: dict, names: Names) -> str:
    """The sentences for one finding, from its facts. "" if the page needs none."""
    return WORDS[r["element"]](r["facts"], names) if r["element"] in WORDS and r.get("facts") else ""


def worded(r: dict, names: Names) -> dict:
    """The finding with `notes` written from its facts. One with a typed note keeps it."""
    text = "" if r.get("notes") else say(r, names)
    return {**r, "notes": text} if text else r
