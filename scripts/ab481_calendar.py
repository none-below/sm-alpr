#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
What AB 481 asks of an agency next, and calendar entries for it.

next_due() works out the dates from the record: the first yearly report is due a year after
the approval, a later report or vote by the end of the calendar year after the last one
(rubric decision annual_timing), and the public meeting within 30 days of a report's
release. Nothing is typed in, so a new report or vote moves
the date on the next build.

Each date still ahead gets two calendar entries: one early enough to catch the meeting,
which is usually about a year after the last one, and one on the due date. Their text says
how to check whether it has been scheduled, for
someone reading it months from now. build_ab481_report.py puts them on the page and in
docs/data/ab481/<key>.ics, which people can also subscribe to.

A date already past when the records were last checked is overdue, not predicted, so it
gets no entry. The entries for the agency's other dates mention it.
"""

from datetime import date, timedelta

import ab481_findings as fnd
from ab481_wording import us_date  # noqa: E402

SITE = "https://none-below.github.io/sm-alpr/"
MEETING_DAYS = 30  # § 7072(b)
AHEAD = {"report": 30, "vote": 30, "meeting": 14}  # days before the date it is likely by to start looking
LAW = "AB 481, the California law on police drones and other military equipment,"


def next_due(rec: dict) -> list[dict]:
    """The next report, vote and public meeting, soonest first. Nothing before the first approval.

    last and since are what the time is counted from, and likely is the day a year after the last one came up at a meeting. posted: a newer report the agency put
    out that has no record of reaching the governing body, so it doesn't restart the year.
    partly: a later vote taken in place of the yearly one, and the next due date if it counts."""
    adopted = fnd.adopted_events(rec)
    if not adopted:
        return []
    checked = rec.get("checked") or ""
    reports = sorted(rec.get("annual_reports", []), key=lambda r: r["year"])
    first = {"last": adopted[0]["adopted"], "since": "approval", "cite": approval_cite(adopted[0], rec)}
    out = []

    def add(duty, due, **more):
        out.append({"duty": duty, "due": due.isoformat(), "overdue": due.isoformat() < checked, **more})

    sent = [r for r in reports if fnd.received(r, rec)]
    row, met = first, first["last"]
    if sent:
        r = sent[-1]
        said = (r.get("submitted") or {})
        row = {"last": fnd.received(r, rec), "since": "report", "cite": fnd.report_cite(r),
               "item": item_title(rec, said.get("meeting"), said.get("item"))}
        met = fnd.report_date(r, rec)  # the agency can have sent it weeks before the meeting people can go to
    newer = [r for r in reports if r.get("released") and not fnd.received(r, rec) and (not sent or r["year"] > sent[-1]["year"])]
    if newer:
        row = {**row, "posted": {"date": newer[-1]["released"], "cite": fnd.report_cite(newer[-1])}}
    add("report", fnd.year_after(row["last"]) if row["since"] == "approval" else fnd.yearly_due(row["last"]), likely=fnd.year_after(met).isoformat(), **row)

    votes = [{"last": a["adopted"], "since": "approval", "cite": approval_cite(a, rec)} for a in adopted]
    votes += [{"last": v["date"], "since": "renewal", "cite": fnd.plain(v["sources"][0]),
               "item": item_title(rec, v["meeting"], v.get("item"))} for v in fnd.renewals(rec)]
    row = max(votes, key=lambda v: (v["last"], v["since"] == "renewal"))  # both on one day are the same vote
    half = {(x.get("subject") or {}).get("id") for x in rec.get("results", []) if x["element"] == "renewal_vote" and x["outcome"] == "incorrect"}
    partly = [(fnd.meeting_date(rec, v["meeting"]), v) for v in rec.get("renewal_events", []) if v["id"] in half and v.get("result") != "renewed"]
    if partly:
        on, v = max(partly, key=lambda p: p[0])
        if on > row["last"]:
            row = {**row, "partly": {"date": on, "due": fnd.yearly_due(on).isoformat(), "cite": fnd.plain(v["sources"][0])}}
    add("vote", fnd.yearly_due(row["last"]), likely=fnd.year_after(row["last"]).isoformat(), **row)

    # Only while its 30 days are running. After that the yearly table says whether it was held.
    if reports and reports[-1].get("released") and not reports[-1].get("community_meeting"):
        r = reports[-1]
        due = date.fromisoformat(r["released"]) + timedelta(MEETING_DAYS)
        judged = any(x["element"] == "community_meeting" and (x.get("subject") or {}).get("id") == r["id"] for x in rec.get("results", []))
        if due.isoformat() >= checked and not judged:
            add("meeting", due, last=r["released"], since="release", cite=fnd.report_cite(r))
    return sorted(out, key=lambda d: d["due"])


def approval_cite(a: dict, rec: dict) -> dict:
    """The approval's document from the day of the vote. The first one listed can be the introduction."""
    dates = {s["id"]: s.get("date") for s in rec.get("sources", [])}
    return fnd.plain(next((c for c in a["sources"] if dates.get(c["source"]) == a["adopted"]), a["sources"][0]))


def item_title(rec: dict, meeting: str | None, item: str | None) -> str | None:
    """What an agenda called an item, to look for the same words next time."""
    items = next((m.get("items", []) for m in rec.get("meetings", []) if m["id"] == meeting), [])
    return next((i["title"] for i in items if i["item"] == item), None)


# --- entries -----------------------------------------------------------------

def _what(duty: str, name: str, body: str) -> str:
    return {"report": f"{name}'s yearly military equipment report",
            "vote": f"{body}'s yearly vote on the {name}'s military equipment",
            "meeting": f"{name}'s public meeting on its military equipment report"}[duty]


def _why(d: dict, body: str) -> str:
    last, due = us_date(d["last"]), us_date(d["due"])
    if d["duty"] == "report":
        count = (f"The {body} approved the equipment on {last}, so the first report is due by {due}." if d["since"] == "approval"
                 else f"The last one reached the {body} on {last}. We count “every year” as once each calendar year, so the next is due by {due}.")
        return f"{LAW} requires a report to the {body} every year. {count} (Gov. Code § 7072(a))"
    if d["duty"] == "vote":
        return (f"{LAW} requires the {body} to vote every year on whether to keep allowing the equipment. "
                f"The last vote was on {last}. We count “every year” as once each calendar year, so the next is due by {due}. (Gov. Code § 7071(e)(1))")
    return (f"{LAW} gives an agency {MEETING_DAYS} days after its yearly report comes out to hold a public meeting about it. "
            f"This report was public by {last}, so the meeting is due by {due} at the latest. (Gov. Code § 7072(b))")


def details(d: dict, rec: dict, others: list[dict]) -> str:
    """The text of an entry, plain enough to act on without having seen the page."""
    a, checked = rec["agency"], rec.get("checked")
    name, body = a["name"], a["governing_body"]["name"]
    parts = [_why(d, body)]
    look = []
    if d["duty"] != "meeting" and a["governing_body"].get("agendas"):
        called = f" Last time the item was called “{d['item']}”" + ("" if d["item"].endswith(".") else ".") if d.get("item") else ""
        look.append(f"{body} agendas: {a['governing_body']['agendas']}\nLook for “military equipment”, “AB 481” or “drone”.{called} "
                    "The agenda for a regular meeting has to be posted at least 72 hours before it.")
    if a.get("website"):
        look.append(f"Where the {name} posts its reports: {a['website']}")
    look.append(f"Past reports and votes: {SITE}ab481_report.html?agency={a['key']}#years")
    parts += ["To see if it's scheduled, or has already happened:", *look]
    if d["duty"] != "meeting":
        late = {"report": f"The {name}'s yearly report to the {body}", "vote": f"The {body}'s yearly vote on whether to keep the equipment"}
        parts += [f"The {body} also has to vote every year on whether to keep the equipment. On {us_date(o['partly']['date'])} it approved "
                  "the yearly report, but didn't vote on renewing the approval itself. See if the same meeting takes that up." if o.get("partly") else
                  f"{late[o['duty']]} has been due since {us_date(o['due'])}, and we found none through {us_date(checked)}. "
                  "See if the same meeting takes it up." for o in others if o["overdue"]]
    parts.append(f"If the date passes and nothing is scheduled, you can send the agency a concern: {SITE}ab481_concern.html")
    if checked:
        parts.append(f"This date comes from records checked through {us_date(checked)}. A newer report or vote would move it.")
    return "\n\n".join(parts)


def with_entries(rec: dict) -> list[dict]:
    """next_due(), with the calendar entries for each date still ahead."""
    dates = next_due(rec)
    name, body = rec["agency"]["name"], rec["agency"]["governing_body"]["name"]
    for d in dates:
        if d["overdue"]:
            continue
        what = _what(d["duty"], name, body)
        look = date.fromisoformat(d.get("likely", d["due"])) - timedelta(AHEAD[d["duty"]])
        d["details"] = details(d, rec, [o for o in dates if o is not d])
        d["entries"] = [
            {"date": look.isoformat(), "days_before": AHEAD[d["duty"]], "title": f"Is it scheduled yet? {what} is due by {us_date(d['due'])}"},
            {"date": d["due"], "days_before": 0, "title": f"Due by today: {what}"},
        ]
    return dates


# --- .ics (RFC 5545) ---------------------------------------------------------

def _text(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _fold(line: str) -> str:
    """Lines are at most 75 bytes; a longer one continues on the next after a space."""
    out, now = [], ""
    for ch in line:
        if len((now + ch).encode()) > 75:
            out.append(now)
            now = " "
        now += ch
    return "\r\n".join([*out, now])


def ics(rec: dict, dates: list[dict]) -> str:
    """One agency's calendar. The same records always give the same bytes. With no dates ahead
    it's still a file, so a subscription keeps working until there are some."""
    a = rec["agency"]
    stamp = (rec.get("checked") or "2022-01-01").replace("-", "") + "T000000Z"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//none-below//AB 481 dates//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_text(a['name'] + ': military equipment dates (AB 481)')}",
             "REFRESH-INTERVAL;VALUE=DURATION:P1D", "X-PUBLISHED-TTL:P1D"]
    for d in dates:
        for e in d.get("entries", []):
            on = date.fromisoformat(e["date"])
            lines += ["BEGIN:VEVENT", f"UID:ab481-{a['key']}-{d['duty']}-{d['due']}-{e['days_before']}@none-below.github.io", f"DTSTAMP:{stamp}",
                      f"DTSTART;VALUE=DATE:{on:%Y%m%d}", f"DTEND;VALUE=DATE:{on + timedelta(1):%Y%m%d}",
                      f"SUMMARY:{_text(e['title'])}", f"DESCRIPTION:{_text(d['details'])}",
                      f"URL:{SITE}ab481_report.html?agency={a['key']}#next", "TRANSP:TRANSPARENT",
                      "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_text(e['title'])}", "TRIGGER;RELATED=START:PT9H", "END:VALARM",
                      "END:VEVENT"]
    return "\r\n".join(map(_fold, [*lines, "END:VCALENDAR"])) + "\r\n"
