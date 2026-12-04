# Designing a loop step by step: the stockroom (a process with a long lag)

A prototype, built ahead of approval at the owner's instruction of 2026-12-04
([the proposal](../../docs/proposals/designing-loops-step-by-step.md), round 3). The second worked example, beside
[the review desk](../loop-design/README.md): a different process, where each part added plainly helps. Nothing here
changes the model or the world: a loop design is a drawing with a simulator, and it costs nothing (no AI is used).

The model (`ergostat.yaml`) is a stockroom. Items are taken off the shelves (`taken`, about 10 an hour: the demand, the
disturbance). The buyer (a person, the valve) orders (`ordered`), and what is ordered waits in the **supply line**
(`on-order`) until it arrives (`received = on-order / lead-time`, a lead time of 3 hours: a first-order lag). The goal
`in-stock` keeps at least 30 on the shelves (`on-hand >= 30`, tolerance 2). The lag is what makes it hard: an order
placed now is on the shelves hours later, so a controller that looks only at the shelves orders too late and then too
much.

## Tonight, in a terminal

From the repository's folder (a home and a VictoriaMetrics of its own, never your real `~/.ergostat`, never the one at
127.0.0.1:8428):

```sh
LD=$(mktemp -d) && cp -R examples/loop-design-stockroom "$LD/ex"
free() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
VM_PORT=$(free) && WEB_PORT=$(free)
victoria-metrics -storageDataPath="$LD/vm" -httpListenAddr=127.0.0.1:$VM_PORT > "$LD/vm.log" 2>&1 &
export ERGOSTAT_HOME="$LD/home" ERGOSTAT_METRICS_URL=http://127.0.0.1:$VM_PORT
cd "$LD/ex"
```

## The walk: primitive, PI, cascade, feedforward

```sh
ergostat loop-design new restock --goal in-stock             # 0: restock (Kp) → buyer → on-order (the line) → received → on-hand
ergostat loop-design step restock add-integral restock       # 1: PI: integral action beside Kp
ergostat loop-design step restock add-cascade on=process     # 2: a cascade on the supply line: an inner loop holds on-order
ergostat loop-design step restock tune restock-i.gain=1      # 3: the outer integral twice as strong
ergostat loop-design step restock add-feedforward from=taken # 4: demand × the lead time into the inner setpoint
ergostat loop-design play restock                            # every step in words, each with a sketch of the shelves
```

What it said, run on 2026-12-04 (the prototype's own numbers):

```
restock: step 0: the canonical loop for in-stock: a controller, a valve, the process, a sensor
  now: missed 62% of the test (under its floor); settles 14 items under its floor; does not settle before the load comes
  · the valve fills on-order, the supply line, which reaches on-hand through its own flow (the process has a lag)
restock: step 1: added integral action to restock (restock-i): integral time 20m (0.5 a reading), within [0, 30]
  mixed: missed 24% of the test (under its floor); settles 4.9 items under its floor, but does not recover
restock: step 2: added a cascade on the process: an inner loop holds on-order at the level restock-sum sets (on-order-held, by on-order-ctl, gain 1)
  mixed: missed 22% of the test (under its floor); settles at once, but settles 8.5 items under its floor; peaks 6.9 items past its band
restock: step 3: strengthened restock's integral action ×2 (restock-i: 0.5 → 1 items an hour more or less a reading, per item off)
  better: missed 11% of the test (under its floor); settles 5 items under its floor; peaks 3 items past its band
restock: step 4: added a feedforward from taken (measured): 3 × taken added to what on-order-wanted asks, the inner loop setpoint (taken-ff)
  better: missed 0% of the test (under its floor); settles within its band; holds through the load
```

| step | move | verdict | missed | what the plot shows (3b Every step) |
|---|---|---|---|---|
| 0 | the canonical loop (P on the shelves) | | 62% | after the floor is raised to 42 at 3h the shelves sag and stay about 14 under it until demand drops back at 9h: P leaves an offset, and the lag makes it slow |
| 1 | add-integral restock (PI) | mixed | 24% | the offset goes, but the integral keeps ordering while the orders are still on their way: the shelves overshoot to 58 (a rebound of 105%), the bullwhip |
| 2 | add-cascade on=process | mixed | 22% | the inner loop sees the supply line at once, so the orders already on their way are counted: no rebound (105% → 0), the shelves rise smoothly to the floor |
| 3 | tune restock-i.gain=1 | better | 11% | the outer loop, no longer fooled by the lag, can be twice as strong: half the time missed |
| 4 | add-feedforward from=taken | better | 0% | demand × the lead time is what the line must hold to pass demand on; when demand doubles at 6h the line is raised before the shelves feel it: never under the floor |

*Mixed* at steps 1 and 2 is the verdict being honest: PI takes the offset away but overshoots; the cascade takes the
overshoot away but its inner P leaves the supply line a little short until the outer integral is strengthened (3).

**Read the last chart with care.** The goal is a floor: on-hand at or above 30 is met, however high. When demand drops
back at 9h, the line still holds what the doubled demand needed and the shelves fill to 77 by the end of the test, and
nothing in this goal says that is too many. A goal with a ceiling too (a band) would judge it; that is another goal,
and so another epoch.

## The same on the page, hands-on

```sh
ergostat run --foreground --port $WEB_PORT
# http://127.0.0.1:$WEB_PORT/item/ergostat.loop-design/restock
```

- **1 The loop** draws the supply line as the textbook does: the inner frame holds the inner controller (`on-order-ctl`,
  Kp), its Σ adding what the line passes on (`received`, measured), the buyer, and the line itself as
  `1/(s + 1/T)` (a stock that empties over T); after the frame, `received` as its gain `1/T`, the shelves' summer with
  `taken` (d) from above, and the shelves `1/s`.
- **Type a move** in *4 What you could do next* (`add-cascade on=process`, `tune restock.gain=4`, `remove restock-i`):
  completion offers the move names, then the blocks and parts (Tab takes the first); the move is tried at once, first
  in the table with its verdict and **Make**, and the whole page is drawn as the design would be after it: the loop
  with the part added, the scores against now, the test over now (now in the lighter ink), the last pane of *3b*.
  Nothing is recorded until **Make**; Escape or Clear lets it go.
- **Click a block** in 1: *1b Its numbers* lists its numbers in small fields; change one (restock's gain 2 → 4) and the
  page is drawn as it would be, the same preview; *4* lists that block's moves, its removal among them (or why not:
  the valve, a cascade's inner controller).

## What is new in round 3, beside this example

- `add-cascade on=process`: an inner loop on the stock between the valve and the process (the supply line). The outer
  chain sets how much should be in the line (at rest, its level now, plus what the outer chain asks); the inner
  controller orders to hold it there, plus what the line passes on (measured), so it settles at its setpoint.
- `add-feedforward` into such a cascade: the disturbance × the line's lag T (its default gain), less the at-rest level
  it replaces.
- `add-anti-windup [INTEGRAL] mode=clamp|back`: see the review desk's README. The stockroom's buyer orders from outside
  (no stock it takes from), so nothing saturates it but its own limit, which the integral's `limits` already clamp;
  `next` does not offer it here.
- `ergostat check` says `extreme-conditions` of `taken` here: demand is a rate that would go on with the shelves
  empty. The test's simulation stops a drain at an empty stock (Sterman's first extreme condition), so the walk is not
  changed by it.
