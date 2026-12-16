# A catalog of model queries, tried on live research data

> 2026-12-16. A catalog and a verdict list: the questions a person exploring their research data asks, the model
> query that answers each one today, and whether it gives a reasonable result. Nothing in the language or the engine
> was changed. Every query here was run, one at a time, against three live instances, and timed.

The owner's premise: every question should be answered by one query. This file says, question by question, how
close the language is to that today.

## How it was made

**The three instances** (read-only; nothing was written to them):

| system | port | what it holds | the names the queries use |
|---|---|---|---|
| arxiv-research | 8981 | questions about ML papers: question, hypothesis, cell (a paper rated against a hypothesis), doc, paper, lead, source | goal `settle`, block `read-paper` (narrow AI), kind `question`, item `dropout-llm` (contested), kind `doc` |
| k8s-teams | 8978 | who is on which Kubernetes team: contributor, membership, team, kep, pr, account, area, truth | goal `contested` (stuck), block `rank`, kind `contributor`, item `deads2k`, kind `pr` |
| code-split | 8982 | how to split a code base into modules: question, hypothesis (a split), cell (a module rated against a split), lead, module, review | goal `none-contested` (stuck), block `propose-splits`, kind `question`, item `question/spec` (contested), kind `module` |

A query written once with `{mat}`, `{item}` and so on was run on each system with that system's names. A table
row shows it with arxiv's names (or the first system it runs on), and the **system** column says where it ran.

**Where the queries came from.** First the queries ergostat already has, then my own only for questions none of them
covers:

- **candidate**: `ergostat/modelquery/candidates.py`, the questions the page solver chooses among, by the kind of
  base query (system, goals, blocks, goal, item, block, materialization, and the since, progress, forecast and focus
  perspectives). All 96 were instantiated for real items, goals, blocks and kinds of the three systems and run: 288
  runs.
- **page** and **saved**: the 277 queries in `tests/model_algebra/goldens/saved.json` (the default pages in
  `ergostat/web/ui/src/lib/designs/current.json`, the presets, QUERYING.md's cookbook). 40 of them are other
  examples' models (`ergostat.yaml`, `landing.yaml`: sessions, tickets, commits...) and do not apply here. The other
  185 were run with `$slice`, `$item`, `$materialization`, `$agent` and the rest filled in for each system, as the
  page that holds each would fill them: 544 runs.
- **own**: written for this catalog where nothing above asks the question. Most of the research questions (verdicts,
  evidence, a person's team, a module split) and much of the cross-cutting analysis are own: **no candidate and no
  saved query asks a question about what the research found**. They ask about the model, its goals and agents, and
  one item at a time. That gap is itself the first finding.

The main tables below hold 135 questions (319 runs). The appendix has the mechanical result of all 832 candidate
and saved runs.

**Verdicts.**

- **good**: it answers the question clearly. An empty answer is good when empty is the truth (no sensor fails).
- **weak**: it runs but tells little, or is cluttered, misleading, or cut without saying so.
- **broken**: it errors, comes back empty when it should not, or gives a wrong answer. A query past the 10 s budget
  the server gives a request is broken (`busy: this request ran past 10 s`), and so is one that takes longer than that
  and still answers.

**Time** is the wall time of `GET /api/query` on the instance (window 7 days), the range over the systems it ran on.
**Rows** is the rows, nodes, series or events that came back, per system in the system column's order.

**Pictures.** Each graph, diagram and chart form was opened on the Query page (`/query?q=...&kind=...&window=7d`, 1280
wide, light) and looked at. Screenshots: `/private/tmp/claude-501/s/228137683527/scratchpad/catalog/*.png` (named in
the notes).

**One caveat on versions.** The three servers run different code. arxiv-research and k8s-teams started on 12-15 at
19:58; code-split restarted on 12-16 at 01:53, during this work. `writers` and `lineage` over more than one kind or
item landed on 12-16 (QUERYING.md, *Over a wider slice*), so they answer on code-split and refuse on the other two.
Those rows are judged on code-split, and say so. Restarting arxiv-research and k8s-teams should make them answer
there too; I did not restart them.

## Summary

| verdict | runs (question x system) | questions (worst system) |
|---|---|---|
| good | 225 | 90 |
| weak | 73 | 33 |
| broken | 21 | 12 |


## What's in here

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| What kinds of thing are there, how many of each, and in which states? | `all \| materializations \| drop internal \| where objects \| show name, title, by state, objects, open \| as table` | all three | good | 0.10-0.13 s | 7 / 8 / 6 | `open` counts a stateless kind's every item as open (cell: 794 of 794) | candidate system.glance |
| How many parts of each kind does the model have? | `all \| drop where internal \| count by kind \| as table` | all three | good | 0.00-0.02 s | 12 / 10 / 10 |  | own |
| Which fields does a kind of thing carry, and how varied are they? | `all \| materialization question \| fields \| as table` | all three | good | 0.04-0.26 s | 24 / 25 / 36 | type, distinct and empty for each field | own |
| What does a kind of thing look like (schema)? | `all \| materialization question \| as schema` | all three | good | 0.02-0.32 s | 25 / 26 / 37 |  | candidate materialization.schema; page materialization |
| How do the kinds of thing relate (the ERD)? | `all \| materializations \| drop internal \| associations \| as graph` | all three | good | 0.08-1.2 s | 7 / 8 / 6 | drawn: counts on the edges but not the role names (`weighs evidence for`); the roles are in `as table` (candidate system.associations). Screenshot erd-*.png | candidate system.relate |
| Which kind links to which, with cardinality and how many links? | `all \| materializations \| drop internal \| associations \| as table` | all three | good | 0.02-0.03 s | 10 / 9 / 8 |  | candidate system.associations |
| Which other kinds does this kind link to? | `all \| materialization question \| associations \| as table` | all three | good | 0.02-0.05 s | 4 / 5 / 5 |  | candidate materialization.associations |
| Which states can a kind be in, how full is each, how long do items stay? | `all \| materialization question \| states \| show items now, median stay, p90 stay \| as table` | all three | good | 0.04-3.7 s | 9 / 8 / 8 | stays are raw seconds in the API; the page formats them | candidate materialization.stays |
| What does each item of a kind say? | `all \| materialization cell \| items \| show id, its content \| first 20 \| as table` | arxiv, code | good | 0.10-0.21 s | 20 / 20 | arxiv: rating, quote, hypothesis, check; code-split: a related hypothesis comes back as a link object, which the page draws | own |
| What does each item of a kind say? | `all \| materialization membership \| items \| show id, its content \| first 20 \| as table` | k8s | weak | 0.91 s | 20 | list fields (`labels`: 30 PR numbers) crowd the row | own |
| What is a kind of thing, and how many does it hold? | `all \| materialization question \| materializations \| show name, title, id pattern, objects, not finished, system, description \| as document` | all three | good | 0.01-0.03 s | 1 / 1 / 1 |  | candidate materialization.head |
| How is a kind of thing defined? | `all \| materialization question \| definition \| as document` | all three | good | 0.00 s | 1 / 1 / 1 |  | candidate materialization.definition; page materialization |
| Which kinds of event make a kind's items? | `all \| materialization question \| kinds \| as table` | all three | good | 0.00-0.01 s | 10 / 10 / 6 |  | candidate materialization.kinds |
| Which separable parts (scopes) does the model fall into? | `all \| scopes \| as table` | all three | weak | 0.00 s | 25 / 42 / 32 | 25-42 rows, overlapping, columns of part lists: answers "how is it cut" but hard for a person to read | own |
| Which systems are inside the model? | `all \| systems \| show name, goals inside, inside \| as table` | all three | good | 0.00 s | 3 / 0 / 0 | none in k8s or code-split (flat models): an empty table, which is right | candidate system.inside |
| Which kinds are quiet in the window? | `all \| materializations \| drop internal \| show name, title, quiet \| where quiet \| as table` | all three | good | 0.01-0.04 s | 0 / 0 / 0 | empty on all three: nothing quiet, which is right | candidate system.quiet |

## Where things came from

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| Who writes each kind, and who reads it (the production chain)? | `all \| materializations \| drop internal \| writers \| as graph` | all three | broken; code weak | 0.00-0.91 s | error / error / 14 | errors on arxiv and k8s, whose servers started 12-15 19:58, before writers/lineage over a wider slice landed (12-16); answers on code-split (restarted 12-16 01:53). On code-split the graph is cluttered: every writer's lines bundle into `review`, and `ergostat` (lease bookkeeping) is drawn as a program. Screenshot writers-chain-code.png | saved (QUERYING.md); candidate none |
| Who writes this kind of thing? | `all \| materialization question \| writers \| as table` | all three | good | 0.20-1.3 s | 7 / 7 / 4 | writer, rung, event types, counts, fields set, why | own |
| Which writer set each field of this kind? | `all \| materialization question \| items \| lineage \| as table` | all three | broken; code good | 0.01-0.10 s | error / error / 43 | errors on arxiv and k8s, whose servers started 12-15 19:58, before writers/lineage over a wider slice landed (12-16); answers on code-split (restarted 12-16 01:53) | own |
| Who set each field of one item, from which event, and when? | `all \| item dropout-llm \| items \| lineage \| show field, value, set by, rung, event, when \| as table` | all three | good | 0.18-0.86 s | 25 / 26 / 37 |  | candidate item.lineage; QUERYING cookbook |
| Who set each field of one item, drawn? | `all \| item dropout-llm \| items \| lineage \| as graph` | all three | broken; code weak | 0.11-0.40 s | error / error / 20 | errors on arxiv and k8s, whose servers started 12-15 19:58, before writers/lineage over a wider slice landed (12-16); answers on code-split (restarted 12-16 01:53). code-split: runs and fields share one column and the edge numbers are unexplained. Screenshot lineage-item-code.png | own |
| What writes this item? | `all \| item dropout-llm \| items \| writers \| as table` | all three | good | 0.04-0.17 s | 7 / 7 / 4 |  | candidate item.writers |
| What caused this item (upstream)? | `all \| item dropout-llm \| items \| causes \| as table` | all three | weak | 0.16-0.67 s | 200 / 198 / 139 | 198-200 rows, almost all `a run of X`: the runs that started events, not the research steps that led to the item | own |
| What did this item cause (downstream)? | `all \| item dropout-llm \| items \| caused \| as table` | all three | weak | 0.09-2.2 s | 0 / 94 / 115 | arxiv: none for a question (its fold is read, nothing names it as `causedby`); k8s and code-split: lease bookkeeping runs | own |
| What is this item connected to, drawn? | `all \| item dropout-llm \| items \| neighbours \| as graph` | all three | broken | 0.16-0.54 s | 1 / 1 / 1 | draws one node, `item`, and no edges, though the answer says `the first 50 of 286`. `as table` is the working form. Screenshot neighbours-code.png | QUERYING cookbook |
| What is this item connected to? | `all \| item dropout-llm \| items \| neighbours \| as table` | all three | weak | 0.25-0.67 s | 50 / 50 / 50 | 50 rows of runs and leases; the related research items are buried | own |
| Which parts of the model did one item pass through? | `all \| item dropout-llm \| through \| show kind, name, way, start, end \| as table` | all three | weak | 0.03-0.15 s | 500 / 408 / 500 | 500 rows (cut, and said: `its latest 500 of 527`), mostly valve `acted on it`; the stocks it was present in are a `where way = 'present in'` away | candidate item.through (as spans) |
| What started this item (its first change)? | `all \| item dropout-llm \| changes \| first 3 \| show time, type, field, from, to, by \| as table` | all three | good; k8s broken | 0.02-0.12 s | 3 / 3 / 3 | k8s: `changes` keeps the latest 500 of 886, so `first 3` are clock ticks from mid-life, not the item's start. Better: `items \| spans \| first 1` | own |
| What started this item: its first state and who moved it there? | `all \| item dropout-llm \| items \| spans \| first 1 \| as table` | all three | good | 0.03-0.06 s | 1 / 1 / 1 | the first span carries `by`, `source` and `why` | own |
| What did this agent make, by kind? | `all \| block read-paper \| made \| show materialization, n \| as pivot` | all three | broken | 0.02-0.38 s | 400 / 0 / 20 | the cookbook's pivot does not count: 400 rows of `doc 1` (made-pivot-arxiv.png). k8s: empty (below) | QUERYING cookbook |
| What did this agent make, by kind (counted)? | `all \| block read-paper \| made \| count by materialization \| as table` | all three | good; k8s broken | 0.03-0.39 s | 2 / 0 / 3 | arxiv: 200 docs, 200 sessions (its newest 200 runs). k8s: `rank` ran 10,480 times and set every contributor's state, yet `made` is empty: its newest 200 runs caused nothing | candidate block.made, counted |
| Which parts of the model read this item now? | `all \| item dropout-llm \| items \| readers \| as table` | all three | good | 0.04-0.07 s | 7 / 4 / 14 |  | candidate item.readers |

## What happened over time

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| How many arrived and finished, step by step? | `all \| materialization question \| moved \| sum arrived, sum finished by time \| as series` | all three | good | 0.03-0.04 s | 2 / 2 / 2 | drawn over the 7-day window the 22 h of data are two bars at the right edge (arrived-finished-arxiv.png): the window, not the query | page presets; QUERYING cookbook |
| Which items moved most recently, and where to? | `all \| materialization question \| moved \| first 30 \| show time, item, from, to, event \| as table` | all three | good; k8s weak | 0.02-0.25 s | 30 / 30 / 30 | k8s: 28,560 moves, most of them `clock.tick` flipping people answered<->contested: true, but it buries real moves | own |
| When were questions settled? | `all \| materialization question \| moved \| where to = answered \| show time, item, from \| as table` | arxiv, code | good | 0.02 s | 9 / 29 |  | own |
| How many events arrived per kind, over time? | `all \| materializations \| drop internal \| events \| rate per minute by time, kind \| as series` | all three | weak | 0.03-0.04 s | 14 / 18 / 13 | 17 kinds stacked, `ergostat.lease.*` among them; spikes are unreadable at 7 days (events-rate-k8s.png) | own |
| Which events make a kind, and how fast? | `all \| materialization question \| events \| rate per minute by time, kind \| as series` | all three | good | 0.01-0.02 s | 9 / 9 / 5 |  | candidate materialization.events; page presets |
| How many items in each state, over time? | `all \| materialization doc \| states \| where not finished \| show items \| as series` | all three | good | 0.03-0.08 s | 2 / 2 / 3 | states-over-time-arxiv.png | candidate materialization.states-over-time |
| What happened in the last day? | `all \| since 1d \| as table` | all three | weak | 0.00 s | 153 / 131 / 137 | lists every part of the model (131-153 rows), with nothing about what happened | candidate since.what |
| When did things happen in the last day? | `all \| since 1d \| sum count by time, kind \| as time-chart` | all three | broken | 0.00 s | error / error / error | `count is not a reading of these parts`: the candidate's steps do not parse against parts | candidate since.when |
| Where were the goals a day ago, and where now? | `all \| since 1d \| progress \| show goal, state, setpoint, toward \| as table` | all three | good | 0.09-0.12 s | 5 / 7 / 9 |  | candidate since.goals-then |
| One item's history: every change | `all \| item dropout-llm \| changes \| show time, type, field, from, to, by \| as table` | all three | good; k8s weak | 0.05-0.17 s | 319 / 500 / 486 | k8s: cut at the latest 500 of 886, said in the notes | candidate item.record |
| One item's history, drawn on a time line | `all \| item dropout-llm \| changes \| as spans` | all three | weak | 0.03-0.11 s | 319 / 500 / 442 | 486 changes drawn as tick marks on one line, no labels (item-life-code.png) | candidate item.life |
| One item's states as spans | `all \| item dropout-llm \| items \| spans \| as table` | all three | good | 0.05-0.08 s | 7 / 28 / 33 | each state with what moved it and why | page presets |
| How did its blocks' runs end, over time? | `all \| blocks \| runs \| count by time, outcome \| as time-chart` | all three | weak | 0.10-0.12 s | 1 / 2 / 2 | counted over the 500 newest runs of 850-1,608 (said) | candidate system.runs-by-outcome; page overview |
| Runs per block over time | `all \| blocks \| runs \| count by time, block \| as series` | all three | weak | 0.11-0.12 s | 7 / 6 / 7 | same 500-run cut; runs-by-block-code.png | own |
| How have one item's numbers changed? | `all \| item dropout-llm \| items \| numbers \| as series` | all three | good | 0.01-0.03 s | 11 / 7 / 13 |  | candidate item.numbers |

## What's stuck or slow

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| Are the goals met? | `all \| goals \| show name, state, keeps, value, unit, how far, why \| as table` | all three | good | 0.10-0.13 s | 5 / 7 / 9 |  | candidate system.goals; saved |
| Which goals are stuck, and where does each loop stop? | `all \| goals \| where state = stuck \| show name, keeps, value, stuck at, why \| as table` | all three | good | 0.00-0.02 s | 0 / 1 / 1 | arxiv: none stuck (empty, right) | own |
| Which goals need attention? | `all \| goals \| attention \| where group != waiting \| as table` | all three | good | 0.00 s | 0 / 2 / 6 |  | candidate goals.attention; page goals |
| Where does a goal's loop stop, step by step? | `all \| goal settle \| steps \| as table` | all three | good | 0.00 s | 0 / 1 / 1 | empty while the goal is met (arxiv `settle`) | candidate goal.steps |
| Why is a goal off? | `all \| goal settle \| show root, who acts, how, holds, root evidence \| as document` | all three | good | 0.00-0.01 s | 1 / 1 / 1 |  | candidate goal.cause |
| Which items have waited longest in their state? | `all \| materialization doc \| items \| show state, entered \| sort entered \| first 15 \| as table` | all three | weak | 0.02 s | 15 / 15 / 15 | finished items (not-relevant papers, credited PRs) sort first: needs `where not finished`, which items cannot say | own |
| How long did items take, spread? | `all \| materialization doc \| items \| show took \| as distribution` | all three | weak | 0.01-0.08 s | 10 / 10 / 10 | silently reads 500 items of 794-1,012 (`n: 500`, no note); dist-took-arxiv.png | own |
| Which items took longer than a day? | `all \| materialization doc \| items \| where took > 1d \| show state, took \| sort -took \| first 20 \| as table` | all three | good | 0.02-0.05 s | 0 / 0 / 0 | none: the record is 22 h long (right) | own |
| What blocks this item from moving on? | `all \| item dropout-llm \| items \| blocking \| as table` | all three | good | 0.01-0.09 s | 0 / 1 / 1 | arxiv: none (the question is finished) | page item |
| Why isn't this item done? | `all \| item dropout-llm \| items \| show waiting, next, why, evidence \| where waiting \| as document` | all three | good | 0.01-0.02 s | 0 / 0 / 1 | empty where the item waits on nothing | candidate item.why |
| Which sensors fail to read? | `all \| where kind = sensor \| show health, failing, last read \| where failing \| as table` | all three | good | 0.01-0.02 s | 0 / 0 / 0 | empty: every sensor reads (right) | QUERYING cookbook |
| Which runs failed, and why? | `all \| blocks \| runs \| where outcome = failed \| show block, started, error, item \| sort -started \| first 20 \| as table` | all three | weak | 0.09-0.12 s | 0 / 15 / 0 | searches only the newest 500 runs; k8s's 15 `tick exited 1` show, older failures could not | QUERYING cookbook |
| Which blocks stand out now? | `all \| blocks \| show exception, exception why \| where exception \| as table` | all three | good | 0.00 s | 0 / 0 / 0 | empty on all three (right) | QUERYING cookbook; candidate blocks.standing-out |
| Which loops are off, drawn? | `all \| focus on (all \| goals stuck) \| as control` | all three | good | 0.00-0.01 s | 0 / 9 / 31 | code-split: 31 nodes, readable (focus-code.png); arxiv: nothing stuck, empty | candidate focus.loops |
| Which goals are stuck, drawn as their loops? | `all \| goals stuck \| loops \| as control` | all three | good | 0.00-0.01 s | 0 / 9 / 21 | the page says `loops (a listing) is feedback now`, though it draws; stuck-loops-code.png | own |
| How does one item's time compare with its peers'? | `all \| item dropout-llm \| items \| compare \| as table` | all three | good | 0.01-0.08 s | 3 / 6 / 4 |  | candidate item.compare |
| Where does one item stand out among its peers? | `all \| item dropout-llm \| items \| placed \| first 3 \| as table` | all three | good; code weak | 0.01-0.18 s | 3 / 3 / 0 | code-split: empty for a contested question | candidate item.stands-out |
| What waits for me to decide? | `all \| inbox \| where state = waiting \| sort asked \| as decisions` | all three | good | 0.05-0.80 s | 1 / 1 / 1 |  | candidate system.decisions; page presets |

## What the research found

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| What is each question's verdict: leader, runner-up, margin? | `all \| materialization question \| items \| show question, state, leader, runner, margin, gap \| sort margin \| as table` | arxiv | good | 0.02 s | 7 |  | own |
| Which questions are contested, and how close? | `all \| materialization question \| items \| where state = contested \| show question, leader, runner, margin, docs_seen \| as table` | arxiv | good | 0.06 s | 2 |  | own |
| Which hypotheses answer a question, and how does each score? | `all \| materialization hypothesis \| items \| where question = dropout-llm \| show hypothesis, says, tested, inconsistency, leading \| sort inconsistency \| as table` | arxiv | good | 0.03 s | 4 |  | own |
| What is the evidence for and against each hypothesis? | `all \| materialization cell \| items \| where question = dropout-llm \| count by hypothesis, rating \| as table` | arxiv | good | 0.05 s | 12 | `as pivot` refuses `count by A, B` ("as pivot reads its hierarchy from show") until `show hypothesis, rating, count` is added; pivot-cells-arxiv.png | own |
| Which quotes support the leading hypothesis? | `all \| materialization cell \| items \| where question = dropout-llm and hypothesis = repeated-data \| show rating, paper, quote \| as table` | arxiv | good | 0.08 s | 6 |  | own |
| Which cells quote a phrase? | `all \| materialization cell \| items \| where quote ~ '*dropout*' \| show question, hypothesis, quote \| as table` | arxiv | good | 0.13 s | 16 |  | own |
| Which papers matter most to a question? | `all \| materialization doc \| items \| where question = long-context and relevant \| show title, published, hits, finding \| sort -hits \| first 20 \| as table` | arxiv | good | 0.06 s | 20 |  | own |
| How many papers per question, by screening state? | `all \| materialization doc \| items \| count by question, state \| as table` | arxiv | good | 0.03 s | 31 |  | own |
| Which searches served each question, and are they exhausted? | `all \| materialization lead \| items \| count by question, state \| as table` | arxiv | good | 0.01 s | 14 |  | own |
| A question's hypotheses and their evidence, through relations | `all \| item dropout-llm \| items \| follow cells \| show id, its content \| first 20 \| as table` | arxiv | good | 0.10 s | 20 | each cell's hypothesis, paper title, rating and quote, the related ends as links | own |
| Which team does each contested person lead to, and how close? | `all \| materialization contributor \| items \| where state = contested \| show leader, runner, margin, evidence_n \| sort margin \| first 20 \| as table` | k8s | good | 0.17 s | 20 | a finding about the data: `contested` holds people with margins up to 1.49 (deads2k 0.955), so the state is not the margin | own |
| What is one person's team, and the evidence? | `all \| item deads2k \| items \| show leader, runner, margin, evidence_n, kep_team, prs, keps \| as document` | k8s | good | 0.12 s | 1 |  | own |
| Which teams is one person on, ranked, and by which evidence? | `all \| item deads2k \| items \| follow memberships \| show team, rank, support, inconsistency, cells \| sort rank \| as table` | k8s | good | 0.02 s | 10 | `cells` says the evidence in words: `kep-reviewer 2.163, label 1.692` | own |
| Who is on a team, strongest first? | `all \| materialization membership \| items \| where team = sig-node and rank = 1 \| show person, support \| sort -support \| first 20 \| as table` | k8s | good | 0.07 s | 20 |  | own |
| How many people lead to each team? | `all \| materialization contributor \| items \| count by leader \| sort -count \| as bars` | k8s | good | 0.06 s | 23 | bars-leader-k8s.png; shows a `sig-xyz` team, a data finding | own |
| Which team owns each code area? | `all \| materialization area \| items \| show owner, team \| sort owner \| as table` | k8s | good | 0.01 s | 75 |  | own |
| Which teams hold the most PRs? | `all \| materialization team \| items \| show team, prs, contributors \| sort -prs \| as table` | k8s | weak | 0.01 s | 24 | `contributors` is a list of hundreds of logins in one cell | own |
| What is each split question's verdict? | `all \| materialization question \| items \| show question, leader, runner_up, margin, state \| sort margin \| as table` | code | good | 0.01 s | 4 |  | own |
| What does each question's leader say, against the runner-up? | `all \| materialization question \| items \| show leading.says, leading.score, runner_up.score, margin \| as table` | code | good | 0.07 s | 4 | through to-one relations; `leader.says` fails (the relation is `leading`), and the error says so | own |
| How do a question's splits rank? | `all \| materialization hypothesis \| items \| where question = question/spec \| show rule, rank, score, inconsistency, says \| sort rank \| as table` | code | good | 0.01 s | 3 |  | own |
| Which modules fall on each side of the leading split? | `all \| materialization cell \| items \| where hypothesis = hypothesis/spec/mincut \| show module, side, rating \| sort side \| as table` | code | good | 0.02 s | 52 |  | own |
| How many modules on each side, by rating? | `all \| materialization cell \| items \| where hypothesis = hypothesis/spec/mincut \| count by side, rating \| as table` | code | good | 0.01 s | 7 |  | own |

## Drill-down

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| What is this item, and where is it now? | `all \| item dropout-llm \| items \| show id, materialization, name, state, entered, first, latest, last, runs n, cost \| as document` | all three | good | 0.03-0.06 s | 1 / 1 / 1 |  | candidate item.head |
| What are its fields? | `all \| item dropout-llm \| items \| fields \| as document` | all three | good | 0.02-0.13 s | 1 / 1 / 1 |  | candidate item.what; page item |
| Which items is it linked to? | `all \| item dropout-llm \| items \| associations \| as table` | all three | good | 0.03-0.08 s | 36 / 24 / 38 |  | candidate item.related |
| Which items is it linked to (every relation, either way)? | `all \| item dropout-llm \| items \| relations \| as table` | all three | weak | 0.06-0.09 s | 86 / 23 / 187 | 86-187 rows with `name` and `title` mostly empty: who the other end is takes a click | page presets |
| Two hops: question, cells, the papers they rate | `all \| item dropout-llm \| items \| follow cells \| follow of_paper \| show title, published \| as table` | arxiv | good | 0.09 s | 6 |  | own |
| Two hops: person, memberships, the teams | `all \| item deads2k \| items \| follow memberships \| follow on_team \| show id, prs \| as table` | k8s | good | 0.08 s | 10 | `follow membership` (the kind's name) fails; the relation is `memberships`, and the error lists them | own |
| Two hops: question, its splits, their cells | `all \| item question/spec \| items \| follow candidates \| follow cells \| count by rating \| as table` | code | good | 0.02 s | 5 |  | own |
| Filter by a field: PRs in one area | `all \| materialization pr \| items \| where area = 'pkg/scheduler' \| show author, at, state \| sort -at \| first 20 \| as table` | k8s | good | 0.08 s | 20 |  | own |
| Filter by a number: modules over 500 lines | `all \| materialization module \| items \| where lines > 500 \| show lines, calls, state \| sort -lines \| as table` | code | good | 0.05 s | 122 |  | own |
| A related item's field through a to-one relation | `all \| materialization cell \| items \| show rating, of_paper.title \| first 10 \| as table` | arxiv | good | 0.06 s | 10 |  | own |
| A related item's field through a to-one relation | `all \| materialization pr \| items \| show author, author.leader \| first 10 \| as table` | k8s | good | 0.19 s | 10 |  | own |
| Items of a kind in a chosen state | `all \| materialization question \| items \| where state = contested \| show id, name, state, entered, last \| as table` | all three | good; k8s broken | 0.02-0.05 s | 2 / 500 / 1 | k8s: 547 contested people come back as 500 rows with `total: 500`: cut silently. Even `first 1000` returns 500 (total 547) | candidate materialization.items |
| One item's work log | `all \| item dropout-llm \| items \| with runs \| with sessions \| events \| as log` | all three | weak | 0.05-0.16 s | 200 / 200 / 200 | 200 of 648 events, leases and ticks first | candidate item.work-log |
| Where is one item in its process? | `all \| item dropout-llm \| as process` | all three | good | 0.10-0.24 s | 7 / 7 / 9 | the item's own path in ink (item-process-arxiv.png) | candidate item.where; page item |
| One item's id names two items | `all \| item question/spec \| items \| show materialization, state \| as table` | code | weak | 0.01 s | 1 | code-split's question and review share the id `question/spec`; `item` silently picks the question, and nothing says the review exists | own |

## Cross-cutting analysis

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| Count by a field: PRs per area | `all \| materialization pr \| items \| count by area \| sort -count \| first 15 \| as bars` | k8s | good | 0.08 s | 15 |  | own |
| Count by a field: cells per rating | `all \| materialization cell \| items \| count by rating \| as bars` | arxiv, code | good | 0.02-0.06 s | 7 / 5 |  | own |
| Count by a field through a relation | `all \| materialization cell \| items \| count by rates.hypothesis \| as table` | arxiv | good | 0.02 s | 28 |  | own |
| Count by a list field: PRs per SIG | `all \| materialization pr \| items \| count by sigs \| sort -count \| first 10 \| as table` | k8s | weak | 0.03 s | 10 | groups by the whole list as text (`["sig-scheduling","sig-testing"]`), not by each SIG | own |
| Distribution of a number: module size | `all \| materialization module \| items \| show lines \| as distribution` | code | weak | 0.03 s | 10 | reads 500 of 794 modules, says `n: 500` and nothing more (dist-lines-code.png) | own |
| Distribution of a number: margins | `all \| materialization contributor \| items \| show margin \| as distribution` | k8s | weak | 0.04 s | 10 | 500 of 902 people, silently | own |
| Two numbers against each other (scatter) | `all \| materialization module \| items \| show lines, calls \| as points` | code | weak | 0.03 s | 1 | 500 of 794 points, silently; points-code.png | own |
| Two numbers against each other (scatter) | `all \| materialization contributor \| items \| show evidence_n, margin \| as points` | k8s | weak | 0.07 s | 1 | 500 of 902 points, silently: the x axis stops at 38 though deads2k has 108; no y label (points-k8s.png) | own |
| Two numbers against each other (scatter) | `all \| materialization question \| items \| show docs_seen, margin \| as points` | arxiv | good | 0.02 s | 1 |  | own |
| Pivot: ratings by question | `all \| materialization cell \| items \| count by question, rating \| show question, rating, count \| as pivot` | arxiv, code | good | 0.02 s | 42 / 16 |  | own |
| Compare groups: count, mean and median by state | `all \| materialization contributor \| items \| count, mean margin, p50 evidence_n by state \| as table` | k8s | good | 0.09 s | 3 |  | own |
| Top authors by PRs | `all \| materialization pr \| items \| count by author \| sort -count \| first 10 \| as table` | k8s | good | 0.04 s | 10 |  | own |
| Runs, cost and p90 time per block | `all \| blocks \| runs \| count, sum cost, p90 took by block \| sort -count \| as table` | all three | weak | 0.10-0.13 s | 7 / 6 / 7 | over the newest 500 runs (said): counts are not the window's | QUERYING cookbook |
| Which blocks ran most, and how long did they take? | `all \| blocks ran \| show name, runs in window, failed in window, took p50, took p90, cost in window \| sort -runs in window \| first 8 \| as table` | all three | good; k8s weak | 0.25-2.2 s | 7 / 8 / 7 | k8s: 2.2 s | candidate system.blocks-ran; page overview |

## The control system

| question | query | system | verdict | time | rows | note | from |
|---|---|---|---|---|---|---|---|
| Every control loop, drawn | `all \| as control` | all three | weak | 0.03-0.04 s | 44 / 74 / 73 | arxiv: readable top-down but long; k8s: 74 nodes unreadable at 1280, sensors print their SQL inside the blocks (control-*.png) | saved |
| The stocks and flows, drawn | `all \| as dynamics` | all three | good; code weak | 0.09-0.10 s | 62 / 58 / 66 | arxiv readable; code-split crowded with `unexplained` flows and crossing lines (dynamics-*.png) | candidate system.dynamics-legend; page diagrams |
| The process map: items moving through states | `all \| as process` | all three | weak; k8s broken | 0.57-10.3 s | 43 / error / 27 | nodes are kinds of event, lease bookkeeping among them, text tiny at 1280; with the page's default 1 h window only the scheduler shows. k8s: `busy: ran past 10 s` | candidate (item.where at system level); QUERYING |
| How do a kind's items move from state to state? | `all \| materialization question \| moves \| as graph` | all three | good | 0.02-0.14 s | 9 / 8 / 8 | moves-k8s.png: counts on each edge, items now in each state | candidate materialization.moves |
| One goal's loop, drawn | `all \| goal settle \| as control` | all three | good | 0.01 s | 13 / 9 / 21 | goal-control-k8s.png: a textbook loop, `stops here: never ran` in red | page goal |
| What makes up a goal's loop, and who fills each role? | `all \| goal settle \| parts \| as table` | all three | good | 0.00 s | 2 / 2 / 2 |  | candidate goal.parts |
| A goal's setpoint and measure over time | `all \| goal settle \| show r, y, u \| as series` | all three | good | 0.03-0.14 s | 3 / 3 / 3 | goal-ryu-k8s.png | candidate goal.off |
| The feedback loops | `all \| loops \| as table` | all three | good | 0.00-0.01 s | 3 / 4 / 12 |  | candidate system.feedback (as `feedback`) |
| Agents by rung, and how much each ran | `all \| blocks \| drop where internal \| show rung, name, runs in window \| as pivot` | all three | good | 0.00 s | 12 / 19 / 20 |  | QUERYING cookbook |
| Who fills each role, at which rung, and is it busy? | `all \| blocks \| show name, agent, rung, roles, now, busy, waiting, cost in window \| sort agent, name \| as table` | all three | good; k8s weak | 0.46-2.5 s | 12 / 19 / 20 | k8s: 2.5 s | candidate blocks.roster |
| Who is this agent, at which rung, and what does it serve? | `all \| block read-paper \| show name, rung, agent, agent says, busy, waiting, system, serves, about \| as document` | all three | good; k8s broken | 0.29-11.7 s | 1 / 1 / 1 | k8s `rank`: 11.7 s, past the 10 s budget other requests get | candidate block.head; page agent |
| How is this agent defined? | `all \| block read-paper \| show definition, defined at \| as document` | all three | good; k8s broken | 0.01-12.1 s | 1 / 1 / 1 | k8s `rank`: 12 s | candidate block.definition; page agent |
| Which runs did an agent do, and how did they end? | `all \| block read-paper \| runs \| as table` | all three | good | 0.06-0.08 s | 200 / 200 / 123 |  | candidate block.runs |
| Sensors: what each measures and reads now | `all \| where kind = sensor \| drop where internal \| show measures, latest, health \| as table` | all three | good | 0.02-0.07 s | 39 / 27 / 25 |  | own |
| Valves: how open each is | `all \| where kind = valve \| show position, openings, flow \| as table` | all three | weak | 0.06-2.0 s | 11 / 6 / 13 | `position` empty and `openings` 0 for every valve though the blocks ran thousands of times | own |
| What does each block cost? | `all \| blocks \| show cost in window, tokens in window, runs in window \| sort -cost in window \| as table` | all three | good | 0.02-1.5 s | 12 / 19 / 20 |  | QUERYING cookbook |
| What did it cost over the window? | `all \| costs \| as series` | all three | good; k8s weak | 0.04-3.1 s | 1 / 1 / 1 | k8s: 3 s | candidate system.spend; page overview |
| How much of the AI cap is spent? | `all \| budgets \| show name, spent, cap \| as stat` | all three | good | 0.00 s | 1 / 0 / 0 | only arxiv declares a budget | candidate system.budgets |
| Which loop does an agent act in? | `all \| block read-paper \| loops \| as control` | all three | good | 0.01 s | 18 / 13 / 26 |  | candidate block.loop |

## The 10 worst problems

Ranked by how much each hurts a person exploring their research data.

1. **Items are cut at 500, silently, and the total says 500.** `items` with no `first` returns at most 500 rows and
   reports `total: 500`; `first 1000` still returns 500 (with `total: 547`). A distribution and a scatter read 500
   items and say only `n: 500`. Every kind here but the question passes 500: 547 contested people, 902 contributors,
   1,012 PRs, 1,789 memberships, 794 cells, 794 modules, 969 leads. The scatter of evidence against margin stops at 38
   pieces of evidence, though deads2k has 108. A person reading a table, a histogram or a scatter has no way to know
   that a third of the data is missing. (QUERYING.md says `first N` takes up to 5000, and aggregations read the whole
   item index: they do; the rows do not.)
2. **"Who made this, and from what?" fails across a kind.** `writers` and `lineage` over a kind, or over every kind,
   refuse on two of the three live servers (old code); on the third, the production-chain graph bundles every writer's
   lines into one node, and draws ergostat's lease bookkeeping as a program. One item's `lineage` answers well as a
   table; drawn, it mixes runs and fields in one column.
3. **`neighbours | as graph` draws nothing.** On all three it draws one node, `item`, and no edges, while the
   answer's notes say `the first 50 of 286`. The cookbook's picture of "what it touched" is empty. `as table` answers.
4. **Bookkeeping drowns the research.** `causes` is 200 rows of `a run of X`; `caused` and the work log are mostly
   `ergostat.lease.taken`/`ended`; `neighbours` is runs and leases; the events-per-kind chart stacks lease events among
   17 kinds; the process map's nodes are kinds of event, leases among them; k8s's moves are 28,560 clock-tick flips of
   people between answered and contested. What a person wants (the papers and cells that settled a question) is there,
   but under the plumbing, and no step leaves the plumbing out.
5. **k8s-teams is too slow for its size.** `all | as process` and `materializations drawn` stop at the 10 s budget
   (`busy`); one agent's page head and definition take 11.7 and 12 s; costs take 3 s; the roster 2.5 s. arxiv and
   code-split answer the same queries in well under a second.
6. **One item's history loses its start.** `changes` keeps an item's latest 500 changes, so on a long-lived item
   (deads2k: 886) `changes | first 3` gives mid-life clock ticks, not how it began. And `changes` refuses more than one
   item, so "which questions' leader changed today?" has no query.
7. **No arithmetic or comparison between fields, dates or list elements.** `where leader != kep_team` compares
   with the text `kep_team`; `show support / inconsistency` is refused; `where published > '2026-06-01'` is refused
   (a date held as text); `count by sigs` groups by the whole list (`["sig-scheduling","sig-testing"]`), not by each
   SIG. These are the everyday questions of research analysis.
8. **`made` misses the block that made every verdict.** On k8s, `rank` ran 10,480 times and set every contributor's
   state (lineage says so), yet `all | block rank | made` is empty: it reads the newest 200 runs, which caused
   nothing. And the cookbook's `made | show materialization, n | as pivot` does not count: it draws 400 rows of
   `doc 1` (`count by materialization` does count).
9. **The whole-model drawings do not read at 1280.** `all | as control` on k8s is 74 nodes of tiny text, with each
   sensor's SQL printed inside its block; `all | as process` is a map of kinds of event, too small to read, and at the
   page's default 1 h window it shows only the scheduler. `all | as dynamics` reads on arxiv but is crowded on
   code-split.
10. **Broken or empty default questions.** The solver's candidate `since.when` (`sum count by time, kind`) errors on
    every system; `since.what` lists the model's parts, not what happened; `goals | systems` (candidate `goals.inside`)
    is empty on all three, since `goals` has already narrowed the slice to goals; three `part-*` page queries ask `as document` of a goal's two or three blocks and
    error. And a small trap: code-split's question and review share the id `question/spec`, and `item question/spec`
    silently picks the question.

Smaller ones: `count by A, B | as pivot` is refused until a `show` repeats the columns; `runs` aggregates read the
newest 500 runs (said, but a window's count is not what comes back); every valve reports `position` empty and 0
openings though its block ran thousands of times; `follow` takes the relation's name (`memberships`), not the kind's
(`membership`), which the error does say.

## Questions no query can answer today

1. **All of a kind's items, in rows**, past 500 (problem 1).
2. **A comparison of two fields of one item**: does the team a person's evidence leads to match their KEP team?
3. **A number worked out from fields**: support over inconsistency, a share, a difference of scores.
4. **A date held as text, bucketed or compared**: papers per year of publication, papers since June.
5. **A count by each element of a list**: PRs per SIG, papers per lead that found them.
6. **The top N within each group**: the three strongest members of each team.
7. **What changed across a kind**: which verdicts (`leader`, `margin`) changed in the last day, over every question.
8. **What is not linked**: papers no cell rates, hypotheses with no evidence, modules no lead wants (`where not
   cells` is refused: a relation is not a column of items).
9. **A count of an item's related items as a column**: each hypothesis with its number of cells.
10. **What would change a verdict**: the evidence a contested question's margin rests on most, ranked by how much
    removing it would move the margin. The cells are there; the question is not a query.
11. **Across instances**: the three systems are three servers; no query reads two.
12. **What happened in a window, in words**: `since 1d` keeps the parts; there is no "what happened" listing
    across kinds (the events log is the nearest, and it is raw events).

## The test

`tests/test_query_catalog_live.py` runs every **good** run above against the live ports, skipped unless
`ERGOSTAT_CATALOG_LIVE=1`. Each must not error, and each that answered rows here must answer some again, so a
regression shows. It asks one query at a time.

```
ERGOSTAT_CATALOG_LIVE=1 uv run python -m pytest -q tests/test_query_catalog_live.py
```

Ports default to 8981 (arxiv-research), 8978 (k8s-teams) and 8982 (code-split); `ERGOSTAT_CATALOG_PORTS=a,k,c`
changes them.


## Appendix A: every candidate, run

Each of `candidates.py`'s questions, instantiated for each system: the shape and size of the answer, and its time. `0` is an empty answer; most are empty because the thing asked about is not there (no AI resident, no ladder, no daemon, a met goal's steps).

| candidate | question | arxiv | k8s | code |
|---|---|---|---|---|
| system.goals | Are its goals met? | table 5 (0.11 s) | table 7 (0.10 s) | table 9 (0.13 s) |
| system.decisions | What waits for me to decide? | table 1 (0.05 s) | table 1 (0.05 s) | table 1 (0.80 s) |
| system.health | Is anything alarming or failing? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| system.glance | What does it hold now, by materialization? | table 7 (0.11 s) | table 8 (0.13 s) | table 6 (0.10 s) |
| system.inside | Which systems are inside it? | table 3 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| system.spend | What does it cost over the window? | series 1 (0.04 s) | series 1 (3.07 s) | series 1 (0.04 s) |
| system.budgets | How much of its AI cap is spent? | table 1 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| system.consumers | What consumed the most? | table 6 (0.03 s) | table 8 (3.01 s) | table 7 (0.03 s) |
| system.flows-of | How do its stocks and flows connect? | dynamics 62 (0.09 s) | dynamics 58 (0.13 s) | dynamics 66 (0.09 s) |
| system.dynamics-legend | How is it built, stock by flow? | dynamics 62 (0.09 s) | dynamics 58 (0.09 s) | dynamics 66 (0.08 s) |
| system.stocks | Where are its stocks heading? | series 20 (0.01 s) | series 19 (0.01 s) | series 11 (0.01 s) |
| system.flows | How fast do its flows run? | series 19 (0.01 s) | series 9 (0.00 s) | series 14 (0.01 s) |
| system.runs-by-outcome | How did its blocks' runs end, over time? | series 1 (0.12 s) | series 2 (0.12 s) | series 2 (0.10 s) |
| system.blocks-ran | Which blocks ran most, and how long did they take? | table 7 (0.27 s) | table 8 (2.19 s) | table 7 (0.25 s) |
| system.feedback | Which feedback loops does it close? | table 3 (0.00 s) | table 4 (0.00 s) | table 12 (0.00 s) |
| system.materializations | Which materializations are drawn, and how big are they? | table 6 (0.37 s) | table 9 (9.72 s) | table 7 (0.81 s) |
| system.relate | How do its materializations relate? | graph 7 (0.07 s) | graph 8 (0.10 s) | graph 6 (0.06 s) |
| system.associations | Which materialization links to which? | table 10 (0.02 s) | table 9 (0.03 s) | table 8 (0.02 s) |
| system.quiet | Which materializations saw nothing in the window? | table 0 (0.02 s) | table 0 (0.04 s) | table 0 (0.01 s) |
| goals.attention | Which goals need attention, and where are they stuck? | table 0 (0.00 s) | table 2 (0.00 s) | table 6 (0.00 s) |
| goals.inside | Which systems hold them? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| goals.quiet | Which systems are quiet? | table 0 (0.01 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| blocks.standing-out | Which failed their last run? | table 0 (0.00 s) | table 0 (0.02 s) | table 0 (0.00 s) |
| blocks.roster | Who fills each role, at which rung, and is it busy? | table 12 (0.46 s) | table 19 (2.54 s) | table 20 (0.54 s) |
| blocks.daemons | Which daemons run, and are they up? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| goal.head | What is it, and is it met? | document 1 (0.00 s) | document 1 (0.00 s) | document 1 (0.00 s) |
| goal.off | Is it off now, and since when? | series 2 (0.00 s) | series 2 (0.00 s) | series 2 (0.00 s) |
| goal.acted | What acted on it, and when? | table 274 (0.16 s) | table 0 (0.11 s) | table 200 (0.07 s) |
| goal.parts | What makes up its loop, and who fills each role? | table 2 (0.00 s) | table 2 (0.00 s) | table 2 (0.00 s) |
| goal.cause | Why is it off? | document 1 (0.00 s) | document 1 (0.00 s) | document 1 (0.01 s) |
| goal.steps | Where does its loop stop, step by step? | table 0 (0.00 s) | table 1 (0.00 s) | table 1 (0.00 s) |
| goal.items | Which items does it count, and why are they not done? | table 0 (0.00 s) | table 0 (0.00 s) | table 1 (0.03 s) |
| goal.runs-of-look | Which runs touched the chosen item? | table 0 (0.08 s) | table 0 (0.04 s) | table 55 (0.05 s) |
| goal.events-of-look | What happened to the chosen item? | log 200 (0.09 s) | log 200 (0.14 s) | log 200 (0.09 s) |
| goal.funnel | How have its changes gone so far? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| goal.acting | Which agents act on it? | table 3 (0.02 s) | table 2 (0.02 s) | table 3 (0.02 s) |
| goal.feedback | Which feedback loops is it in? | table 0 (0.00 s) | table 0 (0.00 s) | table 8 (0.00 s) |
| goal.control | How is it controlled, and how well? | document 1 (0.01 s) | document 1 (0.01 s) | document 1 (0.00 s) |
| goal.proposals | What is proposed for its loop? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| goal.decisions | What has its controller decided? | table 2 (0.00 s) | table 1 (0.00 s) | table 2 (0.00 s) |
| item.head | What is it, and where is it now? | document 1 (0.03 s) | document 1 (0.06 s) | document 1 (0.06 s) |
| item.what | What are its fields? | document 1 (0.02 s) | document 1 (0.13 s) | document 1 (0.04 s) |
| item.stands-out | Where does it stand out among its peers? | table 3 (0.01 s) | table 3 (0.18 s) | table 0 (0.01 s) |
| item.life | What happened to it, over its life? | table 319 (0.04 s) | table 500 (0.11 s) | table 442 (0.03 s) |
| item.through | Which parts did it pass through then? | table 500 (0.04 s) | table 407 (0.10 s) | table 500 (0.03 s) |
| item.record | What changed then, and who changed it? | table 319 (0.04 s) | table 500 (0.10 s) | table 442 (0.02 s) |
| item.where | Where is it in its process? | process 7 (0.10 s) | process 7 (0.24 s) | process 9 (0.11 s) |
| item.next | Where is it likely to go next? | table 0 (0.01 s) | table 1 (0.01 s) | table 2 (0.02 s) |
| item.why | Why isn't it done? | document 0 (0.01 s) | document 0 (0.01 s) | document 1 (0.02 s) |
| item.lineage | Who set each of its fields? | table 25 (0.06 s) | table 26 (0.07 s) | table 37 (0.03 s) |
| item.writers | What writes it? | table 7 (0.04 s) | table 7 (0.17 s) | table 4 (0.05 s) |
| item.readers | What in the model reads it now? | table 7 (0.05 s) | table 4 (0.07 s) | table 14 (0.04 s) |
| item.related | Which items is it linked to? | table 36 (0.03 s) | table 24 (0.05 s) | table 38 (0.08 s) |
| item.work-log | What work was done on it? | log 200 (0.05 s) | log 200 (0.13 s) | log 200 (0.16 s) |
| item.compare | How does its time compare with its peers'? | table 3 (0.01 s) | table 6 (0.03 s) | table 4 (0.03 s) |
| item.numbers | How have its numbers changed? | series 11 (0.01 s) | series 7 (0.03 s) | series 13 (0.01 s) |
| block.head | Who is it, at which rung, and what does it serve? | document 1 (0.47 s) | document 1 (11.71 s) | document 1 (0.29 s) |
| block.did | What did it do in the window, and at what cost? | document 1 (0.05 s) | document 1 (1.71 s) | document 1 (0.06 s) |
| block.runs | Which runs did it do, and how did they end? | table 200 (0.08 s) | table 200 (0.07 s) | table 123 (0.06 s) |
| block.loop | Which loop does it act in? | control 18 (0.01 s) | control 13 (0.01 s) | control 26 (0.01 s) |
| block.episodes | What has happened to it, episode by episode? | table 0 (0.01 s) | table 0 (0.02 s) | table 0 (0.01 s) |
| block.made | What did it make? | table 200 (0.07 s) | table 0 (0.43 s) | table 20 (0.03 s) |
| block.sessions | Which AI sessions did it hold? | table 200 (0.17 s) | table 0 (0.15 s) | table 0 (0.12 s) |
| block.log | How does its log end? | document 1 (0.00 s) | document 1 (0.01 s) | document 1 (0.00 s) |
| block.ladder | Is it moving down the ladder? | document 0 (0.00 s) | document 0 (0.00 s) | document 0 (0.00 s) |
| block.agreement | How often does its replacement agree with it? | series 1 (0.00 s) | series 1 (0.00 s) | series 1 (0.00 s) |
| block.compared | Where did its replacement disagree? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| block.definition | How is it defined? | document 1 (0.08 s) | document 1 (12.07 s) | document 1 (0.01 s) |
| block.conversation | What is it saying now? | log 0 (0.19 s) | log 0 (0.13 s) | log 0 (0.11 s) |
| block.queue | What waits for its next turn? | table 0 (0.00 s) | table 0 (0.00 s) | table 0 (0.00 s) |
| materialization.head | What is it, and how many items does it hold? | document 1 (0.01 s) | document 1 (0.03 s) | document 1 (0.01 s) |
| materialization.moves | How do its items move from state to state? | graph 9 (0.02 s) | graph 8 (0.14 s) | graph 8 (0.02 s) |
| materialization.items | Which items are in the chosen state? | table 2 (0.03 s) | table 500 (0.05 s) | table 1 (0.02 s) |
| materialization.schema | What fields do its items carry? | schema 25 (0.02 s) | schema 26 (0.32 s) | schema 37 (0.04 s) |
| materialization.events | Which events arrive, and how fast? | series 9 (0.02 s) | series 9 (0.03 s) | series 5 (0.02 s) |
| materialization.stays | How long do items stay in each state? | table 9 (0.01 s) | table 8 (0.07 s) | table 8 (0.01 s) |
| materialization.states-over-time | How many items are in each state, over time? | series 1 (0.02 s) | series 4 (0.21 s) | series 2 (0.02 s) |
| materialization.counted | What in the model counts its items? | table 21 (0.00 s) | table 7 (0.09 s) | table 22 (0.00 s) |
| materialization.associations | Which other materializations do its items link to? | table 4 (0.02 s) | table 5 (0.05 s) | table 5 (0.02 s) |
| materialization.kinds | Which kinds of event make its items? | table 10 (0.00 s) | table 10 (0.01 s) | table 6 (0.01 s) |
| materialization.definition | How is it defined? | document 1 (0.00 s) | document 1 (0.00 s) | document 1 (0.00 s) |
| since.when | When did it happen? | error: count is not a reading of these parts (a minute, about, acte | error: count is not a reading of these parts (a minute, about, acte | error: count is not a reading of these parts (a minute, about, acte |
| since.what | What happened, part by part? | table 153 (0.00 s) | table 131 (0.00 s) | table 137 (0.00 s) |
| since.goals-then | Where were the goals then, and where are they now? | table 5 (0.12 s) | table 7 (0.11 s) | table 9 (0.09 s) |
| progress.each | How far has each goal come, and how fast? | table 5 (0.02 s) | table 7 (0.01 s) | table 9 (0.02 s) |
| progress.finished | How many items finished, step by step? | series 3 (0.06 s) | series 0 (0.09 s) | series 0 (0.05 s) |
| progress.values | What has each goal's value been over the window? | table 5 (0.00 s) | table 7 (0.00 s) | table 9 (0.01 s) |
| forecast.each | Where is each stock heading? | table 20 (0.01 s) | table 19 (0.01 s) | table 11 (0.01 s) |
| forecast.levels | What have its stocks' levels been? | series 17 (0.01 s) | series 8 (0.01 s) | series 10 (0.01 s) |
| forecast.how | How is it worked out? | document 1 (0.01 s) | document 1 (0.01 s) | document 1 (0.01 s) |
| focus.loops | Which loops are off? | control 0 (0.00 s) | control 9 (0.01 s) | control 31 (0.01 s) |
| focus.happened | What happened to them? | table 0 (0.00 s) | table 22 (0.03 s) | table 73 (0.03 s) |
| focus.ahead | Where are they heading? | table 0 (0.00 s) | table 1 (0.00 s) | table 2 (0.00 s) |
| focus.ranked | What do they hold, ranked? | table 0 (0.00 s) | table 6 (0.01 s) | table 23 (0.03 s) |
| system.purpose | Its work done | table 3 (0.19 s) | table 4 (0.37 s) | table 4 (0.18 s) |
| system.purpose-rate | Its work done, over the window | series 3 (0.04 s) | series 0 (0.08 s) | series 0 (0.05 s) |

## Appendix B: the saved and page queries, run

185 saved and page queries, run on each system they apply to: 544 runs. 379 answered, 137 empty, 21 needs a page's row (`$row`), 7 error. The empty ones are almost all right (no resident, no ladder, no daemon, no failing sensor, no session on k8s or code-split). The `$row` ones belong to a repeat on a page and have no value outside it. The errors:

| system | page | query (as run) | error |
|---|---|---|---|
| k8s | diagrams | `all \| materializations drawn \| show name, objects, drawn, process map, read since, capped \| as table` | busy: this request ran past 10 s; try again |
| arxiv | part-controller | `all \| goal settle \| where kind = block \| show name, rung, machine, shared as, now \| as document` | as document draws one row (a part's fields, a definition); these are 3: narrow them first (\| where name = '…') |
| k8s | part-controller | `all \| goal contested \| where kind = block \| show name, rung, machine, shared as, now \| as document` | as document draws one row (a part's fields, a definition); these are 2: narrow them first (\| where name = '…') |
| arxiv | part-process | `all \| materialization doc \| where kind = stock or kind = auxiliary \| show name, level, unit \| as document` | as document draws one row (a part's fields, a definition); these are 6: narrow them first (\| where name = '…') |
| k8s | part-process | `all \| materialization pr \| where kind = stock or kind = auxiliary \| show name, level, unit \| as document` | as document draws one row (a part's fields, a definition); these are 2: narrow them first (\| where name = '…') |
| code | ergostat.inbox | `(all \| item ergostat.inbox/person/owner@36378; all \| about ergostat.inbox/person/owner@36378) \| goals \| show root, who acts, how, holds, roo` | as document draws one row (a part's fields, a definition); these are 2: narrow them first (\| where name = '…') |
| code | part-controller | `all \| goal none-contested \| where kind = block \| show name, rung, machine, shared as, now \| as document` | as document draws one row (a part's fields, a definition); these are 3: narrow them first (\| where name = '…') |

The three `part-*` errors were run with the goal's loop as `$slice`, my stand-in for a part page's own slice; the page may narrow further before it asks.

