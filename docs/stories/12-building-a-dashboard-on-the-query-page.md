# Story 12: building a dashboard on the Query page

Status: **built** (2026-12-03), its questions answered as recommended (the owner approved it with all seven: the canvas
below the box at full width, beside it only above 1600 wide; designed pages open on it too; Make a dashboard of this…
opens it here; the drafter's reasons on its question's item only; both Edit and Into the box, Into the box first; the
code in `pages/query/`; a whole bare slice dragged on, a panel a section). It builds on story 2 (the Query page), story
11 (the whole slice drawn there), docs/proposals/model-algebra.md 12.8 (dashboards as a fork of the page's slice) and 13
(named panels, the kind inferred from `as`, D6, D16), and on the page drafter (docs/bible/proposals/page-designer.md,
built as `pages: ask` and `pages: auto`).

Tests: tests/test_react_query_canvas.py, tests/test_query_canvas_save.py, tests/test_page_drafter_placed.py

**Who:** the owner building a page from something they found useful; and the page drafter (modelling's AI rung, and
the rungs below it) building one from a question.
**When:** a query on the Query page answers something worth keeping, and they want it on a dashboard now, arranged,
without the round trip of making an empty panel and configuring it.
**In their words (2026-12-03):** "it would be kind of nice if I could make a dashboard on the query page itself. The
top of the page is a query interface and I am basically defining a panel here. If I wanted to make it a real panel for
a dashboard I could basically promote it, and maybe configure a couple extra things to make it a real panel. It might
even make sense to be able to drag and drop a 'query' onto a dashboard canvas, so that it's super easy to add panels
and adjust them after, instead of the multi-step low-value process of creating an empty panel and configuring it. I
could start with something I find valuable and ramp it up into something very useful."
And for the drafter: "take a question or a situation and explore some model query options, then follow some design
rules for where to place them on a canvas, and take note of information density and intended thought processes and
visual flow."

**Done when:** on the Query page, a query whose answer is drawn can be named and dropped onto a dashboard shown below
it in edit mode, where it lands at the place dropped, at a size its kind suits, and can be moved and resized as any
panel there; a panel on that dashboard can be taken back into the query box, changed, and run into its place; Save
writes the dashboard as the dashboard's own Save does; the page drafter uses the same page and the same steps, and
says for each panel it placed which question it answers and why it is where it is.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | run a query that answers something useful | story 2's answer, and under it a line to keep it: its name, the kind inferred from its `as` | Is this worth keeping, and as what? |
| 2 | Open a dashboard here, choose chirp's Overview (or a new one) | that dashboard below, in edit mode, its edit bar as on its own page | Where would it go? |
| 3 | name it, drag it onto the dashboard | a hairline where it would land; on release, the panel there, drawn live, unsaved | Does it read well there? |
| 4 | drag its edges, move it | it snaps to the grid's widths and heights, as any panel in the editor | Is it the right size and place? |
| 5 | click Into the box on a panel there | its query in the box; Run redraws it in its place | Can I improve it where it is? |
| 6 | drag a section of a bare slice (story 11) | that section becomes a panel, its `\| as X` written | Can I keep just this part of what I found? |
| 7 | ask the drafter a question in the dashboard's Draft with AI box | its plan, the queries it tried, its panels placed, each saying why there | What would a good page for this be, and why? |
| 8 | Save | the dashboard written into the model at once, as now | Is it kept? |

## The design

### One page, two halves

The Query page keeps story 2's top half: the source, the box, the answer drawn. The answer is **the panel being
built**: it already is a panel (`PanelBox` of `{panel, query, draw}`, story 2), so promoting it means naming it, not
making something new. Below it, on request, the **canvas**: a dashboard of this system drawn in edit mode by the same
code that edits a dashboard where it is drawn (`useEditing`, `DashboardView`: SPEC 4f, *Editing in place*), with its
own edit bar. The canvas is not a new kind of page and not a new component: it is the dashboard itself, being edited,
shown below the box.

### Promote: name it, and the kind follows

Under the drawn answer, one line (the **keep line**) replaces nothing and adds three things:

- **Name** (required, D16). Filled with a guess from the query (its focus and shape: "structure-searched: its loop"),
  selected so typing replaces it.
- **Its kind, said, not chosen**: "drawn by Diagram, from `as control`" (13.1: the `as` names the kind, else the
  shape's first component). Story 2's Kind select stays above for trying another way to draw it; changing it to a kind
  the `as` does not name writes `as KIND` into the query (`as bars`), so the query stays the one place the rendering is
  chosen. A SQL or PromQL query keeps `kind:` (13.1, rule 3).
- **More** (folded): the two or three things that make it a real panel and that story 2's Options do not hold: its
  caption (`says:`), its words when empty (`empty:`), its size. Everything else is the Options story 2 already has.

The handle `⠿` before the name drags it; **Put on the dashboard** places it at the end of the canvas (for the keyboard,
and for anyone who would rather not drag). With no canvas open, it opens one.

A query whose answer is a whole slice (story 11) has no keep line: a panel draws one rendering (D6). Each section's
heading has the handle instead, and dragging a section makes a panel of that section's query, its `| as X` written
(row 6).

### The canvas

- **Which dashboard:** a select above it, "Dashboard: chirp · Overview" (this system's dashboards and designed pages
  that can be saved here, as Add to a dashboard… lists them today), or "A new dashboard…" with its name. Opening it
  costs nothing until chosen.
- **Edit mode, as on its own page:** the same edit bar (Add panel, Add row, Save at its levels, Cancel, Reset to
  ergostat's), the same handles, the same drop hairline in the accent, the same right and bottom edges to resize
  (lib/arrange.ts: twelve columns; s, m, l, full; `tall`). Nothing about arranging is new.
- **A drop from the box:** the panel being built is added to the draft where it is dropped (before the panel under the
  hairline, or into the row whose heading it is dropped on), at a size by its kind (a diagram `l`, a table or a time
  chart `m`, a stat `s`), drawn live at once. Unsaved until Save, as every change in edit mode.
- **Into the box:** each panel on the canvas gets, beside Edit and Remove, **Into the box**: its query, kind and options
  go into the Query page's box above, and the box's heading says "Changing its loop, on chirp · Overview". Run redraws
  that panel in its place on the canvas (the draft, unsaved). **Done** returns the box to an ordinary query. The
  panel editor dialog (Edit) stays for everything else.
- **Save** is the dashboard's own (POST /api/dashboards/save, at the levels the page offers); the panels are written in
  the new form (13.1: `name:`, the `kind:` left out where the `as` says it). The owner saving is the owner accepting.

### A dashboard as a fork of a slice (12.8)

When the canvas's dashboard is a page with an address (a goal's page, a materialization's list), its `$slice` is known
(12.6). A panel dropped from a query that starts with that slice's text is written from `$slice`
(`all | goal structure-searched | runs | as table` becomes `$slice | runs | as table`), so it moves with the page; one
that starts elsewhere is written as it is and `check` names it a panel about another slice (12.8, *A check*). The
canvas's head says the page's slice ("this page's slice: `tasks | goal tasks-running-held`") and **Open as a query**
puts it in the box, bare, so its sections (story 11) are the members to choose from.

### The drafter on the same page

The drafter already plans and drafts a page from a question in the dashboard's Draft with AI box (lib/draftPage.ts,
query/pagedrafter.py: its plan of the problem, what to know at a glance, a line a panel; shown unsaved; Regenerate,
Draft new; the owner's Save keeps it). On the canvas it is the same box, and it works the way the owner does here,
in three steps (12.8, *the page drafter's workflow*):

1. **Explore.** It picks the slice the question is about and asks it bare (story 11), then tries members on it
   (`| as control`, `| crossings | as table`, `| show r, y | as series`). Each query it tried is kept, with its shape,
   its size, and whether it kept it and why not (empty, too many series, says the same as another). **Tried** lists
   them under its plan; a click on one puts it in the box above, so the owner can pick up any of them by hand.
2. **Choose.** It keeps the members that answer the questions in its plan's "at a glance", one panel a question.
3. **Place.** It lays them out by the layout rules (below), and records **why each is where it is**: the question it
   answers, its place in the reading order, and the rule that put it there ("1st: the answer, a diagram, above the
   fold"; "beside its loop: the table that explains where it stops"). In edit mode each drafted panel shows that one
   line, muted, under its title row; it is not saved into the dashboard. It is kept with the drafted page, on its
   question (an item of `ergostat.question`, where the plan and the draft are kept now), so the reasons are an object
   with a history, readable on the Query page.

**The layout rules** it follows are DESIGNING-PAGES's, with page-designer.md's additions (*Above the fold*, *The order
of a page*, data-ink) and 12.8's: the answer to question 1 whole on the first screen at 1280×900; the diagrams first
(invariant 9); a table beside the drawing it explains; small multiples for comparisons, never a tangle; six to twelve
panels, more is a second page. **Density** is measured, not guessed: panels on the first screen (from their sizes),
each panel's rows or series against what it shows (story 11's counts), and nothing drawn twice. The drafter's plan
says the reading order it intends ("its loop, then where it stops, then what acted"), and its placement follows it
left to right, top to bottom.

The owner then does what they would with their own panels: drags, resizes, takes one into the box, removes one,
Saves. Their changes to a drafted page are what the drafter learns from, as now.

## Mockup 1 (1280 wide): the query, promoted, and the canvas

On the copy of `examples/aws-sim` (system `chirp`): the owner found `structure-searched` stuck and wants it on chirp's
Overview.

```
ergostat  System chirp v  Running  2 for you   Overview  Diagrams  Query  Inbox 2  Goals  Agents        Since start v  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Query · chirp                                                                                               [Run ⌘↵]
┌ Source: (•) model  ( ) SQL  ( ) PromQL  ( ) events ─────────────────────────────────────────────────────────────────┐
│ all | goal structure-searched | as control                                                                     (A) │
└──────────────────────── A model query: what to read | what to keep | as a shape. ⌘↵ runs it. How to write a query ─┘
 control · 9 of 164 parts                                                     Kind of panel [Diagram v]  Options ▸  (B)
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
 │  r ──▶ (Σ) ──▶ [keep-structure-searched · rule] ──▶ [structure-finder · program]  stuck here ──┐              (C) │
 │          ▲−                                                                                      │                  │
 │          └──────────────────────────────── [sensor] ◀──────────────────────────────────────────┘                  │
 └──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
 ⠿ Name [structure-searched: its loop      ]  drawn by Diagram, from as control   ▸ More   [Put on the dashboard]  (D)
 ▸ Rows   ▸ YAML of this panel   ▸ Recent queries
 [Add to a dashboard…]  [Make a dashboard of this…]  [Copy YAML]  [Copy link]  [Make a goal…]                    (E)

 Dashboard [chirp · Overview v]   editing: drag a panel here, or Put on the dashboard                          (F)
 [Add panel] [Add row] [Save for this overview (chirp)] [Save for every overview in this project] [Cancel]
 Draft with AI [What you are facing and what you want to know, in your own words            ] [Draft]           (G)
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ⠿ Modelling                                                                         Into the box   Edit   Remove  (H)
   Modelling's drafting is off (ai: false): events are recorded but not sorted or drafted. ...
 ⠿ Goals                                                                             Into the box   Edit   Remove
   goal            status   keeps                now   how far
   router-budget   met      router-spend ≤ 1     $0    within its bound
 ⠿ Inside                                                                            Into the box   Edit   Remove
   modelling   1 goal stuck inside: structure-searched          inside: 10 stocks, 19 flows, 5 goals
 ─────────────────────────────────────────── (the hairline in the accent: where it would land) ──────────────── (I)
 ▸ What it costs
 ...
```

| Box | Component | Query | Exists? |
|---|---|---|---|
| A query box | story 2's `QueryEditor` | the text | yes |
| B answer line, Kind, Options | story 2's `AnswerLine`, `KindHead`, `DrawForm` | | yes |
| C the panel being built | C10 Blocks diagram, by `PanelBox` | `all \| goal structure-searched \| as control` | yes |
| D the keep line | the page's own line: a name field, the inferred kind in words, More (says, empty, size), the drag handle, Put on the dashboard | the kind from the query's `as` (13.1) | **new**: G1, G2 |
| E action row | story 2's | | yes; Make a dashboard of this… opens the canvas here (G3) |
| F the canvas's head and edit bar | the dashboard editor's (`useEditing`'s `bar`) and a select of dashboards (Add to a dashboard…'s list) | | yes; shown on the Query page **G3** |
| G Draft with AI | the editor's draft box (`lib/draftPage.ts`) | | yes |
| H the canvas | `DashboardView` in edit mode: each panel its own component and query, as on its page | the dashboard's panels | yes; Into the box **G5** |
| I the drop line | lib/arrange.ts's hairline | | yes; a drop from outside the grid **G4** |

## Mockup 2 (1280 wide): dropped, resized, and changed in place

Dropped after Inside, then its right edge dragged to two thirds; the owner then wants its runs beside it, so drags the
Runs section of `all | goal structure-searched` (bare, story 11) next to it.

```
 ⠿ Inside                                                                            Into the box   Edit   Remove
   modelling   1 goal stuck inside: structure-searched          inside: 10 stocks, 19 flows, 5 goals
 ┌ ⠿ structure-searched: its loop ─────────── Into the box Edit Remove ┐ ┌ ⠿ structure-searched: its runs ─ ... ─┐
 │  r ─▶ (Σ) ─▶ [keep-structure-searched · rule] ─▶ [structure-finder] │ │ structure-finder  2m ago  failed:     │
 │        ▲−                                   stuck here ──┐          │ │   exited 1                            │
 │        └──────────────── [sensor] ◀──────────────────────┘          │ │                                       │
 │                                         two thirds (l)  ◢ resize    │ │                          a third (s)  │
 └─────────────────────────────────────────────────────────────────────┘ └───────────────────────────────────────┘
   unsaved: 2 panels added                                     [Save for this overview (chirp)]  [Cancel]
```

Into the box on "its runs" puts `all | goal structure-searched | runs | first 20 | as table` in the box, headed
"Changing structure-searched: its runs, on chirp · Overview  [Done]". The owner writes `| show block, ended, why` before
`as table` and Runs: the panel on the canvas redraws with those columns.

What Save writes (the new form, 13.1):

```yaml
dashboards:
  overview:
    system: chirp
    panels:
      # ... the panels it had ...
      - name: "structure-searched: its loop"
        query: {model: "all | goal structure-searched | as control"}       # as control → the Diagram
        size: l
      - name: "structure-searched: its runs"
        query: {model: "all | goal structure-searched | runs | first 20 | show block, ended, why | as table"}
        size: s
```

## Mockup 3 (1280 wide): the drafter on the same page

The owner types into Draft with AI: "why is structure search stuck, and what would unstick it?" on a new dashboard.

```
 Dashboard [A new dashboard: structure-search v]   editing                                                         (F)
 Draft with AI [why is structure search stuck, and what would unstick it?                    ] [Draft] [Regenerate]
 Drafted by the AI agent (route: ai) · 6 panels · $0.04                                                  ‹ 1 of 1 ›
 Its plan                                                                                                         (J)
   The problem: goal structure-searched is stuck at its block structure-finder, which exits before searching.
   At a glance: 1. where its loop stops  2. why the block fails  3. what it needs to run
 ▸ Tried: 9 queries, 6 kept                                                                                       (K)
     all | goal structure-searched                                  slice, 9 parts     explored (story 11)
     all | goal structure-searched | as control                     control, 9 parts   kept: question 1
     all | goal structure-searched | runs | first 20 | as table     table, 1 row       kept: question 2
     all | goal structure-searched | as series                      series, none       dropped: no readings yet
     all | goal structure-searched | events | as log                log, 4 events      dropped: says what runs says
     ...
 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ┌ ⠿ Where its loop stops ──────────────────────────────────┐ ┌ ⠿ Why the block fails ─────────────────────────────┐
 │ 1st, the answer above the fold: a diagram first           │ │ 2nd, beside the drawing it explains: a table        │ (L)
 │  r ─▶ (Σ) ─▶ [keep-…] ─▶ [structure-finder] stuck here    │ │ structure-finder  failed: exited 1                  │
 │                                                           │ │ "discover: true needs the discover extra"           │
 └───────────────────────────────────────────────────────────┘ └─────────────────────────────────────────────────────┘
 ┌ ⠿ What it needs to run ───────────────────────────────────────────────────────────────────────────────────────────┐
 │ 3rd, the detail: full width, after the answer and its evidence                                                     │
 │ structure-finder · program · reads its parameters: discover (true) · needs the discover extra                       │
 └────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
   first screen: questions 1 and 2 whole, 2 panels · 6 panels in all                                              (M)
```

| Box | Component | Query | Exists? |
|---|---|---|---|
| J its plan | the draft box's plan, as drawn now | the drafter's answer (`plan`) | yes |
| K Tried | C1 Table, folded, a row a query: the query (a click: into the box), its shape and size, kept or dropped and why | the question's tried queries (proposed: `all \| item ergostat.question/ID \| items \| events \| where type = question.tried \| show query, shape, size, kept, why \| as table`) | the record of them **G6** |
| L why it is here | one muted line under a drafted panel's title, in edit mode only | the question's placement record, by panel | **G6** |
| the drafted panels | C10 (`all \| goal structure-searched \| as control`), C1 (`... \| runs \| first 20 \| as table`), C8 Document (`all \| block structure-finder \| as document`) | as the drafter wrote them | yes |
| M density | one line: panels on the first screen at 1280×900, questions answered there, panels in all | from the panels' sizes | **G7** |

## What exists today, and what is new

| | today (built) | new here |
|---|---|---|
| the panel being built | story 2: the box, the answer drawn by a kind, its Options, its YAML | its name; the kind said from its `as` (13.1); More: `says`, `empty`, size |
| keeping it | **Add to a dashboard…**: a dialog, a dashboard of this system or a new one, the panel appended at the end, saved at once | the canvas: dropped where it belongs, seen there, arranged, saved with the dashboard's own Save. Add to a dashboard… stays, as the quick way without looking |
| a dashboard from it | **Make a dashboard of this…**: goes to `/?new=dashboard`, the drafter given the query as a hint | the canvas opens here with a new dashboard, the query already on it, the drafter's box ready |
| the YAML | **Copy YAML** of `{panel, query, draw}` | the same, in the new form (`name`, kind inferred) |
| arranging | the dashboard editor's edit bar: Add panel, Add row, Save at its levels, Cancel, Reset; handles, drag to move, edges to resize, arrow keys | the same, on the Query page; a drop from outside the grid; Into the box |
| the drafter | Draft with AI, its plan, Regenerate, Draft new, the last 5 drafts kept, shown unsaved | the queries it tried, kept on its question; why each panel is where it is; the density line |

## Does it need a new component?

No. Checked against DESIGN-BIBLE 4.2:

1. Every panel is drawn by a component it already has (C1, C8, C10 here; any of them in general), from its own query.
2. The canvas is the dashboard editor (`useEditing`, `DashboardView`), which draws no data of its own: it arranges
   panels. The keep line, the Tried list's frame and the "why here" line are editor controls and a C1 Table, not
   components that draw a shape.
3. No new shape: Tried is a table (S2); the placement reasons are rows on the question's item.

What is new is ordinary reviewed code in the editor and the Query page (the gaps below), plus the drafter recording
two things it already knows. 4.2's item 2 (a new `.tsx` under `components/`) is why this is written down first: the
Query page's half that holds the canvas belongs in `pages/query/` and reuses `useEditing`; if it turns out to need its
own file under `components/panels/`, that is the owner's call (question 6), not this story's.

## At narrow widths

Under 1000 wide the canvas is below the box as above, and the grid's widths collapse as a dashboard's do (s and m to
the full width under 720). Dragging still works, and Put on the dashboard and the handle's arrow keys do the same
without a drag, which is what a phone uses. Above 1600 wide, the canvas may sit beside the box (question 2).

## What this asks of a model

For modelling agents (`ergostat help stories 12`). Nothing new. A dashboard built here is as good as its queries: parts
named and described in the world's words (docs/MODELLING-WELL.md section 4), and goals whose loops are closed, so
`as control` draws where a loop stops.

## The gaps

Each is ordinary reviewed code, none a component or a shape.

**G1, named panels in the editor** (13.1, D16, decided, not built): `name:` required, `kind:` optional and inferred from
the `as`, `title:` and `panel:` read for one release; spec/dashboards.py `PANEL_KEYS`; the editor and Copy YAML write
the new form.

**G2, the keep line**: the name (guessed from the query's focus and shape), the inferred kind in words, More (`says`,
`empty`, `size`), the handle and Put on the dashboard; a kind changed to one the `as` does not name writes `as KIND`.

**G3, the canvas on the Query page**: a dashboard of this system chosen and drawn below the box in edit mode by
`useEditing`, the same bar and Save; Make a dashboard of this… opens it here, the query on it.

**G4, a drop from outside the grid**: lib/arrange.ts `dropAt` taking a panel that is not in the draft yet (from the
keep line's handle, or a bare slice's section heading), placed before the panel under the hairline or into a row.

**G5, Into the box**: a canvas panel's query, kind and options loaded into the box, the box's heading naming it, Run
writing the change into the draft in its place, Done releasing it.

**G6, what the drafter tried and why each panel is where it is**: recorded as events of its `ergostat.question` item
(each query tried, its shape and size, kept or dropped and why; each panel's question, place in the reading order and
rule), so they are folded into the object the plan already lives on; read by a model query, drawn by C1 and by the
one muted line under each drafted panel in edit mode.

**G7, the density line and the layout rules**: the first screen's panels counted from their sizes at 1280×900; the
rules themselves written into DESIGNING-PAGES (page-designer.md's additions, and 12.8's "own document later"), so the
owner and the drafter read the same ones.

**G8, `$slice`** (12.6, decided, not built): a dropped panel written from its page's slice, and `check` naming a panel
about another slice.

## What is reused

Story 2's Query page; story 11's slice view and its sections; `PanelBox`; the dashboard editor whole (`useEditing`,
`DashboardView`, lib/arrange.ts, the edit bar, Save at its levels, rows); the Add to a dashboard… list of dashboards;
the page drafter (lib/draftPage.ts, query/pagedrafter.py: its plan, Regenerate, the record of questions); C1, C8, C10.

## As built (2026-12-03)

- **The keep line** (G2): `pages/query/KeepLine.tsx`. The name is guessed from the query's focus and steps
  (`building.ts` `guessName`), its size follows its kind until chosen in More. A bare slice's answer has the whole
  slice's handle in its place; a section's own handle is the slice view's (story 11, 2026-12-04): it moves the section on the slice's grid, and let go over the canvas puts it there.
- **The canvas** (G3, G4, G5): `pages/query/Canvas.tsx`, `useEditing` with `dragIn`, `putIn`, `replace` (G4's drop
  from outside the grid shares a panel's own drag's placing, `whereAt`). Chosen in the address (`canvas=`): the
  system's Overview, Goals, Agents (each saved at its levels, its slice known), a dashboard it declares, or a new one.
- **The new form** (G1 for this page): the canvas's Save writes every panel of its dashboard as `name:`, `kind:` left
  out where the `as` says it (`EditableDashboard.tsx` `namedOf`). A dashboard's own page still writes the form it was
  read in, until its tests move with it.
- **The drafter** (G6, G7): `ergostat.question.tried` and `ergostat.question.placed` on the question's item; the AI
  rung explores the slice bare (its sections as members), may draft a `diagram`, and says `answers` and `why` per
  panel, the layout rules placing those it does not. The first screen is measured as drawn (the panels whole in the
  first 650 px), not computed. The layout rules are in `ergostat/library/templates/modelling/page-design.md`, *Laying
  the page out*, which the drafter reads whole.

## Questions for the owner (answered: as recommended)

1. **Canvas below or beside.** Below the box at full width, so each panel's size is the size it will have; or beside
   it, the dashboard at half width? Recommended: below, with the box and the panel being built kept in view while the
   canvas scrolls under them; beside only above 1600 wide.
2. **Which dashboards the canvas can open.** Only the system's own dashboards and a new one (as Add to a dashboard…
   offers), or also its designed pages (a goal's page, a materialization's list), saved at their levels? Recommended: both;
   a designed page is where 12.8's `$slice` makes a dropped panel move with the page.
3. **Make a dashboard of this….** Open the canvas here (as above), or keep going to the new dashboard's own page as
   today? Recommended: here; the point is not to leave the query.
4. **Where the drafter's reasons live.** On its question's item only (as above, shown in edit mode, not saved in the
   YAML), or also as a `why:` key on each saved panel? Recommended: the question's item only; the YAML stays what the
   page draws, and the reasons keep their history where the plan already is.
5. **Into the box, or the panel editor.** Should Edit on a canvas panel always take it into the box (one way to change
   a panel), with the editor dialog kept for rows and the options the box does not hold? Recommended: both for now,
   Into the box first in the panel's tools; see which the owner uses (the record of use says).
6. **Where the code goes.** The canvas half in `pages/query/` reusing `useEditing` (no new file under `components/`),
   or a shared `components/panels/QueryCanvas.tsx` so the panel editor can use it too? Recommended: `pages/query/`
   first; move it only when a second page needs it.
7. **A bare slice dragged whole.** Dragging the slice line itself (all its sections) onto the canvas: a panel each
   section, or not offered? Recommended: offered, as 12.8 reads a dashboard as a fork of the slice: one panel each
   section that has data, in 12.2's order, each `$slice | as X` on a page with a slice.
