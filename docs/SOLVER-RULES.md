# The page solver's rules

## Facts and hard rules every page keeps

Facts are measured on each panel's answer at load (`lib/layout/facts.ts`); the hard rules below hold on every layout
the search may return (`lib/layout/solve.ts` `legal`, the presence rules). A test of a solved page checks these, never
a position the solver chooses.

| fact | where it comes from | the hard rule |
|---|---|---|
| `head` | a document with crumbs or the page's top heading; the page's query bar | the page starts with a head, full width, never folded |
| `query` | the panel is the page's query bar (kind `page-query`) | of the page's heads, the query bar is first, above any other head (the page's summary document after it): the page's query is first on every page (the owner's standing decision, `lib/pageQuery.ts`) |
| `lead` | what the page is for (a system's work done) | read first after the head |
| `empty` | its answer has nothing to draw (no rows, series, nodes or events; or no information: every shown cell blank, no reading) | never on the grid; a page whose every question is empty keeps its most important one to say why |
| `none` | the panel declares `none_is_answer: true` and its answer is empty now | not `empty`: its empty words are its question's answer, information like any other, on the page |
| `waits` | its query reads a name a panel of the page sets (a click's `set:`, read as `$name` or SQL's `:name`) | not `empty` at load: its answer waits on a choice made after the page is laid out |
| a diagram of another shape | a diagram panel whose model query answers as a table or series | not `empty`: it says what it needs (a fault its author must see) |
| writer before reader | a filter and the panels it narrows | the writer is read first |

**An answer of none is not nothing to draw.** "Nothing to draw", "not measurable yet", "no readings in the window yet"
are placeholders: the panel has nothing to say, and the solver leaves it off (the owner, 2026-12-06: an empty state is
"the opposite of information"). But some panels ask a question whose answer can be none, and their empty words say that
answer: the Inbox asks "what waits for me to decide?", and "Nothing waits for you." answers it. A panel says which it is
with `none_is_answer: true` (spec/dashboards.py `OPTIONS`): a fact about its answer, declared where the question is
written, never a special case in the solver. Today it covers:

- the Inbox page's `decisions` panel ("Waiting for you", `lib/designs/current.json`): "Nothing waits for you.";
- the Inbox projection's own question `waiting` (modelquery/candidates.py `OWN["ergostat.inbox"]`), the same;
- the Goals page's `attention` panel: "Nothing needs attention: no goal is stuck or correcting, nothing to tidy."

Not covered, on purpose: "No readings in the window yet", "Not measurable yet", "Nothing chosen" and the like, which say
the panel has nothing yet, not an answer. The system's `decisions` question on other pages is `quiet` instead (a page
about a system says nothing of decisions while none waits).

A panel that would say nothing when empty is `quiet: true` instead (not drawn at all); one that is neither has a
placeholder and is left off while empty. The critic (`ergostat/layout/critic.py`) reads the flag alike.

## Proposed rules (reader models)

Each is a term in the registry (`ergostat/web/ui/src/lib/layout/registry.ts`), listed in `lib/layout/readers/index.ts`,
with its status in `lib/layout/status/<id>.json` and its written proposal in `docs/solver/proposals/<id>.md`. A
proposed term is computed and explained on every solved page (the layout's `reader`) and votes only once its
validation gate has passed (`ergostat/layout/gate.py`) and the owner has admitted it (invariant 14).

| id | module | currency | level | status | says |
|---|---|---|---|---|---|
| m1.prior | M1 eye attention | E | row | proposed (validated on one screen only) | Each answer is placed where eyes land on a screen regardless of its content (UEyes' fitted top-left prior): the chance a glance never reaches its panel. ([proposal](solver/proposals/m1-attention.md)) |
| m1.glance | M1 eye attention | E | page | proposed (validated on one screen only) | Each answer gets a share of the glance (position, and what its parts are: words, numbers, marks, their size): the chance a glance of the owner's length never lands on it. ([proposal](solver/proposals/m1-attention.md)) |
| m2.ttff | M2 eye paths | F | page | proposed (validated on one screen only) | Expected fixations before the eye first lands on a panel that answers each question, counted within the glance budget (E[min(T, 15)]), from a gaze-transition chain over the page boxes fitted on UEyes. ([proposal](solver/proposals/m2-paths.md)) |
| m2.reach | M2 eye paths | E | page | proposed (validated on one screen only) | The chance no panel answering a question is reached within the glance budget (15 fixations), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m2.order | M2 eye paths | E | page | proposed | The chance the eye reaches a reader before the filter that narrows it (read as if unnarrowed), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m3.misread | M3 perception | E | row | component-validated | A value read off a chart drawn shorter than the precision its question needs is misread: no loss above the knee, more for each halving below it. ([proposal](solver/proposals/m3-perception.md)) |
| m3.find-off | M3 perception | F | page | proposed (validated on one screen only) | The looks it takes to find what is off: a red word guides the eye only from near it, so it is found by reaching its panel. ([proposal](solver/proposals/m3-perception.md)) |
| m3.grouping | M3 perception | E | page | proposed | Panels meant to be read together (a filter and what it narrows, one figure in parts, a titled row) are seen together: nearer their fellows than anything else, aligned, or under one heading. ([proposal](solver/proposals/m3-perception.md)) |
| m4.legibility | M4 reading | hard | cell | component-validated | Every run of text is big enough to read: prose and titles at 0.8 of full reading speed or better, labels at half, and prose wraps to 25-100 characters a line. ([proposal](solver/proposals/m4-reading.md)) |
| m4.measure | M4 reading | C | cell | proposed | Prose wraps at a comfortable 45-75 characters a line. ([proposal](solver/proposals/m4-reading.md)) |
| m4.text | M4 reading | F | page | component-validated | The fixations it takes to read the words of the panel answering each question: its title in passing, its prose to understand it. ([proposal](solver/proposals/m4-reading.md)) |
| m4.reading-order | M4 reading | hard | page | proposed | The order the boxes are read in (XY-cut) is the layout's own order, and every filter is read before what it narrows. ([proposal](solver/proposals/m4.reading-order.md)) |
| m5.chunks | M5 memory | E | page | component-validated | What a question asks the reader to hold at once (each filter in force set away from its panel, its legend's series and scales) beyond about four chunks is a chance the answer is read wrong. ([proposal](solver/proposals/m5-memory.md)) |
| m5.split | M5 memory | F | page | proposed | What must be read together (a filter and what it narrows, a legend and its marks) costs a look back when it is apart: none within the fovea, one by 10°, one more across the fold. ([proposal](solver/proposals/m5-memory.md)) |
| m5.relearn | M5 memory | F | page | proposed | Moving a panel the reader has learnt the place of costs the looks to find it again over the next visits, in proportion to how well it was learnt; rescaling it costs almost nothing. ([proposal](solver/proposals/m5-memory.md)) |
| m6.targets | M6 motor | hard | page | component-validated | Every filter's gesture target is big enough to hit: 24 px with a mouse, 44 px in the narrow band. ([proposal](solver/proposals/m6-motor.md)) |
| m6.reach | M6 motor | A | page | component-validated | The actions it takes to use a filter: the decision to act, pointing at its target from what was being read, the click or drag, and choosing among its values. ([proposal](solver/proposals/m6-motor.md)) |
| m6.scroll | M6 motor | A | page | proposed | A filter's readers off its screen cost a scroll there and back, and finding one's place, each time it is used. ([proposal](solver/proposals/m6-motor.md)) |
| m6.forage | M6 motor | A | page | proposed | What a missing filter costs: each panel that splits on a dimension nothing narrows makes the reader find one value's rows by eye, every time. ([proposal](solver/proposals/m6-motor.md)) |
| m7.complexity | M7 comfort | C | page | proposed | The first screen is no busier than the ceiling: its predicted edge density (a density per part role, from the components' skeletons) above c* costs its share of excess. ([proposal](solver/proposals/m7-comfort.md)) |
| m8.coverage | M8 coverage | E | page | proposed | Each of the page's questions is answered by what is shown, as well as its form lets a reader answer it; the share not answered is a wrong or missing answer. ([proposal](solver/proposals/m8-contribution.md)) |
| m8.unfold | M8 coverage | A | page | proposed | The part of a question's answer that only a folded panel gives costs an action (an unfold) to read. ([proposal](solver/proposals/m8-contribution.md)) |
| m8.answer-looks | M8 coverage | F | page | proposed | Reaching an answer in the form that gives it takes the looks that form needs for that kind of question (flat until the fitted table ships). ([proposal](solver/proposals/m8-contribution.md)) |
| m8.redundancy | M8 coverage | F | page | proposed | Looks spent on a panel that answers only what other shown panels already answer bring nothing new. ([proposal](solver/proposals/m8-contribution.md)) |

## How the terms are combined (scoring modes)

`registry.ts` scores a candidate layout in one of three modes; the page's address (`?scoring=`) or
`localStorage["ergostat.solver.scoring"]` picks it, and the default is `weighted`.

| mode | what votes | score | use |
|---|---|---|---|
| `weighted` (default) | the fifteen placeholders (`terms.ts`) | Σ weight × value, demerits | every page today; no page moves because of the reader models |
| `currency` | every **admitted** term; a placeholder until an admitted term `replaces` it | the tuple (H, S, J), J in fixation-equivalents (λ_A 5, λ_E 10, λ_C 1) | identical to `weighted` until the owner admits a module term |
| `validated` | admitted **and component-validated** terms, as if admitted | the same tuple | an experiment only, for the judging page: what the validated reader models would do to a page before the owner decides on any. It admits nothing |

Two rules of the combination, settled at integration (2026-12-06), both from ARCHITECTURE §4.2 and §4.4:

- **One way of failing enters a question's noisy-OR once.** E terms combine as `1 − Π(1 − p)` because independent
  ways of failing need no weights. `m1.prior`, `m1.glance` and `m2.reach` are three estimates of one way of failing
  (the answer's panel is not looked at within the glance: `Term.failure = "unseen"`), so they enter as their mean.
  Counted as three independent failures they made a panel below the fold cost about as much as one not on the page.
- **A missing answer is never cheaper to find than a present one.** `m2.ttff` counts fixations within the glance
  budget (E[min(T, B)]); a question with no answering panel spends the whole budget, and its miss is `m2.reach`'s.

What the validated terms do to chirp's Overview (1280, node, the scaffold's dump): `weighted` folds nothing (13.19
demerits); `validated` folds `costs-top`, `runs-blocks` and `runs` (the three weight-0.6 / readings panels lowest on
the page), J 288 fixation-equivalents. Before the two rules above it folded 11 of 21 panels: λ_E (a missing answer =
10 fixations, the weakest prior) is what the owner's picks on the judging page should move first.

