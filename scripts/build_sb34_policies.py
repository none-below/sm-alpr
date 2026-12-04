#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Build docs/data/sb34_policies.json for docs/sb34_policies.html, the statewide
list of whether each California agency on Flock's network posts its ALPR
usage and privacy policy on its own website.

SB 34 requires that policy of every ALPR operator (Civ. Code § 1798.90.51(b)(1))
and every end-user, an agency that only accesses another agency's data
(§ 1798.90.53(b)(1)): "available to the public in writing, and, if the ALPR
[operator / end-user] has an Internet Web site, ... posted conspicuously on
that Internet Web site."

Input: the newest assets/sb34_policy_survey/<YYYY-MM-DD>.json. One row per
agency, with three graded checks (found on the agency's site, contains an ALPR
policy, linked directly), the document checked, Wayback Machine captures, and
a link to the dated Flock transparency-page capture in this repo that shows
the agency on the network.

This script adds the agency registry's slug when the Flock org name matches a
registry entry, so the page can link each row to report.html?agency=<slug>.
Only slugs present in docs/data/report_data.json are linked when that file
exists (run after build_report_data.py).

Usage:
  uv run python scripts/build_sb34_policies.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from lib import load_registry  # noqa: E402

SURVEY_DIR = ROOT / "assets" / "sb34_policy_survey"
REPORT_DATA = ROOT / "docs" / "data" / "report_data.json"
OUT_PATH = ROOT / "docs" / "data" / "sb34_policies.json"


def _norm(name):
    return re.sub(r"[^a-z0-9]+", " ", (name or "").casefold()).strip()


def latest_survey():
    files = sorted(p for p in SURVEY_DIR.glob("*.json") if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", p.name))
    if not files:
        sys.exit(f"no survey files in {SURVEY_DIR}")
    return files[-1]


def slug_index():
    """Flock org name (exact, then normalized) -> registry slug."""
    exact, loose = {}, {}
    for e in load_registry():
        slug = e.get("slug")
        if not slug:
            continue
        for n in e.get("flock_names") or []:
            exact.setdefault(n, slug)
            loose.setdefault(_norm(n), slug)
    return exact, loose


def main():
    src = latest_survey()
    survey = json.loads(src.read_text())
    exact, loose = slug_index()
    reported = None
    if REPORT_DATA.exists():
        reported = set(json.loads(REPORT_DATA.read_text()).get("reports", {}))

    matched = linked = 0
    for row in survey["rows"]:
        slug = exact.get(row["agency"]) or loose.get(_norm(row["agency"]))
        matched += bool(slug)
        if slug and (reported is None or slug in reported):
            row["report_slug"] = slug
            linked += 1

    out = {
        "checked": survey["checked"],
        "source": str(src.relative_to(ROOT)),
        "rows": survey["rows"],
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Wrote {OUT_PATH.relative_to(ROOT)}: {len(survey['rows'])} agencies "
          f"({matched} in the registry, {linked} linked to a report) from {src.name}")


if __name__ == "__main__":
    main()
