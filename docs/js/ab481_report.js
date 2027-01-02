// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Per-agency AB 481 (military equipment) report.
//
// URL: docs/ab481_report.html[?agency=<key>[&view=law[&show=all]]][#el-<element>]
//   no agency  the list of agencies on file
//   view=law   the statute word for word, with the findings as margin notes: only the parts
//              with something to report, or with show=all the whole law
//   compare=<policy version>  a posted policy beside the approved one, with what changed marked
//
// Loads docs/data/ab481/index.json, docs/data/ab481/<key>.json and, to compare two policies,
// docs/data/ab481/compare/<key>.<policy version>.json, all from scripts/build_ab481_report.py. Every count comes from those files; none is
// typed here.

(function () {
  "use strict";

  const esc = escapeHtml;
  const REPO = "https://github.com/none-below/sm-alpr/";
  const root = document.getElementById("report");

  // Written for a reader who has never heard of the law: "the approved list" is the list
  // of models in the policy the governing body approved (lawBox says so).
  const STATES = {
    approved: "On the approved list",
    over: "More than the number approved",
    dropped: "On an earlier approved list, not the one in force then",
    theirs: "On the approved list, but as a different agency's",
    not_approved: "Not on the approved list",
    unclear: "Can't tell if it's approved",
    unstated: "Can't tell if it's approved",
    before: "Before there was an approved list",
  };
  const WHO = { city_pd: "the Police Department", sheriff: "the Sheriff's Office" };
  // Outcome -> [dot color, mark, word]
  const OUTCOME = {
    met: ["green", "✓", "Yes"],
    partial: ["yellow", "~", "Partly"],
    incorrect: ["ring", "≠", "Done incorrectly"],
    not_met: ["red", "✕", "No"],
    not_found: ["red", "–", "Not found"],
    indeterminate: ["grey", "?", "Unclear"],
    not_due: ["grey", "·", "Not due yet"],
    only_planned: ["grey", "·", "Only planned"],
    not_applicable: ["grey", "·", "Doesn't apply"],
    not_assessed: ["grey", "·", "Not checked"],
  };
  // A flag is a warning sign, so "met" means the sign is there.
  const FLAG = {
    met: ["yellow", "!", "Found"],
    not_met: ["green", "✓", "Not found"],
  };
  const NONE = { tally: {}, color: "grey" };
  // Neither passed nor failed: the question doesn't apply, or the thing isn't due yet or hasn't been bought.
  const ASIDE = ["not_applicable", "not_due", "only_planned"];
  const MARK = { green: "✓", yellow: "~", ring: "≠", red: "✕", grey: "?" };
  const NOUN = {
    equipment_type: "models", acquisition_event: "times", approval_event: "approvals", policy_version: "versions",
    annual_report: "reports", renewal_event: "years", deployment: "uses", agency: "",
  };
  const SRC_WORD = {
    staff_report: "staff report", council_item: "staff report", minutes: "minutes", agenda: "agenda",
    annual_report: "annual report", ordinance: "ordinance", resolution: "resolution", policy: "policy",
    purchase_record: "price quote", web_capture: "saved web page", agency_page: "agency publication", flight_log: "flight log",
    faa_waiver: "FAA waiver", meeting_video: "meeting video", pra_response: "released record", contract: "contract", meeting_notice: "meeting notice",
    delivery_failure: "returned email",
  };
  const GRADE = {
    high: "Complete search", medium: "Full search", low: "Partial search",
  };

  function fmt(d) {
    const p = String(d || "").split("-").map(Number);
    if (p.length === 3) return `${p[1]}/${p[2]}/${p[0]}`;
    return p.length === 2 ? `${p[1]}/${p[0]}` : String(d || "");
  }
  // An order's day: "by 9/2025" if that's the latest it could be, "about 11/2024" if it's rough.
  const near = (x) => x.when || (["by", "about"].includes(x.date_basis) ? x.date_basis : "");
  const dated = (x) => `${near(x)} ${fmt(x.date)}`.trim();
  const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
  // Notes name the rubric decision or search behind them, for whoever edits the records.
  const note = (s) => esc(String(s).replace(/\s*\((?:decisions?\s[a-z_, ]+|search-[a-z0-9-]+)\)/g, ""));
  const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many || one + "s"}`;
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const who = () => WHO[A.agency.kind] || "the agency";
  const body = () => A.agency.governing_body.name;
  const LAW = "https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=GOV&sectionNum=";
  // Pointing at a cite shows the law's own words (IDX.law, from our copy of the statute).
  const lawLink = (cite) => link(`${LAW}${(cite.match(/70\d\d/) || ["7070"])[0]}.`, `Gov. Code ${cite}`, "",
    IDX.law[cite] ? ` data-tip="${esc(IDX.law[cite].join("\n"))}"` : "");
  // The law's own words, saying who the "governing body" is the first time it comes up.
  const quoteLaw = (el) => `“${el.statute.replace("governing body", `$& [the ${body()}]`)}”`;
  const explain = (el) => el.explain.replace(/\{body\}/g, body());
  // A report is known by the year in its title, or the year it covers when that's the same.
  const reportFor = (r) => (r.titled ? `titled ${r.titled}` : `for ${r.year}`);
  const covers = (r) => (r.period ? `covers ${fmt(r.period.from)} to ${fmt(r.period.to)}` : "");
  const list = (a) => (a.length < 3 ? a.join(" and ") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`);

  function link(url, text, title, data) {
    const u = safeUrl(url);
    if (!u) return esc(text);
    return `<a href="${esc(u)}" target="_blank" rel="noopener"${title ? ` title="${esc(title)}"` : ""}${data || ""}>${esc(text)}</a>`;
  }
  const dot = ([color, mark]) => `<span class="dot ${color}" aria-hidden="true">${mark}</span>`;
  const res = (o) => `<span class="res">${dot(o)}${esc(o[2])}</span>`;
  // One drone: a photo of the model when the record names one and we have a photo, else an
  // outline. The border and the badge both say whether it's on the approved list.
  const tile = (state, photo) =>
    `<span class="tile ${state}" aria-hidden="true">${photo ? `<img src="${esc(photo)}" alt="">` : '<svg class="outline"><use href="#drone"/></svg>'}<svg class="badge"><use href="#b-${state}"/></svg></span>`;

  // --- sources -------------------------------------------------------------
  let A, IDX, EL, PHOTO;

  // A video's url is its captions, which its quotes are checked against. Readers get the player.
  const at = (s, page) => (s.kind === "meeting_video" && /^\d+:\d\d:\d\d$/.test(page || "") ? page : "");
  function sourceUrl(s, page) {
    if (s.kind === "meeting_video" && (s.found_at || s.url)) {
      const t = at(s, page), player = s.found_at || s.url, tube = /youtu\.?be/.test(player);
      if (!t || !(tube || (s.found_at && /granicus\.com/.test(player)))) return player;
      const to = new URL(player);  // each kind of player has its own way to start at a time, and the address may already have one
      to.hash = ""; to.searchParams.delete("start");
      to.searchParams.set(tube ? "t" : "entrytime", t.split(":").reduce((a, n) => a * 60 + Number(n), 0) + (tube ? "s" : ""));
      return to.href;
    }
    if (s.url) {
      const pdf = /CompiledDocument|\.pdf($|\?)|DocumentCenter\/View/i.test(s.url);
      return pdf && Number.isInteger(page) && !/web\.archive\.org/.test(s.url) ? `${s.url}#page=${page}` : s.url;
    }
    return s.dataset ? `${REPO}${s.dataset.endsWith("/") ? "tree" : "blob"}/main/${s.dataset}` : "";
  }
  // cite: {source, page}; text defaults to the kind of document
  function cite(c, text, bare) {
    const s = c && A.sources[c.source];
    if (!s) return text ? esc(text) : "";
    const where = Number.isInteger(c.page) && !bare ? `, p. ${c.page}` : at(s, c.page) && !bare ? `, at ${c.page}` : "";
    const word = text || `${s.from_agency ? `${s.from_agency}'s ` : ""}${SRC_WORD[s.kind] || "source"}`;
    const date = s.date && !text ? ` ${fmt(s.date)}` : "";
    return link(sourceUrl(s, c.page), `${word}${date}${where}`, s.title, saved(c.source, c.page));
  }
  // Marks a link whose page we have a picture of, for the viewer to open in place.
  function saved(id, page) {
    const pages = (A.sources[id] || {}).pages;
    if (!pages || (Number.isInteger(page) && !pages[page])) return "";
    return ` data-doc="${esc(id)}"${Number.isInteger(page) ? ` data-page="${page}"` : ""}`;
  }

  // Each section lists the documents its data came from (A.sections, worked out by the
  // builder from the data itself).
  const byDate = (a, b) => (docDate(a) + a < docDate(b) + b ? -1 : 1);
  const docDate = (id) => (A.sources[id] || A.searches.find((x) => x.id === id)).date;
  const SECTION = {
    drones: "Drone counts", checks: "Main requirements", years: "Yearly reports", models: "Each model", policy: "Approved rules",
    meetings: "Meetings", flights: "Flights", all: "Everything we checked", searches: "Searches",
  };
  function docItem(id) {
    const s = A.sources[id];
    if (s) return `${fmt(s.date)}: ${link(sourceUrl(s), s.title, "", saved(id))}`;
    const q = A.searches.find((x) => x.id === id);
    return `${fmt(q.date)}: our search, <a href="#s-${esc(id)}">${esc(q.looking_for)}</a>`;
  }
  function sourcesFor(section) {
    const ids = (A.sections[section] || []).slice().sort(byDate);
    return ids.length ? `<details class="srcs"><summary>${plural(ids.length, "source")} for this section</summary><ul>${ids.map((id) => `<li>${docItem(id)}</li>`).join("")}</ul></details>` : "";
  }

  // --- drones --------------------------------------------------------------
  function unitTip(u) {
    const name = u.names.length ? (u.matched ? u.names[0] : u.names.join(" or ")) : "Model not named";
    const over = u.over || 0, rest = u.n - over;
    const lines = [`${name}${u.n ? ` ×${u.n}` : ""}`];
    if (!over) lines.push(STATES[u.state]);
    else lines.push(...(rest ? [`${rest}: ${STATES[u.state]}`] : []), `${over}: ${STATES.over}`);
    if (u.together) lines.push(`Counted together with other models: ${u.together} in all`);
    if (u.owner) lines.push(`Belongs to ${u.owner}`);
    if (u.as_written) lines.push(`As written: “${u.as_written}”`);
    return lines.join("\n");
  }
  function icons(units, named) {
    const order = { approved: 0, before: 1, dropped: 2, theirs: 3, unstated: 4, unclear: 5, not_approved: 6 };
    return `<div class="units${named ? " named" : ""}">${units.slice().sort((a, b) => order[a.state] - order[b.state]).map((u) => {
      const tip = unitTip(u), photo = u.models.length === 1 ? PHOTO[u.models[0]] : "";
      const label = named ? `<span class="cap">${esc(u.names.length ? u.names.join(" or ") : "Model not named")}</span>` : "";
      return `<span class="ug" tabindex="0" role="img" aria-label="${esc(tip.replace(/\n/g, ". "))}" data-tip="${esc(tip)}"><span class="tiles">${tile(u.state, photo).repeat((u.n || 1) - (u.over || 0))}${tile("over", photo).repeat(u.over || 0)}</span>${label}</span>`;
    }).join("")}</div>`;
  }

  // Whose the approved drones are, when every one of them is another agency's.
  function owner() {
    const names = [...new Set(A.fleet.approved.units.map((u) => u.owner || ""))];
    return names.length === 1 ? names[0] : "";
  }

  // A line with no quantity still means the agency has some, so the total is a minimum.
  const count = (p) => (p.uncounted ? (p.total ? `${p.total}+` : "?") : p.total);
  // The agency's own drones, where other agencies' are listed beside them (fleet.mixed).
  const own = (p) => p.own || p;
  function counts(p) {
    const n = (p.others || []).reduce((t, o) => ({ total: t.total + o.total, uncounted: t.uncounted + o.uncounted }), { total: 0, uncounted: 0 });
    return `${count(own(p))}${p.others && p.others.length ? `<div class="sub">plus ${count(n)} of other agencies'</div>` : ""}`;
  }

  function fleetSection() {
    const f = A.fleet;
    const latest = f.points.find((p) => p.id === f.latest);
    const approvals = f.points.filter((p) => p.what === "approval");
    if (!latest && !approvals.length) return "";
    const last = approvals[approvals.length - 1];
    // With other agencies' drones on the list too, this compares its own; theirs get a table.
    const mine = (p) => (f.mixed ? p.units.filter((u) => !u.owner) : p.units);
    const row = (what, src, p) =>
      `<div class="row"><div class="what">${what}<span class="src">${src}</span></div><div class="n">${count(own(p))}</div>${icons(mine(p), true)}</div>`;

    const rows = [];
    if (last) rows.push(row(`Approved by the ${esc(body())}`, cite(last.cite), f.approved));
    if (latest) rows.push(row(`Reported by ${esc(who())}`, `${reportFor(latest)}, ${cite(latest.cite)}`, latest));
    const wanted = latest && f.points.find((p) => p.what === "plans" && p.report === latest.id);
    if (wanted) rows.push(row("More it says it wants to buy", `same report, ${cite(wanted.cite)}`, wanted));
    if (f.later.length) {
      rows.push(row("More drones, not in that report", cite(f.later[0].cite),
        { units: f.later, total: f.later.reduce((t, u) => t + (u.n || 0), 0) }));
    }

    const all = [...f.approved.units, ...f.points.flatMap((p) => p.units)];
    const used = new Set(all.filter((u) => u.n !== u.over || !u.n).map((u) => u.state));
    const over = all.some((u) => u.over);
    if (over) used.add("over");
    if (used.has("unclear")) used.delete("unstated");  // same mark, same words
    const key = Object.keys(STATES).filter((s) => used.has(s)).map((s) => `<span>${tile(s)}${esc(STATES[s])}</span>`).join("");

    const mixed = latest ? latest.units.filter((u) => u.state === "unclear" && u.as_written) : [];
    const states = Object.fromEntries(A.models.map((m) => [m.id, m.state]));
    const notes = mixed.map((u) => {
      const yes = u.models.filter((m) => states[m] === "approved").map((m) => A.model_names[m]);
      const no = u.models.filter((m) => states[m] !== "approved").map((m) => A.model_names[m]);
      if (!yes.length || !no.length) return "";
      return `<p class="small muted">The report counts ${u.n} drones in one row, “${esc(u.as_written)}”. The ${esc(list(yes))} is on the approved list and the ${esc(list(no))} isn't, and the report doesn't say how many of each there are.${u.over ? ` Only ${u.n - u.over} could fit the number approved, so at least ${u.over} don't.` : ""}</p>`;
    }).join("");
    const theirs = owner() ? `<p>Every drone on the approved list belongs to ${esc(owner())}, not to ${esc(who())}. The rules list them because they could be used here.</p>` : "";
    const together = f.approved.together ? `<p class="small muted">The approved rules give one number, ${f.approved.total}, for these models together. They don't say how many of each.</p>` : "";
    const quantity = over ? `<p class="small muted">The approved rules have to state “the quantity sought” of each model (${lawLink("§ 7070(d)(1), (f)")}). The law doesn't say directly whether getting more of an approved model takes another vote.</p>` : "";

    return `<h2 id="drones">What was approved, and what they have</h2>
      <p class="statute">${esc(quoteLaw(EL.acquisition_after_approval))} <span class="nowrap">${lawLink("§ 7071(a)(1)(C)")}</span></p>
      ${theirs}<div class="compare">${rows.join("")}</div>${f.mixed ? othersTable(f, last, latest) : ""}
      <div class="key">${key}</div>${together}${notes}${quantity}${overTime(f)}${sourcesFor("drones")}`;
  }

  // Other agencies' drones that the approved list or the newest report names beside its own.
  function othersTable(f, last, latest) {
    const at = (p, o) => p && p.others.find((x) => x.owner === o);
    const owners = [...new Set([f.approved, latest].flatMap((p) => (p ? p.others.map((o) => o.owner) : [])))];
    if (!owners.length) return "";
    const cell = (p, o, none) => (at(p, o) ? `<strong>${count(at(p, o))}</strong>${icons(p.units.filter((u) => u.owner === o), true)}` : none);
    const said = f.own_reports || {}, told = Object.keys(said).length > 0;
    const pooled = [f.approved, latest].some((p) => p && p.units.some((u) => u.together));
    return `<h3>Other agencies' drones</h3>
      <p>Other police agencies bring their own drones here. The ${esc(body())} has to approve that too (${lawLink("§ 7071(a)(1)(D)")}).</p>
      <table class="others"><thead><tr><th>Whose</th><th>Approved list${last ? `<div class="sub">${cite(last.cite)}</div>` : ""}</th>${latest ? `<th>Yearly report ${reportFor(latest)}<div class="sub">${cite(latest.cite)}</div></th>` : ""}${told ? "<th>Their own newest report by then</th>" : ""}</tr></thead><tbody>${owners.map((o) =>
        `<tr><td>${esc(cap(o))}</td><td>${cell(f.approved, o, "Not on the list")}</td>${latest ? `<td>${cell(latest, o, "Not in the report")}</td>` : ""}${told ? `<td>${said[o] ? `<strong>${said[o].n}</strong><div class="sub">${cite(said[o].cite)}</div>` : ""}</td>` : ""}</tr>`).join("")}</tbody></table>${pooled ? `<p class="small muted">Where a row shows several models, the records give one number for all of them. They don't say how many of each.</p>` : ""}`;
  }

  function overTime(f) {
    if (f.points.length < 3) return "";
    const what = (p) => {
      const c = cite(p.cite);
      if (p.what === "approval") return `Approved by the ${esc(body())}<div class="sub">${c}</div>`;
      if (p.what === "report") return `Yearly report ${reportFor(p)}<div class="sub">${[c, covers(p)].filter(Boolean).join(", ")}</div>`;
      if (p.report) return `More it wanted to buy, same report<div class="sub">${c}</div>`;
      const scope = { part: "Counts one program only", unstated: "Doesn't say if this is every drone" }[p.covers];
      const fate = p.action ? `The item was ${IDX.fates[p.action]}` : "";
      return `${p.what === "plans" ? "Planned to buy" : "Said it had"}<div class="sub">${[c, scope, fate].filter(Boolean).join(". ")}${scope || fate ? "." : ""}</div>`;
    };
    const rows = f.points.map((p) => {
      const docks = p.docks.reduce((t, d) => t + (d.n || 0), 0);
      return `<tr><td class="date">${fmt(p.date)}</td><td class="what">${what(p)}</td><td class="icons">${icons(p.units)}${docks ? `<div class="sub">plus ${plural(docks, "launch dock")}</div>` : ""}</td><td class="num">${counts(p)}</td></tr>`;
    }).join("");
    return `<h3>The count over time</h3><table class="overtime"><thead><tr><th>Date</th><th>Record</th><th>Drones</th><th class="num">Count</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function lede() {
    const f = A.fleet, newest = f.points.find((p) => p.id === f.latest);
    const latest = newest && { ...newest, ...own(newest) }, approved = own(f.approved);
    const n = f.approved.units.filter((u) => !f.mixed || !u.owner).length, ruled = A.checks.policy_approved;
    if (!n) {
      if (!latest) return "";
      // Say nothing was approved only if that was checked.
      const ofIts = f.mixed && f.approved.units.length ? " of its own" : "";
      // A vote that can be read either way may have approved some of them, but no policy lists them.
      const none = !ruled || (ruled.tally.met && !f.mixed) ? ""
        : ruled.tally.partial ? ` No policy the ${body()} approved lists any${ofIts}.` : ` We found no record that the ${body()} approved any${ofIts}.`;
      return `<p class="lede">${esc(`${cap(who())}'s yearly report ${reportFor(latest)} lists ${plural(latest.total, "drone")}.${none}`)}</p>`;
    }
    const adopted = policyVotes().map((a) => a.adopted.slice(0, 4));
    const what = approved.uncounted ? plural(n, "drone model") : `${plural(approved.total, "drone")} of ${plural(n, "model")}`;
    let s = owner() ? `The ${body()}'s approved list has ${what}. All of them belong to ${owner()}, not to ${who()}.`
      : `${adopted.length === 1 ? `In ${adopted[0]}, the` : "The"} ${body()} approved ${what} for ${who()}.`;
    if (latest) {
      s += ` The latest yearly report, ${reportFor(latest)}, lists ${latest.uncounted ? "at least " : ""}${latest.total}${approved.uncounted ? " drones" : ""}${f.mixed ? " of its own" : ""}.`;
      const no = latest.tally.not_approved || 0, over = latest.tally.over || 0;
      const least = latest.tally.unclear || latest.tally.unstated ? "At least " : "";
      if (no) s += ` ${least}${no} of those are models the approval doesn't include${over ? `, and ${over} more are over the number approved` : ""}.`;
      else if (over) s += ` ${least}${over} of those ${over === 1 ? "is" : "are"} over the number approved.`;
      // One number for several models, some of them approved: how many of those it has isn't known.
      else if (latest.tally.unclear === latest.total && latest.units.every((u) => u.together) && latest.units.some((u) => u.state === "approved"))
        s += ` That is one number for ${plural(latest.units.length, "model")}, and ${latest.units.some((u) => u.state === "unclear") ? `the records don't settle whether the ${body()} approved all of them` : `the ${body()} approved only ${latest.units.filter((u) => u.state === "approved").length} of them`}.`;
      else if (latest.tally.unclear) s += ` For ${latest.tally.unclear} of those, the records don't settle whether the ${body()} approved the model.`;
      const old = latest.tally.dropped || 0;
      if (old) s += ` ${old} of those ${old === 1 ? "is a model" : "are models"} the list approved by then no longer had.`;
      const wanted = f.points.find((p) => p.what === "plans" && p.report === latest.id);
      if (wanted) s += ` It says ${who()} wants ${wanted.uncounted ? "at least " : ""}${wanted.total} more.`;
      if (f.mixed) {
        const listed = f.approved.others.map((o) => o.owner), extra = newest.others.filter((o) => !listed.includes(o.owner)).map((o) => o.owner);
        if (newest.others.length) s += ` The report also lists drones that belong to ${list(newest.others.map((o) => o.owner))}.`;
        if (extra.length) s += ` The approved list doesn't have ${list(extra.map((o) => `${o}'s`))}.`;
      }
    }
    // Drones of its own, for an agency whose approved list has only another agency's: what became of the last time it asked, unless it got drones since.
    const heard = owner() ? f.points.filter((p) => p.what === "plans" && !p.report && p.agenda && count(own(p))).sort((a, b) => a.agenda.localeCompare(b.agenda)) : [];
    const plan = heard.length && heard[heard.length - 1].action && !heard[heard.length - 1].since && heard.pop(), asked = plan && own(plan);
    if (plan) s += ` ${cap(who())} asked for ${asked.total ? (asked.uncounted ? "at least " : "") + asked.total : "drones"} of its own in ${fmt(plan.agenda.slice(0, 7))}, but the item was ${IDX.fates[plan.action]}${plan.action === "voted_down" ? "" : " before a vote"}.`;
    // Votes to buy that changed no policy (rubric decision purchase_vote).
    const states = Object.fromEntries(A.models.map((m) => [m.id, m.state]));
    const buys = A.approval_events.filter((e) => e.kind === "purchase").map((e) => (e.equipment_approved || []).map((x) => x.type).filter((t) => ["not_approved", "unclear"].includes(states[t]))).filter((ts) => ts.length);
    const ones = [...new Set(buys.flat())];
    // Other contracts the body voted for, of models its approval doesn't cover.
    const bought = A.timeline.flatMap((t) => t.purchases || [])
      .filter((p) => p.equipment.some((e) => states[e.type] === "not_approved" && !ones.includes(e.type))).length;
    if (bought) s += ` The ${body()} also voted for ${plural(bought, "contract")} that ${bought === 1 ? "pays" : "pay"} for some of those models, but we found no vote adding them to the approval.`;
    if (buys.length) s += ` The ${body()} voted ${buys.length === 1 ? "once" : `${buys.length} times`} to buy ${ones.length === 1 ? `the ${A.model_names[ones[0]]}` : "other models"}, but didn't add ${ones.length === 1 ? "it" : "them"} to its approved list.`;
    return `<p class="lede">${esc(s)}</p>`;
  }

  function lawBox() {
    const b = esc(body());
    return `<div class="short"><h2>The law in short</h2>
      <p>A California law called ${link(`${LAW}7070.`, "AB 481")} counts police drones as military equipment. It sets three steps:</p>
      <ol><li>Before an agency gets or uses a drone, the ${b} has to approve written rules that list that model. This page calls those models <strong>the approved list</strong>.</li>
      <li>Every year, the agency has to publish a report on what it has and how it was used, and hold a public meeting about it.</li>
      <li>Every year, the ${b} has to vote on whether to keep allowing it.</li></ol></div>`;
  }

  // --- checks --------------------------------------------------------------
  const outcomeOf = (el, o) => (el.tier === "flag" && FLAG[o]) || OUTCOME[o] || OUTCOME.not_assessed;

  // "Not due yet" is as of our last search. After the due date it only means nobody has looked since.
  const passed = (due) => due && due < iso(new Date());
  const stale = (o, r) => (r.outcome === "not_due" && passed((r.facts || {}).due) ? ["grey", "?", "Not checked since it came due"] : o);
  // check: one of A.checks. only: the kind of step, when there was just one and it wasn't a purchase.
  function tallyText(el, { tally, due, only }) {
    const all = Object.values(tally).reduce((a, b) => a + b, 0);
    if (!all) return OUTCOME.not_assessed[2];
    if (tally.not_applicable === all) return OUTCOME.not_applicable[2];
    const asked = all - ASIDE.reduce((n, k) => n + (tally[k] || 0), 0), total = asked || all;
    if (total === 1) {
      // Say which vote, since the policy may have been edited after it.
      const votes = A && el.grain === "approval_event" ? A.approval_events.filter((a) => a.adopted) : [];
      const answer = Object.keys(tally).find((k) => !ASIDE.includes(k)), late = tally.not_due && passed(due);
      if (!answer && late) return "Not checked since it came due";
      return outcomeOf(el, answer || Object.keys(tally)[0])[2] + (answer && tally.only_planned ? `, ${tally.only_planned} more only planned` : "") + (only === "quote" && answer !== "met" ? " (a price quote)" : "") + (votes.length === 1 ? ` (${fmt(votes[0].adopted)} vote)` : "") + (late ? `, ${tally.not_due} more not checked since it came due` : "");
    }
    const extra = [["partial", "partly"], ["incorrect", "done incorrectly"], ["indeterminate", "unclear"], ["not_found", "not found"]].filter(([k]) => tally[k]).map(([k, w]) => `${tally[k]} ${w}`);
    // These aren't part of the total, so they come after it.
    const beside = [["not_due", passed(due) ? "not checked since it came due" : "not due yet"], ["only_planned", "only planned"]]
      .filter(([k]) => tally[k]).map(([k, w]) => `${tally[k]}${asked ? " more" : ""} ${w}`);
    if (!asked) return beside.join(", ");
    if (extra.length && tally.not_met && el.tier !== "flag") extra.unshift(`${tally.not_met} no`);
    const word = el.tier === "flag" ? "found in " : "";
    return `${word}${tally.met || 0} of ${total} ${NOUN[el.grain] || "checks"}${extra.length ? ` (${extra.join(", ")})` : ""}${beside.length ? `, ${beside.join(", ")}` : ""}`;
  }

  function headlineSection() {
    const rows = IDX.headline.map((id) => {
      const el = EL[id], h = A.checks[id] || NONE;
      const rule = `${explain(el)}\nThe law says: ${quoteLaw(el)} (Gov. Code ${el.cite})`;
      return `<tr data-tip="${esc(rule)}"><td style="width:24px">${dot([h.color, MARK[h.color]])}</td><td><a href="#el-${esc(el.id)}" aria-description="${esc(rule)}">${esc(el.label)}</a></td>
        <td>${esc(tallyText(el, h))}</td><td class="sub law">${lawLink(el.cite)}</td></tr>`;
    }).join("");
    return `<h2 id="checks">Did they follow the law's steps?</h2>
      <table><thead><tr><th></th><th>Question</th><th>What the records show</th><th class="law">Law</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="small muted">Point to a question to see the rule, or select it to see the evidence. ${dot(["green", "✓"])} yes, ${dot(["yellow", "~"])} partly or not every time, ${dot(["ring", "≠"])} they did something, but not what the law says, ${dot(["red", "✕"])} no, ${dot(["grey", "?"])} the records we have don't say.</p>${sourcesFor("checks")}`;
  }

  // --- what's due next -----------------------------------------------------
  // The dates and the calendar text come from scripts/ab481_calendar.py. Only "today" is worked
  // out here, since the page is read long after it was built.
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const nextDay = (d) => { const [y, m, n] = d.split("-").map(Number); return iso(new Date(y, m - 1, n + 1)); };
  function googleUrl(e, details) {
    const day = (d) => d.replace(/-/g, "");
    return `https://calendar.google.com/calendar/render?${new URLSearchParams({ action: "TEMPLATE", text: e.title, dates: `${day(e.date)}/${day(nextDay(e.date))}`, details })}`;
  }

  function nextDates() {
    if (!A.next.length) return "";
    const today = iso(new Date());
    const what = {
      report: `Yearly report to the ${esc(body())}`,
      vote: `${esc(body())} vote on whether to keep the equipment`,
      meeting: "Public meeting about the yearly report",
    };
    const since = { report: "last report", renewal: "last vote", approval: "approved", release: "report public by" };
    const places = [A.agency.governing_body.agendas && link(A.agency.governing_body.agendas, `${body()} agendas`), A.agency.website && link(A.agency.website, `${who().replace(/^the /, "")} page`)].filter(Boolean);
    const look = places.length ? ` Look for one: ${places.join(", ")}.` : "";
    let ahead = 0;
    const rows = A.next.map((d) => {
      const from = `<div class="sub">${since[d.since]} ${cite(d.cite, fmt(d.last), true)}</div>`;
      const gone = d.due < today;
      let act;
      const posted = d.posted ? ` A newer report was public by ${cite(d.posted.cite, fmt(d.posted.date), true)}, but we found no record that it went to the ${esc(body())}.` : "";
      if (d.overdue) {
        const partly = d.partly ? ` The ${esc(body())} approved the yearly report on ${cite(d.partly.cite, fmt(d.partly.date), true)}, but didn't vote on renewing the approval itself. If that counts as the yearly vote, the next is due by ${fmt(d.partly.due)}.` : "";
        act = `${posted || partly || ` We found none through ${fmt(A.checked)}.`}${look}`;
      } else if (gone) {
        act = `We last checked on ${fmt(A.checked)}, so it may have happened since.${posted}${look}`;
      } else {
        ahead += 1;
        act = `${posted ? `${posted} ` : ""}Google Calendar: ${d.entries.filter((e) => e.date >= today).map((e) =>
          link(googleUrl(e, d.details), e.days_before ? `early reminder, ${fmt(e.date)}` : "due date", `${fmt(e.date)}: ${e.title}`)).join(" or ")}`;
      }
      const mark = d.overdue ? `<div>${res(d.partly ? ["yellow", "~", "May be overdue"] : ["red", "✕", "Overdue"])}</div>` : gone ? `<div>${res(["grey", "?", "Not checked since"])}</div>` : "";
      return `<tr><td>${what[d.duty]}</td><td>${mark}<span class="nowrap">${d.overdue ? "since " : ""}${fmt(d.due)}</span>${from}</td><td>${act}</td></tr>`;
    }).join("");
    const file = `data/ab481/${encodeURIComponent(A.agency.key)}.ics`;
    const feed = new URL(file, location.href);
    const all = ahead ? `<p class="small">For Apple Calendar or Outlook, <a href="${esc(file)}" download="${esc(A.agency.key)}-ab481.ics">download ${ahead > 1 ? "these dates" : "this date"} as a calendar file</a>, or <a href="${esc(`webcal://${feed.host}${feed.pathname}`)}">subscribe</a> so your calendar changes when we update this page.</p>` : "";
    return `<h3 id="next">What's due next</h3>
      <p>The law asks for a report and a vote every year. The first report is due within a year of the approval. After that the law gives no number of days, so we count one each calendar year.${ahead ? " They often come up about a year after the last one, so the early reminder is 30 days before that, to leave time to go to the meeting. Each reminder has links for checking whether it's been scheduled." : ""}</p>
      <table><thead><tr><th>What</th><th>Due by</th><th>${ahead ? "Add a reminder" : "Status"}</th></tr></thead><tbody>${rows}</tbody></table>${all}`;
  }

  function yearsSection() {
    if (!A.years.length && !A.next.length) return "";
    const cols = ["report_on_time", "report_posted", "community_meeting", "renewal_vote"];
    const rows = A.years.map((y) => {
      const sent = y.submitted
        ? `${cite(y.cite, fmt(y.submitted))}${y.days ? `<div class="sub">${y.days} days after the ${y.since === "report" ? "last one" : "approval"}</div>` : ""}`
        : y.cite ? `${cite(y.cite, "Report", true)}<div class="sub">We found no record that it went to the ${esc(body())}.</div>` : "No report found";
      const vote = y.vote && y.vote.result === "renewed" ? y.vote : null;
      const cell = (c) => {
        if (c !== "renewal_vote" || !vote) return res(y.checks[c] === "not_due" ? stale(OUTCOME.not_due, A.results.find((r) => r.element === c && r.outcome === "not_due")) : OUTCOME[y.checks[c]]);
        const o = OUTCOME[y.checks[c]];
        const how = [cite(vote.cite, fmt(vote.date), true), esc(`${vote.instrument.replace(/_/g, " ")} ${vote.number || ""}`.trim())].join(", ");
        return `${res(vote.late ? [o[0], o[1], "Late"] : o)}<div class="sub">${how}</div>`;
      };
      const name = y.titled ? `${y.titled}<div class="sub">${y.period ? `${fmt(y.period.from)} to ${fmt(y.period.to)}` : "doesn't give its dates"}</div>` : y.year;
      return `<tr><td>${name}</td><td>${sent}</td>${cols.map((c) => `<td>${cell(c)}</td>`).join("")}</tr>`;
    }).join("");
    return `<h2 id="years">Yearly reports and votes</h2>
      <p>Every year, the agency has to give the ${esc(body())} a report, post it on its website and hold a public meeting about it within 30 days. The ${esc(body())} then has to vote on whether to keep allowing the equipment.</p>
      ${rows ? `<div class="scroll"><table><thead><tr><th>Year</th><th>Report went to the ${esc(body())}</th><th>On time?</th><th>On its website?</th><th>Public meeting?</th><th>Vote to keep it?</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}${nextDates()}${sourcesFor("years")}`;
  }

  function modelsSection() {
    if (!A.models.length) return "";
    // What kind of record named it: the event for a purchase, the document otherwise.
    const WHAT = { approval: "approved list", report: "yearly report", sought: "yearly report, to buy", plans: "staff plan", flights: "flight log", unit: "flight log", "2576a_request": "federal surplus request", canceled_order: "canceled order", proposal_response: "proposal" };
    const from = (r) => cite(r.cite, WHAT[r.what] || (r.what === "has" ? SRC_WORD[(A.sources[r.cite.source] || {}).kind] || "record" : r.what));
    const uncounted = A.models.filter((m) => !m.assessed).map((m) => m.name);
    const word = { approved: OUTCOME.met, dropped: ["yellow", "~", "Not any more"], not_approved: OUTCOME.not_met, unclear: OUTCOME.indeterminate };
    const rows = A.models.map((m) => {
      const pic = m.photo ? `<img class="photo" loading="lazy" src="${esc(m.photo.file)}" alt="${esc(m.name)}">`
        : `<div class="photo none" title="We don't have a photo we can use"><svg class="outline" aria-hidden="true"><use href="#drone"/></svg></div>`;
      const l = m.last;
      const count = l.together ? `${l.together} <span class="sub">counted together with other models${l.owner ? `, all ${esc(l.owner)}'s` : ""}</span>`
        : `${esc(l.n == null ? "" : l.n)}${l.matched ? "" : ` <span class="sub">${m.matched ? "counted together with another model" : "exact version not given"}</span>`}`;
      return `<tr><td class="pic">${pic}</td><td><strong>${esc(m.name)}</strong>${m.kind === "dock" && !/dock/i.test(m.name) ? ' <span class="tag">dock</span>' : ""}</td>
        <td>${m.planned ? `${res(["grey", "·", "No"])}<div class="sub">only planned, as far as we know</div>` : res(word[m.state])}${m.owner ? `<div class="sub">belongs to ${esc(m.owner)}</div>` : ""}</td>
        <td>${cap(dated(m.first))}<div class="sub">${from(m.first)}</div></td>
        <td>${count}<div class="sub">${dated(l)}, ${from(l)}</div></td>
        <td class="num">${m.policy_checked ? `${m.policy_met} of ${m.policy_checked}` : ""}</td></tr>`;
    }).join("");
    return `<h2 id="models">Each model</h2>
      <p>The law works model by model. For each one, the approved rules have to cover ${plural(IDX.elements.filter((e) => e.group === "policy" && e.grain === "equipment_type").length, "thing")}, such as what it's used for, what it costs and what training it takes.</p>
      <div class="scroll"><table><thead><tr><th class="pic"></th><th>Model</th><th>On the approved list?</th><th>First mentioned</th><th>How many</th><th class="num">Things the rules cover</th></tr></thead><tbody>${rows}</tbody></table></div>${uncounted.length ? `<p class="small muted">The checks above leave out the ${esc(list(uncounted))}, because the records only name ${uncounted.length === 1 ? "it" : "them"} in a row that covers more than one model.</p>` : ""}${sourcesFor("models")}`;
  }

  // The votes that adopted a policy, without the ones only to buy (approval kind "purchase").
  const policyVotes = () => A.approval_events.filter((a) => a.adopted && a.kind !== "purchase");

  function policySection() {
    if (!A.policy_versions.length && !A.approval_events.length) return "";
    const approvals = A.approval_events.map((a) => {
      const src = (a.sources || []).map((s) => cite(s)).filter(Boolean).join(", ");
      return `<p>The ${esc(body())} ${a.kind === "purchase" ? "voted to buy drones" : "approved the rules"} on ${fmt(a.adopted)} by passing <strong>${esc(`${a.number ? "" : /^[aeiou]/i.test(a.instrument) ? "an " : "a "}${a.number ? cap(a.instrument) : a.instrument} ${a.number || ""}`.replace(/_/g, " ").trim())}</strong>${a.vote ? `, ${esc(a.vote)}` : ""}. ${a.notes ? note(a.notes) : ""} <span class="small">${src}</span></p>`;
    }).join("");
    // Text the agency posts that isn't what the body voted on (stage "posted").
    const unvoted = new Set(A.results.filter((r) => r.element === "posted_policy_not_approved" && r.outcome === "met").map((r) => r.subject.id));
    const voted = new Set(A.approval_events.filter((a) => a.adopted).map((a) => a.policy_version));
    const tag = (p) => {
      const t = p.stage === "adopted" || voted.has(p.id) ? "approved" : p.stage === "proposed" ? "draft" : unvoted.has(p.id) ? "no vote found" : "";
      return t && ` <span class="tag">${t}</span>`;
    };
    const lastVote = policyVotes().map((a) => a.adopted).sort().pop() || "";
    const now = A.policy_versions.filter((p) => p.stage === "posted" && p.date > lastVote).sort((a, b) => (a.date < b.date ? 1 : -1))[0];
    const changed = lastVote && now && unvoted.has(now.id) ? `<p>What ${esc(who())} posts now is a different version. We found no vote by the ${esc(body())} on it, so the approved rules are still the ones from ${fmt(lastVote)}. <span class="small"><a href="#el-posted_policy_not_approved">See the evidence</a></span></p>${beside(now.id)}` : "";
    const rows = A.policy_versions.map((p) => {
      // Lines that share one number (quantity_together) count it once.
      const lines = p.equipment_listed || [], shared = new Map(lines.filter((l) => l.quantity_together).map((l) => [`${l.owner}|${l.quantity_together}`, l.quantity_together]));
      const drones = lines.reduce((t, l) => t + (Number.isInteger(l.quantity) ? l.quantity : 0), 0) + [...shared.values()].reduce((a, b) => a + b, 0);
      return `<tr><td class="date">${fmt(p.date || p.effective)}</td><td>${esc(p.title)}${tag(p)}${(p.differs || []).map((x) => `<div class="sub">${cite(x, x.about, true)}: ${esc(x.text)}</div>`).join("")}${p.notes ? `<div class="sub">${note(p.notes)}</div>` : ""}</td>
        <td class="num">${p.equipment_total || drones || ""}</td><td>${[...new Set(p.sources.map((s) => cite(s)))].join("<br>")}</td></tr>`;
    }).join("");
    return `<h2 id="policy">The approved rules</h2>${approvals}${changed}
      <div class="scroll"><table><thead><tr><th>Date</th><th>Version</th><th class="num">Drones listed</th><th>Document</th></tr></thead><tbody>${rows}</tbody></table></div>${sourcesFor("policy")}`;
  }

  function timelineSection() {
    if (!A.timeline.length) return "";
    const rows = A.timeline.map((t) => {
      const buys = (t.purchases || []).map((p) => {
        // Two lines for one model, such as drones for docks and for patrol, are one number here.
        const n = new Map();
        for (const e of p.equipment) if (e.type) n.set(e.type, Number.isInteger(e.quantity) && n.get(e.type) !== null ? (n.get(e.type) || 0) + e.quantity : null);
        const eq = [...n].map(([m, q]) => `${q || ""} ${A.model_names[m]}`.trim());
        return `<div class="sub">${p.amount ? `${p.cite ? cite(p.cite, money(p.amount), true) : money(p.amount)} ` : ""}${esc(p.kind)}${p.vendor ? ` with ${esc(p.vendor)}` : ""}${eq.length ? `, including ${esc(list(eq))}` : ""}${restsOn(p.basis)}</div>`;
      }).join("");
      const seen = new Set();
      const docs = [...t.sources, ...t.minutes].map((s) => cite({ source: s })).filter((h) => h && !seen.has(h) && seen.add(h)).join("<br>");
      const tags = [t.type === "study_session" ? "study session" : "", t.on_consent ? "consent calendar" : "", t.action ? IDX.fates[t.action] : ""].filter(Boolean)
        .map((x) => `<span class="tag">${x}</span>`).join(" ");
      const pub = t.public_comment === 0 ? `<div class="sub">No public speakers.</div>` : "";
      return `<tr><td class="date">${fmt(t.date)}</td><td>${esc(t.title)} ${tags}${buys}${pub}</td><td class="small">${docs}</td></tr>`;
    }).join("");
    return `<h2 id="meetings">${esc(A.agency.governing_body.name)} meetings</h2>
      <p>The votes and reports on police drones that we know of. An “unmanned aerial system” or UAS is a drone. Items on the “consent calendar” pass together in one vote, with no discussion unless someone asks for it.</p>
      <div class="scroll"><table><thead><tr><th>Date</th><th>Item</th><th>Documents</th></tr></thead><tbody>${rows}</tbody></table></div>${sourcesFor("meetings")}`;
  }

  // The other agency that flew here, if the flights weren't this agency's own.
  const outside = (d) => d.by || ((IDX.agencies.find((a) => a.key === d.by_agency) || {}).name || d.by_agency);

  const whose = (name) => `${name}${/agencies$/.test(name) ? "'" : "'s"}`;

  function flightsSection() {
    const f = A.flight_feed;
    const u = A.approved_uses;
    if (!f && !A.deployments.length && !A.waivers.length && !u) return "";
    let html = `<h2 id="flights">Flights</h2>`;
    if (u) {
      const q = (s) => `<li>“${esc(s)}”</li>`;
      const src = u.text.map((c, i) => cite(c, i ? `p. ${c.page}` : "", i > 0)).join(" and ");
      html += `<h3>What the approved rules allow</h3><p>The rules the ${esc(body())} approved on ${fmt(u.adopted)} say what drones can be used for (${src}).${u.open_ended ? ` The list isn't complete: it says uses “${esc(u.open_ended)}” these.` : ""}</p>
        <div class="terms"><div><strong>Uses they name</strong><ul>${u.uses.map((s) => `<li>${esc(cap(s))}</li>`).join("")}</ul></div>
        ${(u.conditions || []).length ? `<div><strong>Conditions on every use</strong><ul>${u.conditions.map(q).join("")}</ul></div>` : ""}</div>`;
    }
    if (f) {
      const max = Math.max(...f.purposes.map((p) => p.count));
      const src = [f.dashboard ? link(f.dashboard, "the public flight map") : "", link(`${REPO}tree/main/${f.dataset}`, "our archived copy")].filter(Boolean).join(" and ");
      const listed = A.models.some((m) => m.state === "approved" && /^Skydio /.test(m.name));
      html += `<h3>What the flight log says</h3><p>${cap(who())} publishes a log of its Skydio drone flights. It starts on ${fmt(f.from)} and showed ${plural(f.count, "flight")} through ${fmt(f.to)}, for the reasons below. Earlier flights aren't in it, and it doesn't name drone models.${A.fleet.approved.units.length && !listed ? " No Skydio model is on the approved list." : ""} See ${src}.</p>
        <table class="purposes"><tbody>${f.purposes.map((p) => `<tr><td>${esc(p.purpose || "(no reason given)")}</td><td class="b"><div class="bar" style="width:${(100 * p.count / max).toFixed(1)}%"></div></td><td class="num">${p.count}</td></tr>`).join("")}</tbody></table>`;
    }
    const uses = (title, rows, whose) => {
      if (!rows.length) return;
      html += `<h3>${title}</h3><table><thead><tr><th>Period</th>${whose ? "<th>Whose</th>" : ""}<th class="num">${whose ? "Times" : "Flights"}</th><th>Where</th></tr></thead><tbody>${rows.map((d) =>
        `<tr><td>${d.from === d.to ? fmt(d.from) : `${fmt(d.from)} to ${fmt(d.to)}`}</td>${whose ? `<td>${esc(cap(whose(d)))}</td>` : ""}<td class="num">${d.count == null ? "" : d.count.toLocaleString("en-US")}</td><td>${d.sources.map((c) => cite(c)).join(", ")}${d.notes ? `<div class="sub">${note(d.notes)}</div>` : ""}</td></tr>`).join("")}</tbody></table>`;
    };
    uses("Other flight counts the agency has given", A.deployments.filter((d) => !outside(d)));
    uses("Other agencies' drones used here", A.deployments.filter(outside), outside);
    if (A.waivers.length) {
      // Known by its year, or by its whole date when two are from the same year.
      const issued = (n) => A.waivers.find((w) => w.waiver_number === n).issued || "";
      const same = new Set(A.waivers.map((w) => (w.issued || "").slice(0, 4))).size < A.waivers.length;
      const name = (n) => (same ? fmt(issued(n)) : issued(n).slice(0, 4));
      const item = (i) => `<li>${esc(i.text)}${i.only ? ` <span class="tag">${esc(list(i.only.map(name)))} waiver only</span>` : ""}</li>`;
      html += `<h3>Permission from the FAA</h3>${A.waiver_terms.map((t) => `<p>${esc(t.summary)}</p>
        <div class="terms"><div><strong>What they allow</strong><ul>${t.allows.map(item).join("")}</ul></div>
        <div><strong>What they require</strong><ul>${t.requires.map(item).join("")}</ul></div></div><p>${esc(t.limits)}</p>`).join("")}
        <ul class="small">${A.waivers.map((w) =>
        `<li>${link(w.pdf_url, `Waiver ${w.waiver_number}`)}, ${fmt(w.issued)} to ${fmt(w.expires)}${w.wayback ? ` (${link(w.wayback, "archived copy")})` : ""}</li>`).join("")}</ul>`;
    }
    return html + sourcesFor("flights");
  }

  // --- every check, with its evidence --------------------------------------
  function subjectName(r) {
    const s = r.subject || {}, by = (sec) => (A[sec] || []).find((x) => x.id === s.id);
    const parts = [];
    let x;
    if (s.year) parts.push(r.element.startsWith("renewal_") ? `Vote in ${s.year + 1}` : String(s.year));
    if (s.id) {
      if ((x = by("annual_reports"))) parts.push(`Report ${reportFor(x)}`);
      else if ((x = by("approval_events"))) parts.push(`${`${x.instrument} ${x.number || ""}`.trim()}, ${fmt(x.adopted)}`);
      else if ((x = by("policy_versions"))) parts.push(`${x.number || x.title}, ${fmt(x.date)}`);
      else if ((x = by("equipment_events"))) parts.push(near(x) ? `${cap(x.canceled ? "order" : x.kind)} ${dated(x)}${x.canceled ? " (canceled)" : ""}` : `${fmt(x.date)} ${x.canceled ? "order (canceled)" : x.kind}`);
      else if (A.flight_feed && A.flight_feed.deployments.includes(s.id)) parts.push(`Flight log, ${fmt(A.flight_feed.from)} to ${fmt(A.flight_feed.to)}`);
      else if ((x = by("deployments"))) parts.push(`${outside(x) ? `${whose(outside(x))} drones, ` : ""}${x.from === x.to ? fmt(x.from) : x.from.slice(0, 4) === x.to.slice(0, 4) ? x.from.slice(0, 4) : `${fmt(x.from)} to ${fmt(x.to)}`}`);
      else if ((x = by("renewal_events"))) parts.push(`Vote of ${fmt(x.date)}`);
      else parts.push(s.id);
    }
    if (s.type) parts.push(A.model_names[s.type] || s.type);
    const t = parts.join(", ");
    return t.charAt(0).toUpperCase() + t.slice(1);
  }

  // A report's numbers for other agencies' drones beside the approved list's and each owner's
  // own, from the finding's facts. One owner fits in the finding's own table.
  const place = (o) => cap(o.replace(/^the /, "").replace(/ Police Department$/, ""));
  function ownersTable(r, caption) {
    const rows = ((r || {}).facts || {}).owners || [];
    if (rows.length < 2) return "";
    const has = (k) => rows.some((o) => o[k] != null);
    const cell = (o, k, n, more) => `<td${o.differs[k] ? ' class="off"' : ""}><strong>${n}</strong>${more ? `<div class="sub">${more}</div>` : ""}</td>`;
    const names = (ms) => esc(list(ms.map((m) => A.model_names[m] || m)));
    return `<table class="nums">${caption ? `<caption>${esc(caption)}</caption>` : ""}<thead><tr><th>Whose drones</th><th>This report</th>${has("approved") ? "<th>Approved list</th>" : ""}${has("theirs") ? "<th>Their own report</th>" : ""}</tr></thead><tbody>${rows.map((o) =>
      `<tr><td>${esc(place(o.owner))}${o.used ? `<div class="sub">used here ${o.used === 1 ? "once" : `${o.used} times`}</div>` : ""}</td>${cell(o, "", o.report, o.models && names(o.models.report))}${
        has("approved") ? (o.approved == null ? "<td></td>" : cell(o, o.models ? "models" : "approved", o.approved || "none", o.models && names(o.models.approved))) : ""}${
        has("theirs") ? (o.theirs ? cell(o, "theirs", o.theirs.n, cite(o.theirs.cite, fmt(o.theirs.date))) : "<td></td>") : ""}</tr>`).join("")}</tbody></table>`;
  }

  // Whether a figure comes from a contract or a log, or is only what the agency says.
  const restsOn = (b) => (b ? ` <span class="tag">${b === "record" ? "paperwork" : "agency says"}</span>` : "");
  // What the law asks for beside what the document gives, one row each (ab481_wording.py TABLES).
  // from: links that go with the caption, as HTML.
  // A line's label or words, with whatever names a document (its links) opening that document.
  function linked(x, part) {
    let out = "", at = 0;
    for (const l of (x.links || []).filter((n) => n.in === part)) {
      out += esc(x[part].slice(at, l.at)) + cite(l, l.text, true);
      at = l.at + l.text.length;
    }
    return out + esc(x[part].slice(at));
  }
  function rowsTable(r, caption, from = "") {
    if (!r || !r.rows) return "";
    return `<table class="nums asked">${caption ? `<caption>${esc(caption)}${from}</caption>` : ""}<tbody>${r.rows.map((x) =>
      `<tr><td>${x.ok == null ? "" : dot(x.ok === "unclear" ? ["grey", "?"] : x.ok ? ["green", "✓"] : ["red", "✕"])}${x.ok == null ? "" : `<span class="sr-only">${x.ok === "unclear" ? "unclear" : x.ok ? "yes" : "no"}</span>`}</td><td>${linked(x, "label")}</td><td>${linked(x, "says")}${restsOn(x.basis)}${wordsOf(x.cites)}</td></tr>`).join("")}</tbody></table>`;
  }
  // Findings on yearly reports whose tables differ in one line that gives its year: one table, with
  // that line for each of them. null if they differ in any other way.
  function asOne(rs) {
    const of = rs.map((r) => r.rows || []), first = of[0], key = (x) => JSON.stringify([x.label, x.says, x.links, x.cites]);
    const years = rs.map((r) => (A.annual_reports.find((a) => a.id === (r.subject || {}).id) || {}).year);
    if (rs.length < 2 || !years.every(Boolean) || of.some((t) => t.length !== first.length || t.some((x, i) => x.ok !== first[i].ok))) return null;
    const own = first.map((x, i) => i).filter((i) => of.some((t) => key(t[i]) !== key(first[i])));
    if (own.length !== 1 || !of.every((t, n) => `${t[own[0]].label} ${t[own[0]].says}`.includes(years[n]))) return null;
    return { ...rs[0], rows: first.flatMap((x, i) => (i === own[0] ? of.map((t) => t[i]) : [x])) };
  }
  // The document's own words for a line, each with its link, then the links that have none.
  function wordsOf(cites = []) {
    const src = (cs) => ` <span class="src">(${cs.map((c) => cite(c)).join("; ")})</span>`;
    const bare = cites.filter((c) => !c.quote);
    return cites.filter((c) => c.quote).map((c) => `<div class="own"><q>${esc(c.quote)}</q>${src([c])}</div>`).join("") + (bare.length ? src(bare) : "");
  }
  // Evidence for the finding as a whole. The rest is in the lines it's for.
  const general = (r) => (r.evidence || []).filter((c) => !(c.line && r.rows));
  // Not on an approved list, but there was a vote that may have covered it: partly, on one reading. On neither if its price quote came before the vote.
  const twoWays = (r) => ["policy_approved", "acquisition_after_approval"].includes(r.element) && r.outcome === "partial" && !(r.rows || []).some((x) => x.ok === true || (x.step && x.ok === false));
  // "Partly" says how many gaps there are, when they can be counted.
  const counted = (o, r) => (r.outcome === "partial" && r.gaps && !twoWays(r) ? [o[0], o[1], `${o[2]}, ${plural(r.gaps.length, "gap")}`] : o);

  // A posted policy that no vote covers: a link to it, one to the approved policy, and one to what differs.
  const compareUrl = (id) => `?agency=${encodeURIComponent(A.agency.key)}&compare=${encodeURIComponent(id)}`;
  const noun = (g) => (g.only === "equipment_list" ? "equipment list" : "policy");
  const besides = (id) => (A.policy_versions.find((p) => p.id === id) || {}).against;
  function beside(id) {
    const g = besides(id);
    if (!g) return "";
    return `<p class="beside">${cite(g.approved, `Approved ${noun(g)}, ${fmt(g.adopted)}`, true)} ${cite(g.posted, `Posted ${noun(g)}, ${fmt(A.sources[g.posted.source].date)}`, true)}${
      g.changes ? ` <a class="go" href="${esc(compareUrl(id))}">See what changed (${plural(g.changes, "place")})</a>` : ""}</p>`;
  }

  function finding(el, rs) {
    const r = rs[0], o = stale(counted(outcomeOf(el, r.outcome), r), r);
    const who = el.grain === "policy_version" ? rs.map(subjectName).filter(Boolean).join("; ") : subjects(rs);
    // Evidence every subject shares is listed once; the rest names its subject.
    const cites = new Map();
    rs.forEach((x) => general(x).forEach((c) => {
      const k = JSON.stringify(c);
      if (!cites.has(k)) cites.set(k, { c, of: [] });
      cites.get(k).of.push(subjectName(x));
    }));
    const ev = [...cites.values()].sort((a, b) => b.of.length - a.of.length).map(({ c, of }) =>
      `<li>${of.length < rs.length ? `${esc(of.join(", "))}: ` : ""}${cite(c)}${c.quote ? `${of.length < rs.length ? "," : ":"} <q>${esc(c.quote)}</q>` : ""}</li>`).join("");
    const looked = (r.searches || []).map((id) => {
      const s = A.searches.find((x) => x.id === id);
      if (!s) return "";
      const cav = s.grade.caveat && r.outcome === "not_met" ? ` ${esc(IDX.caveats[s.grade.caveat] || "")}` : "";
      return `<div class="sub">See the search <a href="#s-${esc(id)}">${esc(s.looking_for)}</a>.${cav}</div>`;
    }).join("");
    const read = r.calculated ? "" : ' <span class="tag">our reading</span>';
    return `<div class="finding">${who ? `${dot(o)} <span class="who">${esc(who)}:</span> ${esc(o[2])}` : res(o)}${read}${rowsTable(asOne(rs) || r)}${rs.map((x) => ownersTable(x, rs.length > 1 ? subjectName(x) : "")).join("")}${rs.map((x) => beside((x.subject || {}).id)).join("")}${ev ? `<ul>${ev}</ul>` : ""}${looked}</div>`;
  }

  function elementBlock(el, rs) {
    const { tally, color } = A.checks[el.id];
    // Subjects with the same outcome and reasoning read as one finding.
    const order = ["not_met", "not_found", "incorrect", "partial", "indeterminate", "met", ...ASIDE];
    const groups = new Map();
    rs.slice().sort((a, b) => order.indexOf(a.outcome) - order.indexOf(b.outcome)).forEach((r) => {
      const k = JSON.stringify([r.outcome, r.calculated, r.rows, r.searches, r.rows ? 0 : r.evidence]);
      groups.set(k, [...(groups.get(k) || []), r]);
    });
    const found = [];
    groups.forEach((g) => {
      const like = found.find((f) => f[0].outcome === g[0].outcome && f[0].calculated === g[0].calculated && !f[0].searches && !g[0].searches && asOne([...f, ...g]));
      if (like) like.push(...g);
      else found.push(g);
    });
    const asked = Object.keys(tally).filter((k) => !ASIDE.includes(k));
    const outs = asked.length ? asked : Object.keys(tally);
    const mark = outs.length === 1 ? outcomeOf(el, outs[0]) : [color, MARK[color]];
    return `<details class="el" id="el-${esc(el.id)}"><summary><span class="lbl">${esc(el.label)}</span><span class="sum">${esc(tallyText(el, A.checks[el.id]))}</span>${dot(mark)}</summary>
      <div class="in"><p>${esc(explain(el))} <span class="small">${lawLink(el.cite)}</span></p>${el.statute ? `<p class="statute">${esc(quoteLaw(el))}</p>` : ""}${found.map((g) => finding(el, g)).join("")}</div></details>`;
  }

  const WARNING = "They're worth a closer look: records that don't match, a rule looser than state law, or a claim with nothing shown to back it up.";
  function allChecks() {
    const by = {};
    A.results.forEach((r) => (by[r.element] = by[r.element] || []).push(r));
    const NOTE = { flags: `These don't break the law by themselves. ${WARNING}` };
    const groups = IDX.groups.map((g) => {
      const els = IDX.elements.filter((e) => e.group === g.id && by[e.id]);
      return els.length ? `<h3>${esc(g.label)}</h3>${NOTE[g.id] ? `<p class="small muted">${NOTE[g.id]}</p>` : ""}${els.map((e) => elementBlock(e, by[e.id])).join("")}` : "";
    }).join("");
    const skipped = IDX.elements.filter((e) => !by[e.id] && e.tier === "requirement").map((e) => e.label);
    return `<h2 id="all">Everything we checked</h2>
      <p>Open a question to see the evidence. Most answers come from comparing the documents: which models each one names, what was approved, and when. The ones tagged “our reading” needed a person to judge what a document says.</p>${groups}
      ${skipped.length ? `<p class="small muted">Not checked yet: ${esc(skipped.join(" "))}</p>` : ""}`;
  }

  function searchesSection() {
    if (!A.searches.length) return "";
    const PLACE = { found: "found records", nothing: "nothing found", error: "couldn't be read", blocked: "blocked" };
    return `<h2 id="searches">Where we looked for missing records</h2><p>Some answers rest on a record not being there. This is where we looked for it.</p>${A.searches.map((s) => {
      const places = s.places.map((p) => {
        const cov = p.coverage ? `, ${p.coverage.searched} of ${p.coverage.meetings} meetings with both agenda and minutes searched` : "";
        return `<li>${link(p.url, p.where.replace(/_/g, " "))}: ${esc(PLACE[p.result] || p.result.replace(/_/g, " "))}${esc(cov)}</li>`;
      }).join("");
      return `<details class="el" id="s-${esc(s.id)}"><summary><span class="lbl">${esc(s.looking_for)}</span><span class="sum">${esc(GRADE[s.grade.level])}, ${fmt(s.date)}</span></summary>
        <div class="in small"><ul>${places}</ul>${s.grade.gaps.length ? `<p>Short of a full search: ${esc(s.grade.gaps.join("; ").replace(/_/g, " "))}.</p>` : ""}${s.notes ? `<p>${note(s.notes)}</p>` : ""}</div></details>`;
    }).join("")}${sourcesFor("searches")}`;
  }

  function documentsSection() {
    const ids = Object.keys(A.sources).sort(byDate);
    const file = (path) => `${REPO}${path.endsWith("/") ? "tree" : "blob"}/main/${path}`;
    const rows = ids.map((id) => {
      const s = A.sources[id];
      const used = Object.keys(SECTION).filter((k) => (A.sections[k] || []).includes(id)).map((k) => SECTION[k]);
      return `<tr><td class="date">${fmt(s.date)}</td><td>${link(sourceUrl(s), s.title, "", saved(id))}</td><td class="sub">${esc(used.join(", ")) || "Not used on this page"}</td><td>${link(file(s.file), "record")}</td></tr>`;
    }).join("");
    return `<h2 id="documents">Documents</h2>
      <p>Everything on this page comes from ${plural(ids.length, "document")}. Each has a record of what we took from it.</p>
      <details class="el"><summary><span class="lbl">All documents, by date</span><span class="sum">${ids.length}</span></summary><div class="in scroll">
        <table><thead><tr><th>Date</th><th>Document</th><th>Used in</th><th>What we took from it</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
  }

  function footer(shown = true) {
    const photos = A.models.filter((m) => shown && m.photo).map((m) => {
      const p = m.photo;
      return `${esc(m.name)}: ${link(p.source_url, p.author)} (${p.license_url ? link(p.license_url, p.license) : esc(p.license.toLowerCase())}${p.shows ? `, shows ${esc(p.shows)}` : ""})`;
    });
    return `<div class="footer">
      <p>This is a reading of public records, not a legal ruling. A “no” means the records show the step wasn't taken or doesn't cover the item. If a record we haven't seen says otherwise, please ${link(`${REPO}issues`, "tell us")} and we'll correct the page.</p>
      ${photos.length ? `<p>Photos show an example of each model, not the agency's own aircraft unless noted. We removed the backgrounds and resized them; the edited pictures carry the same licenses. ${photos.join("; ")}.</p>` : ""}
      <p>Data: <a href="data/ab481/${esc(A.agency.key)}.json">JSON for this page</a>, ${link(`${REPO}tree/main/${A.folder}`, "source records")}, ${link(`${REPO}blob/main/assets/ab481/README.md`, "how the records are checked")}.</p></div>`;
  }

  function renderAgency() {
    document.title = `${A.agency.name}: drones approved and drones reported (AB 481)`;
    PHOTO = Object.fromEntries(A.models.filter((m) => m.photo).map((m) => [m.id, m.photo.file]));
    const by = A.agency.contracting_agency, police = IDX.agencies.find((a) => a.key === by);
    const contract = police ? ` Policed under contract by the <a href="?agency=${encodeURIComponent(by)}">${esc(police.name)}</a>, whose report covers the equipment used here.` : "";
    root.innerHTML = `<h1>${esc(A.agency.name)}</h1>
      <p class="subtitle">${esc(A.agency.county)} County. ${A.checked ? `Public records checked through ${fmt(A.checked)}.` : "Not checked yet."}${contract} This page covers drones only, not the other equipment the law covers.</p>
      ${viewNav(false)}${lede()}${lawBox()}${fleetSection()}${headlineSection()}${yearsSection()}${modelsSection()}${policySection()}${timelineSection()}${flightsSection()}${allChecks()}${searchesSection()}${documentsSection()}${footer()}`;
    wireTips();
    wireViewer();
    openHash();
    window.addEventListener("hashchange", openHash);
  }

  function openHash() {
    const el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (!el) return;
    if (el.tagName === "DETAILS") el.open = true;
    el.scrollIntoView({ block: "start" });
  }

  // Returns the function that wires up anything drawn later.
  function wireTips() {
    const tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;
    document.body.appendChild(tip);
    const show = (g) => {
      tip.innerHTML = g.dataset.tip.split("\n").map((x) => `<div>${esc(x)}</div>`).join("");
      tip.classList.toggle("wide", g.dataset.tip.length > 150);
      tip.hidden = false;
      const r = (g.querySelector("a") || g).getBoundingClientRect(), w = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8)) + scrollX}px`;
      tip.style.top = `${(r.top > tip.offsetHeight + 12 ? r.top - tip.offsetHeight - 6 : r.bottom + 6) + scrollY}px`;
    };
    const hide = () => { tip.hidden = true; };
    const wire = (within) => within.querySelectorAll("[data-tip]").forEach((g) => {
      g.addEventListener("pointerenter", () => show(g));
      // A cite inside a row with its own tip: going back to the row brings that one back.
      g.addEventListener("pointerleave", (e) => {
        const up = g.parentElement.closest("[data-tip]");
        if (up && up.contains(e.relatedTarget)) show(up); else hide();
      });
      g.addEventListener("focusin", (e) => { if (e.target.closest("[data-tip]") === g) show(g); });
      g.addEventListener("focusout", hide);
    });
    addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
    wire(root);
    return (within) => { hide(); wire(within); };
  }

  // --- a cited page, shown in place ----------------------------------------
  // Meeting packets run to hundreds of pages and many sites download them whole, so a link
  // to a page opens our saved picture of it, with the original one click further.
  const DOWNLOADS = /primegov\.com/;

  function takenFrom(id, page) {
    const quotes = new Set(), lines = new Set();
    const walk = (o) => {
      if (!o || typeof o !== "object") return;
      if (o.source === id && o.page === page && typeof o.quote === "string") quotes.add(o.quote);
      if (o.cite && o.cite.source === id && o.cite.page === page && o.as_written) lines.add(o.as_written);
      Object.values(o).forEach(walk);
    };
    [A.results, A.fleet, A.timeline, A.deployments, A.policy_versions, A.approval_events, A.annual_reports, A.renewal_events, A.equipment_events].forEach(walk);
    const q = (s) => `<q>${esc(s)}</q>`;
    return [...[...quotes].map(q), ...(lines.size ? [[...lines].map(q).join(", ")] : [])];
  }

  function wireViewer() {
    const box = document.createElement("dialog");
    box.className = "viewer";
    box.setAttribute("aria-label", "Page from a source document");
    document.body.appendChild(box);
    let id, pages, at;
    const draw = () => {
      const s = A.sources[id], n = pages[at], said = takenFrom(id, n), url = sourceUrl(s, n);
      const nav = pages.length > 1 ? `<div class="vnav"><button type="button" data-go="-1"${at ? "" : " disabled"}>← Previous</button>
        <span>${at + 1} of ${pages.length} pages we cite</span><button type="button" data-go="1"${at < pages.length - 1 ? "" : " disabled"}>Next →</button></div>` : "";
      box.innerHTML = `<div class="vhead"><div><strong>${esc(s.title)}</strong><div class="sub">${fmt(s.date)}, page ${n}</div></div><button type="button" class="vclose" aria-label="Close">✕</button></div>
        ${said.length ? `<details class="said" open><summary>What we took from this page</summary><ul>${said.map((x) => `<li>${x}</li>`).join("")}</ul></details>` : ""}${nav}
        <div class="vpic"><img src="${esc(s.pages[n])}" alt="Page ${n} of ${esc(s.title)}" title="Click to zoom"></div>
        <p class="small">This is our saved picture of the page. ${link(url, "Open the original document")}${DOWNLOADS.test(url) ? " (the agency's site downloads the whole file, which can be large)" : ""}.</p>`;
    };
    root.addEventListener("click", (e) => {
      const a = e.target.closest("a[data-doc]");
      if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      id = a.dataset.doc;
      pages = Object.keys(A.sources[id].pages).map(Number).sort((x, y) => x - y);
      at = Math.max(0, pages.indexOf(Number(a.dataset.page)));
      draw();
      box.showModal();
      box.scrollTop = 0;
    });
    box.addEventListener("click", (e) => {
      const go = e.target.closest("[data-go]");
      if (go) { at += Number(go.dataset.go); draw(); }
      else if (e.target === box || e.target.closest(".vclose")) box.close();
      else if (e.target.matches(".vpic img")) e.target.parentElement.classList.toggle("big");
    });
  }

  // --- the law, annotated (?view=law) ---------------------------------------
  // The statute's words, and which of them each check is about, come from IDX.law_view
  // (scripts/ab481_law_view.py). The margin notes are the report's own findings.
  const LAW_WORD = {
    met: ["green", "✓", "Followed"], partial: ["yellow", "~", "Partly followed"], incorrect: OUTCOME.incorrect, not_met: ["red", "✕", "Not followed"],
    not_found: ["red", "–", "No record found"], indeterminate: ["grey", "?", "Can't tell"], not_due: OUTCOME.not_due, not_applicable: OUTCOME.not_applicable, only_planned: OUTCOME.only_planned,
  };
  const LAW_FLAG = { met: ["yellow", "!", "Warning sign"], not_met: ["green", "✓", "No warning sign"], not_applicable: LAW_WORD.not_applicable };
  // On whether a model was approved, "partial" means a vote that can be read either way.
  const TWO_WAYS = ["grey", "?", "Can be read two ways"];
  const lawWord = (el, o) => (el.tier === "flag" ? LAW_FLAG[o] : el.id === "policy_approved" && o === "partial" ? TWO_WAYS : LAW_WORD[o]) || OUTCOME.not_assessed;
  const raised = (el, o) => (el.tier === "flag" ? o === "met" : ["not_met", "not_found", "incorrect", "partial", "indeterminate"].includes(o));

  const viewUrl = (view) => `?agency=${encodeURIComponent(A.agency.key)}${view ? `&view=${view}` : ""}`;
  const viewNav = (law) => `<nav class="views" aria-label="View">${[["", "Report"], ["law", "The law, annotated"]].map(([v, name]) =>
    `<a href="${esc(viewUrl(v))}"${(v === "law") === law ? ' aria-current="page"' : ""}>${name}</a>`).join("")}</nav>`;

  // A model the policy doesn't list fails every part of § 7070(d) for that one reason, so the
  // note on "each type" says it and the notes on the other parts leave those models out.
  // kinds: only the results about these kinds of purchase record (see lawBubble's spec).
  function lawResults(id, kinds) {
    const event = (r) => A.equipment_events.find((e) => e.id === (r.subject || {}).id) || {};
    const rs = A.results.filter((r) => r.element === id && (!kinds || kinds.includes(event(r).kind)));
    // An order's price quote is a step of its own, so the words about proposals get that part of the finding.
    if (kinds && kinds.includes("quote")) rs.push(...A.results.filter((r) => r.element === id && (r.facts || {}).quoted).map((r) =>
      ({ ...r, outcome: r.facts.quoted.outcome, rows: r.rows.filter((x) => x.step), evidence: [r.facts.quoted.cite] })));
    if (id === "policy_type_description" || !id.startsWith("policy_")) return rs;
    return rs.filter((r) => !(r.facts || {}).unlisted);
  }

  // "Report for 2022" and "Report for 2023" read as "Reports for 2022 and 2023".
  function subjects(rs) {
    // A policy with no number goes by its date; the titles are long and much alike.
    const unnumbered = (r) => A.policy_versions.find((p) => p.id === (r.subject || {}).id && !p.number);
    const names = rs.map((r) => (unnumbered(r) ? `Policy, ${fmt(unnumbered(r).date)}` : subjectName(r))).filter(Boolean);
    for (const [re, many] of [[/^Report for (\d{4})$/, (y) => `Reports for ${y}`], [/^Report titled (\d{4})$/, (y) => `Reports titled ${y}`], [/^Vote of (\S+)$/, (d) => `Votes of ${d}`]]) {
      const m = names.map((n) => re.exec(n));
      if (names.length > 1 && m.every(Boolean)) return many(list(m.map((x) => x[1])));
    }
    // "Policy 709, 5/2/2022" and "Policy 709, 4/15/2024" are one policy on two dates.
    const split = names.map((n) => n.split(", "));
    if (names.length > 1 && split.every((x) => x.length === 2 && x[0] === split[0][0])) return `${split[0][0].replace(/^Resolution$/, "$&s")} of ${list(split.map((x) => x[1]))}`;
    return names.some((n) => /,| to /.test(n)) ? names.join("; ") : list(names);
  }

  // Which models the posted policy names, and which of those no vote covers (A.posted, from the builder).
  function postedLine() {
    const p = A.posted, the = (a) => `the ${list(a)}`;
    if (!p) return "";
    const doc = A.policy_versions.find((v) => v.id === p.lists[p.lists.length - 1]);
    const what = !doc.number ? "policy" : /^Policy/.test(doc.number) ? doc.number : doc.number.toLowerCase();
    const says = p.names.length ? `The posted ${what} names ${the(p.names)}.` : `The posted ${what} names no model.`;
    return `${says}${p.never_voted_on.length ? ` No version the ${body()} has voted on names ${the(p.never_voted_on)}.` : ""}`;
  }
  function lawExtra(id) {
    if (id === "policy_posted") return postedLine();
    if (id === "policy_type_description" && lawResults(id).some((r) => r.outcome === "not_met")) return "Models the policy doesn't list count as missing from the rest of (1) through (5) for the same reason.";
    return "";
  }

  // One check's note, or "" if it has nothing to report (all: show the ones that were met too).
  // spec: a rubric element, or "element@quote+rfp" for its results about those kinds only.
  // What's missing, as one sentence. "Leaves out the A, leaves out the B" says it once.
  // el, n: what the gaps are about, and how many. "Reports for 2023 and 2024" don't say; one report doesn't.
  const VERB = /^(doesn't|hasn't|leaves|gives|names|shows|skips|describes)(?= )/;
  const MANY = { "doesn't": "don't", "hasn't": "haven't", leaves: "leave", gives: "give", names: "name", shows: "show", skips: "skip", describes: "describe" };
  function gapsText(gaps, el, n) {
    if (el.grain === "equipment_type") {
      if (VERB.test(gaps[0])) return `The policy ${gapsText(gaps, {}, 1).replace(/^./, (c) => c.toLowerCase())}`;
    } else if (n > 1) {
      const text = gapsText(gaps.map((g) => g.replace(VERB, (w) => MANY[w])), {}, 1);
      return VERB.test(gaps[0]) ? `They ${text[0].toLowerCase()}${text.slice(1)}` : text;
    }
    const heads = gaps.map((g) => (g.match(/^.*? the (?=[A-Z])/) || [""])[0]);
    const once = gaps.length > 1 && heads[0] && heads.every((h) => h === heads[0]), not = (gaps[0].match(/^do(esn|n)'t say /) || ["doesn't say "])[0];
    if (gaps.length === 2 && gaps.every((g) => g.startsWith(not) && !g.startsWith(`${not}the agency wants`))) return `${cap(gaps[0])} or ${gaps[1].slice(not.length)}.`;
    return `${cap(once ? heads[0] + list(gaps.map((g) => g.slice(heads[0].length))) : list(gaps))}.`;
  }

  // Tables with a row that says what the law asks. The line under the question would repeat it.
  const SAYS_LAW = ["State law"];

  // A note: the question and its answer, what the law asks, then what we found.
  function lawBubble(spec, hit, words, all) {
    const [id, only] = spec.split("@"), kinds = only && only.split("+");
    const el = EL[id], rs = lawResults(id, kinds), bad = rs.filter((r) => raised(el, r.outcome));
    const unlisted = !kinds && rs.length < A.results.filter((r) => r.element === id).length;
    if (!bad.length && (!all || (kinds && !rs.length) || el.tier === "flag")) return "";
    const chip = (o) => `<span class="chip">${dot(o)}${esc(o[2])}</span>`;
    const order = ["not_met", "not_found", "met", "incorrect", "partial", "indeterminate"];
    // Purchases and flights are each checked against the policy of their day, so each gets its own table.
    const each = ["acquisition_after_approval", "use_within_approval"].includes(id);
    const groups = new Map();
    // The figures: once if every finding here has the same ones, else the newest report's.
    const tables = bad.filter((r) => r.rows && !(r.facts || {}).unlisted), latest = tables[tables.length - 1];
    bad.slice().sort((a, b) => order.indexOf(a.outcome) - order.indexOf(b.outcome)).forEach((r) => {
      const said = (r.evidence || []).find((c) => c.quote);
      const open = (r.rows || []).filter((x) => x.ok === "unclear" && x.says !== "we can't tell").map((x) => `${x.label}: ${x.says.replace(/\.$/, "")}.`).join(" ");
      // One that can be read two ways needs the other way too, and one that may be a mix-up needs to say so.
      const also = !open || each ? "" : twoWays(r) ? ` But ${open.replace(/^Vote /, "there was a vote ")}` : (r.facts || {}).other_name && r !== latest ? ` ${open}` : "";
      const say = (n) => r.outcome === "indeterminate" && open ? esc(open) : r.gaps ? esc(gapsText(r.gaps, el, n) + also) : said ? `It says <q>${esc(said.quote.replace(/[.,;]$/, ""))}</q>.` : r.outcome === "not_found" ? "We looked and found no record of it." : "";
      const k = JSON.stringify([r.outcome, each ? "" : say(1)]);
      groups.set(k, { o: r.outcome, chip: twoWays(r) || lawWord(el, r.outcome) === TWO_WAYS ? TWO_WAYS : counted(lawWord(el, r.outcome), r), say, rs: [...((groups.get(k) || {}).rs || []), r] });
    });
    let last = "";
    const tabled = bad.filter((r) => r.facts && r.facts.owners).pop();
    const same = latest && tables.every((r) => JSON.stringify(r.rows) === JSON.stringify(latest.rows));
    // Votes and policies are few, and each says its own thing. Yearly reports repeat, so the newest will do.
    const own = ["approval_event", "policy_version"].includes(el.grain);
    const figures = (of) => (own ? of.filter((r, n) => r.rows && of.findIndex((x) => JSON.stringify(x.rows) === JSON.stringify(r.rows)) === n).map((r, n, all) => rowsTable(r, all.length > 1 ? subjectName(r) : "") + (id === "posted_policy_not_approved" ? beside(r.subject.id) : "")).join("") : !latest || !of.includes(latest) ? "" : same ? rowsTable(latest) : asOne(of) ? rowsTable(asOne(of)) : (latest.subject || {}).id ? rowsTable(latest, of.length > 1 ? subjectName(latest) : "") : "");
    // Three notes at most. The rest are named, with the evidence one click away.
    const shown = [...groups.values()], rest = shown.length > 4 ? shown.splice(3) : [];
    // Models the policy leaves out have nothing here either. Without them it would look like the rest are covered.
    const out = unlisted ? A.results.filter((r) => r.element === id && !rs.includes(r)).map((r) => A.model_names[r.subject.type]) : [];
    const lines = shown.map((g) => {
      const sources = (rs, tabled) => [...new Set(rs.flatMap((r) => (tabled ? general(r) : r.evidence || [])).map((c) => cite(c)).filter(Boolean))].slice(0, 2);
      if (each) {
        const head = g.chip[2] === last ? "" : `<p>${chip(g.chip)}</p>`;
        last = g.chip[2];
        // The links beside its name show it when that's paperwork. Why a price quote counts goes beside the law's words on proposals, once.
        const why = (n) => kinds && kinds.includes("quote") && !n;
        const paper = (r, n) => ({ ...r, rows: r.rows.filter((x) => !(x.label === "How we know of it" && r.facts.basis === "record") && (x.step !== "why" || why(n))) });
        return head + g.rs.map((r, n) => rowsTable(paper(r, n), subjectName(r), ` <span class="src">(${sources([r], true).join("; ")})</span>`)).join("");
      }
      const nums = figures(g.rs), cites = sources(g.rs, nums), inLines = nums && g.rs.some((r) => (r.evidence || []).some((c) => c.line));
      if (!cites.length && !inLines) cites.push(...[...new Set(g.rs.flatMap((r) => r.searches || []))].map((s) => `<a href="${esc(viewUrl())}#s-${esc(s)}">where we looked</a>`));
      const name = subjects(g.rs), text = g.say(g.rs.length);
      const label = g.chip[2] === last ? "" : `${chip(g.chip)} `;
      last = g.chip[2];
      const newest = g.rs.find((r) => r === tabled);
      return `<p>${label}${name ? `<strong>${esc(name)}.</strong> ` : ""}${text}${cites.length ? ` <span class="src">(${cites.join("; ")})</span>` : ""}</p>${ownersTable(newest, g.rs.length > 1 && newest ? subjectName(newest) : "")}${nums}`;
    });
    for (const o of new Set(rest.map((g) => g.o))) {
      const more = subjects(rest.filter((g) => g.o === o).flatMap((g) => g.rs));
      lines.push(`<p>${lawWord(el, o)[2] === last ? "" : `${chip(lawWord(el, o))} `}<strong>${esc(more)}.</strong> The reasons are in <a href="${esc(viewUrl())}#el-${esc(id)}">the full report</a>.</p>`);
      last = lawWord(el, o)[2];
    }
    if (!bad.length && (rs.length || !unlisted)) {
      const met = rs.find((r) => r.outcome === "met" || (el.tier === "flag" && r.outcome === "not_met")) || rs[0];
      lines.push(`<p>${chip(unlisted ? ["yellow", "~", "Only for the models it lists"] : lawWord(el, met && met.outcome))}</p>${met && met.outcome === "not_applicable" ? rowsTable(met) : ""}`);
    }
    const planned = rs.filter((r) => r.outcome === "only_planned"), off = planned.filter((r) => r.facts.only_wanted === "canceled");
    for (const some of lines.length ? [planned.filter((r) => !off.includes(r)), off] : []) {
      const it = some.length === 1 ? "it" : "them", why = some === off ? `${who()} ordered ${it} and the order was canceled, and our records don't show that it has any` : `our records only show that ${who()} wants ${it}`;
      if (some.length) lines.push(`<p>${chip(OUTCOME.only_planned)} <strong>${esc(list(some.map((r) => A.model_names[r.subject.type])))}.</strong> Not on the approved list either, but ${esc(why)}.</p>`);
    }
    if (out.length) lines.push(`<p>${last === lawWord(el, "not_met")[2] ? "" : `${chip(lawWord(el, "not_met"))} `}<strong>${esc(list(out))}.</strong> Not in the approved policy at all.</p>`);
    const extra = bad.length ? lawExtra(id) : "";
    const answer = tallyText(el, A.checks[id] || NONE), law = bad.some((r) => (r.rows || []).some((x) => SAYS_LAW.includes(x.label)));
    return `<div class="bub" data-hit="${hit}"><div class="on">On “${esc(words)}”</div>
      <p class="hd"><strong>${esc(el.label)}</strong>${el.tier === "flag" && bad.length && answer === outcomeOf(el, "met")[2] ? "" : ` <span class="ans">${esc(el.tier === "flag" ? cap(answer) : answer)}</span>`}</p>${law ? "" : `<p class="asks">${esc(explain(el))}</p>`}
      ${lines.join("")}${extra ? `<p>${esc(extra)}</p>` : ""}
      ${A.checks[id] ? `<div class="more"><a href="${esc(viewUrl())}#el-${esc(id)}" aria-label="${esc(el.label)} In the full report">In the full report</a></div>` : ""}</div>`;
  }

  // What each defined word means here.
  function here(term) {
    const vote = policyVotes().sort((a, b) => (a.adopted < b.adopted ? 1 : -1))[0];
    if (term === "type") {
      // The agency's newest models, two by one maker if it has them: "a Skydio" isn't a type.
      const all = A.models.filter((m) => m.kind === "aircraft").sort((a, b) => Boolean(a.last.owner) - Boolean(b.last.owner) || (a.last.date < b.last.date ? 1 : -1));
      const one = all[0], two = all.find((m) => m !== one && m.name.split(" ")[0] === one.name.split(" ")[0]) || all[1];
      return two ? `The ${one.name} and the ${two.name} are two types, so the policy needs an entry for each.` : "Each model is its own type.";
    }
    if (term === "military equipment") return "Here, drones. The law's list has other kinds, which this page doesn't cover.";
    if (term === "law enforcement agency") return `Here, ${who()}.`;
    if (term === "governing body") return `Here, the ${body()}.`;
    const v = vote && A.policy_versions.find((p) => p.id === vote.policy_version);
    return vote ? `Here, ${(v && v.number) || "the policy"}, as the ${body()} approved it on ${fmt(vote.adopted)}.` : "";
  }

  // The statute's text with its defined words in yellow: every "type", and the first use of
  // each other word in a passage.
  function lawText(text, at, seen) {
    const terms = IDX.law_view.terms;
    const re = new RegExp(`\\b(${terms.map((t) => t.term).sort((a, b) => b.length - a.length).join("|")})\\b`, "g");
    return esc(text).replace(re, (w) => {
      const t = terms.find((x) => x.term === w);
      if (t.at === at || (w !== "type" && seen.has(w))) return w;
      seen.add(w);
      const tip = `${t.words} (§ ${t.at})\n${here(w)}`;
      return `<span class="tm" tabindex="0" data-tip="${esc(tip)}" aria-description="${esc(tip)}">${w}</span>`;
    });
  }

  // A "…" that opens what the short view leaves out, in place.
  const cutButton = (label, what, words) => `<button type="button" aria-expanded="false" data-label="${esc(label)}" data-what="${esc(what)}" title="Show ${esc(what)}" aria-label="Show ${esc(what)}">${esc(label)}</button><span class="shut"> </span><span class="words" hidden>${words}</span>`;
  const lawCut = (words, ln, seen) => `<span class="cut"> ${cutButton("…", "the words cut here", lawText(words, ln.at, seen))}</span>`;
  // Whole lines left out, on a line of their own that names them: "(2) to (4) …".
  function lawGap(lines, seen) {
    const runs = [];
    lines.forEach((x, n) => (n && lines[n - 1].depth === x.depth ? runs[runs.length - 1].push(x.name) : runs.push([x.name])));
    const names = runs.map((r) => (r.length < 3 ? r.join(" and ") : `${r[0]} to ${r[r.length - 1]}`)).join(", ");
    const more = lines.map((x) => `<span class="line d${x.depth}">${esc(x.name)} ${lawText(plainText(x), x.at, seen)}</span>`).join("");
    return `<span class="cut gap d${lines[0].depth}">${cutButton(`${names} …`, names, more)}</span>`;
  }
  const plainText = (ln) => ln.parts.map((p) => (typeof p === "string" ? p : p[0])).join("");

  // One line of the law beside its notes. skipped: the lines of the law after it that aren't shown.
  function lawRow(ln, { all, seen, skipped = [], head }) {
    let hit = 0;
    const bubs = [];
    const text = ln.parts.map((p) => {
      if (typeof p === "string") return lawText(p, ln.at, seen);
      if (p.cut) return lawCut(p.cut, ln, new Set(seen));
      const [words, els] = p, mine = els.map((id) => lawBubble(id, hit, words, all)).filter(Boolean);
      if (!mine.length) return lawText(words, ln.at, seen);
      bubs.push(...mine);
      hit += 1;
      return `<mark>${lawText(words, ln.at, seen)}</mark>`;
    }).join("");
    const sec = /^§/.test(head) ? link(`${LAW}${ln.at.slice(0, 4)}.`, head) : esc(head);
    const wide = all && ln.at.startsWith("7070");
    return `<div class="lr${bubs.length ? "" : ` bare${wide ? " wide" : ""}`}"><div class="lt d${ln.depth || 0}">${sec ? `<span class="sec">${sec}</span> ` : ""}${text}${skipped.length ? lawGap(skipped, new Set(seen)) : ""}</div><div class="mn">${bubs.join("")}</div></div>`;
  }

  function lawShort() {
    const shows = (ids) => ids.some((id) => lawBubble(id, 0, "", false));
    const marked = (ln) => ln.parts.flatMap((p) => (Array.isArray(p) ? p[1] : []));
    return IDX.law_view.groups.map((g) => {
      const passages = g.passages.map((lines) => {
        if (!lines.some((ln) => shows(marked(ln)))) return "";
        const mine = lines.filter((ln) => {
          const ids = [...marked(ln), ...(ln.with || [])];
          return ln.lead || !ids.length || shows(ids);
        });
        const seen = new Set();
        return `<div class="passage">${mine.map((ln, n) =>
          lawRow(ln, { all: false, seen, head: n ? ln.name : `§ ${ln.at}`, skipped: IDX.law_view.full.slice(ln.i + 1, mine[n + 1] ? mine[n + 1].i : lines[lines.length - 1].end) })).join("")}</div>`;
      }).join("");
      return passages ? `<h3>${esc(g.label)}</h3>${passages}` : "";
    }).join("");
  }

  function lawFull() {
    const NAMES = { 7070: "What the words mean", 7071: "Approval", 7072: "The yearly report", 7074: "It covers every city", 7075: "Local rules can add to it" };
    let sec = "", seen = new Set();
    return IDX.law_view.full.map((ln) => {
      const now = ln.at.slice(0, 4), title = now === sec ? "" : `${sec ? "</div>" : ""}<h3>${link(`${LAW}${now}.`, `§ ${now}`)} ${NAMES[now]}</h3><div class="passage">`;
      sec = now;
      if (ln.depth < 2) seen = new Set();
      return title + lawRow(ln, { all: true, seen, head: ln.name });
    }).join("") + "</div>";
  }

  // Beside each marked phrase, a bar; from each note, an arrow to the bar of the words it's about.
  function drawArrows() {
    const narrow = matchMedia("screen and (max-width: 720px)").matches;
    root.querySelectorAll(".lr").forEach((row) => {
      row.querySelectorAll("svg.arr").forEach((s) => s.remove());
      const bubs = row.querySelectorAll(".bub");
      if (narrow || !bubs.length) return;
      const R = row.getBoundingClientRect(), L = row.querySelector(".lt").getBoundingClientRect(), marks = row.querySelectorAll("mark");
      const x = L.right - R.left + 6, bars = new Set();
      let s = "";
      bubs.forEach((b) => {
        const m = marks[b.dataset.hit].getBoundingClientRect(), B = b.getBoundingClientRect();
        const y0 = m.top - R.top + 1, y1 = m.bottom - R.top - 1, sx = B.left - R.left;
        const sy = Math.min(Math.max((y0 + y1) / 2, B.top - R.top + 12), B.bottom - R.top - 12);
        const ex = x + 2, ey = Math.min(Math.max(sy, y0 + 3), y1 - 3);
        const d = Math.hypot(ex - sx, ey - sy), ux = (ex - sx) / d, uy = (ey - sy) / d, bx = ex - 7 * ux, by = ey - 7 * uy;
        const n = (v) => v.toFixed(1);
        if (!bars.has(y0 + "," + y1)) s += `<path d="M${n(x)} ${n(y0)}V${n(y1)}" stroke-width="2.6"/>`;
        bars.add(y0 + "," + y1);
        s += `<path d="M${n(sx)} ${n(sy)}L${n(bx)} ${n(by)}" stroke-width="1.2"/><path class="tip-end" d="M${n(ex)} ${n(ey)}L${n(bx - 3.2 * uy)} ${n(by + 3.2 * ux)}L${n(bx + 3.2 * uy)} ${n(by - 3.2 * ux)}Z"/>`;
      });
      row.insertAdjacentHTML("beforeend", `<svg class="arr" aria-hidden="true">${s}</svg>`);
    });
  }

  function renderLaw(all) {
    document.title = `${A.agency.name}: the law, annotated (AB 481)`;
    const words = IDX.law_view.terms.map((t) => `<dt>${esc(cap(t.term))}</dt><dd>${esc(t.words)} <span class="nowrap">(§ ${esc(t.at)})</span> ${esc(here(t.term))}</dd>`).join("");
    root.innerHTML = `<h1>${esc(A.agency.name)}</h1>
      <p class="subtitle">${esc(A.agency.county)} County. ${A.checked ? `Public records checked through ${fmt(A.checked)}.` : "Not checked yet."} This page covers drones only, not the other equipment the law covers.</p>
      ${viewNav(true)}<h2 id="law">The law. Annotated.</h2>
      <p>This is ${link(`${LAW}7070.`, "AB 481")}, Gov. Code §§ 7070 to 7075, word for word. Select a … to read the words cut there. Words in yellow are ones the law defines: point to one, or tap it, for what it means. The highlighting and the notes in boxes are ours. “Warning signs” don't break the law by themselves. ${WARNING}</p>
      <div class="which"><button type="button" role="switch" aria-checked="false" id="whole"><span class="track"></span>Show the whole law</button> <span class="small" id="shows"></span></div>
      <div class="law-view"></div>
      <div class="defs"><h3>Words the law defines</h3><dl>${words}</dl></div>${footer(false)}`;
    const wire = wireTips(), view = root.querySelector(".law-view"), whole = document.getElementById("whole");
    wireViewer();
    const draw = (on) => {
      all = on;
      view.innerHTML = (on ? lawFull() : lawShort()) || (!A.checked ? "<p>Nobody has read this agency's records for this page yet.</p>" : A.results.length ? "<p>We found no part that wasn't followed, and no warning signs, in the records we checked.</p>" : `<p>We looked through ${fmt(A.checked)} and found no drones, policy or yearly report to check.</p>`);
      whole.setAttribute("aria-checked", on);
      document.getElementById("shows").textContent = on ? "This is the whole law, except § 7073, which is about state agencies. A part with no note is covered by a note on another part, or is one this page doesn't check."
        : "This shows only the parts that weren't followed, that the records don't show were followed, or that have a warning sign.";
      wire(view);
      drawArrows();
    };
    draw(all);
    // The switch keeps the address in step, so either version can be shared.
    whole.addEventListener("click", () => {
      draw(!all);
      history.pushState(null, "", `${viewUrl("law")}${all ? "&show=all" : ""}`);
    });
    addEventListener("popstate", () => draw(new URLSearchParams(location.search).get("show") === "all"));
    view.addEventListener("click", (e) => {
      const b = e.target.closest(".cut > button");
      if (!b) return;
      const open = b.getAttribute("aria-expanded") !== "true", say = `${open ? "Hide" : "Show"} ${b.dataset.what}`;
      b.setAttribute("aria-expanded", open);
      b.title = say;
      b.setAttribute("aria-label", say);
      b.textContent = open ? "×" : b.dataset.label;
      b.parentElement.querySelector(".shut").hidden = open;
      b.parentElement.querySelector(".words").hidden = !open;
      drawArrows();
    });
    new ResizeObserver(drawArrows).observe(root);
    // The arrows are drawn to measure, so measure at the printed width.
    addEventListener("beforeprint", () => { root.classList.add("printing"); drawArrows(); });
    addEventListener("afterprint", () => { root.classList.remove("printing"); drawArrows(); });
  }

  // --- an approved policy and a posted one, side by side ---------------------
  // Words both have, cut down to the ones around a change. at: where in the paragraph they are.
  function around(text, at) {
    const [head, tail] = { first: [8, 25], middle: [20, 20], last: [25, 0], only: [1e9, 0] }[at];
    const ws = text.split(" ");
    return ws.length < head + tail + 10 ? esc(text) : `${esc(ws.slice(0, head).join(" "))} …${tail ? ` ${esc(ws.slice(-tail).join(" "))}` : ""}`;
  }
  // Words only one of them has. A long stretch opens on request, after a whole sentence or line.
  function marked(text, tag) {
    const ws = text.trim().match(/\S+\s*/g) || [], mark = (a) => `<${tag}>${esc(a.join("").trim())}</${tag}>`;
    const end = ws.findIndex((w, n) => n >= 50 && /[.?!] $|\n$/.test(w)) + 1;
    return ws.length < 120 || !end || ws.length - end < 40 ? mark(ws) : `${mark(ws.slice(0, end))}<details class="rest"><summary>Show the other ${(ws.length - end).toLocaleString("en-US")} words</summary>${mark(ws.slice(end))}</details>`;
  }
  const one = (ops, sign) => ops.map(([t, text], n) => (t === "=" ? around(text, ops.length === 1 ? "only" : n === 0 ? "first" : n === ops.length - 1 ? "last" : "middle")
    : t === sign ? marked(text, sign === "-" ? "del" : "ins") : "")).filter(Boolean).join(" ").trim();

  function renderCompare(id, d) {
    const g = besides(id), v = A.policy_versions.find((p) => p.id === id), old = A.policy_versions.find((p) => p.id === g.policy_version);
    const el = EL.posted_policy_not_approved, r = A.results.find((x) => x.element === el.id && x.subject.id === id);
    const word = noun(g), seen = fmt(A.sources[g.posted.source].date);
    const renumbered = word === "policy" && v.number && old.number && v.number !== old.number;
    document.title = `${A.agency.name}: approved ${word} and posted ${word} (AB 481)`;
    const hidden = '<p class="sub">This is in the file\'s text, but the page itself is cut off before it.</p>';
    const cell = (side, name, c, html, none) => `<div class="cell ${side}"><div class="side"><span class="which-one">${name}</span>${c ? cite(c, `p. ${c.page}`, true) : ""}</div>${html ? `<div class="words">${html}</div>` : `<p class="muted">${none}</p>`}</div>`;
    const parts = d.parts.map((p) => (p.same
      ? `<details class="same"><summary>${p.same.length === 1 ? "1 paragraph is" : `${p.same.length} paragraphs are`} the same</summary>${p.same.map((t) => `<p>${esc(t)}</p>`).join("")}</details>`
      : `<section class="change">${p.head ? `<h3>${esc(p.head)}</h3>` : ""}<div class="pair">${cell("was", "Approved", p.approved, one(p.ops, "-") + (p.hidden ? hidden : ""), `Not in the approved ${word}.`)}${cell("now", "Posted", p.posted, one(p.ops, "+"), `Not in the posted ${word}.`)}</div></section>`)).join("");
    const others = A.policy_versions.filter((p) => p.id !== id && p.against && p.against.changes).map((p) => `<a href="${esc(compareUrl(p.id))}">${fmt(A.sources[p.against.posted.source].date)}</a>`);
    root.innerHTML = `<h1>${esc(A.agency.name)}</h1>
      <p class="subtitle">${esc(A.agency.county)} County. The approved ${word} and the posted one, side by side.</p>
      ${viewNav(null)}<h2>What changed</h2>
      <p>The ${esc(body())} approved ${old.number && word === "policy" ? esc(old.number) : `the ${word}`} on ${fmt(g.adopted)}. The copy ${esc(who())} had online on ${seen} ${renumbered ? `is numbered ${esc(v.number)} and ` : ""}differs in ${plural(d.changes, "place")}.${r ? " In short:" : ""}</p>${rowsTable(r)}
      <p class="beside">${cite(g.approved, `Approved ${word}, ${fmt(g.adopted)}`, true)} ${cite(g.posted, `Posted ${word}, ${seen}`, true)} <a href="${esc(viewUrl())}#el-${esc(el.id)}">Why this matters</a></p>
      <p class="small muted">Marked under Approved: <del>words the posted ${word} doesn't have</del>. Marked under Posted: <ins>words the approved ${word} doesn't have</ins>. A … stands for words that are the same in both. We don't count spacing, capitals, punctuation or the policy's own number.${
        g.only ? ` This compares only the ${word}${g.only === "policy" ? "'s own text, not its equipment list" : ", not the rest of the policy"}.` : ""}</p>
      <div class="diff">${parts}</div>${others.length ? `<p>Other posted versions: ${others.join(", ")}.</p>` : ""}${footer(false)}`;
    wireViewer();
    addEventListener("beforeprint", () => root.querySelectorAll("details.rest").forEach((x) => { x.open = true; }));
  }

  // --- list of agencies ----------------------------------------------------
  function renderIndex() {
    const heads = IDX.headline.map((id) => `<th>${esc(EL[id].label)}</th>`).join("");
    let county = "";
    const rows = IDX.agencies.map((a) => {
      const group = a.county === county ? "" : `<tr><th colspan="${IDX.headline.length + 3}">${esc(a.county)} County</th></tr>`;
      county = a.county;
      return `${group}<tr><td><a href="?agency=${encodeURIComponent(a.key)}">${esc(a.name)}</a><div class="sub">${a.checked ? `checked ${fmt(a.checked)}` : "not checked yet"}</div></td>
        <td class="num">${a.checked ? counts(a.approved) : ""}</td><td class="num">${a.reported ? counts(a.reported) : ""}</td>
        ${IDX.headline.map((id) => { const h = a.headline[id] || NONE; return `<td>${dot([h.color, MARK[h.color]])}<div class="sub">${esc(tallyText(EL[id], h))}</div></td>`; }).join("")}</tr>`;
    }).join("");
    root.innerHTML = `<h1>Police drones: approved and reported</h1>
      <p class="subtitle">A California law called AB 481 says police need approval, in public, from their city council or county board before they buy or use drones and other military equipment. Each page compares what was approved with what the agency's own records show it has.</p>
      <p>${plural(IDX.agencies.length, "agency", "agencies")} so far, starting with San Mateo County.</p>
      <div class="scroll"><table><thead><tr><th>Agency</th><th class="num">Drones approved</th><th class="num">Drones reported</th>${heads}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  const get = (f) => fetch(`data/ab481/${f}.json?v=${Date.now()}`).then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  });
  document.getElementById("print").addEventListener("click", () => window.print());

  get("index").then(async (idx) => {
    IDX = idx;
    EL = Object.fromEntries(idx.elements.map((e) => [e.id, e]));
    const asked = new URLSearchParams(location.search), key = asked.get("agency"), law = asked.get("view") === "law", compare = asked.get("compare");
    const picker = document.getElementById("picker");
    if (idx.agencies.length > 1) {
      picker.innerHTML = `<option value="">All agencies</option>${idx.agencies.map((a) => `<option value="${esc(a.key)}">${esc(a.name)}</option>`).join("")}`;
      picker.value = key || "";
      picker.hidden = false;
      picker.addEventListener("change", () => { location.search = picker.value ? `?agency=${encodeURIComponent(picker.value)}${law ? "&view=law" : ""}` : ""; });
    }
    if (!key) return renderIndex();
    // Only fetch a key the index lists.
    if (!idx.agencies.some((a) => a.key === key)) throw new Error(`No report for “${key}” yet`);
    A = await get(key);
    if (compare) {
      if (!(besides(compare) || {}).changes) throw new Error("There's no side-by-side comparison of that policy");
      return renderCompare(compare, await get(`compare/${key}.${compare}`));
    }
    if (law) renderLaw(asked.get("show") === "all"); else renderAgency();
  }).catch((err) => {
    root.innerHTML = `<div class="error-box"><h1 style="margin-top:0">Couldn't load the report</h1><p>${esc(err.message || String(err))}</p><p><a href="ab481_report.html">All AB 481 reports</a></p></div>`;
  });
})();
