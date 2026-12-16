# Proposal: every step a slice, the rendering decides the shape (an audit)

> **Status: a proposal for the owner's decision (2026-12-16). Nothing in the language or the engine is changed.** It
> audits today's model query (`ergostat/modelquery/` as the working tree has it on 2026-12-16) against an invariant the
> owner proposed, and adds a draft test file that says where today's steps break it. It builds on
> [model-algebra.md](model-algebra.md) (sections 5.2 and 5.3, the five kinds of step) and
> [docs/QUERYING.md](../QUERYING.md). Every count was measured on Story 1's fixture (`tests/fixtures/story1`, built by
> `tests/model_algebra/worlds.py`) in a scratch `ERGOSTAT_HOME`, or counted over the 299 saved queries in
> `tests/model_algebra/goldens/saved.json`.

## 1. The invariant, as the owner said it

> "All of our queries should be generic. It's a query against the whole entire system, until we filter it down (not
> to a particular type, but a subsystem that has less stuff in it, not converting types), and eventually into a
> rendering format. A lot of things seem to just make tables, and if they make tables that means they are not being
> reduced to a filtered subsystem, it means they are just tables."

> "operators not converting types, only managing filters and operations on a system, letting the final rendering
> specification determine the data shape."

Stated as rules a test can check:

1. **One type until the end.** Every step but `as` maps a slice to a slice.
2. **Narrowing never grows** structure, restriction or time.
3. **Generic input.** Every step takes `all`, many materializations and many items; none refuses a wider slice.
4. **The rendering decides the shape.** The same pipeline renders `as table`, `as graph`, `as log` ... where the data
   allows it. The grain (a row per part, item, event, run) is the rendering's option, not a step's.
5. **Narrowing composes.** A narrowing step can be appended anywhere before the rendering, and never grows the answer.

## 2. How it differs from model-algebra.md's five kinds

Section 5.2 has five kinds: narrowing, widening, converting, shaping and viewing. The invariant keeps two of them and
removes two:

| 5.2's kind | under the invariant |
|---|---|
| narrowing (Slice → Slice) | kept; it is most of the language |
| widening (listed: a group, `with`) | kept as listed for groups; `with` goes (a group does it, 3.3) |
| **converting** (Slice → Rows) | **removed.** Each step becomes a narrowing to a subsystem, a restriction or the data, plus a rendering |
| **shaping** (Rows → Rows) | **removed as a kind.** No rows are passed along to shape. `where` on fields narrows the restriction; `show`, `sort`, `first` become the rendering's options (`first` stays a walking narrowing on parts) |
| viewing (`as`, lenses) | kept, and grown: the rendering's spec says the grain (`as table per item`), columns, aggregation |

Today `Rows(kind)` is a type the pipeline carries: about 30 kinds. Under the invariant it is only something a
rendering makes. 5.2's promise for a converting step ("reads only the data the slice covers") is weaker. Today a
converting step reads only the slice, but then nothing can narrow what it made: the analyser refuses a structure
narrowing (`in`, `goal`), a time step and `unexplained` after any conversion.

What the slice would need, beyond section 3.1 of model-algebra.md:

- **A restriction of any size, across materializations.** Today it is one item (`item X`) or a sub-query's items
  (`item in (Q)`). The second is not honoured coherently. `all | item in (all | materialization task | items | first 2)`
  keeps all 174 parts. Its `items` answers 553 rows and its `events` none, where `item X` narrows the structure and
  answers 1 and 5.
- **A data narrowing by kind of event** (crossings, decisions, refusals, moves, changes), beside `unexplained`.
- **A grain on renderings**: `as table per item`, `as graph per state`, `as series (count by time)`. These are options
  on the Bible's existing components, not new components. Each is still a Bible addition for review (DESIGN-BIBLE 4.4).
- **A mark lens** (`mark item X`) for the steps that show one item against its peers, which lie outside the restriction.
- **New readings or materializations** for seven derived values (V below). Under invariant 14, these are facts added,
  not rules.

## 3. The inventory

The parser accepts 111 step words (`parse.STEPS`, the list in its "a step goes here (...)" error). It also accepts
derived forms: `as of`, `loops through`, a group after a pipe, the qualities of a noun.

| | words | today's kind | verdict |
|---|---|---|---|
| conforming | 43 | narrowing, lens, time, data, tests, and `where`/`show`/`sort`/`first` on a slice, `against` | Slice → Slice |
| rendering | 1 | `as` | the end |
| **violating** | **67** | converting: 58 expand steps, 8 aggregations, `say` | Slice (or Rows) → Rows |

Of the 67, **25 also refuse a wider slice** than one item, one materialization or a group (`all`, `all |
materializations`, `all | materialization task` and a many-item `item in (…)` were asked). Four more take `all` but
refuse many items' rows: `associations` (one item) and `runs`, `readers` and `moved` (at most 50). **63 of the 67 can
be re-expressed** as a narrowing plus a rendering. Seven of those 63 need a new reading or materialization first. The
remaining **4 cannot become narrowings** (section 4).

**The 5 worst offenders**, by use in saved queries and by how far they are from the invariant:

1. **`items`**: in 96 of the 299 saved queries, and behind most of the 176 that make rows before they render. After it,
   nothing narrows. It does not honour a restriction of several items (above). It is a grain (`as table per item`)
   written as a step.
2. **`follow FIELD`**: refuses every slice, reads one materialization, and turns items of A into items of B. It is a
   semi-join narrowing written as a type change.
3. **The one-item family** (13 steps: `neighbours`, `causes`, `caused`, `next`, `blocking`, `relations`, `refused`,
   `compare`, `placed`, `numbers`, `buckets`, `changes`, `through`): each refuses `all` and any two items. Most are an
   item-level `as graph`, `as series` or `as log` of the restriction.
4. **`fields`, `moves`, `kinds`**: refuse `all` and many materializations ("follows one materialization; these parts
   hold 29"). `moves` is a state graph and `fields` a schema: renderings.
5. **`with REL`**: refuses every slice, converts, and is the one listed widening step.

### 3.1 The conforming steps (43)

| steps | signature | refuses wider | note |
|---|---|---|---|
| `connecting`, `path`, `around` | Slice → Slice | no | walking (L1, L2) |
| `goal`, `loop`, `item`, `about`, `materialization`, `budget`, `keep`, `drop`, `block`, `system`, `focus`, `scope` | Slice → Slice | no | fixed narrowings. `item` sets the restriction; `item in (Q)` does not narrow the structure (section 2) |
| `fold`, `open` | Slice → Slice (lens) | no | never changes the parts |
| the 13 plural nouns (`goals` ... `daemons`) | Slice → Slice | no | |
| `in` | Slice → Slice | no | |
| `during`, `since`, `between` (and `as of`) | Slice → Slice (time) | no | |
| `unexplained` | Slice → Slice (data) | no | |
| `shared` | Group → Slice (data) | **a group only** | refuses a lone slice; it is the group's intersection, a narrowing |
| `has`, `lacks` | Slice → Slice | no | the slice whole, or nothing |
| `where` | Slice → Slice; Rows → Rows | no | a narrowing on parts. On rows it shapes, and under the invariant it narrows the restriction |
| `first` | Slice → Slice; Rows → Rows | no | walking on parts. On rows it is a rendering option |
| `show`, `sort` | Slice → Slice; Rows → Rows | no | they never narrow; they are the rendering's options (columns, order) |
| `against` | T → T, then and now | no | keeps the type but forks the time; it cannot render `as graph` |

### 3.2 The violating steps (67)

Signatures are what the step follows → what it makes (`complete.EXPANDS`, `READS`). "Refuses wider" is what Story 1
answered. Re-expression: **N** a narrowing to a subsystem or restriction, then a generic rendering; **D** a narrowing of
the data (kinds of event), then a rendering; **R** a rendering with a grain or an option; **V** a derived value that
first becomes a reading of a part (shown with `show`) or a materialization, then N; **X** cannot be a narrowing
(section 4). A `query` marked so is proposed and does not run today.

| step | signature | refuses wider | re-expression |
|---|---|---|---|
| `states` | Slice of materialization → Rows(states) | no | R: `materialization P \| as series` (its states over the window) |
| `stays` | Rows(items) → Rows(stays) | items' rows only | R: `as spans` of the slice's items (a stay is a span) |
| `fields` | Rows(items) or Slice of materialization → Rows(fields) | one materialization | R: `as schema` (a materialization), `as document` (an item) |
| `items` | Slice of materialization, item → Rows(items) | no | R: `as table per item`: the grain is the rendering's, the restriction the slice's |
| `moves` | Slice of materialization → Rows(moves) | one materialization | R: `materialization P \| as graph per state` (states the nodes, moves the edges) |
| `kinds` | Slice of materialization → Rows(kinds) | one materialization | N: it is `materialization P`'s submodel already: `materialization P \| as table` |
| `runs` | Slice of block → Rows(runs) | 50 items' rows | N: runs are items of `ergostat.run`: restrict to the slice's blocks' runs, `as table per item` |
| `episodes` | Slice of block, daemon → Rows(episodes) | no | N: items of `ergostat.episode`, as `runs` |
| `sessions` | Rows(items) or Slice of block, item → Rows(sessions) | no | N: items of `session`, as `runs` |
| `events` | Slice or Rows(items, runs, sessions, episodes, made) → Rows(events) | no | R: `as log`, the slice's cover (model-algebra 4.2) |
| `definition` | Slice of materialization, block, goal → Rows(definition) | no | R: `as document` of the focus |
| `inbox` | Slice → Rows(inbox) | no | N: items of `ergostat.inbox` about the slice's parts, `as table per item` |
| `steps` | Rows(items) or Slice of goal → Rows(steps) | no | V: each loop step's `says`, `stuck` as readings of the loop's parts: `goal X \| show says, stuck \| as table` |
| `funnel` | Slice of goal → Rows(funnel) | no | N+R: the loop's blocks' `ergostat.model-change` items, `as table (count by step)` |
| `loops`, `feedback` | Slice → Rows(loops) | no | R: `as table per loop` (the loops `as control` already draws) |
| `follow` | Rows(items) → Rows(items) | items' rows only; one materialization | N: a semi-join on the restriction, `materialization B \| item in (Q)` read along FIELD |
| `field` | Rows(items) → Rows(field) | items' rows only | X: unnests a value (section 4) |
| `attention` | Slice → Rows(attention) | no | N: the attention entries about the slice's parts |
| `refused` | Rows(items) → Rows(refused) | one item | D: the restriction's events whose change was refused, `as log` |
| `spans` | Rows(items) → Rows(spans) | items' rows only | R: `as spans`, already a panel kind |
| `relations` | Rows(items) → Rows(relations) | one item | R: `as table per link`, `as graph per item` of the restriction |
| `parts` | Slice of goal → Rows(parts) | no | R: the slice's own parts table: `goal X \| show ... \| as table` |
| `decisions` | Slice of goal → Rows(decisions) | no | D: the slice's `controller.decided` events, `as table (count by decision)` |
| `crossings` | Slice of goal → Rows(crossings) | no | D: the goals' crossing events, `as table` |
| `alarms` | Slice of goal → Rows(alarms) | no | D: the goals' alarm-worthy events, `as log` |
| `compare` | Rows(items) → Rows(compare) | one item | R with a lens: `materialization P \| mark item X \| as distribution` (the peers are outside the restriction) |
| `placed` | Rows(items) → Rows(placed) | one item | R with a lens, as `compare` |
| `proposals` | Slice of goal → Rows(proposals) | no | V: computed now; a materialization of offers, then N |
| `numbers` | Rows(items) → Rows(numbers) | one item | R: `as series` of the restriction's numeric fields |
| `buckets` | Rows(items) → Rows(buckets) | one item | R: `as series (count by time)` of the restriction's events |
| `counted` | Slice of materialization → Rows(counted) | no | V: each stock's counting rule as a reading: `stocks \| show counts \| as table` |
| `costs` | Slice → Rows(costs) | no | R: `blocks, daemons \| as table (sum cost by block)` |
| `with` | Rows(items) → Rows(items) | items' rows only | X: a union (section 4) |
| `assist` | Slice of an Inbox entry → Rows(assist) | one item | V: assist.py's comparison per entry as a materialization, then N |
| `questions` | Slice of an Inbox entry → Rows(questions) | one item | N: the question items about the entry |
| `made` | Slice of block → Rows(made) | no | N: items whose writer is among the slice's blocks |
| `compared` | Slice of block → Rows(compared) | no | N: the ladder's comparison items of the slice's blocks |
| `next` | Rows(items) → Rows(next) | one item | V: the item's likely next state as a reading, or `as graph per state` with the item marked |
| `lineage` | Rows(items) or Slice of materialization → Rows(lineage) | no (refuses an `item X` slice) | R: `as graph` along the writes edges, a column per field |
| `blocking` | Rows(items) → Rows(blocking) | one item | V: each block's `why not` as a reading for the restriction: `blocks \| show why not \| as table` |
| `writers` | Rows(items) or Slice of materialization → Rows(writers) | no (refuses an `item X` slice) | N+R: `around materialization.P along writes \| blocks \| as table` |
| `readers` | Rows(items) or Slice of materialization → Rows(readers) | 50 items' rows (refuses an `item X` slice) | N+R: `around materialization.P along reads \| as table` |
| `causes`, `caused` | Rows(items) → Rows(causes) | one item | R: `as graph per item` upstream (downstream) of the restriction: an item-level `around` |
| `neighbours` | Rows(items) → Rows(neighbours) | one item | R: `item X \| as graph per item` |
| `associations` | Rows(items) or Slice of materialization → Rows(associations) | one item (of item rows; takes `all`) | R: `materializations \| as graph`, the relations its edges |
| `overlap` | Group → Rows(overlap) | a group only | X: a measure between a group's members (section 4) |
| `queue` | Slice of block → Rows(queue) | no | N: what waits for the slice's resident blocks |
| `moved` | Rows(items) or Slice of materialization → Rows(moved) | 50 items' rows | D: the move events of the slice's materializations, `as table` |
| `turns` | Slice of block → Rows(turns) | no | N: the session items of the slice's resident blocks |
| `scopes` | Slice → Rows(scopes) | no | R: `as graph per scope` (S5 already) |
| `changes` | Rows(items) or Slice of item → Rows(changes) | one item | D: the restriction's change events, `as log` |
| `through` | Rows(items) or Slice of item → Rows(through) | one item | N+R: `item X` is that submodel already: `item X \| as spans` |
| `happened` | Slice → Rows(happened) | no | D+R: the slice's events grouped by part, `as log` |
| `forecast` | Slice → Rows(forecast) | no | X: the model run forward (section 4) |
| `progress` | Slice → Rows(progress) | no | V: each goal's gap now and at the window's start as readings: `goals \| show gap, closes \| as table` |
| `assumptions` | Slice of materialization, block → Rows(assumptions) | no | N: items of `ergostat.assumption` about the slice's parts |
| `count`, `rate`, `sum`, `mean`, `min`, `max`, `p50`, `p90` | Slice or Rows → Rows(aggregate) | no | R: the rendering's aggregation: `as table (count by state)`, `as stat (sum cost)` |
| `say` | Slice or Rows → Rows(said) | no | R: a rendering's words, as `as stat` labels them |

Counted over the 58 expand steps: N 13, N+R 4, D 6, D+R 1, R 23, V 7, X 4. The 9 aggregation and `say` words are R.

## 4. What cannot be a narrowing, and why

| step | why | what it could be |
|---|---|---|
| `field PATH` | It unnests a value: the elements of a list field are not parts or items, so no subsystem holds them | a rendering option (`as table per did.conditions`), like a flatten transform |
| `with REL` | It adds the related items beside the rows: a union, and a widening (6.2). It is kept for the one merged log with `via` | a group at the start, `(Q ⏎ Q \| follow REL) \| as log`, if a group's rendering names each row's member |
| `overlap` | It measures several slices against each other: a function of a group, not of one slice | a rendering of a group (`as pivot`) |
| `forecast` | It is the model run forward, past the record and past the window | a projection rendering of the slice's model (`as series` past now). The slice's time would hold the future, which no narrowing can give |

`against` conforms in type but is not a narrowing either: it is a fork in time, two slices rendered side by side. The
seven V steps (`steps`, `proposals`, `counted`, `next`, `blocking`, `assist`, `progress`) can be re-expressed only
once their values are readings or materializations. Until then they are analyses that a generic `as table` could not
know.

## 5. The tests

The guard that exists is `tests/model_algebra/test_laws.py::test_the_widening_guard` (L8). It asserts
`parse.WIDENING` is `with` and the groups, so a new widening step changes the list and the test together. Nothing
guards converting: a new expand step is added freely.

`tests/test_model_query_invariant_slice.py` (draft) is generic over `parse.STEPS`, so a step added later is held to the
invariant with no change to the file. It runs on Story 1's world (built once a worker, as `tests/model_algebra` builds
it):

| test | checks | xfail today |
|---|---|---|
| `test_every_step_maps_a_slice_to_a_slice` | the analyser's type of `all \| STEP` is `slice` (static) | 67 (converting) |
| `test_a_narrowing_step_may_follow_every_step` | `all \| STEP \| in (all \| goals)` and `\| during 1h` analyse with no error (static) | 67 |
| `test_a_narrowing_step_never_grows` | the parts of `CTX \| STEP \| as table` lie within `CTX`'s, and the time and data steps' events are no more, from 4 contexts | none |
| `test_every_step_takes_a_wide_slice` | `all`, `all \| materializations`, `all \| materialization task` and a many-item `item in (…)`, then `STEP \| as table`, are not refused (a column a part lacks is not counted) | 25 |
| `test_the_same_pipeline_renders_as_a_table_and_as_a_graph` | `all \| STEP \| as table` and `as graph` both answer | 65 |
| `test_saved_queries_that_convert_before_rendering_never_grow` | a ratchet: at most 176 of the saved queries make rows before `as`; it fails when the count rises, and when it falls without the number lowered | none |

Each xfail is `strict=True` and names its step. The file passes today. It turns red when a violator is fixed and
keeps its mark, or when a new step violates, since a new step is in no list. Run with `-n 4` it takes about 10 s:
**479 tests, 255 passed, 224 xfailed**.

What it does not check: the restriction is measured only through `item`; the never-grows check reads parts ids and
event totals, not rows; the worlds are Story 1's alone. Generated models (gen_model) hold too few items for the
width checks to bite.

## 6. For the owner to decide

1. Is the invariant adopted? If so, it supersedes 5.2's converting and shaping kinds, and the tests' xfail lists
   become the work list.
2. The rendering grain (`as table per item`, `as graph per state`) and the aggregation in the rendering
   (`as table (count by state)`): the grammar is the owner's, and the options are Bible additions (DESIGN-BIBLE 4.4).
3. Whether `with`, `overlap`, `field` and `forecast` stay as the listed exceptions (section 4), as `with` is listed in
   `WIDENING` today.
