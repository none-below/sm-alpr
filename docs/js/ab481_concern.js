// AB 481 concern email builder (docs/ab481_concern.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// The wording comes from the phrase grammar in ab481_concern_text.js, seeded
// per visitor so each email reads differently. Typing in the form keeps the
// seed; the Shuffle button picks a new one (and a new set of ticked requests).

(function () {
  "use strict";

  const { WORRIES, ASKS, compose, toHtml, rngFor, shuffleBy } = window.AB481Text;

  const $ = (id) => document.getElementById(id);
  const val = (id) => $(id).value.trim();

  let seed = null;
  let subjectSeed = null;

  function randomSeed() {
    const a = new Uint32Array(2);
    crypto.getRandomValues(a);
    return a[0].toString(36) + a[1].toString(36);
  }
  function newSeed() { seed = randomSeed(); }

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
    if (!m) return prettyDate(todayISO());
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    return d.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  }

  // Raw form values; blank ones are left blank; the grammar words around them.
  function fields() {
    const date = /^\d{4}-\d{2}-\d{2}$/.test(val("f-date")) ? val("f-date") : todayISO();
    return {
      AGENCY: val("f-agency").replace(/^the\s+/i, ""),
      BODY: val("f-body"),
      PLACE: val("f-place"),
      DATE: prettyDate(date),
      YEAR: date.slice(0, 4),
      NAME: val("f-name"),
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

  // Warnings above the email: no name (so no sign-off), nothing picked, or
  // a [BRACKETED] blank left in a hand-edited email.
  let lastOut = null;
  function showBlanks() {
    const notes = [];
    if (lastOut && lastOut.unsigned) notes.push("No name entered, so the email ends without a sign-off. Add your name above if you want to sign it.");
    if (lastOut && lastOut.empty) notes.push("Nothing is picked yet. Tick something that bothers you or a request, or the email only asks for the concern to be logged.");
    const text = $("o-subject").value + "\n" + $("o-body").value;
    const found = [...new Set(text.match(/\[[^\]\n]+\]/g) || [])];
    if (found.length) notes.push(`Fill in or delete before sending: ${found.join("  ·  ")}`);
    const box = $("blanks");
    box.hidden = !notes.length;
    box.replaceChildren(...notes.map((t) => el("div", {}, t)));
  }

  // Gray example text in the own-words box, matched to the first ticked
  // worry (each worry carries its own example). It's only a placeholder:
  // none of it goes into the email.
  const OWN_GENERIC = "I don't like the idea of police drones flying overhead, and I'd like the department to explain why it needs them.";

  function updateOwnExample() {
    const first = WORRIES.findIndex((_, i) => $("w-" + i).checked);
    $("own-text").placeholder = "For example: " + (first >= 0 ? WORRIES[first].example : OWN_GENERIC);
  }

  // Ticking past the suggested number asks once per list whether to keep
  // it. OK keeps the tick; Cancel takes it back off.
  const LIMITS = {
    worries: { max: 3, list: () => document.querySelectorAll("#worries input:checked"),
      msg: "That's more than three worries. A long list can make the email read like a form letter, and a couple of worries, ideally in your own words, usually carry more weight.\n\nKeep this one ticked?" },
    asks: { max: 6, list: () => document.querySelectorAll("#concerns input:checked"),
      msg: "That's more than six requests. A shorter email is more likely to be read closely.\n\nKeep this one ticked?" },
  };
  const warned = {};
  function tooMany(cb, kind) {
    const lim = LIMITS[kind];
    if (cb.checked && !warned[kind] && lim.list().length > lim.max) {
      warned[kind] = true;
      if (!window.confirm(lim.msg)) cb.checked = false;
    }
    sync();
  }

  function renderWorries() {
    const root = $("worries");
    const own = el("label", { for: "own-text", class: "own-label" }, "In your own words ",
      el("span", { class: "hint" }, "(optional; the gray text is only an example and isn't sent)"));
    const ta = document.createElement("textarea");
    ta.id = "own-text";
    ta.rows = 3;
    ta.addEventListener("input", sync);
    root.append(own, ta);
    WORRIES.forEach((w, i) => {
      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "w-" + i;
      cb.addEventListener("change", () => tooMany(cb, "worries"));
      label.append(cb, document.createTextNode(w.label));
      root.append(label);
    });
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
      cb.addEventListener("change", () => tooMany(cb, "asks"));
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

  // A random 1-3 of the worries start ticked too, so someone who changes
  // nothing still sends an email with views in it.
  function worriesForSeed() {
    const rng = rngFor(seed, "worry-ticks");
    const idx = shuffleBy(WORRIES.map((_, i) => i), rng);
    return new Set(idx.slice(0, 1 + Math.floor(rng() * 3)));
  }

  function applyTicks() {
    const worries = worriesForSeed();
    WORRIES.forEach((_, i) => { $("w-" + i).checked = worries.has(i); });
    const ticked = tickedForSeed();
    for (const c of ASKS) $("c-" + c.id).checked = ticked.has(c.id);
    skipChannelIfPublished();
  }

  // The "A real way to file concerns" request asks the department to create
  // and publish a route for concerns. For a department we know already
  // publishes an AB 481 contact (the one the sender is using), swap it for
  // another random request. A tick by hand stays until the next pick or
  // Shuffle, which re-pick the ticks anyway.
  function skipChannelIfPublished() {
    const a = current ? directory[current.idx] : null;
    const box = $("c-channel");
    // Mail-only routes still deserve the request: senders can't use them by email.
    if (!a || a.ab481_route !== true || !a.to || a.to_type === "mail" || !box.checked) return;
    box.checked = false;
    const rest = shuffleBy(ASKS.map((x) => x.id).filter((id) => id !== "channel" && !$("c-" + id).checked), rngFor(seed, "channel-swap"));
    if (rest.length) $("c-" + rest[0]).checked = true;
  }

  function sync() {
    const p = picked();
    const out = compose(seed, fields(), p, subjectSeed);
    $("worries").classList.toggle("on", Boolean(p.worries.length || p.own));
    for (const c of ASKS) {
      $("c-" + c.id).closest(".concern").classList.toggle("on", $("c-" + c.id).checked);
      document.querySelector(`.preview[data-id="${c.id}"]`).textContent = out.preview(c.id);
    }
    lastOut = out;
    updateOwnExample();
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
    const agency = f.AGENCY || "your police department or sheriff";
    const entry = current ? directory[current.idx] : null;
    const lines = [
      `You sent ${agency} an AB 481 concern on ${f.DATE}.`,
      `Its annual military equipment report covering ${year} goes to the ${f.BODY || "council or board"} sometime in ${year + 1}. The date varies by department, so if it isn't out yet, check again later.`,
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

  // The email goes on the clipboard twice: plain text, and simple HTML with
  // real lists and bold labels, which Gmail and Outlook use when pasting.
  async function copy(targetId, btn) {
    const box = $(targetId);
    const text = box.value;
    try {
      if (targetId === "o-body" && window.ClipboardItem && navigator.clipboard.write) {
        await navigator.clipboard.write([new ClipboardItem({
          "text/plain": new Blob([text], { type: "text/plain" }),
          "text/html": new Blob([toHtml(text)], { type: "text/html" }),
        })]);
      } else {
        await navigator.clipboard.writeText(text);
      }
    } catch (e) {
      box.select();
      document.execCommand("copy");
    }
    const warn = /\[[^\]\n]+\]/.test(text) ? " It still has a [blank] in it." : "";
    flash((targetId === "o-subject" ? "Subject copied." : "Email copied.") + warn);
    // Feedback on the button itself, which is in view on a phone.
    if (btn) {
      const was = btn.textContent;
      btn.textContent = "Copied";
      setTimeout(() => { btn.textContent = was; }, 1500);
    }
  }

  // ---- Bay Area directory (data/ab481_directory.json) ----
  // A "choice" is a place a resident might live: a city with its own police,
  // a city served by a sheriff or a shared police authority, an
  // unincorporated area, or a regional agency (transit, campus, parks).
  // Choosing one fills the form from that agency's record, with the city as
  // the place.
  let directory = [];
  let choices = [];
  let current = null;
  let active = -1;

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    n.append(...kids.filter((k) => k !== null && k !== undefined));
    return n;
  }

  const countyLabel = (c) => (c === "San Francisco" ? "San Francisco" : `${c} County`);
  const REGIONAL = new Set(["campus", "transit", "parks"]);

  function buildChoices() {
    const out = [];
    directory.forEach((a, i) => {
      const add = (label, place) => out.push({
        label, place, idx: i, county: a.county, agency: a.name,
        group: REGIONAL.has(a.kind) ? "other" : "city",
      });
      if (a.kind === "sheriff") {
        out.push({ label: a.name, place: a.place, idx: i, county: a.county, agency: a.name, group: "county" });
        if (a.county !== "San Francisco") add(`Unincorporated ${countyLabel(a.county)}`, a.place);
      } else if (!a.place.includes(", ")) {
        add(a.place, a.place);
      }
      for (const c of a.contract_cities || []) add(c, c);
      // Regional agencies also appear in the pickers of the other counties
      // they serve, but only once in search results.
      if (REGIONAL.has(a.kind)) {
        for (const county of a.also_counties || []) {
          out.push({ label: a.place.includes(", ") ? a.name : a.place, place: a.place, idx: i, county, agency: a.name, group: "other", extra: true });
        }
      }
    });
    out.forEach((c) => {
      c.text = c.agency.toLowerCase().startsWith(c.label.toLowerCase()) ? c.label : `${c.label} (${c.agency})`;
      c.hay = `${c.label} ${c.agency} ${countyLabel(c.county)}`.toLowerCase();
    });
    return out.sort((x, y) => x.label.localeCompare(y.label));
  }

  async function loadDirectory() {
    try {
      const res = await fetch("data/ab481_directory.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(res.status);
      directory = (await res.json()).agencies;
    } catch (e) {
      document.querySelector(".finder").hidden = true;
      return;
    }
    choices = buildChoices();

    const county = $("f-county");
    for (const c of [...new Set(directory.map((a) => a.county))].sort()) {
      county.append(el("option", { value: c }, countyLabel(c)));
    }
    county.append(el("option", { value: "other" }, "Other (outside the Bay Area)"));
    county.addEventListener("change", () => {
      if (county.value === "other") { otherCounty(); return; }
      fillCities(county.value);
    });
    $("f-city").addEventListener("change", () => {
      const v = $("f-city").value;
      if (v !== "") choose(choices[Number(v)], false);
    });

    const search = $("f-search");
    search.addEventListener("input", () => showResults(search.value));
    search.addEventListener("focus", () => { if (search.value && !current) showResults(search.value); });
    search.addEventListener("keydown", onSearchKey);
    search.addEventListener("blur", () => setTimeout(hideResults, 150));
  }

  // Outside the Bay Area: no directory entry, so clear what a pick filled
  // in and let the sender type their department.
  function otherCounty() {
    fillCities("");
    if (current) {
      for (const id of ["f-agency", "f-body", "f-place"]) $(id).value = "";
      current = null;
      $("f-search").value = "";
    }
    $("dest").hidden = true;
    $("dest").replaceChildren();
    genericDest();
    sync();
    $("f-agency").focus();
  }

  function fillCities(county, selectedIdx) {
    const city = $("f-city");
    city.replaceChildren(el("option", { value: "" }, "City or area…"));
    city.disabled = !county;
    if (!county) return;
    const groups = { county: el("optgroup", { label: "County" }), city: el("optgroup", { label: "Cities and areas" }), other: el("optgroup", { label: "Transit, campus and park police" }) };
    choices.forEach((c, i) => {
      if (c.county !== county) return;
      const o = el("option", { value: String(i) }, c.text);
      if (i === selectedIdx) o.selected = true;
      groups[c.group].append(o);
    });
    for (const g of Object.values(groups)) if (g.children.length) city.append(g);
  }

  function matches(q) {
    // Same splitter for the query and the names, so "St. Helena",
    // "sheriff's" and "Los Gatos/Monte Sereno" match.
    const tokens = q.toLowerCase().split(/[\s/(),.'-]+/).filter(Boolean);
    if (!tokens.length) return [];
    const hits = choices
      .map((c, i) => ({ c, i }))
      .filter(({ c }) => !c.extra)
      .filter(({ c }) => tokens.every((t) => c.hay.split(/[\s/(),.'-]+/).some((w) => w.startsWith(t))));
    // Best first: the place or agency named by what was typed, then other
    // names containing it, then places that only match on their county.
    const phrase = tokens.join(" ");
    const words = (s) => s.toLowerCase().split(/[\s/(),.'-]+/);
    const score = (c) => {
      const label = c.label.toLowerCase();
      const agency = c.agency.toLowerCase();
      if (label === phrase) return 6;
      if (label.startsWith(phrase)) return c.group === "county" ? 5 : 4;
      if (agency.startsWith(phrase)) return 3;
      if (tokens.every((t) => words(`${label} ${agency}`).some((w) => w.startsWith(t)))) return 2;
      return 0;
    };
    hits.forEach((h) => { h.s = score(h.c); });
    hits.sort((a, b) => (b.s - a.s) || a.c.label.localeCompare(b.c.label));
    return hits.slice(0, 12);
  }

  function showResults(q) {
    const list = $("f-results");
    list.replaceChildren();
    active = -1;
    if (!q.trim()) { hideResults(); return; }
    const hits = matches(q);
    if (!hits.length) {
      list.append(el("li", { class: "none" }, "No Bay Area match. Fill in the fields below yourself."));
    }
    hits.forEach(({ c, i }, n) => {
      const li = el("li", { role: "option", id: `res-${n}`, "data-idx": String(i), "aria-selected": "false" },
        c.label, el("span", { class: "sub" }, `${c.agency}, ${countyLabel(c.county)}`));
      li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(c, true); });
      list.append(li);
    });
    list.hidden = false;
    $("f-search").setAttribute("aria-expanded", "true");
  }

  function hideResults() {
    $("f-results").hidden = true;
    $("f-search").setAttribute("aria-expanded", "false");
    $("f-search").removeAttribute("aria-activedescendant");
  }

  function onSearchKey(e) {
    const items = [...$("f-results").querySelectorAll("li[role=option]")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if ($("f-results").hidden) showResults($("f-search").value);
      if (!items.length) return;
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items.forEach((li, n) => li.setAttribute("aria-selected", String(n === active)));
      $("f-search").setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      const li = items[active >= 0 ? active : 0];
      if (li) { e.preventDefault(); choose(choices[Number(li.dataset.idx)], true); }
    } else if (e.key === "Escape") {
      hideResults();
    }
  }

  function copyButton(text) {
    const b = el("button", { type: "button", class: "copy" }, "Copy");
    b.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text);
        b.textContent = "Copied";
      } catch (e) {
        b.textContent = "Select and copy it";
      }
      setTimeout(() => { b.textContent = "Copy"; }, 1500);
    });
    return b;
  }

  function choose(c, fromSearch) {
    current = c;
    const a = directory[c.idx];
    hideResults();
    $("f-search").value = c.text;
    $("f-county").value = c.county;
    fillCities(c.county, choices.indexOf(c));
    $("f-agency").value = a.name;
    $("f-body").value = a.body;
    // A campus, transit or park police place name reads wrong in the email
    // ("inside BART"), so leave it blank: the email says "the department's
    // jurisdiction" instead.
    $("f-place").value = REGIONAL.has(a.kind) ? "" : c.place;
    renderDest(a);
    skipChannelIfPublished();
    sync();
    if (fromSearch) $("f-search").blur();
  }

  // Before a department is picked (or outside the Bay Area): say where to
  // find the addresses instead of leaving the spot by the subject empty.
  function genericDest() {
    const d = $("dest-send");
    d.replaceChildren(
      el("div", { class: "line" }, el("span", { class: "k" }, "To:"), "the department's email, from its website's contact page"),
      el("div", { class: "line" }, el("span", { class: "k" }, "Cc:"), "your city clerk (for a sheriff, the clerk of the board of supervisors)"));
    d.hidden = false;
  }

  function shortUrl(u) {
    const s = u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
    return s.length > 60 ? s.slice(0, 57) + "…" : s;
  }

  function renderDest(a) {
    fillDest($("dest"), a, true);
    fillDest($("dest-send"), a, false);
  }

  function fillDest(dest, a, full) {
    dest.replaceChildren();
    if (a.to && a.to_type === "email") {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "To:"), el("code", {}, a.to), copyButton(a.to)));
    } else if (a.to && a.to_type === "web_form") {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Send:"),
        "paste the email into ", el("a", { href: a.to, target: "_blank", rel: "noopener" }, "this form"), "."));
    } else if (a.to && a.to_type === "contact_page") {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Send:"),
        a.ab481_route === true ? "use the department's AB 481 form or contact options on " : "we didn't find a general email for concerns. Use the contact options on ",
        el("a", { href: a.to, target: "_blank", rel: "noopener" }, "this page"), "."));
    } else if (a.to) {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Mail:"), a.to));
    } else {
      // Checked but no usable address (none published, or only a staff
      // member's own inbox that the AB 481 policy doesn't name), versus not
      // checked yet.
      dest.append(el("div", { class: "line" }, a.source
        ? "We didn't find a general address for this department. Use the contact page on its website, or hand it in at the front desk."
        : "We haven't verified an address for this department yet. Use the contact page on its website."));
    }
    if (a.cc) {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Cc:"), el("code", {}, a.cc), copyButton(a.cc)));
    } else if (!full && !/clerk/i.test(a.to || "")) {
      dest.append(el("div", { class: "line" }, el("span", { class: "k" }, "Cc:"), a.kind === "sheriff" ? "the clerk of the board of supervisors" : a.kind === "city_pd" ? "your city clerk (optional)" : "the clerk of its governing board (optional)"));
    }
    const caveat = "These addresses were gathered by automated research from agency websites, so they may be out of date or wrong. Check the department's own website if you can.";
    // Our best guess at the department's own page (its AB 481 page, contact
    // page or site), so the sender can check the address there.
    const site = a.site ? el("div", { class: "src" }, "Department's website (our best guess): ",
      el("a", { href: a.site, target: "_blank", rel: "noopener" }, shortUrl(a.site))) : null;
    if (!full) {
      if (a.to || a.cc) dest.append(el("div", { class: "src" }, caveat));
      if (site) dest.append(site);
      dest.hidden = false;
      return;
    }
    if (a.ab481_route === true) {
      dest.append(el("div", { class: "flag" }, "This department publishes a contact for AB 481 concerns."));
    } else if (a.ab481_route === null && a.to) {
      dest.append(el("div", { class: "flag" }, "We couldn't tell whether this department has a separate contact for AB 481 concerns, so this is the best address we found. The email asks for it to be logged as an AB 481 concern."));
    } else if (a.ab481_route === false && a.to) {
      dest.append(el("div", { class: "flag" }, /clerk/i.test(a.to)
        ? "This address is the city or town clerk's. The email asks for it to be logged as an AB 481 concern about equipment, not a complaint about an officer."
        : "We didn't find a contact for AB 481 concerns, so this is the department's general or complaints address. The email asks for it to be logged as an AB 481 concern about equipment, not a complaint about an officer."));
    }
    if (a.source) {
      dest.append(el("div", { class: "src" }, "Source: ", el("a", { href: a.source, target: "_blank", rel: "noopener" }, "where we found it"), ` · checked ${a.checked}`));
    }
    if (a.to || a.cc) dest.append(el("div", { class: "src" }, caveat));
    if (site) dest.append(site);
    dest.hidden = false;
  }

  function init() {
    newSeed();
    subjectSeed = randomSeed();
    genericDest();
    loadDirectory();
    $("f-date").value = todayISO();
    renderWorries();
    renderConcerns();
    applyTicks();
    for (const id of ["f-agency", "f-body", "f-place", "f-date", "f-name", "f-contact"]) {
      $(id).addEventListener("input", sync);
    }
    // Typing a different department after a pick: the picked addresses,
    // body and place no longer apply. An edit that keeps the same name
    // ("San Mateo Police Dept.", "Hayward PD") keeps them. Every distinctive
    // word must match both ways, so "San Jose" doesn't pass for "San Mateo"
    // or "East Palo Alto" for "Palo Alto". A word still being typed counts
    // if it starts a word it could become.
    const GENERIC = ["police", "department", "dept", "pd", "sheriff", "sheriffs", "office", "county", "city", "of", "the", "and", "district", "university", "community", "college", "so", "dps"];
    const words = (s) => s.toLowerCase().replace(/'/g, "").split(/[^a-z]+/).filter((w) => w.length > 1);
    const sameName = (pickedName, typedName) => {
      // A name that joins two towns ("Los Gatos/Monte Sereno") also matches
      // either town alone.
      const alts = [pickedName, ...(pickedName.includes("/") ? pickedName.split("/") : [])];
      const typed = words(typedName).filter((w) => !GENERIC.some((g) => g.startsWith(w)));
      return alts.some((alt) => {
        const picked = words(alt).filter((w) => !GENERIC.includes(w));
        return picked.length > 0
          && typed.every((t) => picked.some((p) => p.startsWith(t)))
          && picked.every((p) => typed.some((t) => p.startsWith(t)));
      });
    };
    $("f-agency").addEventListener("input", () => {
      if (!current) return;
      const pickedName = directory[current.idx].name, typedName = val("f-agency");
      // Same town but sheriff swapped for police (or back) is a different
      // department, so that resets too.
      const role = (s) => (/sheriff/i.test(s) ? "s" : /police/i.test(s) ? "p" : "");
      const was = role(pickedName), now = role(typedName);
      const sameRole = !now || !was || now === was;
      if (sameRole && sameName(pickedName, typedName)) return;
      current = null;
      $("dest").hidden = true;
      $("dest").replaceChildren();
      $("f-search").value = "";
      $("f-county").value = "";
      fillCities("");
      $("f-body").value = "";
      $("f-place").value = "";
      genericDest();
      sync();
    });
    $("o-body").addEventListener("input", showBlanks);
    $("o-subject").addEventListener("input", showBlanks);
    $("ics-link").addEventListener("click", downloadIcs);
    for (const btn of document.querySelectorAll("button.copy[data-target]")) {
      btn.addEventListener("click", () => copy(btn.dataset.target, btn));
    }
    $("shuffle").addEventListener("click", () => {
      newSeed();
      applyTicks();
      sync();
      flash("Email shuffled.");
    });
    $("shuffle-subject").addEventListener("click", () => {
      subjectSeed = randomSeed();
      sync();
      flash("Subject shuffled.");
    });
    sync();
  }

  init();
})();
