#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Checks for the AB 481 concern page (docs/ab481_concern.html).

The email text comes from a phrase grammar in docs/js/ab481_concern_text.js,
so a bad edit there shows up only in some random emails.
scripts/verify_ab481_grammar.js generates thousands of them and checks the
text; this runs it under pytest. Skipped when Node is unavailable (CI
installs it).

The Bay Area directory (docs/data/ab481_directory.json) is checked for
records the page would render wrongly.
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
TO_TYPES = {"email", "web_form", "contact_page", "mail", None}
COUNTIES = {"Alameda", "Contra Costa", "Marin", "Napa", "San Francisco", "San Mateo", "Santa Clara", "Solano", "Sonoma"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_generated_emails_are_clean():
    result = subprocess.run(["node", str(VERIFIER)], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr[-4000:] + result.stdout


def test_directory_records_render_cleanly():
    agencies = json.loads(DIRECTORY.read_text())["agencies"]
    assert agencies
    for a in agencies:
        name = a["name"]
        # The finder needs these to build its choices.
        assert a["place"] and a["county"] and a["body"], name
        assert a["kind"] in {"city_pd", "sheriff", "campus", "transit", "parks", "other"}, name
        assert a["county"] in COUNTIES and set(a.get("also_counties", [])) <= COUNTIES, name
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
            assert re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]+", a["to"], re.I), name
        if a["to_type"] in ("web_form", "contact_page"):
            assert a["to"].startswith("https://"), name
            # "Paste the email into this form" can't point at a PDF.
            assert not re.search(r"\.pdf($|\?)", a["to"], re.I), name
        for key in ("source", "site"):
            if a[key]:
                assert a[key].startswith("https://"), (name, key)
