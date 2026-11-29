# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""classify() tags federal agencies only on a whole-word federal token.

The federal pattern's `ICE\\b` alternative had no leading word boundary, so
it matched the tail of "Police", "Office" and "Service" and tagged county
DAs and city police departments as federal.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_agency_registry import classify  # noqa: E402


@pytest.mark.parametrize("name", [
    "1st Judicial District, District Attorney's Office TX",
    "Saint Paul Police Department (MN)",
    "Public Service Authority",
    "Cook County States Attorney's Office IL PD",
])
def test_ice_inside_a_word_is_not_federal(name):
    assert "federal" not in classify(name)["tags"]


@pytest.mark.parametrize("name", [
    "[Federal] Federal Bureau of Investigation (FBI)",
    "US Marshals Service",
    "DEA Los Angeles Field Division",
    "ICE ERO San Francisco",
    "US Secret Service",
])
def test_federal_tokens_are_federal(name):
    result = classify(name)
    assert result["agency_type"] == "federal"
    assert "federal" in result["tags"]


RAILROAD_NAMES = [
    "Union Pacific - CA",
    "Union Pacific Railroad PD",
    "CSX Railroad PD",
    "CN Railroad IL PD",
    "Norfolk Southern RR IL PD",
    "BNSF Railway Police",
]


@pytest.mark.parametrize("name", RAILROAD_NAMES)
def test_freight_railroads_are_private(name):
    # Railroad police are company employees. Before this rule, "CSX Railroad PD"
    # hit the city-police pattern and came out public.
    result = classify(name)
    assert result["agency_type"] == "private"
    assert result["tags"] == ["private"]


@pytest.mark.parametrize("name", [
    "Pacifica CA PD",
    "Pacific Grove CA PD",
    "Union City CA PD",
])
def test_pacific_and_union_place_names_stay_public(name):
    assert classify(name)["tags"] == ["public"]


def test_registry_railroad_entries_are_private():
    # Hand-edited entries outlive the classifier, so check the committed
    # registry too: a CA agency sharing with any of these is sharing with a
    # private company, and the site only flags it when the entry says so.
    import json
    import re

    registry = json.loads(
        (Path(__file__).resolve().parent.parent / "assets" / "agency_registry.json").read_text())
    pattern = re.compile(r"Union Pacific|\bBNSF\b|\bCSX\b|Norfolk Southern|\bCN Railroad\b", re.I)
    railroads = [e for e in registry if any(pattern.search(n) for n in e.get("flock_names") or [])]
    assert len(railroads) >= 5
    for e in railroads:
        assert e["agency_type"] == "private", e["flock_names"]
        assert "private" in e["tags"] and "public" not in e["tags"], e["flock_names"]
