#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Builds both records requests from docs/js/drone_waiver_text.js for every
// agency and waiver in docs/data/faa_waivers.json and checks the text a
// requester would paste: no blanks once the form is filled, items numbered in
// order, each item citing the right waiver condition and giving an example of the
// record, and no argument about what an answer would mean. Exits 1 on any problem.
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
  for (const m of items) if (!m[2].includes("For example, ")) bad(who, `item ${m[1]} has no example`);
  if (!text.includes("They don't limit the request")) bad(who, "examples could be read as limits");
  if (/rests on|would mean/.test(text)) bad(who, "argues instead of asking");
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
      if (!items[0].includes(`Special Provision ${c.grid.sp} of Waiver No. ${w.number}`)) bad(who, "ceiling condition not cited in item 1");
      for (const [k, word] of [["pilots", "list of pilots"], ["drones", "list of drones"], ["time", "record of flight times"], ["report", "within 500 feet"]]) {
        const item = items.find((t) => t.includes(word));
        if (Boolean(c[k]) !== Boolean(item)) bad(who, `${k} item doesn't match the waiver`);
        else if (item && !item.includes(`Special Provision ${c[k].sp} of that waiver`)) bad(who, `${k} item cites the wrong condition`);
      }
    } else if (/Special Provision|Waiver No\./.test(A)) bad(who, "cites a condition we didn't read");
    const B = T.requestB(f, w.issued, "");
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

// Blank form, unlisted agency, and flight IDs.
common("blank A", T.requestA({}, null, null), true);
common("blank B", T.requestB({}, "", ""), true);
common("unlisted A", T.requestA({ agency: "The Springfield Police Department", law: "the Ohio Public Records Act", ...ME }, null, null));
const ids = T.requestB({ agency: "Springfield Police Department", law: "the Ohio Public Records Act", ...ME }, "2026-11-13", "aaa, bbb\nccc");
common("ids B", ids);
if (!ids.includes("these flights: aaa; bbb; ccc.")) bad("ids B", "flight IDs not listed");

if (problems.length) {
  console.error(`${problems.length} problems\n${problems.slice(0, 40).join("\n")}`);
  process.exit(1);
}
console.log(`${made} requests for ${doc.agencies.length} agencies, no problems`);
