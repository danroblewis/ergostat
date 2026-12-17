# Proposal: the slice picture, what a query holds with no `as` (a shape and its component)

> **Status: proposed (2026-12-16), built behind the new query engine, not adopted.** Written with the new model query
> engine (`ergostat/slicequery`, the design `docs/proposals/query-language-fresh.md` section 5). It adds one data shape
> (*slice*) and one component (*Slice picture*) to the Design Bible by its 4.4. The component ships marked proposed:
> its panel kind is `slice-picture`, labelled "Slice picture (proposed)" in the editor's kind list, and nothing but the
> Query page asks for it (a model query with no `as`, answered by the new engine). Step 3 of 4.4, a review by someone
> who did not write it, and the owner's decision are still to do.

## 1. Why a component

Invariant 15 says a query is a slice until `as`, and that every slice renders. A query with no `as` must still draw
what it holds and what each next step would yield (the owner's *slice view*, 2026-12-16). None of the Bible's
components draws that: a table draws rows of one shape, a graph draws nodes and edges, a datasheet draws one thing.
The slice is several kinds at once (parts, materializations with their schema, items, the record's entries and moves),
nested by containment, with a boundary of relations leaving it and a trail of steps that made it. The old Query page's
bare-slice view (`pages/query/SliceView.tsx`) drew it as many panels each asking its own query; the new engine answers
it in one exact answer, so one component draws it, from the answer alone.

## 2. The shape: *slice*

One answer (`slicequery/picture.py` `view`), `shape: "slice"`, `panel: "slice-picture"`. Every count in it is exact over
the whole slice (the design's section 10: no sample, no cap); the only bounds are drawing ones, each said.

| key | what it is |
|---|---|
| `query`, `now`, `window` | the query as written, the clock it was asked at, its one window `[from, to]` |
| `held`, `total`, `distinct_events` | the held members by kind, their sum, and the distinct events behind the event entries (an event folded by two items is two entries) |
| `start_total`, `kinds`, `nouns` | the start's size; the kinds in the metamodel's order; each kind's noun (the step that keeps it) |
| `context`, `roots` | the containers above what is held that are not held (frames, never members) |
| `boxes` | each held top member that is a materialization (or holds held members): `rows`, one a state, each with `held`, `items`, `step`, `time` (its items' record per bucket) and `dots` (`[name, 0 held / 1 cut by the last step / 2 cut before, step]`, one an item, while a row has at most 2,400); `volume`; `schema` counts; `fields`, each `{name, distinct, n, values: [[value, count, step]], more}`, the commonest six values counted over every held item |
| `parts`, `materializations` | every part and materialization of the start, `held`, `cut` (by which step), `step` |
| `relations` | the relations inside the slice, bundled by kinds and tops, with their edges |
| `boundary` | each relation leaving the slice (out or in): `edges`, `far_members`, `adds` (exactly what `follow REL` would add, contents included) and `adds_by_kind`, its `bundles`, and its `step` |
| `time` | the held record per bucket over the window (24 buckets) |
| `steps` | the trail: each step's text, its query prefix, what it held, kept, cut and added, by kind and by top |
| `components` | the separable parts of the held graph (invariant 8): how many, the largest sizes |
| `notes` | what the query said the engine could not read, a name it does not know, a bound drawn |

## 3. The component: *Slice picture*

`components/SlicePicture.tsx`, drawn by the panel kind `slice-picture` (`panels/kinds/general.tsx`
`SlicePictureFrame`, which asks; the component never fetches). Greyscale as the textbook draws it (DESIGN.md 8.1):

- **The trail, on the left**: each step, its held count and a bar (log scale) of what it kept in ink and what it cut
  in grey; a click on an earlier step asks that prefix. Under it, the start by kind: each kind's held part of its
  total, a click on the noun appends it.
- **A box per held materialization**: its states as rows, each with its count (held / all), its items as dots (ink
  held, grey cut by the last step, pale cut earlier; a click on a dot appends `items NAME`), or a bar sized by the
  count where there are more than the dots drawn; each row's record over the window as small bars. Under the rows, its
  fields, each with its commonest values and their counts; a click on a value appends `where SCOPE.FIELD = V`.
- **The parts held**, by kind, every name a step.
- **The boundary**: each relation leaving the slice, named with its direction, its edges, from what to what, and what
  a click (`follow REL` or `follow ^REL`) adds, by kind.
- **The time strip** of the held record over the window, and the notes.

Its one option (`spec/dashboards.py` `DRAW["slice-picture"]`): `empty`, the words when the slice holds nothing (none:
what the last step cut, and that an earlier step holds it).

Every name it draws is a step (invariant 15, rule 3); a click appends it to the query on the Query page (in its
address, so the box shows the new query and Back undoes it), or opens the Query page with it from another page.

## 4. What it does not do yet

- Readings (VictoriaMetrics) are not members of the slice yet, so the picture draws no readings.
- Subsystems are not nested in the store's graph yet: every part is drawn under the system.
- The relations inside are listed in the answer but not drawn as lines between boxes; the boundary is a table of
  named stubs rather than stubs drawn on the boxes' edges as in the design's sketch.
- A table's rows (`as table`) carry their steps (`steps`, one a row) but the Table component does not yet append them
  on click.

## 5. To decide

1. Adopt the *slice* shape and the *Slice picture* component (C20) as written, or with changes.
2. Whether the slice picture is the Query page's only drawing of a query with no `as`, replacing the bare-slice view of
   sections (`SliceView.tsx`), once the new engine answers every query the old grammar did.
3. Whether the boundary is drawn as stubs on the boxes' edges (the design's sketch) rather than as a table.
