# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Tests for scripts/ab481_policy_text.py: a policy's words, and what differs between two of them."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ab481_policy_text as pt  # noqa: E402
import ab481_store as store  # noqa: E402
import build_ab481_report as rep  # noqa: E402


def words(ops, sign):
    return " ".join(t for s, t in ops if s == sign)


def changed(a, b):
    """What compare() finds between two lists of paragraphs."""
    return [p for p in pt.compare([(1, t) for t in a], [(1, t) for t in b])["parts"] if "ops" in p]


# --- reading the pages -------------------------------------------------------

def page(*lines):
    return "\n".join(["Example PD Policy Manual", *lines, "Copyright Lexipol, LLC 2026/01/01, All Rights Reserved."])


def test_headers_go_and_the_policy_stays():
    same = "Police Department, which could result in its use in the City."
    pages = {n: page(f"70{n}.1 SECTION", f"Text number {n} of the policy.", *(["A Title On Some Pages"] if n < 4 else []), same) for n in range(1, 6)}
    pages |= {n: page("Other words here.") for n in range(6, 10)}
    dropped = []
    text = [t for _, t in pt.paragraphs(pages, [[1, 9]], dropped)]
    assert not [t for t in text if "Manual" in t or "Copyright" in t]
    # A sentence that ends five pages in a row isn't a footer, and a title on three of nine isn't a header.
    assert sum(same in t for t in text) == 5
    assert sum("A Title On Some Pages" in t for t in text) == 3
    assert Counter(map(pt._shape, dropped)) == {"Example PD Policy Manual": 9, "Copyright Lexipol, LLC #/#/#, All Rights Reserved.": 9}


def test_a_number_on_its_own_line():
    """It's a list mark when it's next in a list, and part of the sentence when it isn't."""
    lines = "1.\nThe first.\n2.\nThe second.\nCost $31.65 each, quantity\n7.\nMore of it."
    assert [t for _, t in pt.paragraphs({1: lines}, [[1, 1]])] == ["The first.", "The second.", "Cost $31.65 each, quantity 7.", "More of it."]


def test_a_field_and_its_value_on_two_lines():
    lines = "Equipment Type:\nProjectile launch platforms\nCommon Name:\nLauncher"
    assert [t for _, t in pt.paragraphs({1: lines}, [[1, 1]])] == ["Equipment Type: Projectile launch platforms", "Common Name: Launcher"]


# --- comparing ---------------------------------------------------------------

POLICY = ["709.1 PURPOSE", "This policy covers military equipment and who may use it.", "709.2 RULES", "The Chief shall report to the City Council every year."]


def test_the_same_policy_under_another_number():
    """Spacing, capitals, punctuation and the policy's own number don't count."""
    assert changed(POLICY, [t.replace("709", "706") for t in POLICY]) == []
    assert changed(POLICY, [t.replace("military equipment", "Military  Equipment,") for t in POLICY]) == []


def test_changed_words():
    [p] = changed(POLICY, [*POLICY[:3], "The Chief should report to the City Council every year."])
    assert p["ops"] == [["=", "The Chief"], ["-", "shall"], ["+", "should"], ["=", "report to the City Council every year."]]
    assert p["head"] == "709.2 RULES"


def test_added_and_missing_sections():
    more = ["709.3 COMPLAINTS", "Anyone may complain to the department by mail or by phone."]
    [p] = changed(POLICY, POLICY + more)
    assert (p["approved"], p["posted"]) == (None, 1) and words(p["ops"], "+") == "\n".join(more)
    [p] = changed(POLICY + more, POLICY)
    assert (p["approved"], p["posted"]) == (1, None) and words(p["ops"], "-") == "\n".join(more)


def test_a_paragraph_that_only_moved():
    a = ["709.1 PURPOSE", "The first long paragraph says one thing about the equipment.", "The second long paragraph says something else about its cost."]
    assert changed(a, [a[0], a[2], a[1]]) == []


def test_a_line_stored_letter_by_letter():
    """Some PDFs do that. It isn't a change, and the page shows the copy a person can read."""
    a = ["709.1 PURPOSE", "It is designed specifically for practice."]
    out = pt.compare([(1, t) for t in a], [(1, a[0]), (1, "I t i s d e s i g n e d s p e c i f i c a l l y for practice.")])
    assert out["changes"] == 0 and out["parts"] == [{"same": a}]


def test_the_title_above_an_entry_belongs_to_it():
    drone, gun = (["Drones", "Equipment Name: Drones", "Quantity Owned: 2 owned by us"], ["Shotguns", "Equipment Name: Shotguns", "Quantity Owned: 11 owned by us"])
    assert changed(drone + gun, gun + drone) == []


# --- the records -------------------------------------------------------------

@pytest.fixture(scope="module")
def compared():
    recs = store.load_with_findings()
    return {(k, i): (rec, c) for k, rec in recs.items() for i, c in pt.comparisons(k, rec).items()}


def test_every_difference_is_shown_and_nothing_else(compared):
    """The approved words, less the ones marked missing, plus the ones marked new, are the posted words."""
    letters = lambda ts: Counter("".join(pt._key(t) for t in ts if not pt.PART.match(t)))
    n = 0
    for (key, i), (rec, c) in compared.items():
        if "text" not in c:
            continue
        old, new = (pt.only(pt.read(pt.path_of(key, x)), c.get("only")) for x in (c["policy_version"], i))
        ops = [(s, line) for p in c["text"]["parts"] for s, t in p.get("ops", []) for line in t.split("\n")]
        have = letters(t for _, t in old)
        have.subtract(letters(t for s, t in ops if s == "-"))
        have.update(letters(t for s, t in ops if s == "+"))
        have.subtract(letters(t for _, t in new))
        assert not {k: v for k, v in have.items() if v}, (key, i)
        n += 1
    assert n >= 7


def test_which_versions_are_compared(compared):
    """A posted version goes with the policy in force when we last saw it, not a later one."""
    for (key, i), (rec, c) in compared.items():
        assert next(v for v in rec["policy_versions"] if v["id"] == i)["stage"] == "posted"
        assert any(a.get("policy_version") == c["policy_version"] and a["adopted"] == c["adopted"] for a in rec["approval_events"])
        assert c["changes"] > 0 if "text" in c else "changes" not in c
    assert compared["san-bruno-pd", "p706"][1]["policy_version"] == "p-2025"


def test_san_mateo(compared):
    text = compared["san-mateo-pd", "p706-2026-posted"][1]["text"]
    first, *_, last = [p for p in text["parts"] if "ops" in p]
    assert (words(first["ops"], "-"), words(first["ops"], "+")) == ("City Council.", "elected or appointed body that oversees the Department.")
    assert first["approved"] == {"source": "2022-05-02-ordinance-2022-5", "page": 3}
    # The posted file stops partway through its last entry.
    assert last["posted"] is None and last["head"].startswith("11. 40mm Launchers")


def test_a_line_the_page_does_not_show(compared):
    hidden = [p for p in compared["foster-city-pd", "list-2026-12-posted"][1]["text"]["parts"] if p.get("hidden")]
    assert [words(p["ops"], "-") for p in hidden] == ["DJI Neo, quantity 1, cost $400:"]


def test_the_store_check_wants_the_saved_text(tmp_path):
    rec = store.load_with_findings()["san-mateo-pd"]
    assert pt.problems("san-mateo-pd", rec) == []
    missing = pt.problems("san-mateo-pd", rec, tmp_path)
    assert len(missing) == 3 and all("missing" in m for m in missing)
    v = next(v for v in rec["policy_versions"] if v.get("text"))
    v["text"] = {**v["text"], "pages": [[1, 2]]}
    assert [re.search(r"out of date", m) is not None for m in pt.problems("san-mateo-pd", rec)] == [True]


def test_the_build_writes_each_comparison(tmp_path):
    rep.build(out=tmp_path)
    rep.build(out=tmp_path)  # a second build clears the first one's files
    for f in tmp_path.glob("*-*.json"):
        for v in json.loads(f.read_text())["policy_versions"]:
            assert "text" not in v
            g = v.get("against", {})
            path = tmp_path / "compare" / f"{f.stem}.{v['id']}.json"
            assert path.is_file() == ("changes" in g)
            if path.is_file():
                assert json.loads(path.read_text())["changes"] == g["changes"]
