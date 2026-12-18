// Phrase grammar for the AB 481 concern email (docs/ab481_concern.html).
//
// Goal: many senders can use the same page without the department seeing one
// form letter. Every topic is built from slots, and every slot has several
// wordings, so two emails that make the same requests rarely share a sentence.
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
    RPT: "{the next report|the next annual report|the next military equipment report|the report covering $YEAR|the upcoming annual report|next year's report}",
    Rpt: "{The next report|The next annual report|The next military equipment report|The report covering $YEAR|The upcoming annual report|Next year's report}",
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
        "{I'm writing|I am writing|I want} to {register|submit|file|raise} {a concern|an AB 481 concern|a formal concern} about {the military equipment $AGENCY uses|$AGENCY's military equipment|military equipment used by $AGENCY}{, including drones|, especially drones|}. {Please log|Please record|I'd ask that you log|Kindly log} {it|this} as an AB 481 {complaint or concern|concern} {rather than|and not as} {general correspondence|ordinary correspondence|general mail|a general inquiry}." +
      "|" +
        "{Please treat this email as|This email is|Please accept this as} {a concern|a complaint or concern|a formal concern} under {AB 481|California's military equipment law (AB 481)|Government Code sections 7070 to 7075} about {$AGENCY's military equipment|the military equipment $AGENCY uses|$AGENCY's drones and other military equipment}. {Please log it as one|Please make sure it's @LOGGED that way|I'd like it @LOGGED as one}{, not as general correspondence|}." +
      "|" +
        "I have {some concerns|concerns|a few concerns} about {drones and other military equipment|the military equipment|police drones and other equipment} used by $AGENCY, and I'm {submitting|sending|raising} them under {AB 481|California's military equipment law, AB 481|the state's military equipment law (AB 481)}. Please {log|record|treat} this as an AB 481 {concern|complaint or concern}{ so it gets counted| so it's counted in the annual report|}." +
      "|" +
        "{This is|What follows is} {a|my} {concern|complaint or concern} about $AGENCY's {use of military equipment|military equipment, including drones}, {submitted|sent} under AB 481. {I'd ask that it be @LOGGED|Please have it @LOGGED|Please make sure it's @LOGGED} as an AB 481 concern{ and not just filed as general mail|}." +
      "}",
    WHY_NOW:
      "{" +
        "{AB 481|The law|State law} requires {your|the department's} annual military equipment report to {include a summary of|summarize} {any complaints or concerns received|the complaints and concerns received|the concerns it receives} about {the equipment|this equipment}<7072(a)(2)>. {I'm sending this on $DATE|This email is dated $DATE|I'm writing on $DATE}, so it {belongs in|should be included in|should appear in|counts toward} @RPTY." +
      "|" +
        "{Because|Since} {this is dated|I'm sending this on|this goes out on} $DATE, it {belongs in|should be counted in|falls within} @RPTY, which {has to|must|is required to} {include|contain|carry} a summary of the {complaints and concerns|concerns and complaints} {received during the year|the department received that year|received that year}<7072(a)(2)>." +
      "|" +
        "I'm sending this {on $DATE|before the end of $YEAR} {so that it is {counted|included|summarized}|because I want it {counted|included|summarized}} in @RPTY, {as|which is what} {AB 481|the law|state law} {requires|calls for}<7072(a)(2)>." +
      "|" +
        "{Each|Every} annual military equipment report {has to|must} {summarize|include a summary of|account for} the {complaints and concerns|concerns} {received that year|the department received}<7072(a)(2)>, so {please count this one in|this one belongs in|I'd like this counted in} @RPTY{ (I'm sending it on $DATE)|}." +
      "}",
    ASK_INTRO: "{I also have {a few|some} {specific requests|requests} for the report.|I'd also like to make {a few|some} requests about the report.|Beyond that, I have {a few|some} requests.|{There are|I have} also {a few|some} things I'd like the report to cover.|On top of that, I'm asking for {a few|some} specific things.}",
    LIST_INTRO: "{Specifically, I'm asking for the following.|I'd like the following in @RPT.|Here's what I'm asking for.|My requests are below.|{Here are|These are} my {specific |}requests.|I'm asking for these things in @RPT.}",
    CLOSING:
      "{" +
        "{Please reply in writing and {let me know|tell me|confirm} three things.|Could you please confirm three things?} First, that you {received|got} this and @LOGGED it as an AB 481 concern, {with a reference number if you {use them|assign one}|plus a tracking number if you have one|and any reference number}. Second, that it will be {summarized|included|counted} in @RPTY. Third, {who will respond to|who is handling|who will follow up on} {the requests above|my requests|these requests}, and {by when|when|roughly when}. @TIMELY" +
      "|" +
        "{Please confirm in writing|I'd appreciate written confirmation|I'd like written confirmation} that this was received and @LOGGED as an AB 481 concern ({with a reference number, if you assign one|and a reference number if you use them}), and that it will be {summarized|included|counted} in @RPTY. I'd also like to know who will {respond to|follow up on} {the requests above|my requests} and when. @TIMELY" +
      "|" +
        "Could you {reply in writing to confirm|confirm in writing} that this is @LOGGED as an AB 481 concern, give me a reference number if you use them, and confirm it will be {summarized|included} in @RPTY? Please also tell me who will {respond to|answer} {the requests above|my requests}, and by when. @TIMELY" +
      "|" +
        "{I'd ask for|Please send} a written reply {confirming|that confirms} {that you've|you have} @LOGGED this as an AB 481 {concern|complaint or concern} and that {it will appear|it'll be summarized} in @RPTY{, along with a reference number if you have one|}. {It would also help to know|Please also let me know|I'd also like to hear} who {is handling|will answer} {my requests|the requests above} and {roughly when|when} I can expect {a response|an answer}. @TIMELY" +
      "}",
    // Every email says this, since some departments route concerns to
    // internal affairs or an officer complaint inbox.
    NOT_OFFICER: "{{{This|My concern|What I'm raising} is|{This email|My email} is} about {the equipment|this equipment|the department's equipment|military equipment} {and how it's {governed|used|overseen}|and the rules for it|}, not {a complaint about|a complaint against|the conduct of} {any officer|an individual officer|a particular officer|any one officer}.|{To be clear|Just to be clear|For clarity}, {this|my concern} {isn't|is not} a complaint {about|against} {any officer|an individual officer|a specific officer}{. It's about| but about} {the equipment|the equipment and how it's used|policy and equipment}.|{It concerns|This concerns|This is a concern about} {the equipment|the equipment and its rules|equipment and policy}, not {any officer's conduct|any individual officer|the conduct of any officer}.}",
    // Greeting when the department's name isn't filled in.
    GREETING_ANON: "{Hello,|Hi,|Good day,|To whom it may concern:|Dear department staff,|Hello there,}",
    // The closing as a list: intro, three items, then @TIMELY.
    CLOSE_LIST_INTRO: "{Please reply in writing to confirm:|Please reply in writing and confirm these three things.|Could you reply in writing to confirm the following?|In your written reply, please confirm:|Please confirm in writing:}",
    CLOSE_FIRST: "{That you received this and @LOGGED it as an AB 481 concern{, with a reference number if you use them| (and any reference number)|}.|That this was {received|received and @LOGGED} as an AB 481 concern{, plus a reference number if you assign one|}.}",
    CLOSE_SECOND: "{That it will be {summarized|included|counted} in @RPTY.|That @RPTY will {include|summarize} it.}",
    CLOSE_THIRD: "{Who will {respond to|follow up on|answer} {the requests above|my requests}, and {by when|when|roughly when}.|{Who is handling|Who will handle} {my requests|these requests}, and when I can expect {a response|an answer}.}",
    W_LIST_INTRO: "{My concerns:|What concerns me:|Here's what concerns me.|A few things worry me.|I have a few concerns.|What bothers me:}",
    SIGNOFF: "{Thank you,|Thanks,|Sincerely,|Regards,|Best,|Best regards,|Thank you for your time,|Respectfully,|Thanks very much,|With thanks,}",

    // ---- Worries (the sender's own views) ----
    W_INTRO: "{?{I have a few concerns.|Here's what concerns me.|Let me start with my concerns.|First, my concerns.|A few things worry me.|Here's what bothers me.} }",
    W_SUFFIX_ONE:
      "{Please include this concern in @RPT and {tell me|let me know} how @DEPT will {address|respond to} it.|I'd like this {included|summarized} in @RPT, along with how @DEPT plans to respond.|Please {summarize|record} this in @RPT and let me know what @DEPT will do about it.|I'd ask that this {appear|be summarized} in @RPT, with {the department's|a} response.|{Please|Kindly} {note|log} this for @RPT and {tell me|let me know} how it will be {handled|addressed}.}",
    W_SUFFIX_MANY:
      "{Please include these concerns in @RPT and {tell me|let me know} how @DEPT will {address|respond to} them.|I'd like these {included|summarized} in @RPT, along with how @DEPT plans to respond.|Please {summarize|record} my concerns in @RPT and let me know what @DEPT will do about them.|I'd ask that these {appear|be summarized} in @RPT, with {the department's|a} response.|{Please|Kindly} {note|log} these for @RPT and {tell me|let me know} how they'll be {handled|addressed}.}",
  };

  // Subject lines. One is picked per email from the pools that apply: the
  // place and agency pools are used only once those fields are filled in.
  // No residency claims ("resident"): the sender adds that if they want.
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
    "Questions and concerns about drones", "Drone program concerns", "Concern about the drone program",
    "Requests for the next military equipment report", "AB 481 report requests", "What I'd like in the AB 481 report",
    "Please count this concern (AB 481)", "drone concerns", "AB481 - drones", "Re: AB 481", "Question and concern about drones",
    "Police drones", "Military equipment", "Drones", "Concern about drones and privacy", "Privacy concern: police drones",
    "Drone privacy concern", "Cost of the drone program", "Who approves the drone program?", "Drone oversight",
    "AB 481 oversight concern", "$YEAR AB 481 concern", "AB 481 concern ($YEAR)", "Concern for the AB 481 report covering $YEAR",
    "Military equipment concern, $YEAR", "Concern to include in the report covering $YEAR", "Before year end: AB 481 concern",
    "Year-end AB 481 concern",
  ];
  const SUBJECTS_PLACE = [
    "$PLACE drone program", "$PLACE's drone program", "Concern about $PLACE's drone program", "$PLACE police drones",
    "Police drones in $PLACE", "Drones in $PLACE", "Drone use in $PLACE", "$PLACE drones - AB 481 concern", "AB 481 concern ($PLACE)",
    "AB 481 concern - $PLACE", "$PLACE: AB 481 concern", "$PLACE military equipment concern", "Military equipment in $PLACE",
    "Concern about drones in $PLACE", "$PLACE AB 481 report", "For $PLACE's military equipment report covering $YEAR",
    "$PLACE military equipment report - concern", "Police drone use in $PLACE", "$PLACE's use of drones", "How $PLACE uses drones",
    "$PLACE drone flights", "Drone flights over $PLACE", "$PLACE surveillance drones", "Concerns about surveillance drones in $PLACE",
    "AB 481 in $PLACE", "$PLACE and AB 481", "Drones over $PLACE", "Concern: $PLACE drones and privacy",
  ];
  const SUBJECTS_AGENCY = [
    "$AGENCY drones", "$AGENCY drone program", "$AGENCY's drone program", "$AGENCY military equipment",
    "$AGENCY's military equipment", "Concern about $AGENCY's drones", "Concern about $AGENCY drones", "AB 481 concern: $AGENCY",
    "AB 481 concern re: $AGENCY", "$AGENCY - AB 481 concern", "$AGENCY AB 481 report", "For $AGENCY's AB 481 report covering $YEAR",
    "$AGENCY military equipment report", "Concern for $AGENCY's annual report", "$AGENCY drone use", "$AGENCY's use of drones",
    "Drones used by $AGENCY",
  ];

  const WORRIES = [
    {
      label: "Drones can see into backyards and windows, and I don't want homes filmed.",
      text:
        "{Drones can see into backyards and windows|A drone overhead can see into yards and upstairs windows|Drone cameras can look into places a patrol car can't, like backyards and windows|From the air, a camera can see over fences and into windows|A drone can look down into yards that are private from the street|Police drones can see a lot more than an officer on the ground}" +
        "{, and |. }" +
        "{I don't want {my home|my neighbors' homes|homes in my neighborhood|people's homes|our backyards} {filmed|recorded|watched} {that way|from the air|from above|}|I'm not comfortable with {my home|homes in my neighborhood|people's yards} being {filmed|recorded} {that way|from above|}|I think that's {an invasion of privacy|too intrusive|a real privacy problem}{ for people who live here|}|I worry about what that means for {privacy|people's privacy} {in my neighborhood|at home|}}.",
    },
    {
      label: "Drones shouldn't be sent to routine calls, only real emergencies.",
      text:
        "{{I don't think|I don't believe} drones should be {sent to|used for|dispatched to} {routine|everyday|ordinary|low-level} calls{. They should be|, and should be} {kept|saved|reserved} for {real|serious|genuine} emergencies.|Drones should be {saved|kept|reserved} for {serious|real|genuine} emergencies, not {sent out on|used for} {everyday|routine|ordinary} calls.|I'm concerned about drones being {used for|sent to} {ordinary|routine|minor} calls {instead of being kept for emergencies|when an officer could just go|rather than real emergencies}.|{Sending|Flying} a drone to {routine|minor|everyday} calls {seems like overkill to me|goes too far|isn't what I'd want}.}",
    },
    {
      label: "I want to know how long drone video is kept, who sees it, and if it's shared.",
      text:
        "{I want to know|I'd like to know|It isn't clear to me|I'd like to understand} how long {drone video|drone footage|footage from the drones|recorded drone video} is {kept|stored|retained}" +
        "{, who {can watch|has access to|can see} it, and whether it's shared with {other agencies|outside agencies|anyone outside the department}.|. I'd also like to know who {can watch|has access to} it and whether {it's|it gets} shared {outside the department|with other agencies}.|, and {who else|which other agencies} {can get|might get|have access to} it.}",
    },
    {
      label: "I don't want drones flying over protests or public gatherings.",
      text:
        "{I don't want drones {flying|hovering} over {protests|demonstrations} or other public gatherings.|People shouldn't have to worry about being filmed from the air at a {protest|rally|public event}.|I'm worried about drones being used to {watch|monitor|record} {protests|demonstrations} and other gatherings.|Drones over a {protest|demonstration} would make people think twice about showing up, and that worries me.|{Filming|Recording} {protests|rallies} from above {could|would} {discourage|chill} people from {speaking out|taking part}.}",
    },
    {
      label: "The drone program keeps growing without the public getting a real say.",
      text:
        "{The drone program seems to {keep growing|expand} without the public getting a real say.|It feels like the drone program {expands|grows} without residents being asked.|Decisions about drones seem to happen without much public input{, and I'd like that to change|}.|I'd like residents to have more say before police drone use {grows|expands} {any further|}.|{The public|Residents} should {have a real voice in|get a say on} how far {the drone program|police drone use} goes.}",
    },
    {
      label: "I'm worried about what the drone program costs, including officer time.",
      text:
        "{I'm worried about|I'd like to know|I'm concerned about|I have questions about} {what the drone program costs|the cost of the drone program|whether the drone program is worth what it costs|what the drone program really costs the city}, {including|counting} {officer time|the officers who run it|staff time|the hours officers put into it}.",
    },
    {
      label: "I'm uneasy about police drones in my community.",
      text:
        "{I'm uneasy about|I have serious reservations about|I'm not comfortable with|I'm opposed to|I have real doubts about} {police drones|the police using drones|drone surveillance by the police} {in my community|in $PLACE|where I live|here}.",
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
        "{As part of that review|When it does|At the same time}, it {has to|must} decide {for each type of equipment whether it|type by type whether the equipment|whether each type of equipment} {still meets the standards for approval|still meets the law's approval standards|still qualifies for approval}{, and either drop it or change the policy if it doesn't|, and {drop|disapprove} any type that doesn't{ or fix the policy|}|}<7071(e)(2)>. " +
        "{Please bring @RPT to the $BODY|I'd like @RPT brought to the $BODY|I'm asking that @RPT go to the $BODY|@Rpt should go before the $BODY} as {its own agenda item|a separate agenda item|a stand-alone item|a regular agenda item} {with that vote|for that vote|so it can vote on renewal}{, rather than just being received and filed|}. " +
        "{?{Please also list|I'd also like a list of|It would help to see} the dates of {every renewal vote|each renewal vote|past renewal votes} since the ordinance was adopted.}",
    },
    {
      id: "drones",
      title: "Report how drones are used",
      labels: ["Drone use", "How drones are used", "Drone flights"],
      what: "Asks for flight counts by purpose, and whether drones are sent to calls.",
      text:
        "{?{I want to understand how drones are actually used here.|I'd like a clearer picture of how drones are used locally.|Drones are the part of this I care most about.|I'd like real numbers on drone use.|Drone use is what I most want to understand.} }" +
        "{Drones are military equipment under @LAW|@Law {treats|counts|classifies} drones as military equipment|Drones {count as|are classified as} military equipment under @LAW}<7070(c)(1)>. " +
        "{The report|@Rpt|The annual report} {has to|must|is supposed to} {summarize|describe|give a summary of} {how each type {was|is} used and {why|for what purpose}|what each type was used for and why|how and why each type was used}<7072(a)(1)>. " +
        "{Please {include|give|report}|I'd like {to see|the report to include}|The report should {include|give}} {the number of drone flights last year|a count of last year's drone flights|last year's drone flight totals}, {broken down|sorted|listed} by purpose and by model. " +
        "{Please also say|It should also say|I'd also like to know} whether @DEPT {sends drones to calls as a first responder|uses drones as first responders to calls|dispatches drones to 911 calls}{ or launches them from docks| or flies them from automated docks|}{, and when the $BODY approved {that|those uses|that kind of use}|, and when {that use was|those uses were} approved by the $BODY|, and point to the $BODY's approval for {it|that use}}<7071(a)(1)(E)>.",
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
        "{?{It should be easy for residents to raise concerns like this one.|Residents need a clear way to raise concerns like this.|There should be an obvious place to send concerns like mine.|People shouldn't have to guess where to send this.} }" +
        "{The use policy|@Dept's use policy|Your use policy} {is supposed to|has to|must} {explain|say|spell out} how {the public|residents|members of the public} can {register|submit|file|send} {complaints, concerns or questions|complaints or concerns|concerns} about {each type of equipment|this equipment|each piece of equipment|any of this equipment}, and how @DEPT {makes sure|ensures|will make sure} each one gets a {timely|prompt} {answer|response}<7070(d)(7)>. " +
        "{Please|I'd ask you to|I'm asking you to} {describe|explain|lay out} that process in @RPT, {post it on your website|put it on your website|publish it online}, and {handle this email under it|use it for this email|treat this email as filed under it}.",
    },
    {
      id: "posting",
      title: "Post the report and hold the public meeting",
      labels: ["Posting and public meeting", "Report and community meeting", "Public access"],
      what: "Asks for the report online and a community meeting within 30 days.",
      text:
        "{?{People can't weigh in on a report they can't find.|I'd like to be able to find and read the report.|I'd like to attend the community meeting on the report.|I want to be able to read the report and ask about it.} }" +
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
        "{?{Equipment from neighboring agencies can be used here too.|Other agencies' drones and equipment can be used here too.|This applies to other agencies' equipment as well.|The rules cover borrowed and shared equipment too.} }" +
        "{Working with another agency to use military equipment inside $PLACE|Teaming up with another agency to deploy military equipment inside $PLACE|Joint use of military equipment with another agency inside $PLACE} {needs|requires} the $BODY's approval<7071(a)(1)(D)>. " +
        "{Please list|The report should list|I'd like the report to list} each time {that happened last year|another agency's drones or other military equipment were used here alongside the department|that happened} and {where|when} the $BODY approved it.",
    },
    {
      id: "audits",
      title: "Audits and policy violations",
      labels: ["Audits", "Audits and violations", "Oversight"],
      what: "Asks whether anyone checked that the equipment was used by the rules.",
      text:
        "{?{A report that says there were no violations only means something if someone looked.|I'd like to know who checks that this equipment is used by the rules.|Rules only matter if someone checks them.|I'd like to know whether anyone checks how this equipment is used.} }" +
        "{The annual report|@Rpt|The report} {must|has to} include {the results of any internal audits|any internal audit results}, {any information about|anything known about} violations of the use policy, and {what was done about them|the response to them|any action taken}<7072(a)(3)>. " +
        "{Please say|I'd like the report to say|Please report} whether {anyone audited|anyone checked|there was an audit of} the use of each type of equipment last year and what {was found|turned up|came of it}{. If no audit was done, {the report should say that|please say so plainly|that should be stated}.|, or that no audit was done.}" +
        "{? {Before it renews approval|When it votes on renewal}, the $BODY is supposed to {confirm|find} that past use followed the policy<7071(d)(1)(D),7071(e)(2)>, and that {finding|conclusion} should {rest on|be based on|come from} an actual review.}",
    },
    {
      id: "exigent",
      title: "No emergency loophole",
      labels: ["Emergency use", "Emergency exceptions", "No emergency loophole"],
      what: "Asks whether the policy lets the department skip approval in emergencies.",
      text:
        "{?{Some use policies let a department skip approval \"in exigent circumstances.\"|Some policies have an emergency exception written in.|I'm concerned about emergency exceptions in use policies.} }" +
        "{@Law has no emergency exception to the $BODY's approval|@Law requires the $BODY's approval first and makes no exception for emergencies|There's no emergency exception in @LAW to the $BODY's approval}<7071(a)(1)>. " +
        "If {the|your} use policy {lets @DEPT|allows @DEPT to} {use or borrow|use, borrow or acquire} military equipment without approval in an emergency, {please say so in @RPT|I'd like @RPT to say so} and {list each time that happened last year|list every such use last year}. " +
        "{Please ask the $BODY to {remove that language|take that language out}|I'd like the $BODY to remove that language}.",
    },
    {
      id: "openended",
      title: "A closed list of uses",
      labels: ["Allowed uses", "Open-ended uses", "A closed list of uses"],
      what: "Asks that the list of allowed uses be closed, with no \"including but not limited to.\"",
      text:
        "{?{A use policy should say what the equipment can be used for, and stop there.|The list of allowed uses should actually limit something.|An open-ended list of uses isn't much of a limit.} }" +
        "{The use policy|Your use policy} {has to|must} {state|spell out|list} the purposes and authorized uses for each type{ of equipment|}<7070(d)(2)>, and {any other use|any use outside that list|using it any other way} {needs|requires} the $BODY's approval first<7071(a)(1)(E)>. " +
        "{A list that says \"including but not limited to\"|Wording like \"including but not limited to\" or \"any lawful purpose\"|An open-ended list (\"including but not limited to\")} {puts no limit on use at all|defeats that|doesn't limit anything}. " +
        "{Please list|I'd like @RPT to list} every purpose each type was {used for|actually used for} last year. " +
        "{Please also ask the $BODY to make sure the list of allowed uses is closed, with no open-ended wording.|I'd also like the $BODY to confirm that the list of allowed uses is closed and doesn't include open-ended wording.|If any part of the list is open-ended, please ask the $BODY to replace it with a closed list.|Please also confirm that the list of allowed uses is closed, and if any of it is open-ended, ask the $BODY to close it.}",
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
      .replace(/<([^>]+)>/g, (_, list) => renderCite(list.split(","), ctx.citeStyle))
      .replace(/\$(AGENCY|BODY|PLACE|DATE|YEAR)/g, (_, k) => ctx.fields[k])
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
  function resolveFields(f) {
    const t = (v) => (v || "").trim();
    const agency = t(f.AGENCY);
    return {
      AGENCY: agency || "the department",
      BODY: t(f.BODY) || guessBody(agency),
      PLACE: t(f.PLACE) || "the department's jurisdiction",
      DATE: t(f.DATE), YEAR: t(f.YEAR),
      NAME: t(f.NAME), CONTACT: t(f.CONTACT),
      known: { AGENCY: !!agency, PLACE: !!t(f.PLACE) },
    };
  }

  // Who approves the policy, when the sender left it blank.
  function guessBody(agency) {
    if (/sheriff/i.test(agency)) return "Board of Supervisors";
    if (/\b(city|town)\b|police department|\bpd\b/i.test(agency) && !/transit|bart|universit|college|campus|district|park|port|airport|school/i.test(agency)) return "city council";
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
    const askFirst = frame() < 0.2;
    const g = (src, key) => gen(src, seed, key, ctx);
    // A block is a paragraph, or an intro line that a list follows directly.
    const blocks = [];

    // Worries: shuffled order, own words first.
    const order = shuffleBy(picked.worries.slice(), rngFor(seed, "worry-order"));
    const sentences = order.map((i) => g(WORRIES[i].text, "w" + i));
    if (picked.own) sentences.unshift(picked.own);
    const worryBlocks = [];
    if (sentences.length) {
      const suffix = g(sentences.length > 1 || (picked.own && picked.own.length > 140) ? "@W_SUFFIX_MANY" : "@W_SUFFIX_ONE", "ws");
      if (layout.worryList && sentences.length > 1) {
        worryBlocks.push(introAndList(g("@W_LIST_INTRO", "wli"), renderList(sentences, layout.worryMarker, { indent: "", spaced: false })));
        worryBlocks.push(suffix);
      } else {
        worryBlocks.push((g("@W_INTRO", "wi") + " " + sentences.join(" ") + " " + suffix).replace(/ {2,}/g, " ").trim());
      }
    }

    const askIds = shuffleBy(picked.asks.slice(), rngFor(seed, "ask-order"));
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
        if (worryBlocks.length && !askFirst && frame() < 0.5) blocks.push(g("@ASK_INTRO", "ai"));
        blocks.push(...askParas);
      }
    }
    if (askFirst) blocks.push(...worryBlocks);

    const opening = g("@OPENING", "open") + " " + g("@NOT_OFFICER", "notoff");
    const why = g("@WHY_NOW", "why");
    const head = frame() < 0.35 ? [opening + " " + why] : [opening, why];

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
    const parts = [greeting, ...head, ...blocks, ...closing];
    if (sign.length) parts.push(sign.join("\n"));

    return {
      subject: pickSubject(subjectSeed || seed, ctx),
      body: parts.join("\n\n"),
      citeStyle: ctx.citeStyle,
      layout,
      unsigned: !fields.NAME,
      empty: !blocks.length,
      preview: (id) => g(ASKS.find((a) => a.id === id).text, "a-" + id),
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

  function pickSubject(seed, ctx) {
    const pool = SUBJECTS_GENERIC
      .concat(ctx.fields.known.PLACE ? SUBJECTS_PLACE : [])
      .concat(ctx.fields.known.AGENCY ? SUBJECTS_AGENCY : []);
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

  root.AB481Text = { RULES, WORRIES, ASKS, compose, toHtml, expand, rngFor, shuffleBy };
})(typeof window !== "undefined" ? window : globalThis);
