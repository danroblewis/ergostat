# modelling_lvq: materializations inferred, each event's kind said by moving prototypes

`modelling_lvq` is modelling2 ([MODELLING2.md](MODELLING2.md)) with one step done another way: which **kinds of
event** each family (a source and a type) holds is said by learning vector quantization, as the iris model
`~/chirp/iris_lvq` classifies flowers. Everything else is modelling2's, unchanged: the fold, the profiler, the key
search's keys, joins and lifecycles, the candidates, the validator, the writer, the judge and the healer. No AI, no
money. The family's shared code: `ergostat/numbers/prototypes.py` and `ergostat/library/run/prototyped.py`.

## Switching

```yaml
uses:
  modelling:
    use: modelling_lvq
    with:
      accept: all
```

It is used instead of `modelling` or `modelling2`, never beside them (`check` refuses: `two-modellings`). It takes
modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`) and these:

| Setting | Default | What it does |
|---|---|---|
| `lr0` | 0.3 | a new prototype's learning rate; each prototype's falls as it is pulled more than pushed |
| `grow-after` | 3 | visits an event may be wrong running before a prototype of its kind is grown at it |
| `most` | 4 | prototypes a kind may have; past it a stuck event is set aside as suspect |
| `radius` | 0.3 | how near an event must be to a prototype to be of its kind (0 the same, 1 nothing shared) |
| `agree` | 0.8 | the share of a family's events a field's values must give the right kind before the family is split by it |
| `error` | 0.05 | the share of the labelled events the prototypes may mislabel (the goal `model-good`) |
| `seed` | 0 | the seed of the visits' order; the same seed, the same steps |

Its state is its own (`<state>/modelling_lvq/infer.db`).

## What you will see

- Everything modelling2 shows (`/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`, `/ergostat.unexplained`,
  the Inbox, the materializations written marked `# inferred:`).
- **`/ergostat.prototype`**: each prototype (its family, its kind, the events it won, its pulls, pushes and current
  learning rate), and each event set aside as `suspect`.
- **The diagrams**: modelling2's parts, and the learner's loop: the stocks `events-unvisited`, `prototypes` (the
  model's size), `events-stuck` and `events-suspect` (the residual), the auxiliary `learner-error`, the goals
  `events-visited-all` (block `learner`), `model-good` (block `trainer`) and `none-stuck` (block `grower`).

## How it works

Each sampled event has a **signature** of its values (its fields as opaque identities, never their names; its values'
classes; its messages' templates). A **prototype** is a signature that moves, and has a kind. The `learner` visits
each new event: unlabelled, its nearest prototype within the radius is **pulled** toward it; near none, a new
prototype is grown there, a new kind (`k:4`). After each key search the **teacher** labels the events each validated
candidate takes (`p:ID`: ergostat's validator, standing in for the iris species). A labelled visit pulls the nearest
prototype when it says the event's kind, and **pushes** it away when it does not (LVQ1), by the prototype's own rate:
`lr0 / (1 + lr0 (pulls - pushes))` (OLVQ1's schedule: a prototype that keeps being right settles; one that keeps
being pushed stays quick). A first sight's prototype takes the teacher's label the first time it wins one.

`learner-error` is the share of the newest labels the prototypes mislabel. While it is over `error`, the `trainer`
visits the labelled events again, round and round. An event wrong `grow-after` visits running is **stuck**: the
`grower` grows a prototype of its kind at it, or, when its kind already has `most`, sets it aside as **suspect**
(what LVQ cannot learn, shown to you rather than trained on forever).

The key search reads the kinds: a family of one kind is one class; of several, it is split by the field whose values
tell them apart, recursively. Keys, joins and lifecycles are then modelling2's.

*Example.* A `cluster/event` family holds pod events and node events, alike but for a few fields. First sight grows
one prototype for both (they are within the radius). The validated candidates label the pod events `p:pod` and the
node events `p:node`; the shared prototype takes `p:pod`, mislabels the node events, is pushed from them, and after
three wrong visits a `p:node` prototype is grown among them. The next search splits the family by the field that
tells the two apart.

| Iris (`iris_lvq`) | Here |
|---|---|
| a flower, its measurements | a sampled event, its signature |
| the species | the validated candidate that takes it (`p:ID`); before any, the kind first sight founded |
| the prototypes (weights) | the prototypes, their signatures (`/ergostat.prototype`) |
| each prototype's `lr` | the same schedule, per prototype |
| grow (a flower wrong 3 visits) / suspect | the `grower`, `events-stuck`, `events-suspect` |

## How it differs from modelling2

Only the first stage of the key search: modelling2 splits a family by the field that best explains which fields its
events have; modelling_lvq by the field that best gives its prototypes' kinds, which persist from one search to the
next and move toward what was validated.

## Going back

Change `use: modelling_lvq` back to `use: modelling2` (or `modelling`). The materializations it wrote stay. Its state is
left in `<state>/modelling_lvq/`; delete that folder to start afresh.
