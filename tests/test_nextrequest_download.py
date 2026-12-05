# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) zero below
"""The requester-login NextRequest downloader, tested offline.

Two things here are easy to break without noticing. The request folder is
committed, so the requester's contact fields must never reach request.json.
And the login must only ever use the NextRequest account's own credentials:
the GovQA login is a different account, and a portal counts every wrong
attempt against the requester.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pytest

import nextrequest_download as nr


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(nr, "CONFIG_DIR", tmp_path)
    for var in ("NEXTREQUEST_USERNAME", "NEXTREQUEST_PASSWORD", "PRA_USERNAME", "PRA_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def test_scrub_drops_requester_contact_keys_and_names_them():
    detail = {
        "pretty_id": "26-491",
        "request_text": "<p>records</p>",
        "requester": {"name": "A Requester", "email": "requester@example.org"},
        "poc": {"id": 7, "email_or_name": "clerk@example.org", "undeliverable_email": False, "has_tasks": False},
        "departments": [{"id": 1, "name": "City Clerk", "poc_id": 7, "phone": "555-0100"}],
        "is_current_requester": True,
    }
    dropped = []
    out = nr.scrub_requester(detail, dropped)
    assert out == {
        "pretty_id": "26-491",
        "request_text": "<p>records</p>",
        "poc": {"id": 7, "has_tasks": False},
        "departments": [{"id": 1, "name": "City Clerk", "poc_id": 7}],
        "is_current_requester": True,
    }
    assert sorted(dropped) == ["departments.[].phone", "poc.email_or_name", "poc.undeliverable_email", "requester"]
    assert "example.org" not in json.dumps(out)


def test_govqa_login_is_never_used(config_dir, monkeypatch):
    (config_dir / "pra_credentials.json").write_text('{"username": "govqa@example.org", "password": "govqa"}')
    monkeypatch.setenv("PRA_USERNAME", "govqa@example.org")
    monkeypatch.setenv("PRA_PASSWORD", "govqa")
    assert nr.load_credentials("pacifica") is None


def test_portal_file_then_env_override(config_dir, monkeypatch):
    (config_dir / "pacifica_pra_credentials.json").write_text('{"username": "nr@example.org", "password": "file"}')
    assert nr.load_credentials("pacifica") == {"username": "nr@example.org", "password": "file"}
    monkeypatch.setenv("NEXTREQUEST_USERNAME", "env@example.org")
    monkeypatch.setenv("NEXTREQUEST_PASSWORD", "env")
    assert nr.load_credentials("pacifica") == {"username": "env@example.org", "password": "env"}


def test_incomplete_credentials_file_is_rejected(config_dir):
    (config_dir / "pacifica_pra_credentials.json").write_text('{"username": "nr@example.org"}')
    assert nr.load_credentials("pacifica") is None


@pytest.mark.parametrize("title, ext, want", [
    ("Axon quote", "pdf", "Axon quote.pdf"),
    ("report.PDF", "pdf", "report.PDF"),
    ("a/b\\c:d", "xlsx", "a_b_c_d.xlsx"),
    ("  ", "", "document"),
])
def test_safe_name(title, ext, want):
    assert nr.safe_name(title, ext) == want


def test_paged_keeps_portal_order_and_stops_at_total(config_dir, monkeypatch):
    portal = nr.NextRequestPortal("pacifica")
    pages = {1: {"total_count": 3, "pinned": [], "timeline": [{"timeline_id": 9}, {"timeline_id": 2}]},
             2: {"total_count": 3, "timeline": [{"timeline_id": 5}]}}
    asked = []

    def fake_json(path):
        asked.append(path)
        return pages[int(path.rsplit("page_number=", 1)[1])]

    monkeypatch.setattr(portal, "json", fake_json)
    first, items = portal.paged("/client/requests/26-491/timeline", "timeline")
    assert [i["timeline_id"] for i in items] == [9, 2, 5]
    assert first["pinned"] == [] and len(asked) == 2


class FakePortal:
    name = "pacifica"
    base = "https://portal.invalid"

    def __init__(self, docs):
        self.docs = docs
        self.downloaded = []

    def json(self, path):
        return {"pretty_id": "26-491", "request_state": "Open", "requester": {"email": "requester@example.org"}}

    def paged(self, path, key, **params):
        items = self.docs if key == "documents" else [{"timeline_id": 2}, {"timeline_id": 1}]
        return {"total_count": len(items)}, items

    def download(self, doc_id, dest):
        self.downloaded.append(doc_id)
        dest.write_bytes(b"released")
        return "sha", 8


def test_fetch_request_writes_folder_and_skips_what_it_has(tmp_path):
    docs = [
        {"id": 11, "title": "Email chain", "file_extension": "pdf"},
        {"id": 12, "title": "Email chain", "file_extension": "pdf"},
        {"id": 13, "title": "https://example.org/elsewhere", "file_extension": ""},
    ]
    portal = FakePortal(docs)
    folder = tmp_path / "26-491"
    nr.fetch_request(portal, "26-491", folder)

    assert "requester" not in json.loads((folder / "request.json").read_text())
    timeline = json.loads((folder / "timeline.json").read_text())["timeline"]
    assert [e["timeline_id"] for e in timeline] == [2, 1]
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["url"] == "https://portal.invalid/requests/26-491"
    assert {k: v["file"] for k, v in manifest["files"].items()} == {
        "11": "Email chain.pdf", "12": "12_Email chain.pdf"}
    assert portal.downloaded == [11, 12]

    nr.fetch_request(portal, "26-491", folder)
    assert portal.downloaded == [11, 12]
