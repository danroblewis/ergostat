# modelling_annealing: materializations inferred by simulated annealing

`modelling_annealing` infers the materializations your raw event record holds, with programs only (no AI, no money), like
[modelling2](MODELLING2.md). The difference is the search. modelling2 builds one structure greedily, one decision after
another. modelling_annealing keeps one current structure and improves it by **simulated annealing**: it proposes a
random neighbour each step and accepts or rejects it at a temperature that cools over time and warms again when the
data changes. Everything around the search is modelling2's own: the fold, the sample, the field profiles, the key
tests, the drafting, the validator, the judge and the healer. Use it **instead of** `modelling` or `modelling2`, never
beside them (`check` refuses two: `two-modellings`).

## Switching

In your `ergostat.yaml`, change the `use:` line of your modelling entry:

```yaml
uses:
  modelling:
    use: modelling_annealing
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

Remove the `with:` settings it does not take (`check` names them). Then run `ergostat check` and restart, or let the
engine reload. It takes these settings:

| Setting | Default | What it does |
|---|---|---|
| `accept` | owner | `all`: each materialization the judge passes is written at once (by policy); `auto`: the same for what was drafted; owner: each waits for you in the Inbox |
| `seed` | 0 | the walk's random seed; the same seed and the same record give the same walk |
| `t0` | 0.2 | the first temperature, in bits an event (a move this much worse is taken about one time in three) |
| `cooling` | 0.98 | the share of the temperature each step leaves |
| `t-min` | 0.002 | at or under it, the walk rests (goal `annealed` met) |
| `reheat` | 0.1 | new data or drift heats the walk to at least this |
| `steps` | 100 | steps one run of the annealer takes at most (it runs every `every` while hot) |
| `unexplained-bits` | 2 | the energy's cost of each event no kind takes, over its raw code |
| `violation-bits` | 8 | the energy's cost of each object breaking its kind's constraints |
| `fitness`, `coverage`, `backfill`, `ignore-events`, `every` | as modelling2 | as in [modelling2](MODELLING2.md) |

Its state lives in `<state>/modelling_annealing/infer.db`, beside modelling2's and never inside it.

## What you will see, and where

- **The modelling system's Dynamics diagram**: the stock **`temperature`** (bits an event), drained by the flow
  **`cooling`** (each step of the walk) and filled by **`reheating`** (new data, drift). It is held by the goal
  **`annealed`** (`temperature <= t-min`). There are two auxiliaries. **`energy`** is the best structure's bits an
  event, and it falls as the walk finds better structures. **`acceptance`** is the share of the last 50 steps taken:
  high while hot, falling as it cools. The rest are modelling2's stocks: `fields-waiting`, `candidates-folded`,
  `candidates-validated`, `candidates-written`, `unexplained-events`, `violations`, `materializations-drifting`, and the
  share `unexplained-share`.
- **The Blocks diagram**: the block **`annealer`** (a program on the program rung) acts while `annealed` is off, with
  `in: temperature` and `out: cooling`. Beside it are `profiler`, `candidate-finder`, `validator`, `candidate-writer`,
  `drift-checker` and the `judge`, all as in modelling2. There is no `key-finder`: the annealer runs the key search.
- **Materializations pages** (`/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`) and `/ergostat.unexplained`, as
  with modelling2. A candidate here is a materialization of the best structure.
- **The Inbox** (when `accept:` is left as owner) and **your `ergostat.yaml`** (each written materialization stamped
  `# inferred:`), as with modelling2.

## How it works

**The structure** is a set of kinds of object. Each kind has:

- the classes of events it takes, each with its own key (one field, or several fields together);
- the classes it takes as *the objects they name*, which is a join (an assignment naming its courier);
- its state field, or none (then its states are its kinds of event).

The first structure is the one modelling2's greedy search finds.

**A step** picks one random move and applies it to the current structure. The moves are:

- another key for a class;
- a field added to a key, or dropped from one;
- a class put apart as a kind of its own;
- two kinds merged;
- a class moved to another kind;
- another state field;
- a join added or dropped;
- a class dropped (left unexplained), or a class taken back.

A key is proposed only when it has five values or more. Kinds merge, and a class moves to another kind, only when
their objects meet (the same values under their keys). Everything else (a key of six hosts, a number that restarts,
two kinds merged) is the energy's to judge.

**The energy** of a structure is its description length in bits per event (fewer is better). The window holds the
sample's newest 6,000 events, the same for every structure. It is projinfer's shared score of a structure
(`score.judge`, the one every strategy climbs: [MODELLING2.md](MODELLING2.md#the-score-every-strategy-climbs)): the
events coded together, which object each is about, its kind of event given the object's state, its values given the
object; each kind's prior; and each event breaking an invariant (a key of few values, a constant, records, objects
born twice, two of infer's lifecycles merged, kinds whose objects never meet) charged as unexplained and more. The
energy adds two things to that score:

- `violation-bits` for each object breaking its fit's constraints (born mid-life, born twice, moving after finished);
- `unexplained-bits` for each event no kind takes.

**The Metropolis rule**: a neighbour no worse is always taken. A worse one, by `dE` bits an event, is taken with
probability `exp(-dE / T)`. Hot, the walk explores and climbs out of a local best. Cold, it is a greedy search. At
`t-min` it rests: the annealer stops running, every goal is met, and nothing is spent.

**The temperature is a stock.** Each step cools it by the share `1 - cooling` (with the defaults, about 230 steps take
it from 0.2 to 0.002). When the fold finds families of events that are new or grown by a quarter, it reheats the
temperature to at least `reheat`. So does the drift checker when a written materialization drifts (the healer's CUSUM).
The walk then explores again from where it rested.

**Best so far.** The walk may accept a worse structure, but that structure is never written. The best structure seen
is kept. On every run it is held again against the current sample, beside infer's own structure; the best of them is
drafted. A kind of the best structure that infer also found is drafted exactly as modelling2 drafts it. Any other kind
is folded afresh (`infer.fold`: attributes, start and finished states), with the state field the walk chose.

**Example.** A desk's tickets are keyed by `(org, number)`, where the number restarts in each org. Say a step proposes
`number` alone as the key of `ticket.closed`. That merges four orgs' tickets into one object: the code of which
object, and of the values given the object, grows, so `dE > 0`. At `T = 0.2` the move might still be taken. Cooling
makes such moves rarer, and the best structure keeps `(org, number)`. Now say a step proposes `host` (three values) as
a key. It is never proposed: a key needs five values. A host of six values is proposed, and the energy charges every
ticket event under it as unexplained and more, since each host's "object" is opened again and again (born twice).

## How it differs from modelling2

| | modelling2 | modelling_annealing |
|---|---|---|
| Search | greedy: each class's key by tests against chance, classes joined by inclusion, one structure | infer's structure as the start, then a random walk over whole structures, scored by one energy |
| Knob | none | `temperature`, a stock with a goal; `seed`; `cooling`; `reheat` |
| When it searches | when a family is due (`keys-due`, block `key-finder`) | while the temperature is over `t-min` (block `annealer`); new data reheats it |
| What is written | every validated candidate of the search | the materializations of the best structure seen, then modelling2's validator and judge |
| Deterministic | yes | yes, given `seed` |

Known limits, as measured on the benchmark's synthetic cases (`research/materialization-inference/bench`,
`methods_annealing.py`):

- Before 2026-12-02 the energy treated a second kind of object named by the same id (a CI rollout named by its
  run's number) as steps of the first kind's objects, and could merge the two. The shared score now charges two of
  infer's lifecycles merged into one kind.
- The energy can take a field of few values that changes within objects (a host) as a state.
- Each run of the annealer repeats infer's pass over the sample before it walks.

## Going back

Change `use: modelling_annealing` back to `use: modelling2` or `use: modelling`. The materializations it wrote stay in
your model. Its state folder is left in place; delete it to start afresh.
