# modelling3 on a render farm, live

A render farm simulated second by second (`farm_stream.py`), and nothing in the model but `use: modelling3`
(docs/MODELLING3.md): watch it find the materialization, then the stocks and flows, then the dispatcher's control loop, and
draft each into the model through ergostat's judge. Programs only: no AI, no money.

```sh
cd examples/modelling3-farm
ergostat run --foreground          # then open the page it prints
```

It keeps its record and state in your ergostat home (`ERGOSTAT_HOME=/tmp/farm-home ergostat run --foreground` keeps it
apart), and it writes what it learns into this folder's `ergostat.yaml` (`accept: all`): `git checkout ergostat.yaml`
starts afresh (with a fresh home).

Or replayed, without waiting: `python3 farm_stream.py --record 60 > /tmp/farm.jsonl`, then `ergostat run --replay
/tmp/farm.jsonl` on a copy of this folder, with its own home and VictoriaMetrics (docs/DEVELOPMENT.md, *Replaying a
recording*). The hour replays in about six minutes and writes the same model a live hour does: replayed from a live
hour's own recording (2026-12-03), it wrote the materialization at 5 minutes, both stocks at 16, the dispatcher's loop at 41
and the electricity price's records at 50, against 5, 16, 41 and 48 live.

## The system

Render jobs are **submitted** about four a minute (more than the 20 slots can take at the peak, far fewer in the trough), more and fewer over a 40-minute cycle: a disturbance nothing here
controls. They wait in the **backlog**. Every minute a **dispatcher** admits jobs from the backlog, oldest first, up to
20 rendering, and records its decision (`dispatch.decision`: its limit, how many it saw rendering, how many it
admitted); each admitted job is **started** at once. A job **renders** for about six minutes, then is rendered (or,
one in fifty, fails). A job waiting over a quarter of an hour may be **cancelled**. The electricity price is a decoy: it
moves in a cycle and causes nothing.

## What modelling3 should find

The truth is `truth.json` beside this file. In words:

- **one materialization**, the job (keyed by its id): submitted, started, then rendered, failed or cancelled;
- **two stocks**: the backlog (jobs submitted) and rendering (jobs started); rendered, failed and cancelled are clouds;
- **five flows**: submitted (in, a disturbance), admitted (backlog to rendering: the dispatcher's valve), rendered and
  failed (out of rendering), cancelled (out of the backlog);
- **one balancing loop**: the dispatcher senses rendering and fills it to **20** (it admits more the fewer are
  rendering), deciding every minute, a program by how regularly it decides; drawn as an external block (ergostat
  observes it, never runs it) on a goal `>= 20`, acting through the admit flow;
- **no loop on the electricity price.**

## How long

Measured live on the host (2026-12-03, an hour each, `--speed` as in the column; minutes from the first event), before
(main at a7c1b8a1b) and after the judge's conservation test, dyninfer's thresholds on the record's own clock and the
loop fitted on the decisions the backlog did not cap:

| what | speed 1 before | speed 1 after | speed 4 before | speed 4 after | speed 10 before | speed 10 after |
|---|---:|---:|---:|---:|---:|---:|
| the job materialization written | 5 | 5 | 1.4 | 1.4 | 0.5 | 0.6 |
| the first stock written | 16 (rendering) | 16 (both) | 15 (rendering) | 12 (both) | none in the hour | 11 (both) |
| both stocks written | none in the hour | 16 | 29 | 12 | none in the hour | 11 |
| the dispatcher's loop proposed | 17 | 17 | none in the hour | 13 | none in the hour | 12 |
| the loop written (a program) | none in the hour | 39 | none in the hour | none in the hour | none in the hour | none in the hour |

At speed 1 the loop was written at 39 minutes: fitted as 20 less rendering (a setpoint of 20), its 13 decisions held
out that the backlog did not cap followed rendering with a skill of 0.97 (the trough's empty backlog caps the rest, so
it waits for 12 it did not). That run wrote its goal `<= 20`: the direction was read off the action dyninfer
chose (the level the dispatcher's records carry, read before 20 of them make it a reading); it is now read off the
fitted line, and a loop waits until 8 of its decisions were not capped (`>= 20`). At speeds 4 and 10 it is fitted as well (a held-out skill of 0.99 on the farm's record)
but turned down live: the job materialization modelling2 drafts never takes `job.failed` (one job in fifty fails, none
before it is drafted), so every failed job stays rendering, the stock creeps above what the dispatcher sees (23 to 28
against its 15 to 20 at speed 10), and held out its decisions follow the stock badly. Under `accept: owner` (leave
`accept: all` out) each change waits for you in the Inbox instead.

While it works, the header may say a goal is stuck: `events-covered` is modelling2's, and the dispatcher's decisions
and the electricity price are records and readings, not objects, so part of the record stays unexplained. That is
expected here.

## Where to look

- **`/ergostat.structure`**: everything modelling3 found: found, waiting (for what it stands on), proposed, written,
  or unexpressed (and why);
- **Diagrams, Dynamics** (`/diagrams?view=dynamics`): the stocks and flows as written, and the loop through the
  admit flow with its goal `>= 20`;
- **Diagrams, Blocks** (`/diagrams?view=blocks`): the loop as a block diagram: r, the comparator, the dispatcher
  (external, program), the admit flow, the rendering stock, its sensor fed back;
- **the Inbox** (`/inbox`) and the model changes (`/ergostat.model-change`): each change, its diff, and the judge's
  verdict;
- **`/ergostat.candidate`**: the materializations modelling2's steps drafted.

`ergostat.yaml` itself shows each part modelling3 wrote, marked `inferred: ergostat.model-change/ID`.
