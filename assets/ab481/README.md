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

Copies of the documents themselves are kept outside the repo. The sha256 values let
anyone confirm a fresh download matches what was read.
