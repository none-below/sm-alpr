# San Mateo — reference documents

Public City of San Mateo council records and Axon's published standard terms, collected 2026-10-22 for the
Axon ALPR amendment (Oct 5, 2026, item 12). SMPD's ALPR policy and procedure are listed separately under
"SMPD ALPR Policy 463 and SOP 205" near the end, and the full policy manual under "SMPD Policy Manual (full)". `Policy_463_ALPR_2025-12-23.pdf` and
`SOP_205_ALPR_2026-03-06.pdf` were added earlier (see `git log` for this folder).

How the City's files were fetched:
- **PrimeGov item attachments** download with plain curl from
  `https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=<uuid>`. The uuid is
  taken from the meeting's HTML agenda, `https://sanmateo.primegov.com/Portal/Meeting?meetingTemplateId=<agenda id>`.
- **Compiled packets and minutes** (`/Public/CompiledDocument?meetingTemplateId=<id>&compileOutputType=1`) redirect
  to a signed `pgwest.blob.core.windows.net` URL that expires after about 48 hours. Cite the CompiledDocument URL, not
  the blob URL.
- **Page extracts** were made with `qpdf --empty --pages <in> <ranges> -- <out>`. "Source pages" are the packet's
  own page numbers (its "N of M" footers).

The date in each filename is the date named in the "Filename date" column.

| File | Document | Source URL | Source pages | Filename date | Fetched | SHA-256 |
|---|---|---|---|---|---|---|
| `Axon_ALPR_Amendment_1_Agenda_Report_2026-10-05.pdf` | Agenda Report, Oct 5, 2026 regular meeting, item 12 (consent; File ID 26-11633), "Master Services Purchasing Agreement — Amendment" (Axon ALPR Amendment No. 1, $1,145,260.45, 98 months) | https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=f551d96a-0a27-4112-90ea-33917e6ddc53 (agenda: https://sanmateo.primegov.com/Portal/Meeting?meetingTemplateId=11233) | whole attachment (3 pp); same pages are packet pp. 214–216 of https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=11235&compileOutputType=1 | meeting date | 2026-10-22 | `22e322b109bd04692064d9ad8220002430c7265637e461881eacc53267be6c75` |
| `Axon_ALPR_Amendment_1_Exhibit_D_Quote_Q-865809-009_2026-10-05.pdf` | Att 1 to the same item: Amendment No. 1 to the Axon MSPA (pp. 1–2), with Exhibit D, Axon quote Q-865809-009, issued Sep 5, 2026 (pp. 3–8) | https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=69f24864-5ef1-440f-93c3-ae9dfd7f6e02 | whole attachment (8 pp); same pages are packet pp. 217–224 (quote: pp. 219–224) | meeting date | 2026-10-22 | `603e4f13d0f8c67644e695ad21b4b8d8860fe8c38e0e9868949237bc515ecb81` |
| `Council_Minutes_Regular_Meeting_2024-12-09.pdf` | Approved minutes, Dec 9, 2024 regular meeting (DocuSign). p. 1: consent calendar, motion passed 5-0. p. 3: item 13, Axon MSPA, Resolution No. 117 (2024) | https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=8059&compileOutputType=1 | pp. 1–3 of 8 (source sha256 `2b2156ebff82ad8df00ce1f3671141840b8b035a2e9b2890949d5c54416fb381`) | meeting date | 2026-10-22 | `e8e810669edea5f0caff3ec35a8eebef1b41939490cf59524546572584e5f35b` |
| `FY2026-27_Proposed_Budget_Report_and_Budget_Message_2026-06-01.pdf` | June 1, 2026 regular meeting, item 18 (File ID 26-11252), FY 2026-27 Proposed Budget — Review. File pp. 1–5 = agenda report ("$17 million" on p. 3). File pp. 6–16 = Att 1 Budget Message ("$17.0 million" on p. 10; ten-year forecast table on p. 15) | https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=11140&compileOutputType=1 (item agenda report: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=8ff5a531-b304-4c0c-a953-91ccc73f95f5; Att 1: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=0a329e54-c5a5-4147-97cb-c9b172870879) | packet pp. 315–319, 322–332 of 510 (packet fetched 2026-09-29, sha256 `663d538fb210cf7509ed4cc0a97e164714514a392408430a8824690eaea8e7b1`) | meeting date | 2026-10-22 (extract) | `6ac7ef13b695ea21aa43b83aaa9d7ddd4650ee88df1f5ca41da4cb8e194b89e5` |
| `FY2026-27_Budget_Adoption_Report_and_Budget_Message_2026-06-15.pdf` | June 15, 2026 regular meeting, item 26 (File ID 26-11320), FY 2026-27 Budget — Approval. File pp. 1–5 = agenda report ("deficit increases to $16.8 million" on p. 2; "revised ... $16.8 million deficit" on p. 3). File pp. 6–17 = Att 5 Budget Book, Budget Message ("$16.8 million" on p. 11) | https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=11150&compileOutputType=1 (item agenda report: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=0ff44e11-f841-4b7d-bbbe-6047b29f8353; Att 5: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=473fbb0f-414f-40b7-9b60-f2b2d8d25bbe) | packet pp. 957–961, 974–985 of 1101 (packet fetched 2026-09-29, sha256 `8aded582100ee02a04a4d1c6b7af90ec6829275c763252d0a1ac7e6d8930ed19`) | meeting date | 2026-10-22 (extract) | `3ea66136ad3f60785c9357d8f3a3dea48d287a74a1d38067f84226dd2576bddc` |
| `Sales_Tax_Measure_Report_Resolution_Ordinance_2026-07-20.pdf` | July 20, 2026 regular meeting, item 22 (File ID 26-11487), placing a ¼-cent transactions and use (sales) tax on the Nov 3, 2026 ballot. File pp. 1–5 = agenda report ("approximately $7 million" on pp. 3 and 5). File pp. 6–8 = proposed resolution. File pp. 9–14 = Exhibit A, proposed ordinance | https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=11160&compileOutputType=1 (item agenda report: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=bcf312fb-48b5-4de2-8112-5526f679201d; Att 1: https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=86db9b78-506d-413d-8a8f-496ab6acbc2b) | packet pp. 771–784 of 833 (packet fetched 2026-09-29, sha256 `c0b55b00dfacc7ec851cea0cf96e4e3b038c1022126b38a83e25ffad5fdd9496`) | meeting date | 2026-10-22 (extract) | `a4fe96b6902b72a5a0329f474303362947c2e4bf8e327acea093808c1f5b95ab` |
| `Council_Minutes_Regular_Meeting_Draft_2026-07-20.pdf` | Minutes of the July 20, 2026 regular meeting as submitted for approval: Att 2 to item 4 of the Sep 22, 2026 regular meeting. p. 5: item 22, motion passed 4-0, Resolution No. 84 (2026) | https://sanmateo.primegov.com/api/compilemeetingattachmenthistory/historyattachment/?historyId=6e7f164e-6d33-44ab-834a-66c6b392c85c (agenda: https://sanmateo.primegov.com/Portal/Meeting?meetingTemplateId=11223); same pages are packet pp. 8–13 of https://sanmateo.primegov.com/Public/CompiledDocument?meetingTemplateId=11225&compileOutputType=1 | whole attachment (6 pp) | date of the meeting the minutes record | 2026-10-22 | `ac62ed58f16fd03fe07d689584f63c6dc96cec686d157fdada592121f2569633` |
| `Axon_MSPA_v25.3_2026-04-08.pdf` | Axon standard Master Services and Purchasing Agreement, file name "axon-mspa-sled-v25-3-final-1.pdf" (footer "Version: 25", Release Date blank). §2.1 on p. 1: "All subscription plans begin on the date stated in the Quote". §8 Free Trial on p. 3: §8.2 allows termination on "at least 10 business days' prior written notice" | https://a.storyblok.com/f/198504/x/2ae8700dc4/axon-mspa-sled-v25-3-final-1.pdf (axon.com's asset CDN; it was the "Master Services and Purchasing Agreement" link on https://www.axon.com/sales-terms-and-conditions in the Wayback capture of 2026-06-30) | whole document (43 pp) | PDF CreationDate | 2026-10-22 | `6a0bd9ea5368a1d25aca048929f5ae8ae85fd8ea3abba73ead71c4fb89e3fd24` |
| `Axon_MSPA_v1.0_2026-07-07.pdf` | Axon standard MSPA "Version: 1.0", the version linked from https://www.axon.com/sales-terms-and-conditions on 2026-10-22. §2 on p. 1: "All subscriptions begin on the date stated in the Quote". Free Trial is §2 of the Miscellaneous Clauses Appendix, p. 27 ("at least ten (10) business days' prior written notice") | https://a.storyblok.com/f/198504/x/e9c5ffd778/mspa_v1-0.pdf | whole document (28 pp) | PDF CreationDate | 2026-10-22 | `7daf949bec30b99e7c46e3746d746e0a0f0df979444ad2d6c991cf75a166372a` |

Notes:
- The Q-865809-009 quote in Exhibit D is the same quote the City produced under PRA W013584
  (`assets/san-mateo-public-records/W013584-100626/1_-_Q-865809-009.pdf`, sha256 `e2ef81f8…`). The two PDFs are not
  byte-identical: the PRA copy is the standalone 6-page quote, the council copy is embedded in the 8-page amendment.
- Which MSPA version axon.com posted on the quote date (Sep 5, 2026) is not established. The Wayback Machine has a
  readable capture of the terms page from 2026-06-30, which links v25.3. Its captures of 2026-07-26, 2026-08-27 and
  2026-10-02 returned HTTP 403. On 2026-10-22 the page links v1.0, whose PDF was created 2026-07-07. The MSPA in the
  Dec 9, 2024 council packet is Axon form "Version: 22, Release Date: August 2, 2024" (packet 1652, p. 152 onward).
- Packet extracts (June 1, June 15, July 20) were cut from packet PDFs the PrimeGov fetcher saved on 2026-09-29.
  The source hashes above are of those packet files.
- Oct 5, 2026 minutes: not published as of 2026-10-22. PrimeGov meeting 2287 lists no Minutes document, and the
  Oct 19, 2026 agenda approves only the Aug 17 and Aug 20 minutes.

OCR/text sidecars (`*.pdf.<hash>.txt`) were generated with `scripts/ocr_sidecar.py --files`.

## SMPD ALPR Policy 463 and SOP 205

Fetched with plain curl from the City's DocumentCenter. Both URLs are the ones SMPD's Flock transparency portal links as
`alpr_policy` and `alpr_sop`. The City replaces files in place at the same DocumentCenter id (View/102451 held the
2026/03/06 SOP until at least 2026-08-18), so the SHA-256 identifies which version a given fetch returned. Both files were
also fetched on 2026-09-27 and were byte-identical then.

The date in each new filename is the Lexipol copyright date printed in the document's footer.

| File | Document | Source URL | Lexipol date | PDF CreationDate | Fetched | SHA-256 |
|---|---|---|---|---|---|---|
| `Policy_463_ALPR_2026-09-11.pdf` | Policy 463, Automated License Plate Readers (ALPRs), 5 pp. Compared with the 2025/12/22 text (`Policy_463_ALPR_2025-12-23.pdf`), only § 463.2.1 and § 463.8 changed. § 463.8 is retitled "ALPR Data Sharing" and adds Approval Criteria, Denial Criteria, Periodic Review, Suspension or Termination and Documentation provisions for in-state network-sharing relationships. | https://www.cityofsanmateo.org/DocumentCenter/View/107284/Automated-License-Plate-Readers-ALPRs-Policy-463 | 2026/09/11 | 2026-09-22 11:39:28 PDT | 2026-10-25 | `16de735ecd841a2a7e4fd8563422f73842b9a807d9cc4710cd4f4c8a03bc2d83` |
| `SOP_205_ALPR_2026-09-21.pdf` | Procedure 205, Automated License Plate Reader Operating Procedure, 4 pp. Replaced the 2026/03/06 text (`SOP_205_ALPR_2026-03-06.pdf`) at the same URL. § 205.5 now says audits "should be completed monthly" and go to the Chief of Police; the Vigilant/Motorola VehicleManager paragraph is removed. | https://www.cityofsanmateo.org/DocumentCenter/View/102451/Automated-License-Plate-Reader-Operating-Procedure | 2026/09/21 | 2026-09-22 11:33:54 PDT | 2026-10-25 | `2587add7186984ae5ed6c41e0142a4151b87c5f5b29c2af2b8333ccade5a62c9` |

## SMPD Policy Manual (full)

The whole Lexipol manual, fetched with plain curl from the City's DocumentCenter. The City replaces it in place at the
same id, so the SHA-256 identifies the edition. The date in the filename is the Lexipol copyright date in the footer.

| File | Document | Source URL | Lexipol date | PDF CreationDate | Fetched | SHA-256 |
|---|---|---|---|---|---|---|
| `Policy_Manual_2026-09-28.pdf` | San Mateo Police Department Policy Manual, 920 pp. Policy 463 (ALPRs) begins on p. 489. Policy 809, Records Maintenance and Release, begins on p. 646; § 809.9 Security Breaches (notice of a breach, form and manner of notice) is on pp. 651–652. | https://www.cityofsanmateo.org/DocumentCenter/View/79089/San-Mateo-PD-Policy-Manual | 2026/09/28 | 2026-09-28 19:10:59 -05:00 | 2026-09-30 | `499c1ab41f0c459a968964d6028b09ef404a7c4212b9253b96b0ebc75886e883` |

Notes:
- By 2026-12-04 the same URL served a 932-page edition stamped 2026/11/19 (SHA-256 `9d6e8d53…`). In that edition
  809 is a different policy and Security Breaches is § 805.9, with the same text.
- The Wayback Machine has no copy of the 2026/09/28 edition. Its 2026 captures of this URL are from 2026-02-13,
  2026-04-03, 2026-06-08 (edition stamped 2026/05/21, 907 pp; Security Breaches is § 810.9 there, with the same text)
  and 2026-12-02 (the 2026/11/19 edition).
