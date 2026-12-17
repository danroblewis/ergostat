# Ergostat: settled terms

Working notes: what has been decided so far. Not the spec and not the invariants file yet.

**Ergostat**: a device that keeps work going at a steady rate. From the Greek *ergon* (work) and
*-stat* (held in place), like thermostat and homeostat. Ergostat is a general tool for drawing a
control-system boundary around whatever someone wants to keep working: repositories, services, a
team's work, an operating system.

## Invariant 13: it looks like a textbook (owner, 2026-11-29)

Every page and diagram looks as a professional system dynamics, control or process engineer would see it in a
textbook: the rules of `docs/DESIGN.md` §8.1 (flat, greyscale, hue only for off and warnings, the accent for
interaction only, chart lines in ink, no chips, pills, badges, cards or shadows). It was written only in DESIGN.md
and never reached CLAUDE.md, so later work brought colour back; the owner made it an invariant.
- **The one part where a stuck loop stops may be red, with its word** (2026-11-30, the owner's decision on Story 3:
  "all as recommended, please do all of those"). The Blocks diagram's `mark: {stops: off}` draws only that part's word
  for what stopped in red ("stops here: failed"; failed, never ran, capped), a quiet step's in amber ("waiting for
  you", "nothing produced"); the same rule says a loop's part's cell in red (a table column's `off:`). Everything else
  on the drawing stays ink.
- **A rung in a diagram is greyscale** (2026-11-29, the owner: "if they were pillboxes then they are still okay as
  pillboxes if they are grayscale"). Checked: every diagram says a rung in grey words (`--muted`, `--ink` in both
  themes); the unused `.badge` rules, a letter in the paper's colour on a filled badge, are gone.

- **Page composition: figures on a textbook page** (2026-12-06, the owner after the LaTeX book prototype: "less
  borders, less margins, less padding, no headers, treat the content of the 'panels' like they should be self-evident
  ... I don't want to abandon the terminology"; his words in full in `docs/DESIGN.md` §8.1). No heading row over a
  page; no title, rule or box around a panel, only a rhythm of space (`--rhythm`); under a figure one grey caption line
  written from its data (its takeaway, `ergostat/layout/takeaways.py` `says`), none when there is nothing to say; a
  diagram drawn still and fitted, opened large in a dialog to pan and zoom. The word stays *panel*.

## Invariant 15: a query is a slice until `as` (owner, 2026-12-16)

The owner found that most queries they wrote broke, and nothing said what to try next. Only a handful worked reliably.
The causes are design, not bugs: many steps convert the slice into their own table, renderings accept only some
shapes, and the step names are a hand-written list rather than the model's kinds. The owner's rules, made an invariant:
every step returns a slice; every slice renders in every `as` (thin or empty is an answer, a refusal never is); every
name a rendering shows is a step; a rendering's options are choices on the page. The owner's check: try each query in
several renderings, and use the names a diagram shows as the next step. Proposal: docs/proposals/query-totality.md.

**A new language and engine (owner, later on 2026-12-16).** An audit (33 findings) showed that the old engine answers
something other than what is asked: caps that cut and then compute from the cut, sampling, radii, mixed time windows,
heuristics, ad hoc graph operations. The retrofit redesign (query-language-v2.md) kept a "within two relations"
radius, which the owner rejected as lazy graph querying. Decided: a new language and engine from a clean sheet
(docs/proposals/query-language-fresh.md), taking nothing from the old semantics or algorithms, held to the principles
added to invariant 15 in CLAUDE.md:
- narrowing keeps what passes;
- contents come with a thing, relations only by `follow`;
- exact by default;
- one time window;
- formal semantics with an executable reference;
- the slice picture is the main output;
- a generated vocabulary;
- reflective.

The owner: "It's all about the slice... viewing the slice somehow in its entirety. By the time we get to the last
step, we probably don't even need to do an `| as table`." The language comes first; a better slice renderer follows.

## Invariant 14: solved, not composed (owner, 2026-12-06)

Where ergostat uses a solver (today the page solver: which panels a page shows, their forms, sizes, places and the
filter links between them), we give it the right information and never aim it at a particular result: facts about each
candidate, hard constraints, and objectives with weights; the solving method is abstracted and replaceable. A wrong
outcome is fixed in what the solver was given, or in the model the facts come from, never by a special case or a
hand-built page. The owner: "When building with a constraint system, you don't focus on getting the end result, you
focus on giving the solver the right kind of information to solve with... Like how we stopped writing arbitrary React
components in favor of our Design Bible components, we need to shift away from trying to get to a particular end
result and into providing the right kind of data to a constraint solver to get a sensible outcome."
- **The page is only as good as the model** (2026-12-06, the owner): "When the layout doesn't make sense, it should be
  because the model needs to be better... Improvements in the model should correlate with improvements in the
  layout." The solver is never tuned to hide a model defect; a page that does not make sense is evidence for
  modelling (docs/proposals/model-shaped-pages.md).
- **The model's shape is information, not structure** (2026-12-06): the separable parts of each view and how they
  overlap (a graph of scopes, not a tree) are facts the solver knows; sections, grids or one grid emerge from the
  solve, never imposed.
- **Our work versus what we want** (2026-12-06, the owner): "Our work is to provide the right information (constraint
  variables, inputs) and the right rules (flexible general rules about good design and good experience), and we are
  only able to verify that the outcomes are something that look good to us." So work on the solver is judged in two
  places: its inputs and rules are reviewed for being right and general, and its outcomes are looked at (the owner is
  the judge of good); a bad outcome sends us back to an input or a rule, never to the outcome itself.
- **The rules are mostly fixed** (2026-12-06, the owner): "we need to make sure that the agents don't try to solve with
  overly explicit rules. it's tempting to pretend the rules of a solver are if/then statements and cram the expected
  behavior into the constraint model with a ton of overly specific rules catered to the situation they are working
  on. Similarly to how adding things to our Design Bible has a process with a proposal and a review before
  acceptance, our solver's rules should be considered mostly fixed (maybe re-usable). We don't want the constraint
  solver's rule set to become a huge brick of explicit behavior, it's meant to get the solver engine to work
  properly, the solver should do the work, not us. We specify what invariants and expectations we have, the solver
  uses algorithms to find suitable answers." The accepted rules are listed in `docs/SOLVER-RULES.md`; a new or changed
  one is a proposal (`docs/solver/proposals/`), reviewed by someone else, decided by the owner, and ships off by
  default until then. Facts are added freely; rules are not.
- **A lonely block is not structure** (2026-12-07, the owner, of /query?q=$system | blocks program, half its panels a
  control diagram of one block each: "a lonely block... the diagram means nothing to me"). As facts, not a rule: a
  drawing conveys structure only through the edges among what it draws (a self-loop counts); a part wired to nothing
  conveys only that it is there unwired, a takeaway of its own ("X is wired to nothing in the model", moderate
  importance), which is also evidence about the model (invariant 7: what the model does not explain). Built since: the
  language's word `unwired` (`where unwired`, `blocks unwired`; `wired` its complement: QUERYING.md), and one generated
  candidate listing them, one row each (complete.LISTED), whose rows say the same proposition, so a drawing of one
  block alone says nothing the list does not.
- **The first screen is filled with importance, not area** (2026-12-07, the owner, on the page model's "first screen
  filled" rule, which had pulled flat low-value panels in to cover space): "i would have settled for data density, but
  importance is better." The rule counts the importance of the takeaways the first screen conveys (z3page.py,
  docs/solver/THRESHOLDS.md `fill_first`, `fill_count`); white space is "no holes"'s and the packer's.
- **A takeaway is said once on a page** (2026-12-07, the owner, deciding the proposed "said once first"): "yes, never
  show the same takeaway twice, choose the best option considering other things in the model." The rule `said once`
  (z3page.py; SOLVER-RULES.md): at most one included panel conveys each proposition (takeaway key), anywhere on the
  page, which one chosen by the rest of the model; never given up.
- **Ergostat's upkeep is out of the page's reach: a default chosen while the owner was away, to overrule** (2026-12-07,
  the page review, deafc0496; not the owner's decision). A takeaway about ergostat's own upkeep of the model (content
  upkeep: the modelling goal, its loop) is given the distance of ergostat's own materializations (z3page.py UNREACHED), so
  no rule asks for it: "off shown first" no longer holds the whole `$system | as control` drawing, with the modelling
  box, on $system's first screen for the stuck modelling goal, and `drop internal | as control` is chosen. The open
  question is the owner's: whether a system's page includes ergostat's own upkeep at all (the default design's query,
  what `$system` holds). To revert: the one line in z3page.instance that sets the upkeep takeaways' distance.
- **A real constraint solver, not summed demerits** (2026-12-06, the owner, reading "Why this layout"): the page solver
  as built (a hand-written search scoring layouts by weighted demerits summed) "is a naive approach that avoids
  constraint solving and optimization... it evades the combinatorics that constraint solvers are designed for. We want
  the combinatorics." The risk of building our own: "a lot of code that effectively represents a handful of deductive
  paths that a solver might follow without the flexibility of an actual solver", which breaks this invariant; that code
  is to be removed and replaced by a real solver. How: "leave several variables empty and solve for them... The missing
  variables can contain the specifications for our panels." Explaining: "It should be difficult to explain why
  something was chosen with a constraint solver, it should be very easy to explain why something WASN'T chosen... it
  would be because the constraint system was unsatisfiable given the values." A solve may take 100 ms to 1 s; the
  tens-of-milliseconds target was never his.
- **Every page is solved** (2026-12-06, the owner): "i think we should just always use the solver, we dont need a
  config anymore, not just dashboards or whatever." Every page that shows panels is laid out by the page solver: no
  hand/solve switch (the `ergostat.layout` variable is gone), no `layout: solve` page key (read as nothing and said
  once). A page's rows, sizes and order in its YAML are preferences the solver weighs; only while a dashboard is being
  edited is the page drawn as its YAML writes it, so the preferences can be arranged.

## Work

- **Ergostat is about work, not tasks.** Work is change in the world over time. It can happen with
  no task, on its own, indefinitely after one action, or in answer to unpredictable maintenance
  events.
- Tasks, tickets and issues are **units of work** that users build for themselves, many kinds of
  them. Ergostat ships none and treats none specially.

## Roles

What the control diagram is made of:

- **Sensor**: measures. Never acts.
- **Controller**: decides, to hold something at a setpoint.
- **Valve**: acts on the world. Changes outside ergostat happen only through valves.

**Disturbance**: an input to the system that no valve controls. It is part of the model, either
measured by a sensor or estimated from its effects. Agents can be disturbances too.

**Residual**: what the model fails to explain, the gap between prediction and measurement. A
structured residual is how unmodelled disturbances (and missing dynamics) are found; once found,
a disturbance is added to the model.

## Numbers

- **Equation**: what a flow's rate or an auxiliary's value is, written in the model's own names.
  A stock needs none: it is the integral of its flows.
- **Parameter**: a number an equation names. Every number says where it comes from (its
  **provenance**): declared, estimated from the record, or not known yet.
- **Replay**: the model run over the record, each stock integrated from its flows and every input
  without an equation taken as measured. **Projection**: the same, forward from now, and since 2026-12-13
  only that: what the model says the future may be, never a fold of events (a **materialization**, below). **Fit**: how
  well the replay follows the readings (R², MAPE, Theil's U_M, U_S, U_C).
- **Proposal**: a change to the model the record supports, with its reason, the fit before and
  after, and its edit. The owner accepts or dismisses it; nothing estimated changes the model by
  itself (2026-11-16).
- **Auto-approving modelling changes** (2026-11-29, the owner's decision: "an option to just auto-approve modeling
  changes"). With the modelling template's `accept: auto` (or `accept: {structure: auto}`), a materialization or a chain
  modelling drafted from the record is written as soon as the judge passes it and, with the reviewer on, the
  reviewer passed it, even when it was passed on structure alone. A goal suggested on a chain is control: written
  so only under `accept: {control: auto}`, never by plain `accept: auto` (a setpoint is the owner's unless they say
  otherwise). Removals and rewirings of what the model already chains always wait for the owner. Each such write is
  recorded as by policy (`applied.policy`: "by policy (accept: KIND: auto)"), never as the owner's.
- **Accept everything** (2026-11-29, the owner's decision: "isnt there a way i can tell it to just auto-approve
  everything?"). `accept: all` writes every change the judge (and, when on, the reviewer) passes, of every kind:
  goals, renames, redesigns, removals and rewires too, nothing held as the owner's alone. Each is recorded as "by
  policy (accept: all)". The judge's verdict and the reviewer still decide; the requests modelling cannot decide
  still come to the owner (they are questions, not changes).
- **`accept: all` answers the Inbox too** (2026-11-30, the owner's decision: "Does this mean it will automatically
  accept model changes and I won't have to approve anything? Does it mean I don't have to click any try again
  buttons or whatever? I don't want to do those things. I always do the same thing: I just pick the easiest option
  that would make it change things. I don't want to approve anything, man."). Under `accept: all` every decision
  ergostat asks the owner about its own model and pages is answered by policy with the option that makes the change
  (`inbox/policy.py`, after each judge pass): a change the judge left waiting, a loop's process or gain, a ladder
  move or return, a page promotion, a held request handed back to modelling ("Try again"; a group of events' judged
  draft accepted). Each is recorded as by policy (accept: all) in the Inbox's answered history, tried at most three
  times and then said as a fault, and never hands work to modelling's AI past `ai-daily`. This supersedes the line
  above that the requests come to the owner: only those that need what the owner alone knows still do, and say so.
  Never answered by policy (invariants 2 and 6): what acts on the world outside ergostat (a held action, an advised
  command, a step test, an action held for a ladder role's incumbent) and a person's report; the
  Inbox says "accept: all does not answer actions on the world; `actions: {CLASS: allow}` or `ergostat bypass`
  does." `check` says what auto and all leave for the owner. And `pages: true` (or `on`) means `ask`, a wrong word is
  an error (it silently meant off); `redesign: false` and `review: false` mean off (they silently meant auto).
- **`ergostat ai resume`** (2026-12-01, the owner, who had to be told to delete `ai_hold.json` to switch sign-in
  tokens). The usage-limit hold is lifted now by the owner (`ergostat ai resume`, or the Inbox's *Resume the AI now*:
  an entry of its own while the hold stands, never answered by `accept: all`), recorded as `ergostat.ai.resumed` by
  them; the next AI call tests it and holds it again if the limit is met. It also lifts when the engine starts under
  another sign-in than the one that met the limit: the hold keeps a short hash of the credential (the token variables,
  else the Claude CLI's login ids), never the credential (SPEC §9.1).
- **An AI block that keeps failing is held** (2026-12-01, the owner, after the page drafter was started about once a
  second, each run drafting with the AI and exiting 1, until `ai-daily` ran out). Every block's back-off between failed
  runs the engine starts grows, 5 s doubled to 15 min, never a fixed second; an AI-spending block (`type: ai`, an AI
  agent's, or one whose failed runs spent AI) is held after 3 errors in a row (failed, or all its output refused), an
  engine fault saying which block, how many runs, what they cost and the last error. It lifts when its definition or
  prompt changes, when the owner resumes it (`ergostat block NAME --resume`), or under `accept: all` by policy after a
  cool-down (15 min doubled each time, at most 4 a day, each a one-run trial), as a breaker is reset; not by a reload or
  a restart that leaves the block as it was, and not by a cool-down alone without `accept: all` (SPEC §9.1, *Failed
  runs in a row*).
- **`accept: all` resets tripped breakers** (2026-12-01, the owner: "accept: all should reset tripped breakers, yes, if
  that makes sense"; no "try again" clicking, retries automatic and bounded). A block's tripped breaker is reset by
  policy after a cool-down, its own trip window (a minute) doubled for each policy reset before it (1, 2, 4, 8, 16, 32
  minutes), at most 6 times in 24 hours; past that it is held for the owner and says so, and the owner's own reset
  starts the count afresh. Each reset is a `trigger.reset` by policy (`data.policy`, `reset` of `most`, `cooldown`),
  in the Inbox's answered history; while it cools the entry says when it will be reset. Never the breaker of a block
  whose runs ask for actions on the world (`actions:`): that stays the owner's. This supersedes "a block's breaker"
  in the line above.
- **`pages: auto`, the page designer unasked** (2026-12-01, the owner: "We have `accept: all` and `pages: ask`. Why is
  it ask? Can I do `pages: all`?"). `pages:` is `off | ask | auto` (`true` and `on` mean ask, `all` means auto). Under
  auto the block `page-designer` (a program, every 10 minutes; query/pagedesigner.py) also drafts unasked, each down
  the ladder as an asked one and recorded as a question asked by the page designer (`asked_by: page-designer`), never
  the owner's, so nothing that reads the owner's questions (the promoter, the understanding sensors when they exist)
  mistakes it for their need: **a page where there is none** (a materialization's list and item pages, an Inbox entry kind's
  page, a goal's page; once each); **investigations** (each new Inbox entry, and each goal stuck, at most once a day,
  investigated at once, its panels drawn when the owner opens it, saved only by their Save); **questions asked again**
  (the owner's `ergostat.question` items asked alike at one place twice with none kept, and a query an agent ran in
  two recorded sessions, read from the item views, never the record: a new page there). The promoter's moves stay
  proposals. **Saving**: under `accept: all` a drafted page is written at the level that fits (every item of its
  materialization, every entry of its kind, a new page for a question), recorded by policy (accept: all) and taken back by
  the page's Revert; otherwise it waits as a proposal in the Inbox; a page already saved there is never replaced
  unasked (proposed, or under all saved beside it as a new page naming it). **Spend**: at most `pages-daily` (10)
  drafts a day, and only while more than a fifth of `ai-daily` is left once a call's reservation is taken (as the
  ladder's shadows); when tight, skipped and counted (`ergostat.page-designer.skipped`), never queued. `check`'s line
  says the `pages:` the model has and what ask and auto do.
- **The sensors of understanding, recorded and shown only** (2026-12-01, the owner said yes to building the sensors of
  docs/research/user-understanding-metrics.md; "never time on page"; nothing acts on them yet). Off unless the model
  turns it on (invariant 12): modelling's `record-use: true` (aws-sim's example has it). The page then records each page
  shown and each query run on the Query page (and each `!!make` line) as events (`ergostat.page.viewed`,
  `ergostat.query.ran`), folded into the built-in materializations `ergostat.visit` (a visit's pages, Smith's lostness, its
  rephrase chains) and `ergostat.ask` (one question by its signature, however written: new, repeated, findability,
  answered by a dashboard saved or a goal made with it, still-asked); a query an agent ran in a followed session is an
  ask too. Three auxiliaries of modelling read them, each exogenous (the owner's own asking), no goal on any: S1
  `asked-again`, S2 `unresolved-chains` (a week's chains that ended on an error or a `!!make`), S3 `asked-of-agents`.
  Shown where the page designer's other readings are (the modelling system's Overview, its diagrams); `check` says
  whether it records. understanding.py, lib/use.ts. The one-tap question (section 8) and S4 to S8 are later.
- **`ai-daily` is modelling's one AI cap** (2026-11-29, the owner's decision: "it makes sense if i want to limit some
  of the budgets. we already have ai-daily, i thought ai-daily would be what you are suggesting daily is"). Every AI
  call of the modelling template (the modeller, the drafter, the reviewer, the redesigner and its architecture
  review) counts against `ai-daily`, and none starts past it; a quarter of it is kept for the reviewer. Its default
  is $10 a day (it was $1). It is a safety ceiling, not an allowance: modelling's AI runs only when there is work for
  it, never because money is left. `redesign.daily` (now unset by default, was $2) and `draft-budget` (one drafter
  session's most) stay as optional limits within it. The minimal automated configuration is `ai: true` plus
  `ai-daily: N` (and `accept: all` if wanted).
- **`model` is modelling's one AI model** (2026-11-29, the owner's decision: they set `model: sonnet` and the drafter
  still ran haiku). The modelling template's `model:` is the model for all of its AI: the improver, the AI tier, the
  drafter, the reviewer, the redesigner and its architecture review. `ai-model`, `review.model`, `redesign.model` and
  `redesign.review` stay as optional overrides that win for their part when set. Unset, the parts run haiku and the
  architecture review sonnet, as before. One knob for each thing (money: `ai-daily`; model: `model`), with
  per-part overrides only for an owner who wants them.
- **Four model-language forms, approved** (2026-12-06, the owner, of the modelling insight hunt's additions:
  "Model-language additions, yes sure"; docs/proposals/inferred-dynamics-forms.md §2 and §4, the hunt's §5 step 6).
  (1) **A gauge quantity as a sensor**: `events: {source, type}` reads a field of raw events no materialization takes,
  `value: PATH` on a stock (a gauge's newest reading), `sum: PATH` or a count per hour on a flow (SPEC §6, *A field of
  raw events*). (2) **Two loops on one controller**: each loop a block and a goal of its own, one agent filling them
  (invariant 3). (3) **A cascade's outer loop drafted and written**: judged on the setpoint it hands on, held out, as
  an inner loop is on its valves; before, always the owner's to write. (4) **No setpoint gate**: a loop whose records
  say no setpoint is written at the median level it kept, `assumed:` on its goal, and asked in the Inbox (keep it, or
  say the level; SPEC §8, *An assumed setpoint*). Measured on the bench's 31 true loops (7 dyngen cases x 3 seeds and
  the farm, oracle materializations, 6 passes): written 13 to 22, false loops 3 to 3.
- **One modelling3, from the insight hunt's build order** (2026-12-06, steps 1 to 7 of the hunt's report §5, with round
  13A, on main as one pipeline): materializations extracted from identifier values (not searched); controllers scored as
  "when does it act" plus "how much" on uncensored decisions; per-object loop shapes (a convergence, a scaler law, a
  reaction) drafted in the same pass and judged by being found again on the record held out; every loop a claim with
  a closure test and a timing null; AI labelling of the programs' candidates, off unless the use turns it on. Measured
  by the instrument's per-part grades (precision beside recall, three seeds and more, decoy streams, held-out records
  never tuned on). Not decided: how an inferred materialization may declare its end states (a declared `finished:` fails
  check's `wait-unexplained`), and the per-object forms in docs/proposals/per-object-loops.md.

## Goals

- **A goal's state is one of four words** (2026-11-28, the owner's decision): **met** (within its setpoint),
  **correcting** (it missed, and its loop is acting: what acts for it ran or is running, and nothing along the loop
  stops), **stuck** (it missed, and its loop cannot act: nothing acts for it, it cannot close, or a step stops: never
  ran, failed, capped, produced nothing, its changes sent back or waiting for you; always with why), **unmeasured**
  (no reading yet, or one too old to trust: grey, never a problem). Never "off" or "holding" to the owner: "off" read
  as "this feature is off". Only a stuck goal needs the owner (the header's count). The loop's own events keep
  their names (`loop.off`, `loop.holding`: the record's); a crossing reads *missed* and *met*.
- **What a goal keeps** is said `keeps X ≤ 20`, `keeps X at 0` for a count (a part that cannot go below 0), never
  `holds: X`; its charts shade where it should be.
- **A stock is materialization-backed or measured from outside.** Materialization-backed: its sensor counts a materialization's
  items, the materialization its unit (a SQL query over the item views). Measured from outside: a program, PromQL, a
  builtin measure or a person reads it, unmodelled. Both are stocks; neither is an auxiliary.
- **A goal is made from a query** (2026-11-30, the owner's decision on the Query page: "Make a goal from this"; an
  alert or a monitor, in ergostat's words, is a goal: a setpoint on what a sensor reads). The owner gives the
  direction, level and unit; the page shows the YAML it adds and Save writes it as the owner's own declared goal
  (accepted at once, never `inferred:`), refused when `check` fails. A model query of one part's series makes the
  goal on that part; PromQL of one series a `query:` goal; SQL answering one number a `query:` goal with
  `source: sql` (a sensor may now read this project's item views: one row's number, or one series' latest, `:since`
  an hour back, every minute). Several series are refused, saying to choose one or reduce them; an events query is
  refused, saying to count it in SQL over the `events` view.

## Agents

- An **agent** fills one or more roles. It is the ordinary meaning of the word: whatever acts on
  someone's behalf, not only an AI.
- Every agent is shown with its **rung** on the ladder:

  | Rung | Agent |
  |---|---|
  | 0 | person |
  | 1 | AI agent (universal) |
  | 2 | narrow AI agent |
  | 3 | decision (e.g. Jev, a short model call with fixed answers) |
  | 4 | program |
  | 5 | rule |
  | 6 | gone: the role is **retired**, the work designed out |

- **A rule is named by its mechanism** (2026-12-04, the owner, on `type: program` with `emit:` and no `run:`: "it
  tripped me up with the `type: program`, because there's no `run` and I can't tell what the program is"). The
  built-ins (`expr`, `onoff`, `compare`, `select`, `lookup`, ...) are *signal rules*, a signal in and a signal out; a
  block that only says an event is `type: emit`, an *event rule*, an event (or a taken item, or a goal's miss) in and
  one event out. Its rung is always rule, whatever agent it names. The old form is still read, with a note, and
  migrated. Other types whose names mislead: docs/proposals/block-type-names.md.
- **Filling a role** (who does it) is different from **adding a role** (designing the factory). A
  role stays the same while the agent filling it changes.
- **The refactor path**: start with the universal agent, the AI agent, filling every role, then
  decompose and move each role down the ladder. A good factory removes the need for the work where
  it can. Rung 6 is the goal, not a failure. There is a deprecation path as well as a refactor path.
- People are agents: they fill several roles and are sometimes disturbances.
- **Shadowing is sampled, and spends only what is left** (2026-11-30, the owner: "the shadowing seems pretty safe, as
  long as we have AI budget available it's probably always worth doing the shadow, or do shadowing in a sampling way,
  choose a few instances to do randomly. Good idea."). A role moving down the ladder (`moving:`, docs/bible/proposals/
  ladder-moves.md) shadows a share of its incumbent's decisions (`sample:`), chosen at random, each draw recorded in
  `ladder.decided` or `ladder.skipped`, so the sample is honest. A shadow yields to the agents that act: it draws on
  the day's AI budget (`budget: daily`, which every block's AI run draws from; modelling's own runs have `ai-daily`)
  only above a reserve kept for real work (20%, `ladder/engine.py` RESERVE); below it a shadow is skipped
  and counted as skipped, never queued. Agreement is said over the sampled N. The rest of the ladder-moves proposal
  (its thresholds, the retired check, the `check` phase and `within:`) is the coordinator's, **pending the owner's review**.
- **A person helped by an AI: the first move** (2026-11-30, the owner: "The first steps, human + AI assistance, has
  obvious value ... because I will use it and it will help me"; the ladder's contract, decided by the coordinator,
  **pending the owner's review**). (1) Invariant 3, words added: a role has one agent that acts; during a move it may
  have a second, assisting, shadowing or approving, that never acts on its own. (2) A person's role in
  `moving: {to: CANDIDATE, phase: assist}`: on each Inbox entry it is asked to answer, its candidate's questions are
  shown at once ("Questions you might have", each opening a page drafted for it, with `pages: ask`, else the Query page drafting it), its own decision only after the
  person answers ("What I'd decide": `ladder.decided` recorded when the entry is opened, `ladder.compared` when the
  person answers, about the role's object `ergostat.ladder/ROLE`). (3) Assisting spends AI only when the person opens
  such an entry, once an entry, only for the roles the owner put in `assist`, each call within `ai-daily`; with AI off
  nothing runs and the entry says so. The candidate is a declared block, shown with its rung, never a built-in agent,
  and the engine never starts it. ergostat/assist.py.
- **Replacing an AI: drafted, replayed, shadowed** (2026-12-01, the owner's answers to docs/proposals/
  role-decomposition.md: "yes, absolutely. It should draft a replacement for AI by itself, and it should shadow").
  Modelling drafts a cheaper candidate for an AI role on its own once the owner turns it on (`ladder: draft`, off by
  default: invariant 12; on in examples/aws-sim). A run is compared by what it makes: events by the same result on each
  item, field by field; actions by name and arguments; a draft (a materialization, a model change) agrees when it passes the
  same checks as well. ergostat may add an AI-written Python program as a block, held for the owner's approval first
  (`drafted-programs: ask`, the default; `accept: all` answers it by policy, recorded and undoable; `owner` keeps it
  the owner's whatever `accept` says). `accept: all` may write a split into several blocks (the parts shadow first).
  How much work an AI does is **not decided**: not AI dollars, "the only way to determine this is analyzing the
  context that it's used in"; the AI's share as a goal (the proposal's phase 6) waits for that measure.
- **Every AI session can ask the model** (owner, 2026-12-05: "improve context by using the system model: the agents
  can have the model query language explained to them, they can answer their own questions"). Each `ai` session, a
  run's or a resident's, is given the read-only model query (`mcp__actions__query`, served by ergostat's actions
  server) unless its block says `sees:` itself (`sees: []`: none), and its first context has a short guide to the
  language and its own place in the system (its fills, its goals' loops, what feeds and drains its stocks), as model
  queries answer it (ergostat/modelquery/brief.py). A read tool is no valve: it never acts and never gates a session.
- Every agent is held to the same discipline: measured, bounded, and acting only through the
  valves the owner grants.
- **A resident agent fills several roles with one memory** (owner, 2026-12-05: "treat resident agents like daemons:
  they live forever ...; they fill multiple roles, which means they receive events from multiple sources and emit
  events to multiple places"; "the number of agents is not equal to the number of ai agent blocks"). `resident:` on an
  `ai` agent makes one long-lived Claude Code session fill every block naming it (SPEC §9.3, *A resident agent*;
  ergostat/resident/shared.py; examples/resident-agent). **Invariant 3 still holds**: one agent filling many roles is
  its very point. The roles stay separate blocks, each with its own items, goals, valves, runs, claims and cost; the
  agent only changes what context the session has. Each act is recorded as the role's whose valve it used, never the
  agent's (invariant 6), and moving one of the roles down the ladder is still changing that one block.
- **A Claude Code session is a control system ergostat watches and keeps on track** (owner, 2026-12-05: "the Claude
  Code session likely has leases for several projection items ... figure out what control system a claude code
  session is following ... we can decompose claude code without rewriting claude code ourselves"; a prototype ahead
  of approval, the owner decides). Its transcript is read as evidence about the objects it holds (files: read, edited,
  failing, verified, committed, pushed, abandoned; test commands; commits; todos), each an item, and about the phase
  of its process (orient, plan, edit, fix, verify, commit, delegate, spinning; at a stop done, asking or gave-up):
  `claude_objects.py`, `claude_watch --objects`; the states are declared, none inferred yet (invariant 11). Claude
  Code's hooks, installed only into one project's `.claude/` the owner names, are the outer controller and its valves:
  a stop with work open is sent back with the concrete reason; a call past a limit (the model's parameters) is refused
  with why (`claude_hook.py`). No invariant changes: the hooks act only on the session they were installed for, by the
  owner's choice of project (invariant 6). The process mined from the owner's sessions (content-free): good
  autonomous runs are orient → edit → verify ⇄ fix → commit → done, about 130 calls; the failures are stopping with
  edits never checked, and a fix loop that never converges (docs/CLAUDE-CODE-LOOP.md; examples/claude-code-loop).

## People

- **Owner**: the principal. Adds roles and grants valves.
- **Supervisor**: the agent that helps maintain ergostat, build it out, and improve the setup.

## Records

- **Event**: something that happened. Append-only, never edited.
- **Materialization** (2026-12-13, the owner's decision; was "projection", itself 2026-11-26 in place of "kind of
  item"; a projection is now only the model run forward in time, above): a way of looking at a set of events, declared
  under `materializations:`. It folds the events whose ids it matches into its own table of the SQLite cache, kept up to
  date as events come in; people and dashboards query those tables. Several materializations may look at the same events.
  Never "kind" nor "projection" for a materialization. The old word is still read in what was written before (a model
  file's `projections:`, a saved query, an address, a recorded event), in one place, `ergostat/oldwords.py`.
- **Item**: one id's row of a materialization: the fold of that id's events (a materialization's items). An event's `item` field
  (a printed line may say `key`, the same) is the id it is about.
- **Handlers** (2026-11-27, the owner's design): each value an expression (`add(1)`, `data.reason`, `set('done')`)
  of built-in fold functions and the model's own Python `functions:`. Events are facts; the reading is the materialization.
- **The materialization workbench's syntax** (2026-11-27, the owner's design, `docs/roadmap/materialization-workbench.md`): a
  materialization is `query:` (which events), `key:` (the object each belongs to; `each(...)` for several), `fields:` (what
  an object is: each field's type and fold) and `events:` (kinds of event named by the person, each a `when:` and the
  fields it tells); events no kind takes are the remainder, shown, never dropped. The fold is by event time when `time:` names it. `match:`,
  `states:` (now the `one of` field `state`) and `otherwise:` are gone; Save dates the parts that changed.
- **Metrics**: time-series measurements. Kept in a store of their own, separate from events,
  because there will be few events and many metrics.
- **Every metric goes through PromQL, recorded in VictoriaMetrics** (2026-11-25, the owner's decision). VictoriaMetrics
  is the only metrics store and is required: the SQLite readings store, its roll-up tiers and `ergostat migrate` are
  gone. With none answering, ergostat says how to start one and does not run; it never keeps readings anywhere else.
  The events and the item index stay in the state directory.
- **A sensor emits metrics of its own, with labels** (2026-12-01, the owner: "ergostat is supposed to have a way to emit
  metrics from a sensor block. These should look like prometheus metrics, with labels and everything."). A sensor with
  `metrics:` (a `run` or daemon-read one on a part), or a collector (a program block with `metrics:`, the sensor with no
  part), may print samples in Prometheus's text exposition format or as `{"metric", "labels", "value", "at"}` lines;
  each is written under its own name and labels, with `project` and `ergostat_sensor` (who wrote it). This changes
  SPEC §4b's "labels are bounded by the model": a sensor's free series have labels the model never declared, so they
  are bounded where they are written instead (a valid name, never `ergostat_` nor a name the model's own metrics take,
  at most 30 labels of 256 characters, finite values, a rate and a live-series cap per sensor, a fault past the cap,
  every refusal said).
- **Two data sources: `promql` and `sql`** (2026-11-25, the owner's decision). ergostat has exactly two: `promql`, every
  metric, recorded in VictoriaMetrics, and `sql`, all item data, materialized into SQLite (the item views). "All things
  that are not external systems are stored in promql or sql." The built-in shortcuts (item fields, item moves, items
  per state, events, metric series, a frequency response) are query generators, syntactic sugar in YAML and on the
  dashboard: each writes a PromQL or SQL query and asks it, and the answer shows what it asked. "They are query
  generators. They are not data sources, not at all." The listing always shows both, an unavailable one with its
  reason, never dropping one silently. Removed: the `model` and `analysis` sources, the external Prometheus and SQL
  data sources, and declaring a dashboard source under `sources:` (a model error that says why). Sensors that read
  external systems stay: they are sensors, and `sources:` holds only their connections.
- **Four sources, each a query language** (2026-11-29, the owner's decision; it amends the two sources above). A
  source is what has a query language written as text and answers in one of the Design Bible's data shapes: `promql`
  (PromQL), `sql` (SQL over the item views), `events` (the record's query language, the handlers' expression
  language: eventquery.py) and `model` (the model query: a graph query over the model, docs/bible/proposals/model-query.md).
  The owner: *"A model query is a source, and it is a source because it has a query grammar that can be written in
  text. It is a generator ... because it follows the source interface -- it has a query language, and it generates a
  result set in one of our supported data shapes."* It writes the PromQL, SQL and event queries itself, and the
  owner edits it only as model query text, so a panel cannot break the shape it answers. Model queries are the
  common interface of the page's components; hand-written PromQL and SQL stay for the edge cases. Its editor is the
  query language in a query box, as the others are, not a form of boxes and drop-downs. Why the 2026-11-25 rule was
  two: *"at the time, I was trying to get some basic dashboard components for an actual dashboard."* The shortcuts
  without a grammar of their own (item fields, moves, states, series) stay generators of PromQL or SQL.
- **Why am I asked** (2026-11-30, the owner's decisions on Story 3, docs/stories/03-why-am-i-asked.md: "all as
  recommended, please do all of those"). The investigation is the Inbox entry's own page (`/ergostat.inbox/KIND/KEY`),
  since the answer and its note belong to the entry and an entry may be about no goal; a goal's page leads with the
  same four parts (what's off, what it is connected to, the likely cause, its items' runs, logs and transcripts). The
  item chosen by default is the one waiting longest (a variable's default `first`: the first row the panel that sets
  it offers). After an answer the page shows things as they are now, with the answer on top (who, when, the note);
  pinning a page to its moment is a later step, if asked. Each Inbox entry in the list says why it is asked in a line,
  from what holds the goal it is about (its root, `ergostat held-up`'s fold).
- **The Query page replaces the Events page** (2026-11-30, the owner's decision; docs/stories/02-query-page.md). One
  panel built without its dashboard, like an explorer: a source (model, SQL, PromQL, events), its query, the kind that
  draws the answer and how, everything in the address (source=, q=, kind=, draw=) so a link reproduces it and Back
  steps through runs. The nav's Events is Query; the events source drawn as a log is what the Events page was (its
  filter in the address, the latest first, its rows linking to items, live), and every link to the Events page goes
  to /query?source=events. No shim: /events is gone. Add to a dashboard appends the panel through the dashboard's own
  Save. No saved queries (no `queries:`, no named-query store): this browser's recent ones and the link are enough.
  *Superseded 2026-12-05* (below, **Saved queries are dashboards**).
  Make a goal from a query: yes (an alert or monitor, in ergostat's words, is a goal on what a sensor reads).
- **The query drafter** (2026-11-30, the owner: "If I just type a comment in the text box, like `# a query for a
  histogram of ... !!make`, then it figures out which source to use and makes a query for it, and the agent also tests
  the queries, and it sets the panel kind as well"; and: in the panel editor too. The decisions below were made by the
  coordinator, **pending the owner's review**). A `#` comment line ending `!!make` in a query box, run (Run, or ⌘↵;
  the panel editor's Draft with AI), is drafted instead of run, by an AI agent (rung 1, said beside what it drafted):
  it may try queries, then drafts one; ergostat runs each draft and keeps it only when it answers in a shape its kind
  draws, telling it why not otherwise, three drafts at most. The source, query, kind and options fill the box (the
  Query page's address, or the panel being edited, saved as usual); the comment stays as the first line without
  `!!make`, and every source ignores a `#` line (SQL now too: blanked before it is asked). It is held as any agent
  is: run only when asked; recorded as a run of `query-drafter` (its cost in the costs) and a session with its
  transcript (linked from the box); bounded (6 calls, 4 minutes, $0.25 a call, counted against modelling's
  `ai-daily`); no tools and no valve: it reads only through queries ergostat runs on its read-only sources, shown
  20 rows, and never writes the model. It uses modelling's `ai:` and `model:`; with `ai: false` (or no modelling) it
  says "AI is off in this project: ai: false" and nothing runs. ergostat/query/drafter.py, lib/draft.ts.
- **A question answered with a page** (2026-11-30, the owner: "I wonder if we could just have AI make a dashboard to
  help answer questions ... Just click 'regenerate' a bunch of times until I find one that is good"; then: "I want
  something that eventually converges on the dashboards that solve the problem without needing AI. Like our ladder".
  The design below is the builder's and the coordinator's, **pending the owner's review**). It is a loop of the
  modelling template, on with `pages: ask` (off by default). **The work is questions**: a Draft with AI question in
  the dashboard editor, or an Investigate with AI click on an Inbox entry's or a goal's page (only when clicked), each
  an item of the built-in materialization `ergostat.question` (asked, drafted, kept or dropped: its words, where it was
  asked, the rung that answered, its drafts, regenerations and cost, and the level it was kept at). Stocks
  `questions-open` and `pages-proposed`; flows `questions-asked`, `pages-drafted` (the valve), `pages-kept`,
  `pages-dropped`. **One role, "answer a question with a page"**: the valve proposes a page and never writes the model;
  the owner's Save does (recorded as kept, at its level, and as `person` when they changed the panels by hand), Cancel
  drops it. Its blocks fill it down the ladder, the lowest rung that can answer first; each answer is a recorded run of
  its block and says its rung, and each rung's answers are a flow of their own into `pages-proposed` (`pages-served`,
  `-found`, `-adapted`, `-drafted`: one block sets a flow). **Rule** (`page-rule`, agent `saved-pages`): a page kept for
  an alike question at the same place, saved where it applies here (for every such page, or for this item) and still
  in the model, is the answer: drawn already, nothing new, no AI. **Program** (`page-finder`, agent `kept-pages`): the
  page kept for the most alike question at the same place (the page's words, or the Inbox entry's kind; words shared
  ≥ 0.6, read through the item views by the place's field, never a scan) is offered first, each panel run again, with
  Draft new beside it. **Narrow AI** (`page-adapter`, haiku, a small brief, 3 calls): a page kept for a nearby question
  (≥ 0.25) adapted to this one. **AI** (`page-drafter`): the whole draft. **Person**: the owner's own edit, recorded as
  kept by `person`. Regenerate asks the rung above the last answer; Draft new the AI rung. With AI off the rungs below
  it still answer, and when none does it says AI is off. **Readings and a goal**: auxiliaries `questions-without-ai`
  (the share a rule or a program answered), `cost-per-question`, `regenerations-per-kept`, `kept-share` (each one SQL
  number over the item views), and the goal `pages-converge` (regenerations-per-kept ≤ 3). **Moving a page down**:
  `page-promoter` (a program, hourly) proposes a page kept for one item, at a place asked again twice since (answered
  from it, or kept there again), for every such page, as a display change made by it, judged, then the owner's to
  accept in the Inbox ("Make the page kept for “…” the page for every goal"): a rule from then on. The model has
  that level for a goal, an agent, a declared materialization's items and, since 2026-11-30 (the coordinator's gap, **pending
  the owner's review**), an Inbox entry's kind: **every item of a kind** (SPEC §4f), a save level between this item
  only and every item of its materialization for any materialization whose items' keys lead with a kind (`change/KEY`), kept by
  the kind (`pages: ergostat.inbox: kinds: change:`, a declared materialization's `dashboards: kinds:`) and drawn under the
  item's own; the promoter proposes it for an entry's page ("Make this the page for every change entry?"). A built-in
  materialization's own `show:` (*Save for every entry*) was refused by the server and drawn nowhere; it is kept under
  `pages: ergostat.inbox: show:` now and drawn. A
  place where a rule answers every question is retired (the QUERYING.md cookbook's query says so). The AI rung, `page-drafter`, drafts two to eight panels of the kinds that exist, each run
  and checked as the query drafter checks one (one that fails is retried, then dropped), with the page's words
  (`$item`, `$goal`, `$system`) so a saved draft is parametric; bounded (8 calls, 5 minutes, $0.40 a call, in
  `ai-daily`), no tools, read-only. Regenerate asks the same question again (the rung above), the last five answers kept
  in the browser to step back through. **The query drafter is a block of the template now** (`query-drafter`, with
  `ai: true`): its engine is ergostat/query/drafter.py as before, its brief the template's `query-drafter.md`, its model
  and cap its block's. ergostat/query/pagedrafter.py, lib/draftPage.ts.
- **A materialization edited draws the draft's states** (2026-11-29, the owner: "the draft's states"). While a
  materialization's definition is edited, its page's model queries about it are asked of the draft as tried (`draft: ID`
  beside the query, bound): its graph of states and its states over time draw the draft's states and moves.
- **Three model query extensions** (2026-11-29, the owner's approval: *"if you want me to approve model query
  extensions, then yes"*; docs/bible/proposals/model-query.md section 12): `follow FIELD` (to the items a relation the
  materialization declares names, never any field) and `field PATH` (a list or map field as rows); **steps** in the model
  (a materialization's `steps:`, or a `processes:` entry for one the model does not define: which states make up each step
  and who fills it), read as a `step` column and by the value stream, so a design never types the step words; and a
  materialization's own readings (`objects`, `open`, `events taken`, `kinds of event`, `fields`, `arrivals`).
- **One level for a chart** (2026-11-30, D9: decided by Claude for the coordinator, **pending the owner's review**):
  the `query` panel is folded into the components. A panel is a query, a kind and options; changing the kind keeps
  the query and draws it again. The chart families are kinds of their own (`xy`, `frequency`, `distribution`,
  `heatmap`, `candlestick`), line, bar, stat, table and graph the components that drew them already. Every general
  component draws any table answer by defaults (the first text or time column its category or X, the numbers its
  measures), as a pivot is drawn by any chart type (the owner's words, docs/DESIGN-BIBLE.md D9).
- **The Transcript is a component** (2026-11-29, the owner's decision; Design Bible C18, D8): an AI session's record
  drawn as a conversation, on a session's page and beside a table of a block's sessions.
- **A session opens its own page** (2026-11-29, the owner's decision: "if I am on a page for an ai agent called drafter,
  and i see a list of sessions, and I click on the session, then it would open the session page ... the obvious answer
  is go to a session page"). A row of a block's sessions' table follows its link (B1) to the session's page, the
  Transcript its main panel; no agent page draws a Transcript beside the list (it amends the line above).
- **An item's work log** (2026-11-30, the owner's decisions on Story 4, docs/stories/04-item-work-log.md: "all as
  recommended, please do all of those"). Every item page leads with its work log, under a short head: its own events,
  its related items' (each AI session folded into one row) and the block runs that touched it, newest first, read
  through relations and never copied into the item. (1) The inline transcript is a Log option (`open: {session:
  transcript, run: log}`) drawing a session with the Transcript's (C18) own code, in place. (2) Newest first, with an
  `order` option on the Log. (3) A session learns its task from the owner's own field on Session (a hook's data or a
  `functions:` entry), declared as a relation; ergostat guesses nothing. (4) `ergostat.run` names its item for every
  block (relation `item`, inverse `runs`), and those links are kept past the 200-run cap. (5) With no relations, the
  work log is the item's own History, moved up.
- **Dialogs** (2026-12-04, the owner approved docs/bible/proposals/dialogs.md with every open question as recommended;
  the owner earlier: *"It makes sense here, because it's specifically a 'chat' or 'process stdout/stderr' or 'rules
  output', and that makes sense as an ephemeral dialog that isn't a URL path"*). A dialog is one panel of another page,
  by reference, shown at the right edge in the side panel's place (a side sheet, never covering the page), kept in the
  address as `dialog=` (never a path: one history entry, Back closes it); always one panel. A page when you go to a
  thing (an object, a list, more than one panel); the side panel for "what is this part"; a dialog only for one panel
  about one value or part of a place whose state you would lose (DESIGNING-PAGES.md section 5). A chat (C18 with
  `send:`) reads oldest first with its box under it, on the agent page too (undoing the newest-first of 3905a107e),
  the harness's turn prompt folded to one line. Later: the side panel itself drawn as this frame.
- **Block symbols** (2026-12-04, the owner accepted docs/bible/proposals/block-symbols.md, revision 2, deciding the
  review's two questions). One mark per block, decided once on the server (`mark`, a maths tree, with its source:
  declared, identified or structural) and drawn alike by the whole Blocks view and a loop's row: a law as the textbooks
  write it (the discrete form when the block is sampled), a sketch of a nonlinearity, else what kind of operator fills
  it. (1) *"f(x, ·) normally, ∫ only if it truly integrates"*: a resident (memory, reset at handoff) is f(x, ·) with a
  reset arrow and x₀; a block of any rung, an AI one too, that steps a setting by its goal's error alone is Σ f(e_k),
  K_i only when `gain:` declares it; ∫ and 1/s are never drawn for an agent. (2) *"both inside, mark first"*: the mark on
  top and the `function:` word small beneath it, both inside the box; the caption under it the name and the rung (this
  keeps 2026-11-29's word inside the box). First build: the sketches ported back with their table corrected, then the
  `mark` field and the rung marks (the proposal's section 11).
- **Saved queries are dashboards** (owner, 2026-12-05: "maybe a simpler 'previously used queries' system: a way to
  give names to a query ... if a model query is looked at longer than some time, an AI agent proposes a name for it ...
  we treat named + saved queries as dashboards, put them on the navbar, limit to the best 4 or 5"; it supersedes
  2026-11-30's "no saved queries"). Built as a prototype ahead of approval; the owner decides. A query is an object,
  `ergostat.query/SIGNATURE` (built-in materialization; the signature is `understanding.signature`, the same question
  however it is written), folded from `ergostat.query.looked` (the Query page, when an answer has been on screen 20 s:
  a look, and the rest of the time as the owner leaves it), `.named`, `.pinned`, `.removed`, `.saved`, `.dismissed`.
  The nav bar shows the pinned, then the most used (time looked at plus half a minute a look, halved every 3 days since
  last looked), five in all; each leads to its object's page, a dashboard of its answer's panels, where it is renamed,
  pinned, unpinned or removed. Unnamed, a query's name is its own words (its `#` line, else its steps). Invariant 12
  holds: the AI namer and the companion are blocks of a design the owner adds (`examples/query-companion`), saying
  `query.named` and `query.proposed` through actions; nothing names or proposes without them.
- **The owner's remarks** (owner, 2026-12-05: "a way for me to say things, not directly to any AI agent: some agents
  just receive those events"). "Say…" in the header records `ergostat.remark.said` (`ergostat.remark/ID`). Not
  `ergostat.message`: a message is routed to the work in flight it concerns and delivered, an answer expected; a
  remark is addressed to no one and nothing is routed. A block may be started by it, or by `ergostat.query.looked`
  (`on: {event: ...}`): the two `ergostat.` events a block may listen to, being the owner's own words and looks, never
  ergostat's workings (spec/triggers.py `HEARD`).
- Pub/sub may be how ergostat runs its own processes and their communication. The event bus is how
  the relationships between agents are read off.

## The diagram

- **Control-theory diagrams are a primary part of the product.**
- **One big control system**: pan, zoom, and group parts into systems. Truly disconnected parts can
  be found by graph analysis and drawn apart.
- **A system's view is about that system** (2026-12-01, the owner's decisions on docs/proposals/hierarchical-views.md).
  A system's view is what it contains plus one box (or row) per child; a system with nothing of its own and one child
  is seen through to it. What a child exposes is its own `show:`; the parent's interest is structural (its own flows,
  goals and blocks on the child's parts). `modelling` is one closed box at the top level. **A stuck goal goes to whoever
  depends on it**: on its own system's pages always; on a parent's goal table and attention only when the parent's own
  definition of correct depends on it (an edge brings it there); elsewhere only a quiet count on the child's box ("1 goal
  stuck inside"), never as the parent failing; met goals never percolate (the owner: "showing it on the subsystem pages
  is the equivalent of sending that alert to the developer team, and showing it on the parent system is having it go to
  SRE"). A system's declared dependency, `needs: [goal.NAME]` (the owner's yes, 2026-12-01): a goal inside it, while
  stuck, is the system's own there (a row, marked with where it is; its box heavy); it reaches each ancestor that needs
  it directly, never one between.
- **ergostat's own bookkeeping is a system of its own, `ergostat`, hidden by default** (owner, 2026-12-16): `all` and
  `$system` are the user's systems only; ergostat's internal materializations, modelling's and upkeep's systems and their
  parts (what `drop internal` drops) are reached by `ergostat | ...` alone or `(all; ergostat)` with the user's; a
  separate scope of the one model, never removed (invariant 8), and steps that read runs as evidence still read them.
- **A block's `function:`** (2026-11-29, the owner's decision: yes): an optional short verb on a block (and on a flow
  drawn as a valve), the word the Blocks diagram writes inside its box ("draft", "test", "review", "write"); checked
  one short word; left out, guessed from the name as before. The modelling template sets its own. Amended 2026-12-04 (*Block
  symbols*): the word stays inside the box, small, beneath the block's mark.

- **The model query is the one interface; one set of default pages** (owner, 2026-12-05: "focus on model query,
  remove other dashboards, improve model query as the primary and only interface; arbitrary dashboards can be made with
  model query; ... panels dynamically adjust their rendering format based on their size; reduce white space, fit more
  information on a page"). The alternative page designs v1 to v5 and the header's Design select are removed; the
  default pages (`current`) are model-query panels but one SQL panel the model query cannot say yet (the Overview's
  *No materialization yet*). Each panel draws itself whole, narrow or tiny by its measured width (Design Bible 5.7), and
  the page is tightened to a textbook's density. docs/proposals/model-query-interface.md has the inventory.

## Design stance

- **Discovery comes later**: inferring a control system from metrics alone (system dynamics, Kalman
  filters, LNA). Until then, the design toes the line between what is defined and what is inferred
  from data, so that discovery can be added.
- **Discovery arrives, as a hint** (2026-12-01, the owner's request: "let the modelling improver use the sdlab code
  to suggest relationships ... the modelling agent reads the current kalman-lna filter results instead of calling
  them itself"; and "it should see other metrics too"). `use: modelling` with `discover: true` (off by default) runs
  sdlab's kalman_lna, vendored as a program of its own (run with ergostat's interpreter, never imported by ergostat), on
  the stocks' recent readings and a few metric series no part of the model reads, when enough new readings have come.
  What it finds is **inferred** and stays an item of the built-in materialization `ergostat.discovery`, never part of the model: it enters
  the model only through a change the improver proposes (citing `discovery:ID`), the judge passes and `accept` (or the
  owner) writes, as every change does (invariant 11).
- **An optional extra for an opt-in feature, never imported by the core** (2026-12-01, the owner: "it shouldn't install
  packages at runtime. It should be installed as an extra."). numpy, scipy and numba are `ergostat[discover]`
  (pyproject.toml, pinned): `uv tool install 'ergostat[discover]'`. The core stays standard-library only; the structure
  finder runs the vendored search with ergostat's own interpreter, and without the extra it does not run and says so.
  Nothing in ergostat installs or fetches a package at runtime.
- **Perspectives on a running system** (owner, 2026-12-05: "what progress has been made; a timeline of what happened
  since I last looked; predictions of the system's future state; what is important"). Four ways of looking, each a
  model-query step and a default dashboard in the nav bar: **Since** (`since 15m | happened`; *last look* kept per
  viewer in the browser, a convenience, never the record), **Progress** (`progress`: each goal's gap now and then, its
  speed, items finished), **Forecast** (`forecast`: each stock carried ahead on a straight line through the window's
  levels, its band and method said) and **Focus** (`focus on (Q)`: Q and what matters around it, ranked; narrowing,
  never wider than its input). Their numbers are computed, never stored. Stories 16 to 19.
  **The four pages were removed** (owner, 2026-12-06: "remove all of these pages: Since, Progress, Forecast, Focus.
  These were a mistake, you thought i was asking you to make more dashboards, i was asking to use these as guidance in
  developing the Query system"). The steps stay the model query's, asked on the Query page; their nav links, default
  dashboards and the Since page's *last look* are gone, and the old addresses (/since, /progress, /forecast, /focus, in
  any system) open that system's Query page on the step's query (`$system | since 1h | happened`, `$system | progress`,
  `$system | forecast`, `$system | focus on ($system | goals stuck, correcting)`).
- **The first use case is AI agents** as a general solution to every role.
- **Ergostat adds nothing of its own accord**: no built-in agents, no built-in units of work.

## Development

- **`demo_check` is removed** (2026-11-29, the owner's decision: "whatever demo_check is can be removed"), with
  `scripts/demo_up.py`, which imported it; a session walks a running page with `scripts/walk.py`.
- **Pacing: the default stays `clock`** (2026-12-03; the owner wants `auto` the default where it is safe, rolled out in
  stages: (a) ship `pacing:` with `clock` the default, (b) measure, (c) flip only if no worse on CPU and runs per hour
  and better on gate latency). Stage (b), aws-sim with modelling2 (`accept: all`, AI off), 15 minutes each, in the
  container: clock 686 s CPU (0.76 cores), auto 494 s (0.55); drift-checker's gate latency (a count move to its run)
  p50 60 s to 29 s, p95 238 s to 118 s, its runs 32 to 48 an hour. But blocks whose pacing auto does not change (every:
  10 s, so their spacing is their every:) differed as much between the two runs (candidate-writer 351 and 84 runs an
  hour): one run each is the world's noise, not pacing's. Not flipped: repeated runs are wanted first.

- **modelling2 and modelling3 paced by events** (2026-12-03, stage (b) repeated, kept): the profiler and the key finder
  started by a level crossing on fields-waiting and keys-due (again a minute after a run that left some), the
  candidate finder by `rises-by: 25` on unexplained-events (at most 5 minutes), the drift checker and the change
  pipeline `pacing: auto`. aws-sim with modelling3 (`accept: all`, AI off), 3 runs each side at once, 25 minutes, on the
  host: CPU 997, 1000, 993 s (clock) against 934, 962, 925 s; block runs 425, 409, 413 an hour against 220, 241,
  220 (the candidate finder 241 to 42); the unexplained share at 10, 15, 25 minutes the same within a point, as the
  materializations written (10 to 11 each side). A first try (a crossing re-armed 10 minutes after, `rises-by: 100`) was
  slower to draft (the share 0.88 against 0.65 for its first 12 minutes): a key finder whose work was not all done
  waited out its heartbeat.