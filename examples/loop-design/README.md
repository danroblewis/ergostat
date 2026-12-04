# Designing a loop step by step: the review desk

A prototype, built ahead of approval at the owner's instruction of 2026-12-04
([the proposal](../../docs/proposals/designing-loops-step-by-step.md)). Nothing here changes the model or the world: a
loop design is a drawing with a simulator. It costs nothing: no AI is used.

The model (`ergostat.yaml`) is a review desk: items arrive (`arrivals`, about 4 an hour), wait in `queue`, and are
reviewed (`served`) by the reviewers, who are people. The goal `queue-short` keeps the queue at 10 or under. A second
loop keeps a `backlog` at 5 or under, through a limit (`lim`, at most 3 an hour) and a 15-minute wait (`dl`).

## Tonight, in a terminal

Copy the example, start a VictoriaMetrics of its own, and point ergostat at a home of its own (never your real one):

```sh
cp -R examples/loop-design /tmp/ld && cd /tmp/ld
victoria-metrics -storageDataPath=/tmp/ld-vm -httpListenAddr=127.0.0.1:18432 &
export ERGOSTAT_HOME=/tmp/ld-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18432
```

Then design the queue's loop:

```sh
ergostat loop-design new tonight --goal queue-short     # step 0: the canonical loop (controller, valve, process, sensor)
ergostat loop-design next tonight                        # every move that applies, each already tried on the test
ergostat loop-design step tonight tune desk.gain=8       # one step: tried, judged against the step before, recorded
ergostat loop-design step tonight dead-time reviewer=15m # a truth of the world: the reviewers take 15 minutes to start
ergostat loop-design step tonight tune-simc              # SIMC's gain for that dead time
ergostat loop-design step tonight add-integral desk      # integral action: removes the offset P leaves
ergostat loop-design show tonight                        # the scores now and the step before, a sketch, every step
ergostat loop-design play tonight                        # every step so far, in words, each with a sketch of the queue
ergostat loop-design auto tonight --steps 3              # ergostat's program designer: the best design move, while one is better
ergostat loop-design back tonight 1                      # the design as at step 1, as a new step (nothing is deleted)
ergostat loop-design adopt tonight --print               # the blocks to paste into the model, if you like it (nothing is written)
```

What you will see after `step`: one line for the step, its verdict against the step before (*better*, *worse*,
*mixed*, *the same*, or *the test got harder* for a truth of the world), its scores in words, and the notes:

```
tonight: step 1: raised desk's gain from 2 to 8 (by the owner (person))
  better: over its ceiling 75% of the test; settles within its band; settles in 20m
  now: over its ceiling 75% of the test; settles within its band; settles in 20m; never swings
  · reviewer (a person): the test assumes it does what it is told at once, at the rate it is told; ...
```

Then reduce the backlog's own loop to its most primitive form, and put it back one part at a time:

```sh
ergostat loop-design new backlog --goal backlog-low --reduce   # step 0: pctl → clerk; the limit and the wait left out
ergostat loop-design expand backlog                             # step 1: the limit back (at most 3 an hour)
ergostat loop-design expand backlog                             # step 2: the 15-minute wait back
```

Each design is also a file you can read and edit: `loop-designs/tonight.loop-design.yaml` (ordinary model YAML under
`loop-design:`, plus `test:` and `reality:`). After editing it, `ergostat loop-design step tonight edit` records it.

## The page

```sh
ergostat run --foreground --port 18791
```

- **Every loop design:** http://127.0.0.1:18791/ergostat.loop-design
- **One design:** http://127.0.0.1:18791/item/ergostat.loop-design/tonight

From top to bottom: the design's head (its goal, its newest step, who made it, the verdict); **1 The loop** as a block
diagram; **2 How good it is**, each score in words beside the step before; **3 What it does on the test**: y and the
setpoint r, the error e and the command u over the test's 12 hours, the step before in a lighter line, the test's
moments marked (the ceiling lowered at 3h, arrivals doubled at 6h, back at 9h); **4 What you could do next**, each
move already tried, with a **Make** button that records it as your step; **5 The steps**, newest first (a click on a
step redraws the whole page as the design was then: the *Step* variable); **6 The design at this step**, its YAML; and,
folded, its stocks and flows.

## What the numbers mean

- **the test**: 12 hours, a controller pass every 5 minutes; the ceiling lowered from 10 to 6 at 3h (can it follow?),
  arrivals doubled at 6h (can it hold?) and back at 9h. Every step is tried on the same test, so steps compare.
- **missed**: the share of the test the goal is off, as the engine judges it (off once past 10 by more than its
  tolerance of 1, until back to 10 or under).
- **offset**: how far over the ceiling it settles, just before each change of the test. A proportional controller
  alone leaves one under a steady load (it settles at r + d/Kp: 10 + 4/2 = 12 with a gain of 2); integral action
  removes it.
- **settles in**, **rebound**: after the ceiling is lowered, how long until within the band for good, and how far it
  comes back over. **peak**, **recovers in**: the same after the arrivals double.
- **swings**: turns bigger than the tolerance; *keeps swinging* when they last to the end (a gain too high for the dead
  time: Kθ past about π/2).
- **effort**: how much the command moves in all; the order's last word, never what makes a step worse.
- **epoch**: a truth of the world (`dead-time`, `most`, `ramp`, `sensor-lag`, `noise`) makes the test harder and starts
  a new epoch; steps are compared only within one.

**The valve is an assumption.** The reviewers are people: the engine only tells them a rate (as `ERGOSTAT_COMMAND`).
The test assumes they review at once, at the rate they are told. `reality:` makes that harder (they start 15 minutes
late; they do at most 9 an hour; they change pace slowly). The page, the CLI and every run's notes say so.

## An AI agent designing

`AGENT.md` is a brief for an AI agent designing through ergostat's MCP tools (`loop_design_new`, `loop_design_next`,
`loop_design_step`, `loop_design_show`, `loop_design_play`). Its steps are recorded as an AI agent's, with its rung.
