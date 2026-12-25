#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the drone waiver request page (docs/drone_waiver_request.html):
the certificate parser, the committed data file, and the generated text.

Run with: uv run pytest tests/test_drone_waiver_request.py
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import faa_waiver_directory as fd  # noqa: E402
from faa_waivers import load_records  # noqa: E402

DOC = json.loads((ROOT / "docs" / "data" / "faa_waivers.json").read_text())
PORTALS = json.loads((ROOT / "assets" / "records_portals.json").read_text())["portals"]

SPECIAL = {
    5: "The operator listed on this waiver must maintain a current list of pilots by name used in\noperations under this waiver. This list must be presented for inspection;",
    6: "The operator listed on this waiver must maintain a current list of sUA by registration number(s) used in operations under this waiver. This list must be presented;",
    12: "An airspace authorization must be obtained through CAPS/CADZ, at https://caps.faa.gov/coaportal,\nfor any flights:\n   a. above 400 Feet AGL in Class G airspace,\n   b. above the UASFM grid heights,\n   c. in controlled airspace where UASFM's are not applicable;",
    20: "Items:\n   1. a numbered line inside a provision\n   2. another",
    31: "a request for a Special Governmental Interest COA/Waiver must be submitted;",
    33: "The operator must maintain, and make available to the Administrator upon request, a record of all flight times for the duration of the waiver to include monthly total flight time;",
    37: "The operator must report each event where a UA was operated less than 500 feet from an aircraft.",
}


def certificate(n=37, swap=None):
    body = {**SPECIAL, **(swap or {})}
    lines = [f"{i}. {body.get(i, 'Filler provision text;')}" for i in range(1, n + 1)]
    lines.insert(8, "\fPage 3 of 6\n \nCertificate of Waiver Number 91.113-2026-00001")
    return "STANDARD PROVISIONS\n1. A copy of the application\nCommon Special Provisions. The operator\n" + "\n".join(lines)


def test_provisions_read_in_order_past_page_breaks_and_inner_lists():
    sp = fd.provisions(certificate())
    assert list(sp) == list(range(1, 38))
    assert "another" in sp[20] and "Page 3" not in " ".join(sp.values())


def test_conditions_numbers_and_quotes():
    c = fd.conditions(certificate())
    assert {k: v["sp"] for k, v in c.items() if k != "supplemental"} == {
        "grid": 12, "pilots": 5, "drones": 6, "time": 33, "report": 37, "sgi": 31}
    assert c["grid"]["q"].endswith("for any flights: ... b. above the UASFM grid heights")
    assert c["pilots"]["q"].endswith("used in operations under this waiver")
    assert c["supplemental"] is False


def test_december_2026_ceiling_wording_stops_at_the_map_line():
    text = ("A Certificate of Authorization (CoA) must be obtained through CAPS, at https://caps.faa.gov/coaportal, for any flight:\n"
            "a. above 400 Feet AGL in Class G airspace,\nb. above the UASFM altitude value,\nc. in controlled airspace where UASFMs are not published/applicable, or\n"
            "d. VLOS or BVLOS, within controlled airspace of some airports;")
    c = fd.conditions(certificate(swap={12: text}))
    assert c["grid"]["q"].endswith("for any flight: ... b. above the UASFM altitude value")


def test_custom_waiver_without_the_ceiling_map_gives_no_conditions():
    text = "An airspace authorization must be obtained through CAPS/CADZ, at https://caps.faa.gov/coaportal, for any flights: a. outside the area defined in Annex A;"
    assert fd.conditions(certificate(swap={12: text})) is None


def test_other_ceiling_wording_is_quoted_whole():
    text = "For all requests above the UASFM altitudes, the proponent must apply for a COA at https://caps.faa.gov/coaportal;"
    c = fd.conditions(certificate(swap={12: text}))
    assert c["grid"]["q"] == text.rstrip(";")


def test_flight_time_quote_reaches_the_monthly_total():
    text = "The Proponent must maintain a record of all flight times to include:\n  a. Monthly total aggregate flight time,\n  b. Each occurrence;"
    c = fd.conditions(certificate(swap={33: text}))
    assert c["time"]["q"] == "The Proponent must maintain a record of all flight times to include: a. Monthly total aggregate flight time"


def test_unreadable_certificate_gives_no_conditions():
    assert fd.conditions("scanned page, no text") is None
    assert fd.conditions(certificate(swap={12: "Filler;"})) is None


def test_build_merges_name_variants_and_newest_first():
    rec = lambda n, holder, issued: {"waiver_number": n, "holder": holder, "state": "CA", "city": "X", "issued": issued,  # noqa: E731
                                     "expires": "2030-01-01", "pdf_url": "https://www.faa.gov/x.pdf", "removed": None, "pdf": None}
    recs = {"a": rec("a", "X County Sheriff’s Office", "2025-05-01"), "b": rec("b", "X County Sheriff's Office", "2026-05-01")}
    doc = fd.build(recs, {}, [{"agency": "X County Sheriff's Office", "state": "CA", "url": "https://x.example/", "checked": "2026-01-01"}],
                   "2026-12-25", log=lambda *_: None)
    assert [w["number"] for w in doc["agencies"][0]["waivers"]] == ["b", "a"]
    assert len(doc["agencies"]) == 1 and doc["agencies"][0]["portal"]["url"] == "https://x.example/"
    assert json.loads(fd.dump(doc)) == doc


def test_data_file_matches_the_waiver_records():
    want = {n for n, r in load_records(ROOT / "assets" / "faa.gov" / "part91_waivers").items() if not r.get("removed")}
    got = [w["number"] for a in DOC["agencies"] for w in a["waivers"]]
    assert len(got) == len(set(got)) and set(got) == want, "rerun scripts/faa_waiver_directory.py"


def test_data_file_records_are_renderable():
    for a in DOC["agencies"]:
        assert a["name"] and len(a["state"]) == 2
        assert [w["issued"] for w in a["waivers"]] == sorted((w["issued"] for w in a["waivers"]), reverse=True)
        for w in a["waivers"]:
            assert w["pdf"].startswith("https://www.faa.gov/"), w
            assert w["conditions"] is None or 0 <= w["conditions"] < len(DOC["conditions"])
    unread = sum(w["conditions"] is None for a in DOC["agencies"] for w in a["waivers"])
    assert unread <= 0.02 * sum(len(a["waivers"]) for a in DOC["agencies"])


def test_every_portal_belongs_to_a_listed_agency():
    listed = {(fd.holder_key(a["name"]), a["state"]) for a in DOC["agencies"]}
    for p in PORTALS:
        assert p["url"].startswith("https://") and (fd.holder_key(p["agency"]), p["state"]) in listed, p


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_generated_requests_are_clean():
    r = subprocess.run(["node", str(ROOT / "scripts" / "verify_drone_waiver_text.js")], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-4000:]
