# A live run on a world's clock

Status: **a proposal for the owner (2026-12-06); not built.** From pilot B (pull-request side tasks on a simulated
GitHub, 2026-12-06), and named by [ramp-setpoints.md](ramp-setpoints.md) and [at-work.md](at-work.md) as needed.

## The job

A bench of a loop over days of work (a PR's 25-hour review, a comment ledger's weeks) runs its world compressed: the
pilot's world ran 10 virtual seconds a real second while an agent worked and 600 while none did. Ergostat ran beside it
on the real clock, so a goal's `stall: {within: 2h}` never fired in a 3-hour (real) run that covered 90 virtual hours,
and the item page's ages, forecasts and "entered 37s ago" were all in real seconds while the PR's were in hours. Stall
rules, ramps and every timed reading cannot be benched against such a world.

## What exists

- **The replay clock** (`ergostat/vclock.py`, `ergostat run --replay FILE --fast | --speed X`). Installed at import
  when `ERGOSTAT_VCLOCK` is set, it moves `time.time`, `time.monotonic`, sleeps and waits together. The engine's stall
  rule counts by `time.monotonic` (`spec/engine.py`, `_clock`), so **under a replay, stall rules already run on the
  virtual clock**: nothing to fix there.
- But a replay plays a recording in place of the daemons. A live bench, with a collector polling a simulated world and
  real AI sessions acting in it, is not a replay.
- `vclock.Follower` reads a lead's time from a shared 8-byte file, but only for `time.time`: its `monotonic` and its
  sleeps stay real, so a stall's `within:` still counts real seconds.
- `Scaled` has one fixed speed; the pilot's world changed speed with whether an agent was working.

## The design

`ergostat run --clock FILE` (`ERGOSTAT_VCLOCK_FOLLOW=FILE`): the engine follows a clock some other process writes,
the same 8-byte double the replay's lead writes.

- `time.time` and `time.monotonic` read the file (monotonic as the file's time, never going back: a write older than
  the last read is held at it).
- Sleeps and waits are virtual: each waits until the file's time reaches its deadline, polling the file at a short
  real interval (say 50 ms) or woken by a write. The engine's timers (`every:`, `after:`, stall rules, TTLs) then run
  on the world's time.
- Child processes follow the same file, as the replay's followers do now.
- Recorded events carry the world's time; `perf_counter` stays real (work's real duration, search budgets).
- AI sessions keep real time inside a turn; the world decides how fast its own clock goes while they work (the pilot's
  two speeds), so a turn's cost and length are real and the waits around it are compressed.

The bench writes the file; nothing in ergostat writes it in this mode.

## Alternatives

- **Scaled at one speed** (`--speed X` without `--replay`): no new code, but a fixed speed either starves the agent
  (too fast while it works) or makes the waits long (too slow while it does not).
- **Stall rules counted in the item's events, not time** (`within: {runs: N}` exists): fits a loop that runs often,
  not "the reviewer has been silent for two days".
- **Leave stall rules out of benches**: then the backstop the pilot found missing ("nothing noticed a dead turn") is
  the one thing never measured.

## What it would make worse

- A second way time moves in a live run: a stuck or killed clock writer stops every timer, and a run must say so
  (the replay's stall report, `ERGOSTAT_VCLOCK_STALL`, is the model for that).
- Readings written to VictoriaMetrics carry world time, possibly far from real time: the bench's own VictoriaMetrics
  and a retention long enough for it, as replays already need.
- Only for benches: a live run at work never sets it, and `ergostat status` says the clock is followed when it is.
