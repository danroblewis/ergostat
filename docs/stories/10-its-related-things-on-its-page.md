# Story 10: its related things on its page

Status: **mockup** (2026-12-02), waiting for the owner's approval. Its questions for the owner are at the end. It
builds on story 9 (the associations) and docs/proposals/associations.md (section 6, the Related section).

Tests: none yet

**Who:** the owner, on one item's page, where the item is linked to items of another kind that have pages of their
own (a feature flag and the AI sessions that worked on it; a flower and the runs that evaluated it).
**When:** they want to see the related items' own views here (a session's transcript, a run's accuracy) without
leaving the page, or a roll-up over all of them, before opening any one.
**In their words (2026-12-02):** "should there be new panel types, should we have some way of iterating or repeating
over an association, can we do a regular panel type based on an association, this is similar to the OLAP ...
multi-dimensional analysis queries, would we have new data shapes, like if we wanted to show a session panel for a
claude code session, but it's on a page for an item that is only related to claude code sessions".

**Done when:** an item's page shows its associations in four ways, none a new component or shape: a roll-up (an
ordinary panel over `follow REL`), the Related section (story 9's build), a row repeated once per related item with
`$item` bound to it and a panel borrowed from the related kind's own page (`from:`), and a time chart with a series a
related item. By default a materialization's item page repeats, per association, the related kind's main panel, folded,
newest 3 and "N more". An association with no items says so in words; a folded copy asks nothing until opened.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open a flag's page | its sessions a folded line each (said, state, turns, cost), the newest 3, "2 more" | Which AI sessions worked on this, and what did each cost? |
| 2 | unfold one | that session's transcript, as its own page draws it | What did that session actually do? |
| 3 | open a flower's page | its runs' accuracy as bars, what they predicted as a stat | How do the runs that touched it compare, together? |
| 4 | read its time chart | a line a run, labelled at its end | How did each related run move over time? |
| 5 | open an item with none of a kind | one line saying none is linked yet, and from what | Is it empty, or broken? |

## The design: four ways, and what is new

1. **Roll-up across an association** (the OLAP case): an ordinary panel over
   `all | item $item | items | follow REL | ...` drawn by C4 Bars, C2 Stat tiles or C1 Table. The association is a
   dimension; S2 and S3 Pivot already carry the answer. Nothing new.
2. **The Related section**: story 9's build (proposal section 6), each related item said by its describing field
   (story 8's `said`) and its state, grouped by association: `all | item $item | items | associations | as table`.
3. **Repeat, and borrow.** A **row** (5.5's rows) already repeats by `{by: QUERY}`, each copy binding `$row` and
   the answer's other columns by name, at most 24 (spec/dashboards.py `_repeat`, components/panels/PanelBox.tsx
   `useCopies`). Two keys are new on a row's `repeat:`, and one on a panel:
   - `bind: item`: each copy binds `$item` to its row (today a word the dashboard already binds is never rebound, so
     a copy on an item page keeps the page's `$item`). Inside a copy, `$item` is the related item.
   - `most: N` (3 unless said, at most 24): copies drawn, and under the last a line, "2 more sessions · all 5 →",
     when the answer had more (today the cut at 24 is silent).
   - `from: MATERIALIZATION/ID` on a panel: the panel whose `id:` is ID on that materialization's item page (its `show:`, else
     the design's page for it: `session` for sessions), by reference, defined once there. It binds `$item` as that
     page does, so it is drawn unchanged in a copy. Panels in the model's YAML take `id:` (the designs' JSON already
     do).

   Neither is a component or a shape: a copy is the borrowed panel's own component over its own query, with a value
   bound (B9 with a word rebound), and `from:` is a reference, as `query: {preset: ...}` is for a query. Nothing like
   `from:` exists today.
4. **One series per related item** on a time chart: S1 with a series per item, drawn by C3, each line ink and
   labelled at its end.

**The default.** A materialization's default item page, for each association whose far materialization names a main panel
(`main: ID` on its `show:`; the built-in session: `transcript`), draws a row repeated by that association, folded,
newest 3, that panel borrowed. Mockup 1 is that default; the YAML under it is what it amounts to.

## What this asks of a model

For modelling agents (`ergostat help stories 10`). What the repeats and roll-ups read, so a structural change keeps
them possible (docs/MODELLING-WELL.md section 3, *What caused what*; docs/proposals/associations.md):

- **Links, not copies** (story 9): a session names its flag by the flag's key in a field declared a relation
  (`relations: {flag: {materialization: flag, inverse: sessions}}`), so `follow sessions` reaches it from the flag.
- **An event naming several things names each by its own field** (`run.predicted {run, flower, predicted}`), so the
  link is folded (the proposal's step 4) and a flower can `follow runs`.
- **A number over time is a field set by an event** (`run.scored {run, accuracy}` each 30 predictions), so `numbers`
  has a series of it per run.
- **A describing field** (`title`, `name`, a first message), so a copy's heading says the item in its own words.

## Mockup 1 (1280 wide): a feature flag and its AI sessions

`/checkout/flag/new-checkout-flow`. `flag` (proposed, rolling out, on, retired), keyed by name; sessions name a flag in
`flag`. Story 7's parts above are left out. Event and field names are stand-ins.

```
ergostat  System checkout v   Overview  Diagrams  Query  Inbox  Goals  Agents                     [last 7d v]  Auto
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 flag / new-checkout-flow                                                                                     (A)
 rolling out, entered 2d ago · first 9d ago · latest flag.percent-set, 3h ago · sessions 5 · cost $14.20
 ... what it is, its life, who shapes it (story 7)

 RELATED                                                                                                      (B)
 works on · session · 5 (N:1, field session.flag)
   s-7f3a  "raise the rollout to 25% after the error check"        ran         $3.10
   s-61c0  "why does the new flow drop the coupon field?"          ran         $4.85
   ... 3 more · all 5 →
 owned by · team · 1 (N:1, field flag.team)
   payments  "checkout and payments"                               busy

 ▸ s-7f3a  "raise the rollout to 25% after the error check"     ran, 3h ago · 14 turns · $3.10                 (C)
 ▾ s-61c0  "why does the new flow drop the coupon field?"       ran, 1d ago · 31 turns · $4.85
   TRANSCRIPT                                                                         turn   in    out    cost (D)
   user       why does the new flow drop the coupon field?                              1   12k   0.4k   $0.21
   assistant  I'll read the form's handler first.                                       2   14k   0.9k   $0.30
     Read   web/checkout/form.ts
     Bash   rg -n "coupon" web/checkout
   ▸ thinking, 2,140 tokens
   assistant  The new flow's serializer leaves out `coupon` when the cart is re-priced. ...
   Show all 31 turns
 ▸ s-5b2e  "draft the flag's kill switch runbook"               ran, 2d ago · 9 turns · $1.40
   2 more sessions · all 5 →                                                                                  (E)
```

Every copy is folded until opened (the viewer opened s-61c0; the fold is remembered in their browser, as a row's is).

```yaml
materializations:
  flag:
    dashboards:
      show:
        panels:
          - row: '{row} "{said}"  {state}, {last|ago} · {turns} turns · {cost_usd|usd}'
            repeat:
              by: {model: "all | item $item | items | follow sessions | sort -last | show said, state, last, turns, cost_usd"}
              bind: item
              most: 3
            collapsed: true
            empty: "No AI session names this flag yet (sessions name one in their flag field)."
            panels:
              - {from: session/transcript}
```

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| A head | C8 Document (story 7's `head`) | `all \| item $item \| items \| show id, materialization, state, ... \| as document` | as built | yes |
| B Related | C1 Table, `group` | `all \| item $item \| items \| associations \| as table` | story 9's: `association` the group, `item` (`link to item`), `said`, `state`, `cost_usd` | story 9's build (**G1**) |
| C a copy's heading | a row (5.5) | its title, a template of the repeat's columns | `repeat: {by, bind: item, most: 3}`, `collapsed: true` | rows yes; `bind`, `most` **G2** |
| D in a copy | C18 Transcript, borrowed | `from: session/transcript`: `all \| sessions \| where id = $item \| events \| as log` | the session page's own (`controls`, `live`) | C18 yes; `from:` **G3** |
| E more | the row's "N more" line | the repeat's answer, its rows counted | a link to the related list | **G2** |

## Mockup 2 (1280 wide): a flower and the runs that evaluated it

`/iris/flower/f-017`, story 9's Iris model: `run.predicted {run, flower, predicted}` links a run and a flower (N:M);
`run.scored {run, accuracy}` sets a run's accuracy as it goes. A flower has no states.

```
 flower / f-017                                                                                               (A)
 no states · measured 20d ago · species setosa · sepal 5.1 × 3.5 · petal 1.4 × 0.2

 RELATED                                                                                                      (B)
 evaluated by · run · 12 (N:M, from run.predicted)                                                       inferred
   r-12  knn k=5         finished    predicted setosa
   r-11  tree depth 3    finished    predicted versicolor
   ... 10 more · all 12 →

 ┌ Its runs' accuracy ───────────────────────────────────┐  ┌ What its runs predicted ──────────────────────────┐
 │ r-12  knn k=5        ███████████████████████  0.97    │  │  setosa         versicolor                        │
 │ r-09  svm            ██████████████████████   0.95    │  │  11 of 12       1 of 12                           │
 │ r-11  tree depth 3   ███████████████████      0.91    │  │  its species: setosa                          (D) │
 │ ... 9 more                                       (C)  │  │                                                   │
 └───────────────────────────────────────────────────────┘  └───────────────────────────────────────────────────┘
 ┌ Its runs' accuracy as they ran: the newest 8 ──────────────────────────────────────────────────────────────┐
 │ 1.0 ┤                                         ────────────── r-12                                          │
 │     │                            ╭─────────────────────────── r-09                                         │
 │ 0.9 ┤             ╭──────────────╯   ──────────────────────── r-11                                         │
 │     │  ╭──────────╯                                                                                        │
 │ 0.8 ┤──╯                                                                                              (E)  │
 │     └──────────┬──────────────┬──────────────┬──────────────┬──────────                                    │
 │              20d ago         15d            10d             5d        now                                  │
 └────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Box | Component | Query | Options | Exists? |
|---|---|---|---|---|
| A head | C8 Document | story 7's `head` | as built | yes |
| B Related | C1 Table, `group` | `all \| item $item \| items \| associations \| as table` | as mockup 1, `predicted` the link's own fact | **G1**; the link's facts **G6** |
| C bars | C4 Bars | `all \| item $item \| items \| follow runs \| show model, accuracy \| sort -accuracy \| as bars` | label `{row} {model}`, measure `accuracy`, `empty: "No run has evaluated this flower yet."` | yes, once runs are followed from events (proposal step 4) |
| D stat | C2 Stat tiles | `all \| item $item \| items \| follow runs \| show predicted \| as pivot` | a tile a value: its count "of {total}"; a `says:` with the flower's species | a count by value: **check**; `predicted` **G6** |
| E series | C3 Time chart | `all \| item $item \| items \| follow runs \| sort -last \| first 8 \| numbers \| where field = accuracy \| as series` | `range: series`, labels at the lines' ends, the note "4 more runs" | **G5** |

No box needs SQL, PromQL or the events language, and none a new component or shape.

## When an association has no items, and the limits

- **None linked:** the row draws once, its heading the association's words and one line, the row's `empty:` (by
  default "No session names this flag yet."), never a blank or a failing look. A roll-up says its `empty:`. An
  association not yet countable (an inferred one not yet written) says "not measurable yet: this association is
  inferred, not written".
- **At most N copies:** `most:` 3 unless said, at most 24 (`MOST_REPEATS`); the rest are the "N more" line. A copy's
  panels count toward the dashboard's 24 once, not per copy.
- **Cost:** the repeat's query reads the item index (`follow`: at most 300 lookups by id, said in its notes when
  cut), never the record. A folded copy asks nothing: its heading is the repeat's own answer. An opened one asks its
  panels; a borrowed live panel is live only while open. A time chart takes at most 8 series a related item.

## The gaps

**G1, `items | associations`** for one item: story 9's Related section, being built now (proposal step 5).

**G2, a row's `repeat:` takes `bind: item` and `most: N`** (spec/dashboards.py `ROW_KEYS`, `_repeat`;
PanelBox.tsx `useCopies`): `bind` rebinds one page word to each copy's row; `most` cuts and draws "N more · all M →"
under the last copy; a row's `empty:` words; a folded copy's panels not asked. Declared for the editor.

**G3, `from: MATERIALIZATION/ID`** on a panel, and `id:` on a model's panels. Checked at load: a missing materialization or id
is an error at its line, and a borrowed panel's words must be ones the copy binds.

**G4, a materialization's main panel**: `main: ID` on its `show:`; the default item page's repeated rows, one per
association whose far materialization names one.

**G5, `numbers` over several items**: a series per item and field, named by the item (today `_own_series` keys by
field alone, so twelve runs' accuracy would be one line).

**G6, a link's own facts after `follow`** (`predicted` on a run–flower link): the proposal's question 1 and step 4.

## What is reused

Rows and their `repeat: {by: QUERY}`, `collapsed:` and fold memory (5.5); C18 Transcript and the session page's
`transcript` panel; C1 with `group`, C2, C3 (`range: series`), C4; `follow`, `numbers`, `as pivot`; story 7's head,
story 8's `said`, story 9's associations.

## Questions for the owner

1. **Which associations the default repeats.** Only those whose far materialization names a main panel (sessions: the
   transcript), or every association, a copy drawing the related item's head where it has none? Recommended: only
   those with a main panel; the rest are already in Related.
2. **Folded or open.** Every copy folded (as above), or the newest open? Recommended: all folded; the heading says
   the session, and a folded copy costs nothing.
3. **How many.** Newest 3 and "2 more", or 5, or as many as fit? Recommended: 3 by default, `most:` up to 24.
4. **Where "all 5 →" goes.** The related materialization's list narrowed to this item's links (`/session?with=flag`,
   story 9's question 4), or the Query page with the repeat's query? Recommended: the list, as story 9.
5. **Naming a borrowed panel.** `from: session/transcript`, by the panel's `id:` on that page, or by its title
   (`from: session/Transcript`)? Recommended: the id; titles are reworded.
6. **The page's own item inside a copy.** With `bind: item`, `$item` is the session there; does a copy need the flag
   too (as `$page_item`)? Recommended: not until a panel asks for it.
7. **Too many lines.** A flower evaluated by 40 runs: the newest 8 a line each with "32 more" said, or the best and
   worst 4, or a band of all with the newest drawn? Recommended: the newest 8.
8. **An empty association on the default page.** Shown as one line ("No session names this flag yet."), or the row
   left out (`quiet`)? Recommended: shown; that none is linked is an answer.
