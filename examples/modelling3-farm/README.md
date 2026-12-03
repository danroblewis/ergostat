# modelling3 on a render farm, live

A render farm simulated second by second (`farm_stream.py`), and nothing in the model but `use: modelling3`
(docs/MODELLING3.md): watch it find the projection, then the stocks and flows, then the dispatcher's control loop, and
draft each into the model through ergostat's judge. Programs only: no AI, no money.

```sh
cd examples/modelling3-farm
ergostat run --foreground          # then open the page it prints
```

It keeps its record and state in your ergostat home (`ERGOSTAT_HOME=/tmp/farm-home ergostat run --foreground` keeps it
apart), and it writes what it learns into this folder's `ergostat.yaml` (`accept: all`): `git checkout ergostat.yaml`
starts afresh (with a fresh home).

## The system

Render jobs are **submitted** about four a minute (more than the 20 slots can take at the peak, far fewer in the trough), more and fewer over a 40-minute cycle: a disturbance nothing here
controls. They wait in the **backlog**. Every minute a **dispatcher** admits jobs from the backlog, oldest first, up to
20 rendering, and records its decision (`dispatch.decision`: its limit, how many it saw rendering, how many it
admitted); each admitted job is **started** at once. A job **renders** for about six minutes, then is rendered (or,
one in fifty, fails). A job waiting over a quarter of an hour may be **cancelled**. The electricity price is a decoy: it
moves in a cycle and causes nothing.

## What modelling3 should find

The truth is `truth.json` beside this file. In words:

- **one projection**, the job (keyed by its id): submitted, started, then rendered, failed or cancelled;
- **two stocks**: the backlog (jobs submitted) and rendering (jobs started); rendered, failed and cancelled are clouds;
- **five flows**: submitted (in, a disturbance), admitted (backlog to rendering: the dispatcher's valve), rendered and
  failed (out of rendering), cancelled (out of the backlog);
- **one balancing loop**: the dispatcher senses rendering and fills it to **20** (it admits more the fewer are
  rendering), deciding every minute, a program by how regularly it decides; drawn as an external block (ergostat
  observes it, never runs it) on a goal `>= 20`, acting through the admit flow;
- **no loop on the electricity price.**

## How long

Measured once (2026-12-03, in the dev container, its first 45 minutes), from the first event:

| after | what |
|---|---|
| 5 minutes | the job projection drafted, judged on the events it takes, and written (`/ergostat.candidate`, then `/job`) |
| 6 minutes | rendering found as a stock and proposed (`/ergostat.structure`); the backlog is not a stock yet: jobs wait under a minute until the arrivals' peak builds one |
| 13 minutes | the backlog found too: a second draft with both stocks |
| 16 minutes | the rendering stock written, once the judge had held it out for ten minutes |
| 10 to 45 minutes | the dispatcher's loop found, waiting for the backlog's stock and the admit flow it acts through |

From there (not reached in those 45 minutes; expect an hour to an hour and a half in all): the backlog's stock and
the admit flow written after their own ten minutes held out, then the loop proposed and written once 12 of the
dispatcher's decisions after it follow rendering as its fit said. A change the judge cannot tell from persistence (a
stock that barely moves in its ten minutes) waits longer; under `accept: owner` (leave `accept: all` out) each waits
for you in the Inbox instead.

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
- **`/ergostat.candidate`**: the projections modelling2's steps drafted.

`ergostat.yaml` itself shows each part modelling3 wrote, marked `inferred: ergostat.model-change/ID`.
