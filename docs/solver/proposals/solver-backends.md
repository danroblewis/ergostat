# Proposal (prototype, for review): the page solver as a constraint model solved by clingo or Z3

Status: a **prototype, on main since 2026-12-06 and off by default** (`localStorage["ergostat.solver.backend"]` unset: today's search; the Z3 endpoint needs the optional extra `solver`; COOP/COEP only with `ERGOSTAT_ISOLATE=1`), nothing replaced, no default changed (the owner wants to
review the architecture first, 2026-12-06). This records what was tried, how it is encoded, and what it measured, so
the owner can change the design before anything is rebuilt. Second round (same day): **Z3 added** (in the browser and
on the server), the panel's **component and options made unknowns** for both backends (docs/solver/MODEL.md §2), and
the comparison redone on the new model; see "Round 2" below. The round-1 measurements further down are kept as they
were (clingo only, the model before components were unknowns).

## The question

The owner (2026-12-06, invariant 14 as of cd1daaa5a): the page solver as built, a hand-written search scoring layouts by
weighted demerits summed, "is a naive approach that avoids constraint solving... We want the combinatorics." The panel
specifications should be the unknowns of a real constraint model, the expectations constraints, any optimisation native
to the solver and understandable (lexicographic priorities), and "why not X" the set of constraints that make X
unsatisfiable.

Earlier research (p-layoutresearch/search.md §2, §7) chose a problem-specific search because general solvers were
"seconds", the target was 16 ms a frame, and the server is stdlib-only; it recommended CP-SAT or clingo as **test
oracles**. Those oracles were never built (nothing in the repository imports a solver). The owner has since said a
solve may take 100 ms to 1 s.

## Candidates

| solver | where it runs | size | lexicographic | why-not | tried |
|---|---|---|---|---|---|
| **clingo** (ASP, Potassco) | browser: `clingo-wasm` 0.6.0 (domoritz, Draco's author; Apache-2.0); Python: `clingo` 5.8.3 on PyPI | 2.6 MB wasm, 0.93 MB gzipped, loaded only when used | native: weak constraints at priority levels | unsatisfiable cores over assumptions (Python, multi-shot); in the browser, re-solves with rules left out | **yes: the prototype** |
| OR-Tools CP-SAT | server only (no maintained wasm build); `ortools` 9.15 is 21 MB plus pandas, so an optional extra | n/a in the page | one level at a time (solve, fix, next) | `sufficient_assumptions_for_infeasibility` | a port of the same constraints, partly debugged |
| MiniZinc (Gecode, Chuffed) | browser: `minizinc` 4.6.0 | 21.6 MB unpacked | `goal_hierarchy` annotations | findMUS is a separate tool, not in the JS build | no (size, no cores in the browser) |
| HiGHS (MIP) | browser: `highs` 1.16.0 | 4.5 MB unpacked | sequential objectives | no cores (IIS for LPs only) | formulation sketched, abandoned for the redirect |
| **Z3** (Microsoft Research, MIT) | Python: `z3-solver` 5.4.1.0 on PyPI (server; no browser concern at all); browser: npm `z3-solver` 5.4.1, an emscripten **pthreads** build that needs SharedArrayBuffer, so a cross-origin isolated page (COOP/COEP headers, which ergostat can send itself) | wheel 39-46 MB (88 MB installed); browser 39.2 MB wasm, 9.0 MB gzipped, loaded only when used | νZ `:opt.priority lex` (tried: too slow, below), or levels driven one at a time (used) | unsat cores over assumptions, natively and in the browser | **yes: round 2** |

**Correction (round 2).** Round 1 excluded Z3 for "needing cross-origin isolation". That was lazy, as the owner said:
the Python package has no such concern, and in the browser the isolation is two response headers on ergostat's own
server, tried and working below. **Fit (round 1).** clingo fits the owner's description most directly: unknowns are choice rules, hard rules are integrity
constraints with names, expectations at priority levels are weak constraints the solver optimises lexicographically
itself, and the same rule file runs in the browser (no server dependency, the stdlib-only server intact) and in Python
(for tests and `check`). Draco (Moritz et al., *IEEE TVCG* 2019) is this design for charts.

## The encoding (lib/layout/asp/page.lp, about 200 lines)

**Facts** (lib/layout/model.ts → lib/layout/asp/facts.ts): every panel that may be on the page (its question, its
importance in tenths, given or offered by the page's query, head, what the page is for, quiet, empty, prose, titled
row, one figure in parts, its query text, the YAML's place and size), the states it may take (`shown`, `folded`, `out`;
a panel with nothing to draw only `out`, a YAML-folded one only `folded`), **every legible form it can take at each
span of the band's grid** (fit, height in 8 px units, fit steps given up, stretched or not, the gestures it keeps with
targets big enough to hit, the writer's role it needs), every filter link a gesture could make, and the grid (spans,
panels a row, gaps, the first screen's height, the glance budget).

**Unknowns** (choice rules): each panel shown / folded / out; each shown panel's form (so its span and height), its row
and its place in the row; for each dimension at most one filter link.

**Hard rules** (integrity constraints, each named so a why-not can name it):

| name | says | source |
|---|---|---|
| grid | the band's spans; at most 4/2/1 panels a row; a row fills its twelve columns (short only at a section's end); rows and places one after another | description.ts, the textbook grid |
| scope | a titled row's panels are one section, in rows of their own, contiguous | m3.grouping (proximity), the YAML's rows |
| head | the page's heads first, each alone | facts.ts head |
| purpose | what the page is for is read first after the heads, top left | the owner, 2026-12-06 |
| purpose_first | ... and it is on the first screen | the owner, 2026-12-06 |
| family | one figure in parts: shown or folded together, one row, equal widths | the owner, 2026-12-06 (the costs) |
| filters | a writer is on the page, keeps its gesture with a big enough target, sets one name, is read before what it narrows; a YAML gesture's readers never without their writer | SOLVER-RULES hard rules; m4.reading-order; m6.targets |
| axes | time charts under one range share left edge and width | placement term, Tufte/Few aligned scales |
| once | the same answer never drawn twice; a question answered by its best panel | redundancy, m8.redundancy |
| glance | the first screen holds at most 22/3 = 7 panels | GLANCE (the owner: 15 to 30 fixations) |
| important | every question of importance ≥ 2 is on the page, not folded | findings/folded-answers-priced-at-half.md; m8.coverage |

**Preferences** (weak constraints at levels, highest first; a level is met as far as possible before the next counts;
no weights within a level beyond counts the owner can read):

1. questions answered on the page, by importance tier (3, 2, 1, 0): four levels
2. every question answered at least folded
3. the most important answers on the first screen, by tier: four levels
4. a filter on every dimension three or more shown panels split on
5. fit steps given up by the forms
6. panels stretched past their content's width
7. white space inside rows (row height × panels − their heights, in 8 px units)
8. a filter right above what it narrows (panels between)
9. page height
10. (round 2) each panel drawn in its own rendering, not another one the Bible allows it
11. the YAML's sizes; 12. the order last seen (else the YAML's)

**Why not** (lib/layout/asp/solve.ts `whyNot`): for a panel off the page, solve again with `:- not shown(P).` If that
is unsatisfiable, a minimal set of the named rules that forbid it (each rule left out in turn, kept out while the rest
still forbid it). If satisfiable, the first preference level the best such layout meets less well, with both counts.
Filled into `SolveTrace.conflicts` (the explain overlay shows it first).

**The page draws it as it is**: `solve(page, { decision })` (solve.ts) lays out the solver's panels, links, order and
rows (forced) with today's geometry, so the page, its memory and the explain view work unchanged. Switch:
`localStorage["ergostat.solver.backend"] = "clingo"` (lib/env.ts), read by the dashboard's worker; unset, nothing
changes.

## Measurements

The 14 pages captured for the judging page (judge/set1, 2026-12-06: chirp/aws-sim Overview, Goals, a goal, Agents, the
tickets system, a materialization, the Query page for `$system`, a goal and a materialization; farm's Overview, Goals, a
materialization, Query `$system` and a materialization), each at 1248 (wide) and 480 (narrow). Mac (M-series), node 24, Python
3.12. Today's search at its shipped budgets (1.5 M work, 20 k for the Query page). "rows" equal to "shown" means each
panel alone in its row.

| page | width | native ground ms | native first ms | native proved optimal (1 s) | wasm first ms | wasm total ms (1 s deadline) | wasm shown / rows / height px | search ms | search shown / rows / height px |
|---|---|---|---|---|---|---|---|---|---|
| aws-agents | 1248 | 141 | 275 | no | 528 | 1249 | 23 / 23 / 5138 | 2586 | 16 / 11 / 2968 |
| aws-agents | 480 | 82 | 157 | no | 718 | 1058 | 23 / 23 / 5526 | 579 | 11 / 11 / 2832 |
| aws-goal | 1248 | 57 | 101 | no | 516 | 1040 | 12 / 10 / 1442 | 173 | 12 / 9 / 1327 |
| aws-goal | 480 | 36 | 67 | no | 367 | 1022 | 12 / 12 / 1386 | 17 | 9 / 9 / 1065 |
| aws-goals | 1248 | 115 | 213 | no | 662 | 1033 | 21 / 21 / 4018 | 2466 | 14 / 11 / 1835 |
| aws-goals | 480 | 68 | 116 | no | 519 | 1022 | 21 / 21 / 3653 | 64 | 8 / 8 / 1014 |
| aws-overview | 1248 | 468 | 834 | no | 1941 (6 s run) | none by 1 s | 31 / 29 / 6747 at 6 s | 2674 | 24 / 13 / 2713 |
| aws-overview | 480 | 228 | 420 | no | 1416 (6 s run) | none by 1 s | 31 / 31 / 6925 at 6 s | 279 | 9 / 9 / 1392 |
| aws-materialization | 1248 | 16 | 21 | yes | 387 | 442 | 6 / 5 / 926 | 9 | 6 / 5 / 992 |
| aws-materialization | 480 | 11 | 16 | yes | 25 | 29 | 6 / 6 / 938 | 2 | 3 / 3 / 457 |
| aws-q-goal | 1248 | 7 | 8 | yes | 16 | 103 | 5 / 3 / 924 | 5 | 4 / 2 / 708 |
| aws-q-goal | 480 | 5 | 6 | yes | 15 | 17 | 5 / 5 / 1737 | 1 | 1 / 1 / 388 |
| aws-q-materialization | 1248 | 7 | 8 | yes | 15 | 17 | 3 / 3 / 632 | 2 | 3 / 2 / 491 |
| aws-q-materialization | 480 | 5 | 6 | yes | 15 | 16 | 3 / 3 / 469 | 0 | 2 / 2 / 277 |
| **aws-q-system** | 1248 | 21 | 29 | no | 42 | 1045 | 7 / 6 / 2635 | 6 | 2 / 1 / 892 |
| **aws-q-system** | 480 | 8 | 13 | yes | 303 | 476 | 7 / 7 / 4586 | 3 | 1 / 1 / 732 |
| aws-tickets | 1248 | 227 | 401 | no | none by 1 s | - | - | 786 | 19 shown |
| aws-tickets | 480 | 98 | 162 | no | 634 | 1033 | 25 / 25 / 6060 | 79 | 10 / 10 / 1257 |
| farm-goals | 1248 | 94 | 168 | no | 548 | 1047 | 20 / 20 / 3939 | 1229 | 12 / 10 / 1653 |
| farm-goals | 480 | 59 | 111 | no | 489 | 1044 | 20 / 20 / 3706 | 65 | 7 / 7 / 1129 |
| farm-overview | 1248 | 196 | 363 | no | 1101 (6 s run) | none by 1 s | 26 / 24 / 6220 at 6 s | 1678 | 23 / 15 / 2679 |
| farm-overview | 480 | 113 | 229 | no | 799 | 1044 | 25 / 25 / 4432 | 121 | 10 / 10 / 937 |
| farm-materialization | 1248 | 22 | 33 | no | 398 | 1040 | 9 / 9 / 3753 | 21 | 5 / 4 / 789 |
| farm-materialization | 480 | 19 | 27 | yes | 300 | 621 | 9 / 9 / 3443 | 4 | 3 / 3 / 457 |
| farm-q-materialization | 1248 | 16 | 19 | no | 24 | 1033 | 6 / 4 / 1503 | 3 | 3 / 3 / 779 |
| farm-q-materialization | 480 | 10 | 11 | yes | 204 | 252 | 6 / 6 / 2974 | 1 | 1 / 1 / 276 |
| farm-q-system | 1248 | 34 | 55 | no | 87 | 1020 | 8 / 8 / 4965 | 7 | 3 / 2 / 873 |
| farm-q-system | 480 | 15 | 30 | no | 229 | 1020 | 8 / 8 / 3133 | 2 | 1 / 1 / 444 |

**Why not, measured.** Native (Python, the page grounded once, each question an assumption), chirp's Overview at 1248:
grounding 0.45 s; each "why not" 0.05 to 0.21 s; for example `cand-control~1` is *forbidden by* {once, important} (the
YAML's `blocks~1` answers the same question at the same importance and must be on the page), and `cand-dynamics~0` is
*possible*, kept off by a preference. In the browser (clingo-wasm, re-grounding per solve), the Query page for
`$system`: the layout in 1.03 s, then why-not for its off-page panels in 2.2 s more (1248) and 0.27 s (480), e.g.
"items:ticket on the page: nothing left out of a form (126 → 129 fit steps)".

**CP-SAT, the same constraints** (Python, 8 workers, levels one at a time): the small pages proved optimal in
0.05 to 0.9 s (the `$system` Query page: 0.91 s, the same counts at every level as clingo's best but one); the tickets
system's Overview: first answer at 1.2 s, not proved by 10 s. The port still has an encoding fault (some pages
unsatisfiable under one rule that clingo satisfies), so its large-page numbers are not given.

## What it shows

1. **It works as the owner described, on every page**: the panel specifications are unknowns, the rules are named
   constraints, the preferences are lexicographic, and "why not" is answered from unsatisfiability. The Query page for
   `$system` puts 7 of its 7 questions on the page (today's search: 2, folding Dynamics; the finding of
   2026-12-06), because "the most important questions on the page" is the first preference.
2. **Speed is the problem on the large pages, in the browser.** Native clingo has a layout for every page within
   0.85 s and proves the small ones optimal in 5 to 500 ms. clingo-wasm is about 3 to 5× slower: within 1 s it has
   every Query page and materialization page but none for the two Overviews and the tickets system at 1248, and for the
   other large pages its 1 s answer is still the search's starting point (each panel alone in its row: rows = shown).
   Even 6 s leaves the Overviews far from optimal at the lower levels (white space, length).
3. **The priorities make pages long.** Questions first, length ninth: the solved pages show 25 to 60 % more panels
   and are 1.5 to 4× taller than today's. This is a design choice for the owner, not a solver property: e.g. a hard
   bound on screens, or length above some question tiers.
4. **Encoding lessons.** A grid column computed by an aggregate over unknowns grounded for minutes (fixed by a chain);
   a "start each panel alone, full width, YAML order" domain heuristic took the first answer on the Overview from none
   in 10 s to 0.75 s; preferring model-guided optimisation (`bb`) over core-guided (`usc`) gives answers early.
   clingo-wasm ignores `--time-limit`: the deadline is kept by stopping its worker (`restart`) and taking the last
   answer it streamed.

## Round 2 (2026-12-06): Z3, and the component as an unknown

### The component and its options as unknowns (both backends)

docs/solver/MODEL.md §0 names the gap in round 1: the panels were not unknowns, only their presence, form and place.
Round 2 makes **the component and its options** unknowns over the Bible's legal set, for clingo and Z3 alike
(`lib/layout/alts.ts`, facts only):

- **legal set (shape)**: from the answer's characteristics the page already measured (rows, columns, series), the
  renderings DESIGN-BIBLE.md 2.15 allows that shape among the general components: a series → time chart, stat, table;
  a table → table; of one row → stat; of a label and a value → bars. Special components (diagram, spans, log,
  document, decisions) draw what only they can and stay themselves.
- **options with finite domains**: a stat's sparkline (on, off), a time chart's legend (below, at the lines' ends).
- **conveyance** (MODEL.md §1.5, a placeholder for review): a stat conveys a value (with a sparkline also a trend), a
  table a value and a comparison over its rows, bars a comparison, a time chart a trend and a comparison over its
  series. A rendering is legal only if it conveys everything the panel's own does.
- **size functions as constraints**: each legal rendering's forms at each span come from the same size functions
  (contract.ts, the vocabulary's ladder), so a form fixes component, options, width and height at once: a table
  constraint over (component, options, span, fit, height). In clingo it is `form/8` plus `formalt/3`; in Z3, `f_i`
  with one implication a form.
- **a preference level**: "each panel drawn in its own rendering" (level 3, below page length, above the YAML's
  sizes), so a swap happens only when it buys something at a higher level.
- the page draws the chosen component (`decided.ts`, the panel's `panel:` and `draw:` replaced), and both the live
  page and the bench lay the panel out with the chosen rendering's own size function.

On the 14 pages this offers 0 to 9 panels a page a choice (e.g. 9 on chirp's Overview, 7 on the tickets system); the
solvers swap 0 to 4 of them (e.g. Readings drawn as a time chart with its legend at the lines' ends on the `$system`
Query page, a one-series time chart drawn as a stat with its sparkline).

**What of MODEL.md each backend covers so far** (both identically, since both read the same facts and rules):

| MODEL.md | clingo | Z3 | not yet |
|---|---|---|---|
| §2 `used(p)` (shown, folded, unused) | yes | yes | |
| §2 `component(p)`, `options(p)` | yes, over the Bible's legal set for the general components, 2 option domains | yes, the same | special components; more option domains (stacking, scale, sort, columns shown) |
| §2 `width(p)`, `height(p)` from size functions | yes (forms) | yes (forms; heights are integer terms) | heights chosen where a component scrolls are forms, not a free height |
| §2 `row(p)`, place in the row | yes (atoms per row and slot) | yes (two integers a panel) | `x`, `y` as free coordinates |
| §2 `writes`, `reads` (filter links) | yes (one per dimension, from the query hierarchy's options) | yes | links between scopes from the scope graph |
| §2 `answers(p)`, `template(p)`, `scope(p)` | no: each candidate's question, query and scope are still fixed by `candidates.py` | no | the question and template grammar (§8.3) |
| §1.4 data characteristics | rows, columns, series, tiles, text, emptiness | the same | time span and resolution, distinct values, ranges, off/warning, volatility |
| §4 constraints 1-3, 5-9 | as the eleven named rules (Bible legality and size legality as the form table) | the same | §4.4 conveyance at a quality; §4.10 causal order |
| §5 preferences | 18 lexicographic levels | the same 18 | §5's order differs in places (round 1's): the owner to decide |
| §6 why not, solve | yes | yes | check a hand-built page, complete a partial one (both are assumptions on the same model) |

### Z3: the encoding (lib/layout/z3/smt.ts, SMT-LIB 2 over linear integer arithmetic)

The same facts (`model.ts`), the same eleven named hard rules and the same 18 levels as page.lp, written by the page as
SMT-LIB text, so the same text is solved in the browser (wasm) and on the server (Python). Z3's arithmetic changed the
encoding in three places, all for the better:

- **positions and heights are integer terms**, not atoms grounded per value: each panel has a row `r_i` and a place
  `k_i` (two integers, no row × slot grid of booleans); its row's top `y_i` is a chain (the next row's top is this
  row's top + its height + the gap), its row's height `rh_i` the tallest in it, the page's height the lowest bottom.
  clingo had to stop grounding `y` at the fold (it grounds every value); Z3 states it once.
- **white space is linear**: a sum over panels of (its row's height − its own), not rows × counts.
- **a titled row is contiguous** by two integers (its first and last row) instead of counting run starts.

Every hard rule is guarded by a literal `rule_NAME`; a panel asked about is required by `need_i`.

**The optimisation.** Z3's own lexicographic optimiser (νZ, `(set-option :opt.priority lex)` with one `minimize` a
level) was tried first and is the wrong tool here: within 1 s it found **no layout at all** on 17 of the 28 pages
(none of the large ones), because it optimises the first level before it reports any model. What is used instead
(`ergostat/layout/z3solve.py` on the server; its twin in `lib/layout/z3/solve.ts` in the page) drives Z3's ordinary
solver, anytime and still exactly lexicographic:

1. a **first layout from a start** (each panel the page gives on the page, alone in its row at the full width, heads
   first, then what the page is for, then the YAML's order: clingo's domain heuristic, as assumptions); the start's
   assumptions an unsatisfiable core names are dropped until the rest hold;
2. **each level in turn**, highest first: a binary search between what is proved and what is had, the level fixed at
   its optimum once proved, then the next;
3. at the deadline, the best so far and **how many levels are proved** (said on the page).

The search, not the solver, decides the order of work; the solver decides everything else. A plain satisfiability
check without the start took up to 4 s on chirp's Overview; with it, 0.34 to 0.67 s over the runs.

### Z3 in the browser: cross-origin isolation, tried

- The npm build is emscripten with pthreads: `z3-built.js` aborts without SharedArrayBuffer ("pthreads are not
  available"), which a page has only when `crossOriginIsolated`.
- ergostat now sends `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: credentialless` on
  every answer when started with `ERGOSTAT_ISOLATE=1` (web/server.py `_send`; off by default on the branch).
- **What it breaks:** nothing found. The page loads nothing cross-origin (no CDN, fonts or iframes in `web/ui`);
  `credentialless` still loads cross-origin images in documents (without cookies), where `require-corp` would block
  them; a link opened in a new window loses `window.opener` (unused). Both sides of the demo (the password proxy and
  the cloudflared quick tunnel) pass the headers through: Chromium through the tunnel is isolated and runs Z3 in the
  page. Chromium and WebKit load the pages with zero errors.
- **Safari** (WebKit) does not support `credentialless`, so it is not isolated; the page then asks the server
  (`POST /api/layout/z3`, the optional extra `solver`). Tried in WebKit: the layout comes from the server.
- **Cost:** the wasm is 39.2 MB (9.0 MB gzipped; ergostat serves it uncompressed today): about 5 s through the tunnel
  the first time, cached after; it is fetched only when the backend is z3. Not committed (`.gitignore`): `npm run build`
  copies it from node_modules beside the app.
- In wasm Z3 runs single-threaded and about 3 to 5× slower than native, like clingo-wasm; the page waits past the 1 s
  deadline for a first layout (up to 8 s), then stops improving.

### Measurements (round 2: the same 14 pages × 2 widths, the new model, the same rules and 18 levels)

Native: clingo 5.8.3 (Python, `--opt-strategy=bb --heuristic=Domain`, one thread) and Z3 (`z3-solver` 5.4.1,
Python, the driver above, one thread), each given 1 s and then 3 s. Browser engines: clingo-wasm 0.6.0 and z3-solver's
wasm (its node build: the same wasm), each with the page's own driver, 1 s. "Better" compares the two cost vectors
lexicographically (the same 18 levels, highest first). Mac (M-series), one run each; today's search at its shipped
budgets for reference.

| page | clingo ground / first ms | clingo proved (1 s) | z3 first ms | z3 levels proved (1 s) | better at 1 s | better at 3 s | clingo-wasm first ms | z3-wasm first ms | z3-wasm levels proved | better in wasm (1 s) | search ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| aws-agents@1248 | 146 / 314 | no | 116 | 2/18 | clingo | z3 | 532 | 786 | 2/18 | clingo | 2031 |
| aws-agents@480 | 92 / 161 | no | 115 | 6/18 | z3 | clingo | 425 | 738 | 2/18 | clingo | 451 |
| aws-goal@1248 | 53 / 89 | no | 82 | 7/18 | z3 | z3 | 350 | 357 | 6/18 | clingo | 123 |
| aws-goal@480 | 38 / 62 | no | 43 | 7/18 | clingo | clingo | 301 | 243 | 7/18 | clingo | 15 |
| aws-goals@1248 | 109 / 201 | no | 87 | 2/18 | clingo | z3 | 555 | 509 | 2/18 | clingo | 2247 |
| aws-goals@480 | 63 / 111 | no | 62 | 7/18 | clingo | clingo | 412 | 407 | 2/18 | clingo | 52 |
| aws-overview@1248 | 449 / 950 | no | 338 | 2/18 | clingo | clingo | none | 2286 | 2/18 | z3 | 2674 (round 1) |
| aws-overview@480 | 218 / 666 | no | 296 | 2/18 | clingo | clingo | none | 1737 | 2/18 | z3 | 279 (round 1) |
| aws-materialization@1248 | 13 / 17 | yes | 5 | 18/18 | same | same | 189 | 85 | 14/18 | same | 8 |
| aws-materialization@480 | 8 / 11 | yes | 4 | 18/18 | same | same | 22 | 31 | 18/18 | same | 1 |
| aws-q-goal@1248 | 8 / 9 | yes | 4 | 18/18 | same | same | 15 | 34 | 10/18 | same | 3 |
| aws-q-goal@480 | 5 / 6 | yes | 3 | 18/18 | same | same | 14 | 26 | 18/18 | same | 0 |
| aws-q-materialization@1248 | 5 / 6 | yes | 2 | 18/18 | same | same | 13 | 17 | 18/18 | same | 0 |
| aws-q-materialization@480 | 4 / 5 | yes | 2 | 18/18 | same | same | 8 | 13 | 18/18 | same | 0 |
| aws-q-system@1248 | 18 / 24 | no | 12 | 10/18 | z3 | z3 | 180 | 84 | 7/18 | clingo | 6 |
| aws-q-system@480 | 9 / 11 | yes | 8 | 14/18 | same | same | 209 | 65 | 7/18 | clingo | 1 |
| aws-tickets@1248 | 233 / 459 | no | 193 | 2/18 | clingo | clingo | 867 | 1142 | 2/18 | clingo | 763 |
| aws-tickets@480 | 102 / 205 | no | 117 | 2/18 | clingo | clingo | 588 | 852 | 2/18 | clingo | 61 |
| farm-goals@1248 | 105 / 183 | no | 93 | 2/18 | clingo | clingo | 494 | 584 | 2/18 | clingo | 1094 |
| farm-goals@480 | 59 / 106 | no | 67 | 7/18 | clingo | clingo | 433 | 399 | 2/18 | clingo | 47 |
| farm-overview@1248 | 199 / 442 | no | 214 | 2/18 | clingo | clingo | none | 1595 | 2/18 | z3 | 1678 (round 1) |
| farm-overview@480 | 123 / 289 | no | 262 | 2/18 | clingo | clingo | 638 | 2351 | 2/18 | clingo | 107 |
| farm-materialization@1248 | 25 / 34 | no | 17 | 8/18 | z3 | clingo | 288 | 133 | 7/18 | z3 | 14 |
| farm-materialization@480 | 14 / 20 | yes | 14 | 7/18 | clingo | clingo | 237 | 90 | 7/18 | clingo | 4 |
| farm-q-materialization@1248 | 10 / 14 | no | 6 | 12/18 | z3 | z3 | 63 | 43 | 10/18 | z3 | 2 |
| farm-q-materialization@480 | 7 / 9 | yes | 4 | 18/18 | same | same | 203 | 28 | 8/18 | clingo | 0 |
| farm-q-system@1248 | 33 / 47 | no | 18 | 10/18 | z3 | z3 | 95 | 173 | 7/18 | clingo | 6 |
| farm-q-system@480 | 16 / 22 | no | 17 | 7/18 | clingo | clingo | 210 | 129 | 7/18 | clingo | 2 |

Counts, Z3 better / the same / clingo better: **native 1 s 6 / 8 / 14; native 3 s 6 / 8 / 14; wasm 1 s 5 / 6 / 17**
(in wasm, clingo-wasm has no layout by 1 s for three Overview page-widths, where Z3-wasm has one after 1.6 to 2.4 s,
not the same deadline: counted as Z3's). By size, native at 1 s: on the 14 small page-widths (the materialization and
Query pages) Z3 is better on 4, the same on 8 (most proved optimal by both), clingo on 2; on the 14 large ones (a goal,
Goals, Agents, the Overviews, the tickets system) Z3 is better on 2 (a goal at 1248, Agents at 480), clingo on 12. **Caveat:** the Mac was shared with
other sessions' test suites (load average 15 to 17) for every run, and an anytime answer at a deadline varies from run
to run (a repeated Z3 run at 1 s moved 18 of the 28 cost vectors, both ways; the table is the last run, after a fix that
dropped a duplicate rendering from the facts); the small pages' proved optima do not move.

- **Time to the first layout**: Z3 native 2 to 340 ms on every page (clingo native 5 to 950 ms). Z3 parses the page's
  text in 1 to 47 ms; clingo grounds it in 4 to 449 ms.
- **Proved**: both prove the small pages optimal at all 18 levels (Z3: the Query pages in 3 to 450 ms). On the large
  pages neither proves; Z3 proves only the first 2 levels by 1 s (2 to 10 by 3 s), and on most of them its answer leaves
  2 or 3 questions of importance 1 and 0 off the page where clingo's leaves none: on those pages clingo is better at the
  highest levels, Z3 better lower down (chirp's Overview: page 688 units long and nothing left out of a form, against
  860 and 23 fit steps).
- **Why not, native**: a panel the rules forbid is answered from an unsatisfiable core in **10 to 12 ms** with Z3
  (minimal set included), 35 to 210 ms with clingo (multi-shot). A panel that is possible (kept off by a preference) costs
  Z3 about 0.6 s to name the level (a short search with the panel required); clingo's bench only says "possible".
- **Why not, in the browser**: Z3-wasm 16 to 120 ms a forbidden panel (the page's program read once); the large pages'
  satisfiable checks do not finish within the 3 s budget without the start. clingo-wasm re-grounds per question:
  0.27 to 2.2 s (round 1).
- **Sizes**: clingo 2.6 MB wasm / 0.93 MB gzipped, `clingo` wheel 1.3 MB; Z3 39.2 MB wasm / 9.0 MB gzipped,
  `z3-solver` wheel 39 to 46 MB.

### What round 2 shows

1. **Z3 is a real option, in both places**: one SMT text, solved in the page (isolated browsers) or on the server
   (everything else), with the same rules, levels and cores. The owner was right that its exclusion was unfounded.
2. **Neither backend is better everywhere at 1 s.** Z3 is faster to a first layout and to cores, and better on small
   and medium pages; clingo is better on the large ones, at the levels that matter most (questions on the page). The
   difference is the search on the high levels, not the model: Z3's levels are bounded one constraint at a time,
   clingo's model-guided optimisation moves all levels at once with its domain heuristic.
3. **Z3's own optimiser (νZ) is not usable at this size within 1 s;** the anytime driver is what makes Z3 work.
4. The page lengths of round 1 stay: the priorities put questions above length (a choice for the owner).

### The live demo

ergostat from this branch on a copy of examples/aws-sim (AI off), behind the read-only password proxy and a cloudflared
quick tunnel. In the browser's console: `localStorage["ergostat.solver.backend"] = "z3"` (or `"clingo"`, or
`"search"`), `localStorage["ergostat.explain"] = "on"`, reload. With a solver set the page draws the solver's layout when
it arrives (the quick search shows meanwhile; before, it was only remembered for the next load, so a read-only page
never showed it), the Query page included (it solved on the main thread with the search only). The explain overlay's
"Why not" lists the solver's conflict sets (the rules that forbid a panel, else the first preference it would cost), and
its log says where Z3 ran ("in the page (Z3 wasm)" or "on the server").

## Options for the owner

- **A. clingo in the browser** (round 1): one rule file, no server dependency, 0.93 MB. Slow on the large pages in wasm
  (no layout by 1 s on three of the four Overview page-widths); why-not re-grounds per question (seconds).
- **B. clingo on the server** as an optional extra (`clingo` 1.3 MB): native speed, the best answers on the large pages
  at 1 s, multi-shot cores (35 to 210 ms).
- **C. Z3 on the server** as an optional extra (`ergostat[solver]`, `z3-solver`, 39 to 46 MB): the fastest first
  layout and cores (10 ms), the best on small and medium pages; needs a better search on the high levels of large
  pages (a stronger start, levels solved together by a core-guided MaxSAT, or its levels warm-started from clingo's
  kind of answer).
- **D. Z3 in the page, the server for Safari** (the demo): no server work for isolated browsers, 9 MB to fetch once,
  `ERGOSTAT_ISOLATE` headers (nothing found broken); Safari falls back to C.
- **E. CP-SAT on the server**: not taken further (21 MB plus pandas, a second encoding).
- Whichever is chosen: the model (MODEL.md) is the work; the backends are encodings of it. Round 2's alternatives are
  the first step of §2's unknowns; questions, templates and scopes as unknowns are still to do (§8.3). The rules and
  levels are proposals for the owner to decide.

## Files (on main; first written on branch `solver-backends`)

- `ergostat/web/ui/src/lib/layout/model.ts`: the page as facts
- `ergostat/web/ui/src/lib/layout/asp/page.lp`, `facts.ts`, `solve.ts`: the constraint model, its facts, the solve,
  decoding, and why-not
- `ergostat/web/ui/src/lib/layout/solve.ts`: `decision` (a solver's answer drawn as it is) and forced rows
- `ergostat/web/ui/src/lib/env.ts`, `solve.worker.ts`, `components/panels/DashboardView.tsx`: the
  `ergostat.solver.backend` switch (off)
- round 2: `lib/layout/alts.ts` (the Bible's legal renderings, options and conveyance, as facts), `decided.ts` (a
  decision laid out with the chosen rendering), `z3/smt.ts` (the model as SMT-LIB), `z3/solve.ts` (Z3 in the page, or
  the server; the anytime lexicographic driver; why-not), `ergostat/layout/z3solve.py` (the server's twin),
  `web/server.py` (`POST /api/layout/z3`; `ERGOSTAT_ISOLATE=1`: COOP/COEP), `pyproject.toml` (the extra `solver`),
  `pages/query/SliceView.tsx` and `components/panels/DashboardView.tsx` (the solver's layout drawn when it comes; the
  chosen component drawn), `inspect/Overlay.tsx` ("Why not" from the solver), `tests/test_layout_z3.py`
- the benches (scratchpad `solverlib/bench`): `dump.ts` (models from captured pages), `aspspike.py`, `aspcore.py`,
  `whynative.py` (native clingo), `e2e.ts` + `build.mjs` (clingo-wasm end to end), `cpsat_spike.py`, `base.ts`
  (today's search); round 2: `smtdump.ts` (the SMT text of each page), `z3bench.py` (νZ), `z3lex.py` (the server's
  driver), `zwasm.ts` (Z3's wasm with the page's driver), `compare.py` (the table above)
