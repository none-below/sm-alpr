// AB 481 concern email builder (docs/ab481_concern.html).
// Everything runs in the browser; nothing typed is sent anywhere.
// Tokens in the concern text: {AGENCY}, {BODY} (the governing body, e.g.
// "city council") and {PLACE} (city or county). Anything left in [brackets]
// is for the sender to fill in from their own agency's report or policy.

(function () {
  "use strict";

  const CONCERNS = [
    {
      id: "own",
      title: "In your own words",
      when: "Use this any time. A plain statement of what worries you is a concern under the law. It doesn't need a section number.",
      own: true,
      placeholder: "I'm concerned about [WHAT: drone flights over my neighborhood / the armored vehicle at protests / how often drones are used / who sees the video]. [ONE OR TWO SENTENCES ON WHAT YOU SAW, READ, OR WORRY ABOUT.]",
      suffix: "Please include this concern in the next annual report and tell me how the department will address it.",
    },
    {
      id: "unlisted",
      title: "Equipment that isn't in the approved policy",
      when: "Use this if the last report lists a drone, vehicle, or other item (by brand or model) that you can't find in the use policy the council or board adopted, or if the report lumps everything together as \"drones\" with no models.",
      text: "Under AB 481 each model number is its own type of military equipment (section 7070(f)), and each type needs approval in the adopted use policy before it's acquired or used (section 7071(a)). The last annual report lists [ITEM AND MODEL], and I can't find it in the use policy the {BODY} adopted. Please list every type by model number in the next report, with how many of each the department has (section 7072(a)(5)), and say when the {BODY} approved each one.",
    },
    {
      id: "renewal",
      title: "No yearly renewal vote",
      when: "Use this if the minutes show the last report was only \"received and filed\" or \"accepted,\" with no vote on renewing the military equipment ordinance. If a consent-calendar item said \"renew,\" that was a vote, so skip this one.",
      text: "The law requires the {BODY} to review the military equipment ordinance at least once a year and vote on whether to renew it (section 7071(e)(1)). It also has to decide, for each type of equipment, whether it still meets the standards for approval, and either drop it or change the policy if it doesn't (section 7071(e)(2)). Last year the report was [received and filed] without that vote. Please bring the next report as its own agenda item with a renewal vote and a finding for each type.",
    },
    {
      id: "cost",
      title: "Costs that leave out staff time",
      when: "Use this if the cost figure looks small, or covers only purchase and maintenance.",
      text: "The annual report has to give the total yearly cost of each type of equipment, including personnel, training, transportation, maintenance, storage and upgrades, and say where the money comes from (section 7072(a)(4)). Your most recent report put the cost of [ITEM] at [$AMOUNT], which doesn't appear to include staff time. Please count the hours officers spend operating, training on and maintaining this equipment, overtime included.",
    },
    {
      id: "channel",
      title: "No way to file an AB 481 concern",
      when: "Use this if you can't find a specific way to send AB 481 complaints or questions on the department's website or in its use policy.",
      text: "The use policy is supposed to explain how the public can register complaints or concerns or ask questions about each type of equipment, and how the department makes sure each one gets a timely answer (section 7070(d)(7)). I couldn't find that on your website, so I'm sending this by email. Please set up and publish a way to file AB 481 concerns, and tell me where to find it.",
    },
    {
      id: "posting",
      title: "Reports not posted, or no community meeting",
      when: "Use this if you can't find the policy or past reports on the department's website (a copy buried in an old council agenda packet doesn't count), or you can't find any notice of a community meeting after the last report.",
      text: "The department has to keep its use policy and every annual report on its website for as long as the equipment is available for use (sections 7071(d)(2) and 7072(a)). Within 30 days of releasing each report, it also has to hold at least one well-publicized, conveniently located community meeting where the public can ask about it (section 7072(b)). [I couldn't find the YEAR report on your website. / I couldn't find notice of a community meeting after the last report.] Please post every report and announce the next meeting well ahead of time.",
    },
    {
      id: "drones",
      title: "A growing drone program the report barely covers",
      when: "Use this if the department has added drones or drone docks, started \"drone as first responder\" flights, or flies far more than it used to, and the report says little about it.",
      text: "Drones are military equipment under AB 481 (section 7070(c)(1)). {AGENCY} has [added drone docks / started drone-as-first-responder flights / expanded its drone program], but the last report [doesn't mention it / covers it in one line]. The report has to summarize how each type was used and for what purpose (section 7072(a)(1)). Using equipment for a purpose or in a way the {BODY} hasn't approved needs that approval first (section 7071(a)(1)(E)). Please report flights by purpose and by model, and say when the {BODY} approved this kind of use.",
    },
    {
      id: "collab",
      title: "Other agencies' equipment used here",
      when: "Use this if a sheriff's office, regional team, or neighboring department brings drones, armored vehicles or similar equipment into your city.",
      text: "Working with another agency to deploy military equipment inside {PLACE} needs approval under AB 481 (section 7071(a)(1)(D)). [OTHER AGENCY] has [flown drones / brought an armored vehicle] here. Please report how often that happened and point to where the {BODY} approved it.",
    },
    {
      id: "audits",
      title: "Audits and policy violations",
      when: "Use this if the last report says nothing about audits, or says \"no violations\" with no sign anyone checked.",
      text: "The annual report must include the results of any internal audits, any information about violations of the use policy, and what was done about them (section 7072(a)(3)). Please report whether anyone audited the use of each type of equipment last year, what they found, and if no audit was done, say that. Before the {BODY} renews approval, the law asks it to confirm that past use followed the policy (sections 7071(d)(1)(D) and 7071(e)(2)). That finding should rest on an actual review.",
    },
    {
      id: "exigent",
      title: "An emergency loophole in the policy",
      when: "Use this if the use policy lets the chief or the department borrow, acquire or use equipment without council or board approval, for example \"in exigent circumstances.\"",
      text: "AB 481 requires {BODY} approval before the department acquires, borrows or uses military equipment (section 7071(a)(1)), and the law has no emergency exception. Section [NUMBER] of your use policy says \"[QUOTE THE CLAUSE].\" Please report every time that clause was used last year, and ask the {BODY} to take it out of the policy.",
    },
    {
      id: "openended",
      title: "A list of uses with no limit",
      when: "Use this if the policy's list of authorized uses for an item says \"including but not limited to,\" \"any lawful purpose,\" or something similar.",
      text: "The use policy has to spell out the purposes and authorized uses for each type of equipment (section 7070(d)(2)), and any use the {BODY} hasn't approved needs its approval first (section 7071(a)(1)(E)). The policy's list of uses for [ITEM] says \"[QUOTE THE PHRASE],\" so nothing falls outside it. Please report every purpose each type was actually used for last year, and ask the {BODY} to replace the open-ended wording with a closed list.",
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

  function concernParagraph(c, f) {
    if (c.own) {
      const own = $("own-text").value.trim();
      return (own || c.placeholder) + " " + c.suffix;
    }
    return fill(c.text, f);
  }

  function build() {
    const f = fields();
    const year = reportYear(f.date);
    const picked = CONCERNS.filter((c) => $("c-" + c.id).checked);
    const paras = picked.length
      ? picked.map((c) => concernParagraph(c, f))
      : ["[TICK AT LEAST ONE CONCERN ABOVE, OR WRITE YOUR OWN]"];

    const lines = [
      `To ${f.agency}:`,
      "",
      `I'm writing to register a concern about ${f.agency}'s military equipment under AB 481 (California Government Code sections 7070 to 7075). Please log this as an AB 481 complaint or concern, not as general correspondence.`,
      "",
      `The law requires your annual military equipment report to include a summary of any complaints or concerns received about the equipment (section 7072(a)(2)). I'm sending this on ${prettyDate(f.date)}, so it belongs in the report covering ${year}.`,
      "",
      ...paras.flatMap((p) => [p, ""]),
      `Please reply in writing and let me know three things. First, that you received this and logged it as an AB 481 concern, with a reference number if you use them. Second, that it will be summarized in the annual military equipment report covering ${year}. Third, who will answer the questions above, and by when. The law expects your use policy to make sure each concern gets a timely response (section 7070(d)(7)).`,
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
    box.textContent =
      `Still to fill in (${found.length}): ` +
      found.map((s) => (s.length > 60 ? s.slice(0, 57) + "…]" : s)).join("  ·  ");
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
      label.append(cb, document.createTextNode(c.title));
      box.append(label);

      const when = document.createElement("div");
      when.className = "when";
      when.textContent = c.when;
      box.append(when);

      if (c.own) {
        const ta = document.createElement("textarea");
        ta.id = "own-text";
        ta.rows = 3;
        ta.placeholder = "I'm concerned about…";
        ta.setAttribute("aria-label", "Your concern in your own words");
        ta.addEventListener("input", () => {
          if (ta.value.trim()) cb.checked = true;
          sync();
        });
        box.append(ta);
      } else {
        const prev = document.createElement("div");
        prev.className = "preview";
        prev.dataset.id = c.id;
        box.append(prev);
      }

      cb.addEventListener("change", sync);
      root.append(box);
    }
  }

  function sync() {
    const f = fields();
    for (const c of CONCERNS) {
      const cb = $("c-" + c.id);
      cb.closest(".concern").classList.toggle("on", cb.checked);
      if (!c.own) {
        document.querySelector(`.preview[data-id="${c.id}"]`).textContent = fill(c.text, f);
      }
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
