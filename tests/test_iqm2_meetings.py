# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""IQM2 calendar pages: every meeting is read, with its board, status and documents."""

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import iqm2_meetings  # noqa: E402

DOC = "<div>&nbsp;<a href='FileOpen.aspx?Type={t}&ID={i}&Inline=True' class='' target='_blank'>x</a></div>"


def row(mid, when, board, kind, status, docs=()):
    tip = f"{when}&#13;&#13;Board:&#09;{board}&#13;Type:&#09;{kind}&#13;Status:&#09;{status}&#13;&#13;&#09;Room 1: https://example.org"
    links = "".join(DOC.format(t=t, i=i) for t, i in docs) or "<a href='' class='HiddenDocumentLink'>Agenda</a>"
    return f'<div class="Row MeetingRow Alt" ><a href="/Citizens/Detail_Meeting.aspx?ID={mid}" title="{tip}" >x</a>{links}</div>'


PAGE = "<html>class='MeetingRow'" + "".join([
    row(10, "MONDAY, APRIL 11, 2022  7:00 PM", "City Council", "Regular Meeting", "Closed", [(14, 5), (1, 5), (15, 4), (12, 4)]),
    row(11, "MONDAY, APRIL 18, 2022  7:00 PM", "Planning Commission", "Regular", "Closed", [(14, 6)]),
    row(12, "MONDAY, JUNE 27, 2022  12:00 AM", "City Council", "Regular Meeting", "Scheduled"),
    row(13, "MONDAY, JUNE 27, 2022  5:30 PM", "City Council", "Regular Meeting", "Closed", [(14, 7)]),
    row(14, "MONDAY, JULY 25, 2022  7:00 PM", "City Council", "Regular Meeting", "Cancelled"),
])


def test_parse_calendar():
    rows = iqm2_meetings.parse_calendar(PAGE)
    assert [m["id"] for m in rows] == [10, 11, 12, 13, 14]
    assert rows[0] == {
        "id": 10, "date": "2022-04-11", "time": "19:00", "board": "City Council", "type": "Regular Meeting",
        "status": "Closed", "documents": {"agenda": 5, "packet": 5, "minutes": 4, "minutes_packet": 4},
    }
    assert rows[2]["time"] == "00:00" and rows[2]["documents"] == {}


def test_export_marks_rows_that_are_not_meetings(tmp_path):
    (tmp_path / "calendar").mkdir()
    (tmp_path / "calendar" / "2022.html").write_text(PAGE)
    out = tmp_path / "list.json"
    iqm2_meetings.cmd_export(argparse.Namespace(client="example", mirror=tmp_path, board="City Council", out=out))
    got = json.loads(out.read_text())
    assert [(m["id"], m["title"]) for m in got["meetings"]] == [
        (10, "City Council Regular Meeting"), (12, "City Council Regular Meeting (empty duplicate entry)"),
        (13, "City Council Regular Meeting"), (14, "City Council Regular Meeting (cancelled)"),
    ]
    assert got["listed_from"][0]["rows"] == 4


def test_two_dropped_connections_stop_the_run(tmp_path, monkeypatch):
    def drop(*a, **k):
        raise ConnectionResetError("reset")
    monkeypatch.setattr(iqm2_meetings.urllib.request, "urlopen", drop)
    monkeypatch.setattr(iqm2_meetings.time, "sleep", lambda s: None)
    portal = iqm2_meetings.Portal("example", tmp_path)  # the robots.txt request is the first drop
    with pytest.raises(SystemExit):
        portal.get("/Citizens/Calendar.aspx")
    assert len((tmp_path / "fetch_log.jsonl").read_text().splitlines()) == 2


def test_pages_become_agenda_text(tmp_path):
    for name in ("10_2022-04-11", "13_2022-06-27"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "detail.html").write_text(
            "<script>var drone;</script><p>15.</p><td>Military&nbsp;Equipment <b>Use</b></td><!-- x -->")
    (tmp_path / "13_2022-06-27" / "agenda.pdf").write_bytes(b"%PDF")
    iqm2_meetings.cmd_pages(argparse.Namespace(client="example", mirror=tmp_path))
    assert (tmp_path / "10_2022-04-11" / "agenda.txt").read_text() == "15.\nMilitary Equipment\nUse\n"
    assert not (tmp_path / "13_2022-06-27" / "agenda.txt").exists()  # the real agenda is there
