# Resident agents: an AI agent as a long-running controller

Status: **built** (2026-12-04). The owner's idea, the design agreed with them, refined and built here. The reference is
SPEC §9.3, *A resident*; the prototype is [examples/resident-integrator](../../examples/resident-integrator/); the
page for it is story 13 ([docs/stories/13-a-chat-with-a-resident-agent.md](../stories/13-a-chat-with-a-resident-agent.md)).

## The idea

An `ai` block today starts a fresh Claude Code run per event or per item, and the run ends. A **resident** is one
long-lived Claude Code session that fills a role continuously, like a teammate who stays: it is given the state of its
work as messages, acts through ergostat's valves, carries its session forward (and hands it off when its context
grows), and the owner can talk to it. In control terms it is a controller with state. The first use is the
integrator of a small software factory's merge flow.

## The design, as built

### 1. YAML

```yaml
blocks:
  integrator:
    type: ai
    agent: integrator-ai           # an agent of kind ai: its rung is shown (invariant 4)
    prompt: prompts/integrator.md  # its role, given once, as the session's appended system prompt
    resident:
      items: {materialization: change, states: [requested, ready, failed]}   # what it is responsible for
      handoff: 60000               # context tokens at which it writes its state and a fresh session takes over
      gap: 15s                     # the least time between turns
      turns-an-hour: 40            # a breaker on a resident that spins
    on: {event: [change.requested, change.ready, change.failed], emits: []}   # what wakes it (batched)
    every: 10m                     # its heartbeat: a turn on what stays unhandled, nothing new needed
    actions: [merge, send-back, reject, message, spawn-builder]   # its valves: the only way it acts
    tools: [Read, Grep, Glob]      # what else its session may use (gated: SPEC §12k)
    affects: goal.ready-merged     # the goal it serves: the loop closes through it
budget: {daily: 3, max-cost: 0.6}  # the day's spend, and what each turn reserves
```

**Decision: `resident:` on `type: ai`, not a new block type.** A resident is an AI agent filling a controller's role;
the agent and its rung are the same as any `ai` block's, and everything an `ai` block has (its prompt, model, agent,
`actions:`, `tools:`, the AI hold, the run guard, the budget) applies unchanged. `resident:` changes only who runs its
runs. Refused with it: `run:` (its session is its runner), `takes:`/`pool:` (it works many items in a turn, never one
leased item a run).

### 2. The wrapper: a daemon the engine supervises

`resident:` implies a daemon, `resident.NAME` (concurrency 1), whose command is the wrapper,
`python -m ergostat.resident.wrapper NAME` (ergostat/resident/wrapper.py). The block's runs are handed to it as any
daemon block's are (SPEC §9.7): supervised, restarted when it crashes, given up after too many restarts, its object
`ergostat.daemon/resident.NAME`. The wrapper keeps one Claude Code process:

```
claude -p --input-format stream-json --output-format stream-json --verbose --model MODEL
       --session-id UUID | --resume UUID
       --append-system-prompt "<its prompt> + the resident protocol (+ its predecessor's state)"
       [--restricted --tools ... --permission-mode dontAsk --strict-mcp-config --settings ...
        --mcp-config <ergostat's actions server> --allowedTools ... --disallowedTools ...]   (when gated, SPEC §12k)
```

(verified with `claude --help`, Claude Code 2.1.333, and a two-turn probe: each turn opens with a `system/init` line,
then `assistant` lines with their `usage`, then a `result`; `total_cost_usd` on each result is **the process's running
total**, while its `usage` is the turn's own.)

### 3. Busy, ready, and batching: the record is the queue

**Decision: a turn is a run.** Each wake is an ordinary run of the block (`agent.started`, `agent.ran`, its cost, its
claims checked), handed to the wrapper, which makes it one turn of the session. A block never runs twice at once, so
while a turn is under way (BUSY) what would wake it waits **in the record**: its trigger's events, the owner's
messages, the Inbox's answers. When the turn ends (READY), the engine's next run takes all of it as **one batch**:

- for a resident, an event trigger (`on: {event: ...}`) takes every event waiting since its last run in one run
  (`events` in its input), never a run per event;
- the owner's message routed to it, and the Inbox's answer to its question, wake it themselves (`trigger: chat`,
  `answer`), once it is not busy.

Nothing waits in the wrapper's memory, so a wrapper or engine killed mid-turn loses nothing. The owner's messages go
first in the batch.

### 4. Level-triggered: the state of the work, not the events

Each batch is worked out from the model (ergostat/resident/batch.py), in this order:

1. the owner's messages (each to be answered with an `answer` line);
2. the Inbox's answers to its questions since its last turn;
3. its goals (held, value, status, as any run's input has them);
4. the items it is responsible for (its materialization's items in its states), each with its fields, what happened to it
   since its last turn, **how many turns it has stayed unhandled**, and what it said of it last;
5. anything else that woke it.

A wake with nothing it has not been given is **no turn** (a decision line, no AI spent); its heartbeat (`every:`) is
the exception: it gives again what stays unhandled. Nothing is lost when it asks a question instead of working: the
item is still in its states, so it is in the next batch, one more turn unhandled.

**Decision: event triggers, not level triggers, as the usual wake.** `on: {stock: S, rises-by: N}` measures the rise
from the level at the block's last run, so a resident whose count rises and falls (it merges what it is given) would
miss later rises. The level triggers still work on a resident; the example uses events plus `every:`.

### 5. Completion is measured, not claimed

Each turn ends with a status line per item, which the wrapper reads:

| The resident says | Becomes |
|---|---|
| `{"status": {"item": I, "is": "done", "state": S, "says": ...}}` | a **claim** about I, `check: {state: S}`: verified only when the record has I in S, or moved into it during the turn (SPEC §12g) |
| `{"status": {"item": I, "is": "waiting", "on": W, "state": S?}}` | a claim when it names a state (sent back: the item is in `sent-back`), else a decision; the item is remembered as waiting on W |
| `{"status": {"item": I, "is": "declined", "says": ...}}` | a decision, with why |
| `{"ask": {"item": I, "question": Q}}` (or waiting `on: owner`) | an Inbox entry (kind `resident`, a question: approve is yes, deny is no, with a note); the item waits on the owner; the answer wakes it and is in its next turn. `accept: all` never answers it |
| `{"answer": {"message": M, "says": ...}}`, `{"claim": ...}` | as from any block, marked with its session and model |

The claims are checked after the run, by ergostat, as every block's are; contradicted ones count against its trust.
A resident that keeps not doing the work is caught by `stall:` on the goal it serves (its items stay, its turns
unhandled grow, and the goal reads stuck with why).

### 6. Handoff, crash and restart

- **Handoff.** When a turn ends with the session's context (the last request's input, cache read and cache written
  tokens) at or past `handoff:`, the same run asks the session to write its state for its successor (plain text). It
  is recorded on the resident's object (`ergostat.resident.handoff`: `note`, `context`, `from_session`), the session is
  ended (`session.ran`), and the next turn starts a fresh session with that state appended to its system prompt
  ("Where your predecessor left off").
- **Restart.** A wrapper started again (an engine restart, a crash, its block's definition changed: its command carries
  a hash of the block, so a change restarts it) resumes the same session (`--resume`), its transcript copied on from
  where it was.
- **A session that cannot be resumed** (Claude Code ends at once) is replaced at once by a fresh one from the last
  state written, in the same turn.

**Decision: no handoff on a crash or a stop.** A crashed session cannot be asked anything, and asking on every stop
would spend tokens at every engine restart; Claude Code keeps the transcript, so resuming is cheaper and loses less.

### 7. Records

- **The session** is an item, `session/NAME-<id>` (`session.started`, `session.ran`), its transcript copied as it
  grows and folded into `claude.*` events by the transcript reader, as an ad-hoc `ai` block's sessions are. One per
  session: a handoff starts the next.
- **Every turn is a run** (`ergostat.run`), caused by what woke it (`woke`). Its `agent.started` carries `session`,
  `turn` (its number) and `saw` (what the batch held, bounded: its items, how many events are new, the answers); its
  `agent.ran` carries its `ai` (tokens, the turn's own cost, the model). Claims name the session.
- **The resident's object**, `ergostat.resident/NAME` (built-in materialization `ergostat.resident`, sealed): `started`,
  `turn`, `turned` (its statuses, items unhandled and waiting, cost, context), `handoff` (the state written: *what it
  knows*), `asked`, `answered`, `stopped`; each `causedby` its run. Its fields fold `turns`, `cost_usd`, `handoffs`.
- **Its live state** between events (busy or ready, the run, since when, the batch) is `<state>/residents/NAME.json`,
  written by the wrapper, as a daemon's is `daemons.json`.

### 8. Bounds (invariant 6)

- **Budget**: each turn is a charged run: the day's `budget:` refuses a turn past `daily` (`budget.refused`), and a
  turn that spends past its reserve is stopped (T1). **Decision: no `--max-budget-usd` on the session**, since Claude
  Code applies it to the process's running total; a turn's spend is held by the run's cap and the day's budget
  instead, and by its timeout.
- **The AI hold** and the **run guard** (failed runs in a row hold an AI block) apply as to any `ai` block.
- **The breaker**: its runs from events count toward `most:` as any triggered block's; and `turns-an-hour:` refuses a
  turn past it (said as a decision: what waits goes to the next turn).
- **Throttle**: it takes a turn only when woken, so it costs nothing idle; `gap:` is the least time between turns
  (wakes during it batch up); a wake with nothing new spends nothing.
- **Actions**: only its `actions:`, served by ergostat's MCP server; the session is gated as any `ai` block's
  (`--restricted`, `dontAsk`, the deny list). The server reads the file the wrapper rewrites each turn, so an action is
  asked for by that turn's run (its record, its fencing, its risk score name the turn).

### 9. The API for the page

- `GET /api/resident/NAME`: `state` (busy, ready, starting, stopped), `live` (its run, since, the batch, its turn,
  context), `queue` (what waits for its next turn, the owner's words first), `object` (its state item's fields: its
  last handoff's `note`, `unhandled`, `waiting`), `session` (the current session item), `conversation` (its latest
  `claude.*` lines), `goals`, `asks` (its questions waiting in the Inbox), `config`.
- **Chat**: the existing `POST /api/message` with `{"text": ..., "about": "block.NAME"}` (or the bare name): an
  `ergostat.message` routed to the block. It wakes the resident, goes first in its next turn, and is answered with an
  `answer` line (the message's state `answered`). No second endpoint.
- **The model query** (story 13): on a block, the readings `resident`, `turn state`, `busy since`, `batch`, `queued`,
  `turn`, `session`, `state item` (plus `spend today`, as any block's); the step `queue` after a resident block
  (`all | where kind = block and name = integrator | queue | as table`): rows `arrived`, `kind` (message, answer,
  event, item), `type`, `item`, `text`, `from`, `id`, `priority`, `block`.

## Invariants

- **2, three roles:** the resident is a controller; its valves are its `actions:`; nothing else acts.
- **3, agents fill roles:** the block is the role; the resident session is the agent filling it (rung: AI), and a
  person or a program could fill it instead.
- **4, the rung shown:** its agent's kind, as every block's.
- **6, the same discipline:** measured (each turn a run, its cost, its claims checked), bounded (budget, hold, breaker,
  turns an hour, timeout), acting only through granted valves.
- **12, nothing of its own accord:** nothing is resident unless the model says so; an empty install runs none.

## Not built

- Several sessions of one resident, each holding its own items (a session per item, or per topic), re-entry and a lead
  over a desk: [re-entrant-residents.md](re-entrant-residents.md), built as a prototype on 2026-12-04.

- Delivering a message mid-turn (into the running turn, as `ergostat session` does live): it waits for the next
  turn, as the owner asked ("owner chat messages go to the front of the next batch").
- A handoff asked on a stop.
