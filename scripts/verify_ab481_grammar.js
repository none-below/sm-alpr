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
const FORMS = [FULL, BLANK, SHERIFF];
const ASK_IDS = T.ASKS.map((a) => a.id);

const CHECKS = [
  ["leftover token", (t) => /[{}<>$]|@[A-Z]|\| /.test(t.replace("pat@example.com", ""))],
  ["placeholder", (t) => /\[[^\]\n]*\]/.test(t)],
  ["doubled word", (t) => /\b(\w+) \1\b/i.test(t.replace(/\b(had had|that that)\b/gi, ""))],
  ["punctuation", (t) => /\.\.|(?<!\n) ,|,,|[a-z]\. [a-z]/.test(t)],
  ["bad article", (t) => /\bthe the\b|Dear the |To the the /i.test(t)],
  ["law twice", (t) => /AB 481\. (Under|By) AB 481/.test(t)],
  // "officer time" comes from the cost wording, so it doesn't count.
  ["no 'not about an officer' line", (t) => !/\bofficer\b(?! time)/.test(t.replace(/officers?'? time/gi, ""))],
  ["ambiguous year", (t) => /\bthe 20\d\d (report|annual|military|AB 481 report)/i.test(t)],
];

const N = Number(process.argv[2] || 3000);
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

for (const [name, seed, text] of problems.slice(0, 10)) {
  console.error(`${name} (seed ${seed}):\n${text.slice(0, 600)}\n---`);
}
console.log(`${N} emails, ${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
