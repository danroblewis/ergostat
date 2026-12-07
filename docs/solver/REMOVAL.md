# What the constraint model replaces: the removal inventory

Status: **for the owner, before anything is deleted** (2026-12-06). Nothing listed here has been removed. The page's
constraint model (`ergostat/layout/z3page.py`, [MODEL.md](MODEL.md), [THRESHOLDS.md](THRESHOLDS.md)) lays out the Query
page behind `localStorage ergostat.solver.backend = "model"`. This lists every file of the earlier approaches, whether
the model uses it, and what replaces it, so the owner can decide what goes once the model is the default.

Legend: **keep**: the model uses it; **replaced**: the model does its job, delete once the model is the default;
**replaced in part**: some of it is used; **decide**: depends on a decision of the owner's.

## The hand-written search and its summed terms (the page, TypeScript)

| file | lines | what it does | the model uses it? | what replaces it |
|---|---|---|---|---|
| `web/ui/src/lib/layout/solve.ts` | 1,078 | the anytime row search scoring layouts by demerits summed; rows, spans, forms, folds, filter links | no (drawn meanwhile, while the model solves) | `z3page.solve`: variables, predicates, rule families, aspirations, preferences. **Replaced**, except its filter links (`links`, `narrowed`): the model has no link variables yet (MODEL.md §4.5, 4.6): **decide** whether links come next or the slice page goes without them |
| `web/ui/src/lib/layout/solve.worker.ts` | 16 | runs the search off the main thread | no | the server's solve thread (`web/layout_solve.py`). **Replaced** |
| `web/ui/src/lib/layout/terms.ts` | 509 | the fifteen placeholder terms (position, coverage, length, waste, stretch ...) with weights | no | the rule families with thresholds (legible, dense, first screen filled, no holes, takeaways ...). **Replaced** |
| `web/ui/src/lib/layout/registry.ts` | 368 | the scoring modes (`weighted`, `currency`, `validated`), each term's weight or currency rate | no | thresholds and families as settings (`page-solver:`). **Replaced** |
| `web/ui/src/lib/layout/status/*.json`, `status/index.ts` | – | each reader term's validation status | no | **replaced** with the terms |
| `web/ui/src/lib/layout/trace.ts` | 430 | the counterfactual "why this" trace (score differences) and the `Conflict` shape | the `Conflict` shape only | the model's why-not cores fill `SolveTrace.conflicts` (`lib/layout/modelSolve.ts layoutOf`). **Replaced in part**: keep `Conflict` and the overlay's conflict list; the counterfactual half goes |
| `web/ui/src/lib/layout/questions.ts` | 49 | the questions a page answers, weights | no | the takeaways (`layout/takeaways.py`). **Replaced** |
| `web/ui/src/lib/layout/facts.ts` | 461 | `PanelFacts` from an answer, for the search | no | `layout/characteristics.py` + `generator.py`. **Replaced** (the old backends and the explain overlay read it today) |
| `web/ui/src/lib/layout/description.ts`, `geometry.ts`, `split.ts`, `memory.ts`, `motor.ts`, `perception.ts`, `contract.ts` | 155–294 each | the search's page description, its geometry for the reader models, its remembered layout, motor and perception helpers, the form ladder | `description.ts`'s `GAPS` and types; `contract.ts`'s ladder is `vocabulary.py`'s twin | **replaced**, except `GAPS` (move to `modelSolve.ts`) and whatever the elements overlay needs |
| `web/ui/src/lib/layout/readers/m1…m8, viewport.ts, *-params.json` | ~2,000 | the reader models as scored terms | the M1 and M2 **parameters** (`m1-params.json`, `m2-params.json`) | `layout/elements.py eyes`: the eye models as constants of each rendering at each span (the owner: characterise, never a whole-page loop). **Replaced**; keep the two params files (the Python reads them) |
| `web/ui/src/lib/layout/readers/eyes-elements.ts` | 193 | the element eye models over a whole page | no | `layout/elements.py` (its essentials, ported: M1 prior and content utility, M2's chain with a background state, E[min(T, B)]), per panel alone. **Replaced** for the solver; the explain overlay still draws it (**decide**) |
| `web/ui/src/lib/layout/elements/*` | ~1,100 | measured and predicted elements, data-ink, the explain overlay | its data-ink rules (TEMPLATE_ROLES, ink by area), ported to `layout/elements.py` | **keep** (measurement and the overlay); its predictor's residuals (span- and table-heavy panels read high) are a fact to fix in both |

## The solver-backends prototype (clingo, the earlier Z3 encoding)

| file | what it does | the model uses it? | what replaces it |
|---|---|---|---|
| `web/ui/src/lib/layout/asp/{page.lp, facts.ts, solve.ts}`, `clingo-wasm` | the page as answer-set rules, solved in the browser | no | `z3page.py`. **Replaced** |
| `web/ui/src/lib/layout/z3/{smt.ts, solve.ts}`, `z3-solver` (npm), `ERGOSTAT_ISOLATE` (COOP/COEP) | the page as SMT-LIB text, solved in the page or on the server | no | `z3page.py` on the server. **Replaced** |
| `web/ui/src/lib/layout/{model.ts, alts.ts, decided.ts}` | the prototype's instance, alternatives and decisions | no | `z3page.instance`, `read`. **Replaced** |
| `ergostat/layout/z3solve.py`, `POST /api/layout/z3`, `tests/test_layout_z3.py` and its fixtures | the server side of the prototype's Z3 | no | `POST /api/layout/solve` (`web/layout_solve.py`). **Replaced**; the `solver` extra stays (z3-solver, shared) |
| `docs/solver/proposals/solver-backends.md` | the prototype's measurements | – | keep as history |

## The judge and the weights

| file | what it does | the model uses it? | what replaces it |
|---|---|---|---|
| `scripts/page_judge/{fit.py, judge_model.py, gen.py, serve.py, index.html, many.ts, hook.patch}` | the judging page: the owner picks between layouts, weights fitted to the picks | no | no weights: thresholds the owner sets (`page-solver: thresholds:`), families switched on and off. **Replaced** (a pick could still tune a threshold: **decide**) |
| `docs/solver/proposals/weights-from-picks.md` | the weight-fitting proposal | – | **replaced** |
| `docs/SOLVER-RULES.md` | the registry of reader terms and scoring modes | – | THRESHOLDS.md's families. **Replaced** once the model is the default |

## The critic and the scope terms

| file | what it does | the model uses it? | what replaces it |
|---|---|---|---|
| `ergostat/layout/critic.py` (829 lines), `ergostat check --layout`, `cli/status.py` | rules judging a hand-built page | no | MODEL.md §6 "check a hand-built page": the YAML's placement assumed, the core of families it breaks. **Not built yet**: keep until it is |
| `ergostat/layout/colour.py` | the critic's colour checks | no | **decide** with the critic |
| `ergostat/layout/gate.py` | the reader terms' validation gate | no | **replaced** with the terms |
| `ergostat/layout/comfort.py` | M7's edge density, for its term | no | **replaced** (a first-screen busyness rule would be a new family: a proposal) |
| `docs/solver/proposals/scope-terms.md`; `DashboardView`'s and `solve.ts`'s scope terms | the scope graph as summed terms | the scope graph as a **fact** (relevance: each takeaway's distance, `takeaways.distances`) | the `relevant` family. **Replaced** |
| `docs/solver/proposals/m1…m8*.md` | the reader models' proposals | M1/M2 parameters | keep as the record of the models; mark superseded |

## Kept: the generator's layer (the model's inputs)

| file | role in the model |
|---|---|
| `ergostat/layout/characteristics.py` | each answer's facts (now also a diagram's drawn size, passed by the page) |
| `ergostat/layout/catalogue.json`, `catalogue.py` | the Bible as data: shapes, options (now a table's `columns`: long text columns left out), sizes, conveyance |
| `ergostat/layout/vocabulary.py` | the size functions and skeletons (`H[w]`, legibility, elements) |
| `ergostat/layout/generator.py` | every legal rendering with its constants |
| `ergostat/layout/perception.py` | M3's misread knee, in the generator's conveyance |
| `ergostat/layout/takeaways.py` | the takeaways, their importance, conveyance, load, redundancy and distance |
| `ergostat/layout/elements.py` (new) | predicted elements, data-ink, the eye constants |
| `ergostat/modelquery/candidates.py` | today's candidate generation (the plan's `candidates`), offered to the model beside the slice's sections. MODEL.md §8.3 (questions and templates) would replace its per-kind lists: **decide** |
| `ergostat/layoutmemory.py` | the layout last seen; the model keeps its previous solve in the server process for stability (a soft preference). **Decide** whether the solved layout becomes that object (persisted, shared) |

## Pages not yet on the model

The Query page's slice view is wired. The Overview and the other dashboards (`DashboardView.tsx`, `SolvedDashboard`)
still use `solve.ts`; wiring them is the same three steps as the slice view (send the panels and their drawn sizes,
draw the model's placement with `useMasonry`, keep today's layout meanwhile). Until then `solve.ts`, `terms.ts` and
`registry.ts` cannot be deleted.
