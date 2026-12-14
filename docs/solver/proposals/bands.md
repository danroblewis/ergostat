# Proposal: band layouts

Status: **proposed** (2026-12-07), built behind a switch and **off by default**: the page solver's setting
`layout: bands` (`page-solver: {layout: bands}` in a model's main file; for one browser, `localStorage
ergostat.solver.layout = "bands"`), default `masonry`. Code: `ergostat/layout/bands.py`, the catalogue
`ergostat/layout/bands.json`, the switch in `z3page.py` (`settings_of`, `_rule_fits`, `pack`), the page's drawing in
`pages/query/SliceView.tsx` (CSS grid) and `lib/layout/modelSolve.ts`; tests `tests/test_layout_bands.py`. For a review
by someone else, then the owner.

## The owner's idea

The owner (2026-12-07): "partial page layouts, like maybe sometimes it makes sense to have a 'side bar' on the left or
right, where we expect there to be horizontal split at a certain spot on the x-axis and it's kind of rectangular in
both sides... Maybe a page could be considered a collection of 'pages' and those pages have layouts, so we have a list
of pages stacked top to bottom each with their own layout?" He asked for a proposal and an A/B.

## The principle

A page is read as a few regions with straight edges, not as a mosaic. Each region (a band) is one of a few known
arrangements of columns on the 12-column grid; within a column, things are read top to bottom. Where each region's
columns split is fixed by the arrangement, so the eye learns it once per band, and a reader can find the narrow column
(the numbers, the notes) beside the figure it goes with. White space then falls in known places: under the shorter
column of a band, never in pockets between panels of different heights.

## Precedents

- **Tufte's main column and margin column** (*Beautiful Evidence*; the Tufte-LaTeX and Tufte-CSS layouts): a wide main
  column for the figures and text, a narrow margin for sidenotes, small figures and the numbers that go with the main
  figure. Our `main-side` (8|4) and `main-margin` (9|3).
- **Müller-Brockmann's grid systems** (*Grid Systems in Graphic Design*, 1981): a page is fields of a modular grid;
  a design uses a small set of column groupings consistently. Our catalogue is that set on the grid style.css already
  draws (spans 3, 4, 6, 8, 9 and 12 of 12).
- **Every Layout's primitives** (Pickering and Bell): *stack* (things one under another: a band's side, and the bands
  themselves), *sidebar* (a fixed narrow column beside a fluid one, which wraps under it when the space is too small:
  our collapse on a narrow screen), *switcher* (equal columns that become a stack: `halves`, `thirds`), *grid* and
  *cluster* (rows of equal small items: `thirds`).
- **Dashboard rows** (Grafana's rows, Kibana's): a dashboard is a stack of horizontal rows, each holding a few panels;
  a band is such a row whose columns each hold a stack, so a tall panel can stand beside two short ones without a hole
  under the short ones' neighbour.

## The catalogue (data: `ergostat/layout/bands.json`)

| type | sides | why | precedent |
|---|---|---|---|
| `full` | 12 | one panel the page's width: a drawing or a table that needs it, a lead read alone | Every Layout's stack; a dashboard's full row |
| `main-side` | 8 \| 4, mirrored 4 \| 8 | a figure with the numbers or notes that go with it | Tufte's margin; Every Layout's sidebar |
| `main-margin` | 9 \| 3, mirrored 3 \| 9 | a wide figure with small numbers beside it | Tufte's wide main column; Müller-Brockmann's 3-of-12 field |
| `halves` | 6 \| 6 | two answers of equal weight side by side | two-column grid; switcher at two |
| `thirds` | 4 \| 4 \| 4 | small multiples, a row of numbers | three-column grid; Tufte's small multiples |

Four kinds, five entries (the sidebar at two split positions). A type stands only where the grid draws every one of
its sides (the band of the window, `z3page.SPANS`): at the medium band (4, 6, 8, 12) there is no 9 \| 3, and at the
narrow band (12 only) every band is `full`: **narrow screens collapse sidebars into the stack**. The page's CSS also
stacks a band's sides under 640 px.

## How it enters the model

The variables (MODEL.md §2) gain, in bands: an ordered stack of bands, each band's type, and each panel's band side.
Within a side panels stack vertically; a band is as tall as its taller side; a side's hole is its band's height less
its stack, measured exactly. Nothing else changes: the takeaways, conveyance, said-once, fill-by-importance, the
families, the aspirations, the preferences and the ledger are the same code, untouched.

It keeps the Benders split (THRESHOLDS.md, *How it is solved*):

- **The master (pseudo-Boolean), the first screen's fit, exact.** Two bands of one type merge into one (each side's
  stacks one after the other) no taller than the two, since max(a + c, b + d) ≤ max(a, b) + max(c, d); a full-width
  panel is a band of its own anywhere. So a first screen fits in some stack of bands exactly when it fits with one band
  of each type. For each first-screen option of a section (`tb`, as now), a Boolean per side its span stands in (a
  4 in the side of 8 \| 4 or in one of the thirds; a 6 in one of the halves; other spans have one side, and `tb`
  itself is it), exactly one of them when on the first screen. For every choice of one side per band, the chosen
  sides' stacks, each panel's height and the row gap, are at most the screen's height and a gap: Σ_b max_j stack(b, j)
  ≤ F + gap written as the conjunction over the choices, each a pseudo-Boolean sum. The equal sides of `halves` and
  `thirds` are taken tallest first (a symmetry cut that loses no page), so the choice is only over the two sidebars'
  sides: four sums on the wide grid. This replaces `fits`'s relaxation (the area, the row weights, the stacks) in
  bands; the family's name and place in the relaxation order are the same. Every first screen the master proposes can
  be placed, so the packer never returns one unplaced, and the forty-round cap the reviewers kept hitting on the goal
  page ("fits" given up) cannot be reached by placement.
- **The packer, the arrangement.** The master's first-screen set laid out in bands: of every arrangement (each 4 and
  6 in each side it may stand in), the one with the least holes (an exact search, at most 20,000 arrangements, then
  the best found); the bands in order of their most important panel (the top takeaway's first, as now), a side's
  panels by importance from the top, and a band's side holding its most important panel on the left (where a reader's
  eye starts: the F-pattern). Each first-screen panel's last in its side grows within its height range into its
  side's hole (the last band's down to the fold), and the holes are measured by the masonry packer's own measure
  (`_measured`). "No holes" is then what it is now: an aspiration a level at a time, its no-goods the same.
- **The rest of the page** under the first screen in bands too: most important first, each panel opening a band of a
  type it stands in (a 4 beside an 8 while one is left, else thirds), its other sides filled with the most important
  panels of their spans while no taller than its tallest side; then a band left with an empty side gives its panels to
  an earlier band's side of their span where they stand within its height (its hole filled).

Deterministic as on main: the same Z3 work budgets (rlimit), a fresh Z3 context per solve, and the packer's search in
a fixed order.

## The human choices it adds (for audit)

- **The catalogue**: which arrangements exist (four kinds), from the precedents above.
- **The split positions**: 8 \| 4 and 9 \| 3, the two places a narrow column stands on the grid style.css draws (7 \| 5
  is no span it draws); 6 \| 6 is `halves`.
- **The reading order in a band**: the side with the more important panel on the left; bands by their most important
  panel; and below the fold, a 4 beside an 8 before thirds.
- `MOST`, the packer's search bound (method).

## What it would make worse

- Fewer arrangements than masonry: a tall panel beside a stack of panels of different spans (an 8 beside a 4 over a
  3) cannot be drawn; the master gives up the span or the first screen instead. Measured below as first-screen
  importance.
- Holes below the fold: a band whose narrow side has nothing of its span left is drawn with that side empty (filled
  from later bands where they fit). Not a rule (holes bind only the first screen), but seen.
- The master's side Booleans make the preference checks slower on `$system` (below).

## A/B (offline on captured bodies, internal marked as the server marks it; live through the tunnel)

Offline (2026-12-07): the same captured bodies (`$system` and the program page from review cycle 23, the goal page
from cycle 19, the materialization, stocks and `$system` at 390 captured at a986c7294), each solved with no previous layout,
ergostat's own sections marked internal as the server marks them (`layout_solve.mark_internal`), by the code at
a986c7294; the measures from the solve's own ledger (`review.compare` with the model's places as drawn). First-screen
importance drawn; of the ten most important takeaways (not existence, not upkeep) how many on the first screen; the
first screen's share on panels whose best takeaway is under 3; its holes (the packer's exact measure, % of the first
screen); the solve's seconds; the packer's rounds; families given up; the page's length in px.

| page | layout | first-screen importance | top 10 first | on little | holes | solve s | rounds | given up | length |
|---|---|---|---|---|---|---|---|---|---|
| `$system` 1440 | masonry | 87.95 | 5 | 5.1 % | 3.3 % | 115 | 3 (2 proved unplaceable) | none | 4,035 |
| | bands | 85.7 | 7 | 8.9 % | 2.4 % | 166 | 1 | none | 4,296 |
| `$system` 390 | masonry | 56.1 | 2 | 6.2 % | 0 % | 21 | 1 | none | 1,862 |
| | bands | 56.1 | 2 | 6.2 % | 0 % | 21 | 1 | none | 1,862 (the same page: every band full) |
| goal | masonry | 71.2 | 7 | 39.8 % | 3.9 % | 52 | 5 (3 proved) | none | 5,280 |
| | bands | 71.25 | 7 | 43.7 % | 1.9 % | 112 | 1 | none | 6,950 |
| program | masonry | 67.6 | 7 | 40.8 % | 12.4 % | 1.0 | 14 (holes) | none | 363 |
| | bands | 67.6 | 7 | 31.7 % | 8.9 % | 1.1 | 10 (holes) | none | 667 |
| materialization | masonry | 73.25 | 7 | 45.3 % | 2.3 % | 4.2 | 3 | none | 1,387 |
| | bands | 73.9 | 7 | 62.3 % | 3.4 % | 24.5 | 2 (holes) | none | 1,710 |
| stocks | masonry | 74.9 | 8 | 42.4 % | 4.5 % | 3.7 | 3 (2 proved) | none | 4,549 |
| | bands | 74.9 | 8 | 40.0 % | 4.6 % | 2.1 | 1 | none | 5,220 |

What it says: the same importance on the first screen (within 2.3 on `$system`, where two more of the top ten are on
it), holes about the same or fewer, and no first screen ever refused by the packer (its rounds are only the holes'
levels). The cost: the master's checks are honest, so its preference and why-not checks are slower (`$system` 115 ->
166 s, the goal page 52 -> 112 s, the materialization 4 -> 25 s), and the pages are 6-32 % longer: below the fold a span the
master chose for masonry (a 3 with no 9 left) stands in a band with an empty side.

Why the fit must be exact in the master (measured): the band packer under masonry's relaxations alone
(`ERGOSTAT_BANDS_EXACT=0`) ran the materialization page's forty rounds out, every one a first screen no band arrangement
holds, gave up "fits" and drew holes of 35 %. Two variants measured and left off (switches in the code): the fit's
linear relaxation beside it made `$system` 166 -> 65 s but its coverage aspirations ran out of work (85.7 -> 59.0); the
page's length exact in bands bound where masonry's area never has (its pages run 5.5 screens under a length of 4) and
`$system`'s first screen fell to 59.7: a changed rule, for the owner.

Live (through the tunnel, the switch set for the look's browser alone): appended below.

Live (2026-12-07, the demo at 8b37361fa through the tunnel, masonry then bands a few minutes apart, the switch set in
the look's browser only; the data moves between looks, so these are noisier than the offline table). Drawn holes are
the first screen's uncovered share measured on the drawn boxes; agreement is the ledger's predicted against drawn.

| page | layout | first-screen importance | top 10 first | on little | holes (model / drawn) | agreement | solve s | rounds |
|---|---|---|---|---|---|---|---|---|
| `$system` 1440 | masonry | 77.3 | 6 | 1.8 % | 4.5 / 5.3 % | 0.92 | 31 | 12 |
| | bands | 78.4 | 6 | 9.6 % | 1.6 / 2.0 % | 1.00 | 21 | 1 |
| `$system` 390 | masonry | 52.2 | 3 | 31 % | 3.6 / 0 % | 0.63 | 0.4 | 1 |
| | bands | 49.2 | 3 | 21 % | 0 / 0 % | 0.98 | 11 | 1 |
| goal | masonry | 47.1 | 5 | 23 % | 4.6 / 4.8 % | 0.80 | 78 | 4 |
| | bands | 54.7 | 6 | 28 % | 3.0 / 5.2 % | 0.77 | 27 | 1 |
| materialization | masonry | 52.0 | 7 | 65 % | 4.0 / 5.0 % | 0.68 | 51 | 1 (28 in another look) |
| | bands | 52.8 | 7 | 56 % | 4.6 / 7.5 % | 0.71 | 6 | 1 |
| program | masonry | 1.2 | 0 | 100 % | 4.4 / 21 % | 0.69 | 15 | 6 |
| | bands | 19.9 | 1 | 62 % | 4.2 / 18 % | 0.94 | 6 | 1 |
| stocks | masonry | 22.2 | 4 | 82 % | 2.6 / 1.9 % | 1.00 | 1.7 | 1 |
| | bands | 22.2 | 4 | 82 % | 4.3 / 2.3 % | 1.00 | 0.2 | 2 |

No family was given up in any look. Seen: the first screens read as rows of known columns (the control drawing full,
then the fault table beside a stat, the forecast beside a stat); below the fold some bands have an empty side.
Screenshots side by side: `scratchpad/bands/ab/*-first.png`, `*-full.png` (the coordinator's scratchpad).
