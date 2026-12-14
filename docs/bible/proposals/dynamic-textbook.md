# A textbook you can open and close: a design study for ergostat

2026-12-05. Writing and mockups only: no code changed. For the owner, and to steer whoever designs a part's side
panel or block dialog next.

**Adopted by the owner, 2026-12-05:** P1 and P3, with P2 and P4 to P8 as their supporting rules, written into
DESIGN.md §8.1 and DESIGNING-PAGES §2 as "a textbook you can reveal"; decision 2 as recommended, (a): in Dynamics an
open loop is a gap's connector ending in an open stub, with no loop marker, explained once in the legend; Blocks keeps
its dashed controller. The rest stays a proposal.

The owner's question: *"what would a black-and-white textbook be like if you could reveal and unreveal portions of
it? how would textbook authors and designers handle this?"* The example was the side panel for `excess unfixed`
(the gap of the goal bugs-fixed). Today it is six labelled sentences: four say what the figure already shows, or
could show, and two are glossary text repeated for every gap.

Contents: 1 what print already does (with sources); 2 the principles for a dynamic textbook; 3 the owner's example
and four more parts, redesigned as panels; 4 what is new (flagged); 5 the decisions for the owner.

---

## 1. How print handles information in layers

Print cannot hide anything, so every technique below decides *where* a layer goes and *how the reader finds it from
the figure*. Each has a job. A screen keeps the jobs and swaps paper for a gesture.

| technique | what it is for | how it is anchored to the figure | source |
|---|---|---|---|
| **Layering and separation** (Tufte, *Envisioning Information* ch. 3) | many layers on one figure, kept apart by value, weight and texture, so the reader can attend to one and ignore the rest; "clutter and confusion are failures of design, not attributes of information" | the same plate; the layer is a tone, not a place | [Envisioning Information (PDF)](https://www.stat.cmu.edu/~brian/rm/764-2016/week04/graphs%20and%20tables/tufte,%20edward%20-%20envisioning%20information.pdf); [summary notes](https://websites.umich.edu/~mmmc/516/notes/TuftePrinciples.pdf) |
| **Micro/macro readings** (same book, ch. 2) | one figure read at a glance as a whole and up close part by part, with no change of view | detail sits *inside* the overview | [chapter PDF](https://ohiostate.pressbooks.pub/app/uploads/sites/274/2022/10/tufte_EnvisioningInformation_microMacro.pdf) |
| **Small multiples** (same book, ch. 4; *Visual Display*) | the same small chart repeated across a variable (each state, each goal, each input), so the eye compares the changes and not the frames | same scales, same order | as above |
| **Sidenotes and margin figures** (Tufte's handouts, *Beautiful Evidence*) | a note or a small figure beside the line it is about, read without leaving the page; tufte-css hides them behind a toggle on narrow screens | beside the line that calls them | [tufte-css](https://github.com/edwardtufte/tufte-css); [Gwern on sidenotes](https://gwern.net/sidenote) |
| **Sparklines**: "data-intense, design-simple, word-sized graphics" that "mean like a word and show like a graphic" | a value's history put where the word for it stands | in the line, in place of a sentence about the trend | [Tufte, Sparkline theory and practice](https://www.edwardtufte.com/notebook/sparkline-theory-and-practice-edward-tufte/); [Wikipedia](https://en.wikipedia.org/wiki/Sparkline) |
| **Footnotes and endnotes** | provenance and asides: true, needed by a few, in the way of the rest; a footnote stays on the page, an endnote goes to the back | a mark in the line | (common practice) |
| **Figure + numbered callouts keyed to a legend** (balloons, parts list) | name many parts without writing on the drawing; MIL-STD-38784: callouts run top to bottom or clockwise, and the legend of numbers sits "on or next to the artwork"; for a simple assembly, the names on the leaders instead | a leader line from the part to the number | [MIL-STD-38784 p. 43](https://technicalmanualspecsstandards.emilspec.com/MIL-STD-38784/page43.html); [McGill, assemblies](https://www.mcgill.ca/engineeringdesign/node/642) |
| **Detail views** ("DETAIL A, SCALE 2:1") | one region of a drawing at a larger scale, in the same notation, on the same sheet; the region is circled and lettered on the main view | the letter in both places | ASME Y14.3 lists detail and section views ([Y14.3 preview](https://webstore.ansi.org/preview-pages/ASME/preview_Y14-3_2012_R2018.pdf)); the letter and scale wording is common drafting practice, not re-checked against the standard's text here |
| **Section views** ("SECTION A–A") | cut the object along a plane to show what is inside, which no outside view shows | the cutting-plane line on the main view, lettered at both ends | [Engineering drawing](https://en.wikipedia.org/wiki/Engineering_drawing) |
| **Exploded views** | an assembly pulled apart along its axes, each part in its order and alignment | the parts keep their positions, just spaced out | [Exploded-view drawing](https://en.wikipedia.org/wiki/Exploded-view_drawing) |
| **Flaps and acetate overlays** (Remmelin's 1613 flap anatomy; the 20th-century acetate "trans-vision" plates; the 13-volume Ciba transparencies, 1953 to 1989) | the same body, one layer at a time, top to bottom: you lift the top layer to see the one under it, in register, and lay it back | exact registration: every layer drawn on the same outline | [NYAM, Trans-vision](https://nyamcenterforhistory.org/tag/trans-vision/); [Columbia, the 17th-century flap book](https://magazine.columbia.edu/article/17th-century-flap-book-gets-new-life-online?view=card); [RCP, multi-layered anatomical diagrams](https://history.rcplondon.ac.uk/blog/cut-and-paste-assembling-multi-layered-anatomical-diagrams) |
| **Foldouts** | a figure too big for the page, kept open beside the text while you read the text | it stays in view while the pages turn | (common practice) |
| **Cross-references** (§, "see Fig. 3") | one fact in one place, pointed to from wherever it matters | a reference, never a copy | (common practice) |
| **Glossary, index, notation page** | the meaning of a term or symbol, said once for the whole book | the term itself | (common practice; textbooks open with a "Notation" page) |
| **Worked examples, solutions at the back** | the reasoning is there, but hidden until the reader asks for it | a problem number | (common practice) |
| **Bertin's levels of reading** (*Semiology of Graphics*) | a figure answers questions at three levels, elementary (one element), intermediate (a group) and overall (the whole), and the visual variables decide which of them it answers at a glance: value and size are *selective* (they make a group stand out), shape is *associative* but never selective | the visual variable carries the level | [Bertin (Esri sample chapter)](https://www.esri.com/content/dam/esrisites/en-us/esri-press/pdfs/semiology-graphics-diagrams-networks-maps-sample-chapter.pdf); [Axis Maps, visual variables](https://axismaps.com/guide/visual-variables) |

**The disciplines' own figures** (from the books; the search did not reach the exact figures, so no figure numbers are
cited):

- **Sterman / Vensim.** Every balancing loop has a goal. The textbook makes the goal explicit as its own variable
  (a "desired" level), compares it with the state, and acts on the *discrepancy*; the loop is marked **B** (balancing)
  or **R** (reinforcing) inside a small circular arrow at its centre
  ([Sterman, *Causal Loop Diagrams*](https://thesystemsthinker.com/wp-content/uploads/pdfs/120502pk.pdf);
  [MIT OCW slides after Sterman 2000](https://ocw.mit.edu/courses/res-15-004-system-dynamics-systems-thinking-and-modeling-for-a-complex-world-january-iap-2020/65a2dc7433fcb6cce64b55da0342f0c0_MITRES15_004IAP20_slides.pdf)).
  An **open loop is shown by what is missing**: a discrepancy whose arrow reaches no rate, so the diagram has no
  loop marker there. Sterman never prints "open loop" beside a variable. The words go in the text, and the figure
  just lacks the closing arrow.
- **Åström and Murray, *Feedback Systems*.** The summing junction is a small circle; the sign on the feedback is
  carried by the junction's input signs, or by a separate −1 block on the return path. The loop transfer function
  L = PC is introduced by **breaking the loop**: the loop is drawn cut at a point, and the two cut ends are the input
  and output of L (ch. 9; [the book, 2008 edition PDF](https://www.uned.es/universidad/facultades/en/dam/jcr:0dd48804-d1fb-4eb8-82f2-a6b15ed71ebe/am08-complete_22Feb09.pdf);
  [a course module restating it](https://www.scribd.com/document/537960906/3-module)). Here too, "open" is a
  drawn cut and not a caption. Signals are named by letters on the wires (r, e, u, d, y, n). What a block *is*
  appears as the transfer function written in the box, and its meaning is in the text.

**What they share.** (1) The figure carries what can be drawn; words carry only what cannot. (2) A convention is
explained once, in a key or a notation page, and never again at each use. (3) Every extra layer is *anchored*: a
letter, a leader, a number, or exact registration, so the reader always knows what on the figure it belongs to.
(4) The extra layers are *ordered by depth*. The figure comes first, then values on it, then a detail, then the
notes and sources.

---

## 2. Principles for a dynamic textbook

Each print technique maps to one gesture and one place. These eleven are meant to be short enough to brief an agent
with.

**P1. Draw it or cut it.** Before a line of words goes into a panel, ask these in order. *Is it drawn on the figure
already?* Cut it. *Could it be drawn* (a mark, a chart, a cut in a line)? Draw it. *Is it the same for every part of
this kind?* It belongs in the key or the Guide. *Is it provenance* (a query, a definition, where a number comes
from)? It goes in the notes. Only what is specific to this part, true now and not drawable stays as words, and then
as one line. (Tufte's data-ink; Sterman and Åström–Murray never caption a convention.)

**P2. The figure is the plate; reveals never move it.** Anything revealed is laid over the figure or beside it, in
register. Closing it leaves the figure exactly as it was (the acetate lifted). The diagram's pan, zoom and live
values are never lost to a reveal, which the dialog rule already says (DESIGNING-PAGES §5).

**P3. Each depth has one gesture and one place.**

| depth | print | gesture | place |
|---|---|---|---|
| 0 the figure | the plate | none | the canvas |
| 1 a whole-figure layer (values, what moved, loops, residuals) | acetate overlay, layering by tone | a toolbar toggle (Values exists) | on the figure, in register |
| 2 one value | a callout / leader | hover (B10) | a tooltip at the point, gone when the pointer leaves |
| 3 one part, enlarged | detail view "Detail A" | click (B3 beside) | the side panel; the part stays marked on the figure in the accent |
| 4 a cut through the system | section view "Section A–A" | in the detail, the goal's loop as a row; *Draw it alone* | inside the detail, or the canvas narrowed by a query |
| 5 inside a box | exploded view | *Open it here* | in place on the figure |
| 6 the reasoning | worked solution | fold (B6), "why" | at the foot of the detail |
| 7 the sources | footnote / endnote | fold (B6), *Notes* | the foot of the detail; the definition is on its page |
| 8 the meaning of a term or mark | glossary, notation page | the kind word in a detail's head is a link | the Guide; the diagram's legend |

**P4. A detail is a figure first.** The side panel opens with the part's own small figure in the diagram's notation
or as a chart of its signal, and a number beside its name. A table of sentences does not come first. The scale is
said on the axes (its window and unit), just as "SCALE 2:1" is printed under a detail.

**P5. Never say what the figure shows; point at it.** "Depends on desired unfixed (−), unfixed (+)" is the figure's
own connectors. In a detail, a name is a cross-reference: hovering it lights that part on the figure in the accent
(the print reader's "see Fig. 3", done by pointing). Lists of links go.

**P6. Conventions are said once, in the key.** "Worked out, not measured", "declared", "a lighter line is
information" belong in the legend (C9/C10's `legend: true`) and the Guide's notation page. They are never repeated
per part. A reading's class (literal, compiled, computed) gets one typographic mark said in the key (decision 4),
not a sentence.

**P7. Absence is drawn.** An open loop is a loop drawn cut. Not measured is a value left blank, and a sensor that
cannot read says so in its one exception line. "No feedback" is never a row in a table.

**P8. Exceptions only, in words, in red or amber with the word** (§8.1). A detail says nothing about what is fine.

**P9. Repeat, don't vary: small multiples.** When a part has several of something (a stock under two goals, a MIMO
process's input–output pairs, the states in a stock), draw the same small chart once each, on the same scales
(B9 `repeat:`).

**P10. Word-sized graphics where words were.** A trend sentence ("rising for 3 h") becomes a sparkline. A gap
("off by 1") becomes the level against its dashed desired line. A spend sentence becomes a cap bar.

**P11. Detail views are dashboards.** What a click on a part opens is a default dashboard of panel kinds for that
kind of part (gap, stock, flow, block, sensor, process), each panel a model query bound to `$part`. It is
configurable like any page (CLAUDE.md, *The page*), which today's code in `PartDetail.tsx` is not. (Decision 1.)

---

## 3. The redesigns

Each box names its component (Design Bible §3) and its model query. `$part` is the clicked part (a variable set by
the click, B2 `from: id`); `$goal` and `$agent` are as the pages already use them. Width: the side panel's 420 px.
`[?]` marks a query form to check against the parser; `[new]` marks something not built (section 4).

### 3.1 `excess unfixed`: a goal's gap (the summing junction)

**Today (8 rows of words):** desired level, gap, what it is, feedback, depends on. **Kept as words:** nothing but
the name, its kind word and its number.

On the figure first (P7). In Dynamics, the gap's out-connector reaches no flow, so instead of the label line
"→ no feedback" (layout.ts `sdAuxLines`) the gap carries the open-loop mark (decision 2), and no B marker is drawn.
In Blocks, the loop row already draws the controller dashed, "nothing acts for it", which is Åström–Murray's cut.

```
┌─ side panel ───────────────────────────────────────────────┐
│ Gap  of goal bugs-fixed                                    │  ← A
│ excess unfixed                                 1 over      │
│                                                            │
│ issues                                                     │  ← B
│  3 ┤        ┌──┐                                           │
│  2 ┤──┐  ┌──┘  └──────────────────┐ ┌───────── 2 unfixed   │
│  1 ┤╌╌└──┘╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌└─┘╌╌╌╌╌╌╌╌╌ ≤ 1 desired │
│  0 ┼────────────────────────────────────────────           │
│    −6h            −3h                 now                  │
│                                                            │
│ The 2 unfixed                                              │  ← C
│   bug/481   in progress   3d                               │
│  ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌ ≤ 1 desired               │
│   bug/502   open          5h                               │
│                                                            │
│  r ─→○─ e ─→┆ nothing ┆╌╌→ P ─→ y                          │  ← D
│      ↑−     ┆ acts    ┆                                    │
│      └──────── yₘ ── unfixed ←──┘                          │
│                                                            │
│ ▸ Notes                                                    │  ← E
└────────────────────────────────────────────────────────────┘
```

| box | what it shows | component | query |
|---|---|---|---|
| A head | its kind word (a link to the Guide's "gap"), its goal (a link), its name, its number now, said as the goal's unit | C8 document, `heading: 2`, `kind`, `columns` | `all \| where kind = goal and name = $goal \| show name, e, unit, state \| as table` |
| B the gap, drawn | the stock's objects over the window, stacked by state, with the desired level as a muted dash named "≤ 1 desired". The gap is the distance between them, so it is never written. It replaces "desired level" and "gap" | C3 time-chart, `style: stacked`, `band: {query: r, label: desired}`, `legend: end`, `split: none` | series: `all \| goal $goal \| where kind = stock \| states \| show items \| as series` [?] (states of the materialization that counts the stock); band: `all \| where kind = goal and name = $goal \| show r \| as table` |
| C which objects | the stock's objects now, oldest first, with a rule after the first *n* rows, where n is the desired level: the rows under the rule are the excess. This is the owner's "objects in this state", read as a list | C1 table, `columns: id (link), state, entered (ago)`, **`cut` [new]** | `all \| goal $goal \| where kind = stock \| items \| where not finished \| sort first \| show state, entered \| as table` [?] (whether `items` after a stock narrows to the states the stock counts) |
| D the section through its loop | the goal's loop as one textbook row: the open loop drawn as the cut (the dashed controller, "nothing acts for it"), Åström–Murray's broken loop. It replaces "feedback: none ..." | C10 `diagram`, `layout: row`, `values: live`, `compact: true` | `goal $goal \| as control` |
| E notes, folded | how it is worked out (e = r − yₘ, from `stock.unfixed` and the goal's `hold`) and the compiled queries; the definition of the goal as written | C8 document, `fold: true`, `format: yaml` | `all \| goal $goal \| definition \| as document` |

Cut: "what it is" (the Guide, through A's kind word: P6), "depends on" (the figure's connectors: P5), "feedback"
(drawn in D and on the figure: P7).

When the loop is closed, D draws the controller and its valves; when the goal is off, A says "off" in red with the
word, and D takes `mark: {stops: off}` and `notes: stuck` (built) to show where the loop stops. That is the
"worked solution", shown only when there is something to work out.

### 3.2 A stock (`unfixed`)

```
┌─ side panel ───────────────────────────────────────────────┐
│ Stock                                                      │  ← A
│ unfixed                                       2 issues     │
│                                                            │
│ level                                                      │  ← B
│  3 ┤        ┌──┐            in progress ▒                  │
│  2 ┤──┐  ┌──┘  └────────────────────── open ░              │
│  1 ┤╌╌└──┘╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌ ≤ 1 bugs-fixed    │
│ rate, an hour                                              │  ← C
│ 0.4 ┤  ╱╲    reported 0.3                                  │
│ 0.2 ┤─╱──╲───── fixed 0.1  (- - residual 0.2, inferred)    │
│                                                            │
│ Its objects                                     2 of 214   │  ← D
│   bug/481   in progress   3d                               │
│   bug/502   open          5h                               │
│                                                            │
│ ▸ Notes: measured from bugs, open and in progress          │  ← E
└────────────────────────────────────────────────────────────┘
```

| box | component | query |
|---|---|---|
| A head: kind word, name, level now with its unit | C8 `heading` | `all \| where id = $part \| show name, level, unit \| as table` [?] (a variable stands for a whole part, so `keep $part` may be the form) |
| B level over the window, stacked by the states it counts; each goal on the stock a dash, named by its goal; a second goal is a second dash on the same chart, not a second row of words | C3 `style: stacked`, `band` (one per goal) | `all \| keep $part \| states \| show items \| as series`; a stock no materialization counts: `all \| keep $part \| show level \| as series` |
| C its flows, rates in their own pane (levels and rates are never one plot); a significant residual is drawn dashed as its own series, never left out (invariant 7) | C3 `split: role`, `series: {residual: {dash}}` | `all \| around $part within 0 \| where kind = flow \| show rate \| as series` |
| D its objects now, newest first, the first 10, each a link (B1); the count in the caption | C1, `page`, `caption` | `all \| keep $part \| items \| where not finished \| sort -last \| first 10 \| as table` |
| E notes, folded: measured from (its materialization and states, the SQL it amounts to), its sensor and last read | C8 `fold`, `format: fields` | `all \| keep $part \| show measured from, unit \| as table` [?] (`measured from` is a goal's reading today; the stock's is `/api/part`'s `measured_from`) |

Cut: "description" goes to E if it is not empty; "now" is A; "inflow/outflow" are C; "desired level (goal)" is B's
dash.

### 3.3 A valve filled by an AI agent (Blocks; the same in Dynamics from its bow tie)

This steers p-blockinfo's block dialog. Only the principles apply here; their mockup was not read.

```
┌─ side panel ───────────────────────────────────────────────┐
│ Valve  AI agent                                            │  ← A
│ triage                                   f̂(e)              │
│ Open its chat   Now   Its runs (14)   Its page             │  ← A′ (BlockLine, built)
│ reading bug/502; 2 min                                     │
│                                                            │
│ u  what it did                                             │  ← B
│    ●   ●  ○ ●      ●●   ○   ●      ●                       │
│ e  ──┐  ┌─┘ └──┐ ┌────────┐ ┌────────                      │
│ runs ▮  ▮   ▮  ▮▮   ▮   ▮▮  ▮   ✕failed                    │  ← C
│ −6h                      now                               │
│                                                            │
│ spend today   $1.20   ▬▬▬▬▬▬───────  of $5                 │  ← D
│ rung   AI agent → narrow AI: shadowing, 47 of 50 agreed    │  ← E
│                                                            │
│ ▸ Notes: its definition, its prompt                        │  ← F
└────────────────────────────────────────────────────────────┘
```

| box | component | query |
|---|---|---|
| A head: role word and rung (invariant 4), name, the block's mark as its box draws it (block-symbols.md, accepted): the law if known, else its operator, rendered as display math (the LaTeX spike) | C8 `heading`, `kind`; the mark is the answer's `fn` | `all \| where kind = block and name = $agent \| show rung, what heading, law \| as table` [?] (`law` is a goal reading; the block's mark is in the `as control` answer) |
| A′ the line of links and what it is doing now (story 14) | built (`BlockLine`) | `all \| where kind = block and name = $agent \| show history, now, runs in window \| as table` (built) |
| B what it did against what it saw: u as impulses (a dot for a change, hollow for a run that made none) over e, on one time axis | C3 `mode: response`, `u: {style: impulses}` | `goal $goal \| show e, u \| as series` (the goal it acts for) |
| C its runs as spans on the same axis (B5), a failed one in full ink with its word | C5 spans, `emphasis`, `axis: share` | `all \| where kind = block and name = $agent \| runs \| as table` |
| D spend against its cap, over the cap in red with the words | C2 stat, `cap` | `all \| where kind = block and name = $agent \| show spend today \| as table` with the budget's `cap` (`$system \| budget ai-daily \| show spent, cap`) |
| E its move down the ladder in one line; a retired role says so as a success | C8 `columns` | `all \| where kind = block and name = $agent \| show ladder \| as table` |
| F notes, folded: its definition as written, its prompt | C8 `fold`, `format: yaml` / markdown | `... \| definition \| as document`; `show prompt` |

Cut: the "In the model" table of fields (provenance goes to F), "In the control loops of" (the figure shows it, and
D in 3.1 draws the row when it matters).

### 3.4 A sensor, a sampler

The textbook figure for a sampler is the sampled sequence: stems or dots at each sample over the continuous
signal. Its period is the spacing between the dots, so it never needs saying except in the z-form in its box.

```
┌─ side panel ───────────────────────────────────────────────┐
│ Sensor  program                                            │  ← A
│ count-unfixed                      yₘ = 2    T = 60 s       │
│                                                            │
│  3 ┤        •  •                                           │  ← B
│  2 ┤• • •      •  • • • • • ○ ○ • • • • •                  │
│  1 ┤   •  •                                                │
│    −6h                         now                         │
│                                                            │
│ failing: its last 2 reads failed: timeout (4 min ago)      │  ← C (only when so)
│                                                            │
│ ▸ Notes: what it reads (its query or command)              │  ← D
└────────────────────────────────────────────────────────────┘
```

| box | component | query |
|---|---|---|
| A head: kind word and rung, name, its last reading (its age on hover) and its period | C8 `heading` | `all \| where kind = sensor and name = $part \| show latest, last read, measures \| as table` |
| B each reading a dot, a failed read a hollow dot (open: P7), on the window's axis | C3 `style: points`, `marks: {query: failed, emphasis}` | `all \| where kind = sensor and name = $part \| show latest over the window \| as series` [?] (a sensor's `latest` as a series); failed reads: the events query `type == 'sensor.failed' and item == $part` [?] (the type's name to check) |
| C the exception line, red with its word, only when failing; "not measurable yet" in grey | C8, `quiet` | `... \| show failing, failed in a row, health \| as table` |
| D notes, folded: the compiled PromQL or the command it runs | C8 `fold`, `format: code` | `... \| definition \| as document` |

### 3.5 The plant, P(s)

```
┌─ side panel ───────────────────────────────────────────────┐
│ Process  identified                                        │  ← A
│ bugs                       P(z) = 0.3 / (z − 0.9)           │
│                            fit 0.82 over 6 h               │
│                                                            │
│ u  ●   ●  ○ ●      ●●   ○   ●      ●                       │  ← B
│ y  ──┐  ┌─┘ └──┐ ┌────────┐ ┌────────                      │
│    ┄┄ model   ── measured                                  │
│                                                            │
│  Im │        ×  ← pole 0.9                                 │  ← C
│     ┼──────(───×───)──── Re      unit circle               │
│                                                            │
│ ▸ Notes: how it was identified                             │  ← D
└────────────────────────────────────────────────────────────┘
```

Not identified: A says "P, not identified" (built wording), C says why in one grey line ("needs u to move: no
openings in the window"), and B still draws u and y, the evidence an identification would use.

| box | component | query |
|---|---|---|
| A head: the law in display math (the LaTeX spike), its source and fit | C8 `heading` | `goal $goal \| show process, fit, law \| as table` (goal readings, built) |
| B input against output on one time axis, the model's prediction as a dashed second y | C3 `mode: response`, `series: {model: {dash}}` | `goal $goal \| show u, y \| as series`; the model's y [?] (a predicted series is `numbers/predict.py`'s; not a model query reading today) |
| C its poles and zeros; with no model, the empirical Bode with coherence shaded | C14 `form: pole-zero` / `bode` | `goal $goal \| as response` [?] (S13 is `as response`; check that a goal's model answers it) |
| C′ a MIMO process: its transfer matrix's structure (+, −, ±, 0) as a table, and one small step response per input–output pair, as small multiples on one scale (P9) | C1; C3 with `repeat: {by: ...}` (B9) | the structure is `Structure` in PartDetail.tsx today (custom code) [new: a model query answering it as a table] |
| D notes, folded: method, window, data used | C8 `fold` | `goal $goal \| show how, fit \| as table` |

---

## 4. What would be new (flagged)

None of these is a new component. Each is an option, a drawing change or a behaviour, and goes through the review
the Bible's §4.2 and §4.4 ask for.

1. **The side panel as dashboards** (P11): a default dashboard per kind of part (`part: gap | stock | flow | block |
   sensor | process`), bound to `$part`, drawn in the side panel's place. Today it is code (`PartDetail.tsx`,
   DESIGNING-PAGES §5 calls it "Code, one per click on a shape"). This is the biggest change. Decision 1.
2. **An open-loop mark in C9** (Dynamics) in place of the words "→ no feedback" (layout.ts `sdAuxLines`). Blocks
   already draws a dashed controller. Decision 2.
3. **C1 `cut`**: a hairline rule after row *n* or at a value, with its words ("≤ 1 desired"), so a list shows a
   limit the way a chart shows a setpoint. Small; ordinary reviewed code on C1.
4. **A cross-reference behaviour** (call it B12, *point at*): hovering a part's name in a panel lights that part
   on the diagram in the accent, and clicking it pans to it. The dialog code already pans to a part
   (`reveal: part`). This is the dynamic form of "see Fig. 3".
5. **Query forms to check or add** (each `[?]` above): `items` and `states` after a stock; a stock's `measured
   from`; a sensor's `latest` as a series; a block's mark as a reading; a model's predicted y; `as response` for a
   goal; a process's structure as a table.
6. **A typographic mark for a reading's class** (literal, compiled, computed), said once in the key. Decision 4.

---

## 5. Decisions for the owner

1. **Should a part's detail be a dashboard of panels?** Should what a click on a part opens be a default dashboard
   per kind of part, configured in YAML and editable like any page, rather than code? Recommended: yes. It is the
   rule CLAUDE.md already states ("never hand-build a page section outside the panel system"), and every box above
   is an existing component with a model query. The cost is the move itself, and side panels will look the same
   across the three views.
2. **How should "open loop" be drawn?** Options: (a) only by absence, as Sterman does: no B marker, and the gap's
   connector ends at a short stub with a small open terminal; (b) Åström–Murray's cut: the return path drawn and
   broken by a gap with two short ticks, in the lighter tone; (c) a loop marker of its own, a circular arrow left
   open with no B or R in it. Recommended: (a) in Dynamics, while Blocks keeps its dashed "nothing acts for it"
   controller, which already is (b). Either way the side panel stops saying it.
3. **What should the gap's chart be?** The owner's "objects in this state" chart can be read two ways. One is the
   stock's objects over time, stacked by state, against the dashed desired level (3.1 B, all built). The other is
   the list of the objects now with a rule at the desired level (3.1 C, needs C1 `cut`). Recommended: both. B shows
   how the gap moves, and C shows which objects make it.
4. **Where should the words go?** Should P1's test ("draw it or cut it; the same for every part goes to the key;
   provenance goes to folded notes; one line otherwise") and P3's depth table be adopted as a rule in DESIGN.md
   §8.1 and DESIGNING-PAGES? And should a reading's class (declared, compiled, worked out) be marked
   typographically and explained once in the key, rather than written per part? A candidate: a worked-out value
   in italic, as a derived quantity is in a textbook. Recommended: adopt the rule. The italic is an open question
   worth one mockup on the live page first.
