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

Measured with `scratchpad/bands/tools/ab.py` (offline) and the page review's ledger (live). See the table below,
appended by the measurement.
