# Ramp setpoints: a stock that must reach its level by a date

Status: **proposal for the owner (2026-12-06); not built.** From the at-work comment-ledger pilot and the panel's
use case 4, package readiness (index: [at-work.md](at-work.md)).

## The job

"All agreed comments applied by the 15th." Today's goal `hold: "<= 0"` on agreed-unapplied is off from the first
comment until the last is applied, and it says nothing useful in between. What the owner needs to know each morning is
whether the stock is coming down fast enough to reach 0 by the date. That is a **ramp** setpoint. Said as rates:
**needed rate ≤ measured rate**, where the needed rate is what is left divided by the time left, and the measured rate
is the stock's outflow over a recent window.

## The gap

- A goal's setpoint is a constant (`hold:`, `ergostat/spec/compile.py` `GOAL_KEYS`). There is no setpoint that is a
  function of time, and no due date.
- In the pilot, the ramp was written by hand: a sensor script (`ramp.py`) and an equation auxiliary. `check` then
  reported the goal as `cannot close: none of its sensors measures open-over-ramp itself` (`ergostat/model.py`, loop
  gaps). That is true of the hand-written form, and it shows the goal is fighting the model instead of being part of
  it.
- `stall: {within: ...}` is wall-clock time, so a ramp cannot be benched on a compressed or replayed world either.

## Design

A due date on a goal over a stock:

```yaml
goals:
  applied-by-the-15th:
    stock: agreed-unapplied
    hold: "<= 0"
    by: 2027-01-15T17:00      # or by: {variable: due}, a date the owner can move
    from: 2026-12-08          # the ramp's start; default: when by: was set
    rate-over: 3d             # the window the measured outflow is averaged over
```

- The setpoint becomes the straight line from the stock's level at `from:` down to the `hold:` level at `by:`. The goal
  is off while the stock is above the line plus its `tolerance:`.
- Two readings are derived and stored as metrics, never as events: `needed_rate` (what is left over the time left) and
  `measured_rate` (the stock's outflow over `rate-over:`). The goal's status sentence says them in words: "needs 4.1 a
  day, doing 2.6 a day: misses by 6 d at this rate".
- A stock with inflow (new comments arriving) is handled honestly. The ramp is on the level, so new inflow raises the
  needed rate. The residual shows when the inflow was not expected.
- Moving `by:` is a model change (or a `variable:` the owner sets), and it is recorded, so "the due date moved earlier"
  shows as a disturbance at that time.
- Time: `by:` is read on the run's clock (the replay or world clock when there is one), the same clock stall rules
  should use. This proposal needs that clock, and asks for it.
- Pages: the goal's time chart draws the ramp as the setpoint line (C3 already draws a setpoint; it becomes a line
  with a slope), and the stat tile shows needed against measured. It needs no new component.
- `check`: a ramp goal is closable when a loop drains its stock. Its gap analysis is the same as for `hold:`.

## Alternatives

- **The hand-written sensor and auxiliary** (as the pilot did). It works, but `check` cannot see the intent and calls
  it unclosable.
- **Forecasts** ([forecasts-and-promises.md](forecasts-and-promises.md)): an ETA against the date. That is the same
  question from the other side. A ramp is simpler, and it is what a project manager draws. The two should agree, and
  the page can show the ETA beside the ramp.
- **A `per: item` age goal** ("no comment older than 10 d"). Useful too, but it does not say "by the 15th".

## What it would make worse

- A goal that is "on" while the stock is still large can read as "fine" to someone who misses the date. The status
  sentence must say the date and what is left.
- The rate window is a knob. Too short makes the goal flap, too long hides a stall. `stall:` still catches a stop in
  outflow.
- Straight-line ramps ignore known lumps, such as a meeting that will decide 30 comments at once. That is accepted:
  the residual names it.
