#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Generates a few thousand emails from docs/js/ab481_concern_text.js and
// checks the text a sender would paste: no leftover grammar tokens or
// [PLACEHOLDERS], no doubled words or broken punctuation, no ambiguous
// "the 2026 report", no sign-off without a name, and bold headings in the
// rich-text copy whenever the plain text has them. Exits 1 on any problem.
// Run by tests/test_ab481_grammar.py.

"use strict";
const path = require("path");
require(path.join(__dirname, "..", "docs", "js", "ab481_concern_text.js"));
const T = globalThis.AB481Text;

const FULL = { AGENCY: "Springfield Police Department", BODY: "city council", PLACE: "Springfield", DATE: "December 18, 2026", YEAR: "2026", NAME: "Pat Example", CONTACT: "" };
const BLANK = { AGENCY: "", BODY: "", PLACE: "", DATE: "December 18, 2026", YEAR: "2026", NAME: "", CONTACT: "" };
const SHERIFF = { AGENCY: "Springfield County Sheriff's Office", BODY: "", PLACE: "", DATE: "December 18, 2026", YEAR: "2026", NAME: "Pat", CONTACT: "pat@example.com" };
// Plus every agency the finder can fill in: the Bay Area directory and the
// rest of the state.
const DIR = { agencies: ["ab481_directory.json", "ab481_statewide.json"]
  .flatMap((f) => require(path.join(__dirname, "..", "docs", "data", f)).agencies) };
const REAL = DIR.agencies.map((a) => ({ AGENCY: a.name, BODY: a.body, PLACE: a.place, DATE: "December 18, 2026", YEAR: "2026", NAME: "Pat", CONTACT: "" }));
const FORMS = [FULL, BLANK, SHERIFF, ...REAL];
const ASK_IDS = T.ASKS.map((a) => a.id);

const CHECKS = [
  ["leftover token", (t) => /[{}<>$\u0001\u0002]|@[A-Z]|\| /.test(t.replace("pat@example.com", ""))],
  ["possessive after s", (t) => /s's\b/.test(t)],
  ["parenthesis in a name", (t) => /\)'s\b/.test(t)],
  ["'last year' (wrong year from a December email)", (t) => /last year/i.test(t)],
  ["a/an", (t) => /\ba (?!one\b)[aeio]|\bA (?!one\b)[aeio]|\ban [bcdfgjklmnpqrstvwxyz]/.test(t)],
  ["'who else have'", (t) => /who else have\b/.test(t)],
  ["'I have also'", (t) => /\bI have also\b/.test(t)],
  ["double possessive", (t) => /'s [A-Z][a-z]+'s\b/.test(t)],
  ["question ending in a period", (t) => /(^|[.!?]\s)(Could|Would|Can|Will) you [^.?!]*\./m.test(t)],
  ["'about this equipment' after 'This is'", (t) => /This is about this\b/.test(t)],
  ["date without a comma after the year", (t) => /\b[A-Z][a-z]+ \d{1,2}, \d{4} [a-z]/.test(t)],
  ["'removed of'", (t) => /\b(removed|struck) of\b/.test(t)],
  ["'like to know whether ..., and point to'", (t) => /like to know whether[^.]*, and point to/.test(t)],
  ["department name without 'the'", (t) => /(used by|equipment) (?!the\b)[A-Z][^.,\n]*\b(Department|Office)\b/.test(t)],
  ["report year named too often", (t) => (t.match(/cover(ing|s) 20\d\d/g) || []).length > 3],
  ["residency claim", (t) => /where I live|my neighborhood|my community|my neighbors|our backyards|people who live here/i.test(t)],
  ["placeholder", (t) => /\[[^\]\n]*\]/.test(t)],
  ["doubled word", (t) => /\b(\w+) \1\b/i.test(t.replace(/\bhad had\b/gi, ""))],
  ["punctuation", (t) => /\.\.|(?<!\n) ,|,,|,[.?!:;]|[.?!;:],|[a-z]\. [a-z]/.test(t)],
  ["'belong kept/saved/reserved'", (t) => /\bbelong (kept|saved|reserved)\b/.test(t)],
  ["bad article", (t) => /\bthe the\b|Dear the |To the the /i.test(t)],
  ["law twice", (t) => /AB 481\. (Under|By) AB 481/.test(t)],
  // The NOT_OFFICER sentence, in any of its wordings.
  ["no 'not about an officer' line", (t) => !/(, not (a complaint|the conduct|any (individual )?officer)|(isn't|is not) a complaint (about|against))/.test(t)],
  ["no Government Code named", (t) => /\d{4}\(/.test(t) && !/Gov(\.|ernment) Code/.test(t)],
  ["ambiguous year", (t) => /\bthe 20\d\d (report|annual|military|AB 481 report)/i.test(t)],
];

const N = Math.max(Number(process.argv[2] || 3000), FORMS.length * 4);
const problems = [];
for (let i = 0; i < N; i++) {
  const seed = "t" + i;
  const rng = T.rngFor(seed, "pick");
  const asks = T.shuffleBy(ASK_IDS.slice(), rng).slice(0, 1 + Math.floor(rng() * ASK_IDS.length));
  const worries = T.WORRIES.map((_, k) => k).filter(() => rng() < 0.35);
  const own = rng() < 0.2 ? "I don't like drones over my street." : "";
  const fields = FORMS[i % FORMS.length];
  const out = T.compose(seed, fields, { worries, own, asks }, "s" + i);
  const text = out.subject + "\n" + out.body;
  for (const [name, bad] of CHECKS) if (bad(text)) problems.push([name, seed, text]);
  if (!fields.NAME && /\n(Thank you|Thanks|Sincerely|Regards|Best|Respectfully|With thanks)[^\n]*,\n/.test(out.body)) problems.push(["sign-off without name", seed, out.body]);
  if (out.layout.label !== "none" && asks.length && !/<b>/.test(T.toHtml(out.body))) problems.push(["no bold heading in HTML", seed, out.body]);
}

// Ticking one more request must not reorder the ones already there.
for (let i = 0; i < 300; i++) {
  const seed = "o" + i;
  const ids = T.shuffleBy(ASK_IDS.slice(), T.rngFor(seed, "p"));
  const k = 2 + (i % 6);
  const firstLines = (asks) => T.compose(seed, FULL, { worries: [0, 1], own: "", asks }, "s").body;
  const before = firstLines(ids.slice(0, k));
  const after = firstLines(ids.slice(0, k + 1));
  const order = (body) => ids.slice(0, k).map((id) => body.indexOf(T.compose(seed, FULL, { worries: [], own: "", asks: [id] }, "s").preview(id).slice(0, 40))).join(",");
  const pos = (body) => ids.slice(0, k).map((id) => [id, body.indexOf(T.compose(seed, FULL, { worries: [], own: "", asks: [id] }, "s").preview(id).slice(0, 40))]).sort((x, y) => x[1] - y[1]).map((x) => x[0]).join(",");
  if (pos(before) !== pos(after)) problems.push(["ticking reorders", seed, pos(before) + " -> " + pos(after)]);
}
// With no requests, the concerns can't refer to "those requests".
for (let i = 0; i < 400; i++) {
  const out = T.compose("r" + i, FULL, { worries: [0, 3], own: "", asks: [] }, "r" + i);
  if (/those requests|of my own/i.test(out.body)) problems.push(["worries-only email mentions requests", "r" + i, out.body]);
}
// With one request, nothing may speak of several.
for (let i = 0; i < 600; i++) {
  const id = ASK_IDS[i % ASK_IDS.length];
  const out = T.compose("q" + i, FULL, { worries: [i % 7], own: i % 3 ? "" : "I don't like it.", asks: [id] }, "q" + i);
  if (/\b(a few|some|my|the|these|those|specific) requests\b|requests (are|for the)\b|things I'd like the report/i.test(out.body)) problems.push(["one request spoken of as several", "q" + i, out.body]);
}
// The sender's own words come through exactly as typed, whatever is ticked.
for (let i = 0; i < 300; i++) {
  const own = "My requests and those requests are still open, and these requests too.";
  const asks = ASK_IDS.slice(0, i % 3);
  const out = T.compose("w" + i, FULL, { worries: [], own, asks }, "w" + i);
  if (!out.body.includes(own)) problems.push(["own words rewritten", "w" + i, out.body]);
}
// With no requests, the closing doesn't point at "the requests above".
for (let i = 0; i < 400; i++) {
  const out = T.compose("z" + i, FULL, { worries: [i % 7], own: "", asks: [] }, "z" + i);
  if (/requests/i.test(out.body)) problems.push(["no requests, but the email mentions requests", "z" + i, out.body]);
}
// One concern and no requests: the closing speaks of one concern.
for (let i = 0; i < 400; i++) {
  const one = i % 2 ? { worries: [i % 7], own: "" } : { worries: [], own: "I don't like it." };
  const out = T.compose("x" + i, FULL, { ...one, asks: [] }, "x" + i);
  if (/\b(the concerns above|my concerns|these concerns|those concerns)\b/.test(out.body.replace(one.own || "\u0000", ""))) problems.push(["one concern spoken of as several", "x" + i, out.body]);
}
// Year-end subjects only from October on.
for (let i = 0; i < 400; i++) {
  const out = T.compose("y" + i, { ...FULL, DATE: "March 3, 2027", YEAR: "2027" }, { worries: [], own: "", asks: ["drones"] }, "y" + i);
  if (/year.end|December 31/i.test(out.subject)) problems.push(["year-end subject in March", "y" + i, out.subject]);
}

// Retyping the Department field: the picked addresses stay only for the
// same department. No two directory departments may pass for each other,
// every name must pass for itself, and the hand cases below hold.
{
  const names = DIR.agencies.map((a) => a.name);
  for (const a of names) {
    if (!T.sameDepartment(a, a)) problems.push(["name doesn't match itself", a, a]);
    for (const b of names) if (a !== b && T.sameDepartment(a, b)) problems.push(["other department keeps addresses", a, b]);
  }
  const keep = [
    ["San Mateo Police Department", "San Mateo Police Dept."], ["Hayward Police Department", "Hayward PD"],
    ["San Mateo Police Department", "San Mateo Police D"], ["BART Police Department", "BART PD"],
    ["Los Gatos/Monte Sereno Police Department", "Los Gatos Police Department"],
    ["San Mateo County Sheriff's Office", "San Mateo County"], ["Napa County Sheriff's Office", "Napa"],
    ["San Francisco Sheriff's Office", "San Francisco County Sheriff"],
    ["Foothill-De Anza Community College District Police Department", "Foothill-De Anza Police"],
    ["Central Marin Police Authority", "Central Marin Police"], ["Sunnyvale Department of Public Safety", "Sunnyvale DPS"],
    ["Rohnert Park Department of Public Safety", "Rohnert Park Police"], ["Broadmoor Police Protection District", "Broadmoor Police"],
    ["St. Helena Police Department", "Saint Helena Police Department"],
  ];
  const clear = [
    ["San Mateo Police Department", "San Jose Police Department"], ["Palo Alto Police Department", "East Palo Alto Police Department"],
    ["Santa Clara Police Department", "Santa Rosa Police Department"], ["Berkeley Police Department", "UC Berkeley Police Department"],
    ["San Mateo Police Department", "San Mateo County Sheriff's Office"], ["San Mateo Police Department", ""],
    ["Napa Police Department", "Napa County"], ["Alameda Police Department", "Alameda County"],
    ["San Mateo Police Department", "San Mateo County SO"], ["Santa Clara Police Department", "Santa Clara County"],
    ["San Francisco Police Department", "San Francisco Sheriff"], ["Alameda Police Department", "Alameda County District Attorney"],
    ["Kingsburg Police Department", "King City Police Department"], ["Coronado Police Department", "Corona Police Department"],
  ];
  for (const [a, b] of keep) if (!T.sameDepartment(a, b)) problems.push(["small edit clears addresses", a, b]);
  for (const [a, b] of clear) if (T.sameDepartment(a, b)) problems.push(["other department keeps addresses", a, b]);
}

for (const [name, seed, text] of problems.slice(0, 10)) {
  console.error(`${name} (seed ${seed}):\n${text.slice(0, 600)}\n---`);
}
console.log(`${N} emails, ${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
