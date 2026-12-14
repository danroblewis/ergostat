# The generator's layer: data characteristics, the catalogue, the renderings

Status: **built** (2026-12-06), steps 1 and 2 of MODEL.md §8, and the renderings half of the instance MODEL.md §2
describes. Solver-independent: no backend reads it yet, nothing here chooses. The conveyance qualities are a proposal
(proposals/conveyance.md). The question and template grammar (§8 step 3) and the candidates it makes are not here:
`ergostat/modelquery/candidates.py` is unchanged.

```
a candidate's query ──ask──▶ its answer ──characteristics.py──▶ facts ──generator.py + catalogue──▶ R_p, constants
```

## 1. Data characteristics (`ergostat/layout/characteristics.py`)

`characteristics(answer)` reads one model query's answer (modelquery/answer.py; `GET /api/query`'s result) and returns
plain facts. Pure, standard library, one pass (289 real answers in 0.05 s). Every answer: `shape` (the Bible's),
`panel` (the kind its query named), `profiles` (S2's column profiles it plays), `empty`, `count`, `states` (`off` and
`warning`: the rows, loops or nodes the page draws red or amber, by ergostat's own words, show.py STATUS_STYLE, and a
failed run). By shape:

| shape | facts |
|---|---|
| series | `series`, `points`, `time` (from, to, span, step, points), `measures` (each one's min, max, unit, kind), `range`, `units`, `kinds` (level, rate, count), `roles`, `candles`, `volatility` (each series' coefficient of variation, changes, changes per hour) |
| table, pivot, schema | `rows`, `total`, `columns`, `column` (each: type, role, distinct, nulls, characters max/p90/mean, unit, min/max), `dims` (distinct values a dimension), `measures`, `units`, `time` (from its time columns); spans: `lane`, `lanes`, `spans`, `lane_chars`; pivot: `hierarchy`, `groups_per_level`; schema: `fields`, `states_declared`, `items`; series cells' `volatility` |
| distribution | `n`, `nulls`, `distinct`, `bins`, `groups`, `range` |
| points | `series`, `points`, `order`, `measures` (x and y), `time` |
| response | `has`, `points`, `poles`, `zeros`, `supported` |
| graph | `nodes`, `edges`, `layers`, `breadth`, `density`, label characters |
| dynamics, control, process | `nodes`, `edges`, `layers`, `breadth` (laid out left to right, a cycle's closing edge left out), `node_kinds`, `loops`, label characters; `causal_loops`, `rows` (loops), `materializations` |
| log | `events`, `total`, `types`, `items`, `dims`, `time`, events per hour |
| document | `format`, `fields`, `chars`, `lines`, `label_chars` |

Example, real (aws-sim, agents' events per minute by kind, `as time-chart`):

```json
{"shape": "series", "panel": "time-chart", "series": 3, "points": 121,
 "time": {"span": 3580, "step": 30, "points": 121}, "range": {"min": 0, "max": 50}, "units": ["per minute"],
 "kinds": {"count": 3}, "volatility": [{"name": "agent.failed", "n": 121, "cv": 11.0, "changes": 2, "changes_per_hour": 2.01}, ...],
 "empty": false, "states": {"off": 0, "warning": 0}}
```

and a goal's runs asked `as spans`: `rows 3, columns 24, states {off: 3}` (three failed), `profiles [spans]`,
`lane block, lanes 1`, `units [MB, s, usd]`; its Blocks diagram: `nodes 10, edges 9, layers 6, breadth 3, loops 1`.

No TS mirror yet: the page's solver reads its own `AnswerFacts`. When the browser needs these, a mirror is held equal
by a test, as the vocabulary is.

## 2. The catalogue (`ergostat/layout/catalogue.json`, read by `catalogue.py`)

One JSON file, the one source (Python reads it; the page can import it). For each component C1–C18 (the three diagrams
one entry, `diagram`, as the page draws them):

- `accepts`: the shapes it draws, with the condition and how (the Bible's §2.15 and its headings, lib/pivot.ts
  `cannot`, the model query's `as` words);
- `options`: those the generator varies, each a finite domain whose values spec/dashboards.py DRAW_WORDS allows (or
  the panel's own `height`: fit, box, tall). Options that bind data (which column, its words) are the query's, not a
  choice; options that change nothing a constraint reads are left out;
- `size`: where the size function comes from and how it is held. `vocabulary`: ergostat/layout/vocabulary.py's ladder
  and skeletons (table, stat tiles, time chart, spans held within 2 px by tests/test_react_layout_skeleton.py; bars,
  document, log, decisions and the diagrams estimates). `rule`: catalogue.py's, read from the drawing code: the chart
  families (C13–C17) the page's box (FamilyFrame: the canvas follows the box: 288 px, 432 tall), the graph (C6)
  StateGraph's chip layout, the transcript its 560 px scroll. Each with a `tolerance` the drawn page is held to;
- `forms`: the forms it takes, by width (whole from 420 px, narrow from 260, tiny below) or by height (the spans strip);
- `conveys` (+ `forms_convey`, `form_convey`, `split_convey`): the proposal in proposals/conveyance.md;
- `legibility`: the floors it is held to (`floors`: words 10 px, a click target 24 px, a plot 80 px a side, nothing
  cut at its edge), each with its source (`sources`);
- `affordances`: the selections it can send (`emits`: a gesture on a dimension, `key` its answer's key column, `lane`,
  `series`, `node`, `time`) and what narrows it (`accepts`: time, the answer's own attributes).

**Held** by tests/test_layout_catalogue.py (every Bible component present once; accepts ⊇ the Bible heading's shapes
and the page's and the model query's; each option declared in DRAW with allowed values; every conveyance 0–1 with
sources; the grid equal to description.ts; the rules' numbers equal to the CSS and StateGraph.tsx; the gestures a form
keeps the vocabulary's) and by tests/test_react_layout_catalogue.py (each component the vocabulary's test does not
hold, drawn at 1150, 640, 420 and 300 px on a fixture page, its height against the prediction from its answer's
characteristics, within its tolerance). Measured (2026-12-06): the five families and the log in its box exact (0 px),
a fields document 0.0, the state graph 0.0, bars 12.1 (the vocabulary leaves out bars' heading row: said, tolerance
14), the dynamics diagram 16 to 48 (an estimate from its parts, tolerance 64). Decisions and the transcript are not
drawn there (no inbox, no session on the fixture's record): their sizes are unheld.

## 3. The renderings (`ergostat/layout/generator.py`)

`renderings(chars)` lists every legal rendering R_p of one candidate: a component that accepts its answer, each
combination of options its answer allows, each form; per rendering the constants MODEL.md §2 names:

- `wmin`, `wmax`: the spans (1–12) over which the page draws that form (a span is `floor(span/12 × (1150 + 24) − 24)`
  px, the solver's own: lib/layout/solve.ts `pxOf`, band wide);
- `H[w]` (px), `legible[w]` (0/1) and `why[w]` at each span in that range;
- `conv[k]` for the seven answer kinds;
- `emit[d]`, `acc[d]`: a gesture is emitted only when the form keeps it and its click target is at least 24 px (so a
  22 px lane's click and a 12 px line-end name are not selections);
- `sized`: exact or estimate (the catalogue's tolerance).

An empty answer gets one rendering, its component's words for nothing, conveying nothing. `instance(candidates)` does a
page. On the 14 captured pages (tests/fixtures/generator/pages.json: every model-query candidate re-asked of copies of
aws-sim and the farm; tests/test_layout_generator.py): 273 candidates, 64 empty, **2,157 renderings** in about half a
second:

| page | candidates (empty) | renderings |
|---|---|---|
| aws-overview | 39 (6) | 328 |
| aws-agents | 22 (3) | 251 |
| farm-overview | 32 (8) | 269 |
| farm-goals | 22 (5) | 210 |
| aws-goals | 22 (4) | 207 |
| farm-materialization | 20 (1) | 200 |
| aws-tickets | 29 (10) | 194 |
| aws-goal | 28 (8) | 116 |
| aws-q-system | 10 (1) | 100 |
| farm-q-system | 13 (6) | 92 |
| aws-materialization | 19 (9) | 85 |
| farm-q-materialization | 6 (0) | 48 |
| aws-q-goal | 6 (1) | 33 |
| aws-q-materialization | 5 (2) | 24 |

Examples (aws-goal's loop, `$slice | as control`, 10 parts in 6 layers):

| rendering | wmin–wmax | H (px) | legible | conv |
|---|---|---|---|---|
| `diagram:clipped` | 1–6 | 320 | none (words 8.8 px, under 10; cut at its edge) | structure 1, state 0.7, value 0.4 |
| `diagram:small` | 7 | 343 | none (words under the floor) | the same |
| `diagram:whole` | 8–12 | 374 | 8–12 | the same |

and agents' events per minute (three series): `time-chart[legend=below]:whole` spans 5–12, 211 px, trend 1, comparison
0.8, value 0.6, emits time; its `:sparks` spans 1–4, 102 px, trend 0.7, value 0.8, emits nothing; `[split=series]`
496 px, comparison 0.6; `stat[spark=true]:whole` 3–12, 99 px at 6, value 1, trend 0.6; `table[height=fit]:whole` 5–12,
157 px, value 1, comparison 0.5, emits `series`; `bars:whole` 88 px, comparison 1; `distribution[form=box]` the box,
legible from span 4.

## What is not here

The groups and their importance and need, scopes and overlap, causal rank, `looks[p,r,w,y]` and `seen` (the eye
facts, M1/M2 over predicted elements), and the encoding: steps 3 and 4. The size of a decisions list and of a
transcript is not yet held to a drawn page; the bars' heading row is missing from vocabulary.py (12 px); a graph's size
is StateGraph's layout without groups or node lines.
