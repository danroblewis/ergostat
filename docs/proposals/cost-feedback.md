# The cost of AI work: measured, noticed, and capped by feedback

Status: **revised after two reviews (2026-12-05); stage 1 built, as the coordinator decided while the owner was
away; the owner decides.** The first draft (28dafe632) is in git; section 11 lists each review finding and what changed.
What is built is section 10.

The owner's words of 2026-12-05, asked whether resident turns should have a cost cap:

> "there should probably be a cost cap, sure, but more like there could be a feedback system that determines the cost
> cap. the reasonable cost cap should be pretty high, because it should be a major backstop to prevent massive
> problems, but we should notice if ai agent sessions for the same task start costing more, you know?"

His words name **three things**. They guard against different failures, so they are kept apart:

| | Guards against | Set by | When it fires |
|---|---|---|---|
| **The backstop** | a runaway turn or run | the owner, high: `max-cost` (each turn's share of its run's reserve) | stops it |
| **The cap from feedback** | the **tail**: one turn or run far beyond what its line of work has needed | the record: k × p95 of the line's own turns, at least a floor, never above the backstop; **off unless `feedback:` says on** | stops it, says so |
| **Noticing** | the **centre**: the same work slowly costing more | the record: the line's recent cost against a fixed reference | says it, in amber words; stops nothing |

A cap from the spread never fires on a slow drift (no single turn stands out), and a drift detector that stopped
work would stop legitimate work: so the cap guards the tail and the noticing guards the centre.

## 1. What existed, and the gaps found

- `budget: {daily, max-cost}` (SPEC §9.9): `max-cost` is what a charged run reserves and its cap as it runs (T1). A
  reserve is held only while a run has no end, so a high `max-cost` does not fill `daily`; it bounds how many charged
  runs start at once (`daily / max-cost`) and is what a crashed run or one of unknown price is charged.
- **A resident turn had no bound while it ran.** Its process is a long-lived `claude -p --input-format stream-json`
  with no `--max-budget-usd`. A resident of many sessions (`rounds.py`) checked an *estimate* of the turn against its
  share of the run's reserve before the turn; the single-session path (`wrapper.py Wrapper.turn`) checked nothing.
- **A dead turn's cost was lost.** A turn whose process died, was killed or was cancelled was recorded at
  `cost_usd: 0.0` (many sessions) or with no cost at all (one session); its ledger entry was charged its reserve
  share, but the measurement was gone, and the next process started from `base = 0.0`, so its spend was never seen.
- Nothing compared a cost with its own history.

## 2. The words

| Word | Means |
|---|---|
| **line of work** (`line`) | one block's work with one key: a resident whose sessions are keyed by a field (`by: topic`), each value of it (`desk / login`); any other block, the block alone (`integrator`). "The same work", in the owner's words. Never "kind" (the rung's kind, invariant 4; NOTES.md forbids it for a projection) and never "task". **Pending the owner** (NOTES.md) |
| **cost a turn**, **a run** | one resident turn's dollars; one non-resident AI run's: as Claude Code reported them, else metered from its streamed usage |
| **at today's prices** | a turn's tokens priced with today's price table (`costs/prices.py`), so a price change never reads as a rise |
| **the reference** | a line's typical cost when it was first learned (its first 28 days holding at least 30 costs), fixed until the owner rebases it |
| **the recent window** | the last 7 days, widened 7 days at a time (to at most 28) until it holds 30 costs and 10 session-days |
| **a session-day** | one session's turns on one day: the unit the rise is tested on, since turns of one session are not independent |
| **rising** | the recent median at least 1.5 × the reference and most session-days above it, on every daily check for 14 days |
| **the meter** | a running sum of a turn's streamed usage, priced, that stops the turn at its cap |
| **stopped at its cap** | a turn ended by the meter, or a run by T1, at its cap: said with which cap and where it came from |
| **stopping** | a line with 3 or more turns stopped in 7 days (amber); **binding**, when that is also more than 1 in 20 of its turns: a fact on the page, not a question |

## 3. The meter and the backstop: every resident turn bounded while it runs

On **both** resident paths (one session, `wrapper.py`; many sessions, `rounds.py`), each turn is given a cap and
metered:

- **The turn's cap** is its share of what is left of the run's reserve (`ERGOSTAT_MAX_COST`, the backstop: the
  single-session path now takes from the run's ledger as the many-sessions path does), and, when `feedback:` is on and
  the line is learned, at most its learned cap (section 5). With no `budget:` there is no reserve and no cap; the
  meter still measures.
- **The meter** (`costs/meter.py`) reads every streamed `assistant` message. A message's usage is repeated on each of
  its content blocks, early copies with partial output: it keeps, per message id, the **largest** of each field seen
  (the last copy's, never a sum). Cache writes kept an hour (`cache_creation.ephemeral_1h_input_tokens`) are priced
  at twice the input price, the others at 1.25 times (`prices.estimate`). A model with no price leaves it unknown and
  nothing is stopped on it (said).
- **At the cap**, the turn is **interrupted** first (Claude Code's stream-json `control_request` `interrupt`), so its
  conversation stays whole; if no result comes within 5 seconds, its process group is **killed**. Either way the turn
  is recorded `stopped: cap`, at its metered cost (or the reported one, when the interrupt's result says it). The
  next turn of that session is told, first: "Your last turn was stopped at its cost cap ($0.40) while it waited on
  `mcp__actions__resolve` (no result): check what that call did before you do it again."
- **A dead or cancelled turn** is recorded at its metered cost, never 0, and that cost is settled in the run's ledger
  and forwarded as the run's (so the run's cost and the day's budget see it).
- **A stopped turn is not a failure**: it does not count toward a session's failures in a row, nor the block's
  three errors in a row, and T1 does not trip on it (its run is bounded already). Its cost is not taken as what a
  turn costs (the estimate that lets a turn into a round leaves stopped turns out, or the next would be put off for
  ever). The session is resumed (`--resume`) at its next turn: on news of what it holds, or its heartbeat, never at
  once (a turn that runs away again would only be stopped again).
- **The meter against the report**: when a turn's result says its cost, the metered and the reported are compared,
  and a gap over 10% is said in the turn's record (`metered`), so a meter that drifts from the truth is seen.

What it bounds, stated narrowly: a message's usage arrives when its API call ends, so a turn can pass its cap by one
call's cost. On a cold 150k-token context that call is mostly a cache rewrite and can cost about $1.20 at opus prices:
a cap below that cannot be held to the cent. A subagent's usage the stream does not show is seen only in the result.

## 4. Noticing: the same work costing more

**Measured as ergostat measures anything.** Each resident turn and each non-resident AI run writes one sample per
measure to VictoriaMetrics, `ergostat_spend{block, line, session, model, measure, stopped}`: `usd` (its cost),
`input`, `output`, `cache_read`, `cache_write`, `cache_write_1h` (its tokens) and `items` (how many items it was given).
Events stay for what happened (section 6).

**The rule**, checked once a day per line (and by `ergostat cost --check`):

1. **The reference**, fixed once: when a line first has at least 30 costs over 28 days, its median at today's prices,
   recorded (`ergostat.spend.learned`) with its window. It is recomputed at today's prices from that window while the
   window is still kept in VictoriaMetrics, else its recorded dollars are used (said). It moves only when the owner
   rebases it (`ergostat cost --rebase LINE`). A fixed reference is what lets a slow drift be seen: a baseline that
   slides along with the cost never sees +5% a week.
2. **The recent window**: the last 7 days, widened 7 days at a time (to 28) until it holds 30 costs and 10
   session-days; a line that does not reach that in 28 days is not compared, and says so.
3. **The test**, on that day: the recent median (all its costs at today's prices) is at least **1.5 ×** the
   reference, **and** a one-sided **sign test** of its session-days' medians against the reference gives p < 0.001.
   Testing session-days, not turns, is what keeps one long expensive session from reading as a rise.
4. **The hold**: rising only when the test held on each of the last **14** days (worked out from the measurements,
   not remembered, so it is the same whenever it is asked). Back to **steady** when the recent median falls under
   1.2 × the reference.

**Simulated** (`tests/test_spend.py`, through `costs/spend.py`'s own test; Review B's setup: log-normal σ = 1 turns, a
session effect σ_s that lasts the session, one session a week at a time, 140 turns a week): a year of daily checks
of unchanged work says a rise in none of the lines with independent turns, in about 2% (2 to 10% between seeds) at
σ_s = 0.2, and in 17 to 22% at σ_s = 0.3 (a week at 1.4× is then ordinary, and a reference learned from four
sessions is itself off by about a tenth). A 21-day hold makes those 0.6% and 8%, three weeks later; the 14 days the
coordinator decided are kept, and the numbers said. A rise of +5% a week is caught in every run, at a median of 11
weeks (×1.7) at 140 turns a week, and within 26 weeks at 30 a week. One long session costing more is never a rise.

**Said in words**, from the same measurements, with the largest change first:

> login (desk): $0.09 a turn over the last 7 days at today's prices, $0.04 when learned (11-02 to 11-30); 41 of 45
> session-days above it, for 14 days. Context a turn 61k tokens, 22k when learned; cache rewrites 9% of input, 8%.

The factors: context a turn (input + cache reads + cache writes), output a turn, the cache rewrite share (cache writes
over all input), items a turn. They name where to look without guessing why.

## 5. The cap from feedback (off unless `feedback:` says on)

Recomputed with the daily check, for each line whose last 28 days hold at least `least` costs:

```
cap = min(backstop, max(floor, k × p95))     p95 of the turns (or runs) not stopped, at today's prices
```

- **Stopped turns are left out of the p95**: one stopped at the cap would otherwise raise the next cap, which would
  ratchet up on its own stops to the backstop and let through the runaway it exists for.
- **It rises at most ×1.5 in 7 days** from its last value (it may fall freely to its new value). Nothing raises it
  faster on its own: no automatic doubling, no Inbox question.
- `k` 3: on a log-normal spread of σ = 1, 3 × p95 is passed by about 3 turns in 1000.
- **Learning**: until `least` costs, the line's cap is the backstop alone.
- **What it bounds**: a resident turn's cap (section 3); a **non-resident run reserves its line's learned cap**
  instead of `max-cost`, and T1 and Claude Code's `--max-budget-usd` take that reserve as they do now. A resident's
  round still reserves `max-cost` (the backstop for its turns).
- **Stopping and binding** are facts: 3 or more stops in 7 days is said in amber ("stopping: 5 of its 61 turns stopped
  at its cap in 7 days"); more than 1 in 20 of its turns, *binding*. Neither asks the owner anything: whether the
  work grew or something is wrong is for the owner to read and, if they want, raise `k`, `floor` or `max-cost`.

## 6. The object, the events and the measurements

The built-in projection **`ergostat.spend`** (when `budget:` is declared), one item per line,
`ergostat.spend/desk/login`, `ergostat.spend/integrator`. States **learning**, **steady**, **rising**. Its events,
each only when something happened (all ergostat's own: no run's output may record one):

| Event | When | Data |
|---|---|---|
| `ergostat.spend.learned` | the reference fixed (or fixed again after a rebase) | `block`, `line`, `reference`, `p95`, `n`, `since`, `until`, `words` |
| `ergostat.spend.rose` | rising after its 14-day hold | `ratio`, `recent`, `reference`, `window`, `above`, `points`, `factors`, `words` |
| `ergostat.spend.steady` | back under 1.2 × | `ratio`, `words` |
| `ergostat.spend.rebased` | the owner's `ergostat cost --rebase` | `by`, `was` (back to learning; learned again at the next check) |
| `ergostat.spend.cap` | the learned cap set or changed (feedback on) | `cap`, `was`, `p95`, `n`, `k`, `floor`, `backstop`, `limited`, `words` |
| `ergostat.spend.stops` | stopping or binding began or ended | `stops`, `of`, `stopping`, `binding`, `words` |

Names: `ergostat.spend.*`, not `ergostat.cost.*`, which are the built-in measures (`ergostat.cost.usd`). The turned
event (`ergostat.resident.turned`) gains `stopped`, `cap`, `metered`, `estimated` and `line`.

## 7. Where it is shown

Existing components and options only; one option extended (C1 Table's `emphasis` takes `{column, level: warn}`, the
row's words in amber), no new component, no new panel:

- **The agent page**: *What it did* gains `cost by line`, each of its lines in words (ink).
- **The agents page**: *Standing out* counts "costs more" (a line rising or stopping), and the block's `exception` says
  "costs more: 2.2× a turn" with its words as why.
- **A goal's page**, *Its parts along the loop*: a part whose block has a line rising or stopping says it in its row,
  the row in amber (`emphasis: {column: cost by line warn, level: warn}`). The goal's state, the header's count and the Inbox
  are unchanged: a cost rise is not a stuck goal and not a decision.
- **`ergostat.spend`'s own pages** (the projection's list and item pages, its history), and the session's page (a
  stopped turn in its history).

Colour (invariant 13): ink for learning and steady; **amber with the words** for rising and stopping. A turn stopped at
its cap, or at the backstop, is said in ink: the bound did its job; that is not a fault. Nothing is red.

## 8. YAML and CLI

```yaml
budget:
  daily: 20
  max-cost: 5          # the backstop: a run's reserve, and each resident turn's share of it
  feedback: on         # the learned cap; off (the default) or on, or a map:
  # feedback: {k: 3, floor: 0.25, least: 30}      # k 1.5 to 20; floor above 0 and at most max-cost; least 10 to 1000
```

Measuring and noticing run whenever `budget:` is declared (they act on nothing). `feedback:` off is today's behaviour
plus the meter's backstop.

`ergostat cost [LINE] [--json] [--check] [--rebase LINE]`: each line, worst first (its state, a turn now and at its
reference, ×, its turns, its stops and cap, its words); `--check` runs the daily check now; `--rebase` the owner's
rebase.

## 9. It is a control loop

The cap is an ergostat control loop in its own right (invariant 2), its blocks' functions inside them:

```
                                        backstop: max-cost (the owner's)
                                                    │
  the line's own     ┌─────────────────────┐   ┌────▼───┐  u: the cap   ┌────────────┐      ┌─────────────┐  y: cost
  costs, 28 d   ───► │ max(floor, k·p95),  │──►│ min(·) │─────────────► │ the meter  │ ───► │  a turn     │ ───┬───►
                     │ rise ≤ ×1.5 a week  │   └────────┘               │ y ≥ u: stop│      │ (a session) │    │
                     └─────────────────────┘                            └────────────┘      └─────────────┘    │
                      controller: rule, daily                            valve: per message      ▲ d: the work  │
                                ▲                                                                │              │
                                │         ┌──────────────────────────────────────────┐                          │
                                └──────── │ ergostat_spend: cost and tokens, by line │ ◄────────────────────────┘
                                          └──────────────────────────────────────────┘
                                           sensor: each turn ──► the rise rule ──► the owner (open, by design)
```

- **Sensor**: the turn's samples in VictoriaMetrics. **Controller**: the cap rule, a rule (rung 5), sampled once a
  day: an adaptive limit, not a regulator to a setpoint; its rise limit and its leaving out of stopped turns keep it
  from following a runaway. **Valve**: the meter (and T1 for a run). **Plant**: the session; **disturbance**: the work.
- **The noticing is an open loop to the owner**, a fault detector: whether a rise is acceptable is the owner's to know.
- No agent, role or unit of work is added (invariant 12). It is ergostat's own bookkeeping, like the day's budget: not
  drawn on the owner's diagram.

## 10. What is built (stage 1), and what is left

**Built (stage 1)**: the meter and the backstop on both resident paths (interrupt, then kill; dead and stopped turns at their
metered cost; stopped turns no failure; the next turn told); the measurements; the noticing rule and its words; the
learned cap behind `feedback:`, for resident turns and non-resident runs' reserves; `ergostat.spend`; `ergostat cost`;
the agent page, the agents page and a goal's parts; SPEC §9.9 and §9.3, docs/RESIDENTS.md; the example
(`examples/resident-desk`, section *Costs*).

**Left for later**, by the coordinator's decision: an item's cost and an item cap; Inbox entries of any kind for cost;
a rebase taken automatically after a rise stands; explaining a rise by a definition or price change beyond the
factors above; the Blocks diagram's words; SPEC §9.9's rule rewritten beyond a run's reserve under `feedback: on`;
the watcher's own Claude Code sessions measured as lines.

**As built, where it differs from the text above**: the model query's fields are `cost by line` and `cost by line
warn` (`spend` was taken: `spend today`); a block's `exception` says a rising or stopping line before *behind
schedule*; a goal's parts carry the short words (*costs more: 2.1× a turn (login)*). Tests: `tests/test_spend.py`
(the meter, the rule over a simulated year, the cap, the check from VictoriaMetrics, the CLI, the model query),
`tests/test_spend_resident.py` (a turn run away and stopped on both paths, interrupted and killed, resumed),
`tests/test_resident_desk_example.py` and a browser case in `tests/test_react_pages.py`. The example:
`examples/resident-desk/README.md`, *What a topic costs*.

## 11. After review

Review A (fit and buildability):

1. *Claims about today's code.* Corrected (section 1): the single-session path had no check at all; a dead turn's
   charge was kept but its measurement lost (and `lane.base` reset); a high `max-cost` bounds concurrency and what a
   crashed run is charged, it does not fill `daily`. Both paths are now metered (section 3).
2. *Scope.* Reduced as the coordinator decided (section 10).
3. *"kind"*. Now **line of work** (`line`), noted in NOTES.md as pending the owner.
4. *Name collision with `ergostat.cost.*`*. Now `ergostat.spend` and `ergostat_spend`.
5. *Daily digests as events.* Gone: measurements are VictoriaMetrics samples; events only for what happened.
6. *Item cost.* Dropped from this stage.
7. *Colours.* A stop, at the cap or the backstop, is ink; amber only for rising and stopping (repeated stops); no
   words on the Blocks diagram.
8. *Emphasis and the agent page's cost.* `emphasis` extended with `level: warn`; no new panel (the agent page holds
   24, the most): its cost words join *What it did*.
9. *Inbox under `accept: all` is a self-widening cap.* Dropped: binding is a fact on the page.
10. *Kill and resume.* Interrupt first, kill after 5 s; the next turn is told the call left without a result; stopped
    turns never count as failures; a test resumes a session after a kill.
11. *Defaults and independence.* `feedback:` off by default; the rise is tested on session-days with a 14-day hold,
    simulated (section 4).

Review B (control and operations):

1. *A slow rise is never noticed.* Fixed reference, widened window, sign test with ×1.5: +5% a week is caught in every
   simulated run.
2. *Turns are not independent.* Session-days, a 14-day hold; the year of daily checks on session-correlated costs is
   a test, with its numbers said (section 4), including where it still false-alarms.
3. *Low volume never compared.* The window widens to 28 days; the words say the window.
4. *The cap ratchets.* Stopped turns left out of p95; ×1.5 a week at most; no automatic doubling; stops a signal
   (3 in 7 days, amber).
5. *The p25 condition.* Replaced by the sign test.
6. *The meter.* The largest copy per message id; 1-hour cache writes priced; one call's overshoot said; interrupt then
   kill; the call without a result named; metered against reported compared.
7. *Same items stopped again and again; `max-item`.* Item caps are not built; the session is told after each stop.
8. *Binding from one day.* Decided over 7 days with at least 3 stops.
9. *Price changes.* Every comparison is at today's prices. A cap carried across a prompt or model change is left for
   later: a line's reference and cap stay with the line.
