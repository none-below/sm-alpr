// AB 481 concern email builder (docs/ab481_concern.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// Written for senders who know nothing about their own department: the email
// states the sender's views and asks the report to show compliance. It never
// asserts a fact about the agency, so it can't be "unfounded."
// Tokens: {AGENCY}, {BODY} (the governing body, e.g. "city council"),
// {PLACE} (city or county), {DATE} and {YEAR}.

(function () {
  "use strict";

  // Every list below is a set of interchangeable wordings. Each sender gets a
  // random pick of each, in a shuffled order, so a stack of these emails
  // doesn't read as one form letter. All variants of an item make the same
  // request with the same citation; only the wording and framing change.
  // Senders are assumed to know nothing about their own department, so no
  // variant may assert a fact about the agency.

  const SUBJECTS = [
    "AB 481 concern about {AGENCY}'s military equipment, for the {YEAR} annual report",
    "AB 481 complaint or concern for the {YEAR} military equipment report",
    "Concern under AB 481 about {AGENCY}'s drones and military equipment",
    "Please log as an AB 481 concern ({YEAR} military equipment report)",
  ];
  const GREETINGS = ["To {AGENCY}:", "Dear {AGENCY},", "Hello,"];
  const OPENINGS = [
    "I'm writing to register a concern about {AGENCY}'s military equipment under AB 481 (California Government Code sections 7070 to 7075). Please log this as an AB 481 complaint or concern, not as general correspondence.",
    "Please log this email as an AB 481 complaint or concern about {AGENCY}'s military equipment (California Government Code sections 7070 to 7075), not as general correspondence.",
    "I'd like to register an AB 481 concern about the military equipment {AGENCY} uses (California Government Code sections 7070 to 7075). Please record it as an AB 481 complaint or concern rather than general mail.",
  ];
  const WHY_NOW = [
    "The law requires your annual military equipment report to include a summary of any complaints or concerns received about the equipment (section 7072(a)(2)). I'm sending this on {DATE}, so it belongs in the report covering {YEAR}.",
    "Under section 7072(a)(2), the annual military equipment report has to include a summary of the complaints and concerns the department received. I'm sending this on {DATE}, so it should appear in the report covering {YEAR}.",
    "Because I'm sending this on {DATE}, it falls in the report covering {YEAR}, which must include a summary of any complaints or concerns received about the equipment (section 7072(a)(2)).",
  ];
  const CLOSINGS = [
    "Please reply in writing and let me know three things. First, that you received this and logged it as an AB 481 concern, with a reference number if you use them. Second, that it will be summarized in the annual military equipment report covering {YEAR}. Third, who will respond to the requests above, and by when. The law expects your use policy to make sure each concern gets a timely response (section 7070(d)(7)).",
    "Please confirm in writing that this was received and logged as an AB 481 concern (with a reference number, if you assign one), and that it will be summarized in the report covering {YEAR}. I'd also like to know who will respond to the requests above and when. Under section 7070(d)(7), the use policy is supposed to make sure each concern gets a timely response.",
    "Could you reply in writing to confirm that this is logged as an AB 481 concern, give me a reference number if you use them, and confirm it will be summarized in the report covering {YEAR}? Please also tell me who will respond to the requests above, and by when, since section 7070(d)(7) calls for a timely response to each concern.",
  ];
  const SIGNOFFS = ["Thank you,", "Thanks,", "Sincerely,", "Regards,"];

  // Worries are the sender's own views: nothing to look up, nothing to get
  // wrong. The first wording of each is the checkbox label.
  const WORRIES = [
    [
      "Drones can see into backyards and windows, and I don't want my home or my neighbors' homes filmed.",
      "I'm uncomfortable with drones that can look into yards and windows, including mine and my neighbors'.",
      "A drone overhead can see into places a patrol car can't, like backyards and upstairs windows. I don't want that happening over homes here.",
    ],
    [
      "I don't think drones should be sent to routine calls. They should be kept for real emergencies.",
      "Drones should be saved for serious emergencies, not sent out on everyday calls.",
      "I'm concerned about drones being used for ordinary calls instead of being kept for emergencies.",
    ],
    [
      "I want to know how long drone video is kept, who can watch it, and whether it's shared with other agencies.",
      "I'd like to know what happens to drone footage afterward, including how long it's kept, who sees it, and whether other agencies get copies.",
      "It isn't clear to me how long drone video is stored or who has access to it, including outside agencies.",
    ],
    [
      "I don't want drones flying over protests or other public gatherings.",
      "People shouldn't have to worry about being filmed from the air when they go to a protest or public event.",
      "I'm worried about drones being used to watch protests and other gatherings.",
    ],
    [
      "The drone program seems to keep growing without the public getting a real say.",
      "It feels like the drone program expands without residents really being asked.",
      "Decisions about drones seem to happen without much public input, and I'd like that to change.",
    ],
    [
      "I'm worried about what the drone program costs, including officer time.",
      "I'd like to know whether the drone program is worth what it costs, counting officer time.",
      "I'm concerned about the cost of the drone program, including the officers who run it.",
    ],
  ];
  const WORRY_SUFFIXES = [
    "Please include this concern in the next annual report and tell me how the department will address it.",
    "I'd like this included in the next annual report, along with how the department plans to respond.",
    "Please summarize this in the next annual report and let me know what the department will do about it.",
  ];

  // Each ask requests that the report show compliance, so it holds whether or
  // not the agency has complied.
  const CONCERNS = [
    {
      id: "approval",
      title: "Show that the council or board approved it",
      what: "Asks for the ordinance number and date, and each model it covers.",
      texts: [
        "AB 481 requires the {BODY} to approve a military equipment use policy by ordinance before the department acquires or uses this equipment (section 7071(a)(1)). In the next report, please give the ordinance number and the date it was adopted, and list each type of equipment it covers by model number, since the law treats each model as a separate type (section 7070(f)).",
        "Residents should be able to see exactly what the {BODY} approved. AB 481 says that approval has to come by ordinance, before the department gets or uses the equipment (section 7071(a)(1)). Please put the ordinance number and adoption date in the next report, along with the model number of every item it covers. Each model counts as its own type under the law (section 7070(f)).",
        "I'd like the next report to show what approval this equipment rests on. That means the number and adoption date of the ordinance the {BODY} passed under section 7071(a)(1), and every type of equipment it covers, listed by model number, since each model is a separate type under section 7070(f).",
      ],
    },
    {
      id: "renewal",
      title: "Hold the yearly renewal vote",
      what: "Asks for a real vote each year, not just \"received and filed.\"",
      texts: [
        "The {BODY} has to review its military equipment ordinance at least once a year and vote on whether to renew it (section 7071(e)(1)). As part of that review it must decide, for each type of equipment, whether it still meets the standards for approval (section 7071(e)(2)). I'd like the next report brought to the {BODY} as its own agenda item with that vote, along with the dates of every renewal vote since the ordinance was adopted.",
        "AB 481 doesn't let an approval run forever. The {BODY} has to look at the ordinance again at least once a year and vote on renewing it (section 7071(e)(1)), deciding type by type whether the equipment still meets the standards for approval (section 7071(e)(2)). Please make sure the next report comes to the {BODY} as a separate agenda item with that vote, and list the date of each renewal vote so far.",
        "A report that is only \"received and filed\" isn't the yearly review the law asks for. Section 7071(e)(1) requires the {BODY} to vote at least once a year on whether to renew the ordinance, and section 7071(e)(2) requires a finding for each type of equipment. I'm asking that the next report go to the {BODY} as its own item with that vote, and that it list the dates of past renewal votes.",
      ],
    },
    {
      id: "drones",
      title: "Report how drones are used",
      what: "Asks for flight counts by purpose, and whether drones are sent to calls.",
      texts: [
        "Drones are military equipment under AB 481 (section 7070(c)(1)), and the report has to summarize how each type was used and why (section 7072(a)(1)). The report should give the number of drone flights last year by purpose and by model, say whether the department sends drones to calls as a first responder or flies them from docks, and say when the {BODY} approved those uses (section 7071(a)(1)(E)).",
        "AB 481 counts drones as military equipment (section 7070(c)(1)), and I want to understand how they're actually used here. The report has to cover how and why each type was used (section 7072(a)(1)), so please include how many drone flights there were last year, broken down by purpose and model. Please also say whether drones are sent out to calls as first responders or launched from docks, and when the {BODY} approved that (section 7071(a)(1)(E)).",
        "I'd like the drone section of the report to give real numbers. Drones are military equipment under section 7070(c)(1), and section 7072(a)(1) requires a summary of how each type was used and for what purpose. That should include the number of flights last year by purpose and by model, whether drones are dispatched to calls or launched from docks, and when the {BODY} approved those uses, since any use it hasn't approved needs its approval first (section 7071(a)(1)(E)).",
      ],
    },
    {
      id: "cost",
      title: "Count the full cost",
      what: "Asks that officer time and overtime be counted.",
      texts: [
        "The report has to give the total yearly cost of each type of equipment, including personnel, training, maintenance and upgrades, and where the money comes from (section 7072(a)(4)). Please include the officer time spent flying, training on and maintaining each type, overtime included.",
        "Equipment costs more than its price tag. AB 481 requires the report to give the full yearly cost of each type, counting personnel, training, maintenance and upgrades, and to say where the money comes from (section 7072(a)(4)). Please count the hours officers spend flying, training on and maintaining this equipment, including overtime.",
        "I'd like to know what this equipment really costs the public. Section 7072(a)(4) requires the report to give the total yearly cost of each type, including personnel, and the source of the funds. Please make sure officer time, overtime included, is counted for each type, along with training and maintenance.",
      ],
    },
    {
      id: "channel",
      title: "A real way to file concerns",
      what: "Asks the department to publish how residents file AB 481 concerns.",
      texts: [
        "The use policy is supposed to explain how the public can register complaints or concerns about each type of equipment, and how the department makes sure each one gets a timely answer (section 7070(d)(7)). Please describe that process in the next report, post it on your website, and handle this email under it.",
        "It should be easy for residents to raise concerns like this one. AB 481 requires the use policy to say how the public can submit complaints, concerns or questions about each type of equipment, and how the department will answer each one in a timely way (section 7070(d)(7)). Please explain that process in the next report, publish it on your website, and use it for this email.",
        "Please tell me how the public is supposed to file AB 481 concerns. Section 7070(d)(7) requires the use policy to set out that procedure and how each concern gets a timely response. I'd like it described in the next report and posted on your website, and I'd like this email handled under it.",
      ],
    },
    {
      id: "posting",
      title: "Post the report and hold the public meeting",
      what: "Asks for the report online and a community meeting within 30 days.",
      texts: [
        "The use policy and every annual report have to stay on the department's website for as long as the equipment is available for use (sections 7071(d)(2) and 7072(a)). Within 30 days of releasing each report, the department also has to hold at least one well-publicized, conveniently located community meeting about it (section 7072(b)). Please post the next report as soon as it's released, and tell me the date of the meeting once it's set.",
        "People can't weigh in on a report they can't find. AB 481 requires the department to keep its use policy and each annual report on its website for as long as the equipment is available for use (sections 7071(d)(2) and 7072(a)), and to hold at least one well-publicized, conveniently located community meeting within 30 days of releasing each report (section 7072(b)). Please post the next report as soon as it's out, and let me know when the meeting is scheduled.",
        "I'd like to attend the community meeting on the next report. Section 7072(b) requires one within 30 days of the report's release, well publicized and conveniently located, and sections 7071(d)(2) and 7072(a) require the policy and each report to stay on the department's website. Please post the report promptly and send me the meeting date when it's set.",
      ],
    },
    {
      id: "collab",
      title: "Other agencies' equipment used here",
      what: "Asks the report to cover sheriff or neighboring-agency drones used locally.",
      texts: [
        "Working with another agency to use military equipment inside {PLACE} needs the {BODY}'s approval (section 7071(a)(1)(D)). The report should list each time another agency's drones or other military equipment were used here alongside the department, and where the {BODY} approved it.",
        "Drones and other equipment from neighboring agencies can be used here too. Under AB 481, working with another agency to use military equipment inside {PLACE} needs the {BODY}'s approval (section 7071(a)(1)(D)). Please list in the report each time that happened last year and where the {BODY} approved it.",
        "Please cover other agencies' equipment in the report as well. Section 7071(a)(1)(D) requires the {BODY}'s approval before the department works with another agency to use military equipment inside {PLACE}. I'd like the report to list each time that happened and where it was approved.",
      ],
    },
    {
      id: "audits",
      title: "Audits and policy violations",
      what: "Asks whether anyone checked that the equipment was used by the rules.",
      texts: [
        "The annual report must include the results of any internal audits, any information about violations of the use policy, and what was done about them (section 7072(a)(3)). Please say whether anyone audited the use of each type of equipment last year and what they found. If no audit was done, the report should say that. The {BODY} is supposed to confirm that past use followed the policy before it renews approval (sections 7071(d)(1)(D) and 7071(e)(2)), and that finding should rest on an actual review.",
        "A report that says there were no violations only means something if someone looked. Section 7072(a)(3) requires the report to include the results of any internal audits, any information about policy violations, and what was done in response. Please say whether anyone audited the use of each type of equipment last year and what they found, and say so plainly if no audit was done. Before renewing, the {BODY} has to find that past use complied with the policy (sections 7071(d)(1)(D) and 7071(e)(2)), and that finding should be based on an actual review.",
        "I'd like to know who checks that this equipment is used by the rules. AB 481 requires the report to include internal audit results, information about violations of the use policy, and the response to them (section 7072(a)(3)). Please report whether each type was audited last year and what turned up, or that no audit was done. The {BODY}'s finding that past use followed the policy (sections 7071(d)(1)(D) and 7071(e)(2)) should rest on that kind of review.",
      ],
    },
    {
      id: "exigent",
      title: "No emergency loophole",
      what: "Asks whether the policy lets the department skip approval in emergencies.",
      texts: [
        "AB 481 has no emergency exception to the {BODY}'s approval (section 7071(a)(1)). If the use policy lets the department use or borrow military equipment without approval in an emergency, please say so in the report, list each time that happened last year, and ask the {BODY} to remove that language.",
        "Some use policies let a department skip approval \"in exigent circumstances.\" AB 481 has no such exception (section 7071(a)(1)). If your policy has language like that, please say so in the report, list each time it was used last year, and ask the {BODY} to take it out.",
        "Please confirm in the report whether the use policy allows military equipment to be used or borrowed without the {BODY}'s approval in an emergency. AB 481 requires approval first and makes no exception for emergencies (section 7071(a)(1)). If the policy does allow it, I'd like each such use last year listed, and the {BODY} asked to remove that language.",
      ],
    },
    {
      id: "openended",
      title: "A closed list of uses",
      what: "Asks that \"including but not limited to\" come out of the list of allowed uses.",
      texts: [
        "The use policy has to state the purposes and authorized uses for each type of equipment (section 7070(d)(2)), and any other use needs the {BODY}'s approval first (section 7071(a)(1)(E)). A list of uses that says \"including but not limited to\" puts no limit on use at all. I'd like the report to list every purpose each type was used for last year, and the {BODY} to replace any open-ended wording with a closed list.",
        "A use policy should say what the equipment can be used for, and stop there. AB 481 requires the policy to state the purposes and authorized uses for each type (section 7070(d)(2)), and any use outside them needs the {BODY}'s approval first (section 7071(a)(1)(E)). Wording like \"including but not limited to\" defeats that. Please list every purpose each type was used for last year, and ask the {BODY} to replace open-ended wording with a closed list.",
        "Please make sure the policy's list of authorized uses is a closed one. Section 7070(d)(2) requires the policy to state each type's purposes and authorized uses, and section 7071(a)(1)(E) requires approval before any other use. A list that ends in \"including but not limited to\" or \"any lawful purpose\" doesn't do either job. I'd like the report to list every purpose each type was used for last year.",
      ],
    },
  ];

  const $ = (id) => document.getElementById(id);
  const val = (id) => $(id).value.trim();

  // --- Wording picks. Rolled on load and by the Shuffle button; typing in the
  // form keeps them, so the text doesn't jump while someone fills it in.
  function randInt(n) {
    const a = new Uint32Array(1);
    crypto.getRandomValues(a);
    return a[0] % n;
  }
  function shuffled(arr) {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = randInt(i + 1);
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }
  let pick = null;
  function roll() {
    pick = {
      subject: randInt(SUBJECTS.length),
      greeting: randInt(GREETINGS.length),
      opening: randInt(OPENINGS.length),
      why: randInt(WHY_NOW.length),
      closing: randInt(CLOSINGS.length),
      signoff: randInt(SIGNOFFS.length),
      suffix: randInt(WORRY_SUFFIXES.length),
      worry: WORRIES.map((w) => randInt(w.length)),
      worryOrder: shuffled(WORRIES.map((_, i) => i)),
      ask: Object.fromEntries(CONCERNS.map((c) => [c.id, randInt(c.texts.length)])),
      askOrder: shuffled(CONCERNS.map((c) => c.id)),
      // A random 4-6 of the requests start ticked, so a group of senders covers
      // every item between them without each email carrying all ten.
      ticked: new Set(shuffled(CONCERNS.map((c) => c.id)).slice(0, 4 + randInt(3))),
    };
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

  function reportYear(iso) {
    const m = /^(\d{4})-/.exec(iso);
    return m ? m[1] : "[YEAR]";
  }

  function fill(text, f) {
    return text
      .replaceAll("{AGENCY}", f.agency)
      .replaceAll("{BODY}", f.body)
      .replaceAll("{PLACE}", f.place)
      .replaceAll("{DATE}", prettyDate(f.date))
      .replaceAll("{YEAR}", reportYear(f.date));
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

  function askText(c, f) {
    return fill(c.texts[pick.ask[c.id]], f);
  }

  function worryParagraph() {
    const picked = pick.worryOrder
      .filter((i) => $("w-" + i).checked)
      .map((i) => WORRIES[i][pick.worry[i]]);
    const own = $("own-text").value.trim();
    if (own) picked.unshift(own);
    if (!picked.length) return null;
    return picked.join(" ") + " " + WORRY_SUFFIXES[pick.suffix];
  }

  function build() {
    const f = fields();
    const paras = [];
    const worry = worryParagraph();
    if (worry) paras.push(worry);
    for (const id of pick.askOrder) {
      if ($("c-" + id).checked) paras.push(askText(CONCERNS.find((c) => c.id === id), f));
    }
    if (!paras.length) paras.push("[PICK WHAT BOTHERS YOU OR AT LEAST ONE REQUEST ABOVE]");

    const lines = [
      fill(GREETINGS[pick.greeting], f),
      "",
      fill(OPENINGS[pick.opening], f),
      "",
      fill(WHY_NOW[pick.why], f),
      "",
      ...paras.flatMap((p) => [p, ""]),
      fill(CLOSINGS[pick.closing], f),
      "",
      SIGNOFFS[pick.signoff],
      f.name,
    ];
    if (f.contact) lines.push(f.contact);

    $("o-subject").value = fill(SUBJECTS[pick.subject], f);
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
      label.append(cb, document.createTextNode(w[0]));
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
      cb.checked = pick.ticked.has(c.id);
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
      document.querySelector(`.preview[data-id="${c.id}"]`).textContent = askText(c, f);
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
    roll();
    $("f-date").value = todayISO();
    renderWorries();
    renderConcerns();
    for (const id of ["f-agency", "f-body", "f-place", "f-date", "f-name", "f-contact"]) {
      $(id).addEventListener("input", sync);
    }
    $("o-body").addEventListener("input", showBlanks);
    for (const btn of document.querySelectorAll("button.copy[data-target]")) {
      btn.addEventListener("click", () => copy(btn.dataset.target));
    }
    $("shuffle").addEventListener("click", () => {
      roll();
      for (const c of CONCERNS) $("c-" + c.id).checked = pick.ticked.has(c.id);
      sync();
      $("copy-status").textContent = "Wording shuffled.";
      setTimeout(() => { $("copy-status").textContent = ""; }, 2500);
    });
    sync();
  }

  init();
})();
