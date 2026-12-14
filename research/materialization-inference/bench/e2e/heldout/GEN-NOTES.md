# Generator notes

`python3 gen.py OUTDIR --seed N` writes `OUTDIR/s1..s3/{events.jsonl,truth.json}`. The order of the systems in
s1..s3 is shuffled by the seed. Each seed also changes the setpoints, periods, gains, lags, durations and load
shape. All source, event, field and enum names are seeded hash tokens; object ids are hashed too. `truth.json` has the
required keys plus a few extras: `system`, and per loop `output_field`, `sensor_spec` (a sensor the checks can read)
and `notes` (the exact law). The flags `--no-decoy` and `--off LOOP...` exist only for the self-checks.

## Systems and loops
**Compute cluster** (5.5–7 h). Jobs are submitted at a daily-peaked rate, queue, run on workers, then complete, fail
or are cancelled (the client times out). The admission gate can also reject them. Workers go through
requested → ready → (busy) → draining → removed, or crash. `job started` carries the worker id, and
`worker requested` carries the pool id. Disturbances are job arrivals, worker crashes and one zone fault that crashes
about half the workers.
- **autoscaler**: proportional, period 45–75 s. It senses the number of queued jobs, which is never reported and can
  only be counted from job states. Output: delta workers = k·(queued − sp). The decision record carries only the pool
  id and the delta (requirement a). Provisioning takes 200–300 s, so this is the long-lag loop (requirement e).
- **admission**: threshold with hysteresis, period 20–30 s, on the same queue count. While the gate is closed, new
  jobs get `job rejected`.
- Decoy: a rack temperature reading every 60 s, roughly 38 + 1.8·busy workers.

**Reservoir** (6–7.5 h). The level is driven by inflow (daily swing plus random storms), outflow through the gate,
and a spillway. Chlorine decays and leaves with the outflow. Readings are level every 60 s, flow every 15 s and
chlorine every 60 s.
- **level** (cascade outer, proportional, 240–300 s): senses the level reading. Output: flow setpoint
  = 3 + Kp·(level − sp).
- **flow** (cascade inner, INTEGRAL, 20–30 s): senses the flow reading. Output: gate += Ki·(sp − flow)·dt, where sp
  comes from the outer loop. `gate moved` follows 4–9 s later.
- **chlorine** (one-sided deadband, 90–120 s): dose = Kd·(sp − cl) only when sp − cl > 0.1. `dose injected` follows
  20–40 s later.
- Decoy: a vibration reading every 60 s, which follows release flow and storms.
- Disturbances: storm onset and storm cleared.

**Support desk** (7–8 h). Tickets arrive at a two-humped daily rate. They go open → assigned (carries the agent id)
→ resolved or escalated, or are abandoned while waiting. If an agent leaves sick mid-ticket, the ticket is requeued.
Agents go called → clocked in → on break / busy → sent home → clocked out. An agent can also leave early (a
disturbance).
- **supervisor** (person with slips): period 540–720 s, jittered ±30%. It senses the backlog of open tickets, which
  is a state count and is logged. It calls in agents, who arrive after about 8–12 min of travel, or sends one home.
  With p = 0.3 it slips: half of the time it takes no action, half of the time a random one.
- **breaks** (threshold, 150–180 s): senses the number of available agents. It sends one agent on break when
  idle ≥ 3–4, and recalls one when nobody is idle and 3 or more tickets are waiting.
- Decoy: a planner "staffing forecast" record every 900 s, which looks like a decision (it has a recommended
  number) and tracks the arrival rate.

That is 7 loops in total.

## Checks (all run for seeds 1, 2 and 3)
- `check.py DIR`: rebuilds each sensed level from the record alone, using the materializations or readings. Per loop it
  reports the number of decisions and distinct outputs, the valve events and the median delay from a decision to the
  next valve event, the level against the setpoint, and corr(level, output). The correlation is positive for the
  sign +1 loops and for the integral loop's gate. Every loop fires and its valves respond. Lifecycle end states are
  populated. Event counts are 3,000–7,300 per system.
- `ablate.py SEED`, decoys: dropping the decoy records (`--no-decoy`) leaves every other record byte-identical in all
  9 systems, so the decoys cause nothing. Each decoy uses its own random-number stream and is never read.
- `ablate.py SEED`, loops: switching a loop off (`--off`) makes its level drift.
  - Supervisor off: the backlog mean rises from about 6 to 18–28.
  - Autoscaler off: the queue rises from about 7 to 11–13.
  - Admission off: the maximum queue rises from about 24 to 32–39.
  - Level off: the level error doubles or triples.
  - Chlorine off: chlorine decays from about 1.36 to about 0.8.
  - Flow off: the gate freezes, so the flow stops following the outer loop's setpoint.
  - Breaks off: the idle count rises.
