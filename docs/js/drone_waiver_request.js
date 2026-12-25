// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 zero-below
//
// Drone waiver records-request builder (docs/drone_waiver_request.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// Agencies, waivers and condition numbers come from data/faa_waivers.json
// (scripts/faa_waiver_directory.py); the wording is in drone_waiver_text.js.

(function () {
  "use strict";

  const { LAWS, kind, lawFor, prettyDate, waiverOn, requestA, requestB } = window.DroneWaiverText;
  const $ = (id) => document.getElementById(id);
  const val = (id) => $(id).value.trim();

  let agencies = [];
  let conditions = [];
  let current = null;   // the picked agency
  let active = -1;      // highlighted search result

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    n.append(...kids.filter((k) => k !== null && k !== undefined));
    return n;
  }
  const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener" }, text);

  function todayISO() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  const condOf = (w) => (w && w.conditions !== null ? conditions[w.conditions] : null);
  const pickedWaiver = () => (current ? current.waivers[Number($("f-waiver").value)] || null : null);

  // ---- output ----
  function sync() {
    const f = { agency: val("f-agency"), law: val("f-law"), name: val("f-name"), contact: val("f-contact") };
    const w = pickedWaiver();
    const day = $("f-day").value;
    const onDay = current && day ? waiverOn(current.waivers, day) : null;
    $("o-a").value = requestA(f, w, condOf(w));
    $("o-b").value = requestB(f, day, val("f-ids"), onDay, condOf(onDay));
    showWaiver(w);
    showBlanks();
  }

  function showBlanks() {
    for (const [box, note] of [["o-a", "blanks-a"], ["o-b", "blanks-b"]]) {
      const found = [...new Set($(box).value.match(/\[[^\]\n]+\]/g) || [])];
      $(note).hidden = !found.length;
      $(note).textContent = found.length ? `Fill in before sending: ${found.join("  ·  ")}` : "";
    }
  }

  function showWaiver(w) {
    const box = $("waiver-info");
    box.replaceChildren();
    box.hidden = !w;
    if (!w) return;
    const c = condOf(w);
    box.append(el("div", {}, link(w.pdf, `Read waiver ${w.number}`), ` (PDF, faa.gov). Issued ${prettyDate(w.issued)}, expires ${prettyDate(w.expires)}.`));
    if (!c) {
      box.append(el("div", { class: "flag" }, "This waiver's conditions don't match the FAA's usual wording, so Request A leaves out the items that cite them. Read the PDF to see what it requires."));
      return;
    }
    const bits = [`flying above the map ceiling: ${c.grid.sp}`, c.pilots && `pilot list: ${c.pilots.sp}`, c.drones && `drone list: ${c.drones.sp}`,
      c.time && `flight times: ${c.time.sp}`, c.report && `near misses: ${c.report.sp}`, c.sgi && `emergencies: ${c.sgi.sp}`].filter(Boolean);
    box.append(el("div", { class: "src" }, `Special Provision numbers: ${bits.join("; ")}.`));
    if (c.supplemental) box.append(el("div", { class: "flag" }, "This waiver says the separate permission must be a \"supplemental Certificate of Authorization that specifically references\" it, so look for the waiver number on whatever you get back."));
  }

  // ---- picking an agency ----
  function choose(a, fromSearch) {
    current = a;
    hideResults();
    $("f-search").value = `${a.name}, ${a.state}`;
    $("f-state").value = a.state;
    fillAgencies(a.state, a);
    $("f-agency").value = a.name;
    $("f-law").value = lawFor(a);
    const sel = $("f-waiver");
    sel.replaceChildren(...a.waivers.map((w, i) => el("option", { value: String(i) }, `${w.number}, issued ${prettyDate(w.issued)}`)));
    sel.disabled = false;
    showSend(a);
    sync();
    if (fromSearch) $("f-search").blur();
  }

  function clearPick() {
    current = null;
    $("f-search").value = "";
    $("f-waiver").replaceChildren(el("option", { value: "" }, "Pick an agency first"));
    $("f-waiver").disabled = true;
    showSend(null);
  }

  function showSend(a) {
    const box = $("send");
    box.replaceChildren();
    const k = a ? kind(a) : "state";
    if (a && a.portal) {
      box.append(el("div", {}, "Send it through ", link(a.portal.url, "this records portal"), ` (checked ${prettyDate(a.portal.checked)}).`),
        el("div", { class: "src" }, "We matched it by city or county name. Some departments take their own requests, so check the department's website if the portal doesn't list it."));
    } else if (k === "federal") {
      box.append(el("div", {}, "This is a federal agency, so send it as a FOIA request. ", link("https://www.foia.gov/", "foia.gov"), " lists where each agency takes them."));
    } else if (k === "tribal") {
      box.append(el("div", {}, "Tribal governments generally aren't covered by state records laws. Ask the agency what its own rules are, or ask the FAA for its copies through a FOIA request."));
    } else {
      box.append(el("div", {}, a ? "We don't have a records portal link for this agency. " : "", "Look for \"public records request\" on the department's website, or its city or county clerk's page."));
    }
    box.hidden = false;
  }

  function fillAgencies(state, selected) {
    const sel = $("f-pick");
    sel.replaceChildren(el("option", { value: "" }, "Agency…"));
    sel.disabled = !state;
    agencies.forEach((a, i) => {
      if (a.state !== state) return;
      const o = el("option", { value: String(i) }, a.name);
      if (a === selected) o.selected = true;
      sel.append(o);
    });
  }

  // ---- search box ----
  const words = (s) => s.toLowerCase().split(/[\s/(),.'’–-]+/).filter(Boolean);

  function matches(q) {
    const tokens = words(q);
    if (!tokens.length) return [];
    const phrase = tokens.join(" ");
    const score = (a) => {
      const name = words(a.name).join(" ").replace(/^(the )?(city|town|village|county) of /, "");
      const base = name.startsWith(phrase) ? 4 : words(a.city).join(" ").startsWith(phrase) ? 3 : 1;
      return base + (/police|sheriff/i.test(a.name) ? 0.5 : 0);
    };
    return agencies.filter((a) => tokens.every((t) => a.hay.some((w) => w.startsWith(t))))
      .map((a) => ({ a, s: score(a) }))
      .sort((x, y) => y.s - x.s || x.a.name.localeCompare(y.a.name) || x.a.state.localeCompare(y.a.state))
      .slice(0, 12).map((h) => h.a);
  }

  function showResults(q) {
    const box = $("f-results");
    box.replaceChildren();
    active = -1;
    if (!q.trim()) { hideResults(); return; }
    const hits = matches(q);
    if (!hits.length) box.append(el("li", { class: "none" }, "No match on the FAA's list. See the note below."));
    hits.forEach((a, n) => {
      const li = el("li", { role: "option", id: `res-${n}`, "data-idx": String(agencies.indexOf(a)), "aria-selected": "false" },
        a.name, el("span", { class: "sub" }, `${a.city}, ${a.state}`));
      li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(a, true); });
      box.append(li);
    });
    box.hidden = false;
    $("f-search").setAttribute("aria-expanded", "true");
  }

  function hideResults() {
    $("f-results").hidden = true;
    $("f-search").setAttribute("aria-expanded", "false");
    $("f-search").removeAttribute("aria-activedescendant");
  }

  function onSearchKey(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if ($("f-results").hidden) showResults($("f-search").value);
      const items = [...$("f-results").querySelectorAll("li[role=option]")];
      if (!items.length) return;
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items.forEach((li, n) => li.setAttribute("aria-selected", String(n === active)));
      $("f-search").setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      const items = [...$("f-results").querySelectorAll("li[role=option]")];
      const li = items[active >= 0 ? active : 0];
      if (li && !$("f-results").hidden) { e.preventDefault(); choose(agencies[Number(li.dataset.idx)], true); }
    } else if (e.key === "Escape") {
      hideResults();
    }
  }

  // ---- copy ----
  async function copy(btn) {
    const box = $(btn.dataset.target);
    try {
      await navigator.clipboard.writeText(box.value);
    } catch (e) {
      box.select();
      document.execCommand("copy");
    }
    const was = btn.textContent;
    btn.textContent = "Copied";
    $("copy-status").textContent = /\[[^\]\n]+\]/.test(box.value) ? "Copied. It still has a [blank] in it." : "Copied.";
    setTimeout(() => { btn.textContent = was; $("copy-status").textContent = ""; }, 2000);
  }

  async function load() {
    try {
      const res = await fetch("data/faa_waivers.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(res.status);
      const doc = await res.json();
      agencies = doc.agencies;
      conditions = doc.conditions;
      agencies.forEach((a) => { a.hay = words(`${a.name} ${a.city} ${a.state}`); });
      $("as-of").textContent = `The agency list is the FAA's, as of ${prettyDate(doc.as_of)}: ${agencies.length.toLocaleString("en-US")} agencies.`;
      for (const s of [...new Set(agencies.map((a) => a.state))].sort()) $("f-state").append(el("option", { value: s }, s));
    } catch (e) {
      $("finder").hidden = true;
      $("as-of").textContent = "The agency list didn't load, so fill in the fields below yourself.";
    }
  }

  function init() {
    clearPick();
    for (const law of Object.values(LAWS)) $("law-list").append(el("option", { value: law }));
    $("f-day").max = todayISO();
    for (const id of ["f-agency", "f-law", "f-waiver", "f-day", "f-ids", "f-name", "f-contact"]) $(id).addEventListener("input", sync);
    // A different agency typed over a pick: its waivers no longer apply.
    $("f-agency").addEventListener("change", () => {
      if (current && !val("f-agency").toLowerCase().includes(words(current.name).find((w) => !["the", "city", "town", "county", "of"].includes(w)))) {
        clearPick();
        sync();
      }
    });
    $("f-search").addEventListener("input", () => showResults($("f-search").value));
    $("f-search").addEventListener("keydown", onSearchKey);
    $("f-search").addEventListener("blur", () => setTimeout(hideResults, 150));
    $("f-state").addEventListener("change", () => fillAgencies($("f-state").value));
    $("f-pick").addEventListener("change", () => { if ($("f-pick").value !== "") choose(agencies[Number($("f-pick").value)], false); });
    for (const id of ["o-a", "o-b"]) $(id).addEventListener("input", showBlanks);
    for (const b of document.querySelectorAll("button.copy[data-target]")) b.addEventListener("click", () => copy(b));
    load();
    sync();
  }

  init();
})();
