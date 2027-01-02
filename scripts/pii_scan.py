#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""
PII scanner for PDF assets.

Scans text-based and image-based PDFs for:
  - Email addresses not on known government/vendor domains
  - Phone numbers (650 area code, excluding known SMPD public lines)

Designed to run as a pre-commit hook (exits 0/1) or standalone.

Usage:
  uv run python scripts/pii_scan.py                    # scan all assets
  uv run python scripts/pii_scan.py --staged            # scan only staged PDFs
  uv run python scripts/pii_scan.py --files a.pdf b.pdf # scan specific files
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import fitz  # pymupdf
import pytesseract
from PIL import Image
import io

# ── Allowlists ──

# Path prefixes excluded from scanning. Article PDFs under assets/articles/ are
# scraped public journalism — author bylines and outlet contact addresses are
# intentional, not leaked PII, and would otherwise flood the scanner.
EXCLUDED_PATH_PREFIXES = (
    "assets/articles/",
    # Flock transparency portal PDFs are public-by-design agency
    # transparency pages. Agencies publish their PIO/info/records contact
    # addresses on them intentionally (e.g. PIO@lvmpd.com on the
    # las-vegas-metro portal). Not a PII leak surface.
    "assets/transparency.flocksafety.com/",
    # W012462 is the Flock-to-SMPD email PRA. Produced records are Flock
    # marketing emails and partner-agency sharing notifications — they
    # intentionally contain external agency email addresses from dozens of
    # non-allowlisted domains. Not a PII leak; expected content.
    "assets/san-mateo-public-records/W012462-040226/",
    # Agency productions under W-folders are kept byte-exact so they stay
    # hash-comparable against what the agency produced. GovQA audit histories
    # log every notification delivery, so they contain the requester address
    # by construction. Do not rewrite them; exclude them from the scan.
    "assets/san-mateo-public-records/W0",
    # Same rule for the non-GovQA agency productions, which have no W-number:
    # kept byte-exact as the agency sent them. The SMCSO Grand Jury production
    # is forwarded inter-agency email threads, so it carries Superior Court and
    # peer-city staff addresses plus the signature-block office and cell numbers
    # those staff publish themselves. Expected content, not a leak.
    "assets/san-mateo-public-records/smcso-pra-081826/",
    # BSCC's production on grant agreement 1150-23 (GovQA request
    # R000014-092126), kept byte-exact. It is grant-administration email among
    # BSCC, Daly City, San Bruno, and San Mateo staff, plus BSCC distribution
    # lists addressed to every ORT grantee agency statewide, so it carries
    # dozens of agency domains and staff signature-block numbers. Expected
    # content, not a leak. The requester's own outbound request one level up
    # stays scanned.
    "assets/public-records/bscc/1150-23/R000014-092126/",
)

ALLOWED_EMAIL_DOMAINS = {
    "cityofsanmateo.org",
    # OCR sometimes drops the trailing "g" in cityofsanmateo.org email
    # signatures (e.g., when followed by a comma in a small-font line).
    # Seen in W012459-040226 ORT grant procurement emails.
    "cityofsanmateo.or",
    "flocksafety.com",
    "mail.flocksafety.com",
    "sanmateocity.org",
    "smcgov.org",
    "stocktonca.gov",
    "pacific.edu",
    "lexipol.com",
    "mycusthelp.net",
    "ncric.net",
    "ncric.ca.gov",
    # South San Francisco PD — appears in W012665 _Re__SMPD_ALPR_Stuff.pdf
    "ssf.net",
    # San Mateo County Assessor-County Clerk-Recorder-Elections — published
    # public-records intake address (countyclerk@). Appears in emails/ source 62,
    # the outbound CPRA request for the Penal Code §933(c) responses on file.
    "smcacre.gov",
    # Typo variant of smcacre.gov: the County Clerk signature block's mailto:
    # hyperlink target reads .org while its visible text reads .gov. Source 63 is
    # kept as the office sent it rather than corrected, so allow the variant.
    "smcacre.org",
    # Board of State and Community Corrections — state agency administering the
    # Organized Retail Theft Prevention Grant Program. Its PRA Coordinator
    # address is published on the BSCC contact page; appears in outbound
    # correspondence under assets/public-records/bscc/.
    "bscc.ca.gov",
    # City of Daly City, the lead grantee on BSCC grant agreement 1150-23. Staff work
    # addresses printed in the BSCC's released grant email and on the grant
    # application the BSCC posts on its website; both are attached as exhibits to
    # the outbound letter under assets/public-records/bscc/1150-23/.
    "dalycity.org",
    # Axon Enterprise — vendor sales-rep, privacy@ and aceip@ contact addresses
    # printed in Axon quotes and terms attached to other agencies' council
    # records under assets/public-records/denver/ and cloquet-mn/.
    "axon.com",
    # City and County of Denver — contract-manager and Privacy@ addresses in the
    # council-approved Axon ALPR agreement (file 26-0246),
    # assets/public-records/denver/reference/.
    "denvergov.org",
    # City of Cloquet, MN — police department letterhead and chief's address in
    # the Feb 17, 2026 Request for Council Action (Axon Draft One),
    # assets/public-records/cloquet-mn/reference/. The second form is how the
    # chief's address is printed in that document.
    "cloquetmn.gov",
    "cloquet.mn.gov",
    # City of San José. Published city addresses in the San Jose PD ALPR reference
    # documents under assets/public-records/san-jose/reference/: the Digital Privacy
    # Office intake address and the memo author's contact line in File 26-215.
    "sanjoseca.gov",
    # Agency contacts printed on Axon quotes and council items, committed as comparator
    # records for the Axon video's sources page (assets/public-records/<folder>/reference/,
    # Oct 2026). Each is the agency's own published contact block on a public council record.
    "abilenetx.gov",  # abilene-tx
    "angelscamp.gov",  # angels-camp
    "bristolct.gov",  # bristol-ct
    "charleston-sc.gov",  # charleston-sc
    "ci.kennewick.wa.us",  # kennewick-wa
    "circlevillepolice.com",  # circleville-oh
    "circlevitiepolice.com",  # circleville-oh (OCR variant of circlevillepolice.com)
    "cityofinglewood.org",  # inglewood
    "cityofsunprairie.com",  # sun-prairie-wi
    "cogs.us",  # glenwood-springs-co
    "dcsheriff.net",  # douglas-county-co
    "duncanvillepd.com",  # duncanville-tx
    "englewoodco.gov",  # englewood-co
    "ferndalepolice.org",  # ferndale-mi
    "grandchutewi.gov",  # grand-chute-wi
    "jcpolice.org",  # junction-city-or
    "jupiter.fl.us",  # jupiter-fl
    "knoxvilletn.gov",  # knoxville-tn
    "plymouthmn.gov",  # plymouth-mn
    "psd.plantation.org",  # plantation-fl
    "reno.gov",  # reno-nv
    "rialtopd.com",  # rialto
    "sbcity.org",  # san-bernardino
    "southpasadenaca.gov",  # south-pasadena
    "woodscross.gov",  # woods-cross-ut
    # Accounts-payable role address on the Brunswick County SO Flock agreement the sheriff
    # posted publicly (assets/public-records/brunswick-county-nc/reference/, Nov 2026).
    "brunswicksheriff.com",  # brunswick-county-nc
    # Caltrans District 4 encroachment-permit production (GovQA R056064-110926,
    # assets/public-records/caltrans/): forms-unit footer, State Representative
    # and D4permits@ addresses printed in the permit special provisions.
    "dot.ca.gov",
    # Redwood City PD applicant's work address on Caltrans application
    # 04-26-X-XX-0660 (same production).
    "redwoodcity.org",
    # OCR variant of flocksafety.com: a Flock install contact on the Caltrans
    # permits' contractor pages reads ".eom".
    "flocksafety.eom",
    # Records-staff and clerk office addresses in the agencies' own replies to the
    # 12/2026 Flock audit-log MuckRock batch (assets/public-records/<city>/muckrock-230*/).
    "antiochca.gov",  # antioch, Police records tech signature
    "cityofbelvedere.gov",  # belvedere, City staff reply
    "ci.cloverdale.ca.us",  # cloverdale, PD records inbox
    "emeryville.org",  # emeryville, PD dispatcher signature
    "pacifica.gov",  # pacifica, City Clerk office
    "riovistapd.com",  # rio-vista, PD records inbox
    "sausalito.gov",  # sausalito, City Clerk inbox
    "cityofvallejo.net",  # vallejo, PD records inbox
    # City of Foster City: the complaint address printed in its police department's
    # posted military equipment policy, and the postmaster that returned mail to it
    # (assets/ab481/held/foster-city-pd/).
    "fostercity.org",
}

# Known public phone numbers from published City of San Mateo records.
# SMPD: 650-522-xxxx. Other City staff contacts appear in published Council
# packets (see W012459-040226 strategic-plan attachments).
ALLOWED_PHONES = {
    "6505227003",  # City staff (Council packet, Strategic Plan updates 2020-09-21)
    "6505227044",  # M. McTaggart, City staff (Council packet, Blue Sky 2024-02-03)
    "6505227600",
    "6505227608",
    "6505227627",
    "6505227633",
    "6505227663",  # Lt. S. Casazza, SMPD audit officer (W012665/W012666 audit email signatures)
    "6505227102",  # A. Veeser, Finance Director (FY2026-27 budget agenda reports, assets/public-records/san-mateo/reference/)
    "6504350823",  # Z. Reda, Senior Management Analyst (7/20/2026 sales tax measure report, same folder)
    "6505237663",  # OCR variant of 650-522-7663 (Casazza, same emails)
    "6505227664",  # J. Santiago, Management Analyst, Office of the Chief (chief email signatures, sources 56-60)
    "6505227662",  # SMPD (W012665 Emails_Sent_to_Users_Re_Audit.pdf)
    "6505227660",  # SMPD (W012672 _Re__ALPR_Training.pdf)
    "6505227002",  # A. Khojikian, SMPD (W012666 _Re__Flock_Camera_Concerns.pdf)
    "6505227681",  # M. Venikov, City of San Mateo (W012672 _Re__ALPR_Training.pdf)
    "6508654283",  # P. Monaghan / P. O'Rourke, City of San Mateo (W012672 _Re__ALPR_Training.pdf)
    "6505227684",
    "6505227685",
    "6505227700",
    "6505227709",
    "6505227710",
    "6505227711",
    "6505227623",  # T. Toomey, Business Manager (W012459-040226 ORT procurement email, 2024-03-27)
    "6505227720",  # R. Sianez, Field Operations admin (W012459-040226 ORT email + PO-0001042, 2024)
    "6505227100",  # S. Wong, Buyer (W012459-040226 PO-0001042, 2024)
    "6505333539",  # San Mateo County community chapter (Council packet, 2022-04-04)
    "6507807129",  # Redwood City PD applicant line on Caltrans application 04-26-X-XX-0660 (assets/public-records/caltrans/R056064-110926/)
    # Office of the County Clerk (San Mateo County Assessor-County Clerk-Recorder-
    # Elections) — direct and fax lines published in the office's own email
    # signature block; appear in emails/ sources 63-64.
    "6503634779",
    "6507809952",
    # San Mateo County Sheriff's Office Criminal Records Bureau — desk and fax
    # lines published in the Records Manager's own email signature block;
    # appear in emails/ source 69, the SMCSO response on the Grand Jury PRA.
    "6503634527",
    "6503659884",
    # City of San Mateo letterhead telephone and fax lines on the City's response
    # letter to the Civil Grand Jury (Council agenda packet, 2026-10-05), attached
    # as an exhibit to the outbound letter under assets/public-records/bscc/1150-23/.
    "6505227620",
    "6505227601",
    # Office lines in the agencies' own replies to the 12/2026 Flock audit-log
    # MuckRock batch (assets/public-records/<city>/muckrock-230*/).
    "6507520500",  # atherton, Deputy City Clerk signature
    "6509978300",  # colma, Town Hall main line
    "6507387307",  # pacifica, City Clerk office
    "6508778518",  # south-san-francisco, City Clerk letterhead phone
    "6508296641",  # south-san-francisco, City Clerk letterhead fax
}

# ── Patterns ──

EMAIL_RE = re.compile(
    r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}',
)

# 650 area code phone numbers in common formats
PHONE_650_RE = re.compile(
    r'(?:'
    r'\(650\)\s*\d{3}[\s.\-]?\d{4}'   # (650) 522-7710
    r'|650[\s.\-]\d{3}[\s.\-]\d{4}'    # 650-522-7710 / 650.522.7710
    r')',
)


WEBMAIL_TITLE_RE = re.compile(r'\S+\s+Webmail\s*::', re.I)


def extract_text_from_page(page):
    """Extract text from a PDF page, falling back to OCR for image pages."""
    text = page.get_text()
    if text and len(text.strip()) > 50:
        return text

    try:
        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return pytesseract.image_to_string(img)
    except Exception:
        return ""


def scan_text(text):
    """Scan text for PII. Returns list of (category, match, context)."""
    findings = []

    for m in EMAIL_RE.finditer(text):
        email = m.group(0)
        domain = email.split("@")[1].lower()
        if domain not in ALLOWED_EMAIL_DOMAINS:
            ctx = text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ").strip()
            findings.append(("EMAIL", email, ctx))

    for m in PHONE_650_RE.finditer(text):
        phone = m.group(0).strip()
        digits = re.sub(r'\D', '', phone)
        if digits not in ALLOWED_PHONES:
            ctx = text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ").strip()
            findings.append(("PHONE", phone, ctx))

    return findings


def scan_pdf(pdf_path):
    """Scan a single PDF for PII. Returns list of findings."""
    results = []
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"  WARNING: could not open {pdf_path}: {e}", file=sys.stderr)
        return []

    for key, value in (doc.metadata or {}).items():
        if not value:
            continue
        if WEBMAIL_TITLE_RE.search(str(value)):
            results.append({
                "file": str(pdf_path), "page": 0, "category": "METADATA",
                "match": f"{key}: webmail client stamp",
                "context": str(value)[:80],
            })
        for category, match, context in scan_text(str(value)):
            results.append({
                "file": str(pdf_path), "page": 0, "category": f"META-{category}",
                "match": match, "context": context,
            })

    # Link annotations can carry a mailto: URI action that never appears in the
    # text layer, is not returned by get_links() when the annotation is reachable
    # only from the structure tree, and survives garbage collection. Walk the raw
    # objects so that vector cannot hide.
    seen_obj = set()
    for xref in range(1, doc.xref_length()):
        try:
            obj = doc.xref_object(xref, compressed=False)
        except Exception:
            continue
        if not obj or "/URI" not in obj:
            continue
        for category, match, context in scan_text(obj):
            if match in seen_obj:
                continue
            seen_obj.add(match)
            results.append({
                "file": str(pdf_path), "page": 0,
                "category": f"OBJ-{category}", "match": match, "context": context,
            })

    for page_num in range(len(doc)):
        for link in doc[page_num].get_links():
            for category, match, context in scan_text(link.get("uri", "") or ""):
                results.append({
                    "file": str(pdf_path), "page": page_num + 1,
                    "category": f"LINK-{category}", "match": match, "context": context,
                })
        text = extract_text_from_page(doc[page_num])
        if not text:
            continue
        for category, match, context in scan_text(text):
            results.append({
                "file": str(pdf_path),
                "page": page_num + 1,
                "category": category,
                "match": match,
                "context": context,
            })

    doc.close()
    return results


def get_staged_pdfs():
    """Get list of staged PDF files from git."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        capture_output=True, text=True,
    )
    return [f for f in result.stdout.strip().splitlines()
            if f.lower().endswith(".pdf")]


def is_excluded(path):
    posix = Path(path).as_posix()
    return any(prefix in posix for prefix in EXCLUDED_PATH_PREFIXES)


def emit_github_feedback(by_file):
    """In GitHub Actions, surface findings beyond the workflow log:
    - ::error file=...:: annotations, visible on the PR's Checks tab
    - markdown report appended to $GITHUB_STEP_SUMMARY, visible at the top
      of the workflow run page
    """
    if not os.environ.get("GITHUB_ACTIONS"):
        return

    # Annotations: one per file, summarizing findings. Commas and newlines
    # in the message must be percent-encoded so GitHub doesn't mangle them.
    for filepath, findings in sorted(by_file.items()):
        parts = [f"p{f['page']} {f['category']}: {f['match']}" for f in findings]
        msg = "; ".join(parts)
        msg = (msg.replace("%", "%25").replace("\r", "%0D")
                  .replace("\n", "%0A").replace(",", "%2C"))
        title = f"PII detected ({len(findings)} finding(s))"
        print(f"::error file={filepath},title={title}::{msg}")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    total = sum(len(v) for v in by_file.values())
    lines = [
        "## PII scanner failed\n",
        f"**{total} finding(s) in {len(by_file)} file(s).**\n",
        "Either add the matched contacts to the allowlists in "
        "`scripts/pii_scan.py`, or remove the records if they shouldn't be "
        "public.\n",
    ]
    for filepath, findings in sorted(by_file.items()):
        lines.append(f"\n### `{filepath}`\n")
        for h in findings:
            lines.append(f"- **p{h['page']} {h['category']}:** `{h['match']}`")
            lines.append(f"  - Context: `…{h['context']}…`")
    lines.append("")
    with open(summary_path, "a") as fh:
        fh.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Scan PDF assets for PII")
    parser.add_argument("--dir", default="assets/san-mateo-public-records",
                        help="Directory to scan (default mode)")
    parser.add_argument("--staged", action="store_true",
                        help="Scan only git-staged PDFs")
    parser.add_argument("--files", nargs="+",
                        help="Scan specific files")
    args = parser.parse_args()

    if args.staged:
        pdfs = [Path(f) for f in get_staged_pdfs()]
        if not pdfs:
            sys.exit(0)
    elif args.files:
        # CI passes every path the change touches, including PDFs it deletes;
        # a deleted file has nothing left to scan.
        pdfs = [p for p in map(Path, args.files) if p.exists()]
    else:
        scan_dir = Path(args.dir)
        if not scan_dir.exists():
            print(f"Error: {scan_dir} not found", file=sys.stderr)
            sys.exit(1)
        pdfs = sorted(scan_dir.rglob("*.pdf")) + sorted(scan_dir.rglob("*.PDF"))

    pdfs = [p for p in pdfs if not is_excluded(p)]

    all_findings = []
    for pdf in pdfs:
        findings = scan_pdf(pdf)
        all_findings.extend(findings)

    if not all_findings:
        if not args.staged:
            print(f"PII scan: {len(pdfs)} PDFs clean.")
        sys.exit(0)

    # Group by file
    by_file = {}
    for h in all_findings:
        by_file.setdefault(h["file"], []).append(h)

    print(f"PII DETECTED — {len(all_findings)} finding(s) in {len(by_file)} file(s):\n")
    for filepath, findings in sorted(by_file.items()):
        print(f"  {filepath}")
        for f in findings:
            print(f"    p{f['page']} {f['category']}: {f['match']}")
            print(f"      ...{f['context']}...")
    print()

    emit_github_feedback(by_file)

    sys.exit(1)


if __name__ == "__main__":
    main()
