# AB 481 (military equipment) compliance data

California AB 481 (Stats. 2021, ch. 406; Gov. Code §§ 7070–7075) requires every police
department, sheriff, DA's office and probation department to get its governing body's
approval, by ordinance, for a military equipment use policy before acquiring or using
listed equipment (drones are first on the list, § 7070(c)(1)). It also requires posting
the policy 30 days before any hearing, an annual report, a community meeting, and an
annual renewal vote.

This folder holds the source library, the rubric, and per-agency compliance records.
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
  `label` and `explain` are what the page shows: a question and one sentence, in words that
  make sense to someone who has never heard of the law. `{body}` in `explain` becomes the
  agency's governing body ("City Council"). `statute` is the law's own words for the rule,
  shown with it; a test checks them against the copy in `law/`, with … for anything cut.
  Outcomes keep "not looked yet" (`not_assessed`) apart from "looked, found nothing"
  (`not_found`), from "the record shows it wasn't done" (`not_met`) and from "it wasn't due
  yet" (`not_due`). Readings of
  unsettled points (resolution vs ordinance, mutual aid, the 180-day clock, what counts
  as a type, how posting dates are proven) are listed under `decisions` with their sources
  in `library.json`, and each element names the decisions it depends on.
- `negatives.json`: the search protocol behind "looked, found nothing". For each kind of
  record it gives the places that must answer, the search terms and the period to cover,
  plus when a complete meeting record or a records-request answer raises a search's
  grade. See "Proving a negative" below.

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

- `waiver_terms.json`: what FAA drone waivers allow and require, in plain words, with the
  provision of each waiver that says so. Waivers that look alike differ (San Mateo's 2026
  waiver lets one pilot fly four drones; its 2025 waiver doesn't), so a waiver is added only
  after it has been read, and a term found in only some of an agency's waivers says which.

- `policy_text/<key>/<version>.txt`: the words of a policy, so a posted one can be set beside the
  approved one. See "Comparing a posted policy with the approved one".

The FAA's list of Part 91 drone waivers is archived one file per waiver under
`assets/faa.gov/part91_waivers/` by `scripts/faa_waivers.py`, which works around the
list's unstable paging and links each holder to an agency in the registry.

Copies of the documents themselves are kept outside the repo. The sha256 values let
anyone confirm a fresh download matches what was read. The exception is `held/<key>/`: a document
sent to a person and posted nowhere, such as a returned email, has no URL to link. Its copy goes
there with personal details taken out before it was printed, `dataset` in its document file gives the
path, and the document's `notes` say what was left out. Only add one the recipient agreed to publish.

## Per-agency records

Each agency gets a folder with one small file per published document, and each equipment
model gets one file. A document is anything that can be dated and pointed to: a meeting, a
policy, an ordinance, a staff report, a vendor quote or contract, an annual report, a web
page on the day it was saved, a dashboard on the day it was read, a records-request answer,
an FAA waiver, or a search we ran ourselves. The file says what that document says, so every
claim leads to one file and that file to the original.

```
agencies/<county>/<key>/agency.json                    who the agency is (schema/info.schema.json)
agencies/<county>/<key>/documents/<date>-<name>.json   one document and what it says (schema/document.schema.json)
agencies/<county>/<key>/findings/<subject>.json        what a person puts over or adds to a calculated finding (schema/findings.schema.json)
equipment/<id>.json                                    one manufacturer model (schema/equipment.schema.json)
```

`<county>` is the county name in lowercase with hyphens (`san-mateo`). `<key>` is the
agency's folder name and must be unique statewide, because other records point to it:
`<place>-pd` for a city police department, `<county>-county-so` for a sheriff,
`<county>-county-da` and `<county>-county-probation`, and the bare place name for a
contract city (`half-moon-bay`). Inside `agency.json`, `agency_id` links the record to
`assets/agency_registry.json`. It is null only for an agency the registry doesn't
have yet, with `registry_note` saying so. `checked` is the day someone last looked for new
documents.

### Document files

`<date>` is the date on the document, or the day it was read for a page or dashboard that
has none. The file name without `.json` is the document's id, and every cite uses it:
`{"source": "2023-01-26-quote-q438788", "page": 109}`.

A file holds one of three things:

- `document`: a document's title, kind, date, URL, the sha256 of our copy, and the meeting
  and agenda item it was part of, if any. For a meeting video, `url` is the captions file, which
  the quotes are checked against, `found_at` is the player, and a cite's `page` is a time (`2:15:02`).
  Captions have mistakes, so say in the notes that the words come from them.
- `meeting`: a meeting and its agenda items, with its own agenda, minutes and video under
  `documents`. Staff reports and attachments are files of their own that name the meeting.
- `search`: a look for a record, including one that found nothing.

`readings` is what a person read in the document that takes judgment, such as whether a paragraph counts as a
summary of use. See "Findings" below.

`says` is what the document says, sorted into the record's sections. Several documents can
speak to one thing by using the same id. For a contract, the quote lists the drones, the
staff report names the vendor, and the minutes give the vote and the amount. `cites` gives
the page and the exact words.

```json
{
  "schema": "ab481-document/1",
  "document": {"id": "2022-06-01-invoice-77", "kind": "purchase_record", "title": "Invoice INV-77 for two Hawk II kits",
               "date": "2022-06-01", "url": "https://example.primegov.com/item/1003"},
  "says": {
    "equipment_events": [
      {"id": "purchase-2022", "kind": "purchase", "date": "2022-06-01", "vendor": "Acme Aerial", "amount": 9800,
       "equipment": [{"as_written": "Hawk II kit", "type": "acme-hawk-2", "quantity": 2}], "cites": [{"page": 1}]}
    ]
  }
}
```

**To add a document, add its file.** Nothing else needs editing. A quote found years later
goes in at its own date, and the models, findings, counts, dates and lists of sources on the
page follow on the next build. `tests/test_ab481_findings.py` does exactly that and checks each one.

- Record only what the document itself says. Its contradiction with another document is what
  the page is for.
- When two documents give different values for the same field of the same thing, one wins. A record of the
  thing (a contract, a price quote, a flight log, or for a vote the minutes or the ordinance) beats what the agency
  says about it elsewhere. Between two alike, the later document wins. The order they were added in makes no
  difference. The checker prints each one it passed over, so look: it may be a typing mistake. Two days for one
  event may both be right, such as 2/14/2025 and "about 2025". Then the closer one is kept, whichever document has it.
- **Paperwork or the agency's word.** Each purchase, drone count and set of flights has a `basis`: `record` if a document made by the
  thing itself says so, `claim` if only the agency does. It is worked out from the kinds of the documents
  (`RECORD_KINDS` in `scripts/ab481_findings.py`), and the page tags figures "paperwork" or "agency says". A yearly
  report, a policy and a staff report are all the agency's word. Type `basis` only when a document has a
  copy of the record inside, such as a staff report with the vendor's quote attached. A contract is a record of what was
  ordered, not of what came.
- A later document can fill in what an earlier one left out, down to a single line's
  quantity. The record keeps which document gave each field (`said_by`).
- To fix a mistake, edit the file it's in. Git keeps the old version.

`uv run python scripts/ab481_store.py --show <key>` prints the whole record as assembled,
findings included.

### What a record holds

The files store facts and where they came from, not verdicts. Instead of "has a
policy: true", the record has the policy document and a `policy_versions`
entry that cites it. Instead of "the policy lists the drones: true", the policy entry
lists each equipment line as written, and the drones we know about come from every
other document that names a model. The findings compare the two.

- `sources`: every document, page, dataset or records-request response a fact rests
  on, with its URL, the page it was found through, its Wayback capture and the sha256
  of our copy. Records obtained by request carry the request number and whether the
  answer was records, no records or a withholding.
- `meetings`: hearings, committee meetings and community meetings, with agenda items,
  whether an item was on consent, and their agendas, minutes and videos. `action` says
  what became of an item that didn't pass (pulled, postponed, tabled, voted down).
- `policy_versions`, `approval_events`, `renewal_events`, `annual_reports`: one entry
  per policy version, approval, renewal vote and yearly report. These are the rubric's
  grains, so a result can point at exactly one of them. A policy version's `stage` is
  `proposed`, `adopted` (the text attached to an approval) or `posted` (text the agency
  published as its policy, with different wording). A posted version says what it changes
  in `differs`, one line for each change (`about`, `text`), and `text` says where its words are, so
  they can be compared with the approved ones. Whether anyone voted on it is worked out from the approvals, so it adds to
  the approved list only once an approval names it. A policy that gives one count for several
  models puts it in `equipment_total` and leaves the lines without a quantity. A version that
  replaces one approved before, and has an equipment list, names it in `supersedes`: the approved
  list then starts over, and models it leaves out show as dropped. Without `supersedes`, its
  lines are added to the list.
  A vote to buy that adopted no policy is an approval of `kind` `purchase`, with its drones in
  `equipment_approved`, but only if the item told the body that this law covers the purchase. It
  doesn't add to the approved list. Record the purchase itself in `equipment_events` as well.
- An annual report's `year` is the calendar year most of its period falls in. Add `period` when
  the report gives its own dates and `titled` when its title uses another year: San Mateo
  County's report "2023" covers 5/1/2022 to 4/30/2023, so its `year` is 2022. A line for drones
  the agency only wants has a `quantity_sought` and no `quantity`. It counts as wanted, not held.
  If the agency says it gave the report to its governing body before the meeting, put that day in
  `sent`: every date that counts from the report then starts there. When the agency says only that the report was public
  "at least 30 days" before the meeting, that is `public_before`. It is shown as the agency's word. It is enough
  to say that the report was public by the meeting, unless a saved copy of the page from after the meeting doesn't
  have it. No date is counted from it.
- `costs`, on a policy version or an annual report: each figure it gives. `for` is what it pays for
  (`start` or `buy` for the purchase, `upkeep`, `training`, `staff`, `total`, or `plan` for something not
  bought yet). `amount` is a number, or `[low, high]`. When there is no figure, `given` says so: `none` (it says
  there is no cost), `tbd`, or `unpriced` (it names the cost and gives no number). `types` or `about` says which drones,
  `covers` what the figure includes. A figure for all the drones together has no `types`. An empty list means
  the document was read and gives no costs. Leave the field out if nobody has read it for costs, and nothing is scored.
- `funds`, on an annual report: where it says next year's money comes from. Empty means it doesn't say.
- `bought`, on an annual report: how many drones it says were bought in the time it covers, 0 included.
- `seeking`, on an annual report: what it says about getting more drones when that isn't on an equipment line. `n` is
  how many (0 for none), with the `type` if it names the model. `given` says that it was `vague`, `na`, or listed only
  drones the agency already has (`bought`), which counts as not saying. Drones on order get their number and model.
  Empty means it doesn't say. `owner` names somebody else whose plan it is: that is shown, and isn't judged. What the
  staff report with it says goes in that paper's own file, and the two aren't added up.
- `determination`, on a renewal event: what the vote decided about each type. Also `asks`, what the staff report
  asked for, and `vote_records`, each record's count when they disagree.
- `promises`, on an approval event: what the ordinance itself says the body will do each year, and in which section.
- `payments`, on an equipment event: what a contract costs each year (`first`, `each_year`, `years`), and
  in `also` what else that price pays for.
- `equipment_counts`: how many the agency said it had or planned at a date, from records
  other than its annual reports, with whether the count covers everything. A plan can have no number.
  Any paper for more drones that is filed under an item of the governing body (the document's `meeting` and `item`)
  shows that the agency wanted them, whatever became of the item. So does a vote to buy, and a policy that says how many
  more it wants, if it went to the body. When only the minutes show what an item was for, give the plan, grant or price
  quote its own `meeting` and `item`. Leave out drones wanted more than a year later until that year.
- `equipment_units`: single pieces of equipment, with room for serial numbers, FAA
  registrations and call signs as they turn up.
- `equipment_events`: quotes, grants, donations, purchases, trials, deliveries,
  1033 transfers, surplus sales. Every step to get equipment has `equipment`, a price quote or
  a grant as much as an order, gift, lease, loan or trial. An empty list means that it brings no
  drones, as with a service contract or a lease renewed for drones the agency has. One line with
  `type` null and no quantity means that the record doesn't say. Docks with no model get
  `could_be` with a dock, or they count as drones. An order that depended on an agenda item that
  didn't pass is a plan, for `equipment_counts`. When we don't have the day, `date_basis` says how
  to read the date: `by` is the latest it could be, with the earliest in `not_before` if a record
  shows it, `about` is roughly then, and `scheduled` was still to come. **One id for each purchase**, from its price quote to its delivery: the quote that led to an order goes in the
  order's `quoted`, with the day it was issued, so every agency's purchases are counted the same way. A quote nothing came of is an
  event of its own. A delivery isn't judged again when its order is on file. An order that was called off has `canceled: true`: it still counts as an
  order placed, but later reports aren't expected to list what never came. A dock sold
  together with its drone is two lines, one for the dock and one for the drone. When two
  documents list one order, each line goes with a line of the other for the same model and
  owner. If one of them has more lines for it, the totals are compared.
- `deployments`: uses summarized per source (a flight-log dataset, a CAD export,
  another agency's report of a use here). Single flights stay in the dataset. When another
  agency flew its own drones here, name it in `by_agency` (its folder key) or, if it has no
  folder yet, in `by` (its name).
- `concerns`: complaints or concerns sent to the agency, each with a dated receipt.
  Only ones whose sender agreed to publish them go here.
- `searches`: each time we looked for a record: its kind, where, which terms, over
  what period, and what came back, including the searches that found nothing. A
  meeting place records how complete its meeting list was, and a records-request
  place points to the answer.
- `comparison`: values from third-party compilations (AFSC, EFF's Atlas,
  DRONERESPONDERS). Shown next to our records and used to find leads. They never set
  a fact or a result.
- `results`: rubric outcomes, one per element and subject: the typed findings and the
  calculated ones together.

Every equipment line keeps the record's own words (`as_written`) and our match to
the catalog (`type`). `type` stays null until the model is known, for example when a
record says only "drones". Under AB 481 a type is a model number (§ 7070(f)), so the
catalog is keyed by model.

A line has an `owner` when the record says the equipment belongs to someone else, such as a
regional SWAT team whose drones could be used here. Write it as the page should say it. Approving
another agency's drone lets that agency's drone be used. It doesn't let this agency buy one, so
a purchase, a plan or a flight counts as approved only if the list has the model as its own.
The same holds between two outside agencies: a list with one city's Skydio X10s doesn't cover
another city's.

When a record gives one number for several of an owner's models ("7 owned by Daly City PD",
then three models), put that number in `quantity_together` on each of those lines and leave
`quantity` out. The page counts it once. For one number that covers a whole policy, use
`equipment_total` instead. When the record says how many of one model are in its total ("15",
"added 4 Skydio X10 drones"), give that line its number, put what is left on the unnamed line,
and say in its notes that it is what is left.

### Findings

A finding names a rubric element, the subject it is about, an outcome, and what it rests on.
The subject depends on the element's grain: none for grain `agency`, a catalog model for
`equipment_type`, or the id of a policy version, approval, renewal, report, equipment event
or deployment. Elements marked `per_type` add a model to the subject.

**Most findings are calculated, never stored.** `scripts/ab481_findings.py` works them out from
the documents on every run. Each line of each document that names equipment the agency had,
used or sought is a sighting. The approved lists say what is allowed. Comparing the two gives:

- which models are in an approved policy, and which policy items a missing model lacks;
- whether each purchase came after its models were approved, and its price quote too, and the same for a request, gift or trial;
- flights by a model nobody had approved;
- whether each approval was by ordinance, and whether the agency has since posted a
  version of the policy that no approval names (a flag, decision `posted_policy_edits`);
- whether the first report came within a year of the approval, and whether each calendar year after had one
  (decision `annual_timing`);
- whether each report covers every model on the approved list (decision `report_each_approved_model`);
- whether each calendar year had a vote to renew, or only a vote to approve the report, and whether that vote
  decided if each model met the standards (from `determination`);
- whether a year has no report or no vote at all, from the search that looked for one. The finding goes away once
  one is on file;
- whether a policy or a report says how many more drones the agency wants, beside what it ordered in the year
  after (`policy_quantity_sought`, `report_quantity_sought`);
- whether each line of an annual report names one model and a number, and whether the report
  leaves out equipment other records name;
- whether a report's drone counts agree with the approved list, the report before it, what was bought
  in between, and what other agencies' own reports say about the drones they lend (`report_count_mismatch`);
- whether a policy gives a purchase price and a yearly cost for each model, and whether a report gives
  the year's costs, staff time and funding source (`policy_fiscal_impact`, `report_costs`).

A report that leaves out a model the agency held that year is `partial`. A model bought the
year before but missing from the report is only noted, since a contract doesn't prove delivery.
So is a model first named after the latest report, which the next report should count.

Some models are named only in an annual report the governing body then renewed on. That vote may
have approved them or may not (proposed decision `renewal_on_report`), so they come out
`partial`, and the page shows them as unsettled. A model named only in a report with no renewal
vote is not approved. If the records only say the agency wants a model, the answer is `only_planned` (decision `only_planned`):
the page says that it isn't on the approved list, leaves it out of the count, and doesn't score the policy on it.
A model the body voted to buy, in an item that said this law covers it, comes out `partial` too when no
approved policy lists it (proposed decision `purchase_vote`).

"Not approved" says something is missing, so it takes a full search of the governing body's
records up to that date (see "Proving a negative"). Without one the finding is `indeterminate`.
A line that could be either of two models is evidence of neither. Records from before 2022,
when the law took effect, are left out.

**Store facts, not sentences.** A finding holds numbers, dates, model ids, quotes and words from a set list. The
table the page shows is written from them on every build, so a new document changes the numbers and the table
follows, and one edit rewords every agency. Nothing in the store has a sentence of its own (`notes` on a finding is an error).

- For a finding worked out from the documents, `TABLES` in `scripts/ab481_wording.py` has a function per rubric element. It
  returns one row for each part the law asks for, and a short name for each gap.
- For one a person reads, `wording.json` has the facts each element takes, the values each can have, and how each value
  reads, whether it is right, and what the gap is called. To record something new, add a value there, not a sentence in a finding.
- **Show the document's own words.** Evidence with a `line` (the fact it is for) is shown in that line of the table, quote and
  link: `{"page": 1, "line": "A", "quote": "..."}`. Quote the sentence, not a few words of it.
- **An oddity is still a fact.** When no value fits, the fact's value is the text: `{"text": "six. The contract doesn't say which models.",
  "right": "unclear"}`. `right` is `true`, `false` or `"unclear"`, and `gap` names what is missing. A line that is about nothing on the list goes in
  `also`. Text can't follow a new document, so `MOST_TYPED` in `tests/test_ab481_findings.py` counts these.
- **What a line names is a link.** A policy, vote, report, contract or saved web page in a line opens its document. In
  `ab481_wording.py`, `link(kind, day, words)` marks the words with what they name, and `finder()` in `ab481_findings.py` looks it
  up in the record on every build: the policy at the page that lists the model, the minutes at the item (`minutes_page` on the
  meeting's item, so fill that in). With nothing on file for that day, the words stay plain. In `wording.json`, `names` does the same for a
  day. A line in `also` or `differs` gives its document itself: `{"about": "Newsletter of 7/25/2024", "text": "...", "source": "...", "page": 1}`.
- The checker compares each status with its table: a `met` with a wrong row, or a `partial` with nothing right, is an error.

**One agency's record can answer another's.** A report that lists a neighbor's drones is compared with
that neighbor's own newest report from before it. The match is the `owner` on the line ("the Daly City
Police Department") against the names in `agency.json`, so write the owner's full name. Adding a city
checks every report that names it. `--show` and the build load all agencies first for this.

**What takes reading goes in the document it was read in**, under `readings`: the rubric element, the subject (a
policy version, approval, report or renewal by id, or a model), the outcome, the facts, and the day it was `checked`, which can't be before the day a document it cites was saved. Its evidence is
that document unless it names another. The page marks these "our reading".

A reading has its document's date, and **the latest document wins** (`latest` in `scripts/ab481_findings.py`). An older document that
turns up slots in behind the newer ones. What a policy says about a model holds only while that policy is the last approved
one listing the model. When a newer one is added, the old answer isn't carried over: the page shows "Not checked" until someone
reads the new policy, and `scripts/ab481_store.py` prints each point left to read. A reading that rests on a posted policy having no vote names
that version in `assumes_no_vote_on`, and ends the same way once there is a vote or a newer text.

```json
"readings": [
  {"element": "policy_training", "subject": {"type": "dji-matrice-210"}, "outcome": "met", "facts": {"own": "faa_license"},
   "evidence": [{"page": 9}], "checked": "2026-12-21"}
]
```

**`findings/` is for a person's answer on a point the documents settle**, one file per subject. With an `outcome` and
`overrides`, which names the calculated outcome it replaces, it goes in that one's place, and the findings that build on it follow. San Bruno's
DJI Mini 2 is an example: the approved list names it, but nothing told the Council it was new to the list. It applies only while
the documents still give the outcome it replaced. Without an `outcome` it adds facts or lines to the calculated finding. San Mateo's
Matrice 300 RTK is one of those: it isn't on the list, and the line it adds says the department's records also call a drone a Matrice 210,
which is. A model listed under another number isn't listed (decision type_is_model).

Another agency's document can go in an agency's folder for what it says about that agency. Give it
`from_agency` with the other agency's name, so its links say whose it is, and leave out `meeting`.

The typed `policy_posted` finding names, in `facts.lists`, the policy versions whose equipment
lists the text on the agency's website carries. The build compares those lists with the agency's
newer records, so the page can say which models the posted policy names, and which of those no vote covers.

- No result means `not_assessed`. It is never stored.
- `not_found` must cite a search that found nothing and reached the sweep (see
  "Proving a negative" below). That is how "we haven't looked" stays apart from "we
  looked and found nothing".
- `incorrect`, "Done incorrectly" on the page, means the records show something done toward the requirement, but not what the law
  says (decision `incorrectly_followed`): one total for every drone where the law says each type, or a
  resolution where it says ordinance. Use `partial` when some part is right and `not_met` when nothing was
  done. Say what was done and what the law asks, never why.
- `met`, `partial`, `incorrect`, `not_met`, `only_planned` and `indeterminate` must cite evidence. A `not_met` may
  instead rest on a search that closed the record set (below).
- A missing annual report or renewal vote has no record to point to, so its result, typed or calculated,
  names the year instead: `"subject": {"year": 2023}`. Only `not_found`, `not_met` and
  `not_due` take a year.
- `not_due` is calculated: a search found no report or vote for the year, but on the day it was run
  the due date hadn't passed. It never counts as missing. Run the search again after the due date to settle it.
- `facts` holds only what the file doesn't already record elsewhere: quotes, and
  readings like "the policy assigns the complaint procedure but doesn't state it".
  Dates and counts stay where they are recorded, and the days between reports are worked out at
  build time, so a corrected date fixes every result that uses it.
- A flag element states a condition ("the policy lets the agency acquire without
  approval"). For a flag, `met` means the condition holds and the flag is raised,
  and `not_met` means it was checked and doesn't hold.
- A per-type element at a report grain (`report_costs`, `report_quantity_possessed`
  and the like) may omit `subject.type` when the finding is the same for every
  model in the report. Add a per-type result only where a model fares differently,
  such as two models counted in one row.

### What's due next

The page lists the next yearly report and vote, with reminders people can add to a calendar.
`scripts/ab481_calendar.py` works the dates out: the first report is due a year after the approval, and a later
report or vote by the end of the calendar year after the last one (decision `annual_timing`), so adding a report or a vote moves them. A report the agency posted but never
sent to its governing body doesn't restart the year. A date already past on the day in `checked`
shows as overdue and gets no reminder. If a later vote is scored `incorrect` on `renewal_vote`, the page
says "may be overdue", what the vote was, and when the next is due if it counts.

The reminders are read months later, so they link to where the next meeting will show up. Put the
page where the public finds the body's coming agendas in `governing_body.agendas` in `agency.json`,
and change it when the body changes portals. The build also writes `docs/data/ab481/<key>.ics`, which
people can subscribe to, so don't rename an agency's folder.

### The law view

`docs/ab481_report.html?agency=<key>&view=law` shows the statute word for word, with the same
findings as margin notes. `law_view.json` holds the passages: which lines to show, where they are
cut (…), and which words each rubric element is about (`[[element|words]]`).
`scripts/ab481_law_view.py` checks every line against `law/gov_7070-7075_*.txt` and stops the
build if a word differs, if a requirement or flag isn't marked, or if one is marked twice. It finds
the same words in the uncut text for the whole-law version (`&show=all`). It also works out what
each … leaves out, so a reader can open the missing words in place. The page puts whole lines it
skips on a line of their own, with their numbers (“(2) to (4) …”), and that includes the rest of a
list after the last line shown. The whole-law version has every section but § 7073, on state agencies. The law has a paragraph
for each way of getting equipment, so `acquisition_after_approval` is split by the kind of
`equipment_events` record: a quote's note points at (F), a donation's at (B). An order's own price quote shows at (F) too.

A margin note is the finding's gaps, or the quote in its evidence if it has none. For anything but
a `met`, the gap should say what's missing, so it makes sense beside the law. When a report's
counts for other agencies' drones don't match, the note shows a table of the numbers instead.

### Proving a negative

`negatives.json` sets how hard to look before saying a record isn't there. Each
search in an agency's record names a `kind` (policy, approval, renewal, annual_report,
community_meeting, complaint_channel, equipment). The kind gives the places that
must answer, the search terms that must be run, and the period the search must
cover. The checker grades each search from what it actually covered. The grade is
never typed in, so a stricter protocol regrades every search without re-checking
an agency.

- **low**: short of the sweep. A required place was blocked or skipped, the window
  is short, a term wasn't run, or an agency page that showed nothing wasn't
  captured. The search is kept as a record of the look, but it supports no result.
- **medium, the sweep**: every required place answered, over the whole window, with
  every term, and each changeable page that showed nothing was captured. This is
  the minimum for `not_found` (decision `not_found_minimum`).
- **high**: the sweep plus a closed record set, or a custodian's no-records
  determination.

A meeting place closes the record set when its `coverage` lists every meeting of
the governing body in the window, of every type, and both the agenda and the
minutes of each were searched. The list must also be checked for gaps against the
regular schedule, the minutes chain (each meeting approves the last one's minutes)
or a second list. Approval and renewal votes must happen at a regular meeting
(§ 7071(a)(1), (e)(1)), and the Brown Act bars action on an item not on the posted
agenda (§ 54954.2(a)(3)). So when a closed set has no item, the vote never
happened, and the result is `not_met` citing the search (decision
`absence_closed_set`). A missing annual report scores `not_met` the same way, but
§ 7072(a) only requires it be "submitted", which a memo outside any meeting could
do, so the page shows that result with the caveat in decision
`annual_report_absence` (the kind's `absence_caveat`), noting that most agencies
put the report on an agenda. A custodian's no-records determination confirms the
result and drops the caveat. No search proves that a policy, community meeting or
purchase doesn't exist, so those stay `not_found` at best.

A records-request answer counts only if its `answer_form` is `determination`, a
statement that the records don't exist or weren't found. "No records at this time"
(`rolling`) and "no records beyond those already produced" (`no_additional`) don't
count. A request that was withheld, refused, is still pending or got no answer
stays distinct from "none" and never raises the grade. A `pra` place's result has to
agree with the answer recorded on its source.

`ab481_store.grade_searches()` returns each search's grade and the gaps that held it
back, so the page can show why a `not_found` is as strong as it is. Searches older
than `recheck_after_days` (a year) are due to be run again.

### Meeting searches

`scripts/ab481_meetings.py` builds a meeting place's `coverage` for a body on a
PrimeGov portal, or from saved meeting lists (`--list`, below). It lists every meeting of the
body from the portal's public API, finds each one's agenda and minutes text (the local mirror kept by
`scripts/primegov_packets.py`, or a fresh download), runs the `negatives.json`
terms over both, and checks the list against the minutes chain: every "Approve the
minutes of ..." date must be a listed meeting. Draft minutes printed in a later
packet count as that meeting's minutes. It writes
`meeting_searches/<portal>/<date>_<body>.json`: the API responses' sha256, every
meeting with where its text came from, the term counts and matching lines, and the
chain's leftovers. It gets a document file, which the agency's search names in
`listed_from`, with the counts copied. Hits are leads to read, not results.

```
uv run python scripts/ab481_meetings.py --city sanmateo --committee 1 \
    --title-also '^City Council (Special|Regular)' --body "City Council" \
    --portal san-mateo-ca --mirror assets/san-mateo/council-packets \
    --from 2021-09-30 --to 2026-11-21
```

What the San Mateo run taught: a council's appointment subcommittees are noticed
as council special meetings and the clerk approves their minutes, so they count
(and one portal filed some under another committee id, hence `--title-also`).
Closed-session-only special meetings have an agenda but no minutes, and minutes
appear only when approved, often months later. Both leave a meeting short of the
two texts, so a set that runs up to the search date rarely closes.

**A body that changed portals.** `--list` takes more than one file, one per portal, and
reads them as one list. Minutes are often approved on the new portal for a meeting held on the
old one, so search both together.

**An IQM2 portal.** `scripts/iqm2_meetings.py` reads a portal's calendar and meeting pages,
saved or live, and writes the list file and the agenda text. Run it with `--help` for the steps.

**A CivicClerk portal.** `scripts/civicclerk_meetings.py` reads the portal's public API, saves the
agendas, minutes and packets asked for, and writes the list file. The same body's meetings can
sit under several names and categories, so run `names` first and pick the pattern from what it prints.

**A CivicPlus Agenda Center.** `scripts/agendacenter_meetings.py` saves the year-by-year tables at
`<city site>/AgendaCenter`, the agendas and minutes in them, and the list file. Slides, letters and
cancellation notices are rows of their own there. Keep them in the list, and use `--skip` on
`ab481_meetings.py` to leave them out of the count.

**A Legistar portal that refuses scripts.** `scripts/legistar_wayback.py` builds the
meeting list and texts from the Internet Archive's existing captures and contacts
nothing else. The Archive saves many county and city Legistar sites often, so most
agendas, minutes and meeting pages are already there. Two things to know:

- The Archive's list has holes. Give the script the body's Granicus index page
  (`--also-listed`), which lists every meeting; one the Archive has nothing for then
  counts as missing in the coverage.
- A meeting page's action and result columns show how a vote went, but they aren't
  minutes. Cite the minutes for a vote.

```
uv run python scripts/legistar_wayback.py --client sanmateocounty \
    --body-file BOARD_OF_SUPERVISORS --from 2021-09-30 --to 2026-12-24 \
    --mirror <folder outside the repo> --also-listed <saved Granicus page> \
    --also-listed-url 'https://sanmateocounty.granicus.com/ViewPublisher.php?view_id=1'
uv run python scripts/ab481_meetings.py --list <folder>/list.json --mirror <folder> \
    --body "Board of Supervisors" --portal san-mateo-county \
    --from 2021-09-30 --to 2026-12-24
```

`--agenda-only` downloads agendas instead of full packets when searching a PrimeGov
portal. That is enough to see whether an item was ever on an agenda, as when checking a
contract city whose police are the county sheriff.

`--approve` takes a pattern for a city that doesn't write "Approve the minutes of". Foster
City's agendas only list the minutes by name. It also changed portals in August 2026, so its
run used `--list` with the two portals' lists merged into one file:

```
uv run python scripts/ab481_meetings.py --list <folder>/list.json --mirror <folder> \
    --body "City Council" --portal foster-city-ca --from 2021-09-30 --to 2026-12-25 \
    --approve '<pattern whose first group is the date>'
```

### Data that stays where it is

Data the repo already archives is joined by `agency_id`, not copied: FAA Part 91
waivers (`assets/faa.gov/part91_waivers/`), Skydio flight-log services
(`assets/cloud.skydio.com/`), and meeting portals (`assets/meeting_portals.json`).
When a finding rests on one of these, a document file points at it with `dataset`. The page
gives any it joins without one an entry of its own, so nothing on it is unsourced.

### The report page

`scripts/build_ab481_report.py` builds `docs/data/ab481/` for
`docs/ab481_report.html?agency=<key>`. It counts and compares what the records say and
adds no facts of its own. Every deploy runs it, so the page always reflects the files as
they are. Under each section it lists the documents that section used. The list is read
from the section's own data, so a document can't be used without being listed.

Its reader is someone who knows nothing about AB 481 or drones. Text on the page, including
rubric labels and the `notes` in these files, uses everyday words and explains any term it
can't avoid. The page calls the models an approved policy covers "the approved list".

The flights section sets a policy's `authorized_uses` beside the reasons in the flight log. Each
use, condition and "not limited to" is copied word for word from the passage in `text`, which the
checker and the quote checker both verify. The page doesn't say which flights fit which use: that
takes reading, so it belongs in a typed finding.

It draws one picture per drone, marked by whether its model is on the approved list:

- a line with a `type` takes the model's `policy_approved` finding;
- a line with no `type` but a `could_be` list is marked only when every candidate has the
  same answer, and otherwise shows as unsettled ("M3T/M2 Enterprise" is one approved model
  and one that isn't);
- a bare total ("owns four UAS devices") shows as counted with no model given;
- a model that was on an earlier approved list and isn't on the one in force is marked as dropped;
- the agency's own drone, when the list has that model only as another agency's, is marked so;
- drones that can't fit in the number approved are marked "more than the number approved", even
  when their models aren't named. Sixteen unnamed drones against an approval for four are at
  least twelve over. This only colors the pictures. It is not a finding, because the law makes
  the policy state the quantity but doesn't say directly that more of an approved model needs
  another vote.

The picture is a photo of the model when the line names one model and we have a freely licensed
photo, and an outline otherwise. `scripts/ab481_thumbnail.py` makes the thumbnail from a photo
with its background removed. It scales every drone to about the same area, so none looks more
important than another. The credit goes in the model's `photo`, with `shows` when the photo
isn't simply that model.

A cite opens a saved picture of the page, with what we took from it and a link to the original,
because many agency sites download the whole meeting packet instead of showing the page. After
citing a new page, run `uv run python scripts/ab481_pages.py`. It draws each cited page from
the copy that matches `archive.sha256`, into `docs/img/ab481/pages/`, and deletes pictures
nothing cites. To use copies you already saved and download nothing, add `--docs <folder> --no-fetch`.
A test fails if one is missing. **Look at each new picture before committing
it**, since a page may show more than the line it was cited for, such as a person's contact details.
It may also show words the file's text leaves out: text boxes, stamps, or a flyer in a slide.
List a page like that in the document's `archive.no_picture`, and its cite links to the original only.

#### Comparing a posted policy with the approved one

When an agency posts a policy no vote covers, the page links the approved one and the posted one, and
shows every difference side by side (`?agency=<key>&compare=<version>`). Nobody types the differences:

1. Both versions get `text: {"source", "pages"}` in their document files: the first and last page of the
   policy, then of each equipment list attached to it. `only` says the document has just one of the two,
   or that the other is a scan. `layout` is for a PDF that stores its words out of order.
2. `uv run python scripts/ab481_policy_text.py` saves the words from the PDF's own text layer, from the
   copy that matches `archive.sha256`. **Read the "left out" line it prints for each file.** It should name
   only page headers and footers. A line of the policy in it would show up as a change nobody made.
3. The build pairs the posted version with the policy in force when we last saw it, and writes what
   differs to `docs/data/ab481/compare/`. Spacing, capitals, punctuation, list marks and the policy's own
   number don't count, and neither does a paragraph that only moved.
4. `uv run python scripts/ab481_pages.py` draws the pages the comparison points to.

**Look at the pages behind each difference before publishing it.** A PDF can hold words its page doesn't
show: Foster City's approved list has a line cut off at a page break. Mark a cost like that `hidden`, and
the comparison says so. The store check fails if a saved text is missing or was made from other pages. A
version with no `text` still gets the two links: San Bruno's posted Policy 706 is a different document
altogether, so there is nothing to line up.

`equipment_counts` records those other counts: staff reports, slides and department
publications that say how many drones the agency had or planned. Docks are listed but not
counted as drones.

### Checks

`uv run python scripts/ab481_store.py` checks every agency. JSON Schema checks the shape
of each file and of the assembled record. The script then checks what a schema can't see:
each file is named for its document and date, no two documents disagree, every id a record
points to exists and is in the right section, values that come from `rubric.json`
(element ids, outcomes, evidence kinds, agency kinds) are current, each finding's
subject fits its element's grain, and agency keys and registry ids resolve.
`tests/test_ab481_store.py` runs it on a worked example: a fictional city, sheriff
and contract town with fictional drone models, in `tests/fixtures/ab481/`. It uses
every section, so it is the place to look for how a record is written.

`uv run python scripts/ab481_verify_quotes.py` checks that each `quote`, and each equipment
line's `as_written`, is in the document its source names, on the cited page. The findings
compare those lines, so a wrong model name would carry straight through. It works from the record alone: it
downloads each source from its `url` and keeps it only if the bytes match
`archive.sha256`, or fetches a Wayback capture in its original bytes, then reads
the text with pdftotext. A quote in a table cell matches when its words appear in
order with the other columns' words between them. Pages that are images (scans,
tables pasted as pictures, sideways pages) are read with tesseract, which may misread a letter
but not a number. A source changed since it was recorded, a quote on another
page, or a quote not found fails the run. `--docs DIR` uses local copies, matched
by sha256, before downloading. It needs the network, so CI runs only its tests
(`tests/test_ab481_verify_quotes.py`). Run it after any edit that adds or changes
a quote or an equipment line.
