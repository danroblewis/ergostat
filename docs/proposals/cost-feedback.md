# The cost of AI work, measured, noticed and capped by feedback

Status: **a proposal for review** (2026-12-05). Nothing here is built. It answers the owner's words of 2026-12-05,
asked whether resident turns should have a cost cap:

> "there should probably be a cost cap, sure, but more like there could be a feedback system that determines the cost
> cap. the reasonable cost cap should be pretty high, because it should be a major backstop to prevent massive
> problems, but we should notice if ai agent sessions for the same task start costing more, you know?"

His words name **three things**, and this design keeps them apart because each guards against a different failure:

| | Guards against | Set by | What it does when it fires |
|---|---|---|---|
| **The backstop** | a massive problem: a runaway turn, run or item | the owner, high (`max-cost`, `max-item`) | stops it, always |
| **The cap from feedback** | the **tail**: one turn, run or item far past what its kind of work has ever needed | the record: k × its kind's p95, between a floor and the backstop | stops that one, says so on the page |
| **Noticing** | the **centre** drifting: the same kind of work slowly costing more | the record: this week against the four weeks before | says it, in amber; stops nothing |

The brief folded the second and third into one ("the cap from the spread, and notice a rise"). They cannot be one:
a cap at 3 × p95 never fires on a drift (the whole distribution moves up, no single turn is out of line), and a
drift detector that stopped work would stop legitimate work. So the cap guards the tail and the noticing guards the
centre.

## 1. What exists, and the gap found

- `budget: {daily, max-cost}` (SPEC §9.9). `max-cost` is at once what every charged run **reserves** against `daily`
  and its **cap** as it runs (T1, the kill on a reported cost). Because it is both, the owner cannot set it high as
  a backstop: a high `max-cost` makes every run reserve that much, so `daily` fills with reservations and runs are
  refused while little is spent. A cap from feedback fixes this (section 5.3).
- A resident's round is a run; its turns take shares of the run's reserve from the run's ledger
  (`costs/budget.take(split=...)`, `resident/rounds.py reserve`), gated by an **estimate** (the session's last turn,
  else the block's median of the last 20 turns).
- **The gap (a finding, today's code):** a resident turn has **no bound while it runs**. Its process is a long-lived
  `claude -p --input-format stream-json` with no `--max-budget-usd` (`rounds.py open_process`), and the reserve is
  checked only before the turn. A turn that spins runs until its share of the block's `timeout`. And a turn whose
  process dies or is cancelled is recorded `cost_usd: 0.0` (`rounds.py turn_of`) though it spent: its cost is lost.
- `ergostat.resident.turned` carries each turn's `cost_usd`, `items`, `key`, `session`, `context`; runs' ends carry
  their cost (`costs/record.numbers`) and `run/BLOCK/cost_usd` is a series. Nothing compares a cost with its own
  history.

## 2. The words

| Word | Means |
|---|---|
| **kind of work** | what a cost is compared within: one block, and the projection of the items it worked, and (when the block declares it) one value of a field of them. `desk / ticket: login`. Never "task" (NOTES.md) |
| **cost a turn**, **cost a run** | one resident turn's dollars; one non-resident run's dollars (as Claude Code reported them, else estimated from tokens) |
| **cost an item** | an item's share of every turn and run that worked it, read when the item finishes |
| **the baseline** | a kind's costs over the four weeks before the recent week (`baseline: 28d`) |
| **the recent week** | its costs over the last seven whole days (`recent: 7d`) |
| **a rise** | the recent week's typical cost well above the baseline's, and most of the week above it (section 4) |
| **the cap** | the most one turn, run or item of a kind may spend: from feedback, between its floor and its backstop |
| **the backstop** | the owner's fixed ceiling: `max-cost` (a run, a turn), `max-item` (an item) |
| **stopped at its cap** | a turn, run or item ended because it reached its cap: said with which cap and where it came from |
| **binding** | a cap that stopped more than one in twenty of a kind's turns (or runs, items) in a day: too tight, or the work changed |

## 3. Measuring: the cost of AI work as ergostat measures anything

**What is measured.** For every block that spends AI:

- each resident **turn**'s cost, from `ergostat.resident.turned` (and, once the meter of section 5.4 is built, a
  stopped or dead turn's metered cost, never 0);
- each non-resident **run**'s cost, from `agent.ran` / `agent.failed`;
- each **item**'s cost when it finishes (reaches a finished state of its projection): the sum of its shares of the
  turns and runs that worked it. A turn's cost is shared **equally** among the items it was given (`items` on the
  turn), a run's goes whole to the item it names (`ergostat.run`'s relation `item`). Equal shares are a stated
  simplification: a turn does not say how it spent its tokens across items.

**Grouped by kind of work.** A cost's kind is (block, projection, key):

- a resident with `sessions: {by: FIELD}`: the session's key (`desk / ticket: login`);
- a resident `by: item` or `by: one`, and a run that names an item: the item's projection (`lead / milestone`);
- a run with no item: the block alone (`drafter`);
- the block's optional `cost: {by: FIELD}` names another field of the projection (sessions by item, costs by topic).

A kind is also bounded by the **block's definition**: a change of its model, prompt, tools or `resident:` keys
(`model.changed` touching the block) starts a new span, as the agent page already lists a rung per span of versions.
"The same kind of work" means the same work done by the same definition (section 4.2).

**Kept as a daily digest, not refolded.** Once a day (the engine's housekeeping clock, as budget recovery runs; and
at start when yesterday's is missing) ergostat reads **one day** of turned and run-end events and writes, per kind,
one `ergostat.cost.measured` event: the day's count, sum, min, max and a **log-bucket digest** of the costs (24
buckets a decade from $0.0001 to $1000, sparse: quantiles within about 5%), for turns, runs and items finished. The
baseline and the recent week are merges of 35 digests, never a scan of 35 days of events, so the cost of measuring
grows with the number of kinds, not with the record (MEMORY: long-run slowdown). Each day's median and p95 are also
written as series (`cost/BLOCK/KIND/turn_median`, `turn_p95`, `item_median`, ...), metrics like any other, for the
charts.

**An object of its own.** The built-in projection `ergostat.cost` (sealed, like `ergostat.resident`), one item per
kind, `ergostat.cost/desk/ticket:login`: the fold of its `measured`, `rose`, `steady`, `rebased`, `capped` and
`raised` events. Its fields: per turn, run and item the recent and baseline median, p25 and p95 and their counts, its
caps and where each came from, `binding`, `explained_by`; its state one of **learning** (too few to compare: "12 of
30 turns"), **steady**, **rising**. So it has a list page, an item page, a history and a query, as the owner's objects
do ("what the owner cares about is an object").

## 4. Noticing a rise

### 4.1 The rule

A kind is **rising** on a day when, over the recent week against its baseline (each with at least `least` costs:
30 turns or runs, 10 items):

1. its recent **median** is at least `rise` (1.5) times the baseline's median (it costs noticeably more), **and**
2. its recent **25th percentile** is above the baseline's median (three in four of this week's turns cost more than
   the typical turn before: sustained, not a few expensive ones).

Both are said in words, not as a statistic: "login tickets cost $0.09 a turn this week, $0.04 the four weeks
before; three in four of this week's 140 turns cost more than the typical turn before." One expensive turn moves
neither the median nor the 25th percentile; it is the cap's business. Chance alone: with 30 recent turns drawn from an
unchanged distribution, condition 2 holds about 1 time in 400 (23 of 30 above the median), and condition 1 with it
far less often; with 10 items, about 1 in 18 for condition 2 (8 of 10 above it), so for items both conditions matter and the words say
"10 items: few".

A kind goes back to **steady** when its recent median falls under 1.2 × the baseline's (hysteresis: it does not flap
at 1.5).

### 4.2 Explained or not

A rise is a residual: the record does not explain why the same work costs more (invariant 7). Ergostat says what it
can explain, and amber is kept for what it cannot:

- **The owner's own change.** A change of the block's definition inside the recent week (a new model, prompt, tools)
  is a new span: the rise is said beside the change in **ink**, "since its model became opus (12-01): $0.04 to $0.11
  a turn", `explained_by` the `model.changed`. The owner made the change; this is what it did. It is not amber.
- **A price.** A change in `costs/prices.py` (a new price table) explains a rise in estimated costs, said so, in ink.
- **Otherwise amber**, with a decomposition from the same digests, the largest factor first: cost an item = turns an
  item × cost a turn; cost a turn = tokens a turn (context in, written out, cache read share) × price. "Login tickets
  cost $0.52 each this week, $0.21 before: 2.4 turns a ticket, 1.1 before (most of it); $0.21 a turn, $0.19 before."
  That names where to look (sessions taking more turns a ticket; contexts growing; the cache missing) without
  guessing why.

### 4.3 Never silently absorbed

A rising kind's **baseline is frozen** at the four weeks before the rise was first noticed, so a rise that persists
does not become the norm by the window sliding past it. It is taken as the kind's cost only when:

- the owner says so (`ergostat cost rebase KIND`, or the item page's action of that name), recorded
  `ergostat.cost.rebased` as theirs; or
- it has stood for `keep-rise` (8 weeks): recorded `ergostat.cost.rebased` by ergostat, said on the kind's history
  ("taken as its cost since 12-05: 2.1× what it cost before, for 8 weeks").

Either way it is said once and kept in the record. It is not an Inbox decision: nothing waits on it (section 6).

## 5. The cap set by feedback

### 5.1 The formula

For each kind and each of turn, run and item, recomputed once a day with the digest (so a cap is fixed for the day,
predictable and said):

```
cap = min(backstop, max(floor, k × p95))        p95 over the last 28 days, capped costs counted at their cap
```

- `k` (3). On a log-normal spread of σ = 1 (a heavy tail: p95 is 5× the median), 3 × p95 is passed by about 3 turns
  in 1000; at σ = 0.5, by under 1 in 10,000. So in steady work the cap almost never fires.
- **The floor** (a turn $0.25, a run $0.50, an item $2): a kind of cheap work is never capped below it.
- **Learning:** until a kind has `least` costs (30 turns or runs, 10 items finished) in its span, its cap is the
  backstop, said "learning: 12 of 30 turns; capped at the backstop, $5". A new block, or a block whose definition
  changed, is never strangled by a cap it has no history for.
- **The backstop:** `max-cost` for a turn and a run (today's key, its meaning narrowed to the backstop, section 5.3),
  `max-item` for an item (new; default `daily`).

### 5.2 No ratchet: a binding cap is a decision

A turn stopped at the cap cost at least the cap, so it is counted at the cap: that keeps p95 right while fewer than
one in twenty are stopped (they are all above p95 anyway). When more than one in twenty of a day's turns are stopped,
p95 *is* the cap and `k × p95` would triple it each day: the cap would ratchet up on its own stops until it reached
the backstop, letting exactly the runaway it exists for. So it does not move on its own: the kind is **binding**, its
cap stays, and that is a decision only the owner can make (is the work bigger now, or is something wrong?):

> **The login tickets' turn cap stopped 9 of yesterday's 61 turns.** Its cap is $0.40 (3 × the p95 of its last 28
> days, $0.13). Raise it to $0.80 · Keep it at $0.40

Under `accept: all` it is answered by policy with the option that makes the change (MEMORY: no approvals): doubled,
at most once a day for a kind, never past the backstop, recorded "by policy (accept: all)" and undone by `ergostat
cost cap KIND --reset`. That is bounded the way the breaker's resets are.

### 5.3 The valve: what the cap bounds

- **A non-resident run** (an `ai` block's run, any charged run through the permit) **reserves its kind's run cap**,
  not `max-cost`. T1 already kills a run at its reserve and Claude Code gets `--max-budget-usd` at it (SPEC §9.9);
  nothing else changes. This is the practical gain: `max-cost` becomes the backstop the owner can set high (say $5)
  while each run reserves what its kind needs (say $0.30), so `daily` is not filled by reservations. A run whose kind
  is learning reserves `max-cost`, as today.
- **A resident turn** is given `min(its turn cap, its share of the round's reserve, the rooms of the items it holds)`,
  metered while it runs (section 5.4).
- **An item** has spent so far the sum of its shares; a turn or run is not started for an item past its cap, and an
  item past it is left out of the batch (a turn holding only capped items is not taken).
- **The round's reserve** for a resident is its turn cap × `at-once` (the turns that may run together), bounded by
  `max-cost`.

### 5.4 The turn meter (new): a resident turn bounded while it runs

`Claude.turn` (`resident/wrapper.py`) already reads every streamed `assistant` message's `usage`. The meter prices
each message's usage with `costs/prices.py` (counted once per message id: the stream repeats a message's usage per
content block), adds it to the turn's running cost, and when that reaches the turn's cap kills the process group
(`lane.claude.kill()`, TERM then KILL), as T1 kills a run. The turn ends as stopped, recorded with its metered cost
(`estimated`), never 0; the session is taken up again (`--resume`) at its next turn, told in its first message:
"Your last turn was stopped at its cost cap ($0.40): finish what you were doing in fewer steps, or say what blocks
you." The same meter gives a dead or cancelled turn its cost (the gap of section 1).

What it bounds, stated narrowly (as SPEC §9.9 states T1): a message's usage arrives when its API call ends, so a turn
can pass its cap by one call's cost. A subagent's usage is counted when the stream carries it; one the stream does
not show is seen only in the turn's result, and then the turn is charged it and said over its cap. `--max-budget-usd`
is not used on a resident's process: it lives across turns and rounds, so a per-process budget is not a turn's.

### 5.5 What happens at each cap

| Stopped | Said where | Counted as | To the Inbox? |
|---|---|---|---|
| a turn at its cap | the session's page and history, the agent page's turns, the run's log: "stopped at its turn cap, $0.40 (3 × p95 $0.13 of login turns)" | the turn ended stopped; **not** an error for the "3 errors in a row" hold | no: one stopped turn is the cap working |
| a run at its cap | the run's page, as T1 says it now ("stopped at its spend cap (T1)"), with the cap's source | `agent.failed`, as T1 now | no |
| an item at its cap | the item's page ("held at its cost cap: $1.90 of $1.80"), its goal's loop as where it is stuck | the item waits, held | **yes**: an item that will not move again without the owner is a decision: "ticket/7 has cost $1.90, more than login tickets need (cap $1.80). Give it $1.80 more · Let it stop here". Under `accept: all`: given more by policy, once an item, never past `max-item` |
| a kind binding | the kind's page; the agent page | | **yes**, section 5.2 |
| a backstop | wherever its cap is said, in **red** with the word: "stopped at the backstop, max-cost $5" | as above | only as above: the backstop is the owner's own setting |

The turn's and the run's stop are not decisions (nothing waits for an answer; the next turn goes on), and they are
not faults (nothing is broken: the bound did its job). A **kind** whose turns keep being stopped is a binding cap,
and that is the decision.

## 6. Where it is shown

Pages are dashboards of panel kinds: everything below is configuration of existing components (Design Bible), with
two new **options** on existing components (ordinary reviewed code, Bible §4.2), and no new component.

| Where | What | Component and query |
|---|---|---|
| **The agent page** (`/agents/NAME`), new panel *Its cost* | a row per kind: this week a turn, the four weeks before, ×, turns, an item finished (the same), its caps and their source, its state and the words of 4.1 to 4.2 | C1 Table, `all \| projection ergostat.cost \| items \| where block = $agent \| as table`; **new column option `warn: COLUMN`**, the cell in amber where the column is true (beside the existing `off:`, red) |
| the same page, *Its cost a turn* | each kind's daily median a turn over the window, its baseline shaded (median to p95), its cap a dash | C3 Time chart of the `cost/BLOCK/KIND/turn_median` series, `band` from the kind's baseline, `marks` the days it rose; lines in ink, told apart by dash |
| **The agents page**, *Standing out* | a count "costs more" beside "last run failed", "behind schedule" | C2 Stat, one more query entry: `$slice \| where exception ~ 'costs more*'`; the block's `exception` (`modelquery/rows.py _stands_out`) gains "costs more: 2.2× a turn", after the existing ones |
| **The Blocks diagram** (C10) | under the block's name and rung, "costs 2.2× a turn" in amber while rising; nothing while steady | **new `mark` option** `mark: {cost: on}` (beside `mark: {stops}`), on in the default design |
| **A goal's page** | only through its parts: the block's row in the loop's parts says its cost words. The goal's state is unchanged and the header's count is unchanged: a cost rise does not make a goal stuck | the existing parts table's column, `text` filled from the block's `exception` |
| **The session page** | a turn stopped at its cap, in its history and its transcript's turn line | existing panels, from the events |
| **An item's page** | its cost so far (head), "held at its cost cap" while held | existing `summary` fields |
| **`ergostat.cost`'s own pages** | every kind, its history (measured, rose, rebased, capped, raised) | the projection's default list and item pages |
| **The Inbox** | only the two decisions of 5.5 | an entry kind `cost-cap` |

Colour (invariant 13): ink for steady and for a rise explained by the owner's own change; **amber with the words**
for an unexplained rise and a binding cap; **red with the word** only where a backstop stopped something. No dot, no
badge: the words carry it.

## 7. Is it a control loop? Yes: two, and an open one to the owner

The cap is an ergostat control loop in its own right, in the three roles (invariant 2). Drawn as Åström and Murray
would, with the functions in the blocks:

```
                                   backstop: max-cost, max-item (the owner's)
                                                 │
                                                 ▼
  r: the kind's own   ┌──────────────────┐   ┌────────┐  u: the cap   ┌───────────┐       ┌──────────────┐  y: cost
  history (28 d)  ──► │ max(floor, k·p95)│──►│ min(·) │─────────────► │ the meter │ ────► │   a turn     │ ────┬────►
                      └──────────────────┘   └────────┘               │ u ≥ y? stop│       │ (the session)│     │
                       controller, slow:                              └───────────┘       └──────────────┘     │
                       rule, once a day                                valve, fast:          plant               │
                              ▲                                        each message           ▲                 │
                              │                                                               │ d: the work     │
                              │                                                               │ (bigger tickets,│
                              │       ┌─────────────────────────────────────┐                 │  a bad prompt,  │
                              └────── │ digest: n, median, p25, p95 by kind │ ◄───────────────┼──────────────── ┘
                                      └─────────────────────────────────────┘                 │  a cache miss)
                                       sensor: once a day
```

- **Sensor**: the daily digest of cost by kind (measures, never acts).
- **Controller**: `max(floor, k · p95)` then `min(·, backstop)`, a **rule** (rung 5), sampled once a day. It does not
  regulate cost to a setpoint: it is an **adaptive limit**, a saturation whose level is set from the measured spread.
  Its own rule against the ratchet (5.2) keeps it from following a runaway up.
- **Valve**: the turn meter and the run's reserve (T1): the only things that stop spending.
- **Plant**: the session (or run) doing the work; **disturbance**: the work itself, which no valve controls.
- **Second loop, faster**: inside the valve, the meter compares each message's running cost with the cap: a
  limiter sampled per API call.
- **The noticing is an open loop to the owner**: sensor (the same digest) → the rise rule → the owner. Nothing
  closes it automatically, by design: whether a rise is acceptable is the owner's knowledge. It is a
  fault-detection loop, not a control loop, and it is drawn as a signal leaving the system.

Rung: every part is a rule or a program; no AI and no agent is added (invariant 12). The loop is ergostat's own
bookkeeping, as the day's budget and the breaker are: it is not drawn on the owner's diagram. Drawing it under
`use: upkeep` as loops of the model (as upkeep draws its index files) is possible later and left out here.

## 8. YAML

```yaml
budget:
  daily: 20            # as now
  max-cost: 5          # the backstop for a run and a turn (it was also every run's reserve: now its kind's run cap is)
  max-item: 20         # new: the backstop for an item (default: daily)
  feedback:            # new: the caps set by feedback and the noticing; all optional; `feedback: off` turns caps off
    k: 3               # the cap: k × the kind's p95 of the last 28 days          (1.5 to 20)
    floor: {turn: 0.25, run: 0.50, item: 2}     # never capped below                (> 0, ≤ the backstop)
    least: {turn: 30, run: 30, item: 10}        # costs a kind needs before its cap is learned and rises are said (≥ 10)
    rise: 1.5          # the recent median against the baseline's, to say a rise   (1.1 to 10)
    recent: 7d         # (1d to 30d)
    baseline: 28d      # (at least twice recent, at most 180d)
    keep-rise: 8w      # a rise is taken as the cost after this (≥ 1w; `never`)

blocks:
  desk:
    type: ai
    cost: {by: topic}  # new, optional: the field of its items that makes a kind (default: the sessions' key, else none)
```

- **Defaults.** With `budget:` declared, `feedback:` is **on** with the values above: it only ever stops spending
  sooner than `max-cost` already would, adds no agent and no work, and the owner asked for it. Measuring and noticing
  run whenever a block spends AI, with or without `budget:` (they act on nothing). `feedback: off` keeps today's
  behaviour exactly (every run reserves `max-cost`; no turn meter caps; costs still measured and noticed).
- Each bad value is a model error with its own message (`budget.feedback.k: out of bounds: 1.5 to 20`), as
  `budget:`'s are; an unknown key is an error. `ergostat.local.yaml` may not set them (as `budget:`).
- `[budget.feedback]` in `ergostat.toml`, the same keys.
- `check` says one line: "costs: caps from feedback (3 × p95, floors $0.25 a turn, $0.50 a run, $2 an item; backstops
  $5 and $20); rises said at 1.5× over 7 days against 28".

## 9. Events

All `ergostat.cost.*` and `budget.*` are ergostat's own types: no run's output, `ergostat event --add`, push or MCP call
may record one (as `budget.*` today).

| Event | Item | Data |
|---|---|---|
| `ergostat.cost.measured` | `ergostat.cost/BLOCK/KIND` | `day`, `span` (the definition's version), per `turn`/`run`/`item`: `n`, `sum`, `min`, `max`, `digest`; the day's `cap` per each, its `from` (`k`, `p95`, `n`, or `floor`, `backstop`, `learning`) |
| `ergostat.cost.rose` | the kind | `per`, `recent` and `baseline` (median, p25, n, window), `ratio`, `factors` (4.2's decomposition), `explained_by` (an event id) or none |
| `ergostat.cost.steady` | the kind | `per`, `ratio` |
| `ergostat.cost.rebased` | the kind | `by` (owner, or `keep-rise`), `from` and `to` medians |
| `ergostat.cost.capped` | the kind | `per`, `cap`, `spent`, `from`, `session`, `item`, `run`, `backstop: true` when the backstop stopped it |
| `ergostat.cost.binding` | the kind | `per`, `stopped`, `of`, `cap` (opens the Inbox entry) |
| `ergostat.cost.raised` | the kind or an item | `per`, `from`, `to`, `by` (owner, or `policy`), `answers` (the entry) |

The turned event gains `stopped: "cap"` and `estimated: true` for a metered cost; `budget.refused` gains `scope: item`
for a turn or run not started because its item is past its cap.

## 10. CLI

- `ergostat cost [--json]`: every kind, worst first: block, kind, a turn now and before, ×, an item now and before,
  its caps and where they came from, its state; rising kinds' words in amber.
- `ergostat cost KIND [--json]`: one kind: its words, its digests by day, its caps' history, what it stopped.
- `ergostat cost rebase KIND [--note TEXT]`: the owner takes the recent cost as the kind's (4.3).
- `ergostat cost cap KIND --per turn|run|item --to USD`, `--reset`: the owner sets a kind's cap (never past the
  backstop) until `--reset`; also how the Inbox's *Raise it* is answered from the terminal.
- `ergostat agent NAME` gains one line: "cost: $0.09 a turn this week, $0.04 before (login, rising)".

## 11. Beyond residents

- **Non-resident runs**: measured, noticed and capped by kind (5.3): the same loop, the valve T1.
- **ergostat's own AI calls** (`budget.ask`: the intent judge, the extractor, the architecture review; the modeller's
  calls; the drafters) are measured and noticed by their call or block name; their caps stay the fixed per-call caps
  they have (already small and declared). The modelling template's blocks that are runs reserve their kind's run cap
  as any run does, inside `ai-daily` as before.
- **Watched Claude Code sessions** (`claude_watch`, the owner's own sessions): measured and noticed (kind: the
  watcher's project, or the relation the owner declares on `session`), never capped: ergostat holds no valve on a
  session it did not start (invariant 2). "Your sessions on this repository cost $1.80 each this week, $0.90 before"
  is noticing the owner's own work, which is what the owner asked about.

## 12. The invariants, checked

- **6, every agent measured and bounded**: every AI turn, run and item is measured by kind and bounded by a cap from
  its own history and a backstop the owner sets; the gap of section 1 (turns unbounded in flight, dead turns costed
  0) is closed.
- **7, residuals are evidence**: a rise is a residual; it is said, decomposed, and never absorbed by a sliding window
  (4.3); one explained by the owner's own change is said as explained.
- **11, defined and inferred**: every cap says where it came from (learned from N costs, the floor, the backstop, or
  the owner's own `ergostat cost cap`).
- **12, nothing of its own accord**: no agent, block, role or unit of work is added; the caps only stop spending
  sooner than the owner's `max-cost` would.
- **13, the textbook look** and *For you is decisions*: amber words for a rise, red only at a backstop, the Inbox only
  for the two decisions that wait on the owner.

## 13. Tests

- **The digest** (`tests/test_cost_digest.py`): quantiles within 5% of exact on log-normal samples; merging 35 digests
  equals one digest of their union; a day's digest written once, idempotent at restart; the work per day bounded by
  the day's events (a record of 60 days costs the same as one of 8).
- **The rise rule**: unchanged distribution, 1000 seeded trials of 30 vs 120: rising under 1%; a ×2 shift of every
  turn: rising; one turn at ×100 among 30: not rising; hysteresis at 1.2; `least` respected ("learning"); a definition
  change inside the week: said explained, in ink; a price-table change: explained; the frozen baseline while rising;
  rebased by the owner and after `keep-rise`.
- **The cap**: `min(backstop, max(floor, k × p95))` with each clamp; learning gives the backstop; capped turns
  counted at the cap; binding at more than 1 in 20 and no ratchet; the Inbox entry; `accept: all` doubles it once a day
  and never past the backstop; `ergostat cost cap --to` and `--reset`.
- **The run's reserve**: a run reserves its kind's cap (the permit's fold sees it), T1 kills at it, a learning kind
  reserves `max-cost`; `feedback: off` reserves `max-cost` as today (the existing §9.9 tests unchanged).
- **The turn meter** (the resident stand-in, `tests/resident_fake_claude.py`, taught to stream assistant messages with
  usage): a turn whose streamed usage passes its cap is killed, recorded `stopped: cap` with its metered cost; a
  message's usage counted once whatever its content blocks; the next turn resumes with the note; a dead turn's cost is
  its metered cost, not 0; a stopped turn does not count toward the three-errors hold.
- **The item cap**: an item past its cap is left out of the batch; a session holding only capped items takes no turn;
  the decision and its two answers.
- **Pages**: the agent page's *Its cost* table and chart, *Standing out*'s count, the Blocks diagram's amber words, in
  the browser suite; the model's `check` line; bad YAML values each an error.

## 14. Building it, in stages

1. **Measure and notice** (no stopping): the digest, `ergostat.cost`, the rise rule, the explanations, the agent page's
   two panels, *Standing out*, the CLI's `ergostat cost`. The turn meter's **reading** (dead turns costed), not its
   kill.
2. **Caps for runs**: a run reserves its kind's cap; binding and its decision; `ergostat cost cap`.
3. **The turn meter's kill and the item cap**: the resident's valve, the item's decision, the Blocks diagram's words.

Each stage is shown live on a copy of `examples/resident-desk` with the stand-in (no AI) taught to make one topic's
turns cost twice as much after a day of simulated time, screenshots of the agent page beside a text mockup approved
first (DESIGNING-PAGES.md).

## 15. For the owner

1. **On by default with `budget:`?** Recommended yes (5.1's caps only stop spending earlier than `max-cost` would);
   the alternative is `feedback:` off until written.
2. **`max-cost` narrowed to the backstop**, each run reserving its kind's cap instead: recommended (it is what lets
   the backstop be "pretty high"). It changes SPEC §9.9's "a charged run reserves `max-cost`" for kinds past learning.
3. **The cost of an item** shared equally among the items of a turn: recommended as a stated simplification.
4. **A binding cap and an item at its cap as Inbox decisions** (answered by policy under `accept: all`): recommended;
   the alternative, a cap that widens itself, follows a runaway up to the backstop.
5. **Drawing the loop** on the owner's diagram under `use: upkeep`: recommended later, not now.
