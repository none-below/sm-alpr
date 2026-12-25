// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Per-agency AB 481 (military equipment) report.
//
// URL: docs/ab481_report.html[?agency=<key>][#el-<element>]
//   no agency  the list of agencies on file
//
// Loads docs/data/ab481/index.json and docs/data/ab481/<key>.json, both from
// scripts/build_ab481_report.py. Every count comes from those files; none is
// typed here.

(function () {
  "use strict";

  const esc = escapeHtml;
  const REPO = "https://github.com/none-below/sm-alpr/";
  const root = document.getElementById("report");

  const STATES = {
    approved: "In the approved policy",
    not_approved: "Not in the approved policy",
    unclear: "The record doesn't settle which model",
    unstated: "Counted, but no model given",
    before: "Before the law or the approval",
  };
  // Outcome -> [dot color, mark, word]
  const OUTCOME = {
    met: ["green", "✓", "Yes"],
    partial: ["yellow", "~", "Partly"],
    not_met: ["red", "✕", "No"],
    not_found: ["red", "–", "Not found"],
    indeterminate: ["grey", "?", "Unclear"],
    not_applicable: ["grey", "·", "Doesn't apply"],
    not_assessed: ["grey", "·", "Not checked"],
  };
  // A flag is a warning sign, so "met" means it was raised.
  const FLAG = {
    met: ["yellow", "!", "Raised"],
    not_met: ["green", "✓", "Not raised"],
  };
  const NONE = { tally: {}, color: "grey" };
  const MARK = { green: "✓", yellow: "~", red: "✕", grey: "?" };
  const NOUN = {
    equipment_type: "models", acquisition_event: "purchases", approval_event: "approvals", policy_version: "policies",
    annual_report: "reports", renewal_event: "years", deployment: "uses", agency: "",
  };
  const SRC_WORD = {
    staff_report: "agenda report", council_item: "agenda report", minutes: "minutes", agenda: "agenda",
    annual_report: "annual report", ordinance: "ordinance", resolution: "resolution", policy: "policy",
    purchase_record: "quote", web_capture: "web capture", agency_page: "agency publication", flight_log: "flight log",
    faa_waiver: "FAA waiver", pra_response: "department record",
  };
  const GRADE = {
    high: "Complete search", medium: "Full search", low: "Partial search",
  };

  function fmt(d) {
    const p = String(d || "").split("-").map(Number);
    if (p.length === 3) return `${p[1]}/${p[2]}/${p[0]}`;
    return p.length === 2 ? `${p[1]}/${p[0]}` : String(d || "");
  }
  const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
  // Notes name the rubric decision or search behind them, for whoever edits the records.
  const note = (s) => esc(String(s).replace(/\s*\((?:decisions?\s[a-z_, ]+|search-[a-z0-9-]+)\)/g, ""));
  const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many || one + "s"}`;
  const list = (a) => (a.length < 3 ? a.join(" and ") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`);

  function link(url, text, title) {
    const u = safeUrl(url);
    if (!u) return esc(text);
    return `<a href="${esc(u)}" target="_blank" rel="noopener"${title ? ` title="${esc(title)}"` : ""}>${esc(text)}</a>`;
  }
  const dot = ([color, mark]) => `<span class="dot ${color}" aria-hidden="true">${mark}</span>`;
  const res = (o) => `<span class="res">${dot(o)}${esc(o[2])}</span>`;
  const icon = (state) => `<svg class="u ${state}" aria-hidden="true"><use href="#u-${state}"/></svg>`;

  // --- sources -------------------------------------------------------------
  let A, IDX, EL;

  function sourceUrl(s, page) {
    if (s.url) {
      const pdf = /CompiledDocument|\.pdf($|\?)|DocumentCenter\/View/i.test(s.url);
      return pdf && Number.isInteger(page) && !/web\.archive\.org/.test(s.url) ? `${s.url}#page=${page}` : s.url;
    }
    return s.dataset ? `${REPO}${s.dataset.endsWith("/") ? "tree" : "blob"}/main/${s.dataset}` : "";
  }
  // cite: {source, page}; text defaults to the kind of document
  function cite(c, text) {
    const s = c && A.sources[c.source];
    if (!s) return text ? esc(text) : "";
    const where = Number.isInteger(c.page) ? `, p. ${c.page}` : "";
    const word = text || SRC_WORD[s.kind] || "source";
    const date = s.date && !text ? ` ${fmt(s.date)}` : "";
    return link(sourceUrl(s, c.page), `${word}${date}${where}`, s.title);
  }

  // Each section lists the documents its data came from (A.sections, worked out by the
  // builder from the data itself).
  const byDate = (a, b) => (docDate(a) + a < docDate(b) + b ? -1 : 1);
  const docDate = (id) => (A.sources[id] || A.searches.find((x) => x.id === id)).date;
  const SECTION = {
    drones: "Drones", checks: "Main requirements", years: "Yearly reports", models: "Models", policy: "Policy",
    meetings: "Meetings", flights: "Flights", all: "Every check", searches: "Searches",
  };
  function docItem(id) {
    const s = A.sources[id];
    if (s) return `${fmt(s.date)}: ${link(sourceUrl(s), s.title)}`;
    const q = A.searches.find((x) => x.id === id);
    return `${fmt(q.date)}: our search, <a href="#s-${esc(id)}">${esc(q.looking_for)}</a>`;
  }
  function sourcesFor(section) {
    const ids = (A.sections[section] || []).slice().sort(byDate);
    return ids.length ? `<details class="srcs"><summary>${plural(ids.length, "source")} for this section</summary><ul>${ids.map((id) => `<li>${docItem(id)}</li>`).join("")}</ul></details>` : "";
  }

  // --- drones --------------------------------------------------------------
  function unitTip(u) {
    const name = u.names.length ? (u.matched ? u.names[0] : u.names.join(" or ")) : "Model not stated";
    const lines = [`${name}${u.n ? ` ×${u.n}` : ""}`, STATES[u.state]];
    if (u.as_written) lines.push(`As written: “${u.as_written}”`);
    return lines.join("\n");
  }
  function icons(units) {
    const order = { approved: 0, before: 1, unstated: 2, unclear: 3, not_approved: 4 };
    return `<div class="units">${units.slice().sort((a, b) => order[a.state] - order[b.state]).map((u) => {
      const tip = unitTip(u);
      return `<span class="ug" tabindex="0" role="img" aria-label="${esc(tip.replace(/\n/g, ". "))}" data-tip="${esc(tip)}">${icon(u.state).repeat(u.n || 1)}</span>`;
    }).join("")}</div>`;
  }

  // A line with no quantity still means the agency has some, so the total is a minimum.
  const count = (p) => (p.uncounted ? (p.total ? `${p.total}+` : "?") : p.total);

  function fleetSection() {
    const f = A.fleet;
    const latest = f.points.find((p) => p.id === f.latest);
    const approvals = f.points.filter((p) => p.what === "approval");
    if (!latest && !approvals.length) return "";
    const last = approvals[approvals.length - 1];
    const row = (what, src, n, units) =>
      `<div class="row"><div class="what">${what}<span class="src">${src}</span></div><div class="n">${n}</div>${icons(units)}</div>`;

    const rows = [];
    if (last) rows.push(row("In the approved policy", cite(last.cite), count(f.approved), f.approved.units));
    if (latest) rows.push(row("In the latest annual report", `for ${latest.year}, ${cite(latest.cite)}`, count(latest), latest.units));
    if (f.later.length) {
      rows.push(row("Named since that report", cite(f.later[0].cite),
        f.later.reduce((t, u) => t + (u.n || 0), 0), f.later));
    }

    const used = new Set([...f.approved.units, ...(latest ? latest.units : []), ...f.points.flatMap((p) => p.units)].map((u) => u.state));
    const key = Object.keys(STATES).filter((s) => used.has(s)).map((s) => `<span>${icon(s)}${esc(STATES[s])}</span>`).join("");

    const mixed = latest ? latest.units.filter((u) => u.state === "unclear" && u.as_written) : [];
    const states = Object.fromEntries(A.models.map((m) => [m.id, m.state]));
    const notes = mixed.map((u) => {
      const yes = u.models.filter((m) => states[m] === "approved").map((m) => A.model_names[m]);
      const no = u.models.filter((m) => states[m] !== "approved").map((m) => A.model_names[m]);
      if (!yes.length || !no.length) return "";
      return `<p class="small muted">The report counts ${u.n} drones in one row, “${esc(u.as_written)}”. The ${esc(list(yes))} is in the policy and the ${esc(list(no))} is not, and the report doesn't say how many of each there are.</p>`;
    }).join("");

    return `<h2 id="drones">Drones approved and drones reported</h2>
      <div class="compare">${rows.join("")}</div>
      <div class="key">${key}</div>${notes}${overTime(f)}${sourcesFor("drones")}`;
  }

  function overTime(f) {
    if (f.points.length < 3) return "";
    const what = (p) => {
      const c = cite(p.cite);
      if (p.what === "approval") return `Policy approved<div class="sub">${c}</div>`;
      if (p.what === "report") return `Annual report for ${p.year}<div class="sub">${c}</div>`;
      const scope = { part: "One program only", unstated: "Doesn't say if this is every drone" }[p.covers];
      return `${p.what === "plans" ? "Planned purchase" : "Stated count"}<div class="sub">${c}${scope ? `. ${scope}.` : ""}</div>`;
    };
    const rows = f.points.map((p) => {
      const docks = p.docks.reduce((t, d) => t + (d.n || 0), 0);
      return `<tr><td class="date">${fmt(p.date)}</td><td class="what">${what(p)}</td><td class="icons">${icons(p.units)}${docks ? `<div class="sub">plus ${plural(docks, "launch dock")}</div>` : ""}</td><td class="num">${count(p)}</td></tr>`;
    }).join("");
    return `<h3>Over time</h3><table class="overtime"><thead><tr><th>Date</th><th>Record</th><th>Drones</th><th class="num">Count</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function lede() {
    const f = A.fleet, latest = f.points.find((p) => p.id === f.latest);
    const body = A.agency.governing_body.name;
    const n = f.approved.units.length, ruled = A.checks.policy_approved;
    if (!n) {
      if (!latest) return "";
      // Say nothing was approved only if that was checked.
      const none = ruled && !ruled.tally.met ? " We found no approved policy that lists any." : "";
      return `<p class="lede">The Department's report for ${latest.year} lists ${plural(latest.total, "drone")}.${none}</p>`;
    }
    const adopted = A.approval_events.map((a) => a.adopted.slice(0, 4));
    let s = `The policy the ${body} approved${adopted.length === 1 ? ` in ${adopted[0]}` : ""} lists ${f.approved.uncounted ? plural(n, "drone model") : `${plural(f.approved.total, "drone")} of ${plural(n, "model")}`}.`;
    if (latest) {
      s += ` The Department's report for ${latest.year} lists ${latest.uncounted ? "at least " : ""}${latest.total}${f.approved.uncounted ? " drones" : ""}.`;
      const no = latest.tally.not_approved || 0;
      if (no) s += ` ${latest.tally.unclear ? "At least " : ""}${no} of those are models the policy doesn't list.`;
    }
    // Purchases the body voted for, of models its policy doesn't cover.
    const states = Object.fromEntries(A.models.map((m) => [m.id, m.state]));
    const bought = A.timeline.flatMap((t) => t.purchases || [])
      .filter((p) => p.equipment.some((e) => states[e.type] === "not_approved")).length;
    if (bought) s += ` The ${body} has also approved ${plural(bought, "contract")} for models that aren't in the policy.`;
    return `<p class="lede">${esc(s)}</p>`;
  }

  // --- checks --------------------------------------------------------------
  const outcomeOf = (el, o) => (el.tier === "flag" && FLAG[o]) || OUTCOME[o] || OUTCOME.not_assessed;

  function tallyText(el, tally) {
    const total = Object.values(tally).reduce((a, b) => a + b, 0);
    if (!total) return OUTCOME.not_assessed[2];
    if (total === 1) return outcomeOf(el, Object.keys(tally)[0])[2];
    const extra = [["partial", "partly"], ["indeterminate", "unclear"], ["not_found", "not found"]]
      .filter(([k]) => tally[k]).map(([k, w]) => `${tally[k]} ${w}`);
    const word = el.tier === "flag" ? "raised in " : "";
    return `${word}${tally.met || 0} of ${total} ${NOUN[el.grain] || "checks"}${extra.length ? ` (${extra.join(", ")})` : ""}`;
  }

  function headlineSection() {
    const rows = IDX.headline.map((id) => {
      const el = EL[id], h = A.checks[id] || NONE;
      return `<tr><td style="width:24px">${dot([h.color, MARK[h.color]])}</td><td><a href="#el-${esc(el.id)}">${esc(el.label)}</a></td>
        <td>${esc(tallyText(el, h.tally))}</td><td class="sub law">Gov. Code ${esc(el.cite)}</td></tr>`;
    }).join("");
    return `<h2 id="checks">Main requirements</h2>
      <table><thead><tr><th></th><th>Requirement</th><th>What the records show</th><th class="law">Law</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="small muted">Each line links to the evidence. ${dot(["green", "✓"])} met every time, ${dot(["yellow", "~"])} met in part, ${dot(["red", "✕"])} not met, ${dot(["grey", "?"])} not settled by the records we have.</p>${sourcesFor("checks")}`;
  }

  function yearsSection() {
    if (!A.years.length) return "";
    const cols = ["report_on_time", "report_posted", "community_meeting", "renewal_vote"];
    const rows = A.years.map((y) => {
      const sent = y.submitted
        ? `${cite(y.cite, fmt(y.submitted))}${y.days ? `<div class="sub">${y.days} days after the ${y.since === "report" ? "last report" : "policy was approved"}</div>` : ""}`
        : "No report found";
      return `<tr><td>${y.year}</td><td>${sent}</td>${cols.map((c) => `<td>${res(OUTCOME[y.checks[c]])}</td>`).join("")}</tr>`;
    }).join("");
    return `<h2 id="years">Yearly reports and votes</h2>
      <p>AB 481 requires a report every year, posted on the agency's website, a community meeting within 30 days of it, and a yearly vote on whether to renew the policy.</p>
      <div class="scroll"><table><thead><tr><th>Year</th><th>Report went to the ${esc(A.agency.governing_body.name)}</th><th>Within a year</th><th>Posted on the agency's site</th><th>Community meeting</th><th>Renewal vote</th></tr></thead><tbody>${rows}</tbody></table></div>${sourcesFor("years")}`;
  }

  function modelsSection() {
    if (!A.models.length) return "";
    // What kind of record named it: the event for a purchase, the document otherwise.
    const WHAT = { approval: "policy approval", report: "annual report", plans: "staff plan", flights: "flight log", unit: "flight log", "2576a_request": "federal surplus request", proposal_response: "proposal" };
    const from = (r) => cite(r.cite, WHAT[r.what] || (r.what === "has" ? SRC_WORD[(A.sources[r.cite.source] || {}).kind] || "record" : r.what));
    const uncounted = A.models.filter((m) => !m.assessed).map((m) => m.name);
    const word = { approved: OUTCOME.met, not_approved: OUTCOME.not_met, unclear: OUTCOME.indeterminate };
    const rows = A.models.map((m) => {
      const pic = m.photo ? `<img class="photo" loading="lazy" src="${esc(m.photo.file)}" alt="${esc(m.name)}">`
        : `<div class="photo none" title="No freely licensed photo">${icon("before")}</div>`;
      const l = m.last;
      const count = `${esc(l.n == null ? "" : l.n)}${l.matched ? "" : ` <span class="sub">${m.matched ? "in a combined row" : "no model number given"}</span>`}`;
      return `<tr><td class="pic" style="width:80px">${pic}</td><td><strong>${esc(m.name)}</strong>${m.kind === "dock" ? ' <span class="tag">dock</span>' : ""}</td>
        <td>${res(word[m.state])}</td>
        <td>${fmt(m.first.date)}<div class="sub">${from(m.first)}</div></td>
        <td>${count}<div class="sub">${fmt(l.date)}, ${from(l)}</div></td>
        <td class="num">${m.policy_checked ? `${m.policy_met} of ${m.policy_checked}` : ""}</td></tr>`;
    }).join("");
    return `<h2 id="models">Models</h2>
      <p>The law approves equipment by model, so each model needs its own entry in the policy with ${plural(IDX.elements.filter((e) => e.group === "policy" && e.grain === "equipment_type").length, "item")} such as its uses, cost and training.</p>
      <div class="scroll"><table><thead><tr><th class="pic"></th><th>Model</th><th>In the approved policy</th><th>First record</th><th>Latest count</th><th class="num">Policy items covered</th></tr></thead><tbody>${rows}</tbody></table></div>${uncounted.length ? `<p class="small muted">The checks above leave out the ${esc(list(uncounted))}, because the records only name it in a row that covers more than one model.</p>` : ""}${sourcesFor("models")}`;
  }

  function policySection() {
    if (!A.policy_versions.length && !A.approval_events.length) return "";
    const approvals = A.approval_events.map((a) => {
      const src = (a.sources || []).map((s) => cite(s)).filter(Boolean).join(", ");
      return `<p><strong>${esc(a.instrument.charAt(0).toUpperCase() + a.instrument.slice(1))} ${esc(a.number || "")}</strong>, adopted ${fmt(a.adopted)}${a.vote ? `, ${esc(a.vote)}` : ""}. ${a.notes ? note(a.notes) : ""} <span class="small">${src}</span></p>`;
    }).join("");
    const rows = A.policy_versions.map((p) => {
      const drones = (p.equipment_listed || []).reduce((t, l) => t + (Number.isInteger(l.quantity) ? l.quantity : 0), 0);
      return `<tr><td class="date">${fmt(p.date || p.effective)}</td><td>${esc(p.title)}${p.stage === "proposed" ? ' <span class="tag">draft</span>' : ""}${p.notes ? `<div class="sub">${note(p.notes)}</div>` : ""}</td>
        <td class="num">${drones || ""}</td><td>${p.sources.map((s) => cite(s)).join("<br>")}</td></tr>`;
    }).join("");
    return `<h2 id="policy">Policy</h2>${approvals}
      <table><thead><tr><th>Date</th><th>Version</th><th class="num">Drones listed</th><th>Document</th></tr></thead><tbody>${rows}</tbody></table>${sourcesFor("policy")}`;
  }

  function timelineSection() {
    if (!A.timeline.length) return "";
    const rows = A.timeline.map((t) => {
      const buys = (t.purchases || []).map((p) => {
        const eq = p.equipment.filter((e) => e.type).map((e) => `${e.quantity || ""} ${A.model_names[e.type]}`.trim());
        return `<div class="sub">${p.amount ? `${p.cite ? cite(p.cite, money(p.amount)) : money(p.amount)} ` : ""}${esc(p.kind)}${p.vendor ? ` with ${esc(p.vendor)}` : ""}${eq.length ? `, including ${esc(list(eq))}` : ""}</div>`;
      }).join("");
      const seen = new Set();
      const docs = [...t.sources, ...t.minutes].map((s) => cite({ source: s })).filter((h) => h && !seen.has(h) && seen.add(h)).join("<br>");
      const tags = [t.type === "study_session" ? "study session" : "", t.on_consent ? "consent calendar" : ""].filter(Boolean)
        .map((x) => `<span class="tag">${x}</span>`).join(" ");
      const pub = t.public_comment === 0 ? `<div class="sub">No public speakers.</div>` : "";
      return `<tr><td class="date">${fmt(t.date)}</td><td>${esc(t.title)} ${tags}${buys}${pub}</td><td class="small">${docs}</td></tr>`;
    }).join("");
    return `<h2 id="meetings">${esc(A.agency.governing_body.name)} meetings</h2>
      <table><thead><tr><th>Date</th><th>Item</th><th>Documents</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="small muted">A consent calendar passes many items in one vote, without discussion unless someone asks for it.</p>${sourcesFor("meetings")}`;
  }

  function flightsSection() {
    const f = A.flight_feed;
    if (!f && !A.deployments.length && !A.waivers.length) return "";
    let html = `<h2 id="flights">Flights</h2>`;
    if (f) {
      const max = Math.max(...f.purposes.map((p) => p.count));
      const src = [f.dashboard ? link(f.dashboard, "the Department's public flight map") : "", link(`${REPO}tree/main/${f.dataset}`, "our archived copy")].filter(Boolean).join(" and ");
      html += `<p>The Department's public Skydio log shows ${plural(f.count, "flight")} from ${fmt(f.from)} to ${fmt(f.to)}. See ${src}. The log doesn't name drone models.</p>
        <table class="purposes"><tbody>${f.purposes.map((p) => `<tr><td>${esc(p.purpose || "(no purpose given)")}</td><td class="b"><div class="bar" style="width:${(100 * p.count / max).toFixed(1)}%"></div></td><td class="num">${p.count}</td></tr>`).join("")}</tbody></table>`;
    }
    if (A.deployments.length) {
      html += `<h3>Other counts the agency has given</h3><table><thead><tr><th>Period</th><th class="num">Flights</th><th>Source</th></tr></thead><tbody>${A.deployments.map((d) =>
        `<tr><td>${fmt(d.from)} to ${fmt(d.to)}</td><td class="num">${d.count == null ? "" : d.count.toLocaleString("en-US")}</td><td>${d.sources.map((c) => cite(c)).join(", ")}${d.notes ? `<div class="sub">${note(d.notes)}</div>` : ""}</td></tr>`).join("")}</tbody></table>`;
    }
    if (A.waivers.length) {
      html += `<h3>FAA waivers</h3><ul class="small">${A.waivers.map((w) =>
        `<li>${link(w.pdf_url, w.waiver_number)} from section ${esc(w.regulation)}, issued ${fmt(w.issued)}, expires ${fmt(w.expires)}${w.wayback ? ` (${link(w.wayback, "archived copy")})` : ""}</li>`).join("")}</ul>`;
    }
    return html + sourcesFor("flights");
  }

  // --- every check, with its evidence --------------------------------------
  function subjectName(r) {
    const s = r.subject || {}, by = (sec) => (A[sec] || []).find((x) => x.id === s.id);
    const parts = [];
    let x;
    if (s.year) parts.push(String(s.year));
    if (s.id) {
      if ((x = by("annual_reports"))) parts.push(`Report for ${x.year}`);
      else if ((x = by("approval_events"))) parts.push(`${x.instrument} ${x.number || ""}, ${fmt(x.adopted)}`);
      else if ((x = by("policy_versions"))) parts.push(`${x.number || x.title}, ${fmt(x.date)}`);
      else if ((x = by("equipment_events"))) parts.push(`${fmt(x.date)} ${x.kind}`);
      else if ((x = by("renewal_events"))) {
        const y = A.annual_reports.find((a) => a.id === x.annual_report);
        parts.push(y ? `${y.year + 1} review` : s.id);
      } else parts.push(s.id);
    }
    if (s.type) parts.push(A.model_names[s.type] || s.type);
    const t = parts.join(", ");
    return t.charAt(0).toUpperCase() + t.slice(1);
  }

  function finding(el, rs) {
    const r = rs[0], o = outcomeOf(el, r.outcome);
    const who = rs.map(subjectName).filter(Boolean).join("; ");
    // Evidence every subject shares is listed once; the rest names its subject.
    const cites = new Map();
    rs.forEach((x) => (x.evidence || []).forEach((c) => {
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
    return `<div class="finding">${res(o)}${who ? ` <span class="who">${esc(who)}</span>` : ""}${read}${r.overrides ? `<p>${note(r.overrides)}</p>` : ""}${r.notes ? `<p>${note(r.notes)}</p>` : ""}${ev ? `<ul>${ev}</ul>` : ""}${looked}</div>`;
  }

  function elementBlock(el, rs) {
    const { tally, color } = A.checks[el.id];
    // Subjects with the same outcome and reasoning read as one finding.
    const order = ["not_met", "not_found", "partial", "indeterminate", "met", "not_applicable"];
    const groups = new Map();
    rs.slice().sort((a, b) => order.indexOf(a.outcome) - order.indexOf(b.outcome)).forEach((r) => {
      const k = JSON.stringify([r.outcome, r.calculated, r.overrides, r.notes, r.searches, r.notes ? 0 : r.evidence]);
      groups.set(k, [...(groups.get(k) || []), r]);
    });
    const outs = Object.keys(tally);
    const mark = outs.length === 1 ? outcomeOf(el, outs[0]) : [color, MARK[color]];
    return `<details class="el" id="el-${esc(el.id)}"><summary><span class="lbl">${esc(el.label)}</span><span class="sum">${esc(tallyText(el, tally))}</span>${dot(mark)}</summary>
      <div class="in"><p class="small">${esc(el.requirement)} <span class="muted">Gov. Code ${esc(el.cite)}</span></p>${[...groups.values()].map((g) => finding(el, g)).join("")}</div></details>`;
  }

  function allChecks() {
    const by = {};
    A.results.forEach((r) => (by[r.element] = by[r.element] || []).push(r));
    const HEAD = { flags: "Warning signs" };
    const NOTE = { flags: "These aren't violations by themselves. They point to gaps between the paperwork and what other records show." };
    const groups = IDX.groups.map((g) => {
      const els = IDX.elements.filter((e) => e.group === g.id && by[e.id]);
      return els.length ? `<h3>${esc(HEAD[g.id] || g.label)}</h3>${NOTE[g.id] ? `<p class="small muted">${NOTE[g.id]}</p>` : ""}${els.map((e) => elementBlock(e, by[e.id])).join("")}` : "";
    }).join("");
    const skipped = IDX.elements.filter((e) => !by[e.id] && e.tier === "requirement").map((e) => e.label);
    return `<h2 id="all">Every check and its evidence</h2>
      <p>Most findings are worked out by comparing the documents: which models each one names, what was approved, and when. Findings marked “our reading” needed someone to judge what a document says.</p>${groups}
      ${skipped.length ? `<p class="small muted">Not checked yet: ${esc(skipped.join("; "))}.</p>` : ""}`;
  }

  function searchesSection() {
    if (!A.searches.length) return "";
    const PLACE = { found: "found records", nothing: "nothing found", error: "couldn't be read", blocked: "blocked" };
    return `<h2 id="searches">Searches</h2><p>Where a finding rests on something missing, this is where we looked.</p>${A.searches.map((s) => {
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
      return `<tr><td class="date">${fmt(s.date)}</td><td>${link(sourceUrl(s), s.title)}</td><td class="sub">${esc(used.join(", ")) || "Not used on this page"}</td><td>${link(file(s.file), "record")}</td></tr>`;
    }).join("");
    return `<h2 id="documents">Documents</h2>
      <p>Everything on this page comes from ${plural(ids.length, "document")}. Each has a record of what we took from it.</p>
      <details class="el"><summary><span class="lbl">All documents, by date</span><span class="sum">${ids.length}</span></summary><div class="in scroll">
        <table><thead><tr><th>Date</th><th>Document</th><th>Used in</th><th>What we took from it</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
  }

  function footer() {
    const photos = A.models.filter((m) => m.photo).map((m) => {
      const p = m.photo;
      return `${esc(m.name)}: ${link(p.source_url, p.author)} (${p.license_url ? link(p.license_url, p.license) : esc(p.license.toLowerCase())})`;
    });
    return `<div class="footer">
      <p>This is a reading of public records, not a legal ruling. A “no” means the records show the step wasn't taken or doesn't cover the item. If a record we haven't seen says otherwise, please ${link(`${REPO}issues`, "tell us")} and we'll correct the page.</p>
      ${photos.length ? `<p>Photos show an example of each model, not the agency's own aircraft, and are resized. ${photos.join("; ")}.</p>` : ""}
      <p>Data: <a href="data/ab481/${esc(A.agency.key)}.json">JSON for this page</a>, ${link(`${REPO}tree/main/${A.folder}`, "source records")}, ${link(`${REPO}blob/main/assets/ab481/README.md`, "how the records are checked")}.</p></div>`;
  }

  function renderAgency() {
    document.title = `${A.agency.name}: AB 481 report`;
    const by = A.agency.contracting_agency, police = IDX.agencies.find((a) => a.key === by);
    const contract = police ? ` Policed under contract by the <a href="?agency=${encodeURIComponent(by)}">${esc(police.name)}</a>, whose report covers the equipment used here.` : "";
    root.innerHTML = `<h1>${esc(A.agency.name)}</h1>
      <p class="subtitle">Report under AB 481, California's police military equipment law (Gov. Code §§ 7070–7075). ${esc(A.agency.county)} County. ${A.checked ? `Records checked ${fmt(A.checked)}.` : "Not checked yet."}${contract} This report covers drones, the first item on the law's list, and not yet other equipment.</p>
      ${lede()}${fleetSection()}${headlineSection()}${yearsSection()}${modelsSection()}${policySection()}${timelineSection()}${flightsSection()}${allChecks()}${searchesSection()}${documentsSection()}${footer()}`;
    wireTips();
    openHash();
    window.addEventListener("hashchange", openHash);
  }

  function openHash() {
    const el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (!el) return;
    if (el.tagName === "DETAILS") el.open = true;
    el.scrollIntoView({ block: "start" });
  }

  function wireTips() {
    const tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;
    document.body.appendChild(tip);
    const show = (g) => {
      tip.innerHTML = g.dataset.tip.split("\n").map(esc).join("<br>");
      tip.hidden = false;
      const r = g.getBoundingClientRect(), w = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8)) + scrollX}px`;
      tip.style.top = `${(r.top > tip.offsetHeight + 12 ? r.top - tip.offsetHeight - 6 : r.bottom + 6) + scrollY}px`;
    };
    const hide = () => { tip.hidden = true; };
    root.querySelectorAll(".ug").forEach((g) => {
      g.addEventListener("pointerenter", () => show(g));
      g.addEventListener("pointerleave", hide);
      g.addEventListener("focus", () => show(g));
      g.addEventListener("blur", hide);
    });
    addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  }

  // --- list of agencies ----------------------------------------------------
  function renderIndex() {
    const heads = IDX.headline.map((id) => `<th>${esc(EL[id].label)}</th>`).join("");
    let county = "";
    const rows = IDX.agencies.map((a) => {
      const group = a.county === county ? "" : `<tr><th colspan="${IDX.headline.length + 3}">${esc(a.county)} County</th></tr>`;
      county = a.county;
      return `${group}<tr><td><a href="?agency=${encodeURIComponent(a.key)}">${esc(a.name)}</a><div class="sub">${a.checked ? `checked ${fmt(a.checked)}` : "not checked yet"}</div></td>
        <td class="num">${a.approved}</td><td class="num">${a.reported == null ? "" : a.reported}</td>
        ${IDX.headline.map((id) => { const h = a.headline[id] || NONE; return `<td>${dot([h.color, MARK[h.color]])}<div class="sub">${esc(tallyText(EL[id], h.tally))}</div></td>`; }).join("")}</tr>`;
    }).join("");
    root.innerHTML = `<h1>AB 481 reports</h1>
      <p class="subtitle">AB 481 (Gov. Code §§ 7070–7075) requires California police agencies to get their governing body's approval, in public, before they buy or use drones and other equipment the law calls military. Each report compares what was approved with what the agency's own records show.</p>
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
    const key = new URLSearchParams(location.search).get("agency");
    const picker = document.getElementById("picker");
    if (idx.agencies.length > 1) {
      picker.innerHTML = `<option value="">All agencies</option>${idx.agencies.map((a) => `<option value="${esc(a.key)}">${esc(a.name)}</option>`).join("")}`;
      picker.value = key || "";
      picker.hidden = false;
      picker.addEventListener("change", () => { location.search = picker.value ? `?agency=${encodeURIComponent(picker.value)}` : ""; });
    }
    if (!key) return renderIndex();
    // Only fetch a key the index lists.
    if (!idx.agencies.some((a) => a.key === key)) throw new Error(`No report for “${key}” yet`);
    A = await get(key);
    renderAgency();
  }).catch((err) => {
    root.innerHTML = `<div class="error-box"><h1 style="margin-top:0">Couldn't load the report</h1><p>${esc(err.message || String(err))}</p><p><a href="ab481_report.html">All AB 481 reports</a></p></div>`;
  });
})();
