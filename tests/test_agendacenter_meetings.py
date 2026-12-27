# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""CivicPlus Agenda Center tables: every row keeps its date, title and documents."""

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import agendacenter_meetings as ac  # noqa: E402

SITE = "https://www.example.gov"


def row(number, stamp, title, posted, *kinds):
    links = "".join(f'<a href="/AgendaCenter/ViewFile/{k}/_{stamp}-{number}">{k}</a>' for k in kinds)
    return f"""<tr id="row{number}abc" class="catAgendaRow"><td>
      <h3 class="noMargin" id="_{stamp}-{number}"><strong aria-label="Agenda for a day">a day</strong>
        &thinsp;&mdash;&thinsp;Posted <abbr title="December">{posted[0]}</abbr> {posted[1]} 6:54 PM</h3>
      <p><a id="{stamp}-{number}" name="{number}" href="/AgendaCenter/ViewFile/Agenda/_{stamp}-{number}">
        {title}
      </a></p></td><td class="minutes">{links}</td></tr>"""


PAGES = {2024: "<table>" + row(20, "12102024", "Regular Meeting Agenda Packet", ("Dec", "5, 2024"), "Agenda", "Minutes") + "</table>",
         2025: "<table><tr><th>Agenda</th></tr>"
               + row(31, "12092025", "Meeting Presentations", ("Dec", "18, 2025"), "Agenda")
               + row(30, "12092025", "Q&amp;A on the Agenda", ("Dec", "4, 2025"), "Agenda") + "</table>"}


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    asked = []

    def get(self, path, form=None):
        asked.append((path, form))
        return PAGES[form["year"]].encode()
    monkeypatch.setattr(ac.Site, "get", get)
    ac.cmd_list(argparse.Namespace(site=SITE, category=17, years="2024-2025", mirror=tmp_path))
    assert asked == [("AgendaCenter/UpdateCategoryList", {"year": y, "catID": 17}) for y in (2024, 2025)]
    return tmp_path


def test_the_year_on_the_front_page_is_read_from_there(tmp_path, monkeypatch):
    front = ('<div id="category-panel-9">' + row(40, "01132026", "Planning", ("Jan", "9, 2026"), "Agenda") + "</div>"
             '<div id="category-panel-17">' + row(41, "01132026", "Regular Meeting", ("Jan", "9, 2026"), "Agenda") + "</div>").encode()
    monkeypatch.setattr(ac.Site, "get", lambda self, path, form=None: None if form else front)
    ac.cmd_list(argparse.Namespace(site=SITE, category=17, years="2026", mirror=tmp_path))
    assert [r["id"] for r in ac.load(tmp_path)] == [41]
    # Rows from another year aren't an answer for the year asked.
    with pytest.raises(SystemExit, match="2025: no answer"):
        ac.cmd_list(argparse.Namespace(site=SITE, category=17, years="2025", mirror=tmp_path))


def test_rows_are_read_from_every_year(mirror):
    rows = ac.load(mirror)
    assert [r["id"] for r in rows] == [20, 30, 31]
    assert rows[0] == {"id": 20, "date": "2024-12-10", "title": "Regular Meeting Agenda Packet", "posted": "2024-12-05",
                       "documents": {"agenda": "/AgendaCenter/ViewFile/Agenda/_12102024-20",
                                     "minutes": "/AgendaCenter/ViewFile/Minutes/_12102024-20"}}
    assert rows[1]["title"] == "Q&A on the Agenda"


def test_export_lists_every_row_and_its_table(mirror):
    out = mirror / "list.json"
    ac.cmd_export(argparse.Namespace(site=SITE, mirror=mirror, out=out))
    got = json.loads(out.read_text())
    assert [(m["id"], m["date"], sorted(m["documents"])) for m in got["meetings"]] == [
        (20, "2024-12-10", ["agenda", "minutes"]), (30, "2025-12-09", ["agenda"]), (31, "2025-12-09", ["agenda"])]
    assert [(p["year"], p["rows"]) for p in got["listed_from"]] == [("2024", 1), ("2025", 2)]


def test_fetch_skips_what_it_has_and_what_it_is_told_to(mirror, monkeypatch):
    asked = []

    def get(self, path, form=None):
        asked.append(path)
        return b"<html>posted as a page</html>"
    monkeypatch.setattr(ac.Site, "get", get)
    (mirror / "20_2024-12-10").mkdir()
    (mirror / "20_2024-12-10" / "agenda.pdf").write_bytes(b"%PDF-1.7")
    args = argparse.Namespace(site=SITE, mirror=mirror, frm="2024-01-01", to="9999", skip="presentation")
    ac.cmd_fetch(args)
    assert asked == ["/AgendaCenter/ViewFile/Minutes/_12102024-20", "/AgendaCenter/ViewFile/Agenda/_12092025-30"]
    assert (mirror / "30_2025-12-09" / "agenda.html").exists()
    ac.cmd_fetch(args)
    assert len(asked) == 2


def test_a_refusal_stops_the_run(tmp_path, monkeypatch):
    def refuse(req, timeout):
        raise ac.urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
    monkeypatch.setattr(ac.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(ac.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="refusing"):
        ac.Site(SITE, tmp_path).get("AgendaCenter")
    entry = json.loads((tmp_path / "fetch_log.jsonl").read_text())
    assert (entry["url"], entry["status"]) == (f"{SITE}/AgendaCenter", 403)
