# Story 6: why was I sent here

Status: **built** (2026-12-01), with story 7, its questions answered as recommended (the owner: "yes, and do those
things"; story 7, *Story 6, built with it*). The mockup was written from the owner's report of an engine fault
on their work instance. Four bugs it found were fixed first, outside this mockup (2026-12-01): a time field said as a
raw epoch (`since: 1,796,155,303`), the process map's states drawn with no line between them when the window held no
move, "Nothing in the model reads it yet" on ergostat's own materializations, and an accept: all fault that named a request
without linking it or saying what it asked.

Tests: tests/test_item_as_node.py, tests/test_react_item_as_node.py

**Who:** the owner, at work, with ergostat running beside a job system.
**When:** the header says something urgent (*8 engine faults*, a goal stuck, *3 for you*), or any page links to a
materialization's list (often filtered to a state: `/ergostat.fault?var-state=open`) or to one item (`/item/...`), and they
click it to see what needs them.
**In their words (2026-12-01):** "I keep seeing this '8 engine faults', and I click it so it goes to
'/ergostat.fault?var-state=open'. On this page, it gives me a schema of what an ergostat.fault is ... the reason I
clicked this link was to see the faults that I needed to see ... 'Its newest objects', this panel just tells me the ID
of each object and when it was last changed. It doesn't tell me what the fault is ... What I'm looking for is some
text or diagram or chart or something that tells me why I was sent to this page. I have clicked 2 pages now and not
found an answer ... 'Its fields now': what: ...; why: ...; since: 1,796,155,303. I would guess that the 'what' and
'why' fields are the only things I care about ... I clicked on that page to find the most representative values on the
materialization, it is the item page, and it took me forever to find it."

**Done when:** a link to a materialization's list, filtered to a state, shows first, above the fold, a table of those items
with the fields that say what each is and why it matters (what, why, since as a time, a link to what it is about, what
to do), newest first; and an item's page leads with its own representative fields (for a fault: what and why) under
its name, before any diagram. What the materialization is (its schema, its states' counts and stays, its definition) is
still on the list page, folded below. Every materialization says its representative fields, declared or inferred, so every
list and item page can lead with them.

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | click *8 engine faults* | the 8 open faults, a row each: since when, what, why, what it is about (a link), what to do | Which faults need me, and what are they? |
| 2 | read a row | its what and why in words, its since as a time ("10:02 today", "for 2h 14m"), never a number | Is this new, or has it been failing all day? |
| 3 | click what it is about | the request (or block, or materialization) the fault is about, on its own page | What is it about? |
| 4 | click the fault | its page: its name (what), then why, what it asked, why it waits, since, as its first lines | Why was I sent to this one? |
| 5 | read on | where it is in its process (open, then cleared: the line between them drawn), its timeline | Will it clear itself, and when did it start? |
| 6 | open *About ergostat.fault* | what a fault is: what ergostat does with one, its schema, its states and stays, its definition | What is this kind of thing, in general? |

## What this asks of a model

For modelling agents (`ergostat help stories 6`). Built: what it asks, and what a structural change should not take
away:

- **A materialization's `show:` lists the fields that say what an object is and why it matters**, the most telling first
  (a fault's: what, why, about, since), never its id, its state or ergostat's bookkeeping: they are its representative
  fields, the columns of its list and the first lines of its items' pages. With no `show:` they are inferred (gap G1),
  and the page says so; declare them for a materialization the owner opens often (docs/MODELLING-WELL.md section 1, *System
  size, splitting, and the boundary*: a system's `show:`, the same idea for a system's parts).
- **A materialization names its objects (`name:`)** with the words a person would use, never a hash: the name is the item
  page's heading and the list's first column (story 5's item names).
- **Time fields typed `time`** (`fields: {since: time}`), so the page says them as times; durations `duration`.
- **A field naming another object holds that object's id** (`ergostat.modelling-request/29b6881be3`, `task/812`), so
  the page links it; declare the relation (`relations:`) when the link is part of the work
  (docs/MODELLING-WELL.md section 3, *What caused what*).
- **Its states declared in order** (docs/MODELLING-WELL.md section 3, *Declare the states*), so the list can filter
  to one and the process map draws the moves between them even in a quiet window.

## The mockup

Two pages, each configuration: the materialization list (`current`'s `materialization` page, and each design's own: v1 to v5
draw their own list, so each takes the same first two panels) and the item page (`current`'s `item`, every design's).
Every box is a Design Bible component and a model query. *Gap* names what does not exist yet.

### The list, filtered to a state (`/ergostat.fault?var-state=open`)

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ ergostat.fault · Engine faults        8 open · 31 cleared · ergostat's own          [Edit]    │  1 Document (head)
│ each part of the engine's own loop that failed ... counted in the header ... (its description)│
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 2  THE 8 OPEN                                   state: [open ▾]  ·  newest first  · search    │  C1 Table
│  since          what                                  why                        about     do │
│  10:02 today    accept: all's answer to request/29b…  tried it 3 times; it       request/  An-│
│  (2h 14m)                                             still waits for you        29b6881…  swer│
│  09:40 today    emit for materialization deploy            KeyError: 'region'         deploy    —  │
│  yesterday      deploy-bot's claims check             timeout after 30 s         deploy-   —  │
│  16:12                                                                           bot          │
│  ...  (each row a link to the fault's page; 25 a page)                                        │
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 3 ▸ About ergostat.fault  (folded)                                                            │  row, collapsed
│     What ergostat does with it · Its states and moves (process map) · Its states: how many    │
│     now, how long in each · Its schema · Its definition · Its items over time                 │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

With no state chosen (`/ergostat.fault`), box 2 is titled *Its objects*, unfinished first, then the newest; the
finished are behind the table's existing `finished: hide` toggle.

| Box | Component | Query | Exists? |
|---|---|---|---|
| 1 | Document, `crumbs: address` | `all \| where kind = materialization and name = $materialization \| show name, title, objects, not finished, system, description \| as document` | yes (today's summary, as the head) |
| 2 | Table, `columns`: `id` a link to the item (its `name`), then the rest by type; `sortable`, `search`, `finished: hide`, `page: 25` | `all \| materialization $materialization \| items \| where state = $state \| show id, name, state, its fields, last \| sort -last \| as table` | `its fields` yes (its `show:`); **G1**: inferred when no `show:`; **G2**: link pairs in a list's cells; a time column a time: yes (fixed 2026-12-01) |
| 2, title | panel `says:` | `["The {#rows} {state}", "Its objects"]`, from the same answer | yes (`says`) |
| 3 (folded) | row `About {materialization}`, `collapsed: true`, holding today's panels unchanged: the *What ergostat does with it* document (v4, 2026-12-01), the process map (`as process`), the states' bars, the schema (`materialization-schema`), the definition, the items over time | as today | yes (rows fold: story 5's *More about it*) |

### The item page (`/item/ergostat.fault/accept-all/request/29b6881be3`)

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ ergostat.fault › accept: all's answer to request/29b6881be3       open for 2h 14m    [Edit]   │  1 Document (head)
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 2  why     accept: all tried request/29b6881be3 3 times and it still waits; it is left for    │  Document, fields
│            you in the Inbox                                                                   │  (its representative
│    asked   rds-feed: 1,204 aws.ec2 events no materialization takes                                 │   fields; its name,
│    waits   the reviewer turned the draft away: its key is not unique                          │   what, is the head)
│    about   ergostat.modelling-request/29b6881be3                                              │
│    do      Answer it in the Inbox ▸                                                           │
│    since   10:02 today                                                                        │
├──────────────────────────────────────────────────────────┬────────────────────────────────────┤
│ 3  WHERE IT IS                                           │ 4  ITS OTHER FIELDS                │
│   [ open ] ┄┄┄┄┄┄┄┄▶ [ cleared ]                         │   part   accept-all/request/29b…   │
│   (its path in ink, ringed where it is; the move         │   entry  ergostat.inbox/request/…  │
│    it is known to make faint when none is in the window) │   (ergostat's bookkeeping, folded) │
├──────────────────────────────────────────────────────────┴────────────────────────────────────┤
│ 5  ITS TIMELINE   (story 5's, unchanged)                                                      │  C5 Spans
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ 6  ITS WORK LOG   (story 4's, unchanged)                                                      │  C7 Log
├───────────────────────────────────────────────────────────────────────────────────────────────┤
│ ▸ More about it   (story 5's, unchanged)                                                      │  row, folded
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Box | Component | Query | Exists? |
|---|---|---|---|
| 1 | Document, `crumbs: address` | today's head (`item $item \| items \| show id, materialization, name, state, entered, ...`) | yes; the fault's name is its `what`: **G3** |
| 2 | Document, `format: fields`, `quiet` | `all \| item $item \| items \| show its fields \| as document` (the name's field left out: the head says it) | `its fields` yes; **G1** inferred; **G4** the fault's `do` |
| 3 | Process map | `all \| item $item \| as process` | yes (its known move faint: fixed 2026-12-01) |
| 4 | Document, `format: fields` | `all \| item $item \| items \| fields \| as document`, its representative fields left out | **G5**: `fields` without those `its fields` named |
| 5, 6, ▸ | as stories 4 and 5 | as today | yes |

Today's *Part of a stuck goal* (story 5) stays between 1 and 2, quiet as now: a stuck goal is also why one was sent.

### The other urgent counts

- **The Health panel's *faults* tile** (`current`'s overview) links to the Goals page today (`href: goals`); it
  links to the fault list filtered to open, as the header's count does: configuration, if the tile's `href` takes a
  path (**check**).
- **A goal stuck** already lands on the goal's page with *Stuck at* first (story 3); **the Inbox count** on the Inbox,
  each entry its decision (story 3). Neither changes.
- **Any other link to a list filtered to a state** (a table's `link`, a stat tile's `href`, `$state` set by a click)
  gets box 2 above the fold, since box 2 is the list page's first panel after its head.

### The gaps

- **G1, representative fields inferred.** A materialization with no `show:` has its representative fields inferred, so
  `its fields` is never empty: the fields at least 80% of its objects hold, whose values vary (distinct in at least
  half of them), and that read as words (text, not an id, a hash or a path; at most 120 characters typical) or are a
  time or a link to another object; at most four, in their declared or first-seen order. Read from the index's
  per-field statistics (the `materialization-schema` preset's distinct, nulls and commonest), never the record. Said as
  inferred (invariant 11): the answer marks the columns `inferred`, and the panel's note says "inferred: the fields
  its objects differ in; declare `show:` to choose". The owner's choice: `show:` is the declaration (it already says
  "fields worth a column"), or a new `summary:` beside `name:` (see the questions).
- **G2, link pairs in a list's cells.** `items | show ...` answers a field naming another object as text; it answers a
  link pair, as `item I | items | fields` already does (`rows._linked`), so the table draws it as a link with no
  per-column `to:`.
- **G3, ergostat's own materializations say their representative fields.** Each built-in materialization gets a `name:` (a
  fault: its `what`; an Inbox entry: its summary; a run: its block and when) and a `show:` in the order that says why
  it matters; an audit of the twenty-odd built-ins, each a line of Python in its `*_kind()`.
- **G4, a fault says what to do.** A fault's `do`: a link pair with words, set by the part that failed: accept: all's
  "Answer it in the Inbox" to its entry; a block's step "Its runs" to the block's page; an emit's "Its materialization" to
  the materialization's page; none when nothing can be done but wait (it clears itself).
- **G5, an item's other fields.** `item I | items | fields` with a `not its fields` (or `| where not shown`) choice,
  so box 4 does not repeat box 2.

### Questions for the owner

1. **The declaration:** are a materialization's representative fields its `show:` (one list, the list's columns and the
   item's first lines), or a new `summary:` (one line of words over its fields, `what + ": " + why`) beside `name:`?
   Recommended: `show:`, no new key; `summary:` only if one line is wanted in the list instead of columns.
2. **Box 2's order:** newest first, or, for a materialization with an attention field or a stuck goal on it, the most
   urgent first (the oldest still open; the item a stuck goal counts)? Recommended: unfinished first, then the oldest
   still open first for a list filtered to an unfinished state ("since 3 days" before "since 10 min"), newest first
   otherwise.
3. **The folded About row:** folded by default on every list, or only when a state is chosen (a plain `/MATERIALIZATION`
   visit is often to learn what it is)? Recommended: folded only when the address chooses a state.

## What was built (2026-12-01, with story 7)

- **G1**: a materialization's representative fields are its `show:`; with none, inferred from its newest 200 items' fields
  (held by 80%, varying in half, read as words, a time or a link; at most four; never its name's field, its key or an
  id), said as inferred in the answer's notes and on its columns (modelquery/node.py `representative`).
- **G2**: `items | show its fields` answers a field naming another object as a link pair (an id its materializations'
  patterns tell, or one the item index holds), as an item's own fields do.
- **G3**: ergostat's own materializations named by their words: a fault by its `what`, a finding and a claim by `says`, a
  message by `text`, a discovery and a model change by `title`, an Inbox entry by `summary`.
- **G4**: a fault's `do`, a link pair set by the part that failed: accept: all's answer, "Answer it in the Inbox" to
  its entry; a block's step, its page; an emit for one materialization, that materialization's page; none when it clears itself.
- **G5**: `item I | items | fields | show its other fields` (and `show its fields`).
- The list page in every design: its head, then *Its objects* (their name, state, representative fields, since, last),
  then the rest under *About this kind of item*, folded while the address chooses a state (`collapsed: $state`, a
  row's new form: folded while that variable is chosen). Filtered to an unfinished state, the oldest still open first.
- The Health panel's *faults* tile links the faults list filtered to open (`href: /ergostat.fault?var-state=open`: a
  tile's href takes a path), as the header's count does.

Screenshots at 1280 wide: `story6-list-open-light.png`, `story6-list-open-dark.png`, `story6-list-light.png`,
`story6-faults-light.png`.

