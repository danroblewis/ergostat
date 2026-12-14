# The page model's thresholds and rule families

Status: **starting values for the owner to tune** (2026-12-06). The page's constraint model
(`ergostat/layout/z3page.py`; [MODEL.md](MODEL.md)) states each quality as a threshold over a predicate, never a
weighted sum. Each value below is a setting: a project overrides it in its main file,

```yaml
page-solver:
  thresholds: {data_ink: 45, fill_first: 60}
  families: {"eyes: looks": true, shelves: false}
  measure-after: false        # the eye loop over whole pages: an experiment, off
```

checked by `ergostat check` (an unknown name or a value that is not a number is an error). The page reads it at its
next solve; a solved page is kept per facts and settings, so a changed value solves the page again.

## The thresholds

| name | value | the rule it sets | why this value |
|---|---|---|---|
| `data_ink` | 50 % | `dense[p]`: a panel's data ink is at least this share of its ink | Tufte's data-ink ratio. The measured page data-ink was 0.50–0.98 on aws-sim's pages after the template-ink cut ([findings/template-ink.md](findings/template-ink.md)); 50 % keeps a panel whose data at least equals its template (title, headings, axis words). |
| `density` | 3 | `dense[p]`: data ink per 100 px² of its box at least | Bounds white space: a 12-wide panel 300 px tall must draw about 1,000 px² of data. Set low (a sparse diagram passes): it removes only boxes that are mostly empty. |
| `imp_first` | 8 | "takeaways first": every takeaway this important is conveyed on the first screen | The takeaways' scale (TAKEAWAYS.md): a stuck goal is 12, an off loop 10–12, a warning 7–9; 8 puts what is off or warning first and nothing routine. |
| `imp_page` | 5 | "takeaways on the page": every takeaway this important is conveyed somewhere | A loop's structure (5.5) and a step in a stock (5) are on the page; an id list (1.25–2.5) and a raw record (≤ 3) only by coverage. |
| `load_first` | 60 chunks | the first screen's load: its takeaways plus the distinct elements they rest on | The research's 40 left the first screen empty of anything but one diagram on chirp; 60 is about 4 panels of a dozen elements each (Cowan's ~4 chunks per panel, read in turn). |
| `page_screens` | 4 | the page is at most this many screens long | A slice page is read by scrolling; beyond 4 screens a panel is better left to "More". |
| `fill_first` | 70 % | "first screen filled": the first screen conveys at least this share of the importance of the `fill_count` most important takeaways | The owner (2026-12-07) decided the first screen is filled with importance, not area ("i would have settled for data density, but importance is better"). 70 %: most of what the most important few weigh, leaving room when one of them cannot be drawn legibly. Set before looking at the page. Area-based (the first version) pulled in panels of importance 1.25–2 to cover space (measured on the demo, 2026-12-06). |
| `fill_count` | 4 | ... those takeaways | About four chunks are taken in at a glance (Cowan 2001); the first screen is read at a glance. |
| `fill_page` | 75 % | "no holes", its floor: the first screen's panels cover at least this share of it (holes at most 25 %); below it the family is given up | Masonry leaves holes under short panels; 75 % bounds them without forcing equal heights. |
| `holes_step` | 5 % | "no holes", its aspiration: the first screen's holes at most this share of it, loosened by this step (5, 10, ... 25 %) before any family is given up | The owner (2026-12-07): short panels beside a good one "leave a ton of white space ... we try to fill it if at all possible". 5 %: about one 37 px strip across a 739 px screen, a row gap's worth per panel. Set before looking at the page. |
| `distance` | 1 | "relevant": a panel's part at most this many steps from the subject in the scope graph | The subject's own sections are 0, its scopes and materializations 1; a candidate from elsewhere (2+) is out. |
| `top_band` | 320 px | eyes: the top takeaway's answer element starts within this many px of the page's top | About the first third of a 900 px viewport: where the UEyes prior (M1) puts most of the first second's fixations. |
| `numbers_first` | 4 | eyes: at most this many large numbers (24 px or more) on the first screen | Large numbers compete for the first fixation (M1's content utility gives a number a high share); more than four tiles make each a fifth of the glance or less. |
| `looks_max` | 6 | eyes: the top takeaway's answer found within this many looks (its panel alone, M1 + M2 over its elements) | The research's value; off by default (below). |
| `coverage_step` | 10 % | the aspiration levels: the page's and the first screen's coverage of the takeaways' importance, raised in steps of this | Ten levels, a binary search: four checks per aspiration. |
| `solve_seconds` | 240 s | the budget of one solve: aspirations, preferences and why-not stop asking at it. Seconds of the solver's WORK (Z3's resource count, `WORK_PER_SECOND` a second), not of the clock: the same facts give the same page however loaded the machine (*Budgets* below) | The owner: up to 5 minutes per solve is fine, the previous layout shown meanwhile. |

## The rule families

Each family is one selector in the formula: switched off, none of its rules bind. A "why not" is a core of families,
minimised by deletion. When the whole set is unsatisfiable, the solver gives up the family of the core latest in this
order, says so (`relaxed`), and tries again: first screen filled, no holes, eyes: looks, eyes: competing numbers,
eyes: answer in the top band, first-screen load, more novel than shared, off shown first, takeaways first, takeaways
on the page, page length, packed, dense, earns its place (when switched on), conveys something. Legibility and no overlap are never given up.

| family | on | says |
|---|---|---|
| legible | yes | every panel is legible at its size (no words under 10 px, no plot under its floor) |
| dense | yes | data-ink and density (above) |
| conveys something | yes | every panel conveys at least one takeaway at its size |
| said once | yes | no proposition (takeaway key) said by two panels anywhere on the page; the solver picks which by the rest of the model; never given up, not in the relaxation order. Decided by the owner, 2026-12-07: "yes, never show the same takeaway twice, choose the best option considering other things in the model" (proposed first for the first screen only, after novelty was given up on $system and two near-identical tables both said "the loop holding unsolved-held is stuck") |
| not redundant | yes | one answer drawn once (one component a section); each takeaway (its redundancy key) by one panel |
| no overlap | yes | no two panels overlap (with the band's row gap) |
| shelves | **no** | panels side by side start at the same top (rows). Off: the owner (2026-12-06) asked for more flexibility than rows; the page is masonry |
| packed | yes | every panel rests on the page's top or a panel above it, its left and right edges on the page's edges or a panel beside it |
| first screen filled | yes | `fill_first` |
| no holes | yes | the first screen's holes (each column's first screen, down to the fold when the page goes on past it, that no first-screen panel covers, after each is grown within its height range), measured exactly by the packer: at most `holes_step` %, loosened a step at a time to 100 − `fill_page` % |
| page length | yes | `page_screens` |
| relevant | yes | `distance` |
| takeaways on the page | yes | `imp_page` |
| takeaways first | yes | `imp_first`, and the single most important takeaway (when one is most important) |
| off shown first | yes | a part that is off, at the subject or one step from it, is on the first screen |
| first-screen load | yes | `load_first` |
| eyes: answer in the top band | yes | `top_band` |
| eyes: competing numbers | yes | `numbers_first` |
| no wider than needed | **no** | a preference (soft, weight 1): a panel no wider than the narrowest of its renderings conveying the same takeaways. Proposed (docs/solver/proposals/review-1.md), off until the owner decides |
| coverage counts what is so | **no** | the aspirations count only takeaways drawn from data (not an absence, a bare count, a list of ids). Proposed (docs/solver/proposals/review-2.md), off until the owner decides |
| earns its place | **no** | every panel conveys at least one takeaway drawn from data (not only an absence, a bare count, a list of ids). Proposed (docs/solver/proposals/review-3.md), off until the owner decides |
| eyes: looks | **no** | `looks_max`. Off: the owner (2026-12-06) found the eye models inaccurate; the looks are computed (a constant per rendering and span) and shown, kept switchable so their use can be measured |

A takeaway that no rendering of its holders can convey within the panel rules (legible, dense) is not asked of the
page: it is listed as `unconveyable`, since a rule no page can meet says nothing about this page.

## How it is solved (`solve:`)

`benders` (the default): logic-based Benders decomposition. Z3 decides the content only: what is included, drawn
how, how wide and how tall (a step of its height range), and what is on the first screen, with every content rule and
three capacities (`fits`: the first screen's panels fit on it, as any placement of them does (below); `page length`:
the page's area at most its length's; `no holes`: when the page goes on past the first screen, its panels at their
tallest growth, each capped at the screen's height, have the area to cover it to the level, in columns × 16 px). The
packer places the chosen set masonry on the 12 columns (the lowest skyline under each), grows each first-screen panel
within its range into the space under it, measures the holes, and keeps the one of three orders with the least; when
none of the three places the first screen, an exact search does (`placeable`: every order and every column, each panel
on the skyline under it, no higher than the one before; complete, and its "none" a proof). A first screen nothing can
place comes back as a no-good that generalises, by sizes: the least of its panels still unplaceable is cut from every
first screen that holds, for each of them, a panel of its own (any section) at its span or wider and its height or
taller, beside any others (a placement of the larger would place the smaller; "holds" is Hall's condition, one count
per antichain of the set's sizes, `_hall`); a search not decided in its 200,000 steps, the first screen exactly as
chosen. One whose holes are over the
level as a no-good under that level (and every stricter one), and the master is asked again. While the level can
still be loosened a master check has 5 s of work (`HOLE_SECONDS`; *Budgets* below): an aspiration not reached in it is loosened, as the
coverage levels are. `no overlap` and `packed` are the packer's. `monolithic`: the first version, places as variables
in one formula (its `no holes` the page's cover, `fill_page`), kept to compare.

**`layout:`** (proposed, off): `masonry` (the default: the packer above) or `bands`, the page as a stack of bands from
a small catalogue (full, a main column with a side column at 8|4 or 9|3, halves, thirds), each panel in one side of
one band; `fits` and `page length` then exact in bands in the master, the packer arranging the bands
([proposals/bands.md](proposals/bands.md)). For one browser: `localStorage ergostat.solver.layout = "bands"`.

**`fits`, packing-aware (2026-12-07).** The area alone let the master propose first screens no placement can hold
(two panels over half the columns, together taller than the screen), each refused one at a time until the forty
rounds ran out. `fits` now states what every placement of a first screen satisfies, so it cuts off no placeable page
and changes no rule: at each height the panels crossing it stand side by side, a row of spans summing to at most 12.
So for each weighting `u` of the spans that no row exceeds 1 in (`row_weights`: the vertices of that polytope, the
configuration LP's dual; Fekete and Schepers' dual feasible functions), Σ u(w) · (h + gap) ≤ F + gap: the widest row
(u = 1 over half the columns: those stack), the widths a row can hold (u = 1/3 for a third: three to a row), and the
area (u = w / 12) among them, dominated. And the stacks (`stacks`): the panels over half the columns never stand side
by side, nor beside the one panel too wide to stand next to the narrowest of them, so their heights and that one's
add up within the screen. Checked: every first screen a master without them proposed and they refuse, on the
captured `$system`, its blocks and `$system | goal router-budget`, the packer could not place (sampled; tests hold
each against an exhaustive placement on random first screens).

## Budgets: work, not the clock

Every check has a budget (an aspiration level 10 s, a master check while the holes' level can still be loosened 5 s,
a why-not 10 s, the whole solve `solve_seconds`), and a check that runs out of it is "not reached", which decides the
page: an aspiration not reached is not kept, a holes' level not reached is loosened. Measured on the clock, the same
facts gave different pages as the machine's load changed (the owner's `$system`, 2026-12-07: its holes' level 5 % on
one run and 25 % on the next, 40-159 s a solve). So a budget is WORK: Z3's resource count (`rlimit`), counted per
solver at what it did in a second of the master's checks on the owner's Mac under its usual load (a load of 12-18
on 14 cores: the SMT core about 10 M a second, `WORK_PER_SECOND`; the SAT core 3 M, `FD_WORK_PER_SECOND`), so a
budget asks about what the clock's budget asked there. The same facts and settings ask the same checks with the same
budgets and get the same answers: the same page (checked: two runs of each captured request, under different loads
and Python hash seeds, the same checks, answers, places and why-nots). The clock is only a backstop, at
`solve_seconds` of it from the solve's start, for a machine so loaded that the work takes far longer.

A smaller budget is not a faster solve: at 0.3 of these, `$system` gave up "off shown first", loosened the holes'
level to 20 % and took longer (more packer rounds); `blocks` was the same (every check decided).

## Faster, the same model (2026-12-07)

Meaning-preserving changes to how it is solved, each giving the answer a check of the same formula gives:

- **The SAT core where the SMT core runs out.** The master is pure Booleans and pseudo-Boolean sums. Each aspiration
  level is asked of the SMT core as before; when it runs out, of Z3's SAT core with its native pseudo-Boolean constraints (`QF_FD`, on its own copy of
  the formula, half the budget again). Both are sound, so a decided answer is the formula's; and the SMT core's
  history, so every page after, is the one it was whenever nothing ran out (asked SAT core first, `blocks` drew 5
  panels over a 15 % holes' level where it had drawn 3 over 10 %: the same aspirations, another of the equal pages).
  Where the SMT core ran out the page was the budget's; there the SAT core can prove what was only "not reached"
  (`$system`: first-screen coverage 30 % under page 60 % unreachable in 2-4 s; the SMT core had no answer in 400 s).
  Its defaults only: `pb.resolve=rounding` was 3-5x faster but UNSOUND in z3 5.4.1: it answered unsat to four
  satisfiable coverage levels of `$system` (each a page the SMT core and the plain SAT core found and checked) and,
  incrementally, to the master after a packer's no-good; `pb.lemma_format=pb` likewise. The plain SAT core and the
  SMT core never disagreed (88 checks, every sat page checked against the formula).
- **The preferences, solution-improving** (`PREFERENCES`). The same weighted sum (own component 3, stability 2 and
  1, first screen by importance) minimised another way. Every preference is asked at once first (sat: the page as
  before). Else, from the last satisfying page, a page giving up less weight is asked for (a pseudo-Boolean bound
  under an assumption) until none is (the optimum, proved), a check runs out (`PREF_SECONDS`, 3 s of work) or the
  preferences' work is spent (`PREF_BUDGET`, 30 s). The page kept is the best found, so never worse than the first
  satisfying page. Before, a core-guided loop gave up one preference a round. On `$system` and the goal page it ran
  out at 40 rounds with every check unsat, and the page was then any satisfying one. Measured on the captured
  bodies (weight given up, before -> after): `$system` 52 -> 34 of 561, the goal page (80 sections) 47 -> 28 of 382,
  program 9 -> 7 (proved), materialization 6 -> 4 (proved), the small goal page and stocks the same. The page was drawn
  no later: goal 51 -> 36 s, `$system` 35 s both. Measured, not kept: 10 s a check (the last check ran out all
  the same, 7 s more), the SAT core for the improving checks (more rounds, the same weight, 18 s more), and a bound
  on the weight in the packer's checks after a no-good in place of the preferences kept (they ran out: goal 63 s).
- **Stability's span** as one of the section's choices at that span (pure Booleans), not `w[section] == w`: the same,
  since at most one choice is made.
- **Why-not** keeps every page any check found (`Model.pages`); a question one of them already answers yes (it
  satisfies the whole formula, the assumed families and the question: checked) is sat without a check. Before its own
  check, a question is searched for near the page solved (`Model.nearby`: every other section kept as it is there,
  the first screen's or the rest's), and all the questions are first asked together (any one of them). A sat check
  and one that runs out both answer "it can" (no core), so a witness gives the same why-not; their work is aside,
  never counted against a budget. The deletion that minimises a core drops, with each family it proves not needed,
  every other its check's own core leaves out (a core still, minimal at the end). Only an unsat answer makes a why-not, and on the captured pages every one was
  proved in under a second; the time left is in questions that are satisfiable but hard to show, or not decided.

## Height ranges

Each rendering has a HEIGHT RANGE (the owner, 2026-12-07: "insisting that component panels have a certain min/max
height and width, and that we try to fill it if at all possible"), computed by the generator (`generator.py
height_steps`): its least is its smallest legible height, its most the height up to which it still shows more of its
answer. A table and a log: from 3 rows (a heading and a few rows read as a table) up to all of them (`fit`), in steps
of 3, 5, 8, 13, 21 and 34 rows (`ROW_STEPS`, about ×1.6 each), each a height in px the panel is drawn at, the rows
below its edge a scroll away; what it conveys, its data-ink and its density are those of the rows in view (the
vocabulary's skeleton at that height). A chart and a drawing have none (one height): a taller plot reads no better past
Heer's 24 px knee (perception.py), and a drawing is fitted to its width. The master chooses a step (each a choice of
its own, pseudo-Boolean like the rest); the packer may draw a panel taller than its step, up to the tallest step of
its range that says the same to every rule (the same takeaways, load and large numbers: `grow`).

## Eye tracking

Only as constants of each rendering at each span, computed once (`elements.py eyes`: M1's prior and content utility
as the start of M2's fitted chain over the panel's own predicted elements, the panel alone on the first screen): its
answer's looks, where its answer element starts, its large numbers. Three switchable families read them; the
whole-page measure-then-refine loop the research proposed is kept only as `measure-after: true`, an experiment that
lists four other satisfying pages with their measured looks and changes nothing.

## Where a human choice still enters the model (for audit)

Every value above was set from its stated reason before the page was looked at, except where marked; none is tuned
to make a panel appear. The other human choices in the model and its instance:

- **The thresholds and the families' defaults** above (`shelves` and `eyes: looks` off by the owner's directions;
  `takeaways on the page` off because the page-coverage aspiration states the same thing without a fixed cut).
  `load_first` was raised from the research's 40 to 60 and `page_screens` from 3 to 4 after seeing chirp's page in the
  research (marked: a value chosen with the page in view).
- **The relaxation order** (`RELAX_ORDER`): which family is given up first when every rule at once is unsatisfiable:
  the qualities of placement and reading first (fill, holes, the eye rules, load), then the content's (novelty, off
  first, the takeaways), never legibility or overlap. Novelty moved after load on 2026-12-07: given up third, it let a
  table and its own filtered copy both stand on the first screen.
- **The preferences' weights**: own component 3, stability 2 (place) and 1 (span), first screen 1.
- **The instance**: the candidates are today's (`modelquery/candidates.py`'s per-kind lists and the slice's fixed
  sections): hand-written, to be replaced by the general candidate generator. A plan candidate is offered in its own
  component only (a slice section in every component that draws it): a size limit, not a principle. Another
  component than a section's own is offered only when its drawing is held to its size facts (the catalogue's
  tolerance of 2 px): an estimate-sized one (an xy plot of the runs table) drew nothing where the model placed it. Two sections
  with the same query text are one answer (the first kept). A section's distance when its takeaways carry none: 0 for
  the subject's own sections and the plan's candidates, 1 for a scope or a materialization's items.
- **The height ranges' steps** (`ROW_STEPS`: 3, 5, 8, 13, 21, 34 rows; the least, 3, the smallest legible table)
  and the master's hole unit (16 px, a row gap) and check time while the holes' level is an aspiration (5 s).
- **The generator's facts chosen here**: a table's key columns never left out (`KEEP_COLUMNS`: id, name, state,
  value, title, kind, status) and a text column longer than 24 characters may be (`LONG_TEXT`); the spans the grid
  draws (3, 4, 6, 8, 9, 12 wide; style.css).
- **Facts read as template ink or as renderings**: a column whose every value is a page's address (`/...`, `http...`)
  is template ink; a drawing's connected parts and its whole without what is wired to nothing (clouds, collectors,
  loose inputs: lib/layout/split.ts `blank`) are renderings of its section; the slice view's heading over each
  panel is measured by the page and added to its height.
- **The eye constants**: M1 and M2 are fitted (UEyes), but applying them to one panel alone, with answer elements as
  `elements.py` marks them, is a modelling choice.
