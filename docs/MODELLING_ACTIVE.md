# modelling_active: materializations inferred by active learning

`modelling_active` infers the materializations the raw event record holds, with programs only (no AI, no money), as
[modelling2](MODELLING2.md) does: the same value profiles, domains, key search, joins, drafting, validator, judge and
healer (`ergostat/numbers/projinfer`). What differs is **where the expensive work goes**. modelling2 searches keys
again whenever a family of events grows by a quarter, and validates candidates in the order they were drafted.
modelling_active keeps cheap statistics as folds of every new event, scores each event before it learns from it, and
spends the expensive checks only on what it is least sure of, a few each step. It is used **instead of** `modelling` or
`modelling2`, never beside them (`check` refuses two: `two-modellings`).

## Switching

In your `ergostat.yaml`, change the `use:` line of your modelling entry:

```yaml
uses:
  modelling:
    use: modelling_active
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`, with the same
defaults), and these:

| Setting | Default | What it does |
|---|---|---|
| `budget` | 4 | candidates the verifier checks in one step at most, the most uncertain first |
| `uncertainty` | 0.2 | the chance that a decision is wrong over which a candidate (or a family's key) is checked again |
| `quarantine` | 0.01 | an event of a shape its family has never had is held back while the chance of a new shape there is under this (0: nothing held back) |
| `seed` | 0 | breaks ties between equally uncertain candidates; the same seed and events give the same result |

Then `ergostat check`, and restart. Its state is its own, `<state>/modelling_active/infer.db`. Going back is changing
the `use:` line again: the materializations it wrote stay in your model.

## What you will see

- **The materializations pages** `/ergostat.candidate`, `/ergostat.key`, `/ergostat.field` and `/ergostat.unexplained`, as
  with modelling2. A candidate checked by the verifier also says `checked_by: verifier`, how uncertain it was when it
  was chosen (`uncertainty`), how many times it has been checked (`checks`), and its live statistics: `keyed_share`,
  `prequential_bits` and `prequential_error`.
- **The modelling system's diagrams** (Dynamics, Blocks):
  - stocks `fields-waiting`, `quarantined`, `families-uncertain`, `candidates-uncertain`, `candidates-validated`,
    `candidates-written`, `unexplained-events` (the residual) and `violations`;
  - auxiliaries `unexplained-share` and `prequential-error` (measured only; nothing is trained on it);
  - goals `fields-profiled`, `families-certain`, `candidates-certain`, `events-covered`, `candidates-placed` and
    `no-drift`;
  - blocks `profiler`, `key-finder`, `verifier`, `candidate-finder`, `candidate-writer` and `drift-checker` (each a
    program), and `judge`.
- **At rest.** When no family and no candidate is uncertain and the residual is within `coverage`, every goal is met
  and nothing runs. New events wake it.

## How it works

1. **It learns by folding.** The fold sensor reads each new event once. For each family (a source and type) it keeps
   the event count, the shapes of its events (which fields they carry) and a Beta posterior on the share of events its
   key names. For each candidate it keeps the same Beta for its own key, a bounded table of each object's last kind of
   event, and counts of transitions and of kinds. The posteriors decay, so they remember about the last 500 events.
2. **It tests, then learns (prequential scoring).** Before an event updates the counts, every candidate that covers
   its family predicts it: which object its key names, and that object's next kind of event, given the object's last
   one. The cost of that prediction in bits, and whether the best guess was right, are recorded first. So each
   candidate always has an honest held-out error, and no window is ever read twice.
3. **Uncertainty.** A candidate that has never been checked has uncertainty 1. A checked one carries its decision
   (pass or fail) and the statistics at the time of the check. Its uncertainty is the posterior probability that the
   decision no longer holds: its keyed share has moved by 0.05 against the decision (a normal approximation to the
   Beta), or its prequential bits have risen past their level at the check. A family is uncertain until its key has
   been searched. After that it is uncertain when its key's keyed share drifts, or, when none of its candidates
   passed, once its evidence has grown by a quarter. Written materializations are left to the drift checker (modelling2's
   healer); the verifier checks drafted, validated (not yet proposed) and validator-rejected candidates.
4. **Uncertainty sampling, with the data as the oracle.** The key finder runs the key search, the most expensive
   check, only while some family is uncertain. The verifier takes the `budget` most uncertain candidates, ties broken
   by the seeded generator, and validates each on the sample, held out in time, as modelling2's validator does. Each
   answer becomes the candidate's decision. A candidate is checked again only on fresh evidence: 20 more events, or,
   if it was rejected, evidence grown by a quarter. The same question is never asked twice on the same evidence.
5. **Quarantine.** An event whose shape its family has never had is an implausible outlier when the family is regular:
   more than 50 events, and few shapes seen only once (Good–Turing). Such an event is held back from the store, so it
   cannot skew key discovery. When the same shape comes back three times it is a new kind of event, not noise, and
   all of its events are released into the store. The quarantine holds at most 2,000 events; the oldest leave it as
   residual.
6. **The residual.** `unexplained-events` (events no materialization takes) is a stock with a goal (`events-covered`).
   While it is over `coverage`, the candidate finder makes the newest drafts into candidates and checks them.

**An example.** A shop starts sending `order.created`, `order.paid` and `order.shipped`. Each new family is uncertain,
so the key finder searches and drafts `order`, keyed by the order id. The candidate has never been checked
(uncertainty 1), so the verifier checks it first. It passes, the judge writes it, and the goals are met: the loop
rests. Each later order event is predicted before it is learned. After `created` the candidate expects `paid`, and the
prequential error stays low. If the shop then renamed its id field, the family's keyed share would fall, its key would
become uncertain and be searched again, and the drift checker would heal the written `order`. A one-off event with a
field the shop never sends sits in quarantine instead of misleading the next key search.

## How it differs from modelling2

| | modelling2 | modelling_active |
|---|---|---|
| key search | whenever a family grows by a quarter | only while a family is uncertain (new, its key drifting, or no candidate passing and grown by a quarter) |
| validation | candidates in the order drafted, up to 50 a pass | the `budget` most uncertain, by posterior, with fresh evidence only |
| learning | counters and the sample | the same, plus folded per-candidate statistics, each event scored before it is learned |
| outliers | folded like any event | quarantined until their shape recurs |
| rest | goals met | goals met, and no family and no candidate uncertain |

## The bench

`research/materialization-inference/bench/methods_active.py` (`run`, with `budget_s` and `seed`; `curve(seconds,
evaluations, best)` gives the anytime curve):

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_active:run --only single,composite2 --conditions names
```
