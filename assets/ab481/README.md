# AB 481 (military equipment) compliance data

California AB 481 (Stats. 2021, ch. 406; Gov. Code §§ 7070–7075) requires every police
department, sheriff, DA's office and probation department to get its governing body's
approval, by ordinance, for a military equipment use policy before acquiring or using
listed equipment (drones are first on the list, § 7070(c)(1)). It also requires posting
the policy 30 days before any hearing, an annual report, a community meeting, and an
annual renewal vote.

This folder holds the source library and, in later steps, per-agency compliance records.
The first county is San Mateo; the layout is statewide so other counties can be added.

## Files

- `library.json`: index of sources on the law itself: statute, bills and committee
  analyses, Attorney General guidance, court filings, grand jury reports, local
  ordinances and audits, advocacy letters and reports, datasets and news. Each entry
  has a URL, date, scope (statewide or a county), and for documents we hold a copy of,
  the sha256 of the bytes fetched. `basis: document` means the document itself was
  read; `basis: secondary` means only a web page or search result was seen.
- `law/gov_7070-7075_2026-12-17.txt`: plain-text copy of the current statute, from
  leginfo. Reference only; cite leginfo.
- `rubric.json`: the statute broken into discrete elements to check each agency
  against. It covers approval before acquisition or use, policy contents, the annual report,
  renewal, and a separate set of flags (risk signs that are not violations by themselves)
  and optional items (allowed but not required, such as a contract city's own policy).
  Each element lists the facts a result should store (`records`): the instrument used,
  dates, days late, counts from each source. The page reduces them for display (for
  example ordinance = green, resolution = yellow), so the display can change without
  re-checking anything.
  Each element gives its statute cite, who owes it, what it is checked per (agency,
  approval, equipment model, report, flight), the records that settle it, and the test.
  Outcomes keep "not looked yet" (`not_assessed`) apart from "looked, found nothing"
  (`not_found`) and from "the record shows it wasn't done" (`not_met`). Readings of
  unsettled points (resolution vs ordinance, mutual aid, the 180-day clock, what counts
  as a type, how posting dates are proven) are listed under `decisions` with their sources
  in `library.json`, and each element names the decisions it depends on.

- `record_sources.json`: where records can be found for many agencies at once. No such
  place exists for policies, approvals or annual reports: local agencies file them nowhere,
  and no state or county body compiles them, so each agency's own governing-body records
  are the source. What can be pulled in bulk is listed with what it holds, its grain,
  coverage, freshness and access, the rubric elements it can support, and a verdict:
  `source` (citable for those facts), `lead` (points to records), `comparison` (third-party
  compilation, never fills a record), `universe` (which agencies exist), or `request_only`
  (held centrally but released only on request). The FAA's Part 91 waiver list, DLA's 1033
  property data, the Skydio flight-log services and the meeting platforms' public APIs
  (PrimeGov, Legistar) carry the most weight. Places checked that held nothing are listed
  too.

- `drone_vendors.json`: drone makers' and logging platforms' public flight dashboards
  (Skydio, Flock Aerodome, Motorola CAPE, BRINC, Axon Air/DroneSense, AirData), agencies'
  own ArcGIS layers, and other compilations, with each one's API, whether it can be read
  without an account, how its agencies can be listed, and what it says about the aircraft.
  Only Skydio publishes a list of its agencies, and only BRINC's public data identifies the
  aircraft, so model numbers (what AB 481 approves) come from agency records: AB 481
  inventories, agency-published flight exports that name each aircraft, purchases and
  records requests. DJI and Autel fleets appear in no vendor dashboard.

The FAA's list of Part 91 drone waivers is archived one file per waiver under
`assets/faa.gov/part91_waivers/` by `scripts/faa_waivers.py`, which works around the
list's unstable paging and links each holder to an agency in the registry.

Copies of the documents themselves are kept outside the repo. The sha256 values let
anyone confirm a fresh download matches what was read.
