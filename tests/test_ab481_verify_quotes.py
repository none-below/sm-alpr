#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 quote checker (scripts/ab481_verify_quotes.py).

No network and no PDFs: the matching rules run on strings, and the record test
finds an HTML source by sha256 in a --docs directory.
"""

import gzip
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_verify_quotes as vq  # noqa: E402


def test_norm_ignores_typography_and_line_breaks():
    assert vq.norm("the Department\u2019s  mission \u2013 of\nprotect-\ning") == "the department's mission - of protecting"
    assert vq.norm("\ufb01rst") == "first"


def test_table_match_reads_a_cell_across_interleaved_columns():
    # pdftotext -layout prints each table row across all columns
    text = ("UAS/Drones were utilized to enhance   We assess and   $15,000\n"
            "the Department's mission of           monitor after   1\n"
            "protecting lives and property.        any use\n")
    assert vq.table_match("UAS/Drones were utilized to enhance the Department's mission of protecting lives", text)
    assert not vq.table_match("UAS/Drones were utilized to protect the Department", text)


def test_fuzzy_match_forgives_letters_not_numbers():
    ocr = "Approve the Annual Militarv Equipment Report per Califomia State Assembly Bill No. 481."
    assert vq.fuzzy_match("Approve the Annual Military Equipment Report per California State Assembly Bill No. 481.", ocr)
    assert not vq.fuzzy_match("Approve the Annual Military Equipment Report per California State Assembly Bill No. 482.", ocr)


def test_html_text_and_gzipped_wayback_bytes(tmp_path):
    page = b"<html><script>var x='members';</script><p>at which time members of the public&nbsp;may discuss</p></html>"
    p = tmp_path / "wb.html"
    p.write_bytes(gzip.compress(page))
    text = vq.html_text(vq.read_bytes(p))
    assert "var x" not in text
    assert "members of the public may discuss" in vq.norm(text)


def test_a_video_quote_can_run_across_captions(tmp_path):
    p = tmp_path / "captions.vtt"
    p.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nOUR WEBSITE. WE ALSO HOSTED AN\n\n00:00:02.000 --> 00:00:03.000\nOPEN HOUSE\n")
    docs = vq.Docs(tmp_path, [], fetch=False, ocr=False)
    assert vq.find(docs, p, None, "We also hosted an open house") == "exact"
    assert vq.find(docs, p, None, "We also hosted two open houses") is None


def test_wayback_raw():
    assert vq.wayback_raw("https://web.archive.org/web/20230331061041/https://example.org/a") == \
        "https://web.archive.org/web/20230331061041id_/https://example.org/a"
    assert vq.wayback_raw("https://example.org/a") is None


def test_record_quotes_checked_against_a_local_copy(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    page = b"<p>The report will be submitted to the City Council on April 17, 2023.</p>"
    (docs / "page.html").write_bytes(page)
    rec = {
        "sources": [
            {"id": "page", "url": "https://example.org/page",
             "archive": {"sha256": hashlib.sha256(page).hexdigest()}},
            {"id": "live", "url": "https://example.org/live"},
        ],
        "results": [
            {"element": "a", "evidence": [{"source": "page", "quote": "submitted to the City Council on April 17, 2023"}]},
            {"element": "b", "evidence": [{"source": "page", "quote": "submitted to the City Council on April 18, 2023"}]},
            {"element": "c", "evidence": [{"source": "live", "quote": "anything"}]},
        ],
        # An equipment line is checked too, once it's matched to a model.
        "equipment_counts": [{"id": "n", "equipment": [
            {"as_written": "City Council", "type": "acme-a", "source": "page"},
            {"as_written": "City Councils", "type": None, "could_be": ["acme-a"], "source": "page"},
            {"as_written": "drones", "type": None, "source": "page"}]}],
    }
    rows = vq.check_record("example-pd", rec, vq.Docs(tmp_path / "cache", [docs], fetch=False, ocr=False))
    assert [r["status"] for r in rows] == ["exact", "missing", "no_copy", "exact", "missing"]
    assert rows[1]["where"] == "results[1] b"
