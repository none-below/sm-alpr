# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""A produced file too large to commit is represented by <name>.stub.json.

W013711's five drone videos (3.96 GB) can't go in git, so with nothing on disk
under their names every --all/--discover run downloaded them again. A stub
makes the scraper skip the attachment, and the registry lists it from the stub
instead of leaving it off the page."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_pra_productivity as productivity  # noqa: E402
import build_pra_registry as registry  # noqa: E402
import pra_download as pd  # noqa: E402
import pra_stubs  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
PRA_ROOT = REPO / "assets" / "san-mateo-public-records"
REQUEST_ID = "W000001-010126"


# --- pra_stubs -------------------------------------------------------------

def test_write_stub_records_name_size_and_hash(tmp_path):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"VIDEO-BYTES")
    stub = pra_stubs.write_stub(video, fetched="2026-11-30")
    assert stub.name == "flight.mp4.stub.json"
    assert pra_stubs.read_stub(stub) == {
        "name": "flight.mp4",
        "bytes": 11,
        "sha256": hashlib.sha256(b"VIDEO-BYTES").hexdigest(),
        "fetched": "2026-11-30",
        "reason": pra_stubs.DEFAULT_REASON,
    }
    assert pra_stubs.stubbed_names(tmp_path) == {"flight.mp4"}


def test_write_stub_keeps_an_existing_stub_for_the_same_bytes(tmp_path):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"VIDEO-BYTES")
    stub = pra_stubs.write_stub(video, fetched="2026-11-30")
    before = stub.read_text()
    assert pra_stubs.write_stub(video, fetched="2026-12-11") == stub
    assert stub.read_text() == before


def test_write_stub_refuses_to_replace_a_stub_for_different_bytes(tmp_path):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"AS-FIRST-PRODUCED")
    stub = pra_stubs.write_stub(video)
    before = stub.read_text()
    video.write_bytes(b"REUPLOADED-DIFFERENT")
    with pytest.raises(pra_stubs.StubMismatch):
        pra_stubs.write_stub(video)
    assert stub.read_text() == before


@pytest.mark.parametrize("change", [
    {"name": "other.mp4"},
    {"bytes": 0},
    {"bytes": "11"},
    {"bytes": True},
    {"sha256": "abc123"},
    {"sha256": "A" * 64},
])
def test_read_stub_rejects_a_malformed_stub(tmp_path, change):
    good = {"name": "flight.mp4", "bytes": 11, "sha256": "a" * 64}
    stub = tmp_path / "flight.mp4.stub.json"
    stub.write_text(json.dumps(good))
    assert pra_stubs.read_stub(stub)["name"] == "flight.mp4"
    stub.write_text(json.dumps({**good, **change}))
    with pytest.raises(ValueError, match="flight.mp4.stub.json"):
        pra_stubs.read_stub(stub)


def test_read_stub_rejects_non_json(tmp_path):
    stub = tmp_path / "flight.mp4.stub.json"
    stub.write_text("not json")
    with pytest.raises(ValueError, match="flight.mp4.stub.json"):
        pra_stubs.read_stub(stub)


def test_every_committed_stub_is_valid():
    """A malformed stub would hide a produced file from the registry build."""
    for stub in sorted(PRA_ROOT.glob("*/*" + pra_stubs.STUB_SUFFIX)):
        pra_stubs.read_stub(stub)


# --- pra_download: the attachment loop ------------------------------------

class _Anchor:
    """A portal attachment link. Each has its own onclick, as on the portal,
    so two links that share a label stay distinct."""

    def __init__(self, label, index):
        self.label = label
        self.index = index

    def inner_text(self):
        return self.label

    def get_attribute(self, name):
        return f"dl({self.index})" if name == "onclick" else ""


def _run_attachment_loop(monkeypatch, tmp_path, labels, payload=b"DATA"):
    """Run process_request's attachment loop over fake portal anchors. Returns
    (request folder, labels that were actually downloaded)."""
    downloaded = []

    def fake_save(page, element, *, folder=None, fallback_name=None,
                  withheld=None, target_path=None):
        downloaded.append(fallback_name)
        out = folder / pd.sanitize(fallback_name)
        out.write_bytes(payload)
        return out, "new"

    monkeypatch.setattr(pd, "PRA_ROOT", tmp_path)
    monkeypatch.setattr(pd, "_goto_request_section", lambda *a, **k: True)
    monkeypatch.setattr(pd, "_get_attachment_anchors",
                        lambda page: [_Anchor(lbl, i)
                                      for i, lbl in enumerate(labels)])
    monkeypatch.setattr(pd, "save_pdf_via_click", fake_save)
    pd.process_request(None, "https://portal.example/home", REQUEST_ID,
                       do_messages=False, do_files=True)
    return tmp_path / REQUEST_ID, downloaded


def test_stubbed_attachment_is_not_downloaded_again(tmp_path, monkeypatch, capsys):
    folder = tmp_path / REQUEST_ID
    folder.mkdir()
    (folder / "flight.mp4.stub.json").write_text(json.dumps(
        {"name": "flight.mp4", "bytes": 11, "sha256": "a" * 64}))
    _, downloaded = _run_attachment_loop(
        monkeypatch, tmp_path, ["flight.mp4", "log.csv"])
    assert downloaded == ["log.csv"]
    out = capsys.readouterr().out
    assert "flight.mp4 (stub)" in out
    assert "1 stubbed file(s)" in out


def test_unstubbed_attachment_is_still_downloaded(tmp_path, monkeypatch):
    _, downloaded = _run_attachment_loop(
        monkeypatch, tmp_path, ["flight.mp4", "log.csv"])
    assert downloaded == ["flight.mp4", "log.csv"]


def test_two_uploads_under_a_stubbed_name_are_both_downloaded(tmp_path, monkeypatch):
    """One stub proves nothing about a second file uploaded under the same
    name, the same rule skip_by_name applies to a PDF on disk. The portal
    doesn't say which link is the stubbed file, so both are fetched."""
    folder = tmp_path / REQUEST_ID
    folder.mkdir()
    (folder / "flight.mp4.stub.json").write_text(json.dumps(
        {"name": "flight.mp4", "bytes": 11, "sha256": "a" * 64}))
    _, downloaded = _run_attachment_loop(
        monkeypatch, tmp_path, ["flight.mp4", "flight.mp4"])
    assert downloaded == ["flight.mp4", "flight.mp4"]


def test_oversized_download_gets_a_stub(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pd, "GIT_FILE_LIMIT", 10)
    folder, downloaded = _run_attachment_loop(
        monkeypatch, tmp_path, ["flight.mp4", "log.csv"],
        payload=b"ELEVEN-BYTE")
    assert downloaded == ["flight.mp4", "log.csv"]
    stub = pra_stubs.read_stub(folder / "flight.mp4.stub.json")
    assert stub["bytes"] == 11
    assert stub["sha256"] == hashlib.sha256(b"ELEVEN-BYTE").hexdigest()
    assert "over GitHub's 100 MiB file limit" in capsys.readouterr().out


def test_download_at_the_limit_gets_no_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "GIT_FILE_LIMIT", 10)
    folder, _ = _run_attachment_loop(
        monkeypatch, tmp_path, ["flight.mp4"], payload=b"TEN-BYTES!")
    assert sorted(p.name for p in folder.iterdir()) == ["flight.mp4"]


def test_oversized_download_differing_from_its_stub_is_reported(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pd, "GIT_FILE_LIMIT", 10)
    saved = tmp_path / "flight.mp4"
    saved.write_bytes(b"AS-FIRST-PRODUCED")
    stub = pra_stubs.write_stub(saved)
    before = stub.read_text()
    saved.write_bytes(b"REUPLOADED-DIFFERENT")
    assert pd.stub_if_oversized(saved) is None
    assert "CONTENT DIFFERS FROM STUB" in capsys.readouterr().out
    assert stub.read_text() == before
    assert saved.read_bytes() == b"REUPLOADED-DIFFERENT"


# --- registry and productivity --------------------------------------------

def test_registry_lists_a_stubbed_file_without_a_link(tmp_path):
    folder = tmp_path / REQUEST_ID
    folder.mkdir()
    (folder / "audit.pdf").write_bytes(b"%PDF")
    (folder / "metadata.json").write_text("{}")
    (folder / "flight.mp4.stub.json").write_text(json.dumps(
        {"name": "flight.mp4", "bytes": 761829075, "sha256": "a" * 64}))
    assert registry.find_attachments(folder, "https://example/blob") == [
        {"name": "audit.pdf",
         "url": f"https://example/blob/{REQUEST_ID}/audit.pdf"},
        {"name": "flight.mp4", "url": None,
         "bytes": 761829075, "sha256": "a" * 64},
    ]


def test_registry_lists_a_stubbed_file_once_when_a_local_copy_is_present(tmp_path):
    folder = tmp_path / REQUEST_ID
    folder.mkdir()
    (folder / "flight.mp4").write_bytes(b"VIDEO-BYTES")
    pra_stubs.write_stub(folder / "flight.mp4")
    listed = registry.find_attachments(folder, "https://example/blob")
    assert [(a["name"], a["url"]) for a in listed] == [("flight.mp4", None)]


def test_productivity_does_not_count_a_stub_as_a_produced_file():
    assert not productivity.is_production_file("flight.mp4.stub.json")
    assert productivity.is_production_file("flight.mp4")
