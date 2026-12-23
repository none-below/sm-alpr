#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 concern page (docs/ab481_concern.html).

The email text comes from a phrase grammar in docs/js/ab481_concern_text.js,
so a bad edit there shows up only in some random emails.
scripts/verify_ab481_grammar.js generates thousands of them and checks the
text; this runs it under pytest. Skipped when Node is unavailable (CI
installs it).

The researched directory (docs/data/ab481_directory.json) and the statewide
file (docs/data/ab481_statewide.json, from scripts/ab481_statewide.py) are
checked for records the page would render wrongly, and together they must
place every incorporated city in California exactly once.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
VERIFIER = ROOT / "scripts" / "verify_ab481_grammar.js"
DIRECTORY = ROOT / "docs" / "data" / "ab481_directory.json"
STATEWIDE = ROOT / "docs" / "data" / "ab481_statewide.json"
PLACES = ROOT / "assets" / "census.gov" / "st06_ca_place2020.txt"
TO_TYPES = {"email", "web_form", "contact_page", "mail", None}
# A county is researched (in the directory) or not (in the statewide file), never both.
COUNTIES = {a["county"] for a in json.loads(DIRECTORY.read_text())["agencies"]}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_generated_emails_are_clean():
    result = subprocess.run(["node", str(VERIFIER)], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr[-4000:] + result.stdout


def test_directory_records_render_cleanly():
    agencies = json.loads(DIRECTORY.read_text())["agencies"]
    assert agencies
    for a in agencies:
        assert a["county"] in COUNTIES and set(a.get("also_counties", [])) <= COUNTIES, a["name"]
    check_records(agencies)


def test_statewide_records_render_cleanly():
    # Empty once every county is researched (tracker #69); kept for re-checks.
    agencies = json.loads(STATEWIDE.read_text())["agencies"]
    check_records(agencies)
    for a in agencies:
        # No addresses yet: the page says to use the contact page.
        assert a["to"] is None and a["cc"] is None and a["source"] is None, a["name"]
        assert a["county"] not in COUNTIES, a["name"]


def test_every_city_placed_once():
    """Each incorporated city (Census class C1) is a department's place or
    one agency's contract city, in one file or the other, and each of the 58
    counties has one sheriff."""
    agencies = (json.loads(DIRECTORY.read_text())["agencies"]
                + json.loads(STATEWIDE.read_text())["agencies"])
    cities, counties = set(), set()
    for line in PLACES.read_text(encoding="utf-8").splitlines()[1:]:
        f = line.split("|")
        counties.update(c.removesuffix(" County") for c in f[8].split("~~~"))
        if f[6] == "C1":
            name = re.sub(r" (city|town)$", "", f[4])
            m = re.fullmatch(r".+ \((.+)\)", name)
            cities.add((m.group(1) if m else name, f[8].removesuffix(" County")))
    placed = []
    for a in agencies:
        if a["kind"] == "city_pd" and ", " not in a["place"]:
            placed.append((a["place"], a["county"]))
        placed += [(c, a["county"]) for c in a.get("contract_cities", [])]
    assert len(placed) == len(set(placed)), "a city is placed twice"
    # Joint departments (Los Gatos/Monte Sereno) name a place no city has.
    assert cities <= set(placed), sorted(cities - set(placed))
    sheriffs = [a["county"] for a in agencies if a["kind"] == "sheriff"]
    assert sorted(sheriffs) == sorted(counties)


def check_records(agencies):
    for a in agencies:
        name = a["name"]
        # The finder needs these to build its choices.
        assert a["place"] and a["county"] and a["body"], name
        assert a["kind"] in {"city_pd", "sheriff", "campus", "transit", "parks", "other"}, name
        if a["cc"]:
            assert re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]+", a["cc"], re.I), name
        # Shown in the email as written.
        assert "(" not in name, name
        assert a["to_type"] in TO_TYPES, name
        # true: a published contact for AB 481 concerns. "complaints": the
        # AB 481 page points only to the officer complaint process.
        assert a["ab481_route"] in (True, False, None, "complaints"), name
        if a["to"] is None:
            assert a["to_type"] is None, name
            # "publishes a contact for AB 481 concerns" needs a contact.
            assert a["ab481_route"] is not True, name
            continue
        # The To line is shown as written: no research notes in it.
        assert "(" not in a["to"], name
        if a["to_type"] == "email":
            # One address, or several joined by ", " (pasted as is into To).
            for addr in a["to"].split(", "):
                assert re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]+", addr, re.I), name
        if a["to_type"] in ("web_form", "contact_page"):
            assert a["to"].startswith("https://"), name
            # "Paste the email into this form" can't point at a PDF.
            assert not re.search(r"\.pdf($|\?)", a["to"], re.I), name
        for key in ("source", "site"):
            if a[key]:
                assert a[key].startswith("https://"), (name, key)
