#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
Generate per-agency report data for the printable city report.

For each CA agency, precomputes:
  - Core stats (cameras, retention, 30-day activity)
  - Transparency/best-practices checklist (what they publish vs. peers)
  - Sharing summary (outbound/inbound counts, flagged recipients)
  - Regional context (neighbors within 25 miles)
  - Peer-group percentiles (by agency_type within CA)

Reads:
  - assets/transparency.flocksafety.com/.sharing_graph_full.json
  - assets/agency_registry.json
  - assets/transparency.flocksafety.com/<slug>/*.json (latest per agency)

Writes:
  - docs/data/report_data.json

Usage:
  uv run python scripts/build_report_data.py
"""

import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import axon_transparency
from lib import (
    BASE_URL,
    agency_active_slug,
    agency_coords,
    agency_display_name,
    agency_state,
    crawl_status,
    has_tag,
    load_registry,
    portal_jsons,
    registry_by_id,
    resolve_agency,
    agency_sworn,
    sworn_for_oris,
    sworn_latest_year,
)
from gazetteer import (
    county_fips_for_place,
    lookup_area_sqmi,
    lookup_place,
    lookup_population,
    lookup_vehicles,
    population_meta,
)
from fbi_crime import audit_searches_30d, load_crime, searches_per_crime
from federal_le_queries import build_index as build_federal_le_index

GRAPH_PATH = Path("assets/transparency.flocksafety.com/.sharing_graph_full.json")
DATA_DIR = Path("assets/transparency.flocksafety.com")
HISTORY_DIR = Path("docs/data/history")
AUDIT_DIR = Path("docs/data/audit")
# drone_flights.py's DATA_DIR (Skydio DFR dashboards).
SKYDIO_DIR = Path("assets/cloud.skydio.com")
# Skydio simulation/demo orgs: "[Paraverse] Oakland County Sheriff's Office
# (MI)", "SIM - Cincinnati Police Department". drone_flights.py links them to
# the real agency, but their dashboards show simulated flights.
SKYDIO_SIM_ORG = re.compile(r"\bparaverse\b|^\s*sim\s*-", re.I)
OUT_PATH = Path("docs/data/report_data.json")
RECENT_ADD_WINDOW_DAYS = 90


def _load_sharing_history(reg_entry, cutoff=None):
    """Reconcile outbound sharing changes from history files into four views.
    The first three are windowed on `cutoff` (default: today minus
    RECENT_ADD_WINDOW_DAYS; injectable so tests with fixed event dates never
    age out), mirroring scripts/build_history.py:_reconcile_sharing (which
    feeds the map) so the two never disagree:

      added_by_aid:   {aid: iso_date} — present now, never removed in-window
                      (a genuinely NEW partner; date = start).
      removed_events: [{agency_id, name, date}] — partners that are NOT
                      currently shared (net-absent); one entry per net-removed
                      target, dated at its most recent removal.
      readds:         {aid: {name, removed_on, readded_on, sequence}} — present
                      now but dropped then re-added in-window (FLAPPING). The
                      sequence is the ordered in-window transition list
                      [{action, date}], so the report can tell the full
                      shared -> dropped -> reshared story.

    The fourth is NOT windowed:

      removed_all_events: [{agency_id, name, date}] — one entry per raw
                      removal event across the full history, no netting.
                      Feeds removed_flagged_recipients, which keeps a
                      dropped flagged partner on the report indefinitely;
                      consumers must guard on current membership themselves
                      (a flapping partner's removals appear here too).

    Targets are keyed by resolved agency_id, not raw name, so a portal relabel
    of the same partner ("Sacramento PD - CA" -> "Sacramento CA PD") nets out
    on its shared date instead of reading as a remove + add.

    Each slug's history is netted INDEPENDENTLY (exactly the input the map's
    per-slug _reconcile_sharing sees) and the per-slug classifications are
    unioned afterwards. Merging events across slugs before netting could
    fabricate a flapping partner out of a portal migration — removed on the
    old portal, added on the new one is a portal artifact, not a reversed
    sharing decision. A drop must be visible within a single portal's history
    to count as flapping; a cross-portal remove+add degrades to added (the
    old portal's net-removal entry is suppressed downstream by the
    currently-shared guards). Buckets are therefore mutually exclusive per
    portal, not necessarily per agency across portals.
    """
    slugs = list(reg_entry.get("flock_slugs") or [])
    base = reg_entry.get("slug")
    if base and base not in slugs:
        slugs.append(base)

    if cutoff is None:
        cutoff = (date.today() - timedelta(days=RECENT_ADD_WINDOW_DAYS)).isoformat()

    # slug -> identity key (aid or unresolved name)
    #      -> {agency_id, name, name_date, by_date}
    targets_by_slug = {}
    removed_all_events = []
    for slug in slugs:
        hist_path = HISTORY_DIR / f"{slug}.json"
        if not hist_path.exists():
            continue
        try:
            hist = json.loads(hist_path.read_text())
        except json.JSONDecodeError:
            continue
        targets = targets_by_slug.setdefault(slug, {})
        for ev in hist.get("events", []):
            if ev.get("field") != "sharing_outbound" or ev.get("kind") != "set":
                continue
            ev_date = ev.get("date", "")
            in_window = ev_date >= cutoff
            for name, delta in ([(n, 1) for n in ev.get("added", [])] +
                                [(n, -1) for n in ev.get("removed", [])]):
                if not in_window and delta > 0:
                    continue  # pre-window adds feed no view
                target = resolve_agency(name=name)
                aid = target["agency_id"] if target else None
                if delta < 0:
                    removed_all_events.append(
                        {"agency_id": aid, "name": name, "date": ev_date})
                if not in_window:
                    continue
                key = aid or name
                t = targets.setdefault(
                    key, {"agency_id": aid, "name": name, "name_date": ev_date, "by_date": {}})
                t["by_date"][ev_date] = t["by_date"].get(ev_date, 0) + delta
                if ev_date >= t["name_date"]:  # display the most recent label
                    t["name_date"] = ev_date
                    t["name"] = name

    # Union of the per-slug classifications. Ties across slugs (possible
    # only when one registry entry has several history files): added keeps
    # the earliest date (start-date contract), removed and readds keep the
    # latest occurrence.
    added_by_aid = {}
    removed_by_key = {}
    readds = {}
    for targets in targets_by_slug.values():
        for t in targets.values():
            seq = [(d, 1 if net > 0 else -1)
                   for d, net in sorted(t["by_date"].items()) if net != 0]
            if not seq:
                continue  # pure rename(s) — no real membership change
            aid, name = t["agency_id"], t["name"]
            if seq[-1][1] < 0:  # net-absent now
                key = aid or name
                prev = removed_by_key.get(key)
                if prev is None or seq[-1][0] > prev["date"]:
                    removed_by_key[key] = {
                        "agency_id": aid, "name": name, "date": seq[-1][0]}
            elif any(sign < 0 for _, sign in seq):  # present, churned — flapping
                if aid:  # need an id to classify/link; nameless re-adds are dropped
                    prev = readds.get(aid)
                    if prev is None or seq[-1][0] > prev["readded_on"]:
                        readds[aid] = {
                            "name": name,
                            "removed_on": max(d for d, sign in seq if sign < 0),
                            "readded_on": seq[-1][0],
                            "sequence": [{"action": "added" if sign > 0 else "removed",
                                          "date": d}
                                         for d, sign in seq],
                        }
            elif aid:  # present, never removed — a new partner
                prev = added_by_aid.get(aid)
                if prev is None or seq[-1][0] < prev:
                    added_by_aid[aid] = seq[-1][0]
    removed_events = list(removed_by_key.values())
    return added_by_aid, removed_events, readds, removed_all_events

RANKED_STATE = "CA"
# 25 miles, expressed in km (the native unit of dist_km). Matches the
# local-rank radius so "regional context" and "local rank" use the same
# geographic scope. 25 mi is tight enough to feel local (peninsula vs.
# all of the Bay Area) while still giving ~30 peers in most CA metros.
REGIONAL_RADIUS_KM = 25 * 1.60934
MIN_PEER_SAMPLE = 10  # fall back to all-CA if peer group is smaller


# ── Checklist definitions ───────────────────────────────────────────────────
#
# Two sections:
#   1. SB 34 — explicit compliance signals tied to CA Civil Code §1798.90.51–.55
#   2. Transparency — what the agency publishes on its Flock portal
#
# Each item checks whether an agency satisfies a given signal. The result is
# paired with "X of N CA peers also do this" so the reader can gauge how
# common each practice is. Uncrawled agencies get X for every item (no
# transparency page → no signals available).

_URL_RE = re.compile(r"https?://", re.IGNORECASE)

# Audit-related terms scanned in policy text fields as part of the
# "documented_audit" SB 34 check. Module-level so we compile once
# instead of on every evaluate_checklist() call.
_AUDIT_TERMS_RE = re.compile(
    r"\baudit|\breview\b|oversight|accountability",
    re.IGNORECASE,
)

# Flock-supplied template phrase in many portal `overview` fields:
# "real-time alerting of hotlist vehicles to capture wanted criminals."
# Hotlist hits are typically warrants/BOLOs/missing-persons — pre-conviction
# by design. We surface the phrase as a portal-language note (not a
# recipient-flag) and contextualize it as boilerplate.
_WANTED_CRIMINALS_RE = re.compile(r"\bwanted\s+criminals?\b", re.IGNORECASE)


def _portal_language_notes(portal, wanted_criminals_peer_count, wanted_criminals_peer_pool):
    """Detect Flock-template portal language worth surfacing as a callout.

    Returns a list of note objects keyed by `id`; the JS renderer hardcodes
    copy per id. Empty list when nothing matches.
    """
    notes = []
    overview = portal.get("overview")
    if isinstance(overview, str):
        m = _WANTED_CRIMINALS_RE.search(overview)
        if m:
            start = overview.rfind('.', 0, m.start())
            start = 0 if start == -1 else start + 1
            end = overview.find('.', m.end())
            end = len(overview) if end == -1 else end + 1
            notes.append({
                "id": "wanted_criminals",
                "matched_text": overview[start:end].strip(),
                "peer_count": wanted_criminals_peer_count,
                "peer_pool_size": wanted_criminals_peer_pool,
            })
    return notes


def _has_value(portal, key):
    """True if the portal field is a non-empty string."""
    v = portal.get(key)
    return isinstance(v, str) and v.strip() != ""


def _has_number(portal, key):
    """True if the portal field is a non-null number."""
    v = portal.get(key)
    return isinstance(v, (int, float))


def _field_has_url(portal, key):
    """True if the portal field contains an http(s) URL."""
    v = portal.get(key)
    if not isinstance(v, str):
        return False
    return bool(_URL_RE.search(v))


def _any_field_has_url(portal, keys):
    return any(_field_has_url(portal, k) for k in keys)


# SB 34 compliance checks. Each item carries three labels so the UI can
# show the correct reading for the agency's actual state:
#   label_pass: what a passing agency has done (green check)
#   label_fail: what a failing agency did instead (red X) — concrete
#   label_unknown: why we can't tell (orange ?)
# This avoids the "No private entities in sharing list" ✗ contradiction
# where a static positive label reads as an assertion the ✗ negates.
#
# Note: "Publishes downloadable audit records" is not currently detectable —
# the Flock portal renders "Download CSV" as a button with a URL, not a
# text block, and our parser captures it as an empty string. Re-add this
# check once flock_transparency.py extracts the CSV download URL.
SB34_CHECKLIST = [
    {
        "id": "no_private_sharing",
        "label_pass": "Shares only with public agencies",
        "label_fail": "Shares with at least one private entity",
        "label_unknown": "Private sharing not verifiable (no published outbound sharing list)",
        "detail": "CA Civil Code \u00a71798.90.55(b) restricts ALPR sharing to public agencies.",
        "peer_phrase": "share only with public agencies",
    },
    {
        "id": "no_out_of_state_sharing",
        "label_pass": "Does not share with out-of-state entities",
        "label_fail": "Shares with at least one out-of-state entity",
        "label_unknown": "Out-of-state sharing not verifiable (no published outbound sharing list)",
        "detail": "CA Civil Code \u00a71798.90.55(b) and AG Bulletin 2023-DLE-06 prohibit out-of-state sharing.",
        "peer_phrase": "avoid out-of-state sharing",
    },
    {
        "id": "no_federal_sharing",
        "label_pass": "Does not share with federal agencies",
        "label_fail": "Shares with at least one federal agency",
        "label_unknown": "Federal sharing not verifiable (no published outbound sharing list)",
        "detail": "Federal agencies are not \u201cagencies of the state\u201d under \u00a71798.90.5(f).",
        "peer_phrase": "avoid sharing with federal agencies",
    },
    {
        "id": "no_fusion_center_sharing",
        "label_pass": "Does not share with fusion centers",
        "label_fail": "Shares with at least one fusion center",
        "label_unknown": "Fusion-center sharing not verifiable (no published outbound sharing list)",
        "detail": "Fusion centers (e.g., NCRIC) re-distribute ALPR data to their member networks. Their status as \u201cpublic agencies\u201d under \u00a71798.90.5(f) varies by charter; NCRIC in particular has federal staffing and funding ties. Sharing with a fusion center forwards this agency's data to every member of that center.",
        "peer_phrase": "avoid sharing with fusion centers",
    },
    {
        "id": "no_ag_lawsuit_sharing",
        "label_pass": "Does not share with agencies the CA AG has sued",
        "label_fail": "Shares with an agency the CA AG has sued for illegal sharing",
        "label_unknown": "Cannot verify (no published outbound sharing list)",
        "detail": "The CA Attorney General has sued specific CA agencies for illegal out-of-state ALPR sharing in violation of SB 34. Sending data to those agencies continues the same illegal flow.",
        "peer_phrase": "avoid sharing with AG-sued agencies",
    },
    {
        "id": "published_policy",
        "label_pass": "Publishes an ALPR usage and privacy policy",
        "label_fail": "Does not publish an ALPR usage and privacy policy",
        "label_unknown": "Policy publication not verifiable (no public transparency page)",
        "detail": "\u00a71798.90.51(a) requires conspicuously posting a usage and privacy policy.",
        "peer_phrase": "publish an ALPR policy",
    },
    {
        "id": "documented_audit",
        "label_pass": "Documents an audit process",
        "label_fail": "No documented audit process",
        "label_unknown": "Audit process not verifiable (no public transparency page)",
        "detail": "\u00a71798.90.51(b)(5) requires audit provisions for ALPR access.",
        "peer_phrase": "document an audit process",
    },
]

# Transparency checks — what they publish on the Flock portal.
# Same pass/fail/unknown label structure as SB34_CHECKLIST above.
TRANSPARENCY_CHECKLIST = [
    {"id": "has_portal",       "label_pass": "Has a public Flock transparency page",   "label_fail": "No public Flock transparency page", "peer_phrase": "have a public transparency page"},
    {"id": "camera_count",     "label_pass": "Reports camera count",                    "label_fail": "Does not report camera count", "peer_phrase": "report their camera count"},
    {"id": "retention",        "label_pass": "Reports data retention days",              "label_fail": "Does not report data retention", "peer_phrase": "report their data-retention policy"},
    {"id": "vehicles_30d",     "label_pass": "Reports 30-day vehicle detections",        "label_fail": "Does not report 30-day vehicle detections", "peer_phrase": "report 30-day vehicle detections"},
    {"id": "hotlist_hits",     "label_pass": "Reports 30-day hotlist hits",              "label_fail": "Does not report 30-day hotlist hits", "peer_phrase": "report 30-day hotlist hits"},
    {"id": "searches_30d",     "label_pass": "Reports 30-day search counts",             "label_fail": "Does not report 30-day search counts", "peer_phrase": "report 30-day search counts"},
    {"id": "policy_link",      "label_pass": "Links to a full ALPR/department policy",    "label_fail": "No link to a full policy document", "peer_phrase": "link to a full policy document"},
    {"id": "access_policy",    "label_pass": "Publishes access policy",                  "label_fail": "Does not publish access policy", "peer_phrase": "publish an access policy"},
    {"id": "hotlist_policy",   "label_pass": "Publishes hotlist policy",                  "label_fail": "Does not publish hotlist policy", "peer_phrase": "publish a hotlist policy"},
    {"id": "acceptable_use",   "label_pass": "Publishes acceptable-use policy",          "label_fail": "Does not publish acceptable-use policy", "peer_phrase": "publish an acceptable-use policy"},
    {"id": "prohibited_uses",  "label_pass": "Publishes prohibited-uses statement",       "label_fail": "Does not publish prohibited-uses statement", "peer_phrase": "publish a prohibited-uses statement"},
    {"id": "sb54_statement",   "label_pass": "Publishes SB 54 compliance statement",     "label_fail": "Does not publish SB 54 compliance statement", "peer_phrase": "publish an SB 54 statement"},
    {"id": "outbound_list",    "label_pass": "Publishes full outbound sharing list",     "label_fail": "Does not publish outbound sharing list", "peer_phrase": "publish an outbound sharing list"},
    {"id": "inbound_list",     "label_pass": "Publishes full inbound sharing list",      "label_fail": "Does not publish inbound sharing list", "peer_phrase": "publish an inbound sharing list"},
]


def evaluate_checklist(portal, reg, crawled, outbound_ids, reg_by_id):
    """Return dict of check_id -> bool (or None for unknown).

    Uncrawled agencies get False for every check except where noted.
    """
    results = {}

    # ── SB 34 items ──
    # Sharing-based checks: require crawled (unless we can infer outbound)
    if crawled and outbound_ids:
        results["no_private_sharing"] = not any(
            is_flagged_entity(t, reg_by_id) == "private" for t in outbound_ids
        )
        results["no_out_of_state_sharing"] = not any(
            is_flagged_entity(t, reg_by_id) == "out_of_state" for t in outbound_ids
        )
        results["no_federal_sharing"] = not any(
            is_flagged_entity(t, reg_by_id) == "federal" for t in outbound_ids
        )
        # Fusion centers are their own kind — distinct from federal,
        # but still frequently tied to federal staffing and funding.
        # A separate check surfaces this so readers see the signal
        # even when the federal-sharing check passes.
        results["no_fusion_center_sharing"] = not any(
            is_flagged_entity(t, reg_by_id) == "fusion_center" for t in outbound_ids
        )
        # AG-lawsuit check: any recipient tagged ag-lawsuit. These are
        # specific CA agencies the AG sued over illegal out-of-state
        # sharing — distinct from the flag categories above.
        results["no_ag_lawsuit_sharing"] = not any(
            has_tag(reg_by_id.get(t, {}), "ag-lawsuit") for t in outbound_ids
        )
    elif crawled:
        # Crawled, no outbound list published — we don't know
        results["no_private_sharing"] = None
        results["no_out_of_state_sharing"] = None
        results["no_federal_sharing"] = None
        results["no_fusion_center_sharing"] = None
        results["no_ag_lawsuit_sharing"] = None
    else:
        # Uncrawled — no way to verify
        results["no_private_sharing"] = None
        results["no_out_of_state_sharing"] = None
        results["no_federal_sharing"] = None
        results["no_fusion_center_sharing"] = None
        results["no_ag_lawsuit_sharing"] = None

    # Policy published — requires a portal to verify (uncrawled => None)
    if crawled:
        results["published_policy"] = bool(
            _has_value(portal, "alpr_policy")
            or _any_field_has_url(portal, ["policy_info", "alpr_policy", "access_policy"])
        )
    else:
        results["published_policy"] = None

    # Audit process documented — broader than just the search_audit field.
    # Counts as "yes" if:
    #   - the dedicated search_audit field has content, OR
    #   - policy_info links to an external policy document, OR
    #   - any free-form text field mentions audit-related terms
    #     (audit, review, oversight, accountability — see _AUDIT_TERMS_RE)
    if crawled:
        audit_documented = False
        if _has_value(portal, "search_audit"):
            audit_documented = True
        elif _field_has_url(portal, "policy_info"):
            audit_documented = True
        else:
            for field in ("access_policy", "alpr_policy", "acceptable_use_policy",
                          "policy_info", "overview", "additional_info",
                          "hotlist_policy", "restrictions_on_deployment"):
                v = portal.get(field)
                if isinstance(v, str) and _AUDIT_TERMS_RE.search(v):
                    audit_documented = True
                    break
        results["documented_audit"] = audit_documented
    else:
        results["documented_audit"] = None

    # ── Transparency items ──
    # has_portal is always answerable (True/False, never None) — absence
    # of a portal is itself the answer. Every other transparency check
    # returns None for uncrawled agencies (you can't verify what they
    # publish without their portal existing).
    results["has_portal"] = crawled
    if crawled:
        results["camera_count"] = _has_number(portal, "camera_count")
        results["retention"] = _has_number(portal, "data_retention_days")
        results["vehicles_30d"] = _has_number(portal, "vehicles_detected_30d")
        results["hotlist_hits"] = _has_number(portal, "hotlist_hits_30d")
        results["searches_30d"] = _has_number(portal, "searches_30d")
        results["policy_link"] = _any_field_has_url(
            portal, ["policy_info", "alpr_policy", "access_policy"]
        )
        results["access_policy"] = _has_value(portal, "access_policy")
        results["hotlist_policy"] = _has_value(portal, "hotlist_policy")
        results["acceptable_use"] = _has_value(portal, "acceptable_use_policy")
        results["prohibited_uses"] = _has_value(portal, "prohibited_uses")
        results["sb54_statement"] = _has_value(portal, "sb54")
        results["outbound_list"] = bool(
            isinstance(portal.get("sharing_outbound"), list)
            and len(portal.get("sharing_outbound", [])) > 0
        )
        results["inbound_list"] = bool(
            isinstance(portal.get("sharing_inbound"), list)
            and len(portal.get("sharing_inbound", [])) > 0
        )
    else:
        for cid in ("camera_count", "retention", "vehicles_30d", "hotlist_hits",
                    "searches_30d", "policy_link", "access_policy", "hotlist_policy",
                    "acceptable_use", "prohibited_uses", "sb54_statement",
                    "outbound_list", "inbound_list"):
            results[cid] = None

    return results


# Combined list for computing peer counts (dedup'd)
ALL_CHECKS = SB34_CHECKLIST + TRANSPARENCY_CHECKLIST


# ── Flag classification (mirrors build_scoreboard.py) ──────────────────────

def is_flagged_entity(aid, reg_by_id, source_state="CA"):
    """Classify a recipient as a flag kind, or None.

    `source_state` is the two-letter state of the agency doing the
    sharing. The out-of-state flag is source-relative: a recipient is
    "out_of_state" when its state differs from the sharer's, not when it
    differs from California. Defaults to "CA" so CA-only callers
    (checklist evaluation, scoreboard-style peer counts) keep their
    existing behavior unchanged; per-agency report sites pass the
    subject agency's own state so a Washington PD's Washington partners
    aren't mislabeled out-of-state.
    """
    r = reg_by_id.get(aid, {})
    if has_tag(r, "private"):
        return "private"
    r_state = agency_state(r)
    if r_state and source_state and r_state != source_state:
        return "out_of_state"
    t = r.get("agency_type")
    if t in ("federal", "decommissioned", "test", "fusion_center"):
        return t
    return None


# ── Portal data loader ──

def _load_portal_json(reg_entry):
    """Return the latest crawled portal JSON dict, or {} if none found."""
    slugs = reg_entry.get("flock_slugs") or []
    base_slug = reg_entry.get("slug")
    if base_slug and base_slug not in slugs:
        slugs = list(slugs) + [base_slug]
    latest_path = None
    latest_date = ""
    for slug in slugs:
        slug_dir = DATA_DIR / slug
        if not slug_dir.is_dir():
            continue
        for p in portal_jsons(slug_dir):
            if p.stem > latest_date:
                latest_date = p.stem
                latest_path = p
    if latest_path is None:
        return {}
    try:
        return json.loads(latest_path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _load_vendor_pages(axon_dir=None, skydio_dir=None):
    """Public transparency pages on vendors other than Flock, by agency_id.

    Axon: tenants whose ALPR "Policy and Usage" page is published as of the
    last crawl (tenant.json from axon_transparency.py). A tenant that
    publishes nothing is left out — Axon Evidence is near-universal among
    police departments, so a tenant alone says nothing about ALPR use.
    Skydio: public drone-flight dashboards (org.json from drone_flights.py),
    minus simulation/demo orgs.

    Only records linked to a registry agency_id count; an unconfirmed
    `candidate` match doesn't. Either directory may be absent.

    Returns {agency_id: [{vendor, kind, label, url}]}.
    """
    axon_dir = axon_dir or axon_transparency.DATA_DIR
    skydio_dir = skydio_dir or SKYDIO_DIR
    pages = defaultdict(list)
    for path in sorted(axon_dir.glob(f"*/{axon_transparency.TENANT_FILE}")):
        try:
            t = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if t.get("published") and t.get("agency_id") and t.get("host"):
            pages[t["agency_id"]].append({
                "vendor": "Axon",
                "kind": "alpr",
                "label": "Axon ALPR",
                "url": axon_transparency.policy_url(t["host"]),
            })
    for path in sorted(skydio_dir.glob("*/org.json")):
        try:
            org = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not org.get("agency_id") or SKYDIO_SIM_ORG.search(org.get("agency_name") or ""):
            continue
        # The href is rendered as-is (HTML-escaped only), so https-only.
        public = [d for d in org.get("dashboards") or []
                  if d.get("access") == "public" and (d.get("url") or "").startswith("https://")]
        if public:
            # One link per org: every dashboard shows the same flights, and
            # later ones are copies ("[<staff name> COPY FOR EXPERIMENT] Denver
            # Police Department ..."), so the first-created is the original.
            d = min(public, key=lambda d: d.get("created") or "")
            pages[org["agency_id"]].append({
                "vendor": "Skydio",
                "kind": "drone",
                "label": "Skydio drone flights",
                "url": d["url"],
            })
    return pages


def _transparency_pages(reg_entry, crawled, vendor_pages):
    """Every public transparency page for one agency: its Flock portal (when
    crawled) first, then other vendors' pages."""
    pages = []
    if crawled:
        pages.append({
            "vendor": "Flock",
            "kind": "alpr",
            "label": "Flock ALPR",
            "url": f"{BASE_URL}/{agency_active_slug(reg_entry)}",
        })
    pages.extend(vendor_pages.get(reg_entry.get("agency_id"), []))
    return pages


def _load_audit_json(reg_entry):
    """Return the audit-log JSON for an agency, or {} if not published.

    Audits are produced by build_audit_log.py from the search_audit CSV
    embedded in the agency's transparency portal. Only ~70 of 1,500+
    CA agencies publish one. Resolves by primary slug first, then
    legacy flock_slugs.
    """
    slugs = []
    base_slug = reg_entry.get("slug")
    if base_slug:
        slugs.append(base_slug)
    for fs in reg_entry.get("flock_slugs") or []:
        if fs not in slugs:
            slugs.append(fs)
    for slug in slugs:
        path = AUDIT_DIR / f"{slug}.json"
        if path.exists():
            try:
                return json.loads(path.read_text())
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


def _audit_searches_30d(audit):
    """Trailing 30-day search count derived from the union audit log.

    Anchored to the most recent searchDate present, not real-time —
    Flock's CSV is a rolling 30-day window and our PRA-imported rows
    extend further back, so the answer to "how many searches did the
    agency do in a 30-day month" should slide with whatever data we
    have. Returns {count, window_start, window_end} or None when there
    are no usable date rows.

    Delegates to fbi_crime.audit_searches_30d so the report and the
    scoreboard derive identical trailing-30-day counts.
    """
    return audit_searches_30d(audit.get("rows") or [])


def _audit_vs_inbound(audit, direct_inbound):
    """Compare audit-log row networkCounts against the agency's own
    published inbound list size.

    A search row's networkCount is how many agency networks that one
    query touched. If networkCount routinely exceeds the agency's
    own published inbound list, the agency is using Flock's
    statewide / nationwide lookup features — capabilities not granted
    by bilateral sharing. That's the disclosure question.

    We only compare against the agency's DIRECT inbound (the count
    published on its own transparency portal), not against inferred
    inbound from peer outbound lists. The question's bite is that the
    agency's own numbers don't add up; pulling in cross-portal
    inference would make us assert a number the department itself
    didn't publish, which weakens the question. The cost is that this
    only fires for agencies that publish both an inbound list and a
    search audit (about half a dozen CA agencies as of writing).

    Returns None if no usable rows or direct_inbound is zero/missing.
    """
    rows = audit.get("rows") or []
    if not direct_inbound:
        return None
    network_counts = []
    for r in rows:
        nc = r.get("networkCount")
        if nc in (None, ""):
            continue
        try:
            network_counts.append(int(nc))
        except (TypeError, ValueError):
            continue
    if not network_counts:
        return None
    total = len(network_counts)
    over = sum(1 for x in network_counts if x > direct_inbound)
    return {
        "rows_analyzed": total,
        "max_network_count": max(network_counts),
        "median_network_count": int(sorted(network_counts)[total // 2]),
        "exceeding_inbound_count": over,
        "exceeding_inbound_pct": round(100.0 * over / total, 1),
        "inbound_count": direct_inbound,
        "search_date_min": audit.get("search_date_min"),
        "search_date_max": audit.get("search_date_max"),
    }


# ── Geography ──

def dist_km(lat1, lng1, lat2, lng2):
    R = 6371
    dLat = math.radians(lat2 - lat1)
    dLng = math.radians(lng2 - lng1)
    a = (math.sin(dLat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(dLng / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _county_fips_from_geo(geo):
    """Return the 5-digit county FIPS for a registry geo dict, or "".

    Kind-specific:
      - county / cousub: first 5 chars ARE the county FIPS
      - place: first 5 chars are state(2) + place(3), not county; look
        up the county via nearest-centroid in the same state
      - state-only / manual / state / ambiguous / absent: no county data
    """
    if not geo:
        return ""
    fips = geo.get("fips") or ""
    kind = geo.get("kind")
    if kind in ("county", "cousub") and len(fips) >= 5:
        return fips[:5]
    if kind == "place" and len(fips) == 7:
        return county_fips_for_place(fips) or ""
    return ""


# ── Percentile helper ──

_AGENCY_SUFFIXES_RE = re.compile(
    r"\s*\b(PD|SO|SD|DA|FD|DPS|Police Department|Sheriff'?s? Office|"
    r"Sheriff'?s? Department|District Attorney|Fire Department|"
    r"Department of Public Safety|Public Safety|Parks Department|"
    r"Marshal'?s? Office)\b\s*",
    re.IGNORECASE,
)
_STATE_TOKEN_RE = re.compile(r"\s*\b[A-Z]{2}\b\s*")
_PARENS_RE = re.compile(r"\s*\([^)]*\)\s*")
_CITY_OF_RE = re.compile(r"^(City|Town|Village|Borough)\s+of\s+", re.IGNORECASE)


def _place_name_from_agency(agency_name):
    """Heuristic extraction of a place name from an agency display name.

    Mirrors scripts/geocode_agencies.py but standalone so this module's
    fallback population lookup doesn't depend on the geocoder's private
    regexes. Returns an empty string if nothing plausible remains.
    """
    n = agency_name or ""
    n = _PARENS_RE.sub(" ", n)
    n = _AGENCY_SUFFIXES_RE.sub(" ", n)
    n = _STATE_TOKEN_RE.sub(" ", n)
    n = _CITY_OF_RE.sub("", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def _clean_hotlists(raw):
    """Parse the portal's `hotlists_alerted_on` string into a clean list.

    The scraped value is a comma-separated label list (e.g. "California
    SVS, NCMEC Amber Alert"), but at least one portal has bleed-through
    from the adjacent section (newlines + stray numbers). Drop items
    containing newlines or that are pure numeric, dedupe, preserve order.
    """
    if not raw or not isinstance(raw, str):
        return []
    out = []
    seen = set()
    for item in raw.split(","):
        s = item.strip()
        if not s or "\n" in s or s.replace(",", "").replace(".", "").isdigit():
            continue
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def histogram(sorted_values, bins=20):
    """Bin a sorted numeric series for sparkline rendering.

    Returns {bins: [count, ...], min, max}. When min == max (all values
    equal), the single bin holds the whole series. Empty series → None.
    Fixed bin count so the rendered sparkline has a predictable width.
    """
    if not sorted_values:
        return None
    mn = sorted_values[0]
    mx = sorted_values[-1]
    if mn == mx:
        return {"bins": [len(sorted_values)], "min": mn, "max": mx}
    counts = [0] * bins
    width = (mx - mn) / bins
    for v in sorted_values:
        # Put values at the max edge into the last bin, not bin+1.
        idx = int((v - mn) / width)
        if idx >= bins:
            idx = bins - 1
        counts[idx] += 1
    return {"bins": counts, "min": mn, "max": mx}


def _per_1000(metrics, population):
    """Convert raw metrics to per-1,000-residents rates.

    Returns dict of same keys mapped to float or None.
    """
    if not population or population <= 0:
        return {k: None for k in metrics}
    scale = 1000.0 / population
    result = {}
    for k, v in metrics.items():
        if v is None:
            result[k] = None
        else:
            result[k] = round(v * scale, 2)
    return result


def percentile_of(value, sorted_values):
    """Return the percentile (0-100) for ``value`` within ``sorted_values``.

    Uses midpoint-rank percentile: the average of strictly-below and
    at-or-below counts. Handles ties by placing each tied group at the
    middle of its rank range, so neither end of a tied cluster gets
    pinned to 0 or 100. Important for metrics like retention days where
    most agencies share the same value (e.g. 30 days). Returns None for
    value=None or empty sample.
    """
    if value is None or not sorted_values:
        return None
    n = len(sorted_values)
    below = sum(1 for v in sorted_values if v < value)
    at_or_below = sum(1 for v in sorted_values if v <= value)
    return round(100 * (below + at_or_below) / (2 * n))


# ── Main build ──

def main():
    registry = load_registry()
    reg_by_id = registry_by_id()
    # FBI Crime Data Explorer monthly offense counts, keyed by individual
    # ORI (snapshots under assets/cde.ucr.cjis.gov/ from refresh_fbi.py
    # --dataset crime). {} until fetched
    # / until the registry's `ori` lists land — the metric degrades to
    # absent, never errors.
    crime = load_crime()
    # Filter out entries with null slug — those agencies have no crawlable
    # Flock portal and can't produce per-agency reports (reports are keyed
    # by slug for the report.html?agency=<slug> URL pattern).
    id_to_slug = {e["agency_id"]: e["slug"] for e in registry if e.get("slug")}
    slug_to_id = {e["slug"]: e["agency_id"] for e in registry if e.get("slug")}
    # Also handle legacy flock_slugs → primary slug
    for e in registry:
        for fs in e.get("flock_slugs", []):
            slug_to_id.setdefault(fs, e["agency_id"])

    # ── Federal-LE / out-of-state query index ──
    # Scan every published audit log for reason text naming a federal LE
    # agency (USMS / FBI / DEA / ATF / DHS / Secret Service) or an
    # out-of-state LE agency (e.g. "Assist Talent PD (Oregon)"). Keyed by
    # agency_id. Pattern-driven (see federal_le_queries.py), so a new
    # agency entering such reasons is picked up automatically. Used below
    # to flag, in each agency's SB 34 section, any OUTBOUND recipient that
    # has run such queries — the recipient can reach the sharer's plate
    # data on those searches, putting it within range of an entity outside
    # §1798.90.5(f)'s "public agency" definition.
    federal_le_index = build_federal_le_index(AUDIT_DIR, key_by=slug_to_id)

    graph = json.loads(GRAPH_PATH.read_text())
    graph_agencies = graph["agencies"]

    # ── Pass 1: load portal data and core stats for every CA crawled agency ──
    #
    # We build a full peer dataset first so percentiles can be computed
    # within each agency_type.

    ca_crawled = []  # list of dicts with agency_id, type, portal, stats
    for aid, gdata in graph_agencies.items():
        reg = reg_by_id.get(aid, {})
        if agency_state(reg) != RANKED_STATE:
            continue
        if not gdata.get("crawled"):
            continue
        portal = _load_portal_json(reg)
        atype = reg.get("agency_type") or "other"
        ca_crawled.append({
            "agency_id": aid,
            "slug": id_to_slug.get(aid, aid),
            "type": atype,
            "portal": portal,
            "graph": gdata,
            "reg": reg,
        })

    print(f"CA crawled agencies: {len(ca_crawled)}")

    # ── Portal-language peer counts ──
    # Count crawled CA agencies whose latest portal "overview" carries the
    # Flock template phrase "wanted criminals". Surfaced in per-agency
    # reports so readers can see it's boilerplate, not agency-specific
    # framing.
    wanted_criminals_peers = 0
    for a in ca_crawled:
        ov = a["portal"].get("overview")
        if isinstance(ov, str) and _WANTED_CRIMINALS_RE.search(ov):
            wanted_criminals_peers += 1
    wanted_criminals_peer_pool = len(ca_crawled)

    # ── Checklist completion counts (by agency_type and overall) ──
    #
    # We compute peer totals against ALL CA agencies with Flock cameras,
    # crawled or not. This makes "has transparency page" a meaningful
    # comparison (denominator includes cities without portals).

    # All CA agencies in registry that appear in the graph (have any
    # outbound/inbound activity or crawl data)
    ca_all = []
    for aid, gdata in graph_agencies.items():
        reg = reg_by_id.get(aid, {})
        if agency_state(reg) != RANKED_STATE:
            continue
        portal = _load_portal_json(reg) if gdata.get("crawled") else {}
        atype = reg.get("agency_type") or "other"
        ca_all.append({
            "agency_id": aid,
            "slug": id_to_slug.get(aid, aid),
            "type": atype,
            "portal": portal,
            "graph": gdata,
            "reg": reg,
            "crawled": bool(gdata.get("crawled")),
            "outbound_ids": gdata.get("sharing_outbound_ids", []),
        })

    check_ids = [item["id"] for item in ALL_CHECKS]
    # For each check, track how many agencies PASS (value == True) and
    # how many agencies the check is ANSWERABLE for (value != None).
    # The denominator for peer stats is the answerable count, so
    # uncrawled agencies don't artificially inflate the "failing" pool
    # for checks we literally can't evaluate without their portal.
    #
    # Exception: "has_portal" is always answerable — lack of a portal IS
    # the failing answer.
    checklist_pass_all = {cid: 0 for cid in check_ids}
    checklist_applicable_all = {cid: 0 for cid in check_ids}
    checklist_pass_by_type = defaultdict(lambda: defaultdict(int))
    checklist_applicable_by_type = defaultdict(lambda: defaultdict(int))
    type_totals = defaultdict(int)  # agency_type -> total CA-registry count
    # Cache per-agency results so we can roll them up for local peer
    # comparisons on each report (e.g. "X of 13 agencies in the same
    # county pass this check").
    checklist_results_by_aid = {}
    for a in ca_all:
        type_totals[a["type"]] += 1
        results = evaluate_checklist(
            a["portal"], a["reg"], a["crawled"], a["outbound_ids"], reg_by_id
        )
        checklist_results_by_aid[a["agency_id"]] = results
        for cid, v in results.items():
            if v is True:
                checklist_pass_all[cid] += 1
                checklist_pass_by_type[a["type"]][cid] += 1
            if v is not None:
                checklist_applicable_all[cid] += 1
                checklist_applicable_by_type[a["type"]][cid] += 1

    # ── Sorted numeric series for percentile computation ──
    #
    # Built per agency_type (and "ALL" as fallback). Each key is a metric name.
    #
    # We compute both raw metrics and per-1,000-residents rates. Per-capita
    # rates are typically the more meaningful comparison — a small city
    # will show high raw-per-capita detections purely because its denominator
    # is small, but the per-capita percentile tells you whether it's
    # unusually high *among peers of similar size*.

    def _pop(a):
        fips = (a["reg"].get("geo") or {}).get("fips")
        pop = lookup_population(fips) if fips else None
        # Same fallback as the per-agency loop: for manual-geocoded
        # entries without FIPS, try to resolve by agency name + state.
        if pop is None:
            st = agency_state(a["reg"])
            if st:
                candidate = _place_name_from_agency(
                    agency_display_name(a["reg"], a["slug"])
                )
                if candidate:
                    place = lookup_place(candidate, st)
                    if place:
                        pop = lookup_population(place["fips"])
        return pop

    def _area(a):
        """Land area in sqmi, with name-based fallback like _pop."""
        fips = (a["reg"].get("geo") or {}).get("fips")
        area = lookup_area_sqmi(fips) if fips else None
        if area is None:
            st = agency_state(a["reg"])
            if st:
                candidate = _place_name_from_agency(
                    agency_display_name(a["reg"], a["slug"])
                )
                if candidate:
                    place = lookup_place(candidate, st)
                    if place:
                        area = lookup_area_sqmi(place["fips"])
        return area

    def _rate(value, pop):
        if value is None or not pop:
            return None
        return 1000.0 * value / pop

    METRICS = [
        ("cameras", lambda a: a["graph"].get("camera_count")),
        ("vehicles_30d", lambda a: a["portal"].get("vehicles_detected_30d")),
        ("hotlist_hits_30d", lambda a: a["portal"].get("hotlist_hits_30d")),
        ("searches_30d", lambda a: a["portal"].get("searches_30d")),
        ("outbound", lambda a: a["graph"].get("sharing_outbound_count") or 0),
        ("retention_days", lambda a: a["portal"].get("data_retention_days")),
    ]

    # {metric: {type: sorted_list}}
    series_by_type = defaultdict(lambda: defaultdict(list))
    series_all = defaultdict(list)
    # Per-capita series — only computed for agencies with population data.
    rate_series_by_type = defaultdict(lambda: defaultdict(list))
    rate_series_all = defaultdict(list)
    # Local ranking requires per-agency metric snapshots so we can
    # filter to "peers in the same county / within 25 miles" at
    # report-build time. Cache each crawled agency's raw + per-capita +
    # density (per-sqmi) metric values along with geography.
    LOCAL_RADIUS_MI = 25
    LOCAL_RADIUS_KM = LOCAL_RADIUS_MI * 1.60934
    # Separate series for camera-density (cameras/sqmi). Only meaningful
    # for cameras; vehicles-per-sqmi and hits-per-sqmi are dominated by
    # traffic volume, not camera layout, so we don't compute them.
    density_series_by_type = defaultdict(list)  # type -> sorted list of cameras/sqmi
    density_series_all = []
    # Downstream-search series: each agency's total = self.searches +
    # sum of crawled recipients' searches. Requires two passes — we
    # build a searches-by-aid lookup first, then compute downstream
    # totals from it. Peer percentiles come from this series.
    downstream_series_by_type = defaultdict(list)
    downstream_series_all = []
    # Reach series: average / farthest km across outbound recipients.
    # Included so the reach cell can show "this agency vs peer" on
    # the same pill treatment we use for cameras, searches, etc.
    reach_avg_series_by_type = defaultdict(list)
    reach_avg_series_all = []
    reach_far_series_by_type = defaultdict(list)
    reach_far_series_all = []
    searches_by_aid = {}
    for a in ca_crawled:
        s = a["portal"].get("searches_30d")
        if isinstance(s, (int, float)):
            searches_by_aid[a["agency_id"]] = s
    crawled_agency_metrics = []  # list of dicts: {agency_id, lat, lng, county_fips, values, rates, density, downstream}
    for a in ca_crawled:
        pop = _pop(a)
        area = _area(a)
        values = {}
        rates = {}
        density = None
        for metric, getter in METRICS:
            v = getter(a)
            if v is not None:
                series_by_type[metric][a["type"]].append(v)
                series_all[metric].append(v)
                values[metric] = v
            rate = _rate(v, pop)
            if rate is not None:
                rate_series_by_type[metric][a["type"]].append(rate)
                rate_series_all[metric].append(rate)
                rates[metric] = rate
        # Camera density
        cams = a["graph"].get("camera_count")
        if cams is not None and area and area > 0:
            density = round(cams / area, 2)
            density_series_by_type[a["type"]].append(density)
            density_series_all.append(density)
        # Downstream searches total (self + crawled recipients that
        # publish search counts). Always defined for crawled agencies,
        # even if the agency itself doesn't publish searches.
        downstream_total = 0
        self_s = a["portal"].get("searches_30d")
        if isinstance(self_s, (int, float)):
            downstream_total += int(self_s)
        for t_id in a["graph"].get("sharing_outbound_ids", []):
            if t_id in searches_by_aid:
                downstream_total += int(searches_by_aid[t_id])
        downstream_series_by_type[a["type"]].append(downstream_total)
        downstream_series_all.append(downstream_total)
        # Reach: avg + farthest km over geocoded outbound recipients.
        # Same calc the per-report loop uses later; duplicated here so
        # it contributes to the peer series without requiring a third
        # pass through the data.
        a_lat, a_lng = agency_coords(a["reg"])
        reach_avg_km = None
        reach_far_km = None
        if a_lat is not None and a_lng is not None:
            dists = []
            for tid in a["graph"].get("sharing_outbound_ids", []):
                tr = reg_by_id.get(tid, {})
                tlat, tlng = agency_coords(tr)
                if tlat is None or tlng is None:
                    continue
                dists.append(dist_km(a_lat, a_lng, tlat, tlng))
            if dists:
                reach_avg_km = round(sum(dists) / len(dists), 1)
                reach_far_km = round(max(dists), 1)
                reach_avg_series_by_type[a["type"]].append(reach_avg_km)
                reach_avg_series_all.append(reach_avg_km)
                reach_far_series_by_type[a["type"]].append(reach_far_km)
                reach_far_series_all.append(reach_far_km)
        a_county_fips = _county_fips_from_geo(a["reg"].get("geo"))
        crawled_agency_metrics.append({
            "agency_id": a["agency_id"],
            "slug": a["slug"],
            "lat": a_lat,
            "lng": a_lng,
            "county_fips": a_county_fips,
            "values": values,
            "rates": rates,
            # Only one density metric (cameras/sqmi), stored under the
            # "cameras" key to mirror the other metric-keyed dicts.
            "density": {"cameras": density} if density is not None else {},
            "downstream_searches": downstream_total,
            "reach_avg_km": reach_avg_km,
            "reach_far_km": reach_far_km,
        })
    for metric in list(series_all.keys()):
        series_all[metric].sort()
        for t in series_by_type[metric]:
            series_by_type[metric][t].sort()
    for metric in list(rate_series_all.keys()):
        rate_series_all[metric].sort()
        for t in rate_series_by_type[metric]:
            rate_series_by_type[metric][t].sort()
    density_series_all.sort()
    for t in density_series_by_type:
        density_series_by_type[t].sort()
    downstream_series_all.sort()
    for t in downstream_series_by_type:
        downstream_series_by_type[t].sort()
    reach_avg_series_all.sort()
    for t in reach_avg_series_by_type:
        reach_avg_series_by_type[t].sort()
    reach_far_series_all.sort()
    for t in reach_far_series_by_type:
        reach_far_series_by_type[t].sort()
    # Index crawled_agency_metrics by agency_id for O(1) lookup below.
    crawled_metrics_by_aid = {m["agency_id"]: m for m in crawled_agency_metrics}

    def median(values):
        if not values:
            return None
        n = len(values)
        if n % 2:
            return values[n // 2]
        return (values[n // 2 - 1] + values[n // 2]) / 2

    def peer_series(metric, atype):
        """Return (series, is_fallback, peer_type)."""
        s = series_by_type[metric].get(atype, [])
        if len(s) >= MIN_PEER_SAMPLE:
            return s, False, atype
        return series_all[metric], True, "all"

    def peer_rate_series(metric, atype):
        """Return (series, is_fallback, peer_type) for per-1,000 rates."""
        s = rate_series_by_type[metric].get(atype, [])
        if len(s) >= MIN_PEER_SAMPLE:
            return s, False, atype
        return rate_series_all[metric], True, "all"

    def peer_density_series(atype):
        """Return (series, is_fallback, peer_type) for cameras-per-sqmi."""
        s = density_series_by_type.get(atype, [])
        if len(s) >= MIN_PEER_SAMPLE:
            return s, False, atype
        return density_series_all, True, "all"

    def peer_reach_series(kind, atype):
        """Return (series, is_fallback, peer_type) for reach km.
        kind = 'avg' or 'far'."""
        if kind == "avg":
            by_type, all_series = reach_avg_series_by_type, reach_avg_series_all
        else:
            by_type, all_series = reach_far_series_by_type, reach_far_series_all
        s = by_type.get(atype, [])
        if len(s) >= MIN_PEER_SAMPLE:
            return s, False, atype
        return all_series, True, "all"

    def peer_downstream_series(atype):
        """Return (series, is_fallback, peer_type) for downstream-search totals."""
        s = downstream_series_by_type.get(atype, [])
        if len(s) >= MIN_PEER_SAMPLE:
            return s, False, atype
        return downstream_series_all, True, "all"

    def local_peers_for(source_aid, source_lat, source_lng, source_county_fips):
        """Return (peers, scope) for an agency's local comparison pool.

        Primary: crawled agencies sharing the same 5-digit county FIPS.
        Fallback: crawled agencies within ~50 miles.
        Agencies without coordinates can't fall back to distance.
        Excludes the source agency itself.

        Scope is one of "county", "nearby" (50mi), or None if the pool
        is too small to be meaningful (< MIN_PEER_SAMPLE). In that case
        the local ranking is omitted for this agency.
        """
        # Try same county first
        if source_county_fips:
            county_peers = [
                p for p in crawled_agency_metrics
                if p["agency_id"] != source_aid and p["county_fips"] == source_county_fips
            ]
            if len(county_peers) >= MIN_PEER_SAMPLE:
                return county_peers, "county"

        # Fallback to distance
        if source_lat is not None and source_lng is not None:
            nearby = [
                p for p in crawled_agency_metrics
                if p["agency_id"] != source_aid
                and p["lat"] is not None and p["lng"] is not None
                and dist_km(source_lat, source_lng, p["lat"], p["lng"]) <= LOCAL_RADIUS_KM
            ]
            if len(nearby) >= MIN_PEER_SAMPLE:
                return nearby, "nearby"

        # Not enough local peers; report will omit local rank
        return [], None

    def local_series(peers, metric, per_capita):
        """Build a sorted value series for the given metric from a peer list."""
        key = "rates" if per_capita else "values"
        s = sorted(p[key].get(metric) for p in peers if p[key].get(metric) is not None)
        return s

    def local_reach_series(peers, kind):
        """Sorted series of peer reach_avg_km or reach_far_km."""
        k = "reach_avg_km" if kind == "avg" else "reach_far_km"
        return sorted(p[k] for p in peers if p.get(k) is not None)

    # ── Build graph-wide flag classification cache ──
    outbound_by_id = {aid: d.get("sharing_outbound_ids", []) for aid, d in graph_agencies.items()}
    # Set-form lookup for fast "is X in Y's outbound?" reciprocity checks.
    outbound_set_by_id = {aid: set(ids) for aid, ids in outbound_by_id.items()}
    # True/False/None — None when uncrawled (we have no portal to know
    # whether the agency published an outbound section at all). Used to
    # distinguish "B confirmed no sharing back" from "B's portal doesn't
    # publish a sharing list" in the reciprocity buckets below.
    outbound_pub_by_id = {
        aid: d.get("sharing_outbound_published") for aid, d in graph_agencies.items()
    }

    # ── Pass 2: build a report entry for EVERY agency in the registry ──
    #
    # (Including uncrawled — they get a skeletal report using inbound
    # inferred from other agencies' outbound.)

    # Pre-compute "who shares with agency X" across the graph
    # (source_id -> list of target_ids). Invert for reverse lookup.
    inbound_inferred_by_id = defaultdict(set)
    for source_id, out_ids in outbound_by_id.items():
        for target_id in out_ids:
            if target_id != source_id:
                inbound_inferred_by_id[target_id].add(source_id)

    # Inverse: "agency X shares with Y" inferred from Y publishing an
    # inbound list that names X. Only ~10% of CA portals populate the
    # inbound section, so this yields far fewer edges than inferred
    # inbound — but when an uncrawled agency is named in someone's
    # inbound list we can actually tell one of its outbound partners.
    outbound_inferred_by_id = defaultdict(set)
    for target_id, gdata in graph_agencies.items():
        if not gdata.get("crawled"):
            continue
        for source_id in gdata.get("sharing_inbound_ids", []):
            if source_id != target_id:
                outbound_inferred_by_id[source_id].add(target_id)

    # Freshness window for FBI sworn data: count an agency only if its latest
    # FBI Police-Employment year is within one year of the newest vintage we
    # have (e.g. 2024–2025). Agencies that stopped reporting (last seen 2019)
    # are excluded rather than presented as current staffing.
    _latest_sworn_year = sworn_latest_year()
    sworn_min_year = (_latest_sworn_year - 1) if _latest_sworn_year else None

    vendor_pages = _load_vendor_pages()

    reports = {}
    for e in registry:
        aid = e["agency_id"]
        slug = e.get("slug")
        if not slug:
            # Per-agency reports are keyed by slug (URL: report.html?agency=<slug>).
            # Agencies without a verified Flock slug can't produce a report.
            continue
        reg = e
        gdata = graph_agencies.get(aid, {})
        crawled = bool(gdata.get("crawled"))
        portal = _load_portal_json(reg) if crawled else {}
        atype = reg.get("agency_type") or "other"

        # Flock-template language flags (e.g., "wanted criminals" in the
        # overview blurb). Only crawled agencies have an overview to scan.
        portal_language_notes = (
            _portal_language_notes(portal, wanted_criminals_peers, wanted_criminals_peer_pool)
            if crawled else []
        )

        lat, lng = agency_coords(reg)
        state = agency_state(reg)
        geo_fips = (reg.get("geo") or {}).get("fips")
        population = lookup_population(geo_fips) if geo_fips else None
        # ACS B25046 — vehicles available to households in this geo.
        # Used as a denominator for per-vehicle rates (plates
        # detected per household vehicle, etc.).
        household_vehicles = lookup_vehicles(geo_fips) if geo_fips else None
        # Land area in square miles (for per-sqmi camera-density metric).
        # Only meaningful for place/county-FIPS agencies; manual and
        # state-only entries get None.
        land_sqmi = lookup_area_sqmi(geo_fips) if geo_fips else None
        # Fallback: if the registry has no FIPS (e.g. kind=manual hand-
        # curated before geocoding), try looking up the place by name so
        # we can still report population / vehicles. This is a read-time
        # fallback; the proper fix is to upgrade the registry entry to
        # kind=place with a FIPS code via geocode_agencies.py.
        if (population is None or household_vehicles is None) and state:
            candidate = _place_name_from_agency(agency_display_name(reg, slug))
            if candidate:
                place = lookup_place(candidate, state)
                if place:
                    if population is None:
                        p = lookup_population(place["fips"])
                        if p:
                            population = p
                    if household_vehicles is None:
                        v = lookup_vehicles(place["fips"])
                        if v:
                            household_vehicles = v

        # ── Core stats ──
        cameras = gdata.get("camera_count")
        retention = gdata.get("data_retention_days")
        vehicles_30d = portal.get("vehicles_detected_30d")
        hotlist_hits = portal.get("hotlist_hits_30d")
        hotlists_alerted_on = _clean_hotlists(portal.get("hotlists_alerted_on"))
        searches_30d = portal.get("searches_30d")
        outbound_count = gdata.get("sharing_outbound_count", 0)
        inbound_count = gdata.get("sharing_inbound_count", 0)
        outbound_ids = gdata.get("sharing_outbound_ids", [])
        inbound_ids = gdata.get("sharing_inbound_ids", [])

        # ── Checklist ──
        # Only meaningful for CA agencies (peer pool is CA). For non-CA,
        # we emit an empty checklist; the report UI can skip the section.
        checklist_results = {}
        checklist_sb34 = []
        checklist_transparency = []
        # Build failure-detail strings for the sharing-based SB 34 checks.
        # When an agency fails "no private sharing", we want the UI to
        # name which private entities triggered the failure (up to a small
        # limit — long lists are referenced to the Flagged Recipients
        # section instead). Computed once here because we already have
        # the flagged_recipients list ready.
        failure_details = {}
        # Caveat entities: cases where a check technically passes but a
        # related concern applies. Today this is only used for the
        # federal-sharing check: an agency that doesn't share with any
        # entity tagged "federal" still may be sharing with a fusion
        # center (e.g., NCRIC) that has federal funding, staffing, or
        # governance ties. The check stays green but the report surfaces
        # the caveat.
        caveat_details = {}
        if state == RANKED_STATE:
            checklist_results = evaluate_checklist(
                portal, reg, crawled, outbound_ids, reg_by_id
            )
            # Collect names by flag kind for failure detail
            names_by_kind = defaultdict(list)
            for target_id in outbound_ids:
                k = is_flagged_entity(target_id, reg_by_id)
                if k:
                    tr = reg_by_id.get(target_id, {})
                    names_by_kind[k].append(
                        agency_display_name(tr, id_to_slug.get(target_id, target_id))
                    )
            # Names of AG-lawsuit recipients — collected separately from
            # flag-kind since ag-lawsuit is a tag, not a kind.
            ag_lawsuit_names = []
            for target_id in outbound_ids:
                tr = reg_by_id.get(target_id, {})
                if has_tag(tr, "ag-lawsuit"):
                    ag_lawsuit_names.append(
                        agency_display_name(tr, id_to_slug.get(target_id, target_id))
                    )
            failure_details = {
                "no_private_sharing": names_by_kind["private"],
                "no_out_of_state_sharing": names_by_kind["out_of_state"],
                "no_federal_sharing": names_by_kind["federal"],
                "no_fusion_center_sharing": names_by_kind["fusion_center"],
                "no_ag_lawsuit_sharing": ag_lawsuit_names,
            }
            # Fusion-center sharing is now its own standalone check, so
            # we no longer piggyback it as a caveat on the federal
            # check. Caveat dict kept in case future checks need it.
            caveat_details = {}
            peer_t = atype if type_totals.get(atype, 0) >= MIN_PEER_SAMPLE else "all"
            if peer_t == "all":
                total_peers = sum(type_totals.values())
            else:
                total_peers = type_totals[peer_t]

            for section_items, out_list in (
                (SB34_CHECKLIST, checklist_sb34),
                (TRANSPARENCY_CHECKLIST, checklist_transparency),
            ):
                for item in section_items:
                    cid = item["id"]
                    if peer_t == "all":
                        peer_pass = checklist_pass_all[cid]
                        peer_applicable = checklist_applicable_all[cid]
                    else:
                        peer_pass = checklist_pass_by_type[peer_t][cid]
                        peer_applicable = checklist_applicable_by_type[peer_t][cid]
                    out_list.append({
                        "id": cid,
                        # Three labels so the UI can show text that
                        # matches the pass/fail/unknown state instead
                        # of a static assertion.
                        "label_pass": item.get("label_pass") or item.get("label"),
                        "label_fail": item.get("label_fail") or item.get("label"),
                        "label_unknown": item.get("label_unknown")
                            or (item.get("label_fail") or item.get("label")),
                        # Short third-person-plural phrase naming the
                        # action, used in "XX% of peers <peer_phrase>"
                        # so the peer stat reads as a specific behavior
                        # rather than an abstract "pass".
                        "peer_phrase": item.get("peer_phrase"),
                        "detail": item.get("detail"),
                        "value": checklist_results.get(cid),  # True/False/None
                        # For sharing-based failures, list of entity names
                        # that triggered the failure. UI shows the first
                        # few and refers to Flagged Recipients for more.
                        "failure_entities": failure_details.get(cid) or [],
                        "caveat_entities": caveat_details.get(cid) or [],
                        # peer_count: # passing the check
                        # peer_applicable: # where the check is answerable
                        # peer_total: all CA peers (for checks like has_portal)
                        "peer_count": peer_pass,
                        "peer_applicable": peer_applicable,
                        "peer_total": total_peers,
                        "peer_type": peer_t,
                        # Statewide (all CA agencies, not type-scoped).
                        # Lets the UI show "X% of CA city police pass
                        # AND Y% of all CA agencies pass" so the reader
                        # sees whether the concern is widespread or
                        # specific to this agency's peer group.
                        "state_count": checklist_pass_all[cid],
                        "state_applicable": checklist_applicable_all[cid],
                        "state_total": sum(type_totals.values()),
                    })

        # ── Percentiles (only for CA crawled) ──
        #
        # Emits both raw and per-1,000-residents percentiles. Per-capita
        # percentiles use the population of this agency to normalize; the
        # comparison is against other agencies' per-capita rates in the
        # same peer group.
        percentiles = {}
        medians = {}
        peer_sample = {}
        percentiles_per_1000 = {}
        medians_per_1000 = {}
        peer_sample_per_1000 = {}
        # Local (county / 50-mile) percentiles, parallel to statewide.
        percentiles_local = {}
        medians_local = {}
        peer_sample_local = {}
        percentiles_per_1000_local = {}
        medians_per_1000_local = {}
        peer_sample_per_1000_local = {}
        # Camera density: cameras per square mile of jurisdiction.
        # Only meaningful for place/county-FIPS agencies.
        cameras_per_sqmi = None
        percentile_density = None
        median_density = None
        peer_sample_density = None
        percentile_density_local = None
        median_density_local = None
        peer_sample_density_local = None
        # Downstream-searches comparison (state + local).
        downstream_total = None
        percentile_downstream = None
        median_downstream = None
        peer_sample_downstream = None
        percentile_downstream_local = None
        median_downstream_local = None
        peer_sample_downstream_local = None
        # Reach (avg + farthest km) vs peers.
        reach_percentiles = {}
        reach_medians = {}
        reach_peer_samples = {}
        reach_percentiles_local = {}
        reach_medians_local = {}
        reach_peer_samples_local = {}
        if state == RANKED_STATE and crawled:
            metric_values = {
                "cameras": cameras,
                "vehicles_30d": vehicles_30d,
                "hotlist_hits_30d": hotlist_hits,
                "searches_30d": searches_30d,
                "outbound": outbound_count,
                "retention_days": retention,
            }

            # Compute the local peer pool once for this agency. The same
            # pool is reused for raw and per-capita rankings.
            #
            # County-scope agencies (sheriffs) are skipped: their "same
            # county" pool is the city PDs they overlay, which is
            # structurally apples-to-oranges — the sheriff's jurisdiction
            # covers unincorporated areas + overlays every city, so raw
            # numbers trivially dominate and per-capita uses a denominator
            # that already contains every peer's population.
            if atype == "county":
                local_peers, local_scope = [], None
            else:
                source_county = _county_fips_from_geo(reg.get("geo"))
                local_peers, local_scope = local_peers_for(
                    aid, lat, lng, source_county
                )

            for metric, v in metric_values.items():
                series, fallback, peer_type = peer_series(metric, atype)
                percentiles[metric] = percentile_of(v, series)
                medians[metric] = median(series)
                peer_sample[metric] = {
                    "size": len(series),
                    "type": peer_type,
                    "fallback": fallback,
                }

                # Per-capita percentile (only if we have population)
                if population and v is not None:
                    rate = 1000.0 * v / population
                    r_series, r_fallback, r_peer_type = peer_rate_series(metric, atype)
                    percentiles_per_1000[metric] = percentile_of(rate, r_series)
                    medians_per_1000[metric] = median(r_series)
                    peer_sample_per_1000[metric] = {
                        "size": len(r_series),
                        "type": r_peer_type,
                        "fallback": r_fallback,
                    }

                # Local percentiles (same peer pool for all metrics).
                if local_scope:
                    l_series = local_series(local_peers, metric, per_capita=False)
                    if l_series:
                        percentiles_local[metric] = percentile_of(v, l_series)
                        medians_local[metric] = median(l_series)
                        peer_sample_local[metric] = {
                            "size": len(l_series),
                            "scope": local_scope,  # "county" or "nearby"
                        }
                    # Per-capita local
                    if population and v is not None:
                        l_rate_series = local_series(local_peers, metric, per_capita=True)
                        if l_rate_series:
                            rate = 1000.0 * v / population
                            percentiles_per_1000_local[metric] = percentile_of(rate, l_rate_series)
                            medians_per_1000_local[metric] = median(l_rate_series)
                            peer_sample_per_1000_local[metric] = {
                                "size": len(l_rate_series),
                                "scope": local_scope,
                            }

            # ── Downstream-searches peer comparison ──
            # Read the pre-computed total from our pass-1 cache — keeps
            # this block O(peers) instead of re-iterating recipients.
            cm = crawled_metrics_by_aid.get(aid)
            if cm is not None:
                downstream_total = cm["downstream_searches"]
            if downstream_total is not None:
                ds_series, ds_fb, ds_pt = peer_downstream_series(atype)
                percentile_downstream = percentile_of(downstream_total, ds_series)
                median_downstream = median(ds_series)
                peer_sample_downstream = {
                    "size": len(ds_series),
                    "type": ds_pt,
                    "fallback": ds_fb,
                }
                if local_scope:
                    l_ds = sorted(
                        p["downstream_searches"]
                        for p in local_peers
                        if p.get("downstream_searches") is not None
                    )
                    if l_ds:
                        percentile_downstream_local = percentile_of(downstream_total, l_ds)
                        median_downstream_local = median(l_ds)
                        peer_sample_downstream_local = {
                            "size": len(l_ds),
                            "scope": local_scope,
                        }

            # ── Reach (avg/far km) peer comparison ──
            cm_reach = crawled_metrics_by_aid.get(aid)
            if cm_reach is not None:
                for kind, val in (("avg", cm_reach.get("reach_avg_km")),
                                  ("far", cm_reach.get("reach_far_km"))):
                    if val is None:
                        continue
                    rseries, rfb, rpt = peer_reach_series(kind, atype)
                    reach_percentiles[kind] = percentile_of(val, rseries)
                    reach_medians[kind] = median(rseries)
                    reach_peer_samples[kind] = {
                        "size": len(rseries),
                        "type": rpt,
                        "fallback": rfb,
                    }
                    if local_scope:
                        l_rseries = local_reach_series(local_peers, kind)
                        if l_rseries:
                            reach_percentiles_local[kind] = percentile_of(val, l_rseries)
                            reach_medians_local[kind] = median(l_rseries)
                            reach_peer_samples_local[kind] = {
                                "size": len(l_rseries),
                                "scope": local_scope,
                            }

            # ── Camera density (cameras per sq mi) ──
            # Name-based fallback for land area on manual-geocoded entries,
            # mirroring the _pop / _area fallback logic.
            if not land_sqmi and state:
                candidate = _place_name_from_agency(
                    agency_display_name(reg, slug)
                )
                if candidate:
                    place = lookup_place(candidate, state)
                    if place:
                        land_sqmi = lookup_area_sqmi(place["fips"])
            if cameras is not None and land_sqmi and land_sqmi > 0:
                cameras_per_sqmi = round(cameras / land_sqmi, 2)
                d_series, d_fallback, d_peer_type = peer_density_series(atype)
                percentile_density = percentile_of(cameras_per_sqmi, d_series)
                median_density = median(d_series)
                peer_sample_density = {
                    "size": len(d_series),
                    "type": d_peer_type,
                    "fallback": d_fallback,
                }
                # Local density (using the same local peer pool)
                if local_scope:
                    l_d_series = sorted(
                        p["density"].get("cameras")
                        for p in local_peers
                        if p["density"].get("cameras") is not None
                    )
                    if l_d_series:
                        percentile_density_local = percentile_of(cameras_per_sqmi, l_d_series)
                        median_density_local = median(l_d_series)
                        peer_sample_density_local = {
                            "size": len(l_d_series),
                            "scope": local_scope,
                        }

        # ── Downstream search reach ──
        # Self searches plus all crawled outbound recipients' searches
        # over the last 30 days. This approximates how many times the
        # agency's ALPR data is being queried across the network it
        # shares with — the agency may run 100 searches itself but its
        # data could be touched by 50,000 queries when redistributed to
        # hundreds of recipients.
        #
        # Caveat: many portals don't publish searches_30d. Coverage is
        # the share of outbound recipients where we have a number.
        #
        # Also collects a per-recipient breakdown so the report can show
        # the top re-searchers (recipients that query the most) alongside
        # the aggregate number.
        ds_total = searches_30d if isinstance(searches_30d, (int, float)) else 0
        ds_outbound_with_data = 0
        # Split the "why aren't we counting this recipient?" into two
        # populations so the caveat can distinguish "no portal at all"
        # from "has portal but didn't publish searches". These are
        # different accountability stories: the first is the recipient
        # not operating a transparency page, the second is the page
        # existing but omitting the number.
        ds_no_portal = 0
        ds_portal_no_field = 0
        top_researchers = []
        for target_id in outbound_ids:
            t_gdata = graph_agencies.get(target_id, {})
            tr = reg_by_id.get(target_id, {})
            if not t_gdata.get("crawled"):
                ds_no_portal += 1
                continue
            t_portal = _load_portal_json(tr)
            t_searches = t_portal.get("searches_30d")
            if isinstance(t_searches, (int, float)):
                ds_total += t_searches
                ds_outbound_with_data += 1
                top_researchers.append({
                    "slug": id_to_slug.get(target_id, target_id),
                    "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                    "searches": int(t_searches),
                })
            else:
                ds_portal_no_field += 1
        top_researchers.sort(key=lambda r: -r["searches"])
        downstream_searches = {
            "total": int(ds_total) if ds_total else 0,
            "recipients_total": len(outbound_ids),
            "recipients_with_data": ds_outbound_with_data,
            "recipients_no_portal": ds_no_portal,
            "recipients_portal_no_search_field": ds_portal_no_field,
            "self_included": isinstance(searches_30d, (int, float)),
            "top_researchers": top_researchers[:10],
        } if outbound_ids else None

        # ── Sworn-officer reach (who can access this agency's data) ──
        # Sum of FULL-TIME SWORN OFFICERS across the FBI ORIs of all outbound
        # recipients, deduped so a shared/umbrella ORI counts once. Civilians
        # (analysts, dispatchers, records clerks who may also query ALPR) are
        # tracked alongside. Umbrella agencies (CHP, State Parks) carry many
        # ORIs. Recipients with NO FBI ORI — DA offices, fusion centers, most
        # fire, private campus PDs — are uncounted and surfaced as
        # recipients_no_ori so the report can disclose the gap. Conservative by
        # construction: the real number is higher than what we can confirm.
        recip_oris = set()
        recip_with_ori = 0
        top_employers = []
        for target_id in outbound_ids:
            tr = reg_by_id.get(target_id, {})
            t_oris = tr.get("ori") or []
            if not t_oris:
                continue
            recip_with_ori += 1
            recip_oris.update(t_oris)
            t_sw = sworn_for_oris(t_oris, min_year=sworn_min_year)
            if t_sw["officers"]:
                top_employers.append({
                    "slug": id_to_slug.get(target_id, target_id),
                    "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                    "officers": t_sw["officers"],
                })
        top_employers.sort(key=lambda r: -r["officers"])
        sw = sworn_for_oris(recip_oris, min_year=sworn_min_year)
        sworn_access = {
            "officers": sw["officers"],
            "civilians": sw["civilians"],
            "total": sw["total"],
            "data_year": sw["data_year"],
            "recipients_total": len(outbound_ids),
            "recipients_with_ori": recip_with_ori,
            "recipients_no_ori": len(outbound_ids) - recip_with_ori,
            "oris_with_data": sw["oris_with_data"],
            "oris_stale": sw["oris_stale"],
            "oris_no_data": sw["oris_no_data"],
            "top_employers": top_employers[:10],
        } if outbound_ids else None

        # ── Search intensity per officer ──
        # This agency's OWN monthly searches divided by its OWN full-time sworn
        # officers — how heavily each officer leans on ALPR. `sworn_self` is the
        # agency's own FBI headcount (from its own ori); None if unmatched.
        sworn_self = agency_sworn(reg, min_year=sworn_min_year)
        own_officers = sworn_self["officers"] if sworn_self else None
        searches_per_officer_30d = (
            round(searches_30d / own_officers, 1)
            if own_officers and isinstance(searches_30d, (int, float)) else None
        )

        # ── Outbound reach metrics ──
        # farthest: single farthest recipient — shows extreme reach.
        # average: mean distance across geocoded recipients — shows
        #   typical breadth; a high average signals widespread sharing
        #   even when the farthest point is just one outlier.
        # Skips recipients without geocoded coordinates.
        farthest = None
        outbound_avg_km = None
        if lat is not None and lng is not None:
            best_km = 0
            best_entry = None
            dists = []
            for target_id in outbound_ids:
                tr = reg_by_id.get(target_id, {})
                t_lat, t_lng = agency_coords(tr)
                if t_lat is None or t_lng is None:
                    continue
                d = dist_km(lat, lng, t_lat, t_lng)
                dists.append(d)
                if d > best_km:
                    best_km = d
                    best_entry = tr
            if best_entry:
                farthest = {
                    "name": agency_display_name(best_entry, id_to_slug.get(best_entry.get("agency_id"), "")),
                    "slug": id_to_slug.get(best_entry.get("agency_id"), ""),
                    "state": agency_state(best_entry),
                    "distance_km": round(best_km, 1),
                }
            if dists:
                outbound_avg_km = round(sum(dists) / len(dists), 1)

        # ── Flag classification of outbound recipients ──
        # Registry notes are HTML (contain anchor tags etc.); we pass them
        # through unescaped on the report side, so this is a data-flow
        # XSS surface. Source is the curated agency_registry.json (not
        # user input), but anyone editing the registry must avoid script
        # content — there's no sanitizer layer.
        # Pull per-agency sharing history so we can annotate flagged
        # recipients with "sharing started N days ago" (for recently-added
        # flagged targets) and surface a "previously shared with X,
        # removed DATE" list for flagged targets the agency has since
        # dropped. Build_history.py must have run first.
        (added_on_by_aid, removed_events, readds,
         removed_all_events) = _load_sharing_history(reg)
        today = date.today()

        flagged_recipients = []
        for target_id in outbound_ids:
            kind = is_flagged_entity(target_id, reg_by_id, state)
            if kind:
                tr = reg_by_id.get(target_id, {})
                entry_out = {
                    "agency_id": target_id,
                    "slug": id_to_slug.get(target_id, target_id),
                    "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                    "kind": kind,
                    "ag_lawsuit": has_tag(tr, "ag-lawsuit"),
                    "notes": tr.get("notes"),
                }
                # Flapping flagged recipient: dropped then re-added in-window.
                # Annotate so the report tags it (instead of "NEW") and the
                # flapping question can name it.
                rd = readds.get(target_id)
                if rd:
                    entry_out["removed_on"] = rd["removed_on"]
                    entry_out["readded_on"] = rd["readded_on"]
                    entry_out["sequence"] = rd["sequence"]
                added_on = added_on_by_aid.get(target_id)
                if added_on:
                    try:
                        days_since = (today - date.fromisoformat(added_on)).days
                        if days_since <= RECENT_ADD_WINDOW_DAYS:
                            entry_out["added_on"] = added_on
                            entry_out["days_since_added"] = days_since
                    except ValueError:
                        pass
                flagged_recipients.append(entry_out)

        # ── Federal-LE query exposure ──
        # Outbound recipients whose OWN published audit log contains
        # searches naming a federal LE agency (USMS / FBI / DEA / ATF /
        # DHS / Secret Service — see federal_le_queries.py). Distinct from
        # the "no_federal_sharing" check, which catches sharing TO a
        # federal entity directly. Here the recipient is a California
        # agency, but because it can reach this agency's plate data, those
        # federal-tagged searches put this agency's data within range of an
        # entity outside §1798.90.5(f)'s "public agency" definition.
        federal_query_recipients = []
        for target_id in outbound_ids:
            summary = federal_le_index.get(target_id)
            if not summary:
                continue
            tr = reg_by_id.get(target_id, {})
            federal_query_recipients.append({
                "agency_id": target_id,
                "slug": id_to_slug.get(target_id, target_id),
                "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                "total": summary["total"],
                "categories": summary["categories"],
                "samples": summary["samples"],
                "date_min": summary["date_min"],
                "date_max": summary["date_max"],
            })
        federal_query_recipients.sort(key=lambda r: (-r["total"], r["name"]))

        # Removed-flagged: targets that were in sharing at some point,
        # have since been removed, and would be flagged by current
        # registry classification. Dedupe by agency_id keeping the most
        # recent removal date. Reads the un-windowed raw-removal view: a
        # dropped flagged partner stays on the report indefinitely, unlike
        # the recent_* lists below, which age out after
        # RECENT_ADD_WINDOW_DAYS.
        current_outbound_set = set(outbound_ids)
        removed_flagged_by_aid = {}
        for ev in removed_all_events:
            aid_r = ev["agency_id"]
            if not aid_r or aid_r in current_outbound_set:
                continue
            kind = is_flagged_entity(aid_r, reg_by_id, state)
            if not kind:
                continue
            existing = removed_flagged_by_aid.get(aid_r)
            if existing is None or ev["date"] > existing["removed_on"]:
                tr = reg_by_id.get(aid_r, {})
                removed_flagged_by_aid[aid_r] = {
                    "agency_id": aid_r,
                    "slug": id_to_slug.get(aid_r, aid_r),
                    "name": agency_display_name(tr, id_to_slug.get(aid_r, aid_r)),
                    "kind": kind,
                    "ag_lawsuit": has_tag(tr, "ag-lawsuit"),
                    "removed_on": ev["date"],
                }
        removed_flagged_recipients = sorted(
            removed_flagged_by_aid.values(),
            key=lambda x: x["removed_on"],
            reverse=True,
        )

        # ── Recent outbound additions / removals (all kinds) ──
        # Mirrors removed_flagged_recipients but covers ALL recent
        # outbound changes — not just flagged ones. Drives the
        # "you recently added N partners; show us the approval
        # records" question, which can fire even when the additions
        # are not themselves flagged. The flagged ones are still
        # individually surfaced via flagged_recipients[i].added_on
        # — this list is the broader picture.
        recent_outbound_additions = []
        for target_id, added_on_date in added_on_by_aid.items():
            if target_id not in current_outbound_set:
                continue
            try:
                days_since = (today - date.fromisoformat(added_on_date)).days
            except ValueError:
                continue
            if days_since > RECENT_ADD_WINDOW_DAYS:
                continue
            tr = reg_by_id.get(target_id, {})
            kind = is_flagged_entity(target_id, reg_by_id, state)
            recent_outbound_additions.append({
                "agency_id": target_id,
                "slug": id_to_slug.get(target_id, target_id),
                "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                "kind": kind,
                "ag_lawsuit": has_tag(tr, "ag-lawsuit"),
                "added_on": added_on_date,
                "days_since_added": days_since,
            })
        recent_outbound_additions.sort(
            key=lambda x: x["added_on"], reverse=True
        )

        recent_outbound_removals = []
        seen_removed = set()
        for ev in removed_events:
            aid_r = ev["agency_id"]
            if not aid_r or aid_r in current_outbound_set or aid_r in seen_removed:
                continue
            try:
                days_since = (today - date.fromisoformat(ev["date"])).days
            except ValueError:
                continue
            if days_since > RECENT_ADD_WINDOW_DAYS:
                continue
            seen_removed.add(aid_r)
            tr = reg_by_id.get(aid_r, {})
            kind = is_flagged_entity(aid_r, reg_by_id, state)
            recent_outbound_removals.append({
                "agency_id": aid_r,
                "slug": id_to_slug.get(aid_r, aid_r),
                "name": agency_display_name(tr, id_to_slug.get(aid_r, aid_r)),
                "kind": kind,
                "ag_lawsuit": has_tag(tr, "ag-lawsuit"),
                "removed_on": ev["date"],
                "days_since_removed": days_since,
            })
        recent_outbound_removals.sort(
            key=lambda x: x["removed_on"], reverse=True
        )

        # ── Re-added / flapping partners ──
        # Partners dropped then re-added in-window: currently shared, but the
        # add/remove cycling is a sharper governance signal than a steady
        # partner — it implies a decision was reversed. Kept separate from
        # additions/removals (which net these out) so the report can ask
        # about the reversal specifically and show the full sequence.
        recent_outbound_readds = []
        for target_id, info in readds.items():
            # Same stale-history guard as the additions/removals lists
            # above: "re-added" asserts the partner is shared NOW, so a
            # history file lagging the current graph must not produce a
            # restored-partner claim (and a dangling "see Flagged
            # Recipients" reference) for a target the graph doesn't hold.
            if target_id not in current_outbound_set:
                continue
            tr = reg_by_id.get(target_id, {})
            kind = is_flagged_entity(target_id, reg_by_id, state)
            recent_outbound_readds.append({
                "agency_id": target_id,
                "slug": id_to_slug.get(target_id, target_id),
                "name": agency_display_name(tr, id_to_slug.get(target_id, target_id)),
                "kind": kind,
                "ag_lawsuit": has_tag(tr, "ag-lawsuit"),
                "removed_on": info["removed_on"],
                "readded_on": info["readded_on"],
                "sequence": info["sequence"],
            })
        recent_outbound_readds.sort(key=lambda x: x["readded_on"], reverse=True)

        # ── Audit-log derived fields ──
        # If the agency publishes a search audit (or we've imported one
        # via PRA), surface two derived signals:
        #   1. audit_vs_inbound: per-search networkCount vs the agency's
        #      own published inbound list size — searches touching more
        #      networks than the agency receives from imply use of
        #      Flock's statewide/nationwide lookup features.
        #   2. searches_30d_audit: a trailing 30-day count anchored to
        #      the latest searchDate in the union log. Lets agencies
        #      that publish the CSV but not a top-line "searches in the
        #      last 30 days" stat still get a number in the report.
        audit_vs_inbound = None
        searches_30d_audit = None
        audit_json = {}
        if crawled:
            audit_json = _load_audit_json(reg)
            if audit_json:
                if inbound_count:
                    audit_vs_inbound = _audit_vs_inbound(audit_json, inbound_count)
                searches_30d_audit = _audit_searches_30d(audit_json)

        # ── Searches per reported crime ──
        # For the latest full month of FBI Crime Data Explorer data,
        # ALPR searches that month / Part 1 crimes reported that month.
        # Numerator from the audit log (exact-month count) when available,
        # else the portal's rolling 30-day count; None if neither the ORI
        # nor the FBI data is present. See fbi_crime.searches_per_crime.
        searches_per_crime_block = searches_per_crime(
            reg.get("ori") or [],
            crime,
            audit_json.get("rows") or [],
            searches_30d,
            audit_30d=searches_30d_audit,
        )

        # ── Inferred inbound (for uncrawled agencies mostly) ──
        inbound_source_ids = set(inbound_ids) | inbound_inferred_by_id.get(aid, set())
        inbound_list = []
        for source_id in sorted(inbound_source_ids):
            if source_id == aid:
                continue
            sr = reg_by_id.get(source_id, {})
            s_slug = id_to_slug.get(source_id, source_id)
            inbound_list.append({
                "agency_id": source_id,
                "slug": s_slug,
                "name": agency_display_name(sr, s_slug),
                "inferred": source_id not in inbound_ids,
            })

        # Outbound list (for display). Combines direct (agency's own
        # portal) with inferred (agencies that name this one in their
        # inbound list). For crawled agencies the direct list is the
        # canonical source; inferred edges are rare. For uncrawled
        # agencies, direct is empty and inferred is the only signal.
        direct_out_ids = set(outbound_ids)
        inferred_out_ids = outbound_inferred_by_id.get(aid, set()) - direct_out_ids - {aid}
        outbound_list = []
        def _outbound_entry(target_id, is_inferred):
            tr = reg_by_id.get(target_id, {})
            t_slug = id_to_slug.get(target_id, target_id)
            # Lat/lng needed for the mini regional map. Not every
            # recipient is geocoded (e.g. HOAs, shopping centers);
            # missing coords simply omit the recipient from the map.
            t_lat, t_lng = agency_coords(tr)
            return {
                "agency_id": target_id,
                "slug": t_slug,
                "name": agency_display_name(tr, t_slug),
                "kind": is_flagged_entity(target_id, reg_by_id, state),
                "inferred": is_inferred,
                "lat": t_lat,
                "lng": t_lng,
                "state": agency_state(tr),
            }
        for target_id in outbound_ids:
            outbound_list.append(_outbound_entry(target_id, False))
        for target_id in sorted(inferred_out_ids):
            outbound_list.append(_outbound_entry(target_id, True))

        # ── Sharing reciprocity buckets ──
        #
        # Classify every agency with any known sharing edge to/from A
        # into mutually-exclusive buckets:
        #   reciprocal:       A → B  AND  B → A
        #   one_way_in:       B → A only — they share to us, we don't share back
        #   one_way_out:      A → B only AND B published an outbound list
        #                     confirming A is absent
        #   unverifiable_out: A → B  AND  B has not published outbound — we
        #                     can't tell whether they reciprocate
        #   unverifiable_in:  B → A only AND we haven't published outbound —
        #                     we can't claim "we don't share back"
        #
        # The visualization shows three primary buckets (reciprocal /
        # one-way inbound / one-way outbound) with the unverifiable
        # tallies surfaced as caveats so empty-vs-unpublished isn't
        # confused with a confirmed answer.
        subject_outbound_published = (
            bool(gdata.get("sharing_outbound_published")) if crawled else False
        )
        a_out_set = set(outbound_ids)
        inferred_in_ids = inbound_inferred_by_id.get(aid, set())
        recip_partners = (a_out_set | inferred_in_ids) - {aid}
        recip_buckets = {
            "reciprocal": [],
            "one_way_in": [],
            "one_way_out": [],
            "unverifiable_out": [],
            "unverifiable_in": [],
        }
        for bid in recip_partners:
            b_pub = outbound_pub_by_id.get(bid)
            b_out = outbound_set_by_id.get(bid, set())
            a_in_b = aid in b_out
            b_in_a = bid in a_out_set
            if a_in_b and b_in_a:
                recip_buckets["reciprocal"].append(bid)
            elif a_in_b and not b_in_a:
                if subject_outbound_published:
                    recip_buckets["one_way_in"].append(bid)
                else:
                    recip_buckets["unverifiable_in"].append(bid)
            elif b_in_a and not a_in_b:
                if b_pub:
                    recip_buckets["one_way_out"].append(bid)
                else:
                    recip_buckets["unverifiable_out"].append(bid)

        def _recip_example(bid):
            br = reg_by_id.get(bid, {})
            bslug = id_to_slug.get(bid, bid)
            return {
                "agency_id": bid,
                "slug": bslug,
                "name": agency_display_name(br, bslug),
                "kind": is_flagged_entity(bid, reg_by_id, state),
                "state": agency_state(br),
                "crawled": bool(graph_agencies.get(bid, {}).get("crawled")),
            }

        # Sort each bucket's example list alphabetically by name so the
        # rendered output is stable across runs.
        RECIP_EXAMPLE_LIMIT = 25
        reciprocity = {
            "subject_outbound_published": subject_outbound_published,
            "counts": {k: len(v) for k, v in recip_buckets.items()},
            "examples": {},
        }
        for k, bids in recip_buckets.items():
            entries = [_recip_example(b) for b in bids]
            entries.sort(key=lambda e: (e["name"] or "").lower())
            reciprocity["examples"][k] = entries[:RECIP_EXAMPLE_LIMIT]

        # ── Regional context: crawled CA agencies within REGIONAL_RADIUS_KM ──
        regional = []
        if lat is not None and lng is not None:
            for a in ca_crawled:
                if a["agency_id"] == aid:
                    continue
                a_lat, a_lng = agency_coords(a["reg"])
                if a_lat is None or a_lng is None:
                    continue
                d = dist_km(lat, lng, a_lat, a_lng)
                if d > REGIONAL_RADIUS_KM:
                    continue
                a_cameras = a["graph"].get("camera_count") or 0
                a_vehicles = a["portal"].get("vehicles_detected_30d")
                a_searches = a["portal"].get("searches_30d")
                a_outbound = a["graph"].get("sharing_outbound_count", 0)
                a_flagged = sum(
                    1 for tid in a["graph"].get("sharing_outbound_ids", [])
                    if is_flagged_entity(tid, reg_by_id)
                )
                a_pop = _pop(a)
                regional.append({
                    "slug": a["slug"],
                    "name": agency_display_name(a["reg"], a["slug"]),
                    "type": a["type"],
                    "distance_km": round(d, 1),
                    "population": a_pop,
                    "cameras": a_cameras,
                    "vehicles_30d": a_vehicles,
                    "searches_30d": a_searches,
                    "outbound": a_outbound,
                    "flagged": a_flagged,
                    "cameras_per_1000": round(1000.0 * a_cameras / a_pop, 2) if a_pop else None,
                    "vehicles_per_1000": round(1000.0 * a_vehicles / a_pop, 0) if (a_pop and a_vehicles is not None) else None,
                    "searches_per_1000": round(1000.0 * a_searches / a_pop, 2) if (a_pop and a_searches is not None) else None,
                })
            regional.sort(key=lambda r: r["distance_km"])

        reports[slug] = {
            "slug": slug,
            "agency_id": aid,
            "name": agency_display_name(reg, slug),
            "active_slug": agency_active_slug(reg),
            "state": state,
            "agency_type": atype,
            "agency_role": reg.get("agency_role"),
            "tags": reg.get("tags") or [],
            "notes": reg.get("notes"),
            # Agency-specific documented discrepancies or
            # misrepresentations we've found in public records
            # (e.g., portal says X but internal dashboard says Y).
            # Renders as a warning callout on the report header.
            "data_concerns": reg.get("data_concerns") or [],
            "ag_lawsuit": has_tag(reg, "ag-lawsuit"),
            "geo": reg.get("geo") or {},
            "crawled": crawled,
            "crawled_date": crawl_status(reg, DATA_DIR)[1],
            # Public transparency pages across vendors: Flock (when
            # crawled), Axon ALPR, Skydio drone flights.
            "transparency_pages": _transparency_pages(reg, crawled, vendor_pages),
            # Searches per reported Part 1 crime, latest full FBI month.
            # None when the agency has no ORI / no FBI data. See
            # fbi_crime.searches_per_crime for the block shape.
            "searches_per_crime": searches_per_crime_block,
            "population": population,
            "household_vehicles": household_vehicles,
            "land_sqmi": land_sqmi,
            "cameras_per_sqmi": cameras_per_sqmi,
            "percentile_density": percentile_density,
            "median_density": median_density,
            "peer_sample_density": peer_sample_density,
            "percentile_density_local": percentile_density_local,
            "median_density_local": median_density_local,
            "peer_sample_density_local": peer_sample_density_local,
            "downstream_total": downstream_total,
            "percentile_downstream": percentile_downstream,
            "median_downstream": median_downstream,
            "peer_sample_downstream": peer_sample_downstream,
            "percentile_downstream_local": percentile_downstream_local,
            "median_downstream_local": median_downstream_local,
            "peer_sample_downstream_local": peer_sample_downstream_local,
            # Reach (outbound distance) peer comparisons. Keyed by
            # "avg" (mean distance across geocoded recipients) and
            # "far" (single farthest recipient). Both state + local.
            "reach_percentiles": reach_percentiles,
            "reach_medians": reach_medians,
            "reach_peer_samples": reach_peer_samples,
            "reach_percentiles_local": reach_percentiles_local,
            "reach_medians_local": reach_medians_local,
            "reach_peer_samples_local": reach_peer_samples_local,
            "stats": {
                "cameras": cameras,
                "retention_days": retention,
                "vehicles_30d": vehicles_30d,
                "hotlist_hits_30d": hotlist_hits,
                "hotlists_alerted_on": hotlists_alerted_on,
                "searches_30d": searches_30d,
                # Derived count from the audit-log CSV when the agency
                # publishes one but doesn't surface a top-line stat.
                # {count, window_start, window_end} or None.
                "searches_30d_audit": searches_30d_audit,
                "outbound_count": outbound_count,
                "inbound_count": inbound_count,
            },
            "per_1000": _per_1000({
                "cameras": cameras,
                "vehicles_30d": vehicles_30d,
                "hotlist_hits_30d": hotlist_hits,
                "searches_30d": searches_30d,
            }, population),
            # Per-1,000-household-vehicles rates. Denominator is
            # ACS B25046 "aggregate household vehicles available."
            # More defensible than per-capita for plate-detection
            # rates — residents don't get scanned, their vehicles do.
            "per_1000_vehicles": _per_1000({
                "cameras": cameras,
                "vehicles_30d": vehicles_30d,
                "hotlist_hits_30d": hotlist_hits,
                "searches_30d": searches_30d,
            }, household_vehicles),
            "percentiles": percentiles,
            "medians": medians,
            "peer_sample": peer_sample,
            "percentiles_per_1000": percentiles_per_1000,
            "medians_per_1000": medians_per_1000,
            "peer_sample_per_1000": peer_sample_per_1000,
            "farthest_outbound": farthest,
            "outbound_avg_km": outbound_avg_km,
            "downstream_searches": downstream_searches,
            "sworn_access": sworn_access,
            "sworn_self": sworn_self,
            "searches_per_officer_30d": searches_per_officer_30d,
            "percentiles_local": percentiles_local,
            "medians_local": medians_local,
            "peer_sample_local": peer_sample_local,
            "percentiles_per_1000_local": percentiles_per_1000_local,
            "medians_per_1000_local": medians_per_1000_local,
            "peer_sample_per_1000_local": peer_sample_per_1000_local,
            "checklist_sb34": checklist_sb34,
            "checklist_transparency": checklist_transparency,
            "flagged_recipients": flagged_recipients,
            "federal_query_recipients": federal_query_recipients,
            "removed_flagged_recipients": removed_flagged_recipients,
            "outbound": outbound_list,
            "inbound": inbound_list,
            "reciprocity": reciprocity,
            "regional": regional,
            "audit_vs_inbound": audit_vs_inbound,
            "recent_outbound_additions": recent_outbound_additions,
            "recent_outbound_removals": recent_outbound_removals,
            "recent_outbound_readds": recent_outbound_readds,
            "portal_language_notes": portal_language_notes,
        }

    # ── Metadata ──
    # ── Sparkline distributions ──
    # One histogram per (metric, agency_type) for the statewide peer
    # distribution. Per-agency local histograms are computed
    # per-report (see peer_sample_local above) — they depend on
    # which peers are within 25 miles of each agency.
    sparkline_state = {}  # metric -> { type: {bins, min, max} }
    # Raw metrics (what the agency reports).
    for metric in ["cameras", "vehicles_30d", "hotlist_hits_30d", "searches_30d", "outbound", "retention_days"]:
        sparkline_state[metric] = {}
        for t, series in series_by_type[metric].items():
            if len(series) >= MIN_PEER_SAMPLE:
                sparkline_state[metric][t] = histogram(sorted(series))
        if series_all[metric]:
            sparkline_state[metric]["all"] = histogram(sorted(series_all[metric]))
    # Per-1,000-residents rates. Keyed with a `_per_1000` suffix so
    # the UI can pick the right distribution for the per-capita cell.
    for metric, rate_by_type in rate_series_by_type.items():
        key = metric + "_per_1000"
        sparkline_state[key] = {}
        for t, series in rate_by_type.items():
            if len(series) >= MIN_PEER_SAMPLE:
                sparkline_state[key][t] = histogram(sorted(series))
        if rate_series_all[metric]:
            sparkline_state[key]["all"] = histogram(sorted(rate_series_all[metric]))
    sparkline_state["cameras_per_sqmi"] = {}
    for t, series in density_series_by_type.items():
        if len(series) >= MIN_PEER_SAMPLE:
            sparkline_state["cameras_per_sqmi"][t] = histogram(sorted(series))
    if density_series_all:
        sparkline_state["cameras_per_sqmi"]["all"] = histogram(sorted(density_series_all))
    sparkline_state["downstream"] = {}
    for t, series in downstream_series_by_type.items():
        if len(series) >= MIN_PEER_SAMPLE:
            sparkline_state["downstream"][t] = histogram(sorted(series))
    if downstream_series_all:
        sparkline_state["downstream"]["all"] = histogram(sorted(downstream_series_all))

    metadata = {
        "ca_crawled_total": len(ca_crawled),
        "ca_all_total": len(ca_all),
        "population_source": population_meta(),
        "type_totals": dict(type_totals),
        "sparkline_state": sparkline_state,
        "checklist_sb34": [
            {
                "id": item["id"],
                "label_pass": item.get("label_pass"),
                "label_fail": item.get("label_fail"),
                "label_unknown": item.get("label_unknown"),
                "detail": item.get("detail"),
            }
            for item in SB34_CHECKLIST
        ],
        "checklist_transparency": [
            {
                "id": item["id"],
                "label_pass": item.get("label_pass"),
                "label_fail": item.get("label_fail"),
            }
            for item in TRANSPARENCY_CHECKLIST
        ],
        "regional_radius_km": REGIONAL_RADIUS_KM,
        "min_peer_sample": MIN_PEER_SAMPLE,
    }

    out = {
        "metadata": metadata,
        "reports": reports,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out) + "\n")
    print(f"Wrote {OUT_PATH}: {len(reports)} agencies")


if __name__ == "__main__":
    main()
