// AB 481 concern email builder (docs/ab481_concern.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// Written for senders who know nothing about their own department: the email
// states the sender's views and asks the report to show compliance. It never
// asserts a fact about the agency, so it can't be "unfounded."
// Tokens in the ask text: {AGENCY}, {BODY} (the governing body, e.g.
// "city council") and {PLACE} (city or county).

(function () {
  "use strict";

  // Worries are the sender's own views: nothing to look up, nothing to get wrong.
  const WORRIES = [
    "Drones can see into backyards and windows, and I don't want my home or my neighbors' homes filmed.",
    "I don't think drones should be sent to routine calls. They should be kept for real emergencies.",
    "I want to know how long drone video is kept, who can watch it, and whether it's shared with other agencies.",
    "I don't want drones flying over protests or other public gatherings.",
    "The drone program seems to keep growing without the public getting a real say.",
    "I'm worried about what the drone program costs, including officer time.",
  ];
  const WORRY_SUFFIX = "Please include this concern in the next annual report and tell me how the department will address it.";

  // Each ask requests that the report show compliance, so it holds whether or
  // not the agency has complied. Never assert a fact about the agency here:
  // senders are assumed to know nothing about their own department.
  const CONCERNS = [
    {
      id: "approval",
      on: true,
      title: "Show that the council or board approved it",
      what: "Asks for the ordinance number and date, and each model it covers.",
      text: "AB 481 requires the {BODY} to approve a military equipment use policy by ordinance before the department acquires or uses this equipment (section 7071(a)(1)). In the next report, please give the ordinance number and the date it was adopted, and list each type of equipment it covers by model number, since the law treats each model as a separate type (section 7070(f)).",
    },
    {
      id: "renewal",
      on: true,
      title: "Hold the yearly renewal vote",
      what: "Asks for a real vote each year, not just \"received and filed.\"",
      text: "The {BODY} has to review that ordinance at least once a year and vote on whether to renew it (section 7071(e)(1)). As part of that review it must decide, for each type of equipment, whether it still meets the standards for approval (section 7071(e)(2)). I'd like the next report brought to the {BODY} as its own agenda item with that vote, along with the dates of every renewal vote since the ordinance was adopted.",
    },
    {
      id: "drones",
      on: true,
      title: "Report how drones are used",
      what: "Asks for flight counts by purpose, and whether drones are sent to calls.",
      text: "Drones are military equipment under AB 481 (section 7070(c)(1)), and the report has to summarize how each type was used and why (section 7072(a)(1)). The report should give the number of drone flights last year by purpose and by model, say whether the department sends drones to calls as a first responder or flies them from docks, and say when the {BODY} approved those uses (section 7071(a)(1)(E)).",
    },
    {
      id: "cost",
      title: "Count the full cost",
      what: "Asks that officer time and overtime be counted.",
      text: "The report has to give the total yearly cost of each type of equipment, including personnel, training, maintenance and upgrades, and where the money comes from (section 7072(a)(4)). Please include the officer time spent flying, training on and maintaining each type, overtime included.",
    },
    {
      id: "channel",
      title: "A real way to file concerns",
      what: "Asks the department to publish how residents file AB 481 concerns.",
      text: "The use policy is supposed to explain how the public can register complaints or concerns about each type of equipment, and how the department makes sure each one gets a timely answer (section 7070(d)(7)). Please describe that process in the next report, post it on your website, and handle this email under it.",
    },
    {
      id: "posting",
      title: "Post the report and hold the public meeting",
      what: "Asks for the report online and a community meeting within 30 days.",
      text: "The use policy and every annual report have to stay on the department's website for as long as the equipment is available for use (sections 7071(d)(2) and 7072(a)). Within 30 days of releasing each report, the department also has to hold at least one well-publicized, conveniently located community meeting about it (section 7072(b)). Please post the next report as soon as it's released, and tell me the date of the meeting once it's set.",
    },
    {
      id: "collab",
      title: "Other agencies' equipment used here",
      what: "Asks the report to cover sheriff or neighboring-agency drones used locally.",
      text: "Working with another agency to use military equipment inside {PLACE} needs the {BODY}'s approval (section 7071(a)(1)(D)). The report should list each time another agency's drones or other military equipment were used here alongside the department, and where the {BODY} approved it.",
    },
    {
      id: "audits",
      title: "Audits and policy violations",
      what: "Asks whether anyone checked that the equipment was used by the rules.",
      text: "The annual report must include the results of any internal audits, any information about violations of the use policy, and what was done about them (section 7072(a)(3)). Please say whether anyone audited the use of each type of equipment last year and what they found. If no audit was done, the report should say that. The {BODY} is supposed to confirm that past use followed the policy before it renews approval (sections 7071(d)(1)(D) and 7071(e)(2)), and that finding should rest on an actual review.",
    },
    {
      id: "exigent",
      title: "No emergency loophole",
      what: "Asks whether the policy lets the department skip approval in emergencies.",
      text: "AB 481 has no emergency exception to the {BODY}'s approval (section 7071(a)(1)). If the use policy lets the department use or borrow military equipment without approval in an emergency, please say so in the report, list each time that happened last year, and ask the {BODY} to remove that language.",
    },
    {
      id: "openended",
      title: "A closed list of uses",
      what: "Asks that \"including but not limited to\" come out of the list of allowed uses.",
      text: "The use policy has to state the purposes and authorized uses for each type of equipment (section 7070(d)(2)), and any other use needs the {BODY}'s approval first (section 7071(a)(1)(E)). A list of uses that says \"including but not limited to\" puts no limit on use at all. I'd like the report to list every purpose each type was used for last year, and the {BODY} to replace any open-ended wording with a closed list.",
    },
  ];

  const $ = (id) => document.getElementById(id);
  const val = (id) => $(id).value.trim();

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

  function reportYear(iso) {
    const m = /^(\d{4})-/.exec(iso);
    return m ? m[1] : "[YEAR]";
  }

  function fill(text, f) {
    return text
      .replaceAll("{AGENCY}", f.agency)
      .replaceAll("{BODY}", f.body)
      .replaceAll("{PLACE}", f.place);
  }

  function fields() {
    return {
      agency: val("f-agency") || "[DEPARTMENT]",
      body: val("f-body") || "[CITY COUNCIL / BOARD OF SUPERVISORS]",
      place: val("f-place") || "[CITY OR COUNTY]",
      date: val("f-date"),
      name: val("f-name") || "[YOUR NAME]",
      contact: val("f-contact"),
    };
  }

  function worryParagraph() {
    const picked = WORRIES.filter((_, i) => $("w-" + i).checked);
    const own = $("own-text").value.trim();
    if (own) picked.push(own);
    if (!picked.length) return null;
    return picked.join(" ") + " " + WORRY_SUFFIX;
  }

  function build() {
    const f = fields();
    const year = reportYear(f.date);
    const paras = [];
    const worry = worryParagraph();
    if (worry) paras.push(worry);
    for (const c of CONCERNS) if ($("c-" + c.id).checked) paras.push(fill(c.text, f));
    if (!paras.length) paras.push("[PICK WHAT BOTHERS YOU OR AT LEAST ONE REQUEST ABOVE]");

    const lines = [
      `To ${f.agency}:`,
      "",
      `I'm writing to register a concern about ${f.agency}'s military equipment under AB 481 (California Government Code sections 7070 to 7075). Please log this as an AB 481 complaint or concern, not as general correspondence.`,
      "",
      `The law requires your annual military equipment report to include a summary of any complaints or concerns received about the equipment (section 7072(a)(2)). I'm sending this on ${prettyDate(f.date)}, so it belongs in the report covering ${year}.`,
      "",
      ...paras.flatMap((p) => [p, ""]),
      `Please reply in writing and let me know three things. First, that you received this and logged it as an AB 481 concern, with a reference number if you use them. Second, that it will be summarized in the annual military equipment report covering ${year}. Third, who will respond to the requests above, and by when. The law expects your use policy to make sure each concern gets a timely response (section 7070(d)(7)).`,
      "",
      "Thank you,",
      f.name,
    ];
    if (f.contact) lines.push(f.contact);

    $("o-subject").value = `AB 481 concern about ${f.agency}'s military equipment, for the ${year} annual report`;
    $("o-body").value = lines.join("\n");
    showBlanks();
  }

  function showBlanks() {
    const text = $("o-subject").value + "\n" + $("o-body").value;
    const found = [...new Set(text.match(/\[[^\]\n]+\]/g) || [])];
    const box = $("blanks");
    if (!found.length) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.textContent = `Still to fill in (${found.length}): ` + found.join("  ·  ");
  }

  function renderWorries() {
    const root = $("worries");
    WORRIES.forEach((w, i) => {
      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "w-" + i;
      cb.addEventListener("change", sync);
      label.append(cb, document.createTextNode(w));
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
    for (const c of CONCERNS) {
      const box = document.createElement("div");
      box.className = "concern";

      const label = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.id = "c-" + c.id;
      cb.checked = Boolean(c.on);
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

  function sync() {
    const f = fields();
    const anyWorry = WORRIES.some((_, i) => $("w-" + i).checked) || $("own-text").value.trim();
    $("worries").classList.toggle("on", Boolean(anyWorry));
    for (const c of CONCERNS) {
      const cb = $("c-" + c.id);
      cb.closest(".concern").classList.toggle("on", cb.checked);
      document.querySelector(`.preview[data-id="${c.id}"]`).textContent = fill(c.text, f);
    }
    build();
  }

  async function copy(targetId) {
    const el = $(targetId);
    const status = $("copy-status");
    try {
      await navigator.clipboard.writeText(el.value);
    } catch (e) {
      el.select();
      document.execCommand("copy");
    }
    status.textContent = targetId === "o-subject" ? "Subject copied." : "Email copied.";
    setTimeout(() => { status.textContent = ""; }, 2500);
  }

  function init() {
    $("f-date").value = todayISO();
    renderWorries();
    renderConcerns();
    for (const id of ["f-agency", "f-body", "f-place", "f-date", "f-name", "f-contact"]) {
      $(id).addEventListener("input", sync);
    }
    $("o-body").addEventListener("input", showBlanks);
    for (const btn of document.querySelectorAll("button.copy")) {
      btn.addEventListener("click", () => copy(btn.dataset.target));
    }
    sync();
  }

  init();
})();
