# modelling_naive_bayes: modelling2 with a naive Bayes model of each kind's events

`modelling_naive_bayes` infers the materializations in the raw event record with programs only (no AI, no money), as
[modelling2](MODELLING2.md) does. It adds a **generative model** of the events each kind of object produces. The
model is learned by folding sums as events arrive and is never re-read from the record. It is used for three things:

1. **The key search is spent only where the model is unsure.** The key search is the expensive check. modelling2
   runs it whenever a family of events is new or has grown by a quarter. Here it runs only when the model cannot
   explain that family's new events.
2. **A data-quality loop**, as in iris_naive_bayes. Events that look implausible under their kind are quarantined and
   readmitted later. Misfits are reweighted. When a kind has too much in quarantine, its families go back to the key
   search.
3. **A live measure.** The prequential error is each event's guess made before the event was learned.

The template and its parts come from modelling2. The difference is the learning strategy. It is used **instead of**
`modelling` or `modelling2`, never beside one of them (`check` refuses that: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_naive_bayes
    with:
      accept: all                 # write each materialization the judge passes, at once
```

| Setting | Default | What it does |
|---|---|---|
| `seed` | 1 | the seed. The same seed and record give the same model |
| `confidence` | 0.9 | the posterior a guess needs before the model counts as sure of an event |
| `doubt` | 0.1 | the share of a family's scored events the model may be unsure of before the key search is spent on that family. An event counts as unsure when its posterior is under `confidence`, when it was guessed against its label, or when it is quarantined |
| `error` | 5 | goal `model-good`: at most this % of the learned events guessed wrong now |
| `limit` | 40 | d2 (Σ (x − mean)² / var over the dense features) past which an event is implausible under its kind |
| `eta` | 1 | the reweighting gain. A misfit is learned again with weight eta × (1 − p(its kind)) |
| `floor` | 0.05 | the variance floor (like var_smoothing) |
| `residual` | 5 | goal `quarantine-reviewed`: at most this % of the labelled events quarantined |
| `batch` | 2000 | new sampled events the learner scores per step, at most |
| `accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every` | | as in modelling2 |

Its state is its own: `<state>/modelling_naive_bayes/infer.db`. That holds modelling2's store and the learner's
`gen` table.

## What it shows

It has all of modelling2's stocks, goals and blocks. The key finder and `keys-due` are gated by the model, and these
parts are added:

| Part | What it is |
|---|---|
| stock `events-waiting` | sampled events not yet scored, and labelled events not yet learned. Goal `events-scored` (≤ 0), block `learner` |
| stock `events-learned`, `events-misfit` | the dataset. Events in the model, guessed right or wrong now |
| stock `events-quarantined` | labelled events implausible under their kind, kept out of the model |
| stock `searches-spared` | families due a key search that the model explained, so the search was not run (a running total) |
| auxiliary `arrival-error` | the prequential error: the share of the newest 1000 verdicts whose guess, made before learning, was wrong |
| auxiliary `train-error` | the share of learned events guessed wrong now. Goal `model-good` (≤ error), block `reweighter` |
| auxiliary `review-residual` | the quarantined share. Goal `quarantine-reviewed` (≤ residual), block `reviewer` |

## How it works

**The features.** Every event becomes a signature built from its values only. Field names are never read. The
signature has two parts:

- **Tokens:** its family (the values of its source and type), the short words it holds (`paid`, `shipped`, a
  template's id), the shapes of its values and how many of each, the kinds of object whose ids it names (one of the
  kind's known keys found among its values), and `first` when it is the first event seen for its object.
- **Eight numbers:** how many values it has; the shares that are keyable, numeric, words and prose; how many ids it
  has; the log of the time since the last event about the same object; the log of the time since the last event of
  its family.

**The model.** Each kind of object the key search drafted is a class, and so is `none` (events about no object:
readings, records, noise). Each class keeps:

- its weight n;
- each token's weight (a multinomial with Laplace smoothing);
- per number, Σw, Σw·x and Σw·x², so a Gaussian with a variance floor.

Learning an event folds +1 into its class. Unlearning folds −w, which takes the event out exactly. Reweighting folds
a fraction more.

**The teacher (the labels).** The bench's answer key is never read. Ergostat's own expensive checks supply the labels:

- An event the key search drafted into a kind (a draft's target) gets that kind as its label, unless the validator
  rejected the candidate. Then it is `none`.
- An event of a kind's family that names one of the kind's objects by value gets that kind.
- An event that arrives after a search, of a family the search put 95% of its events in one kind, gets that kind.
- An event of a family the search read but put in no kind gets `none`.
- Anything else is unknown and is never learned.

When a new search moves a kind's id (its main kind of event or its key path changed), the kind keeps its old label
through the overlap of its events. This avoids relearning everything.

**The loop.** Each `learner` step does the following, bounded:

1. Relabel the events if the teacher changed. A learned event whose label moved is folded out and learned again.
2. Forget the events that left the sample.
3. Score the new sampled events, all of them before any is learned. This is the prequential guess.
4. Learn the labelled events that are plausible: d2 ≤ `limit`, or the kind has learned fewer than 5 events of that
   family. Quarantine the rest.
5. Refresh the stalest verdicts. A learned event can become a misfit. An implausible one is unlearned and
   quarantined. A quarantined one that is plausible again is readmitted.

After the step, the families due a search that the model explains are marked searched (spared). The `reweighter`
runs while `model-good` is missed. The `reviewer` runs while `review-residual` is over `residual`. It sends the kinds
with the most quarantined events back to the key search. It sends a kind again only after its quarantine has grown by
a quarter.

**An example.** A shop's orders arrive. The first 40 make the family `shop/order.created` due. The model has never
seen that family, so the key search runs. It drafts `order` (keyed by `order_id`), and the candidate is validated and
written. The learner learns the 106 events as `order`, each scored at arrival by an empty model (100% arrival error).
Then 60 more orders arrive. Each event is guessed `order` before it is learned, and the guesses are right. The
families grow by a quarter, and modelling2 would search them again. Here the model is sure of 90% or more of their
events, so the search is spared (`searches-spared` +2). If a batch of order events then came with a new shape (a field
holding prose, a different number of values), they would be implausible under `order`. They would be quarantined. If
the quarantined share passed 5%, `order`'s families would go back to the key search.

## The iris model's parts here

| iris_naive_bayes | here |
|---|---|
| a flower | a sampled event |
| its species (the label) | the kind of object the key search and the validator put it in, or `none` |
| the measurements | the event's value signature (tokens and eight numbers) |
| `species` (n, Σw·x, Σw·x²) | each kind's sums, folded as events are learned, unlearned and reweighted |
| `plausible` (d2 ≤ 40) | the same test over the dense features, with a warm-up per family |
| quarantine, a person's review | quarantine; the review is the key search run again (no person: the owner wants no approvals) |
| `arrival-error-share` | `arrival-error` |
| `model-good` (train error ≤ 5%) | `model-good` (train-error ≤ `error`) |

## How it differs from modelling2

The materializations are inferred, validated, written and healed by the same steps as in modelling2. Three things differ:

- The key finder runs only for families the model is unsure of. On a long record most growth is more of the same, and
  the search is spared.
- The quarantine sends kinds whose events the model and the teacher disagree on back to the search.
- Its readings (arrival error, train error, quarantine) are measures that modelling2 does not have.

The bench method is `research/materialization-inference/bench/methods_naive_bayes.py:run`.
