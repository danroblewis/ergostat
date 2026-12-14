# modelling_nearest_centroid: materializations inferred, each kind of event a fold of its events

`modelling_nearest_centroid` is modelling2 ([MODELLING2.md](MODELLING2.md)) with one step done another way: which
**kinds of event** each family (a source and a type) holds is said by nearest centroid, as the iris model
`~/chirp/iris_nearest_centroid` classifies flowers, with its data-quality loop. Everything else is modelling2's,
unchanged: the fold, the profiler, the key search's keys, joins and lifecycles, the candidates, the validator, the
writer, the judge and the healer. No AI, no money. The family's shared code: `ergostat/numbers/prototypes.py` and
`ergostat/library/run/prototyped.py`.

## Switching

```yaml
uses:
  modelling:
    use: modelling_nearest_centroid
    with:
      accept: all
```

It is used instead of `modelling` or `modelling2`, never beside them (`check` refuses: `two-modellings`). It takes
modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`) and these:

| Setting | Default | What it does |
|---|---|---|
| `suspicion` | 2 | how many times farther its own kind's centroid may be than another's before a learned label is implausible |
| `novelty` | 3 | the implausibility (distance to the nearest centroid over its spread) past which an unlabelled event fits no kind |
| `radius` | 0.3 | an event this near (0 the same, 1 nothing shared) to a centroid always fits it; a quarantined group this near founds a kind |
| `agree` | 0.8 | the share of a family's events a field's values must give the right kind before the family is split by it |
| `error` | 0.05 | kept for the comparison with the other prototype templates: learner-error is shown, not held |
| `seed` | 0 | the seed of every order that matters |

Its state is its own (`<state>/modelling_nearest_centroid/infer.db`).

## What you will see

- Everything modelling2 shows (`/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`, `/ergostat.unexplained`,
  the Inbox, the materializations written marked `# inferred:`).
- **`/ergostat.prototype`**: each centroid (its family, its kind, the events folded into it, its spread), and each
  event quarantined (`quarantined`), with why: "its label is implausible: suspicion 4.2" or "fits no kind:
  implausibility 7.5". The residual, to review.
- **The diagrams**: modelling2's parts, and the learner's loop: the stocks `events-unlearned`, `centroids` (the
  model's size), `events-implausible` and `events-quarantined` (the residual), the auxiliary `learner-error`, the goals
  `events-learned` (block `learner`) and `labels-plausible` (block `quarantiner`).

## How it works

Each sampled event has a **signature** of its values (its fields as opaque identities, never their names; its values'
classes; its messages' templates). A kind is a **centroid**: the fold of its events, a count and their signatures
summed. There is no other model: learning an event adds it in (+1), and unlearning it is the same fold with the sign
reversed (-1).

The `learner` folds each new event into its nearest centroid when it fits (within the radius, or its
**implausibility**, its distance over the centroid's spread, at most `novelty`); an event that fits no centroid is
**quarantined**, and once enough quarantined events fit each other (5 within the radius), they **found a new kind**.
After each key search the **teacher** labels the events each validated candidate takes (`p:ID`: ergostat's validator,
standing in for the iris species); a labelled event is folded into its kind's centroid (a first sight's centroid takes
the teacher's label the first time).

The **data-quality loop**: a learned label's **suspicion** is its own kind's centroid's distance over the nearest
other kind's. Over `suspicion` (another kind fits it twice as well), the label is implausible: `events-implausible`
counts them, and while any is, the `quarantiner` unlearns the most implausible (fold -1), quarantines it, and the
centroids, cleaner, judge the rest again.

The key search reads the kinds: a family of one kind is one class; of several, it is split by the field whose values
tell them apart, recursively. Keys, joins and lifecycles are then modelling2's.

*Example.* A `shop/order` family: most events carry an order's fields; a few, sent by a misconfigured client, carry a
payment's fields under the order's type. They fit no order centroid (implausibility 9), so they are quarantined, and
once five of them fit each other they found a kind of their own; the family is then split by the field that tells
orders from payments, and each is keyed and drafted on its own.

| Iris (`iris_nearest_centroid`) | Here |
|---|---|
| a flower, its measurements | a sampled event, its signature |
| the species | the validated candidate that takes it (`p:ID`); before any, the kind first sight founded |
| per species: count, Σx (fold: add) | per kind: count, Σ signature (learn +1, unlearn -1) |
| suspicion > 2: quarantined, most implausible first | the same (`quarantiner`, `events-implausible`, `events-quarantined`) |

## How it differs from modelling2

Only the first stage of the key search: modelling2 splits a family by the field that best explains which fields its
events have; modelling_nearest_centroid by the field that best gives its centroids' kinds, which persist across
searches, are taught by what was validated, and keep out what fits nowhere.

## Going back

Change the `use:` back to `modelling2` (or `modelling`). The materializations it wrote stay. Its state is left in
`<state>/modelling_nearest_centroid/`; delete that folder to start afresh.
