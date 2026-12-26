#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for scripts/legistar_wayback.py. No network: index lines, a meeting page
and the Archive's answers are made up here."""

import io
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import legistar_wayback as lw  # noqa: E402

FILES = "https://example.legistar1.com/example/meetings/2022"
SITE = "https://example.legistar.com"
CDX = f"""\
20220401000000 {FILES}/4/1482_A_BOARD_OF_SUPERVISORS_22-04-19_Agenda.pdf application/pdf 200 1000
20220501000000 {FILES}/4/1482_A_BOARD_OF_SUPERVISORS_22-04-19_Agenda.pdf application/pdf 200 1000
20220601000000 {FILES}/4/1482_A_BOARD_OF_SUPERVISORS_22-04-19_Agenda.pdf text/html 404 300
20220501000000 {FILES}/5/1490_A_PLANNING_COMMISSION_22-05-11_Agenda.pdf application/pdf 200 1000
20220901000000 {FILES}/5/1483_M_BOARD_OF_SUPERVISORS_22-05-03_Minutes.pdf application/pdf 200 1000
20220901000000 {SITE}/MeetingDetail.aspx?LEGID=1482&GID=1&G=AB text/html 200 1000
20221001000000 {SITE}/View.ashx?M=M&ID=896510&GUID=CD application/pdf 200 1000
20221001000000 {SITE}/View.ashx?M=A&ID=896510&GUID=CD application/pdf 200 1000
"""

HEAD = "".join(f'<th scope="col" class="rgHeader" abbr="x"><a href="#">{h}</a></th>'
               for h in ("File&nbsp;#", "Ver.", "Agenda&nbsp;#", "Name", "Type", "Title", "Action", "Result"))
PAGE = f"""
<a id="ctl00_ContentPlaceHolder1_hypName" href="x">BOARD OF SUPERVISORS</a>
<span id="ctl00_ContentPlaceHolder1_lblDate"><font size="2">4/19/2022</font></span>
<a id="ctl00_ContentPlaceHolder1_hypMinutes" href="View.ashx?M=M&amp;ID=896510&amp;GUID=CD">Minutes</a>
<table><tr><th scope="col" class="rgHeader"><table><tr>{HEAD}</tr></table></th></tr>
<tr class="rgRow" id="a"><td><a href="LegislationDetail.aspx?ID=5&amp;GUID=EF">22-262</a></td><td>1</td><td>8.</td><td>&nbsp;</td>
<td>Miscellaneous</td><td>Introduction of an ordinance approving a
 Military Equipment Use Policy</td><td>adopted</td><td>Pass</td></tr>
<tr class="rgAltRow" id="b"><td>22-300</td><td>1</td><td></td><td></td><td>Memo</td><td>A report</td><td></td><td></td></tr></table>"""


def test_index_keeps_the_last_good_capture_of_the_body():
    idx = lw.index(lw.captures(CDX.splitlines()), "BOARD_OF_SUPERVISORS")
    assert idx["files"][1482, "A"][0] == "20220501000000"  # not the later 404
    assert idx["files"][1482, "A"][2] == "2022-04-19"
    assert set(idx["files"]) == {(1482, "A"), (1483, "M")}  # the Planning Commission is another body
    assert set(idx["pages"]) == {1482}
    assert set(idx["minutes"]) == {"896510"}  # M=M only, not the agenda view


def test_meeting_page_gives_items_votes_and_minutes():
    page = lw.parse_meeting_page(PAGE)
    assert (page["body"], page["date"], page["minutes_id"]) == ("BOARD OF SUPERVISORS", "2022-04-19", "896510")
    first, second = page["items"]
    assert first == {"file": "22-262", "item": "8", "title": "Introduction of an ordinance approving a Military Equipment Use Policy",
                     "action": "adopted", "result": "Pass", "page": "LegislationDetail.aspx?ID=5&GUID=EF"}
    assert second["action"] is None and second["page"] is None


GRANICUS = """
<tr class="listingRow"><td class="listItem" headers="Name" id="x"><span class="visuallyHidden">Event, </span>
 BOARD OF SUPERVISORS on 2022-04-19 9:00 AM</td><td class="listItem" headers="Date x"><span>Date, </span>Apr&nbsp;20,&nbsp;2022 - 09:00&nbsp;AM</td>
 <td><a href="//example.granicus.com/AgendaViewer.php?view_id=1&clip_id=1013">Agenda</a></td></tr>
<tr class="listingRow"><td class="listItem" headers="Name"><span class="visuallyHidden">Event, </span>Board of Supervisors</td>
 <td class="listItem" headers="Date"><span>Date, </span>Jul&nbsp; 5,&nbsp;2022</td></tr>
<tr class="listingRow"><td class="listItem" headers="Name"><span class="visuallyHidden">Event, </span>Planning Commission</td>
 <td class="listItem" headers="Date"><span>Date, </span>Jul&nbsp; 6,&nbsp;2022</td></tr>"""


def test_granicus_index_is_a_second_list_of_the_body():
    assert lw.parse_granicus(GRANICUS, "board of supervisors") == {
        "2022-04-19": {"title": "BOARD OF SUPERVISORS on 2022-04-19 9:00 AM", "clip": "1013"},
        "2022-07-05": {"title": "Board of Supervisors", "clip": None}}


def test_minutes_are_dated_only_if_they_are_the_bodys():
    top = "COUNTY OF EXAMPLE      BOARD OF SUPERVISORS\nMINUTES - FINAL\n500 County Center     Tuesday, June 9, 2026    9:00 AM\n"
    assert lw.minutes_date(top, "board of supervisors") == "2026-06-09"
    assert lw.minutes_date(top.replace("MINUTES - FINAL", "AGENDA"), "board of supervisors") is None
    assert lw.minutes_date(top, "planning commission") is None


class Answers:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), 0

    def __call__(self, req, timeout):
        self.asked += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return io.BytesIO(a)


def test_archive_waits_after_a_refusal_then_goes_on():
    waits = []
    opener = Answers(urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")), b"%PDF")
    assert lw.Archive(sleep=waits.append, opener=opener).get("https://web.archive.org/x") == b"%PDF"
    assert waits == [lw.REFUSED_WAIT, lw.PAUSE]


def test_archive_stops_when_it_keeps_failing():
    opener = Answers(*[urllib.error.URLError("timed out")] * lw.GIVE_UP)
    with pytest.raises(SystemExit):
        lw.Archive(sleep=lambda s: None, opener=opener).get("https://web.archive.org/x")
    assert opener.asked == lw.GIVE_UP


def test_saved_files_are_kept_and_cut_off_captures_marked(tmp_path):
    cap = ("20220501000000", "https://example.org/a.pdf")
    path = tmp_path / "agenda.pdf"
    path.write_bytes(b"x" * 1024 * 1024)
    opener = Answers()
    doc = lw.Archive(sleep=lambda s: None, opener=opener).save(cap, path)
    assert opener.asked == 0 and doc["truncated"] is True
    assert doc["wayback"] == "https://web.archive.org/web/20220501000000/https://example.org/a.pdf"
