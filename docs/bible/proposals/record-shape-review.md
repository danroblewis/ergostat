# Review: the record shape (record-shape.md, revision 1)

> Design Bible 4.4, step 3. Written 2026-12-16 by a reviewer who did not write the proposal. Read against
> DESIGN-BIBLE sections 2 to 4 (S2, S5, S9, S11, C1, C6, C8, C10), model-algebra.md (5.2, 9.8, 13),
> slice-invariant-audit.md, `ergostat/modelquery/parse.py`, `lib/fieldShape.ts`, `components/diagram/layout.ts`, and the
> twelve PNGs and their generators in the scratch folder.

## Verdict: adopt with changes

The rendering earns its place. One thing drawn by its attributes' types, not as a grid, is a real need that C1 cannot
meet, and items, goals, schemas and graph boxes all use it. Four things are wrong as written, and they need fixing
before the owner decides:

- the data is not a new shape;
- `as schema` would mean two shapes;
- the grain is implicit;
- the loop mockup is not the component proposed.

## Findings

**1. must: S14 is S2 with a profile, not a new shape.** The case against configuring (section 3, row 1) says S11 has
"no type, unit, description, fill … per attribute". That is true of S11 on paper, but it is not how the item page works
today. The fields document is fed a one-row table, and `arrange: shape` reads per-column facts (`lib/fieldShape.ts`
`ShapeMeta`: `length`, `words`, `items`, `key`, `about`, `section`; and C8's `note` and `apart`). S2 columns already
carry `type` and `unit`. So the proposal's data has these existing parts:

- a record is a row;
- an attribute is a column with its facts;
- "several records" is several rows;
- side by side is the same rows transposed;
- a graph's node records are rows of S5's nodes table, which already has `fields: [{name, unit, values}]`.

This is the Bible's own precedent: stat, spans and actions were "rejected as shapes, folded into the table". **Change:**

- Replace S14 with a table profile *record* on S2. Its rows are things. Its columns are attributes, each with `type`,
  `unit`, `description`, `declared`, `length`, `words`, `items`, `section`, `about`, `better`. It has optional columns
  `kind`, `name`, `link`, and `facts`.
- Mixed kinds (a stack of goals and blocks, or a loop's nodes) are the union of the columns, and a cell a row lacks is
  empty and folded. This is the one case that pushes towards S14. Say why the union is enough or not.
- Keep S9 as it is (rows for C1). A schema as a record is S9's rows transposed into one row per kind.

**2. must: C19 is acceptable only as a split of C8, net zero.** If C19 is added while C8 keeps `format: fields`,
`layout: row` and `arrange: shape`, two components draw a record. That breaks 4.2 rule 4 (two uses drawn differently for
the same data). **Change:** C19 takes over C8's `fields` format and its `row`, `shape`, `columns`, `apart` and `note`
options. C8 goes back to text in a format (markdown, yaml, json, code, log-tail, diff). Section 10 already leans this
way, so state it as a removal from C8 under 4.4 step 5. Decide whether the page head (K-PageHead, a fields document
with `crumbs`) moves with it. I recommend it moves: the head is a record's head line. A `format: record` on C8 would be
worse, because C8 would stay a grab-bag of "anything that is not a chart".

**3. must: `as schema` would mean two shapes.** Today `as schema` answers S9 rows, and the matrix draws them with C1
(2.15; model-algebra 13.1 "schema → Table"). The designs' "Its schema" panels rely on this. The proposal makes
`as schema` the same as `as record of fields`, and also says "its table form stays for C1" (sections 2 and 10). One
word cannot infer two components. **Change:** pick one of these:

- (a) `as schema` stays the S9 rows drawn by C1. The record form is written `as <record> of fields`. Drop
  `nodes as schema` for `nodes as <record> of fields`.
- (b) `as schema` becomes the record form. Every `as schema` panel is migrated (`check --migrate-queries`) to
  `as table` over the fields.

I recommend (a). It changes nothing that exists.

**4. must: the grain is decided outside `as`.** Rule 4 of the audit says the grain is the rendering's. In the
proposal, "the thing" a record describes depends on what the slice happens to be:

| query | what it draws |
|---|---|
| `materialization question \| as record` | one record, the kind's readings |
| the same with `where answers = …` | one record per item |
| `goals \| as record` | one record per goal |
| `$system \| as record` | one record, the system's summary |

`per GRAIN` is in the grammar (section 5) but no query uses it. **Change:**

- State one default rule: the restriction's items if there is a restriction, else each part the slice focuses on, else
  the slice itself.
- Write the other grains `as record per item`, `per part` or `per system`.
- Say which of the thirteen uses rely on the default.

**5. must: the fork claim (parser change 5) does not hold as described.** In `_Parser.rendering()`, a fork member takes
a shape only when the next token ends the member (`ends`: end, `;`, `)`, or a new line). So `as (record ⏎ graph (nodes
as schema))` reads `graph`, then sees `(`, falls through to `self.step()`, and is refused. `record of fields` fails the
same way. **Change:** in the grammar text, give `rendering` the same tail as `render`: `( SHAPE | KIND ) [ "of" ATTRS ]
[ "(" options ")" ]`. Widen the `ends` lookahead to `of` and `(`, and add the fork cases to the parse tests.

Checked and sound:

- `as of TIME` versus `as record of fields`: in both, `of` is the token after a fixed position.
- The fork `as (` versus the options bracket after a shape: one token tells them apart, as the proposal says.
- `nodes` is not a step word, so `(nodes as …)` does not collide with sub-queries.
- `count … | as …`, `rate per second | as …` and `against 1d ago | as …` still parse. I ran all three through
  today's parser.

**6. must: mockup (c) is C10, not C6.** It shows a Σ junction, r, e, u and y, a forward path, and the measurement drawn
back underneath. C6 draws none of these. **Change:** pick one:

- propose `node.record` on C10 (the Blocks diagram) as well, and say so;
- redraw (c) as what C6 would draw for `goal G | as graph (nodes as record)`.

Also apply invariant 13: in Åström and Murray a block holds its function, not a list of readings. Here the function
sits as a small "f(·)" in the corner, while three or four readings fill the box. If C10 gains records, cap a block's
record at two lines and put the rest in the side panel on select.

**7. must: production order aims the layout (invariant 14).** ELK offers no weighted preference on an arbitrary node
fact. The only levers are input order: `considerModelOrder`, and `cycleBreaking: MODEL_ORDER`, which `layout.ts`
already sets. With MODEL_ORDER cycle breaking, sorting nodes by `produced` decides layers outright. That is a pinned
order in disguise. Mockup (a) is also hand-placed (`erd.py` `POS`, with hand-routed edges), yet its caption says
"Columns follow production".

The signal is weak as well: every first event falls within 5 s (04:15:41 to 04:15:46), so it records daemon start-up
order, not the process.

**Change:**

- Layer by the relations' direction. `precedence:` is already a declared relation fact, and the review fix uses it.
- Give `produced` as a fact, used at most as a tie-break of model order within a layer.
- If it changes layers, write it as a proposed rule in SOLVER-RULES.md, off by default.
- Re-render (a) through the real ELK layout before the owner judges it, and caption it with what was given, not with
  the outcome.

**8. should: two of the thirteen uses are existing components.**

- (f) side by side is a table in the owner's own sense: each row is the same attribute across alike things. It is C1
  transposed. `transpose`, bold for `better`, and folding rows that are the same in all three are C1 options.
- (e)'s `count by rating` is C4 bars (or C1 with a bar column).
- (e)'s one-row readings are C2 stat tiles, or a one-row record.

Count them as configurations of C1, C4 and C2, or argue why the record draws them better. Three more uses (an event's
data, a run, a system summary) have no mockup. The case rests on items, goals, schemas and graph boxes, and that is
enough.

**9. should: (e) depends on converting steps.** `count, mean uses, … | as record` uses the aggregations the audit
removes. In the audit's form it is `as <record> (count, mean uses, …)`. Show that form beside today's, so the proposal
is coherent with "only `as` decides the shape". The same applies to `associations` in the ERD, which section 5 already
admits.

**10. should: the query text and `draw:` set the same options.** The option table says the query's `of` sets `of`,
and "a panel may override". If two places set one option, the panel's YAML stops matching its query. **Change:**

- The bracket's words are the component's declared `DRAW` options, spelled in words.
- `(nodes as X of fields)` is one spelling of `node: {record: {of: fields}}`, not a second vocabulary.
- When both set the same option, `check` refuses it rather than overriding.

**11. should: split out the riders.** Section 6 bundles four changes that are not Bible additions:

- `items | as table` default columns: a C1 default;
- fan-out on `associations` edges: an engine fact;
- the `review` relation: a model fix in an example;
- C7 `open: record`.

Each is reasonable, but they would be decided with the shape by accident. List them as follow-ups.

**12. should: the size facts for the page solver are underspecified.** "Its size as drawn, as C8's `format: shape`" is
not enough. Report:

- the natural and minimum width per `arrange`;
- the number of records and the `first` cap;
- for side by side, the number of columns: cap at about 5, then fall back to stack;
- for a graph of records, the collapsed size.

"▸ N more fields opens the box in place (the graph lays out again)" grows a panel after the page has been solved. That
is a size the solver never saw. Open it in the panel's dialog, as diagrams do, or scroll within the panel's solved
size.

**13. should: edge cases are missing.**

- **Empty values.** Fold an empty field on an item. On a schema, "0 of 794 filled" is the data, so never fold it there.
- **Huge or nested maps.** Keep the first 20 keys (already stated). Draw two levels as tables; deeper levels go to
  mono, with "Show all".
- **A list of maps whose keys differ.** Draw it as a flowing list, not a table.
- **"All of the text".** A long prose value needs C8's `lines` cap with "Show all N lines".
- **Mixed kinds when stacked.** Each record keeps its own grid; there is no shared column alignment across kinds.
- **200 attributes.** Sections are folded beyond the first.

**14. should: invariant 4 is broken in (b).** The loop table gives the sensor's rung as "ergostat", which is not a rung
on the ladder (NOTES.md: person, AI, narrow AI, decision, program, rule). A built-in sensor must show its rung, or be
said as built-in in words. Fix the data or the reading, not the mockup.

**15. should: the dark-mode bars are too faint.** In (e) dark, the share bars use `--area-2` (#464b50) on #171a1d.
The bars for C (30) and I (16) almost disappear. Use `--area-3` or `--ink-2` for bars in dark mode, as C4 does.

**16. could: there is too much red in (c).** One fault is marked three times: "off" in the caption, "open: no flow" on
the wire, and "never ran" in the owner's box. Invariant 13 allows red with the word for off. Keep red at the one place
where the loop is stuck, and set "never ran" in ink. (b) gets this right: one red "off" plus "it stops here".

**17. could: details in (f) and (a).**

- (f): the list row under "apart" has no label.
- (f): numbers are shown at different precisions (0.193, 0.2, 0.6106). Format each attribute by its field, not by its
  value.
- (a): the fan-out text "3 each" does not say it is a median. Write "median 3 (2–4)" in the figure's key, or on hover.

**Invariant 13, overall.** The record pages (b, d, e, f) pass:

- no cards, chips, pills, badges, shadows or stripes;
- hairlines only under section labels and between table rows;
- the accent only on links ("and 12 more", "▸ N more fields");
- bold for the best value is weight, not hue.

The frames around graph boxes in (a) are textbook ERD entity boxes, and acceptable.

## Answers to the open questions (section 11)

1. **The word: `datasheet`.** It is the engineering-textbook name for one part's characteristics of mixed types, and
   it does not occur anywhere in the repository. The alternatives each clash with a word already in use:

   | word | already used for |
   |---|---|
   | *record* | the event record (invariant 10, S10) |
   | *entry* | Inbox entries |
   | *profile* | S2 column profiles, and this proposal's own "schema profile" |
   | *sheet* | K-PageHead "the sheet", the side sheet |
   | *facts* | the solver's facts |

   The second choice is *attributes*. Rename the profile, the component ("Datasheet") and the `as` word together.
2. **The bracket.** A comma already joins nouns, columns and measures, and the bracket is the audit's form. Make its
   words the component's declared options (finding 10).
3. **Defaults.** Fields for an item; readings for every part, a materialization included. A materialization's schema
   is asked for explicitly: `as schema` for the table (finding 3a), `of fields` for the datasheet. Never infer which
   of the two from the slice.
4. **A loop's record.** Neither needs a design of its own. `loop L | as datasheet` falls out of the grain rule
   (finding 4), and the goal's datasheet (b) already holds its loop in order. Draw the graph form as C10 with readings
   on select (finding 6), not as boxes full of readings.
5. **`better:`.** A declared, optional field fact. With none given, nothing is bold. If it is ever inferred, it says
   so (invariant 11).
6. **Production order.** The relations' direction (`precedence:`) decides layers. The writers' first event is a
   tie-break only, and is written as a proposed solver rule if it does more (finding 7).
7. **C19 or C8.** Neither as posed. Use an S2 profile, plus C19 as a split that moves C8's fields formats out
   (findings 1 and 2).
8. **Fan-out statistic.** Use the median and the range. The spreads are skewed (17 to 576), so a mean would mislead.
   Label it as a median (finding 17).
