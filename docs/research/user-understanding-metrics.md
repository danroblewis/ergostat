# Measuring whether a page helped: sensors of understanding for one owner

> **Status: RESEARCH, 2026-11-30.** A document only; nothing here is built. It proposes events the page would record,
> materializations that fold them, and sensors over those materializations, as inputs to the page designer
> (`docs/bible/proposals/page-designer.md`). Every proposed name is a proposal.
>
> **Built, 2026-12-01 (section 7, items 1 to 4; record and show only):** modelling's `record-use: true` (off by
> default); the two events, and `ergostat.query.kept` and `ergostat.query.chain-ended`; the materializations `ergostat.visit`
> and `ergostat.ask` (the research's `questions`: `ergostat.question` was taken by the questions asked for a page);
> S1 `asked-again`, S2 `unresolved-chains`, S3 `asked-of-agents`, auxiliaries of modelling no goal holds
> (`ergostat/understanding.py`, NOTES.md). Not yet: the one-tap question (item 5), S4 to S8, a question's `ignored`,
> the panel editor's previews (they run as the owner types, so none is a run).

The owner, 2026-11-30: *"I don't want to optimize the time, I want to optimize how well they helped the user
understand the problem at-a-glance. ... If it was a multi-message session with an agent, it could be based on the
number of turns necessary. If it's not several turns then it could be the number of times someone asks for the same
thing: that means they didn't have a dashboard obviously shown to them. If the user seems confused or wayward while
exploring the ergostat data system, that is bad. ... These are user metrics. I am the only user, so we won't get a lot
of user feedback unless we measure things that aren't just human-enters-data."*

## 0. In short

- **Understanding cannot be measured directly, but its failures leave traces.** The literature that works with real
  people at scale (web search, conversational assistants, hypertext navigation) measures *dissatisfaction* from
  behaviour: asking again, rephrasing, wandering, giving up after an error, correcting the agent. Each is cheap to
  record and needs no rating from the person. The owner's own two ideas (turns to resolution; asking for the same thing
  again) are the two best-supported signals in that literature.
- **Ergostat already records half of what it needs**: agent sessions (`claude.message`, `claude.tool-use`), Inbox
  answers, saved dashboards, the query drafter. It does not record the other half: which page the owner opened, and
  which queries they ran. Two new events (section 4.1) close that gap.
- **The first sensors**: *asked again* (the same question on two days, or a question whose answer is already on a
  page), *rephrased* (a query run again, changed, within minutes), *questions put to an agent* (each ergostat query an
  agent ran for the owner in a session is a question no page answered), and the owner's *keep, regenerate and decline*
  choices read as preferences. One optional one-tap question, sampled, calibrates them.
- **The setpoint, in words**: *the owner never has to ask for the same thing twice; each question they bring is
  answered on the first screen of the page they opened.* The page designer acts on it by proposing, in the Inbox, the
  panel or the link that would have answered.
- **How we know in two weeks**: a multiple-baseline single-case design across questions (section 7). Each accepted
  proposal names a question that was being asked again; if it was asked again before and is not after, the loop works.

## 1. What "helped understand at a glance" means here

- **Few's definition of a dashboard** is the target: "a visual display of the most important information needed to
  achieve one or more objectives, consolidated and arranged on a single screen so the information can be monitored at
  a glance" (Few, *Information Dashboard Design*, 2006; [quoted here](https://www.uxmatters.com/mt/archives/2007/04/book-review-information-dashboard-design.php)).
  The design proposal's *above the fold* rule (page-designer §2) is this definition made checkable.
- **North: the purpose of visualization is insight**, and the purpose of evaluating it is to find how far it achieves
  that ([North 2006, *Toward Measuring Visualization Insight*, IEEE CG&A 26(3)](https://doi.org/10.1109/MCG.2006.70)).
  Insight-based evaluation (Saraiya, North and Duca 2005,
  [TVCG 11(4)](https://faculty.cc.gatech.edu/~john.stasko/8001/saraiya05.pdf)) counts the insights people report
  while using a tool, and scores them for correctness, depth, breadth and time to reach them. It is the gold standard
  and the most expensive: it needs a think-aloud and a coder. A cheap descendant ties insights to interaction logs:
  Guo, Gomez, Ziemkiewicz and Laidlaw ([TVCG 22(1), 2016](https://doi.org/10.1109/TVCG.2015.2467613)) found which
  interaction patterns came before insights. Ergostat's analogue of a reported insight is a question that ended: the
  owner stopped asking it.
- **Munzner's nested model** ([TVCG 15(6), 2009](https://www.cs.ubc.ca/labs/imager/tr/2009/NestedModel/)) separates
  four levels at which a visualization fails: the wrong *domain problem*, the wrong *data and operation abstraction*,
  the wrong *encoding and interaction*, and a slow *algorithm*. Each level has its own validation, and an upstream
  mistake cannot be fixed downstream. This is the most useful idea for the page designer, because the sensors below
  fall at different levels and so call for different fixes:

  | Level | The failure, in ergostat | Sensor that sees it | The fix the designer proposes |
  |---|---|---|---|
  | domain problem | the page answers a question the owner does not have | page never opened; glance answer *no* while the page is as designed | retire or rewrite the page's `questions:` |
  | abstraction | the question has no panel anywhere | asked again; question put to an agent | a new panel with that query |
  | encoding and interaction | the panel exists but is not seen or not read | asked again although a page has the answer; lost on the way to it | move the panel up, onto the landing page, or a link to it; a `says:` that states the answer |
  | algorithm | the page is too slow to wait for | (out of scope: the owner said not to optimize time) | none |

- **Sensemaking and information foraging.** Pirolli and Card model a person looking for information as a forager
  following *information scent* and leaving a patch when the expected gain falls
  ([Psychological Review 106(4), 1999](https://doi.org/10.1037/0033-295X.106.4.643)); their sensemaking loop
  (2005, *The sensemaking process and leverage points for analyst technology*) separates foraging (finding the data)
  from making sense of it. A page that answers at a glance is a patch with all the gain at its entrance. Lostness and
  pogo-sticking are scent failures; rephrasing is a sensemaking failure.

## 2. Implicit signals of dissatisfaction, confusion and being lost

### 2.1 Navigation lostness

Smith ([*Towards a practical measure of hypertext usability*, Interacting with Computers 8(4), 1996](https://doi.org/10.1016/S0953-5438(97)83779-4))
defined lostness from a path:

    L = sqrt( (N/S − 1)² + (R/N − 1)² )

where S is the number of pages visited (with repeats), N the number of distinct pages, and R the fewest pages the
answer needed. L is 0 on the optimal path; in Smith's study people scoring below about 0.4 did not look lost
to observers and those above about 0.5 did. Otter and Johnson
([*Lost in hyperspace: metrics and mental models*, Interacting with Computers 13(1), 2000](https://www.scilit.net/publications/4b02c621b0ecb4971e09f1690ad608a8))
compared it with newer metrics; Gwizdka and Spence
([Interacting with Computers 19(3), 2007](https://eprints.rclis.org/13686/)) found similarity to the optimal path the
best single predictor of success and of felt lostness, with the caveat that it depends on the task. **For ergostat**,
R is known by design for the commonest case: a page meant to answer at a glance has R = 1.

### 2.2 Asking again, rephrasing and abandoning, in search

- **Implicit measures predict satisfaction.** Fox, Karnawat, Mydland, Dumais and White
  ([ACM TOIS 23(2), 2005](https://www.microsoft.com/en-us/research/publication/evaluating-implicit-measures-improve-web-search/))
  logged searches in a workplace with explicit ratings beside them; clickthrough, time and *how a session ended*
  predicted the ratings, and patterns of actions predicted session satisfaction.
- **Behaviour beats relevance.** Hassan, Jones and Klinkner
  ([*Beyond DCG*, WSDM 2010](https://www.microsoft.com/en-us/research/publication/beyond-dcg-user-behavior-predictor-successful-search/))
  predicted whether a search goal succeeded better from the sequence of actions than from the documents' relevance.
- **Reformulation is dissatisfaction.** Hassan et al.
  ([*Beyond Clicks: Query Reformulation as a Predictor of Search Satisfaction*, CIKM 2013](https://microsoft.com/en-us/research/wp-content/uploads/2016/02/Hassan_CIKM13a.pdf))
  found that a similar query issued again within a short interval (minutes) signals dissatisfaction, and that a model
  of the query sequence alone, with no clicks, predicted satisfaction better than click models. **This is the
  strongest single result for ergostat**: the Query page is a search box, and a rerun of a changed query is visible
  without any instrumentation of the eyes.
- **Frustration is predictable from logs.** Feild, Allan and Jones
  ([*Predicting Searcher Frustration*, SIGIR 2010](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=918))
  predicted self-reported frustration better from query-log features than from physical sensors (posture, pressure,
  camera).
- **Not every give-up is a failure.** Li, Huffman and Tokuda
  ([*Good Abandonment*, SIGIR 2009](https://research.google/pubs/good-abandonment-in-mobile-and-pc-internet-search/))
  showed that many searches with no click were answered by the results page itself. For a dashboard that is the goal:
  open, read, leave. A sensor must never count a short visit as a failure.
- **Dwell time is not satisfaction.** Kim, Hassan, White and Zitouni
  ([WSDM 2014](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/KimWSDM2014.pdf)) showed that the
  dwell needed to mean satisfaction depends on the page's length and topic; one threshold for all is wrong.
- **Pogo-sticking** (open, back, open the next) is the search industry's name for the same scent failure; its value as
  a signal is disputed in practice ([an overview](https://searchengineland.com/guide/pogo-sticking)), so it is a
  weak signal here too.

### 2.3 Frustration in ordinary use

Ceaparu, Lazar, Bessiere, Robinson and Shneiderman
([IJHCI 17(3), 2004](https://www.cs.umd.edu/users/ben/Ceaparu2004Determining.pdf)) had 111 people log frustrating
episodes: a third to a half of computer time was lost to them, and *hard-to-find features* and error messages were
among the commonest causes. A query error, and a page the owner cannot find, are the two to watch.

### 2.4 In conversations with agents

- **Satisfaction is about the whole exchange, and depends on the kind of request.** Kiseleva et al.
  ([*Understanding User Satisfaction with Intelligent Assistants*, CHIIR 2016](https://jiepujiang.github.io/papers/chiir16_cortana.pdf))
  found that for a simple request completion matters, for an exploratory one the *effort* (turns, rephrasings)
  matters, and that the satisfaction of a whole exchange cannot be reduced to that of its single turns. A follow-up
  ([*Predicting User Satisfaction with Intelligent Assistants*, SIGIR 2016](https://www.microsoft.com/en-us/research/publication/predicting-user-satisfaction-intelligent-assistants/))
  predicted it from interaction signals alone.
- **Rephrasing and correcting are friction.** Voice-assistant work treats a rephrase of the previous request as
  implicit negative feedback and detects it with the conversation's context and the gap between turns (Wang et al.,
  [*Contextual Rephrase Detection for Reducing Friction in Dialogue Systems*, EMNLP 2021](https://aclanthology.org/2021.emnlp-main.143)).
  Not every repair means the system failed: a request to say more can be curiosity.
- **Turns to resolution** is the owner's own measure and is supported by the effort finding above, with one caution:
  a long session that *builds* something is not a confused one. Count the turns of a *question*, not of a session.

### 2.5 Exploration is slow and iterative

Battle and Heer ([*Characterizing Exploratory Visual Analysis*, EuroVis 2019](https://idl.uw.edu/papers/exploratory-visual-analysis))
logged 27 analysts: exploration was slower than assumed and much of it was shared across people. Iteration is normal
in exploration; a rephrase chain that ends in a saved panel is a success, not a failure. Only chains that end
nowhere, or end at an agent, are misses.

## 3. Feedback cheap enough for one person

- **Experience sampling.** Ask a tiny question at the moment of use, a few times, rather than a survey later
  (Larson and Csikszentmihalyi, 1983, who named the method; Consolvo and Walker,
  [*Using the experience sampling method to evaluate ubicomp applications*, IEEE Pervasive Computing 2(2), 2003](https://doi.org/10.1109/MPRV.2003.1203750)).
  Its cost is interruption, so it is sampled and capped.
- **Choices are preferences.** Each time the owner keeps one draft and regenerates another, or accepts one proposal
  and declines another, is a pairwise comparison. Bradley–Terry (the logistic model behind Elo;
  [overview](https://en.wikipedia.org/wiki/Bradley%E2%80%93Terry_model)) turns comparisons into a strength for each
  option. Christiano et al. ([*Deep RL from Human Preferences*, NeurIPS 2017](https://arxiv.org/abs/1706.03741))
  showed that comparisons, not ratings, are the cheap and reliable form of human feedback. **At N = 1** there is no
  population to fit and too few comparisons to train anything; what transfers is the form: ask for a choice between
  two, never a score, and keep each choice as an event. Strengths are kept for *design choices that recur across
  pages* (a component for an answer of a shape, a caption style, a layout order), not for one page, so the few
  comparisons pool.
- **Interleaving and dueling bandits.** Instead of A/B pages to different people, one person sees both and picks
  (Yue and Joachims, [*dueling bandits*, ICML 2009](https://icml.cc/imls/conferences/2009/papers/346.pdf); Chapelle,
  Joachims, Radlinski and Yue, [*interleaved search evaluation*, ACM TOIS 30, 2012](https://www.microsoft.com/en-us/research/?p=162219),
  reported that interleaving agrees with expert judgments and needs far fewer observations than A/B tests). The Inbox's before/after screenshots of a page
  change are already an interleaved comparison. A bandit over page variants is *not* worth it at N = 1: the owner
  would see pages change under them, which is itself confusing, and there are too few visits to learn from.
- **Single-case designs.** Clinical and educational research measures one subject over time, with phases: AB, ABAB
  (introduce, withdraw, reintroduce), or a *multiple baseline* across behaviours, where the same change is introduced
  at different times for different targets
  ([What Works Clearinghouse single-case design standards, Kratochwill et al., 2010](https://files.eric.ed.gov/fulltext/ED510743.pdf)).
  Withdrawal is wrong when a change cannot be unlearned (an owner who has learned where a panel is will not forget),
  so the multiple baseline is the design that fits: each question is a baseline, and each accepted panel an
  intervention at its own time.

## 4. Product frameworks, and what transfers to one person

Google's HEART (Rodden, Hutchinson and Fu, [CHI 2010](https://research.google/pubs/pub36299/)): **H**appiness,
**E**ngagement, **A**doption, **R**etention, **T**ask success, each mapped from goals to signals to metrics.

- **Task success transfers** (as *a question answered*: ergostat has no tasks): the sensors of section 5 are its
  signals.
- **Happiness transfers only as the sampled one-tap question.**
- **Engagement must not be maximised.** More visits and longer visits are what a page that answers at a glance
  *reduces*. Kept as a counter-check only: if all struggle signals fall *and* use falls to nothing, the owner may have
  stopped using the page, not stopped struggling.
- **Adoption and retention** become per page: is a page opened at all (a page never opened in two weeks answers no
  question the owner has), and is an accepted panel still there a week later (the page-designer proposal's "edits
  within a week").
- **Goals, signals, metrics** is the useful process; it is what section 5 does per sensor.

## 5. Sensors for ergostat

### 5.1 What is recorded now, and what must be added

Recorded now, usable as they are:

- `claude.message`, `claude.tool-use`, `claude.tool-result` (ergostat/transcripts.py): every line of a Claude Code
  session the project follows, about the session's item. The owner's turns are `role: user` without `meta`.
- The Inbox's answers (approve, deny, accept, decline with a reason) and `ergostat.decision.proposed`.
- Saves of dashboards (`/api/dashboards/save`) and goals made from a query; the query drafter's runs (`!!make`).

Not recorded: which page the owner opened, and which queries they ran on the Query page or in a panel's editor. Two
events would add it, written by the web server when the page asks, local, in the owner's own record:

| Event (proposed) | Written when | Data |
|---|---|---|
| `ergostat.page.viewed` | a page (a dashboard at an address) is shown, or the address changes | `visit` (a visit id: new after 30 min with no event from the page), `address`, `dashboard`, `system`, `from` (the previous address), `how` (nav, link, back, typed) |
| `ergostat.query.ran` | the owner runs a query (Query page, panel editor, `!!make`) | `visit`, `source` (model, sql, promql, events), `text`, `signature` (below), `shape` of the answer or `error`, `rows`, `address`, `then` (saved, added to a dashboard, made a goal: written as a follow-up event of the same id) |

Both are about an item: the visit (`visit`). They follow invariant 10 (events, not metrics) and invariant 12: they
are recorded only when the project turns on the page designer's `pages:` (or a separate `record-use: true`); an
empty install records nothing.

**The signature** is what makes "the same question" computable without AI: for a model query, its pipeline with
whitespace, the order of commutative stages, literal time windows (`last 1h`, `since ...`) and `| as KIND` removed
(the same question drawn differently is still the same question); for SQL, the statement with literals replaced by
`?`; for PromQL, the expression with its range removed; for a `!!make` comment, its lower-cased words without stop
words. A signature is a hash of that normal form.

### 5.2 The materializations they fold into

All sensors read folded objects, never the record: each event updates a fixed amount of state on one or two items
(the project's rule, and the owner's warning about cost that grows with the record).

- **`visits`**, keyed by `visit`: `pages` (distinct addresses, capped list), `views` (count), `first`, `last`,
  `queries`, `errors`, `chain` (the current rephrase chain: last signature, last text, last time, its length),
  `chains_unresolved`, `ended` (what came last: a page read, a query error, a save), `back_and_forth` (A→B→A counted
  from `from`), `lostness` (`from:` Smith's L, with R = 1).
- **`questions`**, keyed by `signature`: `asked` (count), `days` (distinct days, kept as a capped list of dates),
  `first`, `last`, `from` (addresses it was asked from, capped), `on_a_page` (set when a saved panel has this
  signature: the dashboards' compile knows each panel's signature, so a save writes an event the materialization takes),
  `answered_by` (the panel's address once accepted), `asked_after` (asks since `answered_by` was set), `text` (the
  latest text). Its `state` is computed: `new`, `repeated` (days ≥ 2, no panel), `findability` (repeated while
  `on_a_page`), `answered` (a panel, and no ask since), `still asked` (asked after it was answered).
- **`agent-questions`**, keyed by session and turn: the owner's turns in a session that read as a question about the
  data (below), with the ergostat queries the agent ran before the owner's next turn (from `claude.tool-use` whose
  input is an ergostat query, CLI or MCP), each one's signature, and `turns` to the next turn that is not a correction.
  Each signature the agent ran also adds an ask to `questions`, with `via: agent`.

### 5.3 The sensors

Each is a stock or a flow of the page designer's system: a count over the materializations above, kept as items change,
so its cost is per event.

**S1. Asked again** (the owner's own idea). *Reads* `questions`. *Computed*: the count of questions in state
`repeated` or `findability`, and the flow of transitions into them. *Says*: the owner needed something no page shows
them (abstraction level), or a page shows it where they did not look (encoding level: `findability`). *Strength*:
strong, and it names its own fix (the signature is the query of the panel to add, and `from` is the page it belongs
on). Hassan 2013 and the owner's reasoning agree. *Misleads* when the owner re-asks deliberately: a one-off check
that is genuinely ad hoc each time, or a query run to test a materialization while building it. Counting *distinct days*
(not runs) removes most of the second; a decline with the reason "ad hoc" marks the signature ignored.

**S2. Rephrased.** *Reads* `ergostat.query.ran` into `visits.chain`. *Computed*: a chain is a run of queries in one
visit where each follows the last within 5 minutes and is similar (same source, and the texts' token sets overlap by
half or more, or one edit of a stage). A chain *ends* resolved (the last query saved, added to a dashboard or made a
goal; or the visit ended on a page read after it) or unresolved (ended on an error, or in an agent session, or a
`!!make` was asked). The sensor is unresolved chains per week, and their length. *Says*: the owner could not say the
question in the query language, or the answer's shape did not read (sensemaking). Errors in a chain are a separate
count: the language failed them, not the page. *Strength*: strong (Hassan 2013, Feild 2010). *Misleads* in
exploration, where iteration is how one thinks (Battle and Heer): so only unresolved chains count, never chain length
alone.

**S3. Questions put to an agent.** *Reads* `claude.message` (owner turns) and `claude.tool-use` in sessions the
project follows. *Computed*: an owner turn is a *question about the data* when a rule says so (it ends in `?` or
starts with what, why, how many, is, are, where, which, show; and the agent's next calls include an ergostat query);
each such question adds its queries' signatures to `questions` (S1 then sees them). Its *turns to resolution* count
owner turns until one that is not a correction. *Says*: the owner went to an agent for something a page should have
shown; the agent's own queries are drafts of the panel. *Strength*: strong where the agent ran queries (the fix is
concrete); weak without them. *Misleads* when the session is about building ergostat, not reading the owner's
system: only queries about the project's data count, not about ergostat's code.

**S4. Corrections and "where is".** *Reads* owner turns in agent sessions, and the `!!make` comments. *Computed*: a
rule over the text: corrections ("no,", "I meant", "not that", "that's not what I asked", "again") and wayfinding
("where is", "where do I see", "which page", "how do I find", "I can't find"). Counted per session and per week, each
kept with the address the owner last viewed before it. *Says*: wayfinding is the owner's own words for being lost,
the clearest lostness signal there is; corrections are friction (Wang 2021). *Strength*: wayfinding strong and rare;
corrections medium, since many corrections are about the agent, not the pages. *Misleads* when the words are used
otherwise ("where is it slow?"); the rule's matches are shown to the owner with the sensor, so a bad rule is seen.

**S5. Lost on the way.** *Reads* `visits`. *Computed*: Smith's L with R = 1, per visit of two or more pages, and
back-and-forth hops; the sensor is the share of visits with L above 0.4, and the pages most often *passed through*
before the page a visit ended on. *Says*: the scent from the landing page to the answer is weak (encoding and
interaction level): a link, or the panel moved up. *Strength*: medium (Gwizdka and Spence: good on known tasks,
task-dependent). *Misleads* when the owner is browsing with no question, or checking several things in one visit
(several answers, each R = 1, look like one lost path). Report it only beside S1 and S2, never alone.

**S6. Answered at a glance** (the good case). *Reads* `visits`. *Computed*: visits of one page, no query, no agent
question within 10 minutes after, and no return to the same page within the hour. *Says*: the page probably answered
(good abandonment, Li et al. 2009). *Strength*: weak alone: it cannot tell answered from ignored. It is the
counterweight that keeps the others honest, and with the one-tap answer (section 6) it becomes medium.
*Misleads* by being mostly glances at nothing in particular.

**S7. Kept, regenerated, declined.** *Reads* the Inbox's answers on page changes (accept, edit, decline and its
reason), the page editor's switching of a panel's component before Save, and Regenerate on a drafted page or query.
*Computed*: each is a pairwise preference (the kept over the replaced); Bradley–Terry strengths over the *design
choices* each draft differs in (component for a shape, caption kind, order, a panel's presence), updated per
comparison (a logistic step, constant cost); plus the plain rates (accepted, edited within a week, declined) the
page-designer proposal already lists. *Says*: which kinds of page this owner reads well, as opposed to which they
need (S1 to S5). *Strength*: strong per event, since it is explicit; few events. *Misleads* by position (the owner may
accept whatever is first or skip when busy) and by comparing drafts that differ in several things at once; drafts
for a comparison should differ in one choice.

**S8. Never opened.** *Reads* `visits` folded per address (a small `pages` materialization: last viewed, views in 14
days). *Computed*: pages and saved panels on pages not viewed in 14 days. *Says*: the page answers a question the
owner does not have (domain-problem level). *Strength*: medium for a page, weak for a panel (a panel on a viewed page
may still be read). *Misleads* for a page meant for rare use (an incident page): a page may say `rare: true` to be
left out.

### 5.4 Signal strength, in order

1. S1 asked again (with its `findability` case) and S3 questions to an agent: they name the missing panel.
2. S2 unresolved rephrase chains.
3. S4 wayfinding words.
4. S7 kept and declined (explicit, but sparse).
5. S5 lostness, S8 never opened.
6. S6 answered at a glance (a counterweight, not a goal).

## 6. What acts on them, and the setpoint

**The setpoint, in words.** *The owner never has to ask for the same thing twice, and each question they bring is
answered on the first screen of the page they opened, without a query, a search or an agent.*

As goals of the page designer's system (proposed, all the owner's to set):

- `keeps asked-again at 0`: questions in state `repeated`, `findability` or `still asked`.
- `keeps unresolved-chains ≤ 2` a week.
- `keeps wayfinding at 0` a week.

S5, S6 and S8 are not goals: they are evidence shown with a proposal and with the goals' charts, and the reason a
proposal is made where it is.

**What acts: the page designer's proposals, through the Inbox**, the owner deciding each (nothing changes a page by
itself):

| Seen | Proposal |
|---|---|
| a question `repeated`, asked from page P | add a panel with that query to P (its component from the answer's shape), with a `says:` drafted from the answer |
| a question in `findability` | move its panel above the fold, or onto the page it was asked from, or add a link there |
| a question asked of an agent, with the agent's queries | the same as `repeated`, with the agent's query and its answer as the draft |
| a `still asked` question after a panel was accepted | the panel did not answer: rewrite its `says:`, change its component, or ask the owner (the one-tap question) |
| lost on paths through A to C, often | a link from A to C, or C's panel on A |
| wayfinding words naming a thing | a nav entry or a link to the page that shows it, or that page's title in the owner's words |
| a page never opened | retire it (shown as a success: a question no longer asked) |

Each proposal carries its evidence: the asks, with dates and the texts; the chain; the session turn. A proposal the
owner declines keeps its reason, and the signature or path is not proposed again without new asks.

**Rungs** (invariant 5): S1, S2, S5, S6, S8 are programs and rules from the start. S3 and S4 start as rules (word lists)
and stay so unless the rules miss too much; a narrow AI classifier is the step up, not the start. Only the drafting
of the fix is AI.

## 7. The smallest set to build first, and how we know in two weeks

**Build first:**

1. The two events, `ergostat.page.viewed` and `ergostat.query.ran`, with the signature.
2. The `questions` materialization and **S1** (asked again, with `findability`).
3. **S3**: agent queries in followed sessions added to `questions` (no turn classification yet: just the queries).
4. **S2**: rephrase chains in `visits`.
5. The one-tap question (section 8), sampled.

S4 to S8 wait until these have run for two weeks.

**How we know in two weeks** (one owner, a single-case design):

- **Days 1 to 7: baseline.** Recording on, the designer proposing nothing. The sensors count. At the end the owner
  gets one Inbox decision listing the questions S1 and S3 found (at most ten), each answered *yes, I keep needing
  this* / *no*. Their precision (yeses over all) is the sensor's validity. Below one half, the signature is wrong and
  is fixed before going on.
- **Days 8 to 14: intervention, staggered.** The designer proposes a panel for each confirmed question, one or two a
  day, so the acceptances fall on different days (a multiple baseline across questions; WWC standards ask for three
  or more such baselines). For each accepted question, compare asks a day before and after its own acceptance date.
- **It works if**: (a) at least half the flagged questions are confirmed; (b) at least three accepted panels; (c) the
  accepted questions' asks fall to zero (or near) after their own dates while the not-yet-accepted ones keep being
  asked (that contrast, not the overall trend, is the evidence: a general fall could be the owner working on
  something else); (d) the one-tap answers on pages with accepted panels are more often *yes* than before; (e) use of
  the pages (S6 visits) does not collapse, the counter-check.
- **It fails usefully if** the owner keeps asking the accepted questions: the panel exists but does not answer
  (encoding, or the wrong abstraction), which is itself what the next proposals act on.

Two weeks is short for anything finer; it is enough to validate S1 and S3 and to see the per-question contrast.

## 8. Human feedback worth asking for, at almost no cost

- **The one-tap glance question.** On a page the owner has been on for at least 5 seconds, a line at the foot of the
  first screen: *Did this page answer what you came for?* **yes** · **no** · **just looking**. Grey words, the accent
  only on hover (invariant 13): no modal, no chip. At most once per page per day, and at most three a day in all;
  never on a page the owner opened from the Inbox to answer a decision. A *no* opens one optional line, *what were you
  looking for?*, whose text is added to `questions` like a `!!make` comment. Each answer is an event
  (`ergostat.page.answered`, proposed), so it calibrates S6 (answered at a glance) and S5 (lost) against the owner's
  word. Ignoring it costs nothing and records nothing.
- **The weekly confirmation** (section 7): one Inbox decision a week, ten yes/no rows at most. It is a decision the
  owner answers on the page, as the Inbox's rule asks. It keeps the sensors honest and costs a minute.
- **Decline reasons** (page-designer §3), already proposed: one optional line. They are the richest feedback and
  free to give.
- **Choices over ratings.** Wherever a page change is proposed, show the before and after side by side and ask which
  reads better. Never ask for a score.
- **Not worth asking**: a questionnaire (SUS, NASA-TLX), a rating per panel, a think-aloud. They cost minutes per use
  and the owner is one person whose time is the scarce thing.

## 9. Pitfalls

- **Goodhart's law.** "When a measure becomes a target, it ceases to be a good measure" (Strathern's phrasing, 1997;
  [Goodhart's law](https://en.wikipedia.org/wiki/Goodhart%27s_law)). Manheim and Garrabrant
  ([*Categorizing Variants of Goodhart's Law*, 2018](https://arxiv.org/abs/1803.04585)) separate the ways it bites.
  Here: *asked again* falls to zero if the owner stops asking (stops using ergostat), or if the designer puts every
  query on a page (a page of fifty panels answers everything and nothing at a glance). Guards: use is a counter-check
  (S6); the page designer's lint caps a page at twelve panels and requires question 1 above the fold; the owner
  decides every change; and the sensors are evidence for proposals, never optimised by anything automatic.
- **Attention is not understanding.** Dwell, scrolls and hovers say where the eyes went, not what was understood
  (Kim et al. 2014: no single dwell threshold means satisfied). None of the sensors above uses dwell as a goal; S6
  uses absence of struggle, and only the owner's *yes* says understood.
- **Good abandonment.** A short visit is the goal, not a bounce. No sensor penalises it.
- **Exploration looks like confusion.** Iteration is how analysis goes (Battle and Heer). Count unresolved chains, not
  long ones; S5 never alone.
- **Building looks like asking.** Most of the owner's agent sessions build ergostat or a project; their queries test
  what is being built. S3 counts only queries of the project's data, and the weekly confirmation catches the rest.
- **N = 1 has no control group.** Everything is confounded with what the owner is doing that week. The
  per-question staggered contrast (section 7) is the defence; overall trends are not evidence.
- **The observer effect.** An owner who knows re-asking is counted may avoid re-asking. They are told, because the
  sensors are on their own pages and in their own record (invariant 9: nothing hidden); the confirmation question
  measures need, not behaviour, so it is not changed by knowing.
- **Privacy.** The events stay in the project's own record on the owner's machine, as every event does. Query texts
  and turns may hold names the owner would not publish: they go to an AI only inside the page designer's own drafts,
  under `ai-daily`, and only the questions it is drafting for. Recording is off unless turned on, and turning it off
  stops it at once. The record's usual rollup and forgetting apply to these events like any others.

## 10. Sources

- Battle, L. and Heer, J. (2019). Characterizing Exploratory Visual Analysis. *Computer Graphics Forum* 38(3).
  <https://idl.uw.edu/papers/exploratory-visual-analysis>
- Ceaparu, I., Lazar, J., Bessiere, K., Robinson, J. and Shneiderman, B. (2004). Determining Causes and Severity of
  End-User Frustration. *IJHCI* 17(3). <https://www.cs.umd.edu/users/ben/Ceaparu2004Determining.pdf>
- Chapelle, O., Joachims, T., Radlinski, F. and Yue, Y. (2012). Large Scale Validation and Analysis of Interleaved
  Search Evaluation. *ACM TOIS* 30. <https://www.microsoft.com/en-us/research/?p=162219>
- Christiano, P. et al. (2017). Deep Reinforcement Learning from Human Preferences. *NeurIPS*.
  <https://arxiv.org/abs/1706.03741>
- Consolvo, S. and Walker, M. (2003). Using the Experience Sampling Method to Evaluate Ubicomp Applications. *IEEE
  Pervasive Computing* 2(2). <https://doi.org/10.1109/MPRV.2003.1203750>
- Feild, H., Allan, J. and Jones, R. (2010). Predicting Searcher Frustration. *SIGIR*.
  <https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=918>
- Few, S. (2006). *Information Dashboard Design*. O'Reilly.
  <https://www.uxmatters.com/mt/archives/2007/04/book-review-information-dashboard-design.php>
- Fox, S., Karnawat, K., Mydland, M., Dumais, S. and White, T. (2005). Evaluating Implicit Measures to Improve Web
  Search. *ACM TOIS* 23(2).
  <https://www.microsoft.com/en-us/research/publication/evaluating-implicit-measures-improve-web-search/>
- Guo, H., Gomez, S., Ziemkiewicz, C. and Laidlaw, D. (2016). A Case Study Using Visualization Interaction Logs and
  Insight Metrics to Understand How Analysts Arrive at Insights. *TVCG* 22(1).
  <https://doi.org/10.1109/TVCG.2015.2467613>
- Gwizdka, J. and Spence, I. (2007). Implicit Measures of Lostness and Success in Web Navigation. *Interacting with
  Computers* 19(3). <https://eprints.rclis.org/13686/>
- Hassan, A., Jones, R. and Klinkner, K. (2010). Beyond DCG: User Behavior as a Predictor of a Successful Search.
  *WSDM*. <https://www.microsoft.com/en-us/research/publication/beyond-dcg-user-behavior-predictor-successful-search/>
- Hassan, A., Shi, X., Craswell, N. and Ramsey, B. (2013). Beyond Clicks: Query Reformulation as a Predictor of Search
  Satisfaction. *CIKM*. <https://microsoft.com/en-us/research/wp-content/uploads/2016/02/Hassan_CIKM13a.pdf>
- Kim, Y., Hassan, A., White, R. and Zitouni, I. (2014). Modeling Dwell Time to Predict Click-level Satisfaction.
  *WSDM*. <https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/KimWSDM2014.pdf>
- Kiseleva, J. et al. (2016). Understanding User Satisfaction with Intelligent Assistants. *CHIIR*.
  <https://jiepujiang.github.io/papers/chiir16_cortana.pdf>; and Predicting User Satisfaction with Intelligent
  Assistants. *SIGIR*.
  <https://www.microsoft.com/en-us/research/publication/predicting-user-satisfaction-intelligent-assistants/>
- Kratochwill, T. et al. (2010). *Single-Case Designs Technical Documentation*. What Works Clearinghouse.
  <https://files.eric.ed.gov/fulltext/ED510743.pdf>
- Larson, R. and Csikszentmihalyi, M. (1983). The Experience Sampling Method. *New Directions for Methodology of
  Social and Behavioral Science* 15.
- Li, J., Huffman, S. and Tokuda, A. (2009). Good Abandonment in Mobile and PC Internet Search. *SIGIR*.
  <https://research.google/pubs/good-abandonment-in-mobile-and-pc-internet-search/>
- Manheim, D. and Garrabrant, S. (2018). Categorizing Variants of Goodhart's Law. <https://arxiv.org/abs/1803.04585>
- Munzner, T. (2009). A Nested Model for Visualization Design and Validation. *TVCG* 15(6).
  <https://www.cs.ubc.ca/labs/imager/tr/2009/NestedModel/>
- North, C. (2006). Toward Measuring Visualization Insight. *IEEE CG&A* 26(3). <https://doi.org/10.1109/MCG.2006.70>
- Otter, M. and Johnson, H. (2000). Lost in hyperspace: metrics and mental models. *Interacting with Computers* 13(1).
  <https://www.scilit.net/publications/4b02c621b0ecb4971e09f1690ad608a8>
- Pirolli, P. and Card, S. (1999). Information Foraging. *Psychological Review* 106(4).
  <https://doi.org/10.1037/0033-295X.106.4.643>; and (2005) The sensemaking process and leverage points for analyst
  technology. *International Conference on Intelligence Analysis*.
- Rodden, K., Hutchinson, H. and Fu, X. (2010). Measuring the User Experience on a Large Scale (HEART). *CHI*.
  <https://research.google/pubs/pub36299/>
- Saraiya, P., North, C. and Duca, K. (2005). An Insight-Based Methodology for Evaluating Bioinformatics
  Visualizations. *TVCG* 11(4). <https://faculty.cc.gatech.edu/~john.stasko/8001/saraiya05.pdf>
- Smith, P. (1996). Towards a practical measure of hypertext usability. *Interacting with Computers* 8(4).
  <https://doi.org/10.1016/S0953-5438(97)83779-4>
- Wang, Z. et al. (2021). Contextual Rephrase Detection for Reducing Friction in Dialogue Systems. *EMNLP*.
  <https://aclanthology.org/2021.emnlp-main.143>
- Yue, Y. and Joachims, T. (2009). Interactively Optimizing Information Retrieval Systems as a Dueling Bandits
  Problem. *ICML*. <https://icml.cc/imls/conferences/2009/papers/346.pdf>
