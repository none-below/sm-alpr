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

  // The newest waiver in force on a date. `waivers` is newest first.
  const waiverOn = (waivers, iso) => waivers.find((w) => w.issued <= iso && !(w.expires && w.expires < iso)) || null;

  const NONE = (what) => `A "no responsive records" answer would mean ${what}.`;
  const CLOSE = "Please provide the records electronically, in their native format where there is one. If you withhold any record or part of one, please identify the legal authority for each withholding. If there is a charge, please tell me the amount before doing the work.";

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
    const items = [
      "Each FAA certificate of waiver or authorization (FAA Form 7711-1) and each other FAA airspace authorization the agency has held for drone operations, current or expired, including attachments and operating-area maps.",
      "The application submitted to the FAA for each record in item 1.",
    ];
    const why = [];
    const no = w && c ? `Waiver No. ${w.number}` : "";
    if (no) {
      why.push(`Item 1 rests on Special Provision ${c.grid.sp} of ${no}: "${c.grid.q}". If the only record produced for item 1 is the waiver itself, that would mean the agency holds no separate FAA authorization to fly above the published facility-map altitudes.`);
      const required = [
        ["pilots", `The current list of pilots used in operations under ${no}.`],
        ["drones", `The current list of drones, by registration number, used in operations under ${no}.`],
        ["time", `The record of flight times under ${no}, including the monthly totals.`],
      ];
      for (const [k, item] of required) {
        if (!c[k]) continue;
        items.push(item);
        why.push(`Item ${items.length} rests on Special Provision ${c[k].sp}: "${c[k].q}". ${NONE("this required record does not exist")}`);
      }
      if (c.report) items.push(`Each report or log entry made under Special Provision ${c.report.sp} of ${no} about a drone coming within 500 feet of an occupied aircraft, or about a loss of control.`);
    }
    items.push("The airspace and geofence settings currently in effect for the agency's drones and docks, including any that apply FAA facility-map altitudes (an export, screenshot, configuration record, or more than one).");
    return [
      `Under ${law}, I request the following records about drone operations by the ${agency}.`,
      ...items.map((t, i) => `${i + 1}. ${t}`), ...why, CLOSE, ...sign(f),
    ].join("\n\n");
  }

  // day: ISO date of the flights. w/c: the waiver in force that day, or null.
  function requestB(f, day, ids, w, c) {
    const { agency, law } = opening(f);
    const on = prettyDate(day) || "[DATE]";
    const known = (ids || "").split(/[\s,;]+/).filter(Boolean);
    const out = [
      `Under ${law}, I request the following records about every drone flight by the ${agency} on ${on}.${known.length ? ` The agency's published flight list includes ${known.length === 1 ? "this flight" : "these flights"}: ${known.join("; ")}.` : ""}`,
      "1. The flight log for each flight, including timestamped position and altitude, in its native electronic format.",
      "2. Each notification the agency sent to an air traffic control facility or any other FAA office about any of these flights, and any reply.",
      "3. Each Special Governmental Interest (SGI) request the agency submitted to the FAA for any of these flights, and the FAA's response.",
      `4. Each NOTAM request the agency made for drone operations on ${on}, and the NOTAM issued in response.`,
    ];
    if (w && c && c.sgi && prettyDate(day)) {
      out.push(`Item 3 rests on Special Provision ${c.sgi.sp} of Waiver No. ${w.number}, which sends emergency flights beyond the waiver's limits through the FAA's Special Governmental Interest process. ${NONE("the agency did not request that approval for any of these flights")}`);
    }
    return [...out, CLOSE, ...sign(f)].join("\n\n");
  }

  root.DroneWaiverText = { LAWS, kind, lawFor, prettyDate, waiverOn, requestA, requestB };
})(typeof window !== "undefined" ? window : globalThis);
