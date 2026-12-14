# modelling_knn: materializations inferred, each event's kind said by its nearest neighbours

`modelling_knn` is modelling2 ([MODELLING2.md](MODELLING2.md)) with one step done another way: which **kinds of
event** each family (a source and a type) holds is said by k-nearest neighbours, as the iris model `~/chirp/iris_knn`
classifies flowers. Everything else is modelling2's, unchanged: the fold, the profiler, the key search's keys, joins
and lifecycles, the candidates, the validator, the writer, the judge and the healer. No AI, no money. The family's
shared code: `ergostat/numbers/prototypes.py` (the learners) and `ergostat/library/run/prototyped.py` (the programs).

## Switching

```yaml
uses:
  modelling:
    use: modelling_knn
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It is used instead of `modelling` or `modelling2`, never beside them (`check` refuses: `two-modellings`). It takes
modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`) and these:

| Setting | Default | What it does |
|---|---|---|
| `k` | 1 | the stored examples nearest an event that vote its kind (1 is Hart's condensing rule) |
| `edit-k` | 5 | the neighbours Wilson editing asks about a labelled example |
| `most` | 300 | stored examples a family keeps at most (past it, the oldest are absorbed) |
| `radius` | 0.3 | how near (0 the same signature, 1 nothing shared) an event must be to an example to be of its kind |
| `agree` | 0.8 | the share of a family's events a field's values must give the right kind before the family is split by it |
| `error` | 0.05 | the share of the labelled events the examples may mislabel (the goal `model-good`) |
| `seed` | 0 | the seed of every order that matters; the same seed, the same steps |

Then `ergostat check`, and restart. Its state is its own (`<state>/modelling_knn/infer.db`): switching from modelling2
starts afresh, and the materializations modelling2 wrote stay in your model.

## What you will see

- Everything modelling2 shows: `/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`, `/ergostat.unexplained`, the
  Inbox, the materializations written into your `ergostat.yaml` marked `# inferred:`.
- **`/ergostat.prototype`**: the model as objects. Each stored example (`stored`; `absorbed` when condensing found the
  rest get it right) with its family and kind, and each example Wilson editing took out (`edited`), with why ("4 of
  its 5 nearest examples are of another kind"): the residual, to review.
- **The modelling system's diagrams**: modelling2's stocks, goals and blocks, and the learner's loop: the stocks
  `examples-new` (events and labels not yet learned), `examples-stored` (the model's size) and `examples-edited` (the
  residual), the auxiliary `learner-error`, the goals `examples-learned` (held by the block `editor`) and
  `model-good` (held by the block `condenser`).

## How it works

Every sampled event gets a **signature**: its fields as opaque identities (a hash of each path: its shape, never what
the field is called), the classes of its values by depth (an id, a number, a word, a time, prose), and the template
each message in it is of. Two events are near when their signatures share most of their weight.

The **dataset is the model**: a set of examples, each a signature and its kind. A new event near an example is
explained (nothing is kept); one near none is a new example of a new kind (`k:3`). After each key search, the
**teacher** labels events: each sampled event a validated candidate takes is labelled with that candidate (`p:ID`).
These are ergostat's own expensive checks (the validator holding the candidate on held-out time), standing in for
the iris flowers' species. The `editor` checks each labelled example by **Wilson editing**: when most of its 5 nearest
examples (within the radius) are of another kind, it is edited out (noise: an event the teacher put with objects it
does not look like). Then **Hart's condensing**: if the examples already stored classify it right, it is absorbed;
if they get it wrong, it is stored. The model stays small, and grows where it fails.

The key search reads the model: a family whose events are all one kind stays one class; a family of several kinds is
split by the field whose values tell them apart (80% or more of its events), recursively, as modelling2 splits by the
field that best explains the events' shapes. Keys, joins and lifecycles are then modelling2's.

*Example.* A `worker/log` family holds two kinds of line: `Job 4f2a started on w-3` and `user u-17 logged in`. Their
signatures differ in their template, so first sight founds two kinds; the template field tells them apart, so the
family is split by it, and the job lines and the user lines are keyed and drafted separately. The validated job
candidate labels its lines `p:job`; Wilson checks each against its neighbours, and condensing keeps one or two.

| Iris (`iris_knn`) | Here |
|---|---|
| a flower | a sampled event |
| its four measurements | its signature (its values' shape, classes and templates) |
| its species (the label) | the validated candidate that takes it (`p:ID`), the teacher's; before it, the kind first sight founded (`k:N`) |
| the dataset (candidates and prototypes) | the stored examples (`examples-stored`, `/ergostat.prototype`) |
| Wilson editing, condensing, promotion back | the same, on the labelled examples |
| `review` (Wilson's residual) | `edited` items of ergostat.prototype |

## How it differs from modelling2

Only the first stage of the key search. modelling2 splits a family by the field that best explains which fields its
events have (an entropy gain); modelling_knn splits it by the field that best gives the kinds its learner says, and
the learner remembers across searches (the same events give the same kinds from one search to the next) and learns
from what was validated. A family the learner has not seen is seen at first sight, without a teacher.

## Going back

Change `use: modelling_knn` back to `use: modelling2` (or `modelling`). The materializations it wrote stay. Its state is
left in `<state>/modelling_knn/`; delete that folder to start afresh.
