#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Statewide choices for the AB 481 concern page (docs/ab481_concern.html).

The page's Bay Area directory (docs/data/ab481_directory.json) holds
researched addresses. Everywhere else, this script gives the page enough to
fill in the form: each city's police department, or the county sheriff for a
city without one, with the governing body and place. It holds no addresses,
so the page tells the sender to use the department's contact page.

Inputs (all in the repo):
  assets/census.gov/st06_ca_place2020.txt  every incorporated city (class C1)
                                           and its county (Census 2020)
  data/fbi/agencies.tsv                    FBI ORI directory (refresh_fbi_agencies.py)
  data/fbi/sworn/<ORI>/                    FBI police-employment counts (refresh_fbi.py --dataset pe)
  docs/data/ab481_directory.json           counties already researched are left out

Which cities contract for police: the FBI lists an ORI for most contract
cities too ("Lakewood Police Department" is the Los Angeles County
Sheriff's Department), but their staffing record stops at a one-officer
stub for 2015, while a city with its own department reports officers for
recent years. A city counts as having its own department only if its ORI
reports officers in POLICE_YEAR or later. Every other city, including one
with no ORI at all, goes to its county sheriff as a contract city. That is
a default, not a finding: a city policed by a neighbouring city or a joint
authority shows up as the sheriff's. `contract_basis` on each sheriff says
so, and the page tells the sender.

Usage:
  uv run python scripts/ab481_statewide.py            # write the file
  uv run python scripts/ab481_statewide.py --report   # also list unmatched agencies
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from lib import load_sworn  # noqa: E402

PLACES = ROOT / "assets" / "census.gov" / "st06_ca_place2020.txt"
FBI = ROOT / "data" / "fbi" / "agencies.tsv"
DIRECTORY = ROOT / "docs" / "data" / "ab481_directory.json"
OUT = ROOT / "docs" / "data" / "ab481_statewide.json"

# Officers reported in this year or later = the city has its own department.
POLICE_YEAR = 2020

# The FBI calls every sheriff a "Sheriff's Office". These three are
# Sheriff's Departments, and the name goes into the email as written.
SHERIFF_NAMES = {
    "Los Angeles": "Los Angeles County Sheriff's Department",
    "Orange": "Orange County Sheriff's Department",
    "San Bernardino": "San Bernardino County Sheriff's Department",
}

# FBI department names that don't carry the city's Census name.
ALIASES = {"City of Angels Police Department": "Angels",
           "Carmel Police Department": "Carmel-by-the-Sea"}

# Police run by a community services district, not a city: ORI -> place.
# Shown in the county's list like a city's department.
DISTRICTS = {"CA0151400": "Stallion Springs", "CA0151500": "Bear Valley Springs",
             "CA0471000": "Lake Shastina"}

# Checked by hand where the default is wrong: a city policed by another
# city's department. City -> (department's city, source).
SERVED_BY = {
    # Gridley PD since 7/1/2025 (the Butte County Sheriff before that).
    "Biggs": ("Gridley", "https://www.biggs-ca.gov/City-Services/Public-Safety/Gridley-Police-Department/index.html"),
    # Whittier PD by contract; the city plans its own department for 2028.
    "Santa Fe Springs": ("Whittier", "https://www.loscerritosnews.net/2026/05/01/santa-fe-springs-police-department-whittier-contract/"),
    # Etna PD by contract since 2019. The sheriff's contract cities are
    # Dunsmuir, Dorris and Montague only.
    "Fort Jones": ("Etna", "https://www.siskiyoucounty.gov/enforcementdivision/page/contract-cities"),
}


def key(name):
    """Match key for a city or department name."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(police department|police dept|department of public safety|public safety department)\b", "", s)
    s = re.sub(r"\bst\.? ", "saint ", s)
    return re.sub(r"[^a-z]", "", s)


def cities():
    """Incorporated cities {(county, key): {name, county, town}}, and every
    county's name keyed by key() (Alpine has no city, only CDPs)."""
    out, counties = {}, {}
    with PLACES.open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="|"):
            for c in r["COUNTIES"].split("~~~"):
                c = c.removesuffix(" County")
                counties[key(c)] = c
            if r["CLASSFP"] != "C1":
                continue
            name = r["PLACENAME"]
            town = name.endswith(" town")
            name = re.sub(r" (city|town)$", "", name)
            # "San Buenaventura (Ventura)": the name people use.
            m = re.fullmatch(r".+ \((.+)\)", name)
            if m:
                name = m.group(1)
            county = r["COUNTIES"].removesuffix(" County")
            out[(county, key(name))] = {"name": name, "county": county, "town": town}
    return out, counties


def fbi_rows():
    with FBI.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r["state"] == "CA"]


def county_name(fbi_county, known):
    """FBI county ("LOS ANGELES") to the Census spelling ("Los Angeles")."""
    return known.get(key(fbi_county))


def record(name, county, kind, body, place, ori):
    # Same shape as an ab481_directory.json record, with no address.
    return {
        "name": name, "county": county, "kind": kind, "body": body, "place": place,
        "ori": ori, "to": None, "to_type": None, "cc": None, "ab481_route": None,
        "source": None, "checked": None, "site": None, "contract_cities": [],
    }


def build(report=False):
    places, counties = cities()
    researched = {a["county"] for a in json.loads(DIRECTORY.read_text())["agencies"]}
    sworn = load_sworn()

    def has_officers(ori):
        s = sworn.get(ori)
        return bool(s and s["year"] >= POLICE_YEAR and s["officers"] > 0)

    sheriffs, police, districts, unmatched = {}, {}, {}, []
    for r in fbi_rows():
        if r["agency_type_name"] not in ("City", "County"):
            continue
        county = county_name(r["county"].split(",")[0], counties)
        if r["agency_type_name"] == "County" and "sheriff" in r["agency_name"].lower():
            sheriffs[county] = r
        elif r["ori"] in DISTRICTS:
            if has_officers(r["ori"]):
                districts.setdefault(county, []).append(r)
        elif r["agency_type_name"] == "City":
            k = (county, key(ALIASES.get(r["agency_name"], r["agency_name"])))
            if k not in places:
                unmatched.append(r)
            elif has_officers(r["ori"]):
                police[k] = r

    agencies = []
    for county in sorted(set(counties.values()) - researched):
        r = sheriffs[county]
        sheriff = record(SHERIFF_NAMES.get(county, r["agency_name"]), county, "sheriff",
                         "board of supervisors", f"{county} County", r["ori"])
        sheriff["contract_basis"] = "fbi_staffing"
        agencies.append(sheriff)
        mine = sorted((kv for kv in places.items() if kv[1]["county"] == county),
                      key=lambda kv: kv[1]["name"])
        by_place = {}
        for k, c in mine:
            p = police.get(k)
            if p:
                by_place[c["name"]] = record(p["agency_name"], county, "city_pd",
                                             "town council" if c["town"] else "city council",
                                             c["name"], p["ori"])
                agencies.append(by_place[c["name"]])
        for k, c in mine:
            if k in police:
                continue
            if c["name"] in SERVED_BY:
                by_place[SERVED_BY[c["name"]][0]]["contract_cities"].append(c["name"])
            else:
                sheriff["contract_cities"].append(c["name"])
        for d in districts.get(county, []):
            agencies.append(record(d["agency_name"], county, "other", "board of directors",
                                   DISTRICTS[d["ori"]], d["ori"]))

    if report:
        for r in unmatched:
            print(f"no city for FBI 'City' agency: {r['ori']} {r['agency_name']} ({r['county']})", file=sys.stderr)
        n = {k: sum(a["kind"] == k for a in agencies) for k in ("sheriff", "city_pd", "other")}
        n_cc = sum(len(a["contract_cities"]) for a in agencies)
        print(f"{len(researched)} researched counties left out; {n['sheriff']} sheriffs, "
              f"{n['city_pd']} city departments, {n['other']} district departments, "
              f"{n_cc} contract cities", file=sys.stderr)

    return {
        "about": ("California cities and counties outside the researched Bay Area directory: each city's "
                  "police department, or its county sheriff when FBI staffing data shows no department of "
                  f"its own since {POLICE_YEAR}. No addresses yet."),
        "updated": date.today().isoformat(),
        "sources": [
            "https://www2.census.gov/geo/docs/reference/codes2020/place/st06_ca_place2020.txt",
            "https://api.usa.gov/crime/fbi/cde/agency/byStateAbbr/CA",
            "https://api.usa.gov/crime/fbi/cde/pe/agency/{ori}",
        ],
        "agencies": agencies,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true", help="List FBI city agencies with no matching city")
    args = ap.parse_args()
    data = build(args.report)
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(data['agencies'])} agencies)")


if __name__ == "__main__":
    main()
