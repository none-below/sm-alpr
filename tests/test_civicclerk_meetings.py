# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""CivicClerk event lists: every page is followed, and each meeting keeps its documents."""

import argparse
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import civicclerk_meetings as cc  # noqa: E402

BASE = "https://example.api.civicclerk.com/v1"


def event(eid, when, name, category, *files):
    return {"id": eid, "startDateTime": f"{when}T19:00:00Z", "eventName": name, "categoryName": category, "agendaId": eid * 10,
            "publishedFiles": [{"fileId": i, "type": t, "publishOn": on} for i, t, on in files]}


PAGES = [
    {"value": [
        event(2, "2022-04-25", "City Council Meeting -  4th Monday", "City Council", (21, "Agenda", "2022-04-20"), (22, "Agenda Packet", "2022-04-20")),
        event(3, "2022-04-25", "Planning Commission", "Planning Commission", (31, "Agenda", "2022-04-20")),
    ], "@odata.nextLink": f"{BASE}/Events?$skiptoken=1"},
    {"value": [
        event(1, "2022-04-11", "Closed Session 4/11/2022", "General", (11, "Agenda", "2022-04-07"), (12, "Agenda", "2022-04-08")),
        event(4, "2022-05-09", "City Council Meeting - CANCELED", "City Council", (41, "Notice", "2022-05-06")),
    ]},
]


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    asked = []

    def get(self, url):
        asked.append(url)
        body = json.dumps(PAGES[len(asked) - 1]).encode()
        with self.log.open("a") as f:
            f.write(json.dumps({"url": url, "sha256": cc.hashlib.sha256(body).hexdigest()}) + "\n")
        return body
    monkeypatch.setattr(cc.Api, "get", get)
    cc.cmd_list(argparse.Namespace(client="example", mirror=tmp_path, frm="2022-04-01"))
    assert asked == [f"{BASE}/Events?$orderby=startDateTime%20asc&$filter=startDateTime%20ge%202022-04-01T00:00:00Z",
                     f"{BASE}/Events?$skiptoken=1"]
    return tmp_path


def test_list_follows_every_page(mirror):
    rows = cc.load(mirror)
    assert [m["id"] for m in rows] == [1, 2, 3, 4]
    assert rows[1] == {"id": 2, "date": "2022-04-25", "time": "19:00", "name": "City Council Meeting - 4th Monday",
                       "category": "City Council", "agenda_id": 20, "documents": {"agenda": 21, "packet": 22}}
    assert rows[0]["documents"] == {"agenda": 12}  # posted twice: the newest


def test_list_stops_at_a_link_to_another_host(tmp_path, monkeypatch):
    monkeypatch.setattr(cc.Api, "get", lambda self, url: json.dumps({"value": [], "@odata.nextLink": "https://elsewhere.example/v1"}).encode())
    with pytest.raises(SystemExit, match="another host"):
        cc.cmd_list(argparse.Namespace(client="example", mirror=tmp_path, frm="2022-04-01"))


def test_export_keeps_the_body_and_the_pages_it_came_from(mirror):
    out = mirror / "list.json"
    cc.cmd_export(argparse.Namespace(mirror=mirror, match="city council|closed session", skip="", out=out))
    got = json.loads(out.read_text())
    assert [(m["id"], m["title"]) for m in got["meetings"]] == [
        (1, "Closed Session 4/11/2022"), (2, "City Council Meeting - 4th Monday"), (4, "City Council Meeting - CANCELED")]
    assert [(p["rows"], p["url"].endswith("skiptoken=1")) for p in got["listed_from"]] == [(2, False), (2, True)]
    cc.cmd_export(argparse.Namespace(mirror=mirror, match="city council", skip="CANCEL", out=out))
    assert [m["id"] for m in json.loads(out.read_text())["meetings"]] == [2]


def test_a_refusal_stops_the_run(tmp_path, monkeypatch):
    def refuse(req, timeout):
        raise cc.urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
    monkeypatch.setattr(cc.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(cc.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="refusing"):
        cc.Api("example", tmp_path).get(f"{BASE}/Events")
    assert json.loads((tmp_path / "fetch_log.jsonl").read_text())["status"] == 403
