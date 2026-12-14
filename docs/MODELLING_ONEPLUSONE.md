# modelling_oneplusone: materializations improved by a (1+1) evolution strategy

`modelling_oneplusone` infers the materializations a raw event record holds, as [modelling2](MODELLING2.md) does, with
programs only (no AI, no money), and then keeps improving them with the oldest evolution strategy: **(1+1)-ES with
Rechenberg's 1/5 success rule**. The step-size rule is a control loop that you can see on the modelling system's
diagrams. It works the same way as `~/chirp/iris_one_plus_one`, which uses this strategy to train a classifier.
It is used **instead of** `modelling` and `modelling2`, never beside them (`check` refuses two: `two-modellings`).

## Switching

In your `ergostat.yaml`, change the `use:` line of your modelling entry:

```yaml
uses:
  modelling:
    use: modelling_oneplusone
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

It takes modelling2's settings (`accept`, `fitness` 0.95, `coverage` 0.05, `backfill` 100000, `ignore-events`,
`every` 10s; see [MODELLING2.md](MODELLING2.md)), and these:

| Setting | Default | What it does |
|---|---|---|
| `seed` | 0 | the strategy's random seed. Generation g draws from `Random("seed:g")`, so the same seed and record give the same children |
| `gain` | 0.2 | the step-size controller's gain, in ln sigma for each unit of error (success rate − 0.2) |
| `generations` | 200 | the most children one run of the evolver makes |
| `seconds` | 5 | the most seconds one run of the evolver takes |

Then run `ergostat check`, and restart (or let the engine reload). Its state is kept in
`<state>/modelling_oneplusone/infer.db`, apart from modelling2's.

## What you will see, and where

Everything modelling2 shows: the materialization pages (`ergostat.candidate`, `ergostat.key`, `ergostat.field`,
`ergostat.unexplained`), the Inbox (with `accept:` left as owner), and the written materializations in your `ergostat.yaml`,
each stamped `# inferred:`. The modelling system's diagrams (Dynamics, Blocks) also show the strategy's loop:

- **Stocks**: `log-step-size` (ln sigma, the step size: a setting the controller steps, the sum of its steps);
  `children-kept`, `children-dropped` and `children-refused` (running totals).
- **Auxiliaries**: `success-rate`, the share of the last 20 children that were kept (it reads 0.2 before any child
  exists). `parent-unexplained` is the parent's blunt share: the share of the newest sampled events that are left
  unexplained or break an invariant.
- **Goals**: `one-fifth-success` holds `success-rate == 0.2` within 0.1. `parent-explains` holds
  `parent-unexplained <= coverage`.
- **Blocks**: `evolver` (a program; it serves `parent-explains`) and `step-size-controller` (a program; it serves
  `one-fifth-success`). Flows: `step-size-changes` into `log-step-size`, and `children-adopting`,
  `children-discarding` and `children-refusing`.

```
 ln sigma (stock) ──▶ children kept? ──▶ success-rate (last 20) ──▶ goal one-fifth-success (== 0.2 ± 0.1)
      ▲                                                                       │ error = rate − 0.2
      └──── step-size-changes ◀── step-size-controller: Δ ln sigma = gain × error ◀┘
```

## How the strategy works

**The parent** is the current set of inferred kinds of object. Each kind has:

- its families of events (source and type);
- each family's key fields. One id can sit under a different field on each kind of event (a join), and a key can be
  made of several fields (a composite key);
- its state field, or none, in which case the kind of event is the state.

Field names mean nothing to it: what can be a key or a state is decided from the values alone. modelling2's key
search, run whenever a family is new or has grown by a quarter, seeds the parent. Each family the search finds that
the strategy has not seen before is added as the kind the search drafted.

**One generation.** The evolver makes one child by applying `1 + Poisson(sigma)` random changes to a copy of the
parent. A change is one of these:

- re-key a family;
- add a field to a key, or drop one;
- split a family off a kind;
- merge two kinds (mostly ones whose ids overlap);
- join a family whose values are a kind's ids, or drop a family again;
- change the state field;
- adopt a family that no kind takes;
- drop a kind.

It then scores the parent and the child on the same newest sampled events (at most 4,000) with two measures:

- **bits**: projinfer's shared score of a structure (`score.judge`). This is the prior cost of writing the kinds down, plus
  the whole evaluation set coded in one prequential pass: fitted before a common time, scored after it. Each event's
  object is its kind's and key's, and an event that no kind takes is coded raw. Because every alternative codes the
  same events with the same tables, cutting the events into kinds is never cheaper in itself. Three more rules keep
  the score fair:
  - A key's values are coded as the object's id, whichever field holds them, so a join by another field pays off.
  - An event about several objects has its values coded once.
  - An event breaking an invariant (below), or of a kind that codes its new objects no better than raw, is coded as
    unexplained and 3 bits more, so it is never cheaper than leaving its events unexplained.
- **blunt share**: the share of events that are unexplained or break an invariant (projinfer's shared
  `score.blunt`; the bits above are its `score.judge`, the score every strategy climbs, in which each such event is
  charged as unexplained and more: [MODELLING2.md](MODELLING2.md#the-score-every-strategy-climbs)). These events count
  against it:
  - events with no key;
  - a kind with one object (a constant key);
  - a kind with one event per object (records);
  - a kind with a coarse key: fewer than five objects, each taking ten or more events, and no step of a lifecycle
    (a few subscriptions living the whole record are a lifecycle's objects; a host's are each born many times);
  - families of one kind that name none of each other's objects (a join that joins nothing);
  - two lifecycles that the search kept apart, put into one kind;
  - objects born twice: two events of a family that happens once per object under the search's key;
  - objects moved out of a finished state, or merged (an attribute changing within one object).

The child replaces the parent when its bits are no worse **and** its blunt share is no worse (with a slack of
0.002). A child that improves the bits while worsening the blunt share is **refused** and counted in
`children-refused`. This guard comes from iris_one_plus_one: with mislabelled flowers, its smooth loss fell while its
errors rose, because the score rewarded hedging. When the parent changes, its kinds are drafted as candidates. From
there, modelling2's validator, writer and judge handle them as they handle modelling2's own. A kind the strategy has
not changed keeps modelling2's richer draft, with its attributes and relations.

**The step size.** If more than one child in five is kept, the steps are too timid and sigma grows. If fewer, the
steps are too bold and sigma shrinks. The step-size controller steps `ln sigma` by `gain × (success-rate − 0.2)`
while the goal is missed. This is integral action: Rechenberg's rule written as a controller. Sigma is kept within
[0.05, 10].

**An example.** Take a shop's record. `order.created` and `order.shipped` carry `data.order_id`, and `order.paid`
carries the same ids under `data.for_order`. Suppose the search has keyed the orders but left payments out. In one
generation the evolver tries *join*: payments become part of the order kind, keyed by `for_order`. The bits fall,
because a payment is now predicted from its order's last event and time. The blunt share falls too, because fewer
events are unexplained. So the child is kept and drafted, and the judge writes the order materialization with its payment
step. A later child that keys payments by `data.host` instead also codes cheaply, since there are only three hosts.
But its payments name none of the orders' objects, so its blunt share rises, and it is refused.

## How it differs from modelling2

modelling2 decides each kind once from its tests: a key against chance, joins by inclusion dependencies, and
variants validated on held-out time. It decides again only when the evidence has grown by a quarter. This template
starts from the same decisions, then keeps searching the space of whole sets of materializations around them, a small
random step at a time, under one global score and one blunt guard. Its search effort adapts to how often it succeeds.
It can find a join or a key that modelling2's tests missed, and it can drop a kind that modelling2 kept, but it never
moves to a set that explains the sample worse by either measure. Everything else (the fold, profiles, key items, the
candidates' pages, the judge, the healer of written materializations) is modelling2's, unchanged.

**Stage 2 (stocks and flows)** is not built yet.

## The benchmark

`research/materialization-inference/bench/methods_oneplusone.py`, function `run(events, apply_to=None, budget_s=30.0,
seed=0, log=None, curve=None)`. `curve` receives the anytime curve: `seconds`, `evaluations`, `best` (the parent's
bits), `blunt` and `sigma`.

```sh
cd research/materialization-inference/bench
uv run python bench.py run --method methods_oneplusone:run --suite tuning --conditions names --splits all
```

## Going back

Change `use: modelling_oneplusone` back to `use: modelling2` (or `modelling`). The materializations it wrote stay in
your model. Its state folder, `<state>/modelling_oneplusone/`, is left where it is.
