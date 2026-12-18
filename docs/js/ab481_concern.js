// AB 481 concern email builder (docs/ab481_concern.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// The wording comes from the phrase grammar in ab481_concern_text.js, seeded
// per visitor so each email reads differently. Typing in the form keeps the
// seed; the Shuffle button picks a new one (and a new set of ticked requests).

(function () {
  "use strict";

  const { WORRIES, ASKS, compose, rngFor, shuffleBy } = window.AB481Text;

  const $ = (id) => document.getElementById(id);
  const val = (id) => $(id).value.trim();

  let seed = null;

  function newSeed() {
    const a = new Uint32Array(2);
    crypto.getRandomValues(a);
    seed = a[0].toString(36) + a[1].toString(36);
  }

  // A random 4-6 of the requests start ticked, so a group of senders covers
  // every item between them without each email carrying all ten.
  function tickedForSeed() {
    const rng = rngFor(seed, "ticks");
    const ids = shuffleBy(ASKS.map((a) => a.id), rng);
    return new Set(ids.slice(0, 4 + Math.floor(rng() * 3)));
  }

  function todayISO() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function prettyDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
    if (!m) return "[DATE]";
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    return d.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  }

  function fields() {
    const date = val("f-date");
    const m = /^(\d{4})-/.exec(date);
    return {
      AGENCY: val("f-agency").replace(/^the\s+/i, "") || "[DEPARTMENT]",
      BODY: val("f-body") || "[CITY COUNCIL / BOARD OF SUPERVISORS]",
      PLACE: val("f-place") || "[CITY OR COUNTY]",
      DATE: prettyDate(date),
      YEAR: m ? m[1] : "[YEAR]",
      NAME: val("f-name") || "[YOUR NAME]",
      CONTACT: val("f-contact"),
    };
  }

  function picked() {
    return {
      worries: WORRIES.map((_, i) => i).filter((i) => $("w-" + i).checked),
      own: $("own-text").value.trim(),
      asks: ASKS.map((a) => a.id).filter((id) => $("c-" + id).checked),
    };
  }

  function showBlanks() {
    const text = $("o-subject").value + "\n" + $("o-body").value;
    const found = [...new Set(text.match(/\[[^\]\n]+\]/g) || [])];
    const box = $("blanks");
    box.hidden = !found.length;
    box.textContent = found.length ? `Still to fill in (${found.length}): ` + found.join("  ·  ") : "";
  }

  function renderWorries() {
    const root = $("worries");
    WORRIES.forEach((w, i) => {
      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "w-" + i;
      cb.addEventListener("change", sync);
      label.append(cb, document.createTextNode(w.label));
      root.append(label);
    });
    const ta = document.createElement("textarea");
    ta.id = "own-text";
    ta.rows = 3;
    ta.placeholder = "Or in your own words: I'm concerned about…";
    ta.setAttribute("aria-label", "Your concern in your own words");
    ta.addEventListener("input", sync);
    root.append(ta);
  }

  function renderConcerns() {
    const root = $("concerns");
    for (const c of ASKS) {
      const box = document.createElement("div");
      box.className = "concern";

      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "c-" + c.id;
      cb.addEventListener("change", sync);
      label.append(cb, document.createTextNode(c.title));

      const what = document.createElement("div");
      what.className = "when";
      what.textContent = c.what;

      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Show the paragraph";
      const prev = document.createElement("div");
      prev.className = "preview";
      prev.dataset.id = c.id;
      details.append(summary, prev);

      box.append(label, what, details);
      root.append(box);
    }
  }

  function applyTicks() {
    const ticked = tickedForSeed();
    for (const c of ASKS) $("c-" + c.id).checked = ticked.has(c.id);
  }

  function sync() {
    const p = picked();
    const out = compose(seed, fields(), p);
    $("worries").classList.toggle("on", Boolean(p.worries.length || p.own));
    for (const c of ASKS) {
      $("c-" + c.id).closest(".concern").classList.toggle("on", $("c-" + c.id).checked);
      document.querySelector(`.preview[data-id="${c.id}"]`).textContent = out.preview(c.id);
    }
    $("o-subject").value = out.subject;
    $("o-body").value = out.body;
    showBlanks();
    updateGcal();
  }

  // ---- Calendar reminder to check the next report ----
  // Two all-day reminders in the year after the email: Feb 1 (reports start
  // going to councils) and Apr 1 (check again if it hasn't appeared).
  function reminderInfo() {
    const f = fields();
    const year = /^\d{4}$/.test(f.YEAR) ? Number(f.YEAR) : new Date().getFullYear();
    const agency = f.AGENCY.startsWith("[") ? "your police department or sheriff" : f.AGENCY;
    const pick = $("f-pick") && $("f-pick").value;
    const entry = pick && pick !== "other" ? directory[Number(pick.split("|")[0])] : null;
    const lines = [
      `You sent ${agency} an AB 481 concern on ${f.DATE.startsWith("[") ? "[date]" : f.DATE}.`,
      `Its annual military equipment report covering ${year} usually goes to the ${f.BODY.startsWith("[") ? "council or board" : f.BODY} between February and April.`,
      "Look for it on the agenda or the department's AB 481 page, and check whether your concern is summarized.",
      "If it isn't, say so in public comment at that meeting.",
    ];
    if (entry && entry.source) lines.push(`Where we found the department's contact: ${entry.source}`);
    lines.push(`Template: ${location.href.split("#")[0].split("?")[0]}`);
    return {
      title: `Check ${agency}'s AB 481 report`,
      details: lines.join("\n"),
      dates: [`${year + 1}0201`, `${year + 1}0401`],
    };
  }

  function icsEscape(s) {
    return s.replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
  }
  function icsFold(line) {
    const out = [];
    while (line.length > 74) { out.push(line.slice(0, 74)); line = " " + line.slice(74); }
    out.push(line);
    return out.join("\r\n");
  }
  function nextDay(ymd) {
    const d = new Date(Number(ymd.slice(0, 4)), Number(ymd.slice(4, 6)) - 1, Number(ymd.slice(6, 8)) + 1);
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
  }

  function downloadIcs(ev) {
    ev.preventDefault();
    const r = reminderInfo();
    const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
    const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//none-below//AB 481 concern reminder//EN", "CALSCALE:GREGORIAN"];
    r.dates.forEach((d, i) => {
      lines.push(
        "BEGIN:VEVENT",
        `UID:ab481-${d}-${seed}-${i}@none-below.github.io`,
        `DTSTAMP:${stamp}`,
        `DTSTART;VALUE=DATE:${d}`,
        `DTEND;VALUE=DATE:${nextDay(d)}`,
        icsFold(`SUMMARY:${icsEscape(i === 0 ? r.title : r.title + " (check again)")}`),
        icsFold(`DESCRIPTION:${icsEscape(r.details)}`),
        "BEGIN:VALARM", "ACTION:DISPLAY", icsFold(`DESCRIPTION:${icsEscape(r.title)}`), "TRIGGER;RELATED=START:PT9H", "END:VALARM",
        "END:VEVENT",
      );
    });
    lines.push("END:VCALENDAR");
    const blob = new Blob([lines.join("\r\n") + "\r\n"], { type: "text/calendar;charset=utf-8" });
    const a = el("a", { href: URL.createObjectURL(blob), download: "ab481-report-reminder.ics" });
    document.body.append(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  function updateGcal() {
    const r = reminderInfo();
    const d = r.dates[0];
    const q = new URLSearchParams({ action: "TEMPLATE", text: r.title, dates: `${d}/${nextDay(d)}`, details: r.details });
    $("gcal-link").href = "https://calendar.google.com/calendar/render?" + q.toString();
  }

  function flash(msg) {
    const status = $("copy-status");
    status.textContent = msg;
    setTimeout(() => { status.textContent = ""; }, 2500);
  }

  async function copy(targetId) {
    const el = $(targetId);
    try {
      await navigator.clipboard.writeText(el.value);
    } catch (e) {
      el.select();
      document.execCommand("copy");
    }
    flash(targetId === "o-subject" ? "Subject copied." : "Email copied.");
  }

  // ---- Bay Area directory (data/ab481_directory.json) ----
  // Each option is an agency, or a contract city served by a sheriff (the
  // city name becomes the place, the sheriff's record supplies the rest).
  let directory = [];

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    n.append(...kids.filter((k) => k !== null && k !== undefined));
    return n;
  }

  async function loadDirectory() {
    let data;
    try {
      const res = await fetch("data/ab481_directory.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(res.status);
      data = await res.json();
    } catch (e) {
      $("f-pick").closest(".finder").hidden = true;
      return;
    }
    directory = data.agencies;
    const byCounty = new Map();
    directory.forEach((a, i) => {
      const opts = byCounty.get(a.county) || [];
      opts.push({ label: a.kind === "sheriff" ? `${a.place} (Sheriff's Office)` : a.name, value: `${i}` });
      for (const city of a.contract_cities || []) {
        opts.push({ label: `${city} (served by ${a.name})`, value: `${i}|${city}` });
      }
      byCounty.set(a.county, opts);
    });
    const pick = $("f-pick");
    for (const county of [...byCounty.keys()].sort()) {
      const group = el("optgroup", { label: county === "San Francisco" ? "San Francisco" : `${county} County` });
      for (const o of byCounty.get(county).sort((x, y) => x.label.localeCompare(y.label))) {
        group.append(el("option", { value: o.value }, o.label));
      }
      pick.append(group);
    }
    pick.append(el("option", { value: "other" }, "Somewhere else / not listed"));
    pick.addEventListener("change", onPick);
  }

  function copyButton(text) {
    const b = el("button", { type: "button", class: "copy" }, "Copy");
    b.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(text); } catch (e) { /* select fallback not needed for short text */ }
      b.textContent = "Copied";
      setTimeout(() => { b.textContent = "Copy"; }, 1500);
    });
    return b;
  }

  function onPick() {
    const v = $("f-pick").value;
    const dest = $("dest");
    dest.replaceChildren();
    if (!v || v === "other") { dest.hidden = true; return; }
    const [idx, city] = v.split("|");
    const a = directory[Number(idx)];
    $("f-agency").value = a.name;
    $("f-body").value = a.body;
    $("f-place").value = city || a.place;

    if (a.to && a.to_type === "email") {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "To:"), el("code", {}, a.to), copyButton(a.to)));
    } else if (a.to && a.to_type === "web_form") {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Send:"),
        "paste the email into ", el("a", { href: a.to, target: "_blank", rel: "noopener" }, "this form"), "."));
    } else if (a.to) {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Mail:"), a.to));
    } else {
      dest.append(el("div", { class: "line" }, "We haven't verified an address for this department yet. Use the contact page on its website."));
    }
    if (a.cc) {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Cc:"), el("code", {}, a.cc), copyButton(a.cc)));
    }
    if (a.ab481_route === true) {
      dest.append(el("div", { class: "flag" }, "This department publishes a contact for AB 481 concerns."));
    } else if (a.ab481_route === false) {
      dest.append(el("div", { class: "flag" }, "We didn't find a contact for AB 481 concerns, so this is the department's general address. Ask for it to be logged as an AB 481 concern, as the email does."));
    }
    if (a.source) {
      dest.append(el("div", { class: "src" }, "Source: ", el("a", { href: a.source, target: "_blank", rel: "noopener" }, "agency page"), ` · checked ${a.checked}`));
    }
    dest.hidden = false;
    sync();
  }

  function init() {
    newSeed();
    loadDirectory();
    $("f-date").value = todayISO();
    renderWorries();
    renderConcerns();
    applyTicks();
    for (const id of ["f-agency", "f-body", "f-place", "f-date", "f-name", "f-contact"]) {
      $(id).addEventListener("input", sync);
    }
    $("o-body").addEventListener("input", showBlanks);
    $("ics-link").addEventListener("click", downloadIcs);
    for (const btn of document.querySelectorAll("button.copy[data-target]")) {
      btn.addEventListener("click", () => copy(btn.dataset.target));
    }
    $("shuffle").addEventListener("click", () => {
      newSeed();
      applyTicks();
      sync();
      flash("Wording shuffled.");
    });
    sync();
  }

  init();
})();
