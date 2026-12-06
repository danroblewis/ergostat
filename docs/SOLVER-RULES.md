# The page solver's rules

## Proposed rules (reader models)

Each is a term in the registry (`ergostat/web/ui/src/lib/layout/registry.ts`), listed in `lib/layout/readers/index.ts`,
with its status in `lib/layout/status/<id>.json` and its written proposal in `docs/solver/proposals/<id>.md`. A
proposed term is computed and explained on every solved page (the layout's `reader`) and votes only once its
validation gate has passed (`ergostat/layout/gate.py`) and the owner has admitted it (invariant 14).

| id | module | currency | level | status | says |
|---|---|---|---|---|---|
| m1.prior | M1 eye attention | E | row | component-validated | Each answer is placed where eyes land on a screen regardless of its content (UEyes' fitted top-left prior): the chance a glance never reaches its panel. ([proposal](solver/proposals/m1-attention.md)) |
| m1.glance | M1 eye attention | E | page | component-validated | Each answer gets a share of the glance (position, and what its parts are: words, numbers, marks, their size): the chance a glance of the owner's length never lands on it. ([proposal](solver/proposals/m1-attention.md)) |
| m2.ttff | M2 eye paths | F | page | component-validated | Expected fixations before the eye first lands on a panel that answers each question, from a gaze-transition chain over the page boxes fitted on UEyes. ([proposal](solver/proposals/m2-paths.md)) |
| m2.reach | M2 eye paths | E | page | component-validated | The chance no panel answering a question is reached within the glance budget (15 fixations), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m2.order | M2 eye paths | E | page | proposed | The chance the eye reaches a reader before the filter that narrows it (read as if unnarrowed), from the same chain. ([proposal](solver/proposals/m2-paths.md)) |
| m3.misread | M3 perception | E | row | component-validated | A value read off a chart drawn shorter than the precision its question needs is misread: no loss above the knee, more for each halving below it. ([proposal](solver/proposals/m3-perception.md)) |
| m3.find-off | M3 perception | F | page | component-validated | The looks it takes to find what is off: a red word guides the eye only from near it, so it is found by reaching its panel. ([proposal](solver/proposals/m3-perception.md)) |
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
