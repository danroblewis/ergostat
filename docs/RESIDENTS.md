# Residents: the kinds you can build now

A **resident** is an `ai` block filled by long-lived Claude Code sessions instead of one `claude -p` a run: a
session wakes when the work it holds has news, works it through its valves, says where each item stands, and goes back
to sleep; the same conversation is taken up again (`--resume`) when that work comes back. Every session is measured
(turns, context, cost), bounded (`gap`, `turns-an-hour`, the day's budget, `most` sessions) and acts only through the
valves the owner granted (invariant 6). The design: [proposals/re-entrant-residents.md](proposals/re-entrant-residents.md)
(its sections 15 to 18 say what was built), SPEC §9.3. Built as a prototype ahead of approval, at the owner's
instruction of 2026-12-04; the owner decides.

Six kinds, each with its YAML and the example to run. Each example is copied to a folder of its own and run there
with its own `ERGOSTAT_HOME` and VictoriaMetrics, never your own. The desk and the review run **without
AI** (a scripted stand-in plays Claude Code, nothing spent):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/NAME-claude uv run --project /path/to/ergostat ergostat run --foreground --port PORT
```

(`CLAUDE_CONFIG_DIR` keeps the stand-in's transcripts out of your own `~/.claude/projects`), or **live**: the same line
without the three settings, with `claude` signed in. The integrator runs live only; the watcher needs no AI. Each
README has its lines, copy-pasteable, what you will see, and what a live run cost.

| Kind | What holds what | Example |
|---|---|---|
| One session | one conversation holds every item in its states | `examples/resident-integrator` |
| A session per item, or per topic | a session for each ticket, or for each value of a field (affinity) | `examples/resident-desk` (the desk) |
| A pool, fan-out and fan-in | a lead splits work into parts; a pool of sessions writes them side by side; a rule gathers | `examples/resident-review` |
| A lead over a milestone | a session per milestone, given the milestone's tickets as its members | `examples/resident-desk` (the lead) |
| One agent, several blocks | one session of an agent fills every block naming it, each block's work under its name | `examples/resident-agent` |
| A watcher of Claude Code | not a resident: a collector that makes your own Claude Code sessions, subagents and workflows into session items | `examples/claude-code-watch` |

## 1. One session

The integrator holds every change that is requested, ready or failed, in **one** conversation: it merges, sends back,
rejects duplicates and spawns builders, remembering what it decided last time. Past `handoff` tokens it writes its
state and a fresh session takes over from it.

```yaml
integrator:
  type: ai
  agent: integrator-ai
  prompt: prompts/integrator.md
  resident:
    items: {materialization: change, states: [requested, ready, failed]}
    handoff: 40000
    gap: 15s
    turns-an-hour: 40
  on: {event: [change.requested, change.ready, change.failed], emits: []}
  every: 5m                      # its heartbeat: a turn on what stays unhandled
  actions: [merge, send-back, reject, message, spawn-builder]
  tools: []
  out: [flow.merges, flow.builds, flow.sent-back, flow.rejections]
  affects: goal.ready-merged
```

Run: `examples/resident-integrator/README.md`.

## 2. A session per item, or per topic

`sessions: {by: ...}` shares the items out. `by: item` gives each item a session of its own; `by: topic` (a field the
materialization declares) gives each value its session, so the login session keeps what it learned on ticket/1 for ticket/3.
A ticket reopened a week later goes back to the session that held it, its conversation resumed (`keep:`).

```yaml
desk:
  type: ai
  agent: desk-ai
  prompt: prompts/desk.md
  resident:
    items: {materialization: ticket, states: [open, working, blocked, reopened], with: [milestone]}
    sessions:
      by: topic                  # one | item | a declared field
      most: 3                    # sessions holding tickets at once; more wait for a session
      items-each: 2              # a full topic opens a second session (login-2)
      warm: 10s                  # its process kept open after a turn
      idle: 90s                  # a session holding nothing this long is ended
      keep: 1d                   # and taken up again for its tickets within this
  on: {event: [ticket.opened, ticket.reopened, ticket.replied], emits: []}
  actions: [start, resolve, block, reply]
  tools: []
  out: [flow.resolutions]
  affects: goal.tickets-answered
```

Run: `examples/resident-desk/README.md` (the desk and its lead together; with the stand-in, the page **Desk** in a
minute: five tickets resolved by four desk sessions, ticket/3 reopened and back to its login session, the milestone
closed 2 of 2; live, sonnet, about $0.33 to $0.91 for three minutes).

## 3. A pool: fan-out and fan-in

Claude Code's subagent pattern as a control system. The **lead** (a session per change) splits a change into parts
with its `open-part` valve (fan-out); the **pool** (a session per part, `most: 2`, `at-once: 2`) writes two parts at
the same time, each in its own process, a third waiting for a seat; the **gather rule** (a program block, rung *rule*)
moves the change on once every part is done (fan-in); a **reviewer** (another agent) approves or sends it back, and
the lead's same session revises.

```yaml
pool:
  type: ai
  agent: pool-ai                 # haiku: the parts are small
  prompt: prompts/pool.md
  resident:
    items: {materialization: part, states: [open], with: [change]}
    sessions: {by: item, most: 2, at-once: 2, warm: 5s, idle: 30s, keep: 1h}
  on: {event: [part.opened], after: 2s, emits: []}     # the lead's parts taken up together
  actions: [finish-part]
  tools: []
  out: [flow.parts-written]
  affects: goal.parts-written-soon
gather:
  type: program
  agent: rules                   # kind: rule
  run: python3 sim/tracker.py gather
  on: {event: [part.done], emits: [change.gathered]}
  affects: goal.changes-delivered
```

`check` says what the gather rule does (*moves change items to gathered, inside stock changes-open: a move within one
stock, which no flow counts*). Run: `examples/resident-review/README.md` (with the stand-in, the page **Review**:
change/1 split, written two parts at a time, gathered, sent back once, approved and closed in 17 s; live, one change
for about $0.07 to $0.13).

## 4. A lead over a milestone

A resident's items may bring their related items along (`with:`, a relation either way). The lead holds a milestone
`with: [tickets]`: each turn it sees the milestone's tickets and their progress, opens the tickets the milestone needs
(the desk's sessions take them up), and a ticket's news (resolved, blocked) is news for the milestone's session.
It asks to close the milestone with a summary; the tracker closes it only when every ticket in it is resolved.

```yaml
lead:
  type: ai
  agent: lead-ai
  prompt: prompts/lead.md
  resident:
    items: {materialization: milestone, states: [planned, working], with: [tickets]}
    sessions: {by: item, most: 2, warm: 10s, idle: 2m}
  on: {event: [milestone.planned, ticket.resolved, ticket.blocked], emits: []}
  actions: [open-ticket, close-milestone, note-milestone]
  tools: []
  out: [flow.tickets-from-lead, flow.milestones-closed]
  affects: goal.milestones-delivered
```

Run: `examples/resident-desk/README.md`.

## 5. One agent filling several blocks

`resident:` on an **agent**, not a block (owner, 2026-12-05: "treat resident agents like daemons ... they fill multiple
roles, which means they receive events from multiple sources and emit events to multiple places"). One long-lived
session fills every `ai` block naming that agent: here the triage **controller** and the fixer **actuator**. What it
learned triaging a report it still knows when it fixes it.

```yaml
agents:
  fixer-ai:
    kind: ai
    model: haiku
    resident: {handoff: 60000, gap: 5s, turns-an-hour: 60}   # the session's bounds, said once, on the agent

blocks:
  triage:
    type: ai
    agent: fixer-ai
    role: controller
    prompt: prompts/triage.md
    resident: {items: {materialization: issue, states: [new]}}      # what this block is responsible for
    on: {event: [issue.reported], emits: []}
    actions: [triage, decline]
    affects: goal.reports-triaged
  fixer:
    type: ai
    agent: fixer-ai
    role: actuator
    prompt: prompts/fixer.md
    resident: {items: {materialization: issue, states: [triaged]}}
    on: {event: [issue.triaged], emits: []}
    actions: [fix]
    affects: goal.bugs-fixed
```

- **One daemon, one session.** Ergostat adds one daemon, `resident.fixer-ai`, which takes the runs of both blocks. Its
  object is `ergostat.resident/fixer-ai`; its session `session/fixer-ai-...`.
- **Woken by either.** Each block keeps its own triggers. Runs that come together, or during the `gap`, are one turn.
- **One message, a section per block**: `# Block triage: controller; its valves: mcp__actions__triage, ...`, then that
  block's own owner's messages, answers, goals and items. A block not woken is shown too (*not woken this turn*), so the
  session sees all the work it is responsible for.
- **Each block stays its own.** An action is recorded as asked by the block whose valve it is (`triage` by triage, `fix`
  by fixer), never by the other; a status line about an item goes to the run of the block that holds the item; the
  turn's cost is shared between the woken blocks' runs by what each was given. So each block's runs, claims and cost
  read as before (invariant 6).
- `check` says it when a block that shares a session also says `handoff`, `gap`, `turns-an-hour` or `sessions` (they
  are the agent's), when the agent is not `kind: ai`, or when a block has the agent's name.

Run: `examples/resident-agent/README.md`. Without AI it takes about half a minute.

## 6. A watcher of Claude Code

Not a resident, but how your own Claude Code work becomes items beside them: a program block with a daemon,
`python -m ergostat.claude_watch`, reads one Claude Code project folder **read-only** and records each session, each
subagent (its `parent`, its depth) and each workflow (its phases; its agents under it) as `session` items, with turns,
tokens and an estimated cost (charged to no budget). Sessions ergostat itself started are never recorded again (it
names them in `claude-sessions.jsonl` in its state folder), and their subagents are under ergostat's own item; nor
are any other model's on the machine (each also named in `$ERGOSTAT_HOME/claude-sessions.jsonl`).
`--transcripts state` copies the conversations too (unscrubbed: your choice).

```yaml
watch:
  type: program
  agent: watcher                 # kind: program
  daemon:
    run: python3 -m ergostat.claude_watch --root ~/.claude/projects/-Users-you-yourproject --state .state/watch.json --since 2d --most 200
```

Run: `examples/claude-code-watch/README.md` (a made-up folder played live, no AI: the page **Subagents**, one
session, seven subagents two deep and a workflow in about two minutes; then your own folder). Try it alone first,
writing nothing but its state file:

```sh
uv run --project /path/to/ergostat python -m ergostat.claude_watch --root ~/.claude/projects/-Users-you-yourproject \
  --state /tmp/watch.json --once | head
```

**Its objects and its process** (`--objects`): what each session holds (files read, edited, verified by a test
after their last edit, committed; test commands; commits; todos), each an item, and the phase of its process
(orient, edit, verify, fix, commit; at a stop done, asking or gave-up). With Claude Code's hooks in one project of
yours, a session stopping with work open is sent back with what is open, and a call past a limit is refused:
`examples/claude-code-loop`, docs/CLAUDE-CODE-LOOP.md.

## Reading what they did

- **The agent page** (`/agents/NAME`): *shared as* says when its session is its agent's (*one session of fixer-ai,
  filling triage and fixer*), and *Its conversation* is that one session, the same on each of the agent's blocks; its sessions, live first (key, holds, context, last turn), its turns, its cost.
- **A session's page** (`/session/ID`): what it holds now, its questions in the Inbox (each opens it), its conversation, a box to say something to it (not for a
  watched session: ergostat did not start it).
- **An item's page**: the sessions that worked it (`sessions`), each step said by the block that took it.
- **The Inbox**: a session's question links to that session.
- The model query: `all | blocks | where resident | sessions | as table`, `all | item ticket/3 | items | follow
  held_by`, `all | materialization session | items | where observed_as | count by observed_as, state | as table`.
