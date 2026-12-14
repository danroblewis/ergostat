# A resident integrator: one long-lived AI agent holds a factory's merge flow

A small software factory's merge flow, its controller a **resident agent**: one long-lived Claude Code session that
fills the integrator's role continuously, like a teammate who stays (SPEC §9.3, *A resident*;
[docs/proposals/resident-agents.md](../../docs/proposals/resident-agents.md)). It is given the state of its work as
messages, acts only through its valves, carries its session forward and hands it off when its context grows, and the
owner can talk to it.

## The model

- **Changes** (materialization `change`): requested, building, ready (suite passed), failed (suite failed), then merged,
  sent back or rejected. A synthetic stream (`feed`, a program every 3 s, from `sim/scenario.json`) says what
  requesters ask for, what builders push and what suites find.
- **Stocks and flows**: requested → building → ready → merged (and rejected), building → failed → sent back.
- **The goal** `ready-merged`: no ready change waits (`ready-changes <= 0`), with `stall:` so an integrator that keeps
  not merging reads stuck.
- **The integrator**, `type: ai` with `resident:`: responsible for the changes in requested, ready and failed; woken
  by their events (batched while it is busy) and every 5 minutes (its heartbeat); bounded by `budget: {daily: 3,
  max-cost: 0.6}`, `turns-an-hour: 40`, `gap: 15s`. Its rung: an AI agent (`integrator-ai`, sonnet).
- **Its valves** (`actions:`, each `python3 sim/repo.py VERB`, against the simulated repository `sim/state/repo.json`):
  `merge` (refused on a conflict: a file the change touches changed on main after its base, saying which change did
  it), `send-back` (with a reason), `reject` (with why), `message` (to the requester) and `spawn-builder` (a builder
  takes a requested change; the stub `builder` block makes it ready 20 s later).
- **The cases** in the scenario: change/1 and change/4 solve the same problem (retrying fetches: one canonical, the
  other rejected as its duplicate); change/2 and change/3 both change `config/load.py` (one merges, the other conflicts
  and goes back to rebase); change/5's suite fails; change/6 is requested and nobody builds it; change/7 builds on
  change/1; change/8 overlaps both.

## Running it

It runs the real Claude Code (`claude` signed in). In its own state folder and with its own VictoriaMetrics, never
the ones you use (CLAUDE.md):

```sh
cp -R /path/to/ergostat/examples/resident-integrator /tmp/ri && cd /tmp/ri
victoria-metrics -storageDataPath=/tmp/ri-vm -httpListenAddr=127.0.0.1:18431 &
export ERGOSTAT_HOME=/tmp/ri-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18431
uv run --project /path/to/ergostat ergostat run --foreground --port 18790    # python3 must find ergostat: run it under uv
```

**How long to wait.** Give it about 5 minutes before reading the page: the timeline below ends at 234 s. Its one session never ends for being idle (it ends only at a handoff, and its successor takes over). The scenario plays out over about 4 minutes; then the integrator idles (no turns, nothing spent) until its heartbeat.
Talk to it with `ergostat message --about block.integrator "..."` (or the page's `POST /api/message`). Read it with
`GET /api/resident/integrator`, `ergostat item ergostat.resident/integrator`, its session's item
(`session/integrator-...`, its transcript), and the claims (`ergostat claims`). To see a handoff in a short run, lower
`handoff:` (the live run below set it to 10000 while running: the wrapper restarted, resumed the session, and handed
off at the next turn's end). `sim/state/` holds the repository and the feed's place; delete it to start over.

**Cost.** The live run below cost **$0.20** in all over its 7 turns and one handoff with sonnet (about 4 minutes); each turn takes the batch plus the
growing conversation (most of it cache reads). Idle, it costs nothing.

## The live run (2026-12-04)

Real Claude Code 2.1.333, sonnet, its own `ERGOSTAT_HOME` and VictoriaMetrics; times from the first event.
`handoff:` was 40000 at the start and lowered to 10000 at 40 s, while it ran.

| t | Turn | Given | What it did | Checked |
|---|---|---|---|---|
| 3 s | 1 (event) | change/1, requested | spawned a builder (racing alice, who pushed her own at 6 s): *waiting on builder* | a decision |
| 6 s to 21 s | (busy, then `gap:`) | | change/2 to change/6 arrived: 12 events wait in the record | |
| 21 s | 2 (event) | **one batch of six**: change/1 to change/6 | merged change/1 (main v1) and change/2 (v2); **rejected change/4: "duplicate of change/1 ... already merged and covers retrying fetch() with backoff"**; tried change/3, refused for a conflict in config/load.py with change/2, sent it back to rebase onto v2; sent change/5 back with its failing test; spawned a builder for change/6 | 2 claims verified (change/1, change/2 merged) |
| 29 s | | the owner: "what are you waiting on right now, and is anything blocked on me?" (`ergostat message --about block.integrator`), routed while turn 2 ran | | |
| 48 s | 3 (event) | the owner's message first, then change/6 (ready) | answered: "Nothing is blocked on you. I'm waiting on carol to rebase change/3 ... and on erin to fix change/5 ..."; merged change/6 (v3) | message answered; claim verified |
| 52 s | | | its block changed (`handoff: 10000`): the wrapper drained and stopped; two wakes found nothing new: no turn, nothing spent | |
| 151 s | 4 (event) | change/7, requested | the wrapper started again and **resumed the same session** (`how: resume`); it saw change/7 builds on change/1 and is no duplicate; spawned a builder. Its context, 12252 tokens, was past `handoff:` | |
| 154 s | (handoff) | "write your state for your successor" | wrote its state: what it merged, that change/1 is the canonical fetch retry ("any further fetch-retry request is probably a duplicate too"), what waits on carol, erin and the builder, the owner's question; recorded as `ergostat.resident.handoff`, its session ended (`session.ran`) | |
| 169 s | 5 (event) | change/7, ready; a **fresh session** from that state (`how: handoff`) | merged change/7 (v4) | claim verified |
| 211 s | 6 (event) | change/8, "make fetch retries configurable" (net/fetch.py, config/load.py) | "not a duplicate (it extends change/1)": spawned a builder | claim verified (building) |
| 234 s | 7 (event) | change/8, ready | merged it (v5), and **told carol** her change/3 should now rebase onto v5 (it knew from the handoff that change/3 waited on her) | claim verified |

At the end: change/1, 2, 6, 7 and 8 merged; change/4 rejected as a duplicate; change/3 and change/5 sent back. Ten
runs (three were wakes with nothing new: no turn, $0), seven turns, one handoff, six claims all verified, none
contradicted. The two sessions are items (`session/integrator-f63d9240`, ended at the handoff, 113 `claude.*` events;
`session/integrator-1a5c3ca9`, 69), each turn a run whose `agent.started` says its session, turn and what it saw.

A dry run with the scripted stand-in (merging whatever is ready) shows the other side: the simulated repository
refuses the conflicting and duplicate merges, and those `done` claims come back **contradicted** ("change/3 is ready,
not merged").

## Tests

`tests/test_resident.py` runs the same machinery with a scripted stand-in for Claude Code
(`tests/resident_fake_claude.py`, the same stream-json), never a real model: batching while busy, the owner's message
first, a question redelivered until answered, handoff and resume, stall, the day's budget, turns an hour.
