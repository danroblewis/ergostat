# Proposal: what each component conveys, and how well

Status: **proposed, for the owner's review** (2026-12-06). It replaces the solver-backends prototype's placeholder
(`lib/layout/alts.ts` `conveysOf` on branch `solver-backends`: four components, three answer kinds, no qualities). The
numbers live in `ergostat/layout/catalogue.json` (each component's `conveys`, `forms_convey`, `form_convey`); the rules
that apply them in `ergostat/layout/generator.py` `conveys`. Nothing reads them to choose yet: the solver's encoding
(MODEL.md §8 step 4) will read `conv[p,r,k]` against each group's required quality (`need[g]`, step 3).

## The vocabulary

MODEL.md §1.2's seven answer kinds: *value* (how much now), *trend* (how it changed), *distribution* (how spread),
*state* (which are off), *structure* (what connects to what), *sequence* (what happened, in order), *comparison* (which
is more). A quality is 0 to 1: 1 is the best reading the Bible's components give of that kind (by the perception
ranking below), 0 is not at all. They are ordinal judgements anchored on the sources, not measurements: no study gives
a number for "a table conveys a comparison at 0.5". What the sources do give is the order, and that is what the
numbers keep.

## The table

| component | value | trend | distribution | state | structure | sequence | comparison |
|---|---|---|---|---|---|---|---|
| C1 Table | 1.0 | 0.5 * | 0.2 | 0.8 | 0.2 | 0.5 | 0.5 |
| C2 Stat tiles | 1.0 | 0.6 * | – | 0.9 | – | – | 0.3 |
| C3 Time chart | 0.6 * | 1.0 | 0.2 | – | – | 0.3 | 0.8 |
| C4 Bars | 0.8 | – | 0.7 | 0.3 | – | – | 1.0 |
| C5 Spans | 0.3 | – | – | 0.8 | – | 1.0 | 0.4 |
| C6 Graph | 0.3 | – | – | 0.6 | 1.0 * | – | 0.3 |
| C7 Log | 0.5 | – | – | 0.4 | – | 1.0 | – |
| C8 Document | 0.8 | – | – | 0.5 | 0.1 | – | – |
| C9–C11 Diagrams | 0.4 | – | 0.6 † | 0.7 | 1.0 | – | 0.8 † (else 0.2) |
| C12 Decisions | 0.5 | – | – | 0.8 | – | 0.3 | – |
| C13 XY | 0.4 * | 0.6 * | 0.7 | – | – | – | 0.6 |
| C14 Frequency | 0.4 * | – | – | – | 0.8 | – | – |
| C15 Distribution | 0.3 * | – | 1.0 | – | – | – | 0.5 * |
| C16 Heatmap | – | 0.5 | 0.7 | – | 0.7 * | – | 0.3 |
| C17 Candlestick | 0.4 * | 0.8 | 0.6 | – | – | – | – |
| C18 Transcript | 0.4 | – | – | – | – | 1.0 | – |

`†`: a fact of what the rendering draws (rule 7): only with counts written on its nodes.
`*`: conditional. Table trend only with a sparkline cell; stat trend only with `spark`; XY trend only as `phase` or
`line`; distribution's comparison only as `box`; heatmap's structure only of a graph (its adjacency matrix); a
value read off a plot by position (time chart, XY, frequency, distribution, candlestick) loses what M3's misread rule
says at the plot's height; the graph's structure falls past 20 nodes.

By form (a form is a rendering of its own): a tiny table (its rows said as their count) value 0.3 and nothing else; a
stat's tiny form no trend; the time chart's sparklines trend 0.7, comparison 0.4, value 0.8 (from the number said beside
each, not the 22 px line), sequence and distribution 0.1; narrow bars value 0.4 (their numbers dropped); the spans
strip comparison 0.1, state 0.4, value 0.1 (its lanes merged). By option: a box plot distribution 0.8, comparison 0.9;
a histogram comparison 0.2; a time chart split a pane a series comparison 0.6 (each series on its own scale).

## The rules that apply it (generator.py `conveys`)

1. **Present.** A kind counts only when the answer holds it (`present`): no trend without two times, no comparison of
   one item, no state without a state column, a level or a loop's word, no structure without nodes and edges. An empty
   answer conveys nothing.
2. **Position-read values at a size.** A value read off a plot loses `misread(plot height)` (M3, Heer, Kong & Agrawala
   2009: no loss from 24 px of plot, a constant loss each halving below); order and direction (trend, comparison) lose
   nothing to height (the same study: 96–98% at every height). The whole time chart's plot is 108 px, the families'
   about 190: none loses today; the rule is there for the heights still to come (a strip, a shorter box).
3. **Scrolled.** In its box (`height: box` or `tall`) a table conveys value, comparison, state and sequence by the share
   of its rows in view (the owner, 2026-12-06: data that needs a scroll to be seen is not trusted).
4. **Narrow.** A narrow table's value by the share of columns it keeps.
5. **A table as a document** shows its first row: value divided by its rows.
6. **Illegible is nothing.** Below a floor at a width (`legible = 0`), the solver's constraint 1 forbids the width; the
   quality is the rendering's where it is legible.

7. **What it draws (a fact, not a judgement).** The owner (2026-12-06), on a process map and "most items are in state
   X": he sees no reason a diagram cannot convey it; the 0.2 was the catalogue's judgement, not what the drawing shows.
   So where a quality depends on something a rendering does or does not draw, it is read from the answer
   (characteristics.py), not judged per component. A drawing whose nodes carry a count (`counted`: a process map
   writes "now N · N×" on each node, web/ui diagram/layout.ts `pmNodeSub`) conveys comparison 0.8 and distribution 0.6
   of its states; without counts, comparison 0.2 (flows' widths) and no distribution. In catalogue.json:
   `"needs": "counts on its nodes"`, with `"otherwise"` the quality when they are absent (generator.py `conveys`).

## Sources (catalogue.json `sources`)

- **Cleveland & McGill 1984** (JASA 79): the ranking of elementary perceptual tasks: position on a common scale, then
  non-aligned position, length, angle, area, shading and colour. Why a time chart is 1.0 for trend and comparison over
  time, bars 1.0 for comparison (aligned lengths), spans 0.4 (non-aligned lengths), a heatmap 0.3 (shading).
- **Mackinlay 1986** (APT): the same ranking for quantitative data, and for nominal data position then hue.
- **Few 2004**, *Show Me the Numbers*, and **Lohse 1993**: a table for looking up exact values (value 1.0), a graph for
  patterns, trends and comparisons (a table's comparison 0.5, trend 0).
- **Gelman, Pasarica & Dodhia 2002**: tables turned into graphs show comparisons a table hides (table comparison 0.5,
  stat tiles 0.3).
- **Tufte 2006** (sparklines): shape and direction in a word's space, the value said beside it (stat with spark trend
  0.6, the time chart's sparks 0.7).
- **Heer, Kong & Agrawala 2009**; **Heer & Bostock 2010**: value-reading error flat above 24 px, charts flat from 80 px
  (the position rule; the families' 80 px floor a side).
- **Javed, McDonnel & Elmqvist 2010**: several series in one shared space for comparing values at a time, small
  multiples for each series' shape (split: comparison 0.6).
- **Ghoniem, Fekete & Castagliola 2004**: node-link under about 20 nodes, the matrix above it and when dense (graph
  structure falls past 20 nodes; the heatmap's matrix rises).
- **Albers, Correll & Gleicher 2014**: position for a series' extremes, colour for its averages over ranges (heatmap
  trend 0.5).
- **Wickham & Stryjewski 2011**: a box plot for comparing distributions between groups, the histogram for one's shape.
- **Treisman & Gelade 1980**: a colour singleton pops out; invariant 13 keeps red and amber for off and warning (state:
  stat 0.9, table 0.8, spans 0.8).
- The Bible itself, where the component's purpose is the reading (the diagrams' structure, the log's and transcript's
  sequence, the decisions' state).

## Open for the owner

- **Two kinds are missing from the vocabulary.** *Relationship* (does one thing move with another: XY's scatter and
  phase portrait are for it, and here it is spread over distribution and comparison) and *action* (what the reader can
  do: the Decisions component's purpose, here only its state). Add them, or keep seven?
- **Qualities or ranks.** The numbers keep the sources' order; the solver could use only the order (lexicographic
  coverage) and never add them. MODEL.md §5's "no sum across levels" suggests the order is enough.
- **Size.** Only plot height, scrolling and narrow columns change a quality today. Word size under the label floor and
  clipping make a rendering illegible rather than worse. Is that the right line?
