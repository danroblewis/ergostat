# Proposal: the datasheet, how one thing is drawn (a shape, its rendering, and graphs of datasheets)

> **Status: adopted with changes and built (2026-12-16), by the coordinator on the owner's instruction; overturnable by
> the owner.** The decisions below override the text after them where they differ; the rest is kept as proposed
> (revision 1, renamed from "record" to "datasheet"). The review is [record-shape-review.md](record-shape-review.md).
> As first proposed: it adds one data shape (S14,
> *datasheet*) and one component (C19, *Datasheet*) to the Design Bible by its 4.4, gives C6 (graph) one option that draws
> each node as a datasheet, and adds words after `as` to the model query. It folds in the owner's review of the ERD.
> Every value in the mockups was read on 2026-12-16 from the live research instances (code-split :8982, arxiv-research
> :8981). Step 3 of 4.4 (a reviewer who did not write it) is still to do: section 12 is left for them.

## Decisions (2026-12-16, by the coordinator on the owner's instruction; overturnable by the owner)

1. **The name is `datasheet`**, not "record": the record already means the event record (NOTES.md, invariant 10).
2. **No new shape.** S14 is not added. A datasheet draws S2 rows with per-column facts (type, unit, description,
   typical size, values, section, declared or inferred), as `lib/fieldShape.ts` reads them: in the Bible the
   *datasheet profile* of S2, beside the *stat* and *spans* profiles. The answer carries `profile: datasheet`, `heads`
   (each thing's kind word, name, link, facts, and `off` only when a goal is off), `of` (fields, readings, goal, or a
   kind) and `total`.
3. **C19 Datasheet, split out of C8.** It takes C8's `format: fields`, `layout: row`, `arrange: shape` and the page head
   (`crumbs: address`, `heading: N`, `kind`, `name`, `trail`, `columns`, `under`); C8 is left as text in a format
   (markdown, yaml, json, code, log-tail). The old `kind: document` with `draw: {format: fields}` is read as a
   datasheet (with `arrange: list` when it said no arrange, layout, crumbs or heading). Its layout, in order: a head; a
   lede in the thing's own words; a red "off" line only when a goal is off; a grid of short values; maps with shared
   keys as one aligned table (a list of maps with the same keys, a goal's loop, one table too); long lists inline with
   "and N more"; sections (a section of one field labelled by the section alone); bookkeeping folded. Every cut value
   shows whole on hover and links to its source where it has one. Readings of one field (mean uses, p90 uses, max
   uses) are one table of their statistics under that field's description; a grouped reading (count by rating) is a
   map drawn as an aligned table. Its options (`spec/dashboards.py` `DRAW["datasheet"]`): `arrange` (shape, list),
   `layout` (row), `crumbs` (address), `kind`, `name`, `trail`, `heading`, `columns`, `under`, `rows`, `fields` (N),
   `first` (N, per item), `head` (false: no head line), `empty`. A click (`on: click: {set: VAR, from: field}`) is
   allowed on it (a schema's field).
4. **The syntax** (`modelquery/parse.py`): `as datasheet`, `as datasheet of fields`, `as datasheet of readings`, and
   the component's declared options as words after the shape, `as KIND WORD VALUE ...`: `as graph nodes as schema`
   (also `nodes as datasheet`), `as datasheet fields 8`, `as datasheet per item fields 8`. `of`, `per` and `fields`
   follow only `as datasheet`, `nodes` only `as graph`, otherwise an error. What changes the data is a step before
   `as` (`| first 5 | as datasheet per item`). (The owner, 2026-12-16: one way to choose a rendering in a query; the
   bracket first built here, `as graph (nodes as schema)`, `as datasheet (first 5)`, is an error naming the words.) The grain is explicit:
   `as datasheet` on a slice draws one datasheet, for the slice's focus (an item, a goal, a materialization, a part;
   more than one row is an error suggesting `per item`); `as datasheet per item` draws one per item, stacked (at most
   20, then "and N more"), with no links between them. The query's words and the panel's `draw:` setting the same
   option is a `check` error ("say it once, in the query or in draw:").
5. **`as schema`** answers the same rows as before (plus the columns `type word`, `held`, `fill`, `inferred`), drawn by
   C19 by default as a datasheet of the materialization's fields: each field its name and type's word on one line
   ("inferred" after it when not declared), then its description, then its values (the commonest, a range, or "each
   once"), then its fill ("192 of 794") only when not full. The key goes in the head ("12 items · key question"). C1
   still draws it when a panel names `kind: table` (the owner: "this is not a table").
6. **The ERD.** C6 gets `node.datasheet: {of: fields, fields: N}`: each box its kind's datasheet, its name and facts,
   two lines of description, up to 6 fields (name, type word, what its items hold); "▸ N more fields" opens the box in
   place over the graph as a fold that does not grow the solved panel (chosen over reporting the opened size to the
   solver; capped, with its own scroll). Relation fields leave the box and become its edges. `as graph nodes as
   schema` on materializations is the ERD; it is also the default drawing of `associations | as graph`. Edges carry
   the fan-out: "4 → 12" (parents linked → children; "8 of 12 → 793" when not every parent links) and "3 each (2–4)"
   (the median a parent and its range; "1 : 1 each" for one-to-one). C6 also gets `edge.orders: FIELD` (empty: the
   edge does not decide the layers and is drawn where its ends fall: a one-to-one). Layers come from the relations'
   declared `precedence:` (and the N:1 or 1:N direction: the kind a relation names comes first); the writers' first
   events are only a tie-break, given as input order. No pinned positions. (This answers open question 6.)
7. **`items | as table` with no `show`**: the default columns are all the items' own fields (declared and held, then
   held but undeclared, by name; at most 40), with id, state, first, last.
8. **Not in scope (not built):** the loop drawn as a graph of datasheets (mockup c); several datasheets side by side
   (mockup f, `side`, `better:`); readings as bars; `against` a time; `fold` and `link` options; C7's `open: datasheet`.

The owner, 2026-12-16: *"it's not tabular data, but it is some sort of list of things. in a table, each row is meant
to be basically similar ... a schema doesn't fit in a table because some fields are 'one number' and some fields are
'all of the text'. The types are very very different ... it's a set of attributes that can get rendered the way that
sets of common attributes are rendered ... the way we would view a schema for a materialization is actually probably
similar to how we would view a single item of that type."* And: *"We won't use tables, this is not a table."* On the
uses: *"a goal makes sense!"*, *"a feedback loop makes sense!"*. On the ERD: *"I kind of wanted to see how it would fan
out"*.

## 1. The idea in four lines

- **A datasheet is how ONE thing is drawn**: a set of attributes of very different types (one number, a list, a map, all
  of the text), each laid out by its type and size, not in a grid of equal cells.
- **A graph is how MANY linked things are arranged.** So a graph's nodes may be drawn as datasheets: an ERD is
  `materializations | as graph nodes as schema`, each box the kind's fields.
- **`as datasheet` alone** draws one thing, or several things without links, one under the other (or side by side).
- **`as schema` stays** as the name of a materialization's datasheet of fields. Which attributes a datasheet shows (`of
  fields`, `of readings`) is a rendering option, not a step: no slice transform is needed (slice-invariant-audit.md).

## 2. The shape: S14, datasheet

```jsonc
{ "shape": "datasheet",
  "datasheets": [                                    // one, or several (a list without links)
    { "id": "dropout-llm", "kind": "question", "name": "dropout-llm", "link": "/item/question/dropout-llm",
      "of": "fields",                             // fields (what it holds) | readings (what is measured of it)
      "facts": ["contested", "asked 15 Dec 03:49", "last changed 16 Dec 04:23"],    // the head's line
      "attributes": [
        { "name": "asks", "type": "text", "value": "Does dropout help when pretraining large language models?",
          "unit": null, "description": null, "section": null,
          "declared": false,                       // invariant 11: declared or inferred
          "key": false, "about": null,             // about: process (the loop's bookkeeping) is folded
          "length": 58, "words": 9, "items": null, // typical across its kind: the layout's facts (lib/fieldShape.ts)
          "better": null },                        // lower | higher, when the model says (side by side marks the best)
        { "name": "says", "type": "map", "value": {"helps": "…", "hurts": "…"}, ... } ],
      "folded": [ {"name": "lease", "why": "bookkeeping"} ] } ],
  "total": 1, "said": ["one question, all 23 of its fields (5 folded)"] }
```

**A schema is a datasheet of fields** of a materialization (`of: fields` on a kind). Each attribute's value is then the
*profile* of what the kind's objects hold, S9's columns moved into the attribute: `values` (declared), `filled` and
`of` (objects that hold it, of how many), `distinct`, `spread` (an S4 cell), `commonest`. So **S9 becomes S14's
schema profile**, as the table profiles are S2's: same data, one shape fewer to know. Its table form stays for C1.

**Readings are a datasheet of readings**: an aggregation's answer (`count, mean uses`) is one datasheet, each measure an
attribute with the field it measures, its statistic, its unit and that field's description, never a one-row table.

## 3. Why not configure what exists (4.4, step 1)

| tried | what it lacks |
|---|---|
| C8 `format: fields` with `arrange: shape` (the item page) | it is the right layout, and C19 starts from its code. But S11 is *one JSON value*: no type, unit, description, fill or `better` per attribute, no list of several, and it cannot sit in a graph's box. Growing S11 to carry them is S14 under another name |
| C1 over `as schema` (today's "Its schema") | a row per field forces every field into the same columns: the owner's "this is not a table". Too wide (key, declared and long commonest values each a column) |
| C6 `node.lines` (today's ERD) | lines are templates of words; a box cannot list a kind's fields with types, ranges and fill, fold them, or show a cut value whole |
| S9 | a materialization's fields only; an item, a goal, a loop, readings are not schemas |
| S2 profile *stat* | a row a value, all numbers: no prose, no maps, no lists |

## 4. The component: C19, Datasheet — takes S14

One datasheet, drawn top to bottom like a textbook's definition of a thing:

1. **Head**: its kind's word small and grey, then its name; its facts on the same line (state, counts, times).
2. **Lede**: its own words (a text typically 60 characters or 6 words: `asks`, `description`, `words`), larger.
3. **Health line**, only for a part with a goal: *off* in red with the word, and where its loop is stuck. Nothing for fine.
4. **Grid of short values**: label above value, four across at most, units small after the value.
5. **Maps as aligned tables**: maps with the same keys are one table, a row a key, a column a map; a short field
   naming a key marks its row in words (*leader*, *runner-up*). A list of maps with the same keys is a table too
   (a loop's parts in order). A map of maps is a matrix (the ACH ratings).
6. **Long lists inline**: items flowing on one line, the first 16, then "and N more" (a link, the accent).
7. **Sections**: the materialization's `sections:` each under a small grey label and a hairline.
8. **Code and definitions** in mono (a search clause; the definition as written).
9. **Folded**: the key, bookkeeping (`about: process`), empty fields and fields equal to a relation: "N more fields".

Every cut value ends in "…": hovering shows it whole (a title), and it links to its source (the item's field, the
event that set it). No frame, card, shadow, stripe, chip or badge; hairlines only between sections and table rows.

**Several datasheets** (a slice of several things, no links): stacked, each compact (head, lede, grid; its sections
folded), the first 20 and "and N more". **Side by side** (`(side by side)`): a column a datasheet and a row an attribute;
attributes equal in all leave the rows and are said once under them; where the model says which way is better
(`better:`, a proposed field fact), the best is set in bold. **Against** (`against 1d ago | as datasheet`): each attribute
now and then, the changed ones marked in the margin as C8's `diff` marks a line.

**Options** (`draw:`):

| option | what it does | default |
|---|---|---|
| `of` | `fields` or `readings` (set by the query's `of`; a panel may override) | by the thing: an item fields, a part readings |
| `arrange` | `shape` (the layout above) or `list` (one attribute a line: name, type, value; the compact form a box uses) | `shape`; `list` in a box |
| `fields` | how many attributes before "N more fields" | all (a page), 6 (a box) |
| `side` | `stack` or `side by side` for several datasheets | `stack` |
| `first` | datasheets drawn before "and N more" | 20 |
| `fold` | attribute names to fold besides the bookkeeping | none |
| `link` | where a cut value links: `source` (the event that set it) or `item` | `source` |

Its size is told to the page solver as drawn, as C8's `format: shape` is (lib/layout/facts.ts).

### C6 gains one option: `node.datasheet`

`draw: {node: {datasheet: {of: fields, fields: 6}}}`, written in the query as `nodes as schema` or `nodes as datasheet`:
each node's box is C19 in `arrange: list`, square-cornered, ink-lined, a header rule under its name; "▸ N more fields"
opens the box in place (the graph lays out again). It replaces `node.lines` for an ERD; `node.lines` stays for a
plain box of words. A node of a block keeps `node.rung` (its rung's word before its name). Fields that are relations
leave the box and become its edges.

**Edges of an ERD carry the fan-out** (new edge fields, from `associations`): parents linked of all parents, children,
and per parent the median and range: `4 → 12 · 3 each (2–4)`. Drawn with `edge.text`; the multiplicities stay at the
ends (`edge.ends`).

## 5. The syntax

Steps narrow a system or add readings; only `as` decides the shape (slice-invariant-audit.md). So everything below
is words after `as`:

```
render   = "as" ( SHAPE [ "of" ATTRS ] [ "per" GRAIN ] [ "(" option { "," option } ")" ]
                | KIND | "(" rendering { SEP rendering } ")" ) ;
ATTRS    = "fields" | "readings" ;
option   = "nodes" "as" ( "datasheet" [ "of" ATTRS ] | "schema" )
         | "side" "by" "side" ;              (* the audit's grain and aggregation options would join here *)
```

| query | means |
|---|---|
| `all \| item dropout-llm \| as datasheet` | one item, every field it holds |
| `all \| goal none-contested \| as datasheet` | one goal: its readings, its loop, its crossings, as written |
| `all \| materialization question \| as schema` | the kind's fields, each profiled: same as `as datasheet of fields` |
| `all \| materialization question \| as datasheet` | the kind's readings: objects, states, writers, readers |
| `all \| goals \| as datasheet` | several goals, stacked, no links |
| `all \| materialization hypothesis \| where answers = question/spec \| as datasheet (side by side)` | three hypotheses, a column each |
| `all \| materializations \| as graph nodes as schema` | the ERD, each box a schema |
| `all \| goal none-contested \| as graph nodes as datasheet` | the loop, each block its datasheet |
| `all \| materialization cell \| count, mean uses \| as datasheet` | the readings as one datasheet |

Two of these lean on the audit's slice, not only on these words: `where answers = question/spec` on a slice narrows
the *restriction* to items (today it is refused: "answers is not a property of a part"; it runs as `... | items |
where answers = question/spec`), and the ERD's edges are its relations (today `... | associations | as graph`). With
today's steps the same renderings are `... | items | where answers = question/spec | as datasheet (side by side)` and
`all | materializations | drop internal | associations | as graph nodes as schema`.

**Checked against today's parser** (`ergostat/modelquery/parse.py`, run 2026-12-16):

| text | today |
|---|---|
| `... \| as schema` | parses (shape `schema`) |
| `... \| as datasheet` | refused at `datasheet`: "a data shape goes here (series, table, ...)" |
| `... \| as graph (nodes as datasheet)` | refused at `(`: "a \| goes before the next step" |
| `... \| as graph, nodes as datasheet` (the owner's first phrasing) | refused at `,` |

**Parser changes** (small, in the `as` branch of `step`, about 30 lines):

1. `datasheet` joins `SHAPES`.
2. After a shape, an optional `of fields` / `of readings`. No clash with `as of TIME`: that `of` comes straight after
   `as`, this one after a shape.
3. After that, an optional bracket of options. No clash with the fork `as (…)`: the fork's bracket comes straight after
   `as`; one token tells them apart. Inside, `nodes as` is not a step (`as comes last` is not checked there).
4. Errors keep their place: `as graph (nodes as table)` is "a node is drawn as datasheet or schema".
5. `rendering` (a fork's member) takes the same tail, so `as (datasheet ⏎ graph (nodes as schema))` works.

The comma form the owner first wrote (`as graph, nodes as datasheet`) reads well but a comma already joins nouns and
columns; the bracket is unambiguous and is the audit's form for rendering options (`as table (count by state)`).
(Superseded 2026-12-16 by the owner: the options are words after the shape, `as graph nodes as datasheet`; the
bracket is an error naming them.)

## 6. What changes in the engine

| where | change |
|---|---|
| `modelquery/answer.py` | `as datasheet`: S14 from what each kind already answers: an item's own fields (`rows.py` own_fields, the facts `length`, `words`, `items`, `section`, `about` it already gives); a part's readings (the parts table's columns) and its definition; a materialization `of fields` from `as_schema` rows; one aggregation row as readings, each with its field's unit and description. Bounded: 200 attributes, 20 datasheets, a list's first 16 items, a map's first 20 keys, each said when cut |
| `answer.py` `as graph` | `(nodes as …)`: each node gains a `datasheet` (S14, 6 attributes and its folded count), asked once per node kind, never per item |
| `associations` | edges gain the fan-out: per parent `count by FIELD` over `item_fields` (one grouped query per relation, bounded by objects held, not by the record) |
| layout facts | each node of a kind gains `produced` (its writers' first event, which `writers` already computes): the layered layout prefers earlier left. A fact and a weighted preference, never a pinned column (invariant 14) |
| `items \| as table` | its default columns are the items' own fields (as `fields` lists them) after id and state, so `show` is needed only to choose |
| C6 cut words | a box's cut value carries its whole text (a title) and its source's address (`link`) |
| `spec/dashboards.py` `DRAW` | C19's options declared; C6's `node.datasheet`; the editor's form follows |
| `lib/fieldShape.ts` | becomes C19's layout (it already is, for one item); C8's `format: fields` points to C19 |

## 7. Every use, with its query

| use | query | mockup |
|---|---|---|
| an item | `all \| item dropout-llm \| as datasheet` | (d) |
| a materialization's schema | `all \| materialization question \| as schema` | (a)'s boxes |
| a goal | `all \| goal none-contested \| as datasheet` | (b) |
| a feedback loop | `all \| goal none-contested \| as graph nodes as datasheet`; as one datasheet: `all \| loop none-contested \| as datasheet` (r, y, e, u now, its parts in order) | (c) |
| a block's or program's interface | `all \| block read-module \| as datasheet`: rung *program*; reads `lead` (its items in state wanted); writes `lead` (done, how, stale) and `module` (calls, imports, lines, read hash, stale, uses); event `module.read`; 77 runs | text below |
| a run | `all \| materialization ergostat.run \| item RUN \| as datasheet`: block, outcome, took, cpu, saw, moved, the log's last lines | |
| an event's data | C7's `open: datasheet`: an event row opens its `data` as a datasheet beside the log (C7 already opens a session's row in place) | |
| a system's summary | `$system \| as datasheet`: goals met and off, kinds and objects, blocks by rung, events in the window | |
| a query's readings | `all \| materialization cell \| count, mean uses, p50 uses, p90 uses, max uses, mean crossing \| as datasheet` | (e) |
| several, no links | `all \| goals \| as datasheet` | |
| side by side | `all \| materialization hypothesis \| where answers = question/spec \| as datasheet (side by side)` | (f) |
| a diff in time | `all \| item question/spec \| against 1d ago \| as datasheet` | |
| the ERD | `all \| materializations \| drop internal \| as graph nodes as schema`; with today's steps, `... \| associations \| as graph nodes as schema` | (a) |

Every query above parses today up to its `as` (checked: `loop none-contested`, `$system`, `against 1d ago`), except the
item-less `where answers = …` noted in section 5.

Two uses or more by 4.4: there are thirteen.

## 8. Mockups

Text first, then each rendered from the live instances at 1280 wide, light and dark (HTML and PNG in
`/private/tmp/claude-501/s/228137683527/scratchpad/record/`, not tracked: a scratch folder; the generators are
`erd.py`, `records.py`, `loop.py` there).

### (a) The code-split ERD: datasheets in the boxes, fan-out on the edges, kinds by production

```
all | materializations | drop internal | as graph nodes as schema

┌ question     4 items · key question ┐ answers ◂         ┌ hypothesis          12 items ┐ rates ◂          ┌ cell           793 items ┐
│ one of the owner's questions about… │1  4 → 12     1..* │ one candidate split of a …   │1 8 of 12 → 793 0..*│ one module read, rated … │
├─────────────────────────────────────┤───3 each (2–4)────├──────────────────────────────┤──52 each (17–192)─├──────────────────────────┤
│ question   key     question/query,… │ led by, runner-up │ state  3 states leading 4 ·… │                  │ crossing number 0 – 311  │
│ state      6 states answered 3 · c… │───1 : 1 each──────│ says   words "do not split…  │                  │ rating 6 values CC 608 … │
│ words      words   "Is ergostat/we… │                   │ apart  list  ergostat.act…   │                  │ side     int    0 – 1    │
│ ▸ 29 more fields                    │                   │ ▸ 9 more fields              │                  │ ▸ 3 more fields          │
└─────────────────────────────────────┘                   └──────────────────────────────┘                  └──────────────────────────┘
   ┆ same id: question, 1 : 1, to be declared        bears on ◂  4 → 793 · 100 each (17–576)       reads ◂ 192 of 794 → 793 · 5 each
┌ review ┐                                         ┌ module   794 items · key module ┐ wants ◂ 794 → 969 ┌ lead           969 items ┐
│ …      │                                         │ calls int 0 – 677  192 of 794   │──1 each (1–2)─────│ state 4 states later 3 … │
└────────┘                                         └─────────────────────────────────┘                   └──────────────────────────┘
                                  is a read for ◂  4 → 969 · 77 each (25–790)
```

![ERD, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/a-erd-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/a-erd-dark.png)

### (b) A goal as a datasheet

```
all | goal none-contested | as datasheet

goal  none-contested     of the owner · counts question in state contested · since 15 Dec 03:15
A contested question goes to the owner.
off since 03:20:52, stuck at its valve: the owner has never run (it runs while none-contested misses its setpoint).
holds                    now          off by       a week ago
questions-contested ≤ 0  1 question   1 question   2 questions
toward                   at this speed  finished   crossings
closer by 1 of 2         met in 15 h    0 in 7 d   20 in 7 d
Its loop, in order ──────────────────────────────────────────
   role        part                       rung      last did      at
1  sensor      questions-contested.main   ergostat  read 1        04:25:33
2  controller  keep-none-contested        rule      decided act   03:20:52
3  valve       owner                      person    never ran                it stops here
Crossings, newest first ─────────────────────────────────────
missed 03:20:52, met 03:20:33, missed 01:54:12, met 01:54:09, … and 12 more
As written ──────────────────────────────────────────────────
stock: questions-contested · hold: "<= 0" · description: a contested question goes to the owner
3 more fields: id, system, in model
```

![goal, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/b-goal-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/b-goal-dark.png)

### (c) A feedback loop as a graph of datasheets

```
all | goal none-contested | as graph nodes as datasheet

r ≤ 0 →(Σ)─e→┌ rule keep-none-contested  relay ┐─u→┌ person owner      f(·) ┐- open: no flow -→┌ stock questions-contested  1/s ┐──y──┬→
       −↑    │ threshold on while … > 0         │wakes│ reads none-contested, … │                   │ now 1 question                 │    │
        │    │ last decided act, 03:20:52       │   │ last  never ran         │                   │ in, out + contesting, − …      │    │
        │    └──────────────────────────────────┘   └─────────────────────────┘                   └────────────────↑───────────────┘    │
        │                                                                     + contesting, − contested-reopening │                     │
        │                                                                                 ┌ program rank       f(·) ┐                     │
        │                                                                                 │ drives contesting, …    │                     │
        │                         ┌ sensor questions-contested.main ┐                     └─────────────────────────┘                     │
        └──── y measured ─────────│ reads question in state contested, every 30 s; T / loop 30 s / 10 min = 0.05 │←────────────────────┘
                                  └─────────────────────────────────┘
```

![loop, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/c-loop-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/c-loop-dark.png)

### (d) The arxiv question dropout-llm as a datasheet

```
all | item dropout-llm | as datasheet

question  dropout-llm     contested · asked 15 Dec 03:49 · last changed 16 Dec 04:23
Does dropout help when pretraining large language models?
leader         runner-up    margin          gap
repeated-data  helps        2 of 3 needed   1
relevant papers 6 · diagnostic 6 · leader tested 6 · covered yes
Hypotheses ──────────────────────────────────────────────────────────────────────
hypothesis               says                                                      inconsistency  tested
repeated-data  leader     dropout helps only when data is repeated over several …              0       6
helps          runner-up  dropout helps LLM pretraining in general                             2       6
hurts                     dropout hurts single-epoch LLM pretraining; it should be off         2       4
finetune-only             dropout matters only at fine-tuning, not in pretraining              7       6
Evidence: each paper rated against each hypothesis (ACH) ────────────────────────
paper       title                                              repeated-data  helps  hurts  finetune-only
2505.24788  Drop Dropout on Single-Epoch Language Model …                  C     II     CC              I  because
… 5 more papers
Search ──────────────────────────────────────────────────────────────────────────
abs:dropout AND (abs:"language model" OR abs:"language models" OR abs:pretraining)
screened for pretraining, pre-training, single epoch, overfit, large, repeated, epochs, regulariz
leads 8 seen, 0 open · papers 50 seen, 50 closed, 0 open · depth 2 pages · arXiv answering
5 more fields: question (the key), hypotheses, setpoint, and the ACH's own leader and order, the same as above
```

![item, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/d-item-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/d-item-dark.png)

### (e) A query's readings as a datasheet

```
all | materialization cell | count, mean uses, p50 uses, p90 uses, max uses, mean crossing | as datasheet

readings of  cell     793 items · one module read, rated against one split
count 793 cells     mean crossing 3.24 uses
uses: its uses within the scope ─────────
mean 37.2   median 13   p90 86.4   max 603

all | materialization cell | count by rating | as datasheet
rating  count             share
CC        608  ██████████   77%
NA        111  ██           14%
C          30  ▌             4%   …
```

![readings, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/e-readings-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/e-readings-dark.png)

### (f) Hypothesis against hypothesis, side by side

```
all | materialization hypothesis | where answers = question/spec | as datasheet (side by side)

                   hypothesis spec/mincut          hypothesis spec/none          hypothesis spec/prefix
state              leading, rank 1                 trailing, rank 2              trailing, rank 3
says               the least-crossing split of …   do not split: no split …      the 8 modules named item* apart …
score              0.193 (bold)                    0.2                           0.6106
crossing           148 uses                        0 uses                        217 uses
inconsistency      3                               0 (bold)                      6
apart              23 of 78 modules                0 of 78 modules               8 of 78 modules
                   about, asof, codec, … and 15 more   none                      item_sets, item_systems, …
inferred           yes, from the uses read         no, from names                no, from names
The same in all three: answers question/spec, tested yes, moved 0.
```

![side by side, light](/private/tmp/claude-501/s/228137683527/scratchpad/record/f-side-light.png) ·
[dark](/private/tmp/claude-501/s/228137683527/scratchpad/record/f-side-dark.png)

## 9. The owner's ERD review, folded in

| the owner's point | what this proposal does |
|---|---|
| Order the kinds by where the process starts | each kind's node gets `produced`, its writers' first event (code-split: question and review 04:15:41, hypothesis 04:15:41, module 04:15:42, lead 04:15:44, cell 04:15:46); the layered layout weighs earlier-left as a preference. A fact given to the solver, not a pinned column |
| An ERD with fields in the boxes, collapsible and well spaced | `nodes as schema`: 6 fields a box, "▸ N more fields" opens it in place; relation fields leave the box as edges; boxes in columns with the edge words between them |
| Fan-out on the edges | each relation's edge: `parents linked → children · median each (min–max)`. code-split: question → hypothesis 4 → 12, 3 each (2–4); hypothesis → cell 8 of 12 → 793, 52 each (17–192); question → cell 4 → 793, 100 each (17–576). So 4 questions → 12 hypotheses → 793 cells, as the owner asked to see |
| Make `as schema` less wide: drop key and declared, shorten long values | as a datasheet it is not a table at all. In C1's table form: the key moves to the head's line ("key question"); `declared` stops being a column and an inferred field says *inferred* after its type (invariant 11 kept, the column gone); `commonest` cut at 40 characters with the whole on hover |
| `review` stands alone: shares the question's id, no relation declared | a model fix, not an engine one. In `examples/code-split/ergostat.yaml`, `review:` gains `relations: {question: {materialization: question, inverse: review, cardinality: "1:1", precedence: false, role: is due for}}`. Drawn dashed in (a) until it is declared |
| `items \| as table` should show all fields without `show` | its default columns become the items' own fields (section 6). Today `all \| item dropout-llm \| items \| as table` answers id, state, first, last only |
| The "…" in graph boxes must be inspectable | a cut value carries its whole text (hover title) and a link to its source (the item's field, the event that set it) |

## 10. What it replaces, and the cost

| | becomes |
|---|---|
| S9 materialization schema | S14's schema profile (`of fields` on a kind); its table form stays for C1 |
| S11 `format: fields` (and `layout: row`, `arrange: shape`) | drawn by C19; C8 keeps markdown, yaml, json, code, log-tail and `diff` |
| C6 `node.lines` for an ERD | `node.datasheet`; `node.lines` stays for plain boxes |
| the page head (C8 K-PageHead) | unchanged: a datasheet's head uses the same kind word and name |
| "Its schema" (C1 over `as schema`) | C19 over `as schema` on the materialization page |

**Cost.** Code: C19 is mostly moved code (lib/fieldShape.ts and components/general.tsx FieldShape, about 400 lines)
plus the schema profile line, side by side and the stacked list (about 300 lines new); C6's datasheet boxes reuse C19 in
`arrange: list` (about 150 lines, mostly the box's size for ELK); the parser about 30 lines; the engine's `as datasheet`
about 250 lines over what `own_fields`, `as_schema` and the parts table already answer; the fan-out one grouped query
per relation. Tests: the parse cases above; `as datasheet` on each kind of thing in Story 1's world; the fan-out against
`count by FIELD`; a browser smoke test of C19 and of a graph of datasheets; the slice-invariant tests gain `as datasheet` as a
rendering every step's slice must take. The editor: C19's options from `DRAW`.

## 11. Open questions for the owner

1. **The word** (decided: `datasheet`). *Record* already means the event record in NOTES.md ("rebuilt from the record", invariant 10), and
   S10 calls events "records of the record". `as record` beside "the record" will confuse. Keep it, or another word:
   *entry*, *profile*, *sheet*? (`schema` stays either way.)
2. **The bracket.** `as graph (nodes as schema)` (proposed) or the owner's comma, `as graph, nodes as schema`?
   (Decided 2026-12-16: neither; words after the shape, `as graph nodes as schema`.)
3. **Default attributes.** Is `of fields` right for an item and `of readings` for every part (a goal, a block, a
   materialization)? A materialization's readings (objects, states, writers) versus its fields (its schema) is the case
   that needs the word.
4. **A loop's datasheet.** As one datasheet (`loop L | as datasheet`: r, y, e, u and its parts in order) and as a graph of
   datasheets (mockup c): both, or only the graph?
5. **`better:` on a field** (lower or higher is better), so side by side can mark the best: a new fact in the model,
   declared, or left out?
6. **Production order** from the writers' first event, or from the relations' direction (a topological order of who
   reads what)? They agree on code-split; they may not where a kind is written by several writers.
7. **C19 a new component, or C8 grown?** This proposes a new shape and component (S11 cannot carry per-attribute
   facts). The alternative is C8 with a new `format: datasheet` over S14, one component fewer.
8. **Fan-out's statistic:** median and range (proposed), or the mean the owner's "3 each" also fits?

## 12. Review

*For a reviewer who did not write it (4.4, step 3): verdict and changes here.* Done 2026-12-16:
[record-shape-review.md](record-shape-review.md) (adopt with changes; its changes are the Decisions at the top).

## 13. The owner's decision

*Not yet. Adopted with changes by the coordinator on the owner's instruction (2026-12-16; see Decisions at the top),
for the owner's review.*
