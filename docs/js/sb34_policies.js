// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Statewide SB 34 policy list: does each California agency on Flock's
// network post its ALPR usage and privacy policy on its own website?
//
// URL: docs/sb34_policies.html[?show=<outcome>&flock=<group>&role=<role>&q=<text>][#<row>]
//
// Loads docs/data/sb34_policies.json (scripts/build_sb34_policies.py).
// Every count on the page is computed here from the rows; none is typed.

(function () {
  "use strict";

  const CHECKS = {
    found: {
      title: "Found on the agency's site",
      short: "Found",
      green: "Reached by clicking from the department's home page",
      yellow: "Found only by search (site search, sitemap, document list, web search or Flock's link)",
      red: "Not found, or behind a login",
    },
    contains: {
      title: "Contains an ALPR policy",
      short: "Contains",
      green: "Yes: a standalone ALPR policy or an ALPR chapter",
      yellow: "Mentions ALPR, but has no ALPR policy",
      red: "No ALPR text",
      unknown: "Can't tell (login or blocked)",
    },
    linked: {
      title: "Linked directly",
      short: "Linked",
      green: "A department page links the ALPR policy itself",
      yellow: "Only the full policy manual is linked",
      red: "Only in a folder or document repository, or not linked",
    },
  };
  const GLYPH = { green: "✓", yellow: "~", red: "✗", unknown: "?" };

  // One outcome per row, from the three checks. Order = display order.
  const OUTCOMES = [
    { key: "no_policy", label: "No ALPR policy found",
      desc: "No policy located, behind a login, or the posted document has no ALPR policy" },
    { key: "search_only", label: "Found only by search",
      desc: "On the agency's site, but no chain of links from its home page reaches it" },
    { key: "not_linked", label: "In a folder or not linked",
      desc: "Clickable only through a document folder or repository, or not linked" },
    { key: "manual_only", label: "Inside the full manual",
      desc: "Department pages link the whole policy manual; ALPR is one chapter" },
    { key: "direct", label: "Linked directly",
      desc: "A department page links the ALPR policy itself" },
    { key: "na", label: "Not graded",
      desc: "Not a California public agency, a task force with no website, or not identified" },
  ];
  const OUTCOME_BY_KEY = Object.fromEntries(OUTCOMES.map(o => [o.key, o]));
  // Filter choices that combine outcomes (the Policy filter; the tiles pick single outcomes).
  const COMBINED = {
    posted: ["direct", "manual_only", "not_linked", "search_only"],
    not_direct: ["manual_only", "not_linked", "search_only"],
  };
  const showMatches = (show, o) => !show || (COMBINED[show] ? COMBINED[show].includes(o) : o === show);

  function outcome(r) {
    if (r.found === "na") return "na";
    if (r.found === "red" || r.contains !== "green") return "no_policy";
    if (r.found === "yellow") return "search_only";
    if (r.linked === "red") return "not_linked";
    if (r.linked === "yellow") return "manual_only";
    return "direct";
  }

  const FLOCK = {
    links_policy: "Flock page links a policy",
    no_link: "Flock page, no policy link",
    no_portal: "No Flock page of its own",
  };
  const ROLES = {
    police: "police", sheriff: "sheriff", da: "district attorney", campus_safety: "campus police",
    fire: "fire", school: "school district", intelligence: "intelligence center",
    state_parks: "state parks", highway_patrol: "highway patrol", fish_wildlife: "fish and wildlife",
    corrections: "corrections", other: "other",
  };
  const DOC_KIND = {
    standalone_policy: "ALPR policy",
    manual_chapter: "Policy manual (ALPR chapter)",
    policy_web_page: "Policy web page",
  };

  const esc = escapeHtml;
  let checkedDate = "";  // set from the data file in render()

  function link(url, text, title) {
    const u = safeUrl(url);
    if (!u) return esc(text);
    return `<a href="${esc(u)}" target="_blank" rel="noopener"${title ? ` title="${esc(title)}"` : ""}>${esc(text)}</a>`;
  }

  function shortUrl(url) {
    try {
      const u = new URL(url);
      let s = u.host.replace(/^www\./, "") + decodeURIComponent(u.pathname).replace(/\/$/, "");
      return s.length > 46 ? s.slice(0, 44) + "…" : s;
    } catch (e) {
      return url;
    }
  }

  function waybackDate(url) {
    const m = /\/web\/(\d{4})(\d{2})(\d{2})/.exec(url || "");
    return m ? `${m[1]}-${m[2]}-${m[3]}` : "";
  }

  function archived(url, status) {
    if (safeUrl(url)) return ` · archived ${link(url, waybackDate(url) || "copy", "Wayback Machine capture")}`;
    if (status && /blocks archive/.test(status)) return ` · <span class="warn">site refuses archiving</span>`;
    return "";
  }

  function linkify(text) {
    return String(text || "").split(/(https?:\/\/[^\s)]+)/).map((part, i) =>
      i % 2 ? link(part, shortUrl(part)) : esc(part)).join("");
  }

  // The page behind each dot (mirrors the spreadsheet's links).
  function dotTarget(r, check) {
    const doc = safeUrl(r.doc && r.doc.url), linking = safeUrl(r.linking_page && r.linking_page.url);
    const dept = safeUrl(r.dept && r.dept.url);
    const pick = (...c) => c.find(x => x[0]) || ["", ""];
    const L = [linking, "the page that links it"], D = [doc, "the document"], P = [dept, "the department page"];
    if (check === "contains") return pick(D, P);
    if (check === "linked") return pick(L, D, P);
    if (r.found === "green") return pick(L, D, P);
    if (r.found === "yellow") return pick(D, P);
    return pick(P, D);
  }

  function dot(r, check) {
    const g = r[check];
    if (g === "na") return `<span class="dot na">n/a</span>`;
    const words = CHECKS[check][g] || g;
    const [url, what] = dotTarget(r, check);
    const title = `${CHECKS[check].title}: ${words}${url ? `. Opens ${what}.` : ""}`;
    const cls = `dot ${esc(g)}`;
    return url
      ? `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(title)}" aria-label="${esc(title)}">${GLYPH[g] || "?"}</a>`
      : `<span class="${cls}" title="${esc(title)}" aria-label="${esc(title)}">${GLYPH[g] || "?"}</span>`;
  }

  function snapshotLabel(label) {
    const m = /^(.*?) · (\d{4}-\d{2}-\d{2})(.*)$/.exec(label || "");
    if (!m) return label || "capture";
    const who = m[1] === "own portal" ? "its own page"
      : `${m[1].replace(/^(listed by|shares data with) /, "")}'s page`;
    return `${who}, captured ${m[2]}${m[3]}`;
  }

  // An agency with no Flock page of its own shows up on other agencies' Flock
  // pages. We link one of those pages as an example; say how many there are.
  function noPortalCell(r) {
    const snap = r.flock_snapshot || {};
    const listed = r.flock_listed || {};
    const asSource = /^shares data with /.test(snap.label || "") || (!snap.label && !listed.granted && !!listed.sources);
    const n = (asSource ? listed.sources : listed.granted) || 0;
    const pages = n === 1 ? "1 agency's Flock page" : `${n} agencies' Flock pages`;
    const how = asSource ? "as sharing its data with them" : "as an organization granted access to their data";
    const tip = "We have no capture of a Flock transparency page of this agency's own. " +
      (n ? `In our latest captures, ${pages} list it ${how}.` : `Older captures of other agencies' Flock pages list it ${how}.`) +
      " The link is one example, our dated capture of one of those pages. Any of them shows the agency on Flock's network; which one we link doesn't matter.";
    let h = safeUrl(r.flock_page_uncaptured)
      ? `<div>${link(r.flock_page_uncaptured, "Flock page")} <span class="muted">(we have no capture; not checked)</span></div>`
      : `<div><span class="tip" tabindex="0" title="${esc(tip)}">No Flock page</span></div>`;
    if (safeUrl(snap.url)) {
      h += `<div class="sub">${n ? `On ${esc(pages)}.` : "On older captures of other Flock pages."} One example: ` +
        `${link(snap.url, snapshotLabel(snap.label), "Our dated capture of that page (PDF in this project's repository)")}</div>`;
    }
    return h;
  }

  function flockCell(r) {
    if (r.found === "na") return `<span class="muted">Not graded</span>`;
    if (r.flock === "no_portal") return noPortalCell(r);
    let h = `<div>${link(r.flock_portal, "Flock page")}${r.flock === "links_policy" ? " links a policy" : ", no policy link"}</div>`;
    if (r.flock === "links_policy") {
      const st = { ok: ["ok", "link works"], dead: ["bad", "link is dead"], wrong: ["warn", "link wrong or unclear"] }[r.flock_link];
      if (st) h += `<div class="sub"><span class="${st[0]}">${link(r.flock_policy_link, st[1], "The policy link on Flock's page")}</span></div>`;
    }
    if (r.flock_snapshot && safeUrl(r.flock_snapshot.url)) {
      h += `<div class="sub">${link(r.flock_snapshot.url, snapshotLabel(r.flock_snapshot.label),
        "Our dated capture of the agency's own Flock page (PDF in this project's repository)")}</div>`;
    }
    return h;
  }

  const FOUND_BY = {
    site_search: "Not reachable by clicking: found with the site's own search",
    web_search: "Not reachable by clicking: found with a web search",
    flock_link_only: "Not reachable by clicking: found only through Flock's link",
    login: "Behind a login",
  };

  // Directions a reader can follow: the page to open, then the link text to
  // click at each step. The labels are the agency site's own link text.
  function howToGetThere(r) {
    const path = r.path || [];
    const lp = r.linking_page || {};
    if (path.length >= 2) {
      const steps = path.slice(1).map(s =>
        `“${link(s.url, s.label || "unlabelled link")}”`).join(" › ");
      const last = path[path.length - 2];
      const arch = safeUrl(lp.archived) && lp.url === last.url
        ? ` <span class="sub">(${link(lp.archived, `that page archived ${waybackDate(lp.archived)}`, "Wayback Machine copy of the page that links the document")})</span>`
        : "";
      const tip = `The route our crawl followed on ${checkedDate}. Each quoted label is the link to click, and opens that step. Sites change, so the archived copy shows the page as it was.`;
      return `<div class="path" title="${esc(tip)}"><span class="lbl">To get there:</span> go to ` +
        `${link(path[0].url, shortUrl(path[0].url))}, click ${steps}${arch}</div>`;
    }
    if (safeUrl(lp.url)) {
      return `<div class="sub">Linked from ${link(lp.url, shortUrl(lp.url))}` + archived(lp.archived) + `</div>`;
    }
    const code = (r.how_found || "").split(" · ")[0];
    if (safeUrl(r.doc && r.doc.url) && FOUND_BY[code]) return `<div class="sub">${esc(FOUND_BY[code])}</div>`;
    if (safeUrl(r.doc && r.doc.url) && r.linked === "red" && r.found !== "red") {
      return `<div class="sub">No department page links it</div>`;
    }
    return "";
  }

  function docsCell(r) {
    const out = [];
    const d = r.doc || {};
    if (safeUrl(d.url)) {
      const label = d.role === "policy" ? (DOC_KIND[d.kind] || "Policy") : "Document checked";
      const date = (/\d{4}-\d{2}-\d{2}/.exec(d.date || "") || [""])[0];
      out.push(`<div><span class="lbl">${link(d.url, label)}</span>` +
        (date ? ` <span class="sub" title="${esc(d.date)}">${esc(date)}</span>` : "") +
        archived(d.archived, d.archive_status) + `</div>`);
    }
    const how = howToGetThere(r);
    if (how) out.push(how);
    if (r.dept && safeUrl(r.dept.url)) {
      out.push(`<div class="sub">Dept page ${link(r.dept.url, shortUrl(r.dept.url))}` + archived(r.dept.archived) + `</div>`);
    }
    const p = r.parent;
    if (p && (p.name || p.url)) {
      const pol = safeUrl(p.url) ? link(p.url, p.name ? "its policy" : "policy") : "";
      out.push(`<div class="sub">${esc(p.label)}:${esc(p.name)}${p.name && pol ? " · " : ""}${pol}</div>`);
    }
    return out.join("") || `<span class="muted">—</span>`;
  }

  function noteCell(r) {
    let h = esc(r.note);
    const tags = [];
    if (r.second_review === "changed") tags.push(`<span class="tag changed" title="A second review tried to overturn the first grade and changed it">second review changed the grade</span>`);
    else if (r.second_review === "upheld") tags.push(`<span class="tag" title="A second review tried to overturn the grade and could not">second review upheld</span>`);
    if (r.manual_check) tags.push(`<span class="tag manual">checked in a browser</span>`);
    if (r.confidence === "low") tags.push(`<span class="tag low">low confidence</span>`);
    if (r.added) tags.push(`<span class="tag" title="Not in our first list; added and checked on ${esc(r.added)}">added ${esc(r.added)}</span>`);
    if (tags.length) h += `<div class="tags">${tags.join("")}</div>`;
    if (r.manual_check) h += `<div class="sub">Browser check: ${esc(r.manual_check)}</div>`;
    if (r.refers) {
      // An automated text check: the policy names another document for (some of) its ALPR rules.
      const found = (r.refers.links || []).map(l => link(l.url, l.label)).join(" · ");
      h += `<div class="refers" title="Found by an automated check of the policy text; not reviewed by hand">` +
        `<span class="tag refers">refers to another document</span> ${esc(r.refers.text)}` +
        (r.refers.pages ? ` <span class="sub">(${esc(r.refers.pages)})</span>` : "") +
        `<div class="sub">${found ? `That document: ${found}` : "That document: not found on its site in our crawl"}</div></div>`;
    }
    return h;
  }

  function agencyCell(r) {
    const name = r.report_slug
      ? `<a href="report.html?agency=${encodeURIComponent(r.report_slug)}" title="Per-agency report">${esc(r.agency)}</a>`
      : esc(r.agency);
    const sub = [r.place, r.role === "other" ? "" : (ROLES[r.role] || r.role)].filter(Boolean).map(esc).join(" · ");
    return `<div class="name">${name}</div>${sub ? `<div class="sub">${sub}</div>` : ""}`;
  }

  function anchor(r) {
    return r.report_slug || r.id;
  }

  function rowHtml(r) {
    return `<tr id="${esc(anchor(r))}" data-row="${esc(r.id)}">
      <td class="agency">${agencyCell(r)}</td>
      <td class="flock">${flockCell(r)}</td>
      <td class="g" data-label="Found">${dot(r, "found")}</td>
      <td class="g" data-label="Contains">${dot(r, "contains")}</td>
      <td class="g" data-label="Linked">${dot(r, "linked")}</td>
      <td class="note">${noteCell(r)}</td>
      <td class="docs">${docsCell(r)}</td>
    </tr>`;
  }

  // The Policy filter: what a reader looks for first (posted and linked directly, posted but not linked
  // directly, not posted), then the single outcomes behind "not linked directly".
  function policyOptions(byO, total) {
    const n = keys => keys.reduce((s, k) => s + (byO[k] || 0), 0);
    const opt = (v, label, keys) => `<option value="${v}">${esc(label)} (${n(keys)})</option>`;
    return `<option value="">All (${total})</option>` +
      `<optgroup label="Posted on its own site">` +
      opt("posted", "Any ALPR policy on its site", COMBINED.posted) +
      opt("direct", "Linked directly from a department page", ["direct"]) +
      opt("not_direct", "Posted, but not linked directly", COMBINED.not_direct) +
      `</optgroup><optgroup label="Not linked directly, by kind">` +
      opt("manual_only", OUTCOME_BY_KEY.manual_only.label, ["manual_only"]) +
      opt("not_linked", OUTCOME_BY_KEY.not_linked.label, ["not_linked"]) +
      opt("search_only", OUTCOME_BY_KEY.search_only.label, ["search_only"]) +
      `</optgroup><optgroup label="Not posted">` +
      opt("no_policy", OUTCOME_BY_KEY.no_policy.label, ["no_policy"]) +
      `</optgroup>` + opt("na", OUTCOME_BY_KEY.na.label, ["na"]);
  }

  // Sortable column header: a button inside the th, so it works from the keyboard. The th carries aria-sort.
  const SORT_LABEL = { agency: "Agency", found: "Found", contains: "Contains", linked: "Linked" };
  function sortTh(key, label, sub, cls, style) {
    return `<th${cls ? ` class="${cls}"` : ""}${style ? ` style="${style}"` : ""} data-sort="${key}" aria-sort="none">` +
      `<button type="button" class="sort" data-sort="${key}" title="Sort by ${esc(label)}">${esc(label)}` +
      `<span class="arrow" aria-hidden="true"></span></button>${sub ? `<span class="sub">${esc(sub)}</span>` : ""}</th>`;
  }

  // Grade order for sorting: worst first ascending. n/a rows always sort last.
  // Alphabetical by place name: skip a leading [Federal]/[INACTIVE] tag, "City of", "Town of", "CA - ".
  const sortName = r => r._sort || (r._sort = r.agency.replace(/^\[[^\]]*\]\s*/, "").replace(/^(City of|Town of|CA -)\s+/i, "").toLowerCase());
  const byName = (a, b) => sortName(a).localeCompare(sortName(b));
  const GRADE_RANK = { red: 0, unknown: 1, yellow: 2, green: 3 };
  const CHECK_ORDER = ["found", "contains", "linked"];
  function compareRows(a, b, key, dir) {
    if (key === "agency") return dir * byName(a, b);
    const na = (a[key] === "na") - (b[key] === "na");
    if (na) return na;
    const rank = r => GRADE_RANK[r[key]] ?? 1;
    const d = rank(a) - rank(b);
    if (d) return dir * d;
    // ties: the other two checks in column order, then the agency name
    for (const k of CHECK_ORDER) {
      if (k === key) continue;
      const e = (GRADE_RANK[a[k]] ?? 9) - (GRADE_RANK[b[k]] ?? 9);
      if (e) return dir * e;
    }
    return byName(a, b);
  }

  function countBy(rows, f) {
    const c = {};
    rows.forEach(r => { const k = f(r); c[k] = (c[k] || 0) + 1; });
    return c;
  }

  function render(data) {
    const rows = data.rows;
    checkedDate = data.checked;
    rows.forEach(r => { r._o = outcome(r); r._hay = [r.agency, r.place, r.note, r.parent && r.parent.name].join(" ").toLowerCase(); });
    const byO = countBy(rows, r => r._o);
    const graded = rows.length - (byO.na || 0);
    const byFlock = countBy(rows, r => r.flock);
    const reviewed = rows.filter(r => r.second_review).length;
    const changed = rows.filter(r => r.second_review === "changed").length;
    const browser = rows.filter(r => r.manual_check).length;
    const addedRows = rows.filter(r => r.added);
    const addedDates = [...new Set(addedRows.map(r => r.added))].sort();
    const n = k => byO[k] || 0;

    const roles = Object.entries(countBy(rows, r => r.role)).sort((a, b) => b[1] - a[1]);

    const tiles = OUTCOMES.map(o => `
      <button class="tile o-${o.key}" data-o="${o.key}" aria-pressed="false">
        <div class="n">${n(o.key)}</div><div class="t">${esc(o.label)}</div><div class="d">${esc(o.desc)}</div>
      </button>`).join("");

    const legend = Object.entries(CHECKS).map(([k, c]) => `
      <div><h3>${esc(c.title)}</h3>${["green", "yellow", "red", "unknown"].filter(g => c[g]).map(g =>
        `<div class="row"><span class="dot ${g}">${GLYPH[g]}</span><span>${esc(c[g])}</span></div>`).join("")}</div>`).join("");

    const grades = ["green", "yellow", "red", "unknown", "na"];
    const byCheck = Object.entries(CHECKS).map(([k, c]) => {
      const cc = countBy(rows, r => r[k]);
      return `<tr><td>${esc(c.title)}</td>${grades.map(g => `<td class="num">${cc[g] || ""}</td>`).join("")}</tr>`;
    }).join("");

    document.title = `Is the ALPR policy posted? ${rows.length} California agencies on Flock's network`;
    document.getElementById("app").innerHTML = `
      <h1>Is the ALPR policy posted?</h1>
      <p class="subtitle">${rows.length} California agencies on Flock's network, each checked on its own website · checked ${esc(data.checked)}</p>

      <div class="law">SB 34 requires every agency that runs license plate reader cameras, and every agency that only uses their data, to have an ALPR usage and privacy policy. If the agency has a website, the policy <q>shall be posted conspicuously on that Internet Web site</q> (<span style="white-space:nowrap">Civ. Code §§&nbsp;1798.90.51(b)(1),</span> <span style="white-space:nowrap">1798.90.53(b)(1)</span>).</div>

      <p class="headline"><strong>${n("no_policy")}</strong> of ${graded} agencies have no ALPR policy we could find on their own website.
      <strong>${n("search_only")}</strong> more post one that can be found only by searching, and <strong>${n("not_linked")}</strong> keep it in a document folder or link it from no page.</p>

      <div class="tiles">${tiles}</div>

      <h2>How to read the grades</h2>
      <div class="legend">${legend}</div>
      <p class="muted" style="font-size:9.5pt">Each dot links to the page it grades: the page that links the policy, the document itself, or the department page. Flock's transparency page is not the agency's website, so a policy reachable only through Flock's link counts as found only by search. A link that opens one file counts as a link whichever site hosts the file (Box, Dropbox, Google Drive, Issuu); a folder view does not.</p>

      <h2>Agencies</h2>
      <div class="filters">
        <span><label for="f-show">Policy</label>
          <select id="f-show">${policyOptions(byO, rows.length)}</select></span>
        <span><label for="f-role">Type</label>
          <select id="f-role"><option value="">All</option>${roles.map(([k, c]) =>
            `<option value="${esc(k)}">${esc(ROLES[k] || k)} (${c})</option>`).join("")}</select></span>
        <span><label for="f-flock">Flock page</label>
          <select id="f-flock"><option value="">All</option>${Object.entries(FLOCK).map(([k, v]) =>
            `<option value="${k}">${esc(v)} (${byFlock[k] || 0})</option>`).join("")}</select></span>
        <button class="clear" id="f-clear">Clear filters</button>
        <span class="count" id="f-count"></span>
      </div>
      <table class="list">
        <thead><tr>
          ${sortTh("agency", "Agency", "", "", "width:19%")}
          <th style="width:15%">On Flock's network</th>
          ${sortTh("found", "Found", "on site", "g")}
          ${sortTh("contains", "Contains", "ALPR policy", "g")}
          ${sortTh("linked", "Linked", "directly", "g")}
          <th>Note</th>
          <th style="width:21%">Documents</th>
        </tr></thead>
        <tbody id="rows"></tbody>
      </table>

      <h2>By check</h2>
      <table class="bycheck">
        <thead><tr><th>Check</th>${grades.map(g => `<th class="num">${g === "na" ? "n/a" : `<span class="dot ${g}">${GLYPH[g]}</span>`}</th>`).join("")}</tr></thead>
        <tbody>${byCheck}</tbody>
      </table>

      <div class="method">
        <h2>How each agency was checked</h2>
        <ul>
          <li><strong>Who is listed.</strong> Every California agency on Flock's network in our captures of Flock transparency pages: ${byFlock.links_policy || 0} whose Flock page links a policy, ${byFlock.no_link || 0} whose Flock page links none, and ${byFlock.no_portal || 0} with no Flock page of their own that appear on other agencies' sharing lists.</li>
          <li><strong>When.</strong> The grades describe the agencies' websites as we found them on ${esc(checkedDate)}. Sites change; a later visit may find a policy added, moved or removed.${addedRows.length ? ` ${addedRows.length} agencies were added on ${esc(addedDates.join(", "))} and checked that day: they were on Flock's sharing lists but our first list missed them. Their rows are tagged.` : ""}</li>
          <li><strong>Where we looked.</strong> The department's own website: its police or sheriff pages, and the city, county, college or district site that hosts them. For a city that contracts with a sheriff, the city's own site, with the sheriff's policy noted as the parent agency's. A few sites refused our checks; where a row's note says it was graded from an archived copy, its links were read from the Internet Archive's copies of the site's pages.</li>
          <li><strong>How.</strong> We followed links from the home page, ran the site's own search, read its sitemap and document lists, and checked the text of every candidate document. Scanned or unreadable manuals had their contents pages read with OCR.</li>
          <li><strong>Second review.</strong> Every negative grade (red or yellow on the first two checks, or low confidence) got a second review whose job was to overturn it, or a check in a browser. The second review re-checked ${reviewed} agencies and changed the grade for ${changed}.</li>
          <li><strong>Browser checks.</strong> ${browser} agencies were also checked in a browser; their notes say what was seen.</li>
          <li><strong>Archive copies.</strong> We asked the Internet Archive's Wayback Machine to capture each policy, the page that links it and the department page. A date in the Documents column opens the newest capture, which may be later than ${esc(checkedDate)} (most were taken in the following days) or, for a few documents, older. Some sites refuse archiving; those are marked. A few captures failed, and those rows show no archive link.</li>
          <li><strong>Flock page captures.</strong> Each agency links a dated capture of a Flock transparency page, kept in this project's repository, that shows the agency on the network: its own page, or a page that lists it as a sharing partner.</li>
          <li><strong>What a red grade means.</strong> Our checks found no ALPR policy on the agency's site on the date checked. It does not prove that no policy exists: an agency may post it somewhere we did not look, or post it later.</li>
        </ul>
      </div>

      <div class="footer">Data: ${link("https://github.com/none-below/sm-alpr/blob/main/" + data.source, data.source)}
        (also as <a href="data/sb34_policies.json">JSON</a>). Source and corrections:
        ${link("https://github.com/none-below/sm-alpr", "github.com/none-below/sm-alpr")}.</div>`;

    wire(rows);
  }

  function wire(rows) {
    const q = document.getElementById("q");
    const fFlock = document.getElementById("f-flock");
    const fRole = document.getElementById("f-role");
    const fShow = document.getElementById("f-show");
    const tbody = document.getElementById("rows");
    const tiles = Array.from(document.querySelectorAll(".tile"));
    const params = new URLSearchParams(location.search);
    let show = (COMBINED[params.get("show")] || OUTCOME_BY_KEY[params.get("show")]) ? params.get("show") : "";
    q.value = params.get("q") || "";
    fFlock.value = params.get("flock") || "";
    fRole.value = params.get("role") || "";
    // Column sort: "" = the default view, grouped by outcome. A header click sorts ascending, a second click
    // descending, a third returns to the grouped view.
    let sortKey = SORT_LABEL[params.get("sort")] ? params.get("sort") : "";
    let sortDir = params.get("dir") === "desc" ? -1 : 1;
    const ths = Array.from(document.querySelectorAll("table.list th[data-sort]"));

    const grouped = rows.slice().sort((a, b) =>
      OUTCOMES.findIndex(o => o.key === a._o) - OUTCOMES.findIndex(o => o.key === b._o) ||
      byName(a, b));

    function apply() {
      const text = q.value.trim().toLowerCase();
      const base = sortKey ? rows.slice().sort((a, b) => compareRows(a, b, sortKey, sortDir)) : grouped;
      const keep = base.filter(r =>
        showMatches(show, r._o) && (!fFlock.value || r.flock === fFlock.value) &&
        (!fRole.value || r.role === fRole.value) && (!text || r._hay.includes(text)));
      const parts = [];
      let cur = null;
      const inGroup = countBy(keep, r => r._o);
      keep.forEach(r => {
        if (!sortKey && r._o !== cur) {
          cur = r._o;
          const o = OUTCOME_BY_KEY[cur];
          parts.push(`<tr class="group"><td colspan="7">${esc(o.label)} (${inGroup[cur]})<span class="gd">${esc(o.desc)}</span></td></tr>`);
        }
        parts.push(rowHtml(r));
      });
      tbody.innerHTML = parts.join("") || `<tr><td colspan="7" class="muted">No agencies match.</td></tr>`;
      const how = !sortKey ? "" : sortKey === "agency" ? (sortDir > 0 ? "A–Z" : "Z–A")
        : (sortDir > 0 ? "red first" : "green first");
      document.getElementById("f-count").textContent = `Showing ${keep.length} of ${rows.length}` +
        (sortKey ? ` · sorted by ${SORT_LABEL[sortKey]}, ${how}` : "");
      ths.forEach(th => {
        const on = th.dataset.sort === sortKey;
        th.setAttribute("aria-sort", on ? (sortDir > 0 ? "ascending" : "descending") : "none");
        th.querySelector(".arrow").textContent = on ? (sortDir > 0 ? " ▲" : " ▼") : "";
      });
      tiles.forEach(t => { const on = t.dataset.o === show; t.classList.toggle("on", on); t.setAttribute("aria-pressed", on); });
      fShow.value = show;
      const p = new URLSearchParams();
      if (show) p.set("show", show);
      if (fFlock.value) p.set("flock", fFlock.value);
      if (fRole.value) p.set("role", fRole.value);
      if (text) p.set("q", q.value.trim());
      if (sortKey) { p.set("sort", sortKey); if (sortDir < 0) p.set("dir", "desc"); }
      history.replaceState(null, "", location.pathname + (p.toString() ? "?" + p : "") + location.hash);
    }

    tiles.forEach(t => t.addEventListener("click", () => {
      show = show === t.dataset.o ? "" : t.dataset.o;
      apply();
      document.getElementById("rows").closest("table").scrollIntoView({ behavior: "smooth", block: "start" });
    }));
    ths.forEach(th => th.querySelector("button.sort").addEventListener("click", () => {
      const key = th.dataset.sort;
      if (sortKey !== key) { sortKey = key; sortDir = 1; }
      else if (sortDir > 0) sortDir = -1;
      else { sortKey = ""; sortDir = 1; }
      apply();
    }));
    fShow.addEventListener("change", () => { show = fShow.value; apply(); });
    q.addEventListener("input", apply);
    fFlock.addEventListener("change", apply);
    fRole.addEventListener("change", apply);
    document.getElementById("f-clear").addEventListener("click", () => {
      show = ""; q.value = ""; fFlock.value = ""; fRole.value = ""; sortKey = ""; sortDir = 1; apply();
    });
    document.getElementById("print-btn").addEventListener("click", () => window.print());
    apply();

    if (location.hash.length > 1) {
      const want = decodeURIComponent(location.hash.slice(1));
      const el = document.getElementById(want) ||
        Array.from(document.querySelectorAll("tr[data-row]")).find(tr => tr.dataset.row === want);
      if (el) { el.classList.add("hit"); el.scrollIntoView({ block: "center" }); }
    }
  }

  fetch("data/sb34_policies.json?v=" + Date.now())
    .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
    .then(render)
    .catch(err => {
      document.getElementById("app").innerHTML = `<div class="error-box"><h1 style="margin-top:0">Failed to load the policy list</h1><p>${esc(err.message || String(err))}</p></div>`;
    });
})();
