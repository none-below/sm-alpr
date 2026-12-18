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

  function init() {
    newSeed();
    $("f-date").value = todayISO();
    renderWorries();
    renderConcerns();
    applyTicks();
    for (const id of ["f-agency", "f-body", "f-place", "f-date", "f-name", "f-contact"]) {
      $(id).addEventListener("input", sync);
    }
    $("o-body").addEventListener("input", showBlanks);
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
