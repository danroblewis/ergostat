# The page as a constraint model

Status: **analysis for the owner's review** (2026-12-06). Nothing here is built as written. It states the problem
the page solver solves, independent of any solver (clingo, Z3, CP-SAT): what is known, what is unknown, the domain of
each unknown, the constraints that relate them, and what is preferred. A backend is then only an encoding of this.

The owner (2026-12-06): "We need to make our problem (layout, panel choice, sizes, data characteristics) in a way that
it can be passed in to the constraint model to solve for our missing variables. We are using the constraint solver to
solve for missing variables." Invariant 14: our work is the inputs and a few general rules; the solver does the work.

## 0. What is wrong today (why this document)

- **The panels are not unknowns.** `ergostat/modelquery/candidates.py` decides each candidate's query, component and
  options by hand-written lists per kind of base query. The solver (`solve.ts`, and the clingo prototype on branch
  `solver-backends`) only chooses among those finished panels: shown, folded or out, a form, a row. The component,
  its options and the query's steps — the panel's specification — are fixed before the solver runs. That is the
  if/then list invariant 14 forbids, in another file.
- **Data characteristics are thin.** The solver sees rows, columns, series, lanes, text length, emptiness
  (`AnswerFacts`); not the time span and resolution, distinct values per dimension, value ranges, the presence of
  off/warning states, nodes and edges, or how fast the data changes — which decide which renderings are legal and how
  big they must be.
- **What a rendering conveys is not modelled.** Which kind of answer each component gives (an exact value, a trend, a
  distribution, a structure, a state, a sequence) and how well at a size is a placeholder `contribution`.

## 1. Knowns (inputs; given to the solver as data)

1. **The page.** Its base query, and from it the slice (the model's parts in scope) and the scope graph
   (docs/proposals/model-shaped-pages.md: each view's separable parts and how they overlap). The viewport: width and
   the first screen's height.
2. **The questions.** What the base query lets a reader ask, each with an importance and the kind of answer it needs:
   *value* (how much now), *trend* (how it changed), *distribution* (how spread), *state* (which are off), *structure*
   (what connects to what), *sequence* (what happened, in order), *comparison* (which is more). Derived from the slice
   by general rules over the model's kinds of part (a goal has a value and a setpoint → value, trend, state; a
   projection has states → distribution over states, flow between them; a loop → structure plus its controlled
   variable's trend), never per page.
3. **The query vocabulary.** For each question, the model-query steps that can answer it from the base query (`| by
   DIM`, `| as series`, `| where state != holding`, `| changes`, `| as control`, ...): a small grammar of templates,
   not finished queries. Each template's answer has a **data shape** (Bible §2: S1 series ... S13 response).
4. **Data characteristics of each template's answer**, measured by running or probing it: shape; cardinality (rows,
   series, distinct values per dimension, nodes and edges, layers); time span and resolution; value range and units;
   empty or not; whether off/warning states are present; volatility. These are facts, not guesses.
5. **The component catalogue (the Design Bible, as data).** For each component C1–C18:
   - the shapes it accepts (Bible §2.15) and the options it has, each with a finite domain;
   - its **size function**: legal widths, and height as a function of the data characteristics, options and width
     (e.g. a table: header + rows × row height, capped by a scroll; a time chart: a minimum width per point at a
     given resolution; a diagram: from its layers and nodes) — the ladder of forms in `contract.ts`, made exact;
   - its **conveyance**: which answer kinds it gives and how well at a size (a stat: value, exact; a time chart:
     trend, approximate value; bars: comparison; a diagram: structure), with legibility floors (perception, M3/M4);
   - its **affordances**: which selections it can emit (a range, a row, a lane) and which it can accept.
6. **Reader facts (viewport-aware).** For a box at a position and size: whether it is fully, partly or not on the
   first screen; the looks to read it (M1/M2 restricted to the first screen; scrolling as a decision, M6).
7. **Preferences.** The page's YAML (panels, order, sizes) and the layout last seen here (memory): soft, never fixed,
   unless the owner pins something.

## 2. Unknowns (the missing variables the solver fills)

A page has up to N panel slots (N bounded by the questions, e.g. 2 × questions). For each slot *p*:

| Unknown | Domain |
|---|---|
| `used(p)` | on the page / folded / unused |
| `answers(p)` | a question (or none) |
| `template(p)` | the query templates that can answer that question |
| `component(p)` | the Bible components that accept `template(p)`'s shape |
| `options(p)` | the product of `component(p)`'s option domains (each small: stacking, scale, sort, columns shown, lanes...) |
| `width(p)` | grid spans 1–12 (or a pixel band) |
| `height(p)` | derived from the size function, or a choice where the component scrolls or truncates |
| `row(p)`, `col(p)` (or `x`, `y`) | positions on the grid |
| `scope(p)` | a node of the scope graph (which part of the model it is about) |
| `writes(p, d)`, `reads(p, d)` | for each dimension *d* (time, a field): whether *p*'s selection narrows others, or is narrowed |

Page-level unknowns: the reading order; which view's segmentation (dynamics, control, process) organises the page.

A finished panel is a *solution* of these: (template, component, options, size, place, scope, links). Pinned YAML
panels are partial assignments. A hand-built page is a full assignment, to be checked.

## 3. Derived values (functions of unknowns and knowns, not choices)

`shape(p)`, `height(p)` (size function), `legible(p)`, `conveys(p, kind, quality)`, `on_first_screen(p)`,
`looks(p)`, `answered(q)` (some used panel answers *q* with the kind and quality it needs), `page_height`.

## 4. Constraints (the rules: few, general, each named so a conflict can cite it)

1. **Bible legality.** `component(p)` accepts `shape(template(p))`; `options(p)` within their domains.
2. **Size legality.** `width(p)` and `height(p)` within `component(p)`'s size function for this data; legible at
   that size (perception floors).
3. **Geometry.** Panels on the grid do not overlap; rows fit the width.
4. **Conveyance.** A panel answering *q* conveys the answer kind *q* needs, at the quality the question's importance
   asks.
5. **Coverage.** Every question above an importance threshold is answered on the page (not folded); the page's
   purpose question on the first screen.
6. **No redundancy.** Two used panels do not convey the same answer kind for the same question and scope.
7. **Query dependency.** One writer per dimension; a writer before (above) its readers; no panel reads what it
   writes; a link only between scopes that overlap in the scope graph, or on time or an attribute both carry;
   the writer's component emits that selection and the reader's accepts it.
8. **Consistency.** Time charts read by one range share their time axis (same width and left edge).
9. **Glance budget.** The first screen holds no more than the glance budget (looks to answer what is on it ≤ B).
10. **Model shape.** Panels with the same scope are contiguous; reading order follows the causal order between
    scopes (upstream first) unless importance says otherwise.

Each is a proposal the owner decides (invariant 14); the list should stay about this short.

## 5. Preferences (lexicographic: a level is met as far as possible before the next is looked at)

1. Answer the questions, in order of importance (more important first, then more of them).
2. Answer them on the first screen, in order of importance.
3. The YAML's pins and preferences (component, options, order, sizes).
4. Stability: the layout last seen here.
5. Shorter page.
6. Less white space and stretching.

No sum across levels. "Why this": which preferences at which level were given up, and the higher constraint or level
that forced it.

## 6. Questions the model answers (one model, several uses)

- **Solve a page**: base query + viewport → the unknowns filled.
- **Why not X**: add X as an assumption (panel *p* answers *q* as a time chart, at width 6, above the fold); if
  unsatisfiable, the minimal set of named constraints that forbid it.
- **Check a hand-built page**: assign every unknown from its YAML; satisfiable, or the constraints it breaks (this
  replaces most of `check --layout`'s critic).
- **Complete a partial page**: pin some panels, solve for the rest (the owner's "leave several variables empty").

## 7. Size of the problem

Questions per page: 5–15. Templates per question: 2–6. Components per shape: 1–4. Options: a handful, small domains.
Widths: 12 spans. Rows: up to ~30. So per slot a few hundred to a few thousand (template, component, options, width)
combinations before placement; the size functions and legality prune most of them before search, as facts. Within a
second on the server for typical pages is plausible; to be measured on the 14 captured pages.

## 8. What has to be built for this (in order)

1. **Data characteristics**: probe each template's answer and record the facts in §1.4.
2. **The catalogue as data**: each Bible component's accepted shapes, option domains, exact size function, conveyance
   and affordances, generated from the components' own code where possible, so it cannot drift.
3. **The question and template grammar**: general rules from the model's kinds of part to questions and to the query
   steps that answer them; replaces `candidates.py`'s per-kind lists.
4. **The encoding** of §2–§5 in the chosen solver, with named constraints for cores.
5. **Delete** what this replaces: the hand-written search and summed scores, the per-kind candidate lists, most of
   the critic.

## 9. Open for the owner

- Are the answer kinds in §1.2 the right vocabulary for what a panel conveys?
- Coverage as a hard constraint above a threshold, or only a top preference?
- Should the reading order (causal, by importance) be a constraint or a preference?
- Is "a question" the right unit of content, or should the unknowns be the model's parts to show, with questions
  derived?
