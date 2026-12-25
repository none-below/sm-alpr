#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Builds both records requests from docs/js/drone_waiver_text.js for every
// agency and waiver in docs/data/faa_waivers.json and checks the text a
// requester would paste: no blanks once the form is filled, items numbered in
// order, every "Item N rests on" pointing at the right item, and the quotes and
// waiver number carried over. Exits 1 on any problem.
// Run by tests/test_drone_waiver_request.py.

"use strict";
const path = require("path");
require(path.join(__dirname, "..", "docs", "js", "drone_waiver_text.js"));
const T = globalThis.DroneWaiverText;
const doc = require(path.join(__dirname, "..", "docs", "data", "faa_waivers.json"));

const problems = [];
const bad = (who, what) => problems.push(`${who}: ${what}`);
const ME = { name: "Pat Example", contact: "pat@example.com" };
let made = 0;

function common(who, text, blanksOk) {
  made += 1;
  if (/undefined|null|NaN/.test(text)) bad(who, "leftover value");
  if (!blanksOk && /\[[A-Z]/.test(text)) bad(who, `unfilled blank ${/\[[A-Z][^\]]*\]/.exec(text)}`);
  if (/ {2}|\b(the|of|by) \1\b|\.\.(?!\.)(?<!\.\.\.)|""/i.test(text)) bad(who, "doubled word, space or punctuation");
  const items = [...text.matchAll(/^(\d+)\. (.*)$/gm)];
  items.forEach((m, i) => { if (Number(m[1]) !== i + 1) bad(who, `item ${m[1]} out of order`); });
  for (const m of text.matchAll(/^Item (\d+) rests on/gm)) if (Number(m[1]) > items.length) bad(who, `no item ${m[1]}`);
  return items.map((m) => m[2]);
}

for (const a of doc.agencies) {
  const law = T.lawFor(a) || "the applicable public records law";
  if (T.kind(a) === "state" && !T.lawFor(a) && !["PR", "GU", "VI", "MP", "AS"].includes(a.state)) bad(a.name, `no law for ${a.state}`);
  const f = { agency: a.name, law, ...ME };
  for (const w of a.waivers) {
    const who = `${a.name} ${w.number}`;
    const c = w.conditions === null ? null : doc.conditions[w.conditions];
    const A = T.requestA(f, w, c);
    const items = common(`${who} A`, A);
    if (c) {
      if (!A.includes(`Special Provision ${c.grid.sp} of Waiver No. ${w.number}: "${c.grid.q}"`)) bad(who, "ceiling condition not quoted");
      for (const [k, word] of [["pilots", "list of pilots"], ["drones", "list of drones"], ["time", "flight times"]]) {
        if (!c[k]) continue;
        const n = items.findIndex((t) => t.includes(word)) + 1;
        if (!n || !A.includes(`Item ${n} rests on Special Provision ${c[k].sp}: "${c[k].q}"`)) bad(who, `${k} item and condition don't line up`);
      }
    }
    const on = T.waiverOn(a.waivers, w.issued);
    const B = T.requestB(f, w.issued, "", on, on && on.conditions !== null ? doc.conditions[on.conditions] : null);
    common(`${who} B`, B);
    if (!B.includes(T.prettyDate(w.issued))) bad(who, "date missing");
  }
}

// A quote cut off partway through a list ("..., or d") or on a joining word.
doc.conditions.forEach((c, i) => {
  for (const k of ["grid", "pilots", "drones", "time"]) {
    if (c[k] && /(\b[a-z]|[,;:]|\b(or|and|the|of|to|for))$/.test(c[k].q)) bad(`condition set ${i}`, `${k} quote is cut off: ...${c[k].q.slice(-40)}`);
  }
});

// Blank form, unlisted agency, and a date before any waiver.
common("blank A", T.requestA({}, null, null), true);
common("blank B", T.requestB({}, "", "", null, null), true);
common("unlisted A", T.requestA({ agency: "The Springfield Police Department", law: "the Ohio Public Records Act", ...ME }, null, null));
const ids = T.requestB({ agency: "Springfield Police Department", law: "the Ohio Public Records Act", ...ME }, "2026-11-13", "aaa, bbb\nccc", null, null);
common("ids B", ids);
if (!ids.includes("these flights: aaa; bbb; ccc.")) bad("ids B", "flight IDs not listed");
if (T.waiverOn([{ issued: "2026-05-01" }, { issued: "2025-05-01" }], "2025-12-31").issued !== "2025-05-01") bad("waiverOn", "picked a later waiver");
if (T.waiverOn([{ issued: "2026-05-01" }], "2025-12-31") !== null) bad("waiverOn", "picked a waiver not yet issued");
if (T.waiverOn([{ issued: "2022-05-01", expires: "2026-05-31" }], "2026-06-01") !== null) bad("waiverOn", "picked an expired waiver");
if (!T.waiverOn([{ issued: "2022-05-01", expires: "2026-05-31" }], "2026-05-31")) bad("waiverOn", "missed a waiver on its last day");

if (problems.length) {
  console.error(`${problems.length} problems\n${problems.slice(0, 40).join("\n")}`);
  process.exit(1);
}
console.log(`${made} requests for ${doc.agencies.length} agencies, no problems`);
