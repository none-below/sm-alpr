// Phrase grammar for the AB 481 concern email (docs/ab481_concern.html).
//
// Goal: many senders can use the same page without the department seeing one
// form letter. Every topic is built from slots, and every slot has several
// wordings, so two emails that make the same requests seldom share more than a sentence.
// All wordings of a topic make the same request with the same citation.
// Senders are assumed to know nothing about their own department, so no
// wording may assert a fact about the agency.
//
// Syntax, expanded by expand():
//   {a|b|c}   pick one (nesting allowed)
//   {?text}   include text about half the time
//   @name     expand RULES.name (picked fresh at each use)
//   $NAME     form field: $AGENCY $BODY $PLACE $DATE $YEAR
//   <7072(a)(4)>  citation; several as <7071(d)(2),7072(a)>. Rendered in the
//             email's citation style, or dropped when the style is "none".
// Loaded by the page as a plain script; also loadable in Node for tests.

(function (root) {
  "use strict";

  const RULES = {
    // Words that vary at every use.
    RPT: "{the report|the report|the annual report|the annual report|the military equipment report|next year's report|next year's annual report}",
    Rpt: "{The report|The report|The annual report|The annual report|The military equipment report|Next year's report|Next year's annual report}",
    RPTY: "{the annual military equipment report covering $YEAR|the military equipment report covering $YEAR|the annual report that covers $YEAR|the report covering $YEAR|the report that covers $YEAR}",
    DEPT: "{the department|the department|your department}",
    Dept: "{The department|The department|Your department}",
    LAW: "{AB 481|AB 481|the law|state law}",
    Law: "{AB 481|AB 481|The law|State law}",
    POLICY: "{military equipment use policy|use policy for military equipment|policy governing this equipment|military equipment policy}",
    WHILE_IN_USE: "{for as long as the equipment is available for use|as long as the equipment is in service|while the equipment is still available for use|for as long as the department has the equipment}",
    PLEASE_INCLUDE: "{Please include|Please put|I'd like to see|I'm asking you to include}",
    LOGGED: "{logged|recorded|entered|filed}",
    CONCERN_N: "{concern|complaint or concern|AB 481 concern}",
    TIMELY: "{{The law expects|AB 481 expects|The law requires} your use policy to make sure each concern gets a timely response<7070(d)(7)>.|{Under AB 481|By law}, the use policy is supposed to {make sure|ensure} each concern {gets|receives} a {timely|prompt} response<7070(d)(7)>.|The use policy is supposed to {guarantee|ensure} a timely {answer|reply} to concerns like this one<7070(d)(7)>.|{AB 481|The law} {calls for|requires} a {timely|prompt} response to each {concern|complaint or concern}<7070(d)(7)>.}",

    // ---- Frame ----
    GREETING: "{Dear $AGENCY,|To $AGENCY:|Hello,|To the $AGENCY:|Dear $AGENCY staff,|Hi,|Good day,|To whom it may concern:}",
    OPENING:
      "{" +
        "{I'm writing|I am writing|I want} to {register|submit|file|raise} {a concern|an AB 481 concern|a formal concern} about {the military equipment $THE_AGENCY uses|the military equipment $THE_AGENCY has|military equipment used by $THE_AGENCY}{, including any drones|, especially any drones|}. {Please log|Please record|I'd ask that you log|Kindly log} {it|this} as an AB 481 {complaint or concern|concern} {rather than|and not as} {general correspondence|ordinary correspondence|general mail|a general inquiry}." +
      "|" +
        "{Please treat this message as|This message is|Please accept this as} {a concern|a complaint or concern|a formal concern} under {AB 481|California's military equipment law (AB 481)|Government Code sections 7070 to 7075} about {the military equipment $THE_AGENCY has|the military equipment $THE_AGENCY uses|the military equipment $THE_AGENCY uses, including any drones}. {Please log it as one|Please make sure it's @LOGGED that way|I'd like it @LOGGED as one}{, not as general correspondence|}." +
      "|" +
        "I have {some concerns|concerns|a few concerns} about {the military equipment, including any drones,|the military equipment|any drones or other military equipment} used by $THE_AGENCY, and I'm {submitting|sending|raising} them under {AB 481|California's military equipment law, AB 481|the state's military equipment law (AB 481)}. Please {log|record|treat} this as an AB 481 {concern|complaint or concern}{ so it gets counted| so it's counted in the annual report|}." +
      "|" +
        "{This is|What follows is} {a|my} {concern|complaint or concern} about {the use of military equipment by $THE_AGENCY|the military equipment $THE_AGENCY uses, including any drones}, {submitted|sent} under AB 481. {I'd ask that it be @LOGGED|Please have it @LOGGED|Please make sure it's @LOGGED} as an AB 481 concern{ and not just put in with general mail|}." +
      "}",
    WHY_NOW:
      "{" +
        "{AB 481|The law|State law} requires {your|the department's} annual military equipment report to {include a summary of|summarize} {any complaints or concerns received|the complaints and concerns received|the concerns it receives} about {the equipment|this equipment}<7072(a)(2)>. {I'm sending this on $DATE|This message is dated $DATE|I'm writing on $DATE}, so it {belongs in|should be included in|should appear in|counts toward} @RPTY." +
      "|" +
        "{Because|Since} {this is dated|I'm sending this on|this goes out on} $DATE, it {belongs in|should be counted in|falls within} @RPTY, which {has to|must|is required to} {include|contain|carry} a summary of the {complaints and concerns|concerns and complaints} {received during the year|the department received that year|received that year}<7072(a)(2)>." +
      "|" +
        "I'm sending this {on $DATE|before the end of $YEAR} {so that it is {counted|included|summarized}|because I want it {counted|included|summarized}} in @RPTY, {as|which is what} {AB 481|the law|state law} {requires|calls for}<7072(a)(2)>." +
      "|" +
        "{Each|Every} annual military equipment report {has to|must} {summarize|include a summary of|account for} the {complaints and concerns|concerns} {received that year|the department received}<7072(a)(2)>, so {please count this one in|this one belongs in|I'd like this counted in} @RPTY{ (I'm sending it on $DATE)|}." +
      "}",
    ASK_INTRO: "{I also have {a few|some} {specific requests|requests} for the report.|I'd also like to make {a few|some} requests about the report.|Beyond that, I have {a few|some} requests.|{There are also|I also have} {a few|some} things I'd like the report to cover.|On top of that, I'm asking for {a few|some} specific things.}",
    ASK_INTRO_ONE: "{I also have {a|one} {specific |}request for the report.|I'd also like to make one request about the report.|Beyond that, I have one request.|There's also one thing I'd like the report to cover.|On top of that, I'm asking for one specific thing.}",
    LIST_INTRO: "{Specifically, I'm asking for {the following|these things}.|I'd like the following in @RPT.|Here's what I'm asking for{ in @RPT|}.|My requests are below.|{Here are|These are} my {specific |}requests{ for @RPT|}.|I'm asking for these things in @RPT.|{What I'd like|What I'm asking for} {in @RPT|from the report} is {below|listed below}.}",
    CLOSING:
      "{" +
        "{Please reply in writing and {let me know|tell me|confirm} three things.|Could you {please |}{confirm|tell me} three things{ in writing|}?|{I'd appreciate|Please send} a written reply {confirming|covering} three things.|I'd like {a written answer|written confirmation} on three points.} First, that you {received|got} this and @LOGGED it as an AB 481 concern, {with a reference number if you {use them|assign one}|plus a tracking number if you have one|and any reference number}. Second, that it will be {summarized|included|counted} in {that report|the report|@RPTY}. Third, {who will respond to|who is handling|who will follow up on} {the requests above|my requests|these requests}, and {by when|when|roughly when}. @TIMELY" +
      "|" +
        "{Please confirm in writing|I'd appreciate written confirmation|I'd like written confirmation} that this was received and @LOGGED as an AB 481 concern ({with a reference number, if you assign one|and a reference number if you use them}), and that it will be {summarized|included|counted} in {that report|the report|@RPTY}. I'd also like to know who will {respond to|follow up on} {the requests above|my requests} and when. @TIMELY" +
      "|" +
        "Could you {reply in writing to confirm|confirm in writing} that this is @LOGGED as an AB 481 concern, give me a reference number if you use them, and confirm it will be {summarized|included} in {that report|the report|@RPTY}? {Please also tell me|I'd also like to know|Please let me know} who will {respond to|answer|handle} {the requests above|my requests|these requests}, and by when. @TIMELY" +
      "|" +
        "{I'd ask for|Please send} a written reply {confirming|that confirms} {that you've|you have} @LOGGED this as an AB 481 {concern|complaint or concern} and that {it will appear|it'll be summarized} in {that report|the report|@RPTY}{, along with a reference number if you have one|}. {It would also help to know|Please also let me know|I'd also like to hear} who {is handling|will answer} {my requests|the requests above} and {roughly when|when} I can expect {a response|an answer}. @TIMELY" +
      "}",
    // Every email says this, since some departments route concerns to
    // internal affairs or an officer complaint inbox.
    NOT_OFFICER: "{{{This|My concern} is about {the equipment|the department's equipment|military equipment}|{This message|My message} is about {the equipment|this equipment|the department's equipment|military equipment}} {and how it's {governed|used|overseen}|and the rules for it|}, not {a complaint about|a complaint against|the conduct of} {any officer|an individual officer|a particular officer|any one officer}.|{To be clear|Just to be clear|For clarity}, {this|my concern} {isn't|is not} a complaint {about|against} {any officer|an individual officer|a specific officer}{. It's about|, but about} {the equipment|the equipment and how it's used|policy and equipment}.|{It concerns|This concerns|This is a concern about} {the equipment|the equipment and its rules|equipment and policy}, not {any officer's conduct|any individual officer|the conduct of any officer}.}",
    // Greeting when the department's name isn't filled in.
    GREETING_ANON: "{Hello,|Hi,|Good day,|To whom it may concern:|Dear department staff,|Hello there,}",
    // The closing as a list: intro, three items, then @TIMELY.
    CLOSE_LIST_INTRO: "{Please reply in writing to confirm{ the following|}:|Please reply in writing and confirm {these three things|three things|the following}.|Could you {reply in writing to confirm|confirm in writing} the following?|In your {written reply|reply}, please confirm:|Please confirm in writing:|{When you reply|In your response}, please {confirm|let me know}:}",
    CLOSE_FIRST: "{That you received this and @LOGGED it as an AB 481 concern{, with a reference number if you use them| (and any reference number)|}.|That this was {received|received and @LOGGED} as an AB 481 concern{, plus a reference number if you assign one|}.}",
    CLOSE_SECOND: "{That it will be {summarized|included|counted} in @RPTY.|That {the report|@RPTY} will {include|summarize} it.}",
    CLOSE_THIRD: "{Who will {respond to|follow up on|answer} {the requests above|my requests}, and {by when|when|roughly when}.|{Who is handling|Who will handle} {my requests|these requests}, and when I can expect {a response|an answer}.}",
    W_LIST_INTRO: "{My concerns:|What concerns me:|Here's what concerns me.|A few things worry me.|I have a few concerns.|What bothers me:}",
    SIGNOFF: "{Thank you,|Thanks,|Sincerely,|Regards,|Best,|Best regards,|Thank you for your time,|Respectfully,|Thanks very much,|With thanks,}",

    // ---- Worries (the sender's own views) ----
    W_INTRO: "{?{I have a few concerns.|Here's what concerns me.|Let me start with my concerns.|First, my concerns.|A few things worry me.|Here's what bothers me.} }",
    W_INTRO_ONE: "{?{Here's what concerns me.|Let me start with my concern.|First, my concern.|One thing worries me.|Here's what bothers me.} }",
    // Concerns placed after the requests.
    W_INTRO_LATE: "{?{I also have a few concerns of my own.|Beyond those requests, a few things worry me.|Here's what concerns me personally.|As for my own concerns, here they are.} }",
    W_INTRO_LATE_ONE: "{?{I also have a concern of my own.|Beyond those requests, one thing worries me.|Here's what concerns me personally.} }",
    W_SUFFIX_ONE:
      "{Please include this concern in @RPT and {tell me|let me know} how @DEPT will {address|respond to} it.|I'd like this {included|summarized} in @RPT, along with how @DEPT plans to respond.|Please {summarize|record} this in @RPT and let me know what @DEPT will do about it.|I'd ask that this {appear|be summarized} in @RPT, with {the department's|a} response.|{Please|Kindly} {note|log} this for @RPT and {tell me|let me know} how it will be {handled|addressed}.}",
    W_SUFFIX_MANY:
      "{Please include these concerns in @RPT and {tell me|let me know} how @DEPT will {address|respond to} them.|I'd like these {included|summarized} in @RPT, along with how @DEPT plans to respond.|Please {summarize|record} my concerns in @RPT and let me know what @DEPT will do about them.|I'd ask that these {appear|be summarized} in @RPT, with {the department's|a} response.|{Please|Kindly} {note|log} these for @RPT and {tell me|let me know} how they'll be {handled|addressed}.}",
  };

  // Subject lines. One is picked per email from the pools that apply: the
  // place and agency pools only once those fields are filled in, topic
  // subjects only when the email covers that topic, and year-end ones only
  // from October on. No residency claims ("resident"), and nothing that
  // assumes the department has a drone program.
  const SUBJECTS_GENERIC = [
    "AB 481 concern", "AB 481 concerns", "AB481 concern", "ab 481 concern", "AB 481 complaint/concern",
    "AB 481 complaint", "Concern under AB 481", "Concerns under AB 481", "AB 481 concern for the annual report",
    "AB 481 concern for the report covering $YEAR", "For the military equipment report covering $YEAR", "Military equipment concern (AB 481)",
    "Drone concern (AB 481)", "Concern about police drones", "Police drones - AB 481 concern", "Please log: AB 481 concern",
    "AB 481 concern - please log", "AB 481 concern to include in the annual report", "Public concern under AB 481",
    "Concern re: military equipment", "Concern re: police drones", "Military equipment use - concern", "Drone use concern",
    "Drones and AB 481", "AB 481 / drones", "AB 481 military equipment concern", "Annual military equipment report - my concern",
    "My concerns about police drones", "Concerns about drone use", "Concern for the AB 481 report",
    "Written concern under Gov. Code 7072", "Gov. Code 7070 concern", "Military equipment (AB 481): comment and concern",
    "Questions and concerns about drones", "Police drone concerns", "Concern about drone use",
    "Requests for the next military equipment report", "AB 481 report requests", "What I'd like in the AB 481 report",
    "Please count this concern (AB 481)", "drone concerns", "AB481 - drones", "Question and concern about drones",
    "Police drones", "Military equipment", "Drones", "Drone oversight",
    "AB 481 oversight concern", "$YEAR AB 481 concern", "AB 481 concern ($YEAR)", "Concern for the AB 481 report covering $YEAR",
    "Military equipment concern, $YEAR", "Concern to include in the report covering $YEAR",
  ];
  // w: worry indexes, a: request ids. Used when any of them is picked.
  const SUBJECTS_TOPIC = [
    { t: "Concern about drones and privacy", w: [0, 2] }, { t: "Privacy concern: police drones", w: [0, 2] },
    { t: "Drone privacy concern", w: [0, 2] }, { t: "Drone video retention question", w: [2] },
    { t: "Drones at protests", w: [3] }, { t: "Concern: drones over public gatherings", w: [3] },
    { t: "Drones on routine calls", w: [1] }, { t: "Cost of police drones", w: [5], a: ["cost"] },
    { t: "What does the military equipment cost?", a: ["cost"] },
    { t: "Who approves police drones?", w: [4], a: ["approval", "renewal", "collab", "exigent", "openended"] },
    { t: "Yearly renewal vote (AB 481)", a: ["renewal"] }, { t: "AB 481 approval and renewal", a: ["approval", "renewal"] },
    { t: "Emergency-use exceptions (AB 481)", a: ["exigent"] }, { t: "AB 481 audits", a: ["audits"] },
  ];
  const SUBJECTS_YEAREND = ["Before year end: AB 481 concern", "Year-end AB 481 concern", "AB 481 concern before December 31"];
  const SUBJECTS_PLACE = [
    "$PLACE police drones", "Concern about police drones in $PLACE",
    "Police drones in $PLACE", "Drones in $PLACE", "Drone use in $PLACE", "Drones and $PLACE - AB 481 concern", "AB 481 concern ($PLACE)",
    "AB 481 concern - $PLACE", "$PLACE: AB 481 concern", "$PLACE military equipment concern", "Military equipment in $PLACE",
    "Concern about drones in $PLACE", "$PLACE AB 481 report", "For $PLACE's military equipment report covering $YEAR",
    "$PLACE military equipment report - concern", "Police drone use in $PLACE", "Drones and $PLACE", "Surveillance drones and $PLACE",
    "Concerns about surveillance drones in $PLACE", "AB 481 in $PLACE", "$PLACE and AB 481", 
  ];
  const SUBJECTS_AGENCY = [
    "$AGENCY and drones", "$AGENCY military equipment", "$AGENCY's military equipment", "Concern about drones and $AGENCY",
    "AB 481 concern: $AGENCY", "AB 481 concern re: $AGENCY", "$AGENCY - AB 481 concern", "$AGENCY AB 481 report",
    "For $AGENCY's AB 481 report covering $YEAR", "$AGENCY military equipment report", "Concern for $AGENCY's annual report",
    "Drones and $AGENCY", "Any drone use by $AGENCY",
  ];

  // The sender's own views. No residency claims (the sender adds that if
  // they want) and nothing that assumes what the department has: a
  // department with no drones still gets a sensible sentence.
  // `example` is the gray sample text shown in the own-words box.
  const WORRIES = [
    {
      label: "Drones can see into backyards and windows, and I don't want homes filmed.",
      example: "I don't want a camera in the sky that can see into people's yards while their kids play.",
      text:
        "{Drones can see into backyards and windows|A drone overhead can see into yards and upstairs windows|Drone cameras can look into places a patrol car can't, like backyards and windows|From the air, a camera can see over fences and into windows|A drone can look down into yards that are private from the street|Police drones can see a lot more than an officer on the ground}" +
        "{, and |. }" +
        "{I don't want {people's homes|homes|backyards|private yards} {filmed|recorded|watched} {that way|from the air|from above|}|I'm not comfortable with {homes|people's yards|backyards} being {filmed|recorded} {that way|from above|}|I think that's {an invasion of privacy|too intrusive|a real privacy problem}|I worry about what that means for {privacy|people's privacy}{ at home|}}.",
    },
    {
      label: "Drones shouldn't be sent to routine calls, only real emergencies.",
      example: "A barking dog or a noise complaint doesn't need a drone. Save them for emergencies where someone could get hurt.",
      text:
        "{{I don't think|I don't believe} drones should be {sent to|used for|dispatched to} {routine|everyday|ordinary|low-level} calls{. They should be|, and they should be} {kept|saved|reserved} for {real|serious|genuine} emergencies.|Drones should be {saved|kept|reserved} for {serious|real|genuine} emergencies, not {sent out on|used for} {everyday|routine|ordinary} calls.|I'm concerned about drones being {used for|sent to} {ordinary|routine|minor} calls {instead of being kept for emergencies|when an officer could just go|rather than real emergencies}.|{Sending|Flying} a drone to {routine|minor|everyday} calls {seems like overkill to me|goes too far|isn't what I'd want}.}",
    },
    {
      label: "I want to know how long drone video is kept, who sees it, and if it's shared.",
      example: "If a drone records me walking to the store, I want to know who can watch that video and when it gets deleted.",
      text:
        "{I want to know|I'd like to know|It isn't clear to me|I'd like to understand} how long {drone video|drone footage|footage from police drones|recorded drone video} is {kept|stored|retained}" +
        "{, who {can watch|has access to|can see} it, and whether it's shared with {other agencies|outside agencies|anyone outside the department}.|. I'd also like to know who {can watch|has access to} it and whether {it's|it gets} shared {outside the department|with other agencies}.|, and who else {can get|might get|has access to} it.|, and which other agencies {can get|might get|have access to} it.}",
    },
    {
      label: "I don't want drones flying over protests or public gatherings.",
      example: "People should be able to go to a rally without being recorded from above. That could scare people away from speaking up.",
      text:
        "{I don't want drones {flying|hovering} over {protests|demonstrations} or other public gatherings.|People shouldn't have to worry about being filmed from the air at a {protest|rally|public event}.|I'm worried about drones being used to {watch|monitor|record} {protests|demonstrations} and other gatherings.|Drones over a {protest|demonstration} would make people think twice about showing up, and that worries me.|{Filming|Recording} {protests|rallies} from above {could|would} {discourage|chill} people from {speaking out|taking part}.}",
    },
    {
      label: "The public should have a real say before police drone use grows.",
      example: "I'd want a real public conversation before police drones become an everyday thing.",
      text:
        "{I'd like {the public|residents} to have a real say before police drone use {grows|expands}{ any further|}.|{The public|Residents} should {have a real voice in|get a say on} how far police drone use goes.|Decisions about police drones should get real public input{, not just a line on a consent calendar|}.|I don't want police drone use to {grow|expand|spread} without {the public|residents|the community} getting a {real|meaningful} say.}",
    },
    {
      label: "I'm worried about what drones cost, including officer time.",
      example: "I'd rather the money spent on drones go to things that prevent crime in the first place.",
      text:
        "{I'm worried about|I'd like to know|I'm concerned about|I have questions about} {what police drones cost|the cost of police drones|whether drones are worth what they cost|what drone use really costs the public}, {including|counting} {officer time|the officers who fly them|staff time|the hours spent running them}.",
    },
    {
      label: "I'm uneasy about police drones.",
      example: "I just don't like the idea of police drones overhead. It changes how it feels to be outside.",
      text:
        "{I'm uneasy about|I have serious reservations about|I'm not comfortable with|I have real doubts about} {police drones|the police using drones|drone surveillance by the police}{ in $PLACE| in general|}.",
    },
  ];

  // Each ask requests that the report show compliance, so it holds whether or
  // not the agency has complied.
  const ASKS = [
    {
      id: "approval",
      title: "Show that the council or board approved it",
      labels: ["Approval", "Ordinance and approval", "What was approved"],
      what: "Asks for the ordinance number and date, and each model it covers.",
      text:
        "{?{Residents should be able to see|I'd like to see|It should be easy to see|I want to know} {exactly |}what the $BODY {approved|actually approved|signed off on|authorized}. }" +
        "{@Law requires the $BODY to approve|Under @LAW, the $BODY has to approve|The $BODY is required by @LAW to approve|@Law says the $BODY must approve} {a @POLICY|the department's @POLICY} {by ordinance|through an ordinance} before @DEPT {acquires or uses|gets or uses|buys, borrows or uses} {this equipment|military equipment}<7071(a)(1)>. " +
        "{In @RPT, please {give|list|include} the ordinance number and {the date it was adopted|its adoption date}|@PLEASE_INCLUDE the ordinance number and adoption date in @RPT|I'd like @RPT to {give|show} the ordinance number and {the date it was adopted|its adoption date}}, {along with|and} {each type of equipment it covers by model number|the model number of every item it covers|a model-by-model list of what it covers}. " +
        "{Under @LAW, each model|Each model number|Every model} {counts as|is} {a separate type|its own type} of equipment<7070(f)>.",
    },
    {
      id: "renewal",
      title: "Hold the yearly renewal vote",
      labels: ["Yearly renewal vote", "Annual renewal", "Renewal vote"],
      what: "Asks for a real vote each year, not just \"received and filed.\"",
      text:
        "{?{@Law doesn't let an approval run {forever|indefinitely}.|An approval under @LAW isn't permanent.|A one-time approval isn't enough under @LAW.|{This|The approval} is supposed to come up for a vote every year.|The yearly renewal is the public's main check on this equipment.} }" +
        "The $BODY {has to|must|is required to} {review|revisit|take another look at} {the|its} {military equipment ordinance|AB 481 ordinance|ordinance approving this equipment} at least {once a year|annually|every year} and {vote on whether to renew it|hold a vote on renewing it|vote on whether to keep it in place}<7071(e)(1)>. " +
        "{As part of that review|When it does|At the same time}, it {has to|must} decide {for each type of equipment whether it|type by type whether the equipment|whether each type of equipment} {still meets the standards for approval|still meets the law's approval standards|still qualifies for approval}{, and either drop it or change the policy if it doesn't|, and {drop|disapprove} any type that doesn't or require changes to the policy|}<7071(e)(2)>. " +
        "{Please bring @RPT to the $BODY|I'd like @RPT brought to the $BODY|I'm asking that @RPT go to the $BODY|@Rpt should go before the $BODY} as {its own agenda item|a separate agenda item|a stand-alone item|a regular agenda item} {with that vote|for that vote|so it can vote on renewal}{, rather than just being received and filed|}. " +
        "{?{Please also list|I'd also like a list of|It would help to see} the dates of {every renewal vote|each renewal vote|past renewal votes} since the ordinance was adopted.}",
    },
    {
      id: "drones",
      title: "Report how drones are used",
      labels: ["Drone use", "How drones are used", "Drone flights"],
      what: "Asks for flight counts by purpose, and whether drones are sent to calls.",
      text:
        "{?{I want to understand how drones are {actually|really} used{ here| locally|}.|I'd like a {clearer|better|fuller} picture of how drones are used{ locally| here|}.|Drones are the part of this I care {most|the most} about.|I'd like real numbers on drone use.|Drone use is what I {most want to understand|care about most}.} }" +
        "{Drones are military equipment under @LAW|@Law {treats|counts|classifies} drones as military equipment|Drones {count as|are classified as} military equipment under @LAW}<7070(c)(1)>. " +
        "{The report|@Rpt|The annual report} {has to|must|is supposed to} {summarize|describe|give a summary of} {how each type {was|is} used and {why|for what purpose}|what each type was used for and why|how and why each type was used}<7072(a)(1)>. " +
        "{Please {include|give|report}|I'd like {to see|the report to include}|The report should {include|give}} {the number of drone flights in $YEAR|a count of drone flights during $YEAR|drone flight totals for $YEAR}, {broken down|sorted|listed} by purpose and by model. " +
        "{Please also say|It should also say|I'd also like to know} whether @DEPT {sends drones to calls as a first responder|uses drones as first responders to calls|dispatches drones to 911 calls}{ or launches them from docks| or flies them from automated docks|}{, and when the $BODY approved {that|those uses|that kind of use}|, and when {that use was|those uses were} approved by the $BODY|, and whether the $BODY approved {it|that use}}<7071(a)(1)(E)>.",
    },
    {
      id: "cost",
      title: "Count the full cost",
      labels: ["Full cost", "Cost", "Staff time and cost"],
      what: "Asks that officer time and overtime be counted.",
      text:
        "{?{Equipment costs more than its price tag.|The real cost of this equipment includes staff time.|I'd like to know what this equipment really costs the public.|Staff time is part of the cost too.|Officer hours are a real cost.} }" +
        "{The report|@Rpt|The annual report} {has to|must} {give|state|include} {the {total|full} yearly cost of each type{ of equipment|}|the full annual cost of each type|each type's total cost for the year}, {including|counting} personnel, training{, transportation|}, maintenance{, storage|} and upgrades, {and|as well as} {where the money comes from|the source of the funds}<7072(a)(4)>. " +
        "{Please {include|count}|I'd like {the report|it} to {include|count}|I'm asking that the report {include|count}} {the officer time spent|the hours officers spend} {flying, training on and maintaining|operating, training on and maintaining|running and maintaining} {each type|this equipment}{, overtime included|, including overtime|}.",
    },
    {
      id: "channel",
      title: "A real way to file concerns",
      labels: ["Filing concerns", "Complaint process", "How to raise concerns"],
      what: "Asks the department to publish how residents file AB 481 concerns.",
      text:
        "{?{It should be {easy|simple} for {residents|people|the public} to raise concerns like this one.|{Residents need|People need|The public needs} {a clear|a simple|an obvious} way to raise {concerns like this|these concerns|concerns like mine}.|There should be {an obvious|a clear|one} place to send {concerns like mine|concerns like this|this kind of concern}.|{People|Residents} shouldn't have to {guess|hunt for|search for} {where to send this|the right address|where concerns go}.} }" +
        "{The use policy|@Dept's use policy|Your use policy} {is supposed to|has to|must} {explain|say|spell out} how {the public|residents|members of the public} can {register|submit|file|send} {complaints, concerns or questions|complaints or concerns|concerns} about {each type of equipment|this equipment|each piece of equipment|any of this equipment}, and how @DEPT {makes sure|ensures|will make sure} each one gets a {timely|prompt} {answer|response}<7070(d)(7)>. " +
        "{Please|I'd ask you to|I'm asking you to} {describe|explain|lay out} that process in @RPT, {post it on your website|put it on your website|publish it online}, and {handle this message under it|use it for this message|treat this message as filed under it}.",
    },
    {
      id: "posting",
      title: "Post the report and hold the public meeting",
      labels: ["Posting and public meeting", "Report and community meeting", "Public access"],
      what: "Asks for the report online and a community meeting within 30 days.",
      text:
        "{?{{People|The public|Residents} can't {weigh in on|comment on} a report they can't find.|I'd like to be able to {find and read|find|read} the report{ easily|}.|I'd like to {attend|go to|come to} the community meeting on the report.|I want to be able to read the report and ask {about it|questions about it|questions}.|{The report|This report} {is only useful|only helps} if {people|the public} can find it.} }" +
        "{The use policy and every annual report|The policy and each annual report} {have to|must} {stay|remain|be kept} on {the department's|your department's|your} website @WHILE_IN_USE<7071(d)(2),7072(a)>. " +
        "{Within 30 days of releasing each report|No more than 30 days after each report comes out}, @DEPT {also |}{has to|must} hold at least one {well-publicized, conveniently located|well-advertised, easy-to-reach} community meeting {about it|on it|where the public can ask questions}<7072(b)>. " +
        "{Please post|I'm asking you to post} @RPT {as soon as it's released|promptly|on the website as soon as it's out}, and {tell me|let me know|send me} the {meeting date|date of the meeting} {once it's set|when it's scheduled|as soon as it's set}.",
    },
    {
      id: "collab",
      title: "Other agencies' equipment used here",
      labels: ["Other agencies\x27 equipment", "Outside agencies", "Shared equipment"],
      what: "Asks the report to cover sheriff or neighboring-agency drones used locally.",
      text:
        "{?{Equipment from {neighboring|other|nearby} agencies can be used here too.|Other agencies' {drones and equipment|drones|equipment} can be used here too.|This {applies to|covers} other agencies' equipment as well.|The rules cover {borrowed and shared|borrowed|shared} equipment too.|{Borrowed|Shared} equipment {counts|is covered} too.} }" +
        "{{Working with|Teaming up with|Partnering with} another agency to {use|deploy} military equipment {inside|within|in} $PLACE|Joint use of military equipment with another agency {inside|within|in} $PLACE} {needs|requires} {approval from the $BODY|the $BODY's approval|a vote of the $BODY}<7071(a)(1)(D)>. " +
        "{Please list|The report should list|I'd like the report to list|Please {identify|note}} {{each time|every time} {that happened in $YEAR|that happened during $YEAR|another agency's drones or other military equipment were used {here|locally} alongside @DEPT in $YEAR}|each such joint use {in|during} $YEAR}{, and when the $BODY approved it|, with the date of the $BODY's approval| and the $BODY approval that covered it}.",
    },
    {
      id: "audits",
      title: "Audits and policy violations",
      labels: ["Audits", "Audits and violations", "Oversight"],
      what: "Asks whether anyone checked that the equipment was used by the rules.",
      text:
        "{?{A report that says there were no violations only means something if someone looked.|I'd like to know who checks that this equipment is used by the rules.|Rules only matter if someone checks them.|I'd like to know whether anyone {checks|reviews|audits} how this equipment is {used|actually used}.} }" +
        "{The annual report|@Rpt|The report} {must|has to} include {the results of any internal audits|any internal audit results}, {any information about|anything known about} violations of the use policy, and {what was done about them|the response to them|any action taken}<7072(a)(3)>. " +
        "{Please say|I'd like the report to say|Please report} whether {anyone audited|anyone checked|there was an audit of} the use of each type of equipment {in|during} $YEAR and what {was found|turned up|came of it}{. If no audit was done, {the report should say {that|so}|please say so {plainly|directly|clearly}|that should be stated {plainly|clearly}|I'd like that stated}.|, or that no audit was done.|, or {state|say} {plainly|clearly} that no one audited it.}" +
        "{? {Before it renews approval|When it votes on renewal}, the $BODY is supposed to {confirm|find} that past use followed the policy<7071(d)(1)(D),7071(e)(2)>, and that {finding|conclusion} should {rest on|be based on|come from} an actual review.}",
    },
    {
      id: "exigent",
      title: "No emergency loophole",
      labels: ["Emergency use", "Emergency exceptions", "No emergency loophole"],
      what: "Asks whether the policy lets the department skip approval in emergencies.",
      text:
        "{?{Some use policies let a department skip approval \"in exigent circumstances.\"|Some {use policies|policies} {have|include|carry} an emergency exception{ in them|}.|I'm {concerned|worried|uneasy} about emergency exceptions in {use policies|these policies}.|An emergency {clause|exception} {can|could} {undercut|get around} the {whole approval process|approval requirement}.} }" +
        "{@Law has no emergency exception to approval from the $BODY|@Law requires approval from the $BODY first and makes no exception for emergencies|There's no emergency exception in @LAW to approval from the $BODY}<7071(a)(1)>. " +
        "If {the|your} use policy {lets @DEPT|allows @DEPT to} {use or borrow|use, borrow or acquire} military equipment without approval in an emergency, {please say so in @RPT|I'd like @RPT to say so} and {list each time that happened in $YEAR|list every such use {in|during} $YEAR}. " +
        "{Please ask the $BODY to {remove|strike|take out} {that language|that clause|that exception}|I'd like the $BODY to {remove|strike|drop} {that language|that clause|the exception}|{That language|That clause|An exception like that} should {come out of the policy|be removed from the policy|be struck from the policy|come out|be removed}|I'm asking that the $BODY {remove|strike} {that clause|the exception}{ if it's there|}}.",
    },
    {
      id: "openended",
      title: "A closed list of uses",
      labels: ["Allowed uses", "Open-ended uses", "A closed list of uses"],
      what: "Asks that the list of allowed uses be closed, with no \"including but not limited to.\"",
      text:
        "{?{A use policy should say what the equipment can be used for{, and stop there|, and nothing more|}.|The list of allowed uses should {actually limit something|be a real limit|mean something}.|An open-ended list of uses isn't much of a {limit|restriction}.|{Allowed uses|The uses allowed} should be {spelled out|listed} {in full|completely|one by one}.} }" +
        "{The use policy|Your use policy} {has to|must} {state|spell out|list} the purposes and authorized uses for each type{ of equipment|}<7070(d)(2)>, and {any other use|any use outside that list|using it any other way} {needs|requires} approval from the $BODY first<7071(a)(1)(E)>. " +
        "{A list that says \"including but not limited to\"|Wording like \"including but not limited to\"{ or \"any lawful purpose\"|}|An open-ended list (\"including but not limited to\")|A catch-all like \"any lawful purpose\"|Open-ended {wording|language} in that list} {puts no {real |}limit on use{ at all|}|defeats {that|the point}|doesn't {really |}limit anything|{undoes|undercuts} that {requirement|rule}}. " +
        "{Please list|I'd like @RPT to list|The report should {list|name}|Please {name|spell out}} {every purpose each type was {used for|actually used for}|each purpose each type of equipment served|what each type was actually used for} {in|during} $YEAR. " +
        "{{Please also|Please|I'd also like you to} ask the $BODY to {make sure|check that|confirm that} the {list of allowed uses|list of authorized uses|use list} is closed, with no {open-ended wording|catch-all wording|\"including but not limited to\"}.|I'd {also |}like the $BODY to {confirm|make sure} that the {list of allowed uses|use list} is closed and {doesn't include|has no} {open-ended|catch-all} {wording|language}.|If any part of the {list|use list} is open-ended, {please ask the $BODY to|I'd like the $BODY to} {replace it with a closed list|close it|narrow it to a closed list}.|{Please also confirm|Please confirm|I'd like confirmation} that the {list of allowed uses|use list} is closed, and if {any of it|any part} is open-ended, {ask the $BODY to close it|that the $BODY close it}.}",
    },
  ];

  // Citation styles, one per email. "none" leaves only the plain-words reference.
  const CITE_STYLES = [
    { id: "section", weight: 35 },
    { id: "gov", weight: 25 },
    { id: "govlong", weight: 10 },
    { id: "symbol", weight: 10 },
    { id: "none", weight: 20 },
  ];

  // The first citation in an email always names the code; later ones use
  // the email's own style.
  function renderCites(text, style, longFirst = true) {
    let first = longFirst;
    return text.replace(/ ?\u0001([^\u0002]+)\u0002/g, (_, list) => {
      const s = first && (style === "section" || style === "symbol") ? (style === "section" ? "govlong" : "gov") : style;
      first = false;
      return renderCite(list.split(","), s);
    }).replace(/ +([.,?])/g, "$1");
  }

  function renderCite(list, style) {
    const and = (xs) => (xs.length === 1 ? xs[0] : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1]);
    const many = list.length > 1;
    switch (style) {
      case "section": return ` (section${many ? "s" : ""} ${and(list)})`;
      case "gov": return ` (Gov. Code §${many ? "§" : ""} ${and(list)})`;
      case "govlong": return ` (Government Code section${many ? "s" : ""} ${and(list)})`;
      case "symbol": return ` (§${many ? "§" : ""} ${and(list)})`;
      default: return "";
    }
  }

  // ---- Engine ----
  // Seeded PRNG so a given seed always gives the same email (typing in the
  // form must not reshuffle the wording).
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function hash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rngFor(seed, key) { return mulberry32(hash(seed + ":" + key)); }
  function pickIdx(rng, n) { return Math.floor(rng() * n); }

  function splitTop(s) {
    const parts = []; let depth = 0; let cur = "";
    for (const ch of s) {
      if (ch === "{") depth++;
      if (ch === "}") depth--;
      if (ch === "|" && depth === 0) { parts.push(cur); cur = ""; } else cur += ch;
    }
    parts.push(cur);
    return parts;
  }

  function expand(s, rng, depth) {
    if ((depth || 0) > 20) throw new Error("grammar too deep");
    let out = "";
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (ch === "{") {
        let d = 1, j = i + 1;
        while (j < s.length && d) { if (s[j] === "{") d++; else if (s[j] === "}") d--; j++; }
        const inner = s.slice(i + 1, j - 1);
        if (inner.startsWith("?")) {
          if (rng() < 0.5) out += expand(inner.slice(1), rng, (depth || 0) + 1);
        } else {
          const opts = splitTop(inner);
          out += expand(opts[pickIdx(rng, opts.length)], rng, (depth || 0) + 1);
        }
        i = j - 1;
      } else if (ch === "@") {
        const m = /^@([A-Za-z_]+)/.exec(s.slice(i));
        if (!m || !(m[1] in RULES)) throw new Error("unknown rule " + s.slice(i, i + 20));
        out += expand(RULES[m[1]], rng, (depth || 0) + 1);
        i += m[0].length - 1;
      } else {
        out += ch;
      }
    }
    return out;
  }

  function finish(text, ctx) {
    return text
      .replace(/<([^>]+)>/g, "\u0001$1\u0002")
      .replace(/\$(THE_AGENCY|AGENCY|BODY|PLACE|DATE|YEAR)/g, (_, k) => ctx.fields[k])
      // "Milpitas's", "Board of Supervisors's" -> plain apostrophe.
      .replace(/([A-Za-z]s)'s\b/g, "$1'")
      // "on December 18, 2026, so that" takes a comma after the year.
      .replace(/(\b[A-Z][a-z]+ \d{1,2}, \d{4}) (?=[a-z])/g, "$1, ")
      .replace(/ {2,}/g, " ")
      .replace(/ +([.,?])/g, "$1")
      .trim();
  }

  function gen(src, seed, key, ctx) { return finish(expand(src, rngFor(seed, key)), ctx); }

  function weighted(rng, items) {
    const total = items.reduce((a, b) => a + b.weight, 0);
    let r = rng() * total;
    for (const it of items) { if ((r -= it.weight) < 0) return it.id; }
    return items[items.length - 1].id;
  }

  // fields: {AGENCY, BODY, PLACE, DATE, YEAR, NAME, CONTACT}; any may be "".
  // A blank field gets wording that reads naturally, never a [PLACEHOLDER].
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  function resolveFields(f) {
    const t = (v) => (v || "").trim();
    const agency = t(f.AGENCY);
    return {
      AGENCY: agency || "the department",
      THE_AGENCY: agency ? (/^the /i.test(agency) ? agency : "the " + agency) : "the department",
      BODY: t(f.BODY) || guessBody(agency),
      PLACE: t(f.PLACE) || "the department's jurisdiction",
      DATE: t(f.DATE), YEAR: t(f.YEAR),
      MONTH: MONTHS.indexOf((t(f.DATE).match(/^[A-Za-z]+/) || [""])[0]) + 1,
      NAME: t(f.NAME), CONTACT: t(f.CONTACT),
      known: { AGENCY: !!agency, PLACE: !!t(f.PLACE) },
    };
  }

  // Who approves the policy, when the sender left it blank.
  function guessBody(agency) {
    if (/sheriff|probation|district attorney/i.test(agency)) return "Board of Supervisors";
    if (/\b(city|town)\b|police department|\bpd\b/i.test(agency) && !/transit|\bbart\b|universit|college|campus|district|park district|parks and rec|\bport of\b|airport|school/i.test(agency)) return "city council";
    return "governing body";
  }

  // ---- Layout ----
  // Each email also gets its own look: requests as paragraphs or a list
  // (numbers, letters or bullets, sometimes indented), short labels or none,
  // concerns as a paragraph or bullets, and the closing as prose or a list.
  const ORDERED = ["1.", "1)", "(1)", "a.", "a)"];
  const BULLETS = ["-", "•", "*"];
  const LABEL_STYLES = [
    { id: "none", weight: 40 }, { id: "colon", weight: 25 }, { id: "period", weight: 12 },
    { id: "caps", weight: 10 }, { id: "dash", weight: 8 }, { id: "star", weight: 5 },
  ];

  function pickLayout(seed) {
    const r = rngFor(seed, "layout");
    const pick = (arr) => arr[Math.floor(r() * arr.length)];
    const ordered = r() < 0.6;
    return {
      askList: r() < 0.55,
      marker: ordered ? pick(ORDERED) : pick(BULLETS),
      indent: pick(["", "", "", "\t", "  "]),
      spaced: r() < 0.6,
      label: weighted(r, LABEL_STYLES),
      worryList: r() < 0.3,
      worryMarker: pick(BULLETS),
      closeList: r() < 0.3,
    };
  }

  function markerAt(style, i) {
    if (BULLETS.includes(style)) return style;
    return style.replace(/[1a]/, /a/.test(style) ? String.fromCharCode(97 + i) : String(i + 1));
  }

  function renderList(items, style, layout) {
    return items.map((t, i) => `${layout.indent}${markerAt(style, i)} ${t}`).join(layout.spaced ? "\n\n" : "\n");
  }

  function withLabel(label, text, style) {
    switch (style) {
      case "colon": return `${label}: ${text}`;
      case "period": return `${label}. ${text}`;
      case "caps": return `${label.toUpperCase()}: ${text}`;
      case "dash": return `${label} - ${text}`;
      case "star": return `*${label}*: ${text}`;
      default: return text;
    }
  }

  // picked: {worries: [index…] (in display order), own: string, asks: [id…]}
  // subjectSeed (optional) lets the page shuffle the subject on its own.
  function compose(seed, rawFields, picked, subjectSeed) {
    const fields = resolveFields(rawFields);
    const frame = rngFor(seed, "frame");
    const ctx = { fields, citeStyle: weighted(frame, CITE_STYLES) };
    const layout = pickLayout(seed);
    // Every frame draw happens here, so ticking a box can't shift later ones.
    const askFirst = frame() < 0.2 && picked.asks.length > 0;
    const askIntro = frame() < 0.5;
    const mergeHead = frame() < 0.35;
    // Order by a per-item hash, so ticking one more keeps the others in place.
    const byHash = (ids, tag) => ids.slice().sort((x, y) => hash(seed + ":" + tag + ":" + x) - hash(seed + ":" + tag + ":" + y));
    const g = (src, key) => gen(src, seed, key, ctx);
    // A block is a paragraph, or an intro line that a list follows directly.
    const blocks = [];

    // Worries: per-seed order, own words first (on one line, ending in a period).
    const order = byHash(picked.worries, "w");
    const sentences = order.map((i) => g(WORRIES[i].text, "w" + i));
    let own = (picked.own || "").replace(/\s+/g, " ").trim();
    if (own && !/[.!?…"')\]]$/.test(own)) own += ".";
    if (own) sentences.unshift(own);
    const worryBlocks = [];
    if (sentences.length) {
      const many = sentences.length > 1 || own.length > 140;
      const suffix = g(many ? "@W_SUFFIX_MANY" : "@W_SUFFIX_ONE", "ws");
      if (layout.worryList && sentences.length > 1) {
        worryBlocks.push(introAndList(g("@W_LIST_INTRO", "wli"), renderList(sentences, layout.worryMarker, { indent: "", spaced: false })));
        worryBlocks.push(suffix);
      } else {
        const intro = "@W_INTRO" + (askFirst ? "_LATE" : "") + (many ? "" : "_ONE");
        worryBlocks.push((g(intro, "wi") + " " + sentences.join(" ") + " " + suffix).replace(/ {2,}/g, " ").trim());
      }
    }

    const askIds = byHash(picked.asks, "a");
    const askParas = askIds.map((id) => {
      const a = ASKS.find((x) => x.id === id);
      const label = a.labels[Math.floor(rngFor(seed, "lab-" + id)() * a.labels.length)];
      return withLabel(label, g(a.text, "a-" + id), layout.label);
    });

    if (!askFirst) blocks.push(...worryBlocks);
    if (askParas.length) {
      if (layout.askList && askParas.length > 1) {
        blocks.push(introAndList(g("@LIST_INTRO", "li"), renderList(askParas, layout.marker, layout)));
      } else {
        if (worryBlocks.length && !askFirst && askIntro) blocks.push(g(askParas.length === 1 ? "@ASK_INTRO_ONE" : "@ASK_INTRO", "ai"));
        blocks.push(...askParas);
      }
    }
    if (askFirst) blocks.push(...worryBlocks);

    const opening = g("@OPENING", "open") + " " + g("@NOT_OFFICER", "notoff");
    const why = g("@WHY_NOW", "why");
    const head = mergeHead ? [opening + " " + why] : [opening, why];

    let closing;
    if (layout.closeList) {
      const style = BULLETS.includes(layout.marker) ? "1." : layout.marker;
      const items = [g("@CLOSE_FIRST", "c1"), g("@CLOSE_SECOND", "c2"), g("@CLOSE_THIRD", "c3")];
      closing = [introAndList(g("@CLOSE_LIST_INTRO", "cli"), renderList(items, style, layout)), g("@TIMELY", "ct")];
    } else {
      closing = [g("@CLOSING", "close")];
    }

    // No name: no sign-off at all (the page warns about it).
    const sign = [];
    if (fields.NAME) sign.push(g("@SIGNOFF", "sign"), fields.NAME);
    if (fields.CONTACT) sign.push(fields.CONTACT);

    const greeting = g(fields.known.AGENCY ? "@GREETING" : "@GREETING_ANON", "greet");
    // One request: the closing and the late worry intro refer to it in the
    // singular.
    // One request: the closing and the late worry intro refer to it in the
    // singular. No requests: the closing asks who will answer the concerns.
    // The sender's own words are left exactly as typed.
    const n = picked.asks.length;
    const fix = (s) => n === 1
      ? s.replace(/\b(the|my) requests\b/g, "$1 request").replace(/\bthese requests\b/g, "this request").replace(/\bthose requests\b/g, "that request")
      : n === 0 && picked.worries.length + (own ? 1 : 0) === 1
        ? s.replace(/\b(the|my) requests\b/g, "$1 concern").replace(/\b(these|those) requests\b/g, "this concern")
      : n === 0 ? s.replace(/\b(the|my|these|those) requests\b/g, "$1 concerns") : s;
    const one = (s) => (own ? s.split(own).map(fix).join(own) : fix(s));
    const parts = [greeting, ...head, ...blocks, ...closing].map(one);
    if (sign.length) parts.push(sign.join("\n"));

    return {
      subject: pickSubject(subjectSeed || seed, ctx, picked),
      body: renderCites(parts.join("\n\n"), ctx.citeStyle),
      citeStyle: ctx.citeStyle,
      layout,
      unsigned: !fields.NAME,
      empty: !blocks.length,
      preview: (id) => renderCites(g(ASKS.find((a) => a.id === id).text, "a-" + id), ctx.citeStyle, false),
    };

    function introAndList(intro, list) {
      return intro + (/:$/.test(intro) ? "\n" : "\n\n") + list;
    }
  }

  // ---- Rich-text copy ----
  // Turns the plain email (as generated, or as the sender edited it) into
  // simple HTML for the clipboard, so a paste into Gmail or Outlook gets real
  // lists and bold labels. Plain text goes on the clipboard alongside it.
  const LABEL_SET = new Set(ASKS.flatMap((a) => a.labels.map((l) => l.toLowerCase())));
  const ITEM_RE = /^[\t ]*(?:(\d{1,2})[.)]|\((\d{1,2})\)|([a-j])[.)]|([-•*]))[\t ]+(.*)$/;

  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function inlineHtml(s) {
    const m = /^(\*?)([A-Za-z' -]{2,40}?)\1(:| -|\.)[\t ]+/.exec(s);
    if (m && LABEL_SET.has(m[2].toLowerCase())) {
      const rest = esc(s.slice(m[0].length));
      return m[3] === " -" ? `<b>${esc(m[2])}</b> - ${rest}` : `<b>${esc(m[2] + m[3])}</b> ${rest}`;
    }
    return esc(s);
  }

  function toHtml(plain) {
    const out = [];
    let para = [];
    let list = null; // {tag, type, items}
    const flushPara = () => { if (para.length) out.push(`<p>${para.map(inlineHtml).join("<br>")}</p>`); para = []; };
    const flushList = () => {
      if (!list) return;
      const type = list.type ? ` type="${list.type}"` : "";
      out.push(`<${list.tag}${type}>${list.items.map((t) => `<li>${inlineHtml(t)}</li>`).join("")}</${list.tag}>`);
      list = null;
    };
    for (const line of plain.replace(/\r\n?/g, "\n").split("\n")) {
      const m = ITEM_RE.exec(line);
      if (m) {
        flushPara();
        const tag = m[4] ? "ul" : "ol";
        const type = m[3] ? "a" : "";
        if (list && (list.tag !== tag || list.type !== type)) flushList();
        if (!list) list = { tag, type, items: [] };
        list.items.push(m[5]);
      } else if (!line.trim()) {
        flushPara(); // a blank line between list items keeps the list going
      } else {
        flushList();
        para.push(line.trim());
      }
    }
    flushPara();
    flushList();
    return `<div>${out.join("")}</div>`;
  }

  function pickSubject(seed, ctx, picked) {
    const has = (s) => (s.w || []).some((i) => picked.worries.includes(i)) || (s.a || []).some((id) => picked.asks.includes(id));
    const pool = SUBJECTS_GENERIC
      .concat(SUBJECTS_TOPIC.filter(has).map((s) => s.t))
      .concat(ctx.fields.MONTH >= 10 ? SUBJECTS_YEAREND : [])
      .concat(ctx.fields.known.PLACE ? SUBJECTS_PLACE : [])
      // "Sheriff's Office's" reads badly, so skip possessive subjects then.
      .concat(ctx.fields.known.AGENCY ? SUBJECTS_AGENCY.filter((s) => !(/'s\b/.test(ctx.fields.AGENCY) && s.includes("$AGENCY's"))) : []);
    const rng = rngFor(seed, "subj");
    return finish(pool[Math.floor(rng() * pool.length)], ctx);
  }

  function shuffleBy(arr, rng) {
    for (let i = arr.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }
    return arr;
  }

  // Whether a name typed over a picked department still means that
  // department ("San Mateo Police Dept.", "Hayward PD"), so the page keeps
  // its addresses. Every distinctive word must match both ways, so
  // "San Jose" doesn't pass for "San Mateo" or "East Palo Alto" for
  // "Palo Alto". A word still being typed counts if it starts a word it
  // could become. Sheriff swapped for police (or back) is a different
  // department, and "Napa County" typed over Napa's police means the sheriff.
  const NAME_GENERIC = ["police", "department", "dept", "pd", "sheriff", "sheriffs", "office", "county", "city", "of", "the", "and", "district", "university", "community", "college", "so", "dps", "public", "safety", "authority", "protection"];
  const nameWords = (s) => s.toLowerCase().replace(/'/g, "").split(/[^a-z]+/).filter((w) => w.length > 1).map((w) => (w === "saint" ? "st" : w));
  const nameRole = (s) => (/sheriff|county/i.test(s) ? "s" : /police/i.test(s) ? "p" : "");
  function sameDepartment(pickedName, typedName) {
    const was = nameRole(pickedName), now = nameRole(typedName);
    if (now && was && now !== was) return false;
    // A name that joins two towns ("Los Gatos/Monte Sereno") also matches
    // either town alone.
    const alts = [pickedName, ...(pickedName.includes("/") ? pickedName.split("/") : [])];
    return alts.some((alt) => {
      const picked = nameWords(alt).filter((w) => !NAME_GENERIC.includes(w));
      // A word of the picked name ("de" in Foothill-De Anza) stays even
      // though it also starts a generic word.
      // Only the last word can be one still being typed: an earlier word
      // must be whole, so "King City" doesn't pass for "Kingsburg".
      const words = nameWords(typedName);
      const fits = (p, t, i) => (i === words.length - 1 ? p.startsWith(t) : p === t);
      const typed = words.map((w, i) => [w, i]).filter(([w]) => picked.includes(w) || !NAME_GENERIC.some((g) => g.startsWith(w)));
      return picked.length > 0
        && typed.every(([t, i]) => picked.some((p) => fits(p, t, i)))
        && picked.every((p) => typed.some(([t, i]) => fits(p, t, i)));
    });
  }

  root.AB481Text = { RULES, WORRIES, ASKS, compose, toHtml, guessBody, expand, rngFor, shuffleBy, sameDepartment };
})(typeof window !== "undefined" ? window : globalThis);
