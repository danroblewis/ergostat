# The page as a constraint model

**Built (2026-12-06), behind `localStorage ergostat.solver.backend = "model"`:** `ergostat/layout/z3page.py`, solved
by Z3 on the server (`POST /api/layout/solve`, `GET /api/layout/solve?job=`; the optional extra `solver`), the Query
page's slice view wired (`lib/layout/modelSolve.ts`). As built it follows the research's recommendation: every
variable and predicate declared first (`included`, the choice `at[p,r,w]`, a section's `x, y, w, h`; `top`, `visible`,
`legible`, `dense`, `conveys`, `conveyed`, `conveyed_first`), the qualities as named thresholds in switchable rule
families ([THRESHOLDS.md](THRESHOLDS.md)), coverage as aspirations raised a level at a time, the page's configuration
and stability as soft preferences, why-not as minimised cores of families, placement as masonry on the 12 columns
(no rows), empty space measured, eye tracking only as constants per rendering and span (`layout/elements.py`). Each rendering has a height range (2026-12-07: a table's
or a log's rows, from a few to all; THRESHOLDS.md *Height ranges*): the master chooses a step, the packer grows a
first-screen panel within it into the space under it, and the first screen's holes, measured exactly, are what "no
holes" binds on. What it
replaces, file by file: [REMOVAL.md](REMOVAL.md). The analysis below is the problem statement it encodes.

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
   materialization has states → distribution over states, flow between them; a loop → structure plus its controlled
   variable's trend), never per page.
3. **The query vocabulary.** For each question, the model-query steps that can answer it from the base query (`| by
   DIM`, `| as series`, `| where state != holding`, `| changes`, `| as control`, ...): a small grammar of templates,
   not finished queries. Each template's answer has a **data shape** (Bible §2: S1 series ... S13 response).
4. **Data characteristics of each template's answer**, measured by running or probing it: shape; cardinality (rows,
   series, distinct values per dimension, nodes and edges, layers); time span and resolution; value range and units;
   empty or not; whether off/warning states are present; volatility. These are facts, not guesses.
5. **The component catalogue (the Design Bible, as data).** For each component C1–C19:
   - the shapes it accepts (Bible §2.15) and the options it has, each with a finite domain;
   - its **size function**: legal widths, and height as a function of the data characteristics, options and width
     (e.g. a table: header + rows × row height, capped by a scroll; a time chart: a minimum width per point at a
     given resolution; a diagram: from its layers and nodes) — the ladder of forms in `contract.ts`, made exact;
   - its **conveyance**: which answer kinds it gives and how well at a size (a stat: value, exact; a time chart:
     trend, approximate value; bars: comparison; a diagram: structure), with legibility floors (perception, M3/M4);
   - its **affordances**: which selections it can emit (a range, a row, a lane) and which it can accept.
6. **Reader facts (viewport-aware).** For a box at a position and size: whether it is fully, partly or not on the
   first screen; the looks to read it (M1/M2 restricted to the first screen; scrolling as a decision, M6).
   The eye facts are over each rendering's ELEMENTS (its title, number, latest value, cells, nodes), not whole panels
   (the owner, 2026-12-06): `lib/layout/readers/eyes-elements.ts` `elementEyes(panels' elements, W, F)` gives, per
   panel, its answer elements' `looks` (fixations before the first lands on one, within B; B when none is on the first
   screen) and `seen` (P(one is looked at within the glance), scrolling included). As constants:
   `looks[p,r,w,y]` and `seen[p,r,w,y]`. They depend on the place (`y`: the first screen or not), so the generator
   gives them per row band (on the first screen at its top, crossing the fold, below it), and on the neighbours only
   through the chain on the same screen (a second-order effect the generator may drop, said where it does). They are
   computed from PREDICTED elements (`elementConstants(geometry, facts)` over `elements/page.ts` `elementsOfPage`; the
   solve trace carries them as `eyes.elements`), so any rendering at any width can be priced before it is drawn. The
   overlay reads the measured elements. Status (proposals/m2-paths.md, *Elements*): `looks`, the element order, beats
   salience plus reading order and the panel split by area on held-out UEyes and MASSVIS, within one screen. `seen`
   only ties a fitted salience-plus-reading-order logistic on UEyes. Scrolling is proposed. Use `looks` for ordering
   preferences and `seen` as a soft preference only, never as hard constraints.
7. **Preferences.** The page's YAML (panels, order, sizes) and the layout last seen here (memory): soft, never fixed,
   unless the owner pins something.

## 2. Two layers: the generator, and the variables it produces

The owner (2026-12-06): "the page's base query is not a variable in a constraint model. it's what gives us the list of
variables... the questions are not variables... no constraint solver takes 'query' as its variables." A solver takes
integer and boolean variables with finite domains, constants, and arithmetic and logical constraints over them. So
the model has two layers:

**The generator (ours, outside the solver).** From the base query it produces the *instance*: the set of candidate
panels, each a fixed query whose answer has been run or probed; for each, its legal renderings; and every constant
the constraints need. Queries, questions, shapes and components live here and only here. If two queries could answer
the same thing, the generator emits two candidates; the solver chooses between them by switching one on.

- **Candidates** `P = {1..n}`: each a fixed query and its measured data characteristics (§1.4).
- **Renderings** `R_p = {1..m_p}` for each candidate: every (component, options, form) the Bible allows for its shape
  and data, each with constants: `wmin[p,r]`, `wmax[p,r]` (grid spans), `H[p,r,w]` (height at width w, from the size
  function and the data), `legible[p,r,w]` (0/1), `conv[p,r,g]` (how well rendering r of p serves group g; 0 if not),
  `emit[p,r,d]`, `acc[p,r,d]` (0/1: can send / receive a selection on dimension d).
- **Groups** `G` (what the questions were): index sets of candidates that can serve the same need, with a constant
  importance `imp[g]` and required quality `need[g]`. They are constants, never variables.
- **Scopes**: a constant `scope[p]` and a constant matrix `overlap[p,q]` (from the scope graph); causal rank `cr[p]`.
- **Page constants**: grid columns `C = 12`, the first screen's height `F`, the glance budget `B`, `looks[p,r,w]`.

**The variables (what the solver is given to fill).** All integer or boolean, all finite:

| Variable | Domain | Meaning |
|---|---|---|
| `on[p]` | {0,1} | candidate p is shown on the page |
| `fold[p]` | {0,1} | candidate p is folded under "more" (`on[p] + fold[p] ≤ 1`) |
| `ren[p]` | {1..m_p} | which rendering (component, options, form) p is drawn with |
| `x[p]` | {0..C-1} | column it starts in |
| `w[p]` | {1..C} | width in columns |
| `y[p]` | {0..Ymax} | top, in height units |
| `h[p]` | {0..Hmax} | height, in height units |
| `link[p,q,d]` | {0,1} | p's selection on dimension d narrows q |
| `top[p]` | {0,1} | p is on the first screen (defined below) |

## 3. Derived values (defined by constraints, not chosen)

`h[p] = H[p, ren[p], w[p]]` (an element/table constraint); `top[p] ⇔ y[p] + hmin[p] ≤ F`;
`served[g] = Σ_{p in g} on[p] · conv[p, ren[p], g]`; `page = max_p (y[p] + h[p])`.

## 4. Constraints (each named, each general; over the variables above)

1. **legal**: `wmin[p,ren[p]] ≤ w[p] ≤ wmax[p,ren[p]]` and `legible[p,ren[p],w[p]] = 1` when `on[p]`.
   No rendering cuts what it draws: a drawing is always shown whole, fitted into its box, so what a narrow box costs
   it is its words' size. `legible[p,r,w]` is 1 when its smallest words are over the floor at width w (its size measured
   from its drawing laid out before the page is, else estimated). The page's solver today also lets such a form stand at
   w = C, where nothing wider can be had (lib/vocabulary's diagram ladder marks it `legible: false`, lib/layout/solve.ts
   formsAt keeps it only at the full width); the generator (generator.py) marks it 0 at every width.
2. **grid**: `x[p] + w[p] ≤ C`; for shown p ≠ q: `x[p]+w[p] ≤ x[q] ∨ x[q]+w[q] ≤ x[p] ∨ y[p]+h[p] ≤ y[q] ∨ y[q]+h[q] ≤ y[p]`
   (no overlap; a solver's 2-D no-overlap / diffn).
3. **coverage**: `served[g] ≥ need[g]` for every group with `imp[g] ≥ τ`; the purpose group served by a panel with
   `top[p] = 1`.
4. **once**: `Σ_{p in g} on[p] ≤ k` for each group (no question answered more than k ways).
5. **links**: `link[p,q,d] ≤ on[p]·on[q]·emit[p,ren[p],d]·acc[q,ren[q],d]`; `Σ_p link[p,q,d] ≤ 1` (one writer per
   dimension); `link[p,q,d] ⇒ y[p] < y[q]` (writer above); `link[p,p,d] = 0`; `link[p,q,d] ⇒ overlap[p,q] ∨ d ∈ {time,
   shared attributes}`.
6. **axes**: if `link[p,q,time]` and `link[p,r,time]` and q, r are time charts: `x[q] = x[r] ∧ w[q] = w[r]`.
7. **glance**: `Σ_p top[p] · looks[p,ren[p],w[p]] ≤ B`.
8. **together**: panels with the same scope are contiguous in reading order (an ordering constraint over `y`, `x`).

Each is a proposal the owner decides (invariant 14).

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

1. **Data characteristics**: probe each template's answer and record the facts in §1.4. *Built 2026-12-06:*
   `ergostat/layout/characteristics.py` (CATALOGUE.md §1).
2. **The catalogue as data**: each Bible component's accepted shapes, option domains, exact size function, conveyance
   and affordances, generated from the components' own code where possible, so it cannot drift. *Built 2026-12-06:*
   `ergostat/layout/catalogue.json` and `catalogue.py`, held to the Bible, the code and the drawn page; the renderings
   R_p with their constants, `ergostat/layout/generator.py` (CATALOGUE.md §2, §3); the conveyance a proposal
   (proposals/conveyance.md).
   *Takeaways, built 2026-12-06:* what each candidate is meant to tell its reader, with the elements each rests on
   and whether a rendering at a size conveys it (`ergostat/layout/takeaways.py`, docs/solver/TAKEAWAYS.md).
3. **The question and template grammar**: general rules from the model's kinds of part to questions and to the query
   steps that answer them; replaces `candidates.py`'s per-kind lists.
   *Built 2026-12-06 (first cut):* `ergostat/layout/candidates_gen.py`, asked as the plan's `bare: "plan-general"`
   (the Query page sends it when the constraint model is the backend). No questions and no list by kind: the
   selections of the base (itself, each plural noun its parts hold, each part by its singular step or `keep`, each
   scope) × the steps `complete.follows` says may follow (EXPANDS, with the part kinds each reads, `complete.READS`,
   written beside EXPANDS as the language's own data) × the shapes `as` may name there; every reading of a kind
   (`rows.READINGS`) and every column of items, asked once and the empty left out; counts by time and by each
   column the engine marks a dimension. Each asked once, the error, the empty and the same answer left out and said;
   titles are the parts' names; bounded by graph distance to the subject, steps added, parts covered. Its remaining
   human choices are listed in its `HUMAN_CHOICES`.
4. **The encoding** of §2–§5 in the chosen solver, with named constraints for cores.
5. **Delete** what this replaces: the hand-written search and summed scores, the per-kind candidate lists, most of
   the critic.

## 9. Open for the owner

- Are the answer kinds in §1.2 the right vocabulary for what a panel conveys?
- Coverage as a hard constraint above a threshold, or only a top preference?
- Should the reading order (causal, by importance) be a constraint or a preference?
- Is "a question" the right unit of content, or should the unknowns be the model's parts to show, with questions
  derived?
