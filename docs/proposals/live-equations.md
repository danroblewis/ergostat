# Live equations (F2)

*2026-12-02. Built: `ergostat/spec/livedyn.py`, called once a pass from `Engine.evaluate` (`Engine.live_equations`).*

Before this, an `equation:` on a flow or an auxiliary was worked out only by the replay, the projection and the
simulations (`numbers/simulate.py`). The running engine knew a part only by a sensor's reading or a block's output, so
a goal on an equation-only auxiliary could not be judged (`unjudgeable-goal`), and everything continuous (a SMOOTH of
fitness, a temperature cooling, a gain decaying) had to be faked with folds, fold functions or SQL windows.

## What is live

- **Equations.** Every flow and auxiliary with an `equation:` whose parameters all have values, and which no sensor
  reads (and, for an auxiliary, no block sets). Its value is a signal like a reading (`auxiliary.NAME`, `flow.NAME`),
  so a goal on it is judged, a built-in block reads it, `${aux.NAME}` and `:aux_NAME` read it.
- **Stocks.** Every stock with no sensor whose flows all have a value (an equation, a sensor, a declared `rate:`) is
  integrated live from its flows, starting from its `initial:` (else 0). A remote's stock is not (it is read there).
- An equation that reads a part with no value yet (a sensor not read yet) is not shown, and a stock whose flow has no
  value is held still, not integrated as though the flow were 0.

## The step

Wall-clock time, in hours (the model's time, as everywhere: a parameter written `30s` is 30 seconds). Each pass (at
least every second, `TICK`) moves the live state on by the time since the last pass, with the replay's arithmetic
(`Stepper`): substeps a quarter of the fastest time constant at the operating point (at most `MAX_SUBSTEPS`, past that
a stock's own drain is settled implicitly), a delay faster than the step stepped within it. Inputs (readings, blocks'
outputs) are held over the step. Delays (`SMOOTH`, `SMOOTH3`, `DELAY1`, `DELAY3`) keep their hidden stocks from pass to
pass and start in equilibrium with their input.

A model whose time is not the clock (an iteration, an epoch) writes the rate per hour of what it counts, or reads a
sensor of it; a SMOOTH over iterations is a block (`filter`, stepped `each:` reading), not an equation.

## Kept, and across a restart

Each live value is written to the metrics store as `live/KIND.NAME` (`live/stock.temperature`) when it moves by more
than 1% or, moving less, every 15 s. A live stock resumes from its newest row after a restart (delays start again in
equilibrium); a model swap carries the stocks' values on. The status page reads `live/...` for a part with no sensor.

## With sensors, and with the replay

A sensor's reading always wins: a part with a sensor is what was read, never the equation's value, and the replay
(`numbers/residuals.py`) still judges the equation against that reading. The replay and projection read sensors'
series only, never `live/...`, so a live value is never taken as evidence for the equation it came from. The observer's
estimate of a sensed stock (`observe: true`, SPEC §9.6) is unchanged: it steps its own copy of the equations.

## Check

`unjudgeable-goal` is no longer said of a goal whose part is live (`livedyn.live_parts`).
