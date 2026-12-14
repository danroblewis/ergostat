# modelling_genetic: materializations chosen by a genetic algorithm, its diversity held by a loop

`modelling_genetic` infers materializations from the raw event record with programs only (no AI, no money), as
[modelling2](MODELLING2.md) does, from the same parts (`numbers/projinfer`: the fold into counters and a bounded sample,
the field profiles, the key search tested against chance, the drafts, the held-out Bayesian score, the judge, the
healer). The difference is how it **chooses**: modelling2 validates each candidate on its own (its variant of fewest
bits that passes); modelling_genetic keeps a **population of whole structures** (every candidate's choice at once) and
breeds it, and a **second loop holds the population's diversity** by stepping the mutation size. It is used **instead
of** `modelling` or `modelling2`, never beside either (`check` refuses: `two-modellings`).

## Switching

```yaml
uses:
  modelling:
    use: modelling_genetic
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

Remove the settings only `modelling` takes (`check` names them). It takes modelling2's settings (`accept`, `fitness`
0.95, `coverage` 0.05, `backfill` 100000, `ignore-events` [], `every` 10s; see [MODELLING2.md](MODELLING2.md)) and
these:

| Setting | Default | What it does |
|---|---|---|
| `population` | 16 | structures in the population each generation (4 to 64) |
| `seed` | 0 | the search's seed: the same record and seed give the same generations |
| `settle` | 3 | generations the champion must hold unchanged, every option it chooses (and every option of every candidate) evaluated, before its choices are the candidates' |
| `evals` | 12 | options evaluated at most a generation (each a draft compiled, folded over the sample and scored; kept, never redone while its text is the same) |
| `diversity` | 0.25 | the diversity setpoint: the mean share of choices two members make differently |
| `deadband` | 0.08 | how far diversity may stray before the controller acts |
| `gain` | 2.0 | the controller's integral gain on ln of the mutation size |

Its state is its own, `<state>/modelling_genetic/infer.db` (modelling2's is never read or written). Switching back:
change the `use:` line; written materializations stay as any materialization does.

## What you will see

- **The same pages as modelling2**: `/ergostat.candidate` (each candidate's states; a validated one says `variant`,
  `bits_saved`, `by: breeder`; one turned away says why: "the genetic search's champion structure leaves it out (its
  best option +N bits)", short of fitness, a duplicate), `/ergostat.key`, `/ergostat.field`, `/ergostat.unexplained`,
  the Inbox under `accept: owner`, and each written materialization in your `ergostat.yaml` stamped `# inferred:`.
- **The modelling system's diagrams** (Dynamics, Blocks): modelling2's stocks, flows and goals, and
  - the stock **`mutation-size`** (the chance each choice of a child is mutated, the controller's stock), with the flows
    `mutation-raised` and `mutation-lowered`;
  - the auxiliaries **`diversity`** (measured each generation) and **`champion-bits`** (what the champion saves on
    held-out events, less its penalties);
  - the goal **`diverse`**: diversity `== 0.25` within `0.08`;
  - the blocks **`breeder`** (program: breeds generations while candidates wait, goal `candidates-checked`; it takes the
    place of modelling2's validator) and **`diversity-controller`** (program: steps the mutation size while `diverse`
    is off), beside modelling2's profiler, key finder, candidate finder, writer, drift checker and judge.

## How it works

**The options.** The key finder runs modelling2's search and gives every draft more options than modelling2 tries:
its variants (in full; its states its kinds of event; without states; its main kind alone), the same drafted under
each other field that passed the key test for its main kind (`full@k1`, `nostate@k1`, ... up to two), and, for an
inferred group the search split into parts (a CI run and the rollout named by its id), the **whole** as a candidate
beside its parts (`NAME-whole`).

**A structure** is one choice for every candidate: `off` or one of its options. Its **score** is the bits its chosen
options save on the sample's held-out events (each fitted on the sample's earlier half, scored on the later: prior plus
code against the same events left raw), plus a bit for each event it takes with a key (coverage), less its
**invariant penalties** (each violation, fitness short of the setting, broken constraints such as objects born twice).
Two chosen options taking the same events with the same keys are one materialization twice: the better counts, the other
costs 16 bits. So a structure that takes both the whole and its parts, or one kind under two keys, loses.

**A generation**: every member scored from the table of evaluations (at most `evals` new ones a generation: the options
the fittest members choose first, then those not yet seen), ranked; the best two kept as they are (elitism: the best
never gets worse); children of two parents from the better half, taking each group of event families whole from one
parent or the other (crossover), each choice then mutated with chance `mutation-size`. The champion is the best member.
When it has held `settle` generations with every option evaluated, its choices become the candidates': validated (and
written through the judge as `accept` allows) or turned away. When the record brings new candidates, the population is
carried over (each keeps its choices; the new genes get their first option, or a random one) and a quarter of it is
replaced by **immigrants** (random structures).

**The diversity loop.** Diversity is the mean share of choices two members make differently. Selection drains it;
when it falls under 0.17 (setpoint 0.25 less the deadband) the population is collapsing onto one structure, and the
diversity controller raises the mutation size, `ln rate += gain x (0.25 - diversity)`, once a generation; above 0.33
the population is wandering, and it lowers it. The rate stays within 0.02 and 0.6.

**An example.** A record of orders (created, paid, shipped) and CI runs with the rollouts named by their run's number.
modelling2's search splits the run group into runs and rollouts and drafts each, plus orders; modelling_genetic adds
`run-whole`, and an option keying orders by `customer` (which passed the key test, less consistently). The founders
include modelling2's first choices and random structures. A structure with `run-whole` and the two parts scores 16
bits less than the same without the whole; keying orders by customer merges orders (a broken constraint, penalized);
so both die out, and the champion (orders in full, runs and rollouts apart) holds for three generations and is
written. On the bench's `mix` case (below) diversity fell from 0.73 in the first generation to about 0.2 by the
tenth, and the controller then held it between 0.16 and 0.32, the mutation size moving between 0.024 and 0.067.

**How it differs from modelling2.** modelling2 decides each candidate alone, in a fixed order of variants, and rejects
duplicates afterwards; modelling_genetic decides all of them together, with more options (other keys, the joined
wholes), and the duplicate rule inside the score. It costs more evaluations (every option of every candidate is held to
the sample once before it settles) and writes nothing until its champion settles.

On the bench (`research/materialization-inference/bench/methods_genetic.py`, `run(events, apply_to, budget_s, seed, curve)`:
an anytime curve of seconds, evaluations and the champion's bits each generation), on the small synthetic `mix` case
(18 kinds), with names, the whole record: modelling2 found 18 of 18 kinds (13 keys right, event F1 0.93) in 13 s;
modelling_genetic 17 of 18 (14 keys right, event F1 0.93) in 17 s, settled within a 40 s budget.
