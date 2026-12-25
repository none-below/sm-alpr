#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Build docs/data/faa_waivers.json for the drone waiver request page.

One entry per agency on the FAA's Part 91 waiver list, with its waivers and the
condition numbers a records request cites. The FAA uses a few templates, and the
numbers move between them, so they are read from each certificate rather than
assumed. Every quote is checked word for word against the certificate it came
from; a certificate that can't be read gets no conditions, and the page then
leaves those items out.

Inputs:
  assets/faa.gov/part91_waivers/*.json   the FAA list (scripts/faa_waivers.py fetch)
  the local certificate store            (scripts/faa_waivers.py pdf)
  assets/records_portals.json            checked records-portal links

Usage:
  uv run python scripts/faa_waivers.py fetch
  uv run python scripts/faa_waivers.py pdf --delay 0.4
  uv run python scripts/faa_waiver_directory.py
"""

import argparse
import collections
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from faa_waivers import DATA_DIR, FETCHES_FILE, LIST_URL, SAFE_NAME_RE, load_records, pdf_dir  # noqa: E402

OUT = Path("docs/data/faa_waivers.json")
PORTALS = Path("assets/records_portals.json")
WORKERS = 4
NUMBER_RE = r"91\.113-20\d\d-\d{3,6}"
# condition -> what identifies its provision
MARKERS = {
    "grid": r"caps\.faa\.gov",
    "pilots": r"current list of pilots",
    "drones": r"current list of sUA",
    "time": r"monthly total",
    "report": r"less than 500 feet",
    "sgi": r"Special Government\w* Interest",
}
# Rows the FAA lists under the wrong state code ("AP" is a military mail code).
STATE_FIX = {"91.113-2025-00061": "CA", "91.113-2025-00805": "CA"}   # Oxnard, Santa Clara
QUOTED = ("grid", "pilots", "drones", "time")


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def clean(raw):
    """Certificate text without page headers and footers."""
    t = raw.replace("\f", "\n").replace("\u00a0", " ")
    t = re.sub(r"(?m)^\s*(?:-+ )?Page \d+(?: of \d+)?(?: -+)?\s*$", "", t)
    t = re.sub(rf"(?m)^\s*Certificate of Waiver Number.*$|^\s*{NUMBER_RE}\s*$", "", t)
    return t


def provisions(raw):
    """{number: text} for the numbered special provisions, read in sequence so
    a number inside a provision can't start a new one."""
    t = clean(raw)
    start = t.find("Common Special Provisions")
    if start < 0:
        return {}
    t = t[start:]
    out, n, pos = {}, 0, 0
    while True:
        m = re.search(rf"(?m)^[ \t]{{0,12}}{n + 1}\.\s+(?=\S)", t[pos:])
        if not m:
            break
        if n:
            out[n] = squash(t[pos:pos + m.start()])
        pos += m.end()
        n += 1
    if n:
        out[n] = squash(t[pos:])
    return out


def quote(kind, text):
    """The part of a provision worth quoting."""
    if kind == "grid":
        m = re.search(r"^.*?for any flights?:", text)
        b = re.search(r"\bb\. (above the UASFM[^,;]*)", text)
        if m and b:
            return [m[0], "b. " + b[1].strip()]
        return [re.split(r"[;]|\. (?=[A-Z])", text)[0].strip()]
    if kind == "time":
        m = re.match(r".*?monthly total (?:aggregate )?flight time", text, re.I)
        if m:
            return [m[0]]
    return [re.split(r"[;:]|\. (?=[A-Z])", text)[0].strip()]


def conditions(raw):
    """{kind: {"sp": n, "q": quote}} plus "supplemental", or None if unreadable."""
    sp = provisions(raw)
    if len(sp) < 30:
        return None
    full = squash(clean(raw))
    out = {}
    for kind, pat in MARKERS.items():
        n = next((i for i, body in sp.items() if re.search(pat, body, re.I)), None)
        if n is None:
            continue
        out[kind] = {"sp": n}
        if kind in QUOTED:
            parts = quote(kind, sp[n])
            for p in parts:
                if p not in full:
                    raise ValueError(f"{kind} quote not in certificate: {p[:80]}")
            out[kind]["q"] = " ... ".join(parts)
    # A few waivers are custom-written, with no ceiling-map condition to cite.
    if "grid" not in out or "UASFM" not in out["grid"]["q"]:
        return None
    out["supplemental"] = bool(re.search("supplemental Certificate of Authorization", full))
    return out


def pdf_text(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        return "\n".join(page.get_text("text", sort=True) for page in doc)


def certificate(store, rec):
    if not rec.get("pdf"):
        return None
    d = store / SAFE_NAME_RE.sub("_", rec["waiver_number"])
    return next(iter(sorted(d.glob(f"{rec['pdf']['sha256'][:12]}_*"))), None)


def read_certificate(path):
    return conditions(pdf_text(path)) if path else None


def read_all(records, store, workers=WORKERS):
    """{waiver number: conditions or None}. PDF text extraction is the slow part,
    so it runs in a few processes."""
    nums = [n for n, r in sorted(records.items()) if not r.get("removed")]
    with ProcessPoolExecutor(workers) as ex:
        return dict(zip(nums, ex.map(read_certificate, [certificate(store, records[n]) for n in nums], chunksize=25)))


def holder_key(name):
    return squash(name.replace("’", "'").replace("‘", "'")).lower()


def build(records, read, portals, as_of, log=print):
    """read: {waiver number: conditions or None}, from read_all."""
    cond_ids, conds, holders = {}, [], {}
    unread = []
    link = {(holder_key(p["agency"]), p["state"]): p for p in portals}
    for num, rec in sorted(records.items()):
        if rec.get("removed"):
            continue
        c = read.get(num)
        if c is None:
            unread.append(num)
            cid = None
        else:
            k = json.dumps(c, sort_keys=True)
            if k not in cond_ids:
                cond_ids[k] = len(conds)
                conds.append(c)
            cid = cond_ids[k]
        state = STATE_FIX.get(num, rec["state"])
        key = (holder_key(rec["holder"]), state)
        h = holders.setdefault(key, {"name": squash(rec["holder"].replace("’", "'").replace("‘", "'")),
                                     "city": rec["city"], "state": state, "waivers": []})
        h["waivers"].append({"number": num, "issued": rec["issued"], "expires": rec["expires"],
                             "pdf": rec["pdf_url"], "conditions": cid})
    for key, h in holders.items():
        h["waivers"].sort(key=lambda w: (w["issued"], w["number"]), reverse=True)
        if key in link:
            h["portal"] = {"url": link[key]["url"], "checked": link[key]["checked"]}
    log(f"{len(holders)} agencies, {sum(len(h['waivers']) for h in holders.values())} waivers, "
        f"{len(conds)} condition sets, {sum('portal' in h for h in holders.values())} portal links")
    if unread:
        log(f"no conditions read for {len(unread)}: {' '.join(unread[:20])}")
    return {"source": LIST_URL, "as_of": as_of, "conditions": conds,
            "agencies": sorted(holders.values(), key=lambda h: (h["state"], h["name"].lower()))}


def last_fetch(data_dir):
    lines = (data_dir / FETCHES_FILE).read_text().splitlines()
    return json.loads(lines[-1])


def dump(doc):
    """One agency per line, so a refresh diffs by agency."""
    rows = ",\n".join(json.dumps(a, ensure_ascii=False, separators=(",", ":")) for a in doc["agencies"])
    conds = ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in doc["conditions"])
    head = json.dumps({"source": doc["source"], "as_of": doc["as_of"]})[1:-1]
    return f'{{{head},\n"conditions": [\n{conds}\n],\n"agencies": [\n{rows}\n]}}\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    records = load_records(DATA_DIR)
    portals = json.loads(PORTALS.read_text())["portals"] if PORTALS.exists() else []
    f = last_fetch(DATA_DIR)
    as_of = f["fetched"][:10]
    doc = build(records, read_all(records, pdf_dir()), portals, as_of)
    args.out.write_text(dump(doc))
    counts = collections.Counter(w["conditions"] for a in doc["agencies"] for w in a["waivers"])
    print("waivers per condition set:", dict(counts.most_common(8)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
