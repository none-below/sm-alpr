# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) zero below
"""Timeline events in the PRA registry parser.

The PRA page's timeline chart draws one mark per release and per new
"no later than" date. The risk is counting boilerplate as a release: every
rolling-production extension notice says "we are releasing records on a
rolling basis", including the ones that release nothing. Only the batch
sentence (or an attachment / portal pointer) means records came with the
message. These are phrasings SMPD has actually used.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pytest

from build_pra_registry import timeline_events, timeline_summary

BOILERPLATE = (
    "As you are aware, we are releasing records on a rolling basis to show a "
    "good faith and diligent effort to complete your request. "
)


def _agency(ts, body, segments=None):
    msg = {"ts": ts, "sender_role": "agency", "body": body}
    if segments is not None:
        msg["body_segments"] = segments
    return msg


def _requester(ts, body):
    return {"ts": ts, "sender_role": "requester", "body": body}


@pytest.mark.parametrize("text", [
    BOILERPLATE + "The next batch of records has been released and made "
    "available on the San Mateo Records Request Portal.",
    BOILERPLATE + "An initial batch of records has been released and made "
    "available on the San Mateo Records Request Portal.",
    # NBSPs inside the phrase, as the portal export writes them.
    "A\xa0final\xa0batch\xa0of\xa0records\xa0has\xa0been\xa0released.",
    "These records are available on the San Mateo Records Request Portal.",
    # W013399 / W013534: the Department's response sits between.
    "Responsive records and the Department's response to your request are "
    "available on the San Mateo Records Request Portal.",
    "These records as well as the Department's response are available on "
    "the San Mateo Records Request Portal.",
    # W012459 4/9/2026 itemized reply.
    "(Responsive Records in portal) (Rolling Release) There may be ...",
    "Hello, Please see attached audit log for 3/5/2026.",
    "Responsive documents have been uploaded to the portal.",
])
def test_release_phrasings(text):
    events = timeline_events([_agency("2026-09-22T10:00:00", text)], 2026)
    assert "release" in events[0]["kinds"]


@pytest.mark.parametrize("text", [
    # The rolling boilerplate alone, on an update that released nothing
    # (W012541 9/9/2026).
    BOILERPLATE + "At this time, there are no additional responsive records "
    "available for release.",
    "There may be responsive records to this request however due to the large "
    "volume of records we are releasing records on a rolling basis.",
    # A response letter is not responsive records (W013437, W013438).
    "We have made a good faith and diligent effort to complete your request, "
    "the Department response can be found in the attachments.",
    # A cover letter answering the requester's comments (W012320 6/16/2026).
    "Also, please see the attached PDF response to your comments submitted "
    "on 6/2/26.",
])
def test_not_a_release(text):
    events = timeline_events([_agency("2026-09-09T10:00:00", text)], 2026)
    assert "release" not in events[0]["kinds"]


def test_echoed_request_text_is_not_the_agency_attaching():
    # W012541's request says "I have attached examples"; the City echoes it.
    body = "I have attached examples of the CSVs. We will further respond " \
           "to your request with updates no later than 5/11/26."
    segs = [
        {"type": "echo", "text": "I have attached examples of the CSVs."},
        {"type": "after", "text": "We will further respond to your request "
                                  "with updates no later than 5/11/26."},
    ]
    events = timeline_events([_agency("2026-04-27T10:00:00", body, segs)], 2026)
    assert events[0]["kinds"] == ["new_date"]


def test_new_date_only_when_the_date_changes():
    msgs = [
        _agency("2026-04-28T10:00:00", "updates no later than 5/11/26."),
        _agency("2026-05-01T10:00:00", "updates no later than 5/11/26."),
        _agency("2026-05-11T10:00:00", "updates no later than 5/25/26."),
    ]
    events = timeline_events(msgs, 2026)
    assert ["new_date" in e["kinds"] for e in events] == [True, False, True]
    assert events[2]["promise_date"] == "2026-05-25"
    assert events[1]["kinds"] == ["reply"]


def test_a_date_earlier_than_the_notice_is_kept_verbatim():
    # W012320 9/22/2026 says "no later than 9/6/26".
    events = timeline_events(
        [_agency("2026-09-22T10:00:00", "updates no later than 9/6/26.")], 2026)
    assert events[0]["promise_date"] == "2026-09-06"


def test_filing_lines_are_not_events():
    msgs = [
        _agency("2026-04-14T21:00:40", "Thank you for your interest in public "
                "records of the City of San Mateo. Your request was received"),
        _requester("2026-04-14T21:00:41", "Request Created on Public Portal"),
        _agency("2026-02-09T06:49:24", "Request was created by staff"),
    ]
    assert timeline_events(msgs, 2026) == []


def test_requester_followup_and_withdrawal():
    msgs = [
        _requester("2026-10-09T12:01:48", "My 10/8 message asked for the "
                   "estimated date."),
        _requester("2026-05-06T09:00:00", "Please withdraw this request."),
    ]
    kinds = [e["kinds"] for e in timeline_events(msgs, 2026)]
    assert kinds == [["followup"], ["withdrawn"]]


def test_summary_counts_and_dates():
    msgs = [
        _agency("2026-04-27T10:00:00", "updates no later than 5/11/26."),
        _agency("2026-04-28T10:00:00", "The first batch of records has been "
                "released. updates no later than 5/25/26."),
        _requester("2026-05-01T10:00:00", "When will the rest be ready?"),
        _agency("2026-05-20T10:00:00", "These records are available on the San "
                "Mateo Records Request Portal. The City has completed its "
                "response to your request and now considers this record "
                "request closed."),
    ]
    summary = timeline_summary(timeline_events(msgs, 2026), "2026-04-14", "closed")
    assert summary == {
        "first_reply_date": "2026-04-27",
        "days_to_first_reply": 13,
        "last_reply_date": "2026-05-20",
        "closed_date": "2026-05-20",
        "days_to_close": 36,
        "release_count": 2,
        "new_date_count": 2,
        "followup_count": 1,
        "no_records_notice_count": 0,
        "no_records_spans": [],
        "longest_no_records_run": None,
    }


NOTHING = ("A good faith and diligent search yielded no records responsive to "
           "your request. If any responsive records are located, we will further "
           "respond to your request with updates no later than {}.")


def test_no_records_runs_like_w012686():
    # W012686: a date set with no finding, then a run of "no records, another
    # 14 days", one release, then the run starts again and is still going.
    msgs = [
        _agency("2026-05-14T10:00:00", "updates no later than 5/28/26."),
        _agency("2026-05-28T10:00:00", NOTHING.format("6/11/26")),
        _agency("2026-06-10T10:00:00", NOTHING.format("6/24/26")),
        _agency("2026-06-12T10:00:00", "Could you clarify item 3?"),  # no date
        _agency("2026-06-24T10:00:00", NOTHING.format("7/8/26")),
        _agency("2026-10-28T10:00:00", "The next batch of records has been "
                "released. updates no later than 11/11/26."),
        _agency("2026-11-11T10:00:00", NOTHING.format("11/25/26")),
        _agency("2026-11-25T10:00:00", NOTHING.format("12/9/26")),
    ]
    s = timeline_summary(timeline_events(msgs, 2026), "2026-05-07",
                         "rolling_production")
    assert s["no_records_spans"] == [
        {"start": "2026-05-28", "end": "2026-10-28", "notices": 3,
         "last_notice": "2026-06-24"},
        {"start": "2026-11-11", "end": None, "notices": 2,
         "last_notice": "2026-11-25"},
    ]
    assert s["no_records_notice_count"] == 5
    assert s["longest_no_records_run"]["start"] == "2026-05-28"


def test_at_this_time_phrasing_counts_and_closure_ends_the_run():
    # W012373: "At this time there are no responsive records", then closed.
    msgs = [
        _agency("2026-04-22T10:00:00", "At this time there are no responsive "
                "records to your request. If any responsive records are located, "
                "we will further respond with updates no later than 5/6/26."),
        _agency("2026-06-02T10:00:00", "These records are available on the San "
                "Mateo Records Request Portal. The City has completed its response "
                "to your request and now considers this record request closed."),
    ]
    s = timeline_summary(timeline_events(msgs, 2026), "2026-03-20", "closed")
    assert s["no_records_spans"] == [
        {"start": "2026-04-22", "end": "2026-06-02", "notices": 1,
         "last_notice": "2026-04-22"},
    ]


def test_nothing_released_this_time_is_not_a_no_records_finding():
    # W012541 9/9/2026 released nothing but did not say the search found
    # nothing; it is an empty update, not a "no records" notice.
    msgs = [_agency("2026-09-09T10:00:00", BOILERPLATE + "At this time, there "
                    "are no additional responsive records available for release. "
                    "updates no later than 9/23/26.")]
    s = timeline_summary(timeline_events(msgs, 2026), "2026-04-14",
                         "rolling_production")
    assert s["no_records_spans"] == []


def test_open_request_has_no_closed_date():
    msgs = [_agency("2026-04-27T10:00:00", "updates no later than 5/11/26.")]
    summary = timeline_summary(timeline_events(msgs, 2026), "2026-04-14",
                               "rolling_production")
    assert summary["closed_date"] is None
    assert summary["days_to_close"] is None
