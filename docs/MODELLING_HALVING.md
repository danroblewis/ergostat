# modelling_halving: materializations inferred by programs, the inference's choices found by successive halving

`modelling_halving` is modelling2 (see [MODELLING2.md](MODELLING2.md)) with one difference: the choices modelling2's
inference makes by fixed thresholds are searched, by **successive halving** (the core of Hyperband, Li et al. 2017),
and kept only while they keep winning. Everything else is modelling2's own code: the fold, the value profiles, the
domains, the key tests, the joins, the drafting, the score, the judge path, the healer. No AI, no money. It is used
**instead of** `modelling` or `modelling2`, never beside them (`check` refuses two: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_halving
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes every setting modelling2 takes (`accept`, `fitness`, `coverage`, `backfill`, `ignore-events`, `every`, with
the same defaults), and these:

| Setting | Default | What it does |
|---|---|---|
| `eta` | 3 | the halving rate: the best 1/eta of a rung's trials are promoted to a slice eta times larger; a crowned incumbent cuts the next bracket eta times |
| `trials` | 27 | challengers a bracket opens at most (0: never; the incumbent setting alone, which is modelling2) |
| `slice` | 250 | events of the sample the first rung runs each trial on |
| `seed` | 1 | the seed the challengers are drawn and the slices chosen with: the same seed and sample, the same search |
| `margin` | 0.02 | bits an event a challenger must save over the incumbent, on the same events, before it replaces it |
| `budget` | 60 | seconds a bracket runs in one step at most (checked between rungs); the rest runs at the next step |

Then `ergostat check`, and restart. Its state is its own: `<state>/modelling_halving/infer.db` (modelling2's is left
alone). Going back: change the `use:` line; the materializations it wrote stay in the model as any materialization does.

## How the strategy works

A **trial** is a setting of the inference's knobs: the key test's false discovery rate and its gain over chance, when
a key is too coarse, events a group needs, keys of how many fields at most, the evidence a key needs over another, an
id inside a message as a key, a status beat as an object, how long a status holds, a join's floor and gain (13 knobs,
`numbers/projhalving.py`'s `SPACE`). Each setting is a whole way of inferring the sample, so a trial is a whole set of
candidate materializations: keys, joins, splits and all.

A trial's **score** is the description length of a slice of the sample under the materializations it infers (modelling2's
`score.code`, prequential: fitted on the slice's earlier events, scored on its later ones; plus its prior): an event
about an object is coded as which object, its kind and its values given the object; an event no materialization takes is
coded raw. Fewer bits is better. Field names are never read; only values.

A **bracket**, when a family of events is due a key search (new, or grown by a quarter, as modelling2's):

1. `challengers` settings are drawn, each the **incumbent** (the setting the materializations were last inferred with;
   modelling2's own at first) with one to three knobs redrawn, seeded by `seed`.
2. Rung 0: each runs on a slice of `slice` events of the sample. The slices are whole objects (by their handle's hash),
   and each rung's slice holds the one before it.
3. The best 1/`eta` are promoted to a slice `eta` times larger; the rest are stopped. Again, to one survivor (or to
   the whole sample).
4. The survivor meets the incumbent on the last rung's slice, the same events for both. The incumbent is never stopped
   on a small slice: it is replaced only when the challenger saves `margin` bits an event there.
5. The crowned setting runs the key search on the whole sample (modelling2's), and its drafts go on as modelling2's
   do: candidates, validated, proposed to the judge, written as `accept` allows.

Example: 27 challengers. Rung 0: 27 trials on 250 events; rung 1: 9 on 750; rung 2: 3 on 2,250; rung 3: 1 on 6,750
against the incumbent on the same 6,750. 41 trials, about as many events inferred as one search of 27,000 (a plain
search of all 27 on the whole sample would be 27 searches).

**The bracket's size is a loop.** The stock `challengers` is the next bracket's size. Each bracket the incumbent
keeps cuts it `eta` times (27, 9, 3, then 0: at rest, the incumbent alone, which costs what modelling2 costs). A
challenger crowned, a new kind of event, or a materialization drifting restores it to `trials`. So the search spends when
the data is new and rests when it has converged.

**Two more places the same strategy acts:**

- The validator halves each candidate's variants (full; its states its kinds of event; without states; its main kind
  of event alone): each held on the newest `slice` of its events, the best 1/`eta` promoted, then modelling2's
  validator decides among the survivors on all its events.
- A **written** materialization is the incumbent of its kind: when a later search drafts its kind (the same family and key)
  otherwise (other states, kinds of event, fields), both are held against the same events of the sample, and the draft
  replaces it in place, through the judge, only when it passes fitness with no violation and saves `margin` bits an
  event. Shown as a healing of the materialization (`healed`, "a challenger beat it on the same events").

## What you see

Everything modelling2 shows (the materialization pages `/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`,
`/ergostat.unexplained`, the Inbox), and on the modelling system's diagrams, beside modelling2's stocks, goals and
blocks:

- stocks `challengers` (the next bracket's size) and `trials-open` (the open bracket's trials still running), with
  flows `challengers-restored`, `challengers-cut`, `trials-opened`, `trials-stopped`;
- the auxiliary `incumbent-lead`: bits an event the last crowned setting saved over the other on the last rung's
  slice (0: the incumbent kept);
- the goal `bracket-closed` (`trials-open <= 0`), held by the block `rung-runner`, which runs an open bracket's next
  rungs within `budget`; the block `key-finder` opens brackets (goal `keys-searched`, as modelling2's).

The log (each block's) says each bracket: how many challengers, who was crowned, the lead, and the setting's knobs
away from modelling2's.

## How it differs from modelling2

| | modelling2 | modelling_halving |
|---|---|---|
| inference setting | fixed | searched by successive halving, the incumbent kept unless beaten on the same slice |
| validator | scores every variant on all its events | halves the variants on its newest events first |
| a written materialization | healed when its score falls (drift) | also challenged by a better draft of its own kind |
| cost a search | one inference over the sample | one, plus a bracket (about one more) while it searches; at rest the same |

The benchmark method is `research/materialization-inference/bench/methods_halving.py` (`run(events, apply_to, budget_s,
seed, log, curve)`; `smoke_halving.py` compares it with modelling2 on a few cases).

On the small tuning cases (2026-12-02) it ties modelling2 on `single`, `composite2`, `composite3`, `numeric` and
`overlap` (the incumbent kept), and on `shared` a challenger (a lower join floor, a longer status run) won by 0.72 bits
an event and merged two true kinds (event F1 1.00 to 0.86): the score, not the search, prefers the merge there. It
takes about twice modelling2's time while it searches.
