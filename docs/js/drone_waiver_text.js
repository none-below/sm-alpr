// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Text of the two records requests on docs/drone_waiver_request.html.
// No DOM here, so scripts/verify_drone_waiver_text.js can check every agency.

(function (root) {
  "use strict";

  // What each state calls its public records law.
  const LAWS = {
    AL: "Alabama's public records law", AK: "the Alaska Public Records Act", AZ: "Arizona's public records law",
    AR: "the Arkansas Freedom of Information Act", CA: "the California Public Records Act", CO: "Colorado's open records laws",
    CT: "the Connecticut Freedom of Information Act", DE: "the Delaware Freedom of Information Act",
    DC: "the D.C. Freedom of Information Act", FL: "Florida's public records law (Chapter 119)", GA: "the Georgia Open Records Act",
    HI: "Hawaii's Uniform Information Practices Act", ID: "the Idaho Public Records Act", IL: "the Illinois Freedom of Information Act",
    IN: "Indiana's Access to Public Records Act", IA: "Iowa's open records law", KS: "the Kansas Open Records Act",
    KY: "the Kentucky Open Records Act", LA: "Louisiana's public records law", ME: "Maine's Freedom of Access Act",
    MD: "the Maryland Public Information Act", MA: "the Massachusetts public records law", MI: "the Michigan Freedom of Information Act",
    MN: "the Minnesota Government Data Practices Act", MS: "the Mississippi Public Records Act", MO: "Missouri's Sunshine Law",
    MT: "Montana's public records law", NE: "Nebraska's public records law", NV: "the Nevada Public Records Act",
    NH: "New Hampshire's Right-to-Know Law", NJ: "New Jersey's Open Public Records Act", NM: "New Mexico's Inspection of Public Records Act",
    NY: "New York's Freedom of Information Law", NC: "North Carolina's public records law", ND: "North Dakota's open records law",
    OH: "the Ohio Public Records Act", OK: "the Oklahoma Open Records Act", OR: "Oregon's public records law",
    PA: "Pennsylvania's Right-to-Know Law", RI: "Rhode Island's Access to Public Records Act",
    SC: "the South Carolina Freedom of Information Act", SD: "South Dakota's public records law", TN: "the Tennessee Public Records Act",
    TX: "the Texas Public Information Act", UT: "Utah's Government Records Access and Management Act", VT: "Vermont's public records law",
    VA: "the Virginia Freedom of Information Act", WA: "the Washington Public Records Act", WV: "the West Virginia Freedom of Information Act",
    WI: "Wisconsin's public records law", WY: "the Wyoming Public Records Act",
  };
  const FEDERAL_LAW = "the federal Freedom of Information Act (5 U.S.C. § 552)";
  const FEDERAL = /^(U\.?S\.? |United States |Federal (Air Marshal|Bureau|Emergency)|Naval |National (Geospatial|Nuclear)|Drug Enforcement Admin|Dept of Energy|Department of the Army|Tennessee Valley Authority)|\bUS Army\b|\bFort Bragg\b/i;
  const TRIBAL = /\b(Trib(e|al)|Indian Nation|Creek Nation|Meskwaki Nation|Band of)\b/i;

  // Which kind of records law applies, from the agency's name.
  const kind = (a) => (FEDERAL.test(a.name) ? "federal" : TRIBAL.test(a.name) ? "tribal" : "state");

  function lawFor(a) {
    const k = kind(a);
    if (k === "federal") return FEDERAL_LAW;
    return k === "state" ? LAWS[a.state] || "" : "";
  }

  function prettyDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    if (!m) return "";
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
      .toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  }

  const CLOSE = "Please provide the records electronically, in their native format where there is one. If you withhold any record or part of one, please identify the legal authority for each withholding. If there is a charge, please tell me the amount before doing the work.";

  // Most records staff have never seen these documents, so each item says what one
  // might look like. HINTS keeps the examples from being read as limits.
  // Sources, checked 2026-12-25: every waiver on the FAA list names this address
  // for near-miss reports; faa.gov gives it for waiver applications (Form 7711-2)
  // and the phone number for SGI; FAA certificates give the NOTAM number.
  const FAA_EMAIL = "9-AVS-AFS-750-91.113Waivers@faa.gov";
  const HINTS = "The examples show what each record might look like. They don't limit the request, so please include any record that fits an item, in whatever form it's kept. The person who runs the drone program will probably recognize most of these.";

  function sign(f) {
    return ["Thank you,", [f.name || "[YOUR NAME]", f.contact].filter(Boolean).join("\n")];
  }

  const opening = (f) => ({
    agency: (f.agency || "").replace(/^the\s+/i, "") || "[AGENCY]",
    law: f.law || "[YOUR STATE'S PUBLIC RECORDS LAW]",
  });

  // f: agency, law, name, contact. w: {number} or null. c: its conditions or null.
  function requestA(f, w, c) {
    const { agency, law } = opening(f);
    const under = (k) => `under Special Provision ${c[k].sp} of that waiver`;
    const cite = w && c;
    const items = [
      `Each FAA certificate of waiver or authorization (FAA Form 7711-1) and each other FAA airspace authorization the agency has held for drone operations, current or expired, including attachments and operating-area maps.${cite ? ` This includes any separate authorization obtained under Special Provision ${c.grid.sp} of Waiver No. ${w.number}, which would be a different document from the waiver itself.` : ""} For example, a PDF titled "Certificate of Waiver or Authorization" or "Certificate of Authorization", often with a number ending in COA, or an approval from the FAA's DroneZone website.`,
      `The application submitted to the FAA for each record in item 1. For example, FAA Form 7711-2 and the email that sent it to ${FAA_EMAIL}, or a printout from the FAA's online application system (CAPS).`,
    ];
    if (cite && c.pilots) items.push(`The current list of pilots kept ${under("pilots")}. For example, a spreadsheet, a roster, or a screenshot from the drone software.`);
    if (cite && c.drones) items.push(`The current list of drones, by registration number, kept ${under("drones")}. For example, a spreadsheet, an equipment inventory, or FAA registration certificates.`);
    if (cite && c.time) items.push(`The record of flight times kept ${under("time")}, including the monthly totals. For example, a flight log, a spreadsheet, or a report from the drone software.`);
    if (cite && c.report) items.push(`Each report or log entry made ${under("report")} about a drone coming within 500 feet of an occupied aircraft, or about a loss of control. For example, an email to ${FAA_EMAIL}, or a note in a flight log.`);
    items.push("The airspace and geofence settings currently in effect for the agency's drones and docks, including any that apply FAA facility-map altitudes. For example, an export or screenshots of the settings pages in the drone software.");
    return [
      `Under ${law}, I request the following records about drone operations by the ${agency}.`, HINTS,
      ...items.map((t, i) => `${i + 1}. ${t}`), CLOSE, ...sign(f),
    ].join("\n\n");
  }

  // day: ISO date of the flights. ids: flight IDs from that day, if any.
  function requestB(f, day, ids) {
    const { agency, law } = opening(f);
    const on = prettyDate(day) || "[DATE]";
    const known = (ids || "").split(/[\s,;]+/).filter(Boolean);
    const out = [
      `Under ${law}, I request the following records about every drone flight by the ${agency} on ${on}.${known.length ? ` The agency's published flight list includes ${known.length === 1 ? "this flight" : "these flights"}: ${known.join("; ")}.` : ""}`,
      HINTS,
      "1. The flight log for each flight, including timestamped position and altitude, in its native electronic format. For example, a file exported from the drone software.",
      "2. Each notification the agency sent to an air traffic control facility or any other FAA office about any of these flights, and any reply. For example, an email or text to an airport control tower, or a note of a phone call in a flight log or dispatch record.",
      "3. Each Special Governmental Interest (SGI) request the agency submitted to the FAA for any of these flights, and the FAA's response. An SGI is an emergency approval. For example, an online form, an email, notes of a call to the FAA's System Operations Support Center (202-267-8276), or the approval that came back.",
      `4. Each NOTAM request the agency made for drone operations on ${on}, and the NOTAM issued in response. A NOTAM is a public notice to pilots. For example, a confirmation from Flight Service, or notes of a call to 1-877-487-6867.`,
    ];
    return [...out, CLOSE, ...sign(f)].join("\n\n");
  }

  root.DroneWaiverText = { LAWS, kind, lawFor, prettyDate, requestA, requestB };
})(typeof window !== "undefined" ? window : globalThis);
