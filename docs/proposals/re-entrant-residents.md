# Re-entrant residents: long-lived AI sessions bound to the work they hold

Status: **proposal, 2026-12-04**, to be built today as a prototype at the owner's instruction of 2026-12-04 (the owner is
away until 6pm and asked for a working prototype built completely; the owner decides). It extends the resident agent
as built ([resident-agents.md](resident-agents.md), SPEC §9.3, story 13); its page needs no new component (the Bible
check: [bible/proposals/resident-sessions.md](../bible/proposals/resident-sessions.md)).

## 1. The idea, in plain words

Today a resident is **one** long-lived Claude Code session filling one controller's role: the integrator holds every
change in its states, in one conversation. The owner's idea (2026-12-04, condensed):

- A resident **bound to an item**: one session for one ticket in a queue, which wakes whenever that ticket has news,
  and goes back to sleep in between. A week later the ticket is reopened; the *same* conversation wakes up, still
  knowing what it tried. That is what **re-entrant** means here: the work comes back into a session that left off.
- A session may hold **several** items at once (one session working three login tickets, keeping what it learned on
  the first for the second).
- Residents bound to **bigger things**: a milestone of a project, a topic.
- A resident that **hands work out** to per-item residents and **gathers** what they found: Claude Code's subagent
  pattern (fan-out, fan-in), but as a control system, every part of it measured and bounded.
- Separately: **watch Claude Code's own subagents** (what a session spawned, their transcripts, cost and results) as
  items in ergostat.

An example to hold in mind throughout. A support desk gets tickets about *login*, *billing* and *docs*. The **desk**
resident keeps one session per topic: the login session holds ticket/1 and ticket/3; the billing session holds
ticket/2. A **lead** resident holds milestone/1 ("release 1.4: fix this week's login problems, and write the release
notes"); it opens ticket/4 (login) and ticket/5 (docs) for it, which the desk's sessions take up. When both are
resolved, the lead reads their results and closes the milestone with a summary. On Friday ticket/3 is reopened: it
goes back to the login session, which resumes its conversation and says "this is the 2FA code again; last time the
clock skew was the cause".

## 2. The words

| Word | Means | Example |
|---|---|---|
| **resident** | an `ai` block with `resident:`: one role, filled by long-lived sessions (as built) | `desk` |
| **session** | one Claude Code conversation (its id, its transcript), an item `session/desk-login-1a2b3c4d` | the login session |
| **key** | what decides which session an item goes to: the item itself, a field of it, or a pool's seat | `login` (the topic) |
| **holds** | the items a session is responsible for now | ticket/1, ticket/3 |
| **process** | the running `claude -p` behind a session: **open** while it works or is kept warm, **closed** between; a closed session is taken up again with `--resume` | |
| **round** | one run of the block: every session with news takes a turn, side by side | run 7: login and billing took turns |
| **ended** | a session that holds nothing and was idle long enough; it can still be **taken up again** within `keep:` | the billing session, 30 minutes after ticket/2 |
| **members** | the items related to a held item, given with it (`with:`) | milestone/1's tickets |

"Ended" and not "retired": NOTES.md keeps *retired* for a role whose agent is gone (invariant 4). A session is an agent
filling a role, not a role.

## 3. The YAML

`resident:` keeps every key it has (`items`, `handoff`, `gap`, `turns-an-hour`) and gains two: `sessions:` (how items
are shared out between sessions) and `with:` under `items:` (the related items each held item brings along). With no
`sessions:` a resident is exactly as built: one session holding everything (`by: one`), so the integrator example
does not change.

```yaml
blocks:
  desk:
    type: ai
    agent: desk-ai
    prompt: prompts/desk.md
    resident:
      items: {projection: ticket, states: [open, working, reopened], with: [milestone]}
      sessions:
        by: topic           # one | item | pool | a field of the item (here: one session per topic)
        most: 3             # sessions holding items at once; more items wait for a session
        items-each: 3       # items one session holds at once
        turns-at-once: 2    # sessions taking a turn at the same moment, in a round
        warm: 5m            # its process kept open after a turn (the prompt cache lives about this long)
        idle: 30m           # a session holding nothing this long is ended
        keep: 7d            # an ended session is taken up again (--resume) for its items within this
      handoff: 60000        # per session, as built
      gap: 15s
      turns-an-hour: 60     # for the whole block: a breaker on the role
    on: {event: [ticket.opened, ticket.reopened, ticket.replied], emits: []}
    every: 5m
    actions: [start, resolve, block, reply]
    tools: []
    out: [flow.resolutions]
    affects: goal.tickets-answered
    timeout: 15m
```

| `sessions.by` | Which session an item goes to | Defaults |
|---|---|---|
| `one` (none) | the one session: as built | `most: 1`, `items-each` 40 (the batch's own limit) |
| `item` | a session of its own per item | `items-each: 1` (fixed), `most: 4` |
| a field (`topic`, `customer`, `milestone`) | the session for that field's value: **affinity**. An item with no value goes to the key `none` | `items-each: 5`, `most: 4` |
| `pool` | any session with room: the one holding fewest, ties to the one that took a turn last (its cache is warm) | `items-each: 5`, `most: 4` |

**Sticky.** Once an item is given to a session it stays with it until it leaves the states (finished, or moved
elsewhere). A full key (its session holds `items-each`) opens a second session for the same key (`login#2`), while
`most` allows; past `most`, the item **waits for a session**, said in the queue (kind `seat`) and in the resident's
reading `waiting for a session`. Nothing is ever moved from one live session to another.

**Re-entry.** When an item leaves the states its binding is kept (`bound` on the resident's object). If it comes back
(reopened) while its session is live, it goes back to it; if that session ended within `keep:`, the session is **taken
up again** (`--resume` its id, the same transcript); past `keep:` (or when Claude Code cannot resume it) a fresh
session for the key starts, given the old session's last handoff note and what it last said of the item.

**`with:`** names relations of the item's projection (SPEC §5a, *Relations*: a declared field, or its derived inverse).
Each held item is given with its related items, briefly: id, state, the fields its projection shows, and for a group,
its progress (`spec/grouptally.py`: done, in progress, waiting, of the total). The lead below holds milestones `with:
[tickets]` (the inverse of the ticket's `milestone`); the desk holds tickets `with: [milestone]`.

**Refused by `check`** (`bad-resident`): `sessions:` keys it does not know; `items-each` with `by: item` other than 1;
`by:` a field the projection does not declare; `turns-at-once` above `most`; `with:` a name that is no relation of the
projection either way; `sessions:` without `items:` (nothing to share out).

## 4. How it runs

### 4.1 A round: one run, the sessions with news each take a turn

As built, every wake of a resident is **one run** of its block (`agent.started`, `agent.ran`, its cost, its claims
checked), handed to its wrapper; the engine never runs a block twice at once, so what arrives meanwhile waits in the
record. That stays. What changes is inside the wrapper: the run is a **round**.

1. **Share out.** `resident/assign.py` (new, a pure function) reads the items now in the states, the bindings so far
   (`bound`, `sessions` on the resident's object) and the keys' rules, and says: which new items go to which session
   (sticky), which items left (released, binding kept for re-entry), which wait for a session, which sessions to start
   or take up again. Each change is recorded on the resident's object (`ergostat.resident.assigned`, `.released`)
   and on the session item (its `holds`, below).
2. **Each session's batch.** `batch.compose(..., key=K)` works out what session K is given, from the model, as built
   (level-triggered), but only for **its** items (5.1). A session whose batch has nothing new takes no turn.
3. **Turns side by side.** The sessions with news take their turns, at most `turns-at-once` at a time (a thread each),
   the owner's messages first, then the oldest unhandled news. Each turn is the turn as built: its process opened (or
   taken up again with `--resume`), the batch sent, the result read, its status lines made claims, decisions and
   asks, each naming its session. The round's cost is the sum of its turns' result lines (`costs/ai.Usage` already
   sums several result lines of one run, as a handoff's does today).
4. **After.** Each session past `handoff:` hands off (as built, per session). Processes idle past `warm:` are closed
   (the session stays; the next turn resumes it). Sessions holding nothing past `idle:` end (`session.ran`, `why:
   idle`).

**Decision: rounds, not a run per session.** A run per session needs the engine to run one block several times at once,
keyed by session (it does so only for leased items, `"block item"` in `engine.running`), and to map each waking event to
its session before the run: a change to a 3,400-line engine that one agent cannot make safely in a day. A round keeps
the engine as it is; its cost is that a slow turn holds back the next round's wakes for the other sessions. That cost is
**measured**, not guessed: each turn records `waited` (seconds from the oldest news in its batch to its turn's start),
and the agent page draws it (6.1). Lanes in the engine are the next step if a long run shows a session's p90 wait above
twice the median turn (section 11, question 1).

### 4.2 What a session is given when it wakes

In order, as built, for its own items only:

1. **the owner's words**: a message about its session (`session/desk-login-...`), about an item it holds
   (`ticket/3`), or about the block (`block.desk`: to every live session holding items; section 11, question 2);
2. **the Inbox's answers** to its own questions (asks carry its key);
3. **the goals** its block serves;
4. **its items**, each with its fields, its `with:` members, what happened to it since **this session's** last turn
   (the "since" mark is per session: `seqs: {key: seq}` on the resident's object, where `seq` was one number), turns
   unhandled, what the session said of it last, and one of four marks:
   - `NEW to you` (first time in this session);
   - `BACK to you` (re-entry: "you worked this before; you last said: resolved, clock skew on the phone");
   - `FROM an ended session` (past `keep:`: the old session's last note and what it said of the item);
   - none (still yours, with news).
5. **"Also happened"** only for `by: one` (as built). A session of many never gets the other sessions' news.

The resident protocol (`wrapper.PROTOCOL`) gains two lines: "you hold only the items below; other sessions hold the
rest", and, for a session given members, "the members are another role's work: read their state and results, act
only through your valves".

### 4.3 Resume, context, handoff

- **Resume.** A closed process is opened again with `--resume SESSION_ID`, its transcript copied on from where it was
  (as built for a restart). Claude Code keeps transcripts on disk, so this costs nothing but the next turn's prompt
  read (cheaper when the cache is still warm: hence `warm: 5m`).
- **Context.** Each session's context is measured at every turn (as built: the last request's input, cache read and
  written tokens). It is the session's own field (`context`) and its row on the agent page.
- **Handoff** is per session, as built: past `handoff:`, the session writes its state; the next turn of that key starts a
  fresh session with the note appended, holding the same items. We never send Claude Code's own `/compact`: the
  handoff is ergostat's compaction, written down and recorded (`ergostat.resident.handoff`, now with `key`).
- **Ending.** A session holding nothing for `idle:` ends: its process closed, `session.ran` with `why: idle`. No note
  is asked (it would spend tokens for nothing most of the time); its transcript is its memory if it is taken up again.

### 4.4 The hierarchy: a lead over the desk (fan-out, fan-in)

Two resident blocks, two loops, one control system:

```
            milestones planned ──► lead (AI, resident, a session per milestone) ──► open-ticket ─┐
                ▲                          ▲ members' results (with: [tickets])                  │
                │                          │                                                    ▼
 the owner's    │                       tickets resolved ◄── desk (AI, resident, a session per topic) ◄── tickets open
 milestones ────┘                                                                                ▲
                                                                     customers' tickets (a disturbance)
```

- **Fan-out** is a valve: the lead's `open-ticket` action records `ticket.opened` with `milestone: milestone/1`. The
  ticket is an item in the desk's states, so the desk wakes and the ticket is given to its topic's session. Nothing
  passes between the two sessions except through the record.
- **Fan-in** is measurement: the ticket's `milestone` relation is a group, so milestone/1's progress (done 1 of 2) is
  counted by the item index, and the lead is woken by `ticket.resolved` (its `on:`) and given the milestone `with:
  [tickets]`: each member's state and `result` field. When all are done it closes the milestone with a summary built
  from the results (`close-milestone`); that `done` is a claim, checked against the record.
- **In control terms** it is a cascade: the outer loop (the lead holding `milestones-open <= 0`) acts by adding work to
  the inner loop's stock (open tickets), which the inner loop (the desk holding `tickets-open <= 2`) works off. The
  customers' tickets are a **disturbance** to the inner loop (an inflow no valve of ours controls: invariant 7); the
  lead's tickets are a controlled inflow. The Dynamics view draws both flows into `tickets-open` (the lead's through
  its valve).
- **Bounded fan-out.** A lead that opens fifty tickets does not start fifty sessions: the desk holds at most `most`
  sessions of `items-each` items, the rest wait for a session (a visible stock), the goal on open tickets breaks and its
  `stall:` reads stuck with where. That is saturation, drawn as such (commanded more than moved).

The lead's YAML:

```yaml
  lead:
    type: ai
    agent: lead-ai
    prompt: prompts/lead.md
    resident:
      items: {projection: milestone, states: [planned, working], with: [tickets]}
      sessions: {by: item, most: 2, warm: 2m, idle: 10m}
      handoff: 60000
      gap: 20s
      turns-an-hour: 30
    on: {event: [milestone.planned, ticket.resolved, ticket.blocked], emits: []}
    every: 10m
    actions: [open-ticket, close-milestone, note-milestone]
    tools: []
    out: [flow.tickets-from-lead, flow.milestones-closed]
    affects: goal.milestones-closed
    timeout: 10m
```

### 4.5 Rungs and the ladder

Each resident block shows its agent's kind (invariant 4): `lead` and `desk` are filled by agents of kind **ai**. The
sessions are that one agent filling one role many times over; they are not roles (invariant 3) and adding a session is
not designing the system: the owner's `sessions:` says how many may exist. The `by:` key is where the refactor path
(invariant 5) will later act per key: a topic whose tickets a program can answer (password resets) could be filled by a
program while the others stay AI. Not in this prototype (section 11, question 5).

### 4.6 Bounds (invariant 6)

| Bound | On | As built or new |
|---|---|---|
| `budget: {daily, max-cost}` | the model's day, and each run's reserve | built. **New**: a round starts a turn only while what the round spent plus that session's last turn cost (none yet: the block's median turn) is within the run's reserve; the rest are **put off** to the next round, first in line, said as a decision ("put off: login, billing: the round's reserve, $0.60, is spent") |
| `turns-an-hour` | the whole block | built (counts turns, not rounds) |
| `most`, `items-each` | sessions and what each holds | new: past them, items wait for a session |
| `turns-at-once` | Claude processes taking a turn at once | new |
| `warm` | how long an idle process stays open | new: open processes are at most `most` |
| `timeout` | the round | built: each turn is given what remains of it |
| actions, the AI hold, the run guard | as built | as built |

## 5. Records: what the owner can look at

### 5.1 The session item (built-in projection `session`)

Each session stays an item, `session/NAME-KEY-<sid8>` (`KEY` left out for `by: one`, so the integrator's are unchanged),
`session.started` (`how`: fresh, resume, handoff, again: taken up after it ended), `session.ran`. New events about it,
written by the wrapper:

- `session.assigned` `{item, key}` and `session.released` `{item, why: finished | moved}`: they fold its field
  **`holds`** (the items it holds now);
- fields `resident`, `key`, `context`, `turns`, `cost_usd` (as built, folded).

The built-in `session` projection gains two **relations** (spec/ir.py `session_kind`): `holds` (any projection; its
derived inverse `resident_sessions`) and `parent` (a session; inverse `subagents`, used by section 7). So an item's page
finds the sessions that held it through its relations (`follow resident_sessions`), and its work log (`with
sessions`) includes them: the ticket's page shows the login session's conversation about it with no new panel.

### 5.2 The resident's object (`ergostat.resident/NAME`, sealed, as built)

New fields: `sessions` (key → `{session, session_id, holds, state: open | closed | ended, context, turns, cost_usd,
last}`), `bound` (item → key, kept `keep:` after release), `seqs` (key → the record's seq at its last turn), `notes`
(key → its last handoff note). New events: `ergostat.resident.assigned`, `.released`, `.waiting` (an item waits for a
session, and why: `most: 3 sessions hold 3 items each`), `.ended` (a session ended). `ergostat.resident.turn` and
`.turned` gain `key`, `session`, `waited`.

### 5.3 Its live state

`<state>/residents/NAME.json` gains `sessions`: key → `{state: busy | ready | closed, since, turn, context, holds}`.
`GET /api/resident/NAME` gains `sessions` (that, joined with the object's fields) and `waiting` (items waiting for a
session).

## 6. The page: panel kinds and components (no new component)

Every box below is a configured component of the Design Bible; the Bible check is
[resident-sessions.md](../bible/proposals/resident-sessions.md). New code is model-query readings and steps (ordinary
reviewed code, the Bible's 5.1a) and configuration in `ergostat/web/ui/src/lib/designs/current.json` (then `npm run
build`, `npm run check`).

### 6.1 The agent page of a resident with sessions (`/agents/desk`)

```
 desk                                                                                                         (A)
 AI agent, resident · a session per topic · 3 sessions, 1 busy · holds tickets-answered · on ticket.* events
 Now                                                                                                          (B)
 busy for 40s, a round of 2 · 1 waiting for a session · turn 14 · $0.42 today
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Its sessions now                                                                                             (C)
 session                     key      holds                          process  turns  context   cost   last turn
 session/desk-login-1a2b3c4d login    ticket/1, ticket/3, ticket/4   busy        6   31,200   $0.21   40s ago
 session/desk-billing-77e1f0 billing  ticket/2                       closed      2    9,800   $0.06   4m ago
 session/desk-docs-0c9d22aa  docs     ticket/5                       open        1    7,100   $0.03   1m ago
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Who worked on what, when                                                                                     (D)
 login    ██ t/1,t/3 ██      ███ t/1,t/3,t/4 ███          ██ t/3 ██
 billing   ███ t/2 ███
 docs                    ██ t/5 ██
          10:02         10:04          10:06         10:08
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Waiting for its next round                                                                                   (E)
 arrived   what                               session   from
 20s ago   ticket.replied ticket/2            billing   customer
 1m ago    ticket/6 (waiting for a session)   -         -
```

| Box | Component | Query (model query first) | Exists? |
|---|---|---|---|
| A | C8 Document (`agent` panel) | as today; the reading `about` says `a session per topic · 3 sessions, 1 busy` for a resident with `sessions:` | reading words: new |
| B | C8 Document (`now`) | as today, plus the readings `sessions live` and `waiting for a session` | 2 readings: new |
| C | C1 Table, `on: {click: link}` (B1: a row opens the session's page, the owner's rule of 2026-11-29: never a transcript beside the list) | `all \| where kind = block and name = $agent and resident \| sessions \| where state = running \| show id, key, holds, process, turns, context, cost, last turn \| as table` | `sessions` rows gain `key`, `holds`, `process`, `context`, `last turn`: new columns |
| D | C5 Spans, `lane: {column: key, link: session}`, `label: items`, `range: window` | `all \| where kind = block and name = $agent and resident \| turns \| as spans` | the step `turns`: new (rows `key`, `session`, `run`, `started`, `ended`, `items`, `cost`, `waited`) |
| E | C1 Table (`queue`) | as today; rows gain `session` (its key) and kind `seat` | new column, new kind |

Panels C and D are `quiet: true` (drawn only when the answer has rows) so no other agent's page changes. The `chat`
panel (story 13) stays for `by: one`; its query gains `and sessions by = one` (a reading) so a resident of many shows
no chat on its agent page: its sessions' pages do.

### 6.2 A session's page (`/session/desk-login-1a2b3c4d`)

| Box | Component | Query | Exists? |
|---|---|---|---|
| Its conversation | C18 Transcript, `send: {about: session, when: running, placeholder: "Say something to this session"}` | as today (`$slice \| items \| events \| as transcript`) | the option exists (built for story 13); the session page does not use it yet: configuration |
| What it holds | C1 Table, `quiet: true`, B1 | `$slice \| items \| follow holds \| show id, projection, state, last \| as table` | the relation: new (5.1) |
| Its subagents | C1 Table, `quiet: true`, B1 | `$slice \| items \| follow subagents \| show id, agent_type, description, state, seconds, cost_usd \| as table` | the relation: new (5.1, 7) |

A message sent there is an `ergostat.message` about `session/...`; routing (messages/route.py) adds the resident block
that holds that session as a target, so it wakes the block and is given to that session alone.

### 6.3 An item's page (ticket/3) and a milestone's page

Nothing new is configured: the item's head counts `sessions n` through the new relation, and its work log (`with runs |
with sessions | events`) shows the session's conversation about it, the Transcript drawn in place (story 4). The
milestone's page shows its tickets through the group relation (story 10) and its progress.

## 7. Watching Claude Code's own subagents

Claude Code writes each subagent's conversation beside its session's
(`~/.claude/projects/<folder>/<session-id>/subagents/agent-<id>.jsonl`) with a small `agent-<id>.meta.json`: its
type, description, the tool call that spawned it, its parent agent and depth, its model, whether it finished (seen on
this machine, Claude Code 2.1.333). The parent's transcript has the `Agent` tool call and its result (`agentId`,
`status`). That is enough to record the whole tree without changing any Claude Code setting.

**The watcher** is a collector the owner names in their model (nothing watches anything of its own accord: invariant
12): a program block with a daemon, `python -m ergostat.claude_watch --root DIR`, new (`ergostat/claude_watch.py`). It
reads the folder incrementally (each file's offset kept in its state, as `transcripts.json` does), read-only, and prints
events (the daemon protocol's own events, SPEC §9.7) onto items of the built-in `session` projection:

| Seen | Event | Item and fields |
|---|---|---|
| a session file | `session.started` (`how: observed`) | `session/cc-<sid8>`: `observed: true`, `session_id`, `workdir`, `model`, `role: claude-code`, `transcript` (a copy, below) |
| it stops growing for `--idle` (10m) / grows again | `session.ran` / `session.started` (`how: again`) | |
| a subagent's meta file | `session.started` (`how: observed`) | `session/cc-<sid8>-<agentid8>`: `role: subagent`, `parent` (the session, or the parent subagent for depth 2+), `depth`, `agent_type`, `description`, `model`, `prompt` (its head), `async` |
| its meta says finished | `session.ran` | `turns`, `seconds`, `tokens`, `cost_usd` (priced from each assistant line's usage by `costs/ai.py`), `said` (its last assistant text, head) |
| a session ergostat itself started (its `session_id` already on a `session/...` item) | nothing for the session; its subagents name **that** item as `parent` | so a resident's own subagents appear under its session |

- **Transcripts.** Each observed file is copied into the state folder (`sessions/cc-....jsonl`, with `sessionlog.Copy`:
  the same scrubbing of secrets as ergostat's own sessions) and its item's `transcript` names the copy, so the
  transcript reader folds it and C18 draws it on the session's page. `--since 2d` (default) leaves older sessions out;
  `--no-transcripts` records only the tree and the costs.
- **Costs are not charged twice.** Claude Code's `total_cost_usd` for a session already includes what its subagents
  spent, and observed sessions are not runs of any block, so their `cost_usd` is information (a breakdown), never added
  to the day's budget or the costs page's AI spend.
- **Defined and observed stay apart** (invariant 11): `observed: true` and `how: observed` on every item the watcher
  makes.

The two halves meet: a resident whose `tools:` grant `Agent` spawns Claude Code subagents; the watcher, pointed at the
resident's working folder, records them as children of the resident's session; the session's page lists them under
*Its subagents*. ergostat's fan-out (the lead's tickets) and Claude Code's (a session's subagents) are then both trees
of session items, comparable on one page.

## 8. The examples the owner runs

### 8.1 `examples/resident-desk/` (new): a support desk, a lead over it

```
examples/resident-desk/
  README.md            what it shows, how to run it (live and with the stand-in), what a run looks like
  ergostat.yaml        the model below
  prompts/desk.md      the desk's role: answer tickets in your topic, through your valves
  prompts/lead.md      the lead's role: break a milestone into tickets, gather their results, close it
  sim/scenario.json    the customers' tickets, the owner's milestone, a reopen, over about 4 minutes
  sim/feed.py          a program every 3s: what the scenario says is due (as the integrator's feed.py)
  sim/desk.py          the valves: start, resolve, block, reply, open-ticket, close-milestone, note-milestone
  sim/customer.py      the customer stand-in: replies to a blocked ticket, reopens ticket/3 once (re-entry)
  sim/standin.json     rules for the scripted stand-in (tests/resident_fake_claude.py): a run with no AI spend
```

The model (abridged; agents, stocks and flows as in resident-integrator):

```yaml
name: resident-desk
agents:
  sim: {kind: program, description: "the customers and the world's answers, programs, no AI"}
  desk-ai: {kind: ai, model: sonnet, description: "Claude Code sessions, resident, one per topic"}
  lead-ai: {kind: ai, model: sonnet, description: "Claude Code sessions, resident, one per milestone"}

projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state: {values: [open, working, blocked, resolved, reopened]}
      result: text
    relations:
      milestone: {projection: milestone, group: true, inverse: tickets}
    events:
      opened:   {when: type == 'ticket.opened', '...': data, state: set('open')}
      started:  {when: type == 'ticket.started', '...': data, state: set('working')}
      blocked:  {when: type == 'ticket.blocked', '...': data, state: set('blocked')}
      replied:  {when: type == 'ticket.replied', '...': data, state: set('working')}
      resolved: {when: type == 'ticket.resolved', '...': data, state: set('resolved')}
      reopened: {when: type == 'ticket.reopened', '...': data, state: set('reopened')}
  milestone:
    query: key.startswith('milestone/')
    fields:
      state: {values: [planned, working, closed]}
      summary: text
    events:
      planned: {when: type == 'milestone.planned', '...': data, state: set('planned')}
      noted:   {when: type == 'milestone.noted', '...': data, state: set('working')}
      closed:  {when: type == 'milestone.closed', '...': data, state: set('closed')}

stocks:
  tickets-open: {unit: tickets, sensor: {projection: ticket, state: [open, working, reopened], every: 1m}}
  milestones-open: {unit: milestones, sensor: {projection: milestone, state: [planned, working], every: 1m}}
flows:
  tickets-from-customers: {to: tickets-open, sensor: {projection: ticket, entering: open, from: outside}}
  tickets-from-lead: {to: tickets-open, description: "the lead's open-ticket valve"}
  resolutions: {from: tickets-open, sensor: {projection: ticket, entering: resolved}}
  milestones-closed: {from: milestones-open, sensor: {projection: milestone, entering: closed}}

goals:
  tickets-answered: {stock: tickets-open, hold: "<= 2", stall: {by: 1, within: 15m}}
  milestones-closed: {stock: milestones-open, hold: "<= 0", stall: {by: 1, within: 30m}}

actions:
  start:          {run: python3 sim/desk.py start {ticket}, gate: auto, args: {ticket: "ticket/N"}}
  resolve:        {run: python3 sim/desk.py resolve {ticket} {result}, gate: auto,
                   args: {ticket: "ticket/N", result: "what was wrong and what you did, for the customer and the lead"}}
  block:          {run: python3 sim/desk.py block {ticket} {why}, gate: auto, args: {ticket: "ticket/N", why: "what you need from the customer"}}
  reply:          {run: python3 sim/desk.py reply {ticket} {text}, gate: auto, args: {ticket: "ticket/N", text: "to the customer"}}
  open-ticket:    {run: python3 sim/desk.py open-ticket {milestone} {topic} {title}, gate: auto,
                   args: {milestone: "milestone/N", topic: "login, billing or docs", title: "what must be done"}}
  close-milestone: {run: python3 sim/desk.py close-milestone {milestone} {summary}, gate: auto,
                   args: {milestone: "milestone/N", summary: "what was done, from its tickets' results"}}
  note-milestone: {run: python3 sim/desk.py note-milestone {milestone} {text}, gate: auto, args: {milestone: "milestone/N", text: "progress"}}

blocks:
  feed:     {type: program, agent: sim, run: python3 sim/feed.py, every: 3s, out: flow.tickets-from-customers}
  customer: {type: program, agent: sim, run: python3 sim/customer.py, on: {event: [ticket.blocked, ticket.resolved], after: 20s, emits: [ticket.replied, ticket.reopened]}}
  desk: ...        # section 3
  lead: ...        # section 4.4

dashboards:
  desk:
    title: The desk and its lead
    nav: Desk
    panels:
      - name: Goals
        query: {model: "all | goals | show name, state, value, keeps, how far, why | as table"}
        size: full
      - name: Sessions now
        query: {model: "all | where kind = block and resident | sessions | where state = running | show id, key, holds, process, turns, context, cost | as table"}
        on: {click: link}
        size: full
      - name: Who worked on what, when
        query: {model: "all | where kind = block and resident | turns | as spans"}
        draw: {lane: {column: key, link: session}, label: items, range: window}
        size: full
      - name: Milestones and their tickets
        query: {model: "all | projection ticket | items | show milestone, id, state, topic, result | sort milestone | as table"}
        draw: {group: [milestone], group_head: "{milestone}"}
        size: full

budget: {daily: 2, max-cost: 0.6}
```

**Its scenario, start to finish** (the worked example; times from the first event, with the stand-in or live):

| t | What happens | What the owner sees |
|---|---|---|
| 0 s | ticket/1 (login: "can't log in after a password reset"), ticket/2 (billing: "charged twice"), ticket/3 (login: "2FA code rejected") arrive | tickets-open 3, above its setpoint 2 |
| 3 s | desk's round 1: **two sessions** start (`login` holding ticket/1, ticket/3; `billing` holding ticket/2), their turns side by side | *Its sessions now*: 2 rows; *Who worked on what*: two lanes |
| 5 s | the owner's milestone/1 is planned ("release 1.4: this week's login fixes, and release notes") | |
| 8 s | lead's round 1: a session for milestone/1; it **opens ticket/4** (login: "reset tokens expire too soon") and **ticket/5** (docs: "draft the 1.4 release notes"): fan-out | two `open-ticket` actions on the lead's run; tickets-from-lead 2 |
| 25 s | desk's round 2: ticket/4 goes to `login` (affinity: now 3 items, full); ticket/5 to a new `docs` session; login resolves ticket/1 ("the reset link reused an expired token"); billing blocks ticket/2 (needs the invoice number) | 3 sessions; ticket/1's claim verified |
| 40 s | ticket/6 (login) arrives: `login` holds 3 (`items-each`), `most: 3` sessions are live: it **waits for a session** | *Waiting*: `ticket/6 (waiting for a session)` |
| 50 s | the customer replies on ticket/2; billing's session wakes (`--resume`: its process closed after `warm`), resolves it | `how: resume` on its `session.started` |
| 70 s | login resolves ticket/4 (result "token lifetime 5 min, set to 30") and ticket/3; ticket/6 is given to `login` | the lead wakes on `ticket.resolved` |
| 75 s | lead's turn: milestone/1 `with: [tickets]`: ticket/4 resolved (its result), ticket/5 working; it notes progress and waits | *Milestones and their tickets*: 1 of 2 |
| 110 s | docs resolves ticket/5 (the notes, as its result); lead's turn: all members done, **closes milestone/1** with a summary from both results: fan-in | the `closed` claim verified; milestones-open 0 |
| 150 s | the customer **reopens ticket/3** ("still rejected on my phone") | |
| 155 s | desk's round: ticket/3 is `BACK to you` in `login`, which is taken up again and answers from what it knew ("clock skew last time; ask for the phone's time setting") | ticket/3's page: the same session's conversation, both visits |
| 30 m | `billing` and `docs` hold nothing for `idle:`; they end | *Its sessions now*: 1 row |

To show a handoff in a short run, lower `handoff:` to 10000 while it runs (as the integrator's README does).

**Running it.** As resident-integrator's README: copy it, its own `ERGOSTAT_HOME` and VictoriaMetrics on a free port,
`uv run --project /path/to/ergostat ergostat run --foreground --port N`. With no AI spend:
`ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=sim/standin.json` before it (the
stand-in's rules: a ticket in `open` is resolved, a milestone in `planned` opens two tickets, ...). Live it costs about
$0.50 to $1 with sonnet for the 4 minutes (each turn $0.02 to $0.08, most of it cache reads), within `daily: 2`.

### 8.2 `examples/claude-code-watch/` (new): Claude Code's subagents as items

```
examples/claude-code-watch/
  README.md            what it shows; running it on the fixture, and on your own Claude Code folder (read-only)
  ergostat.yaml        the watcher collector, two stocks and flows, a dashboard
  sim/projects/        a synthetic Claude Code folder: one session that spawns three subagents, one of which spawns
                       one more (depth 2), all generic words (no real project's contents)
  sim/play.py          copies the fixture into sim/state/projects line by line over 2 minutes, so they appear live
```

```yaml
name: claude-code-watch
agents:
  watcher: {kind: program, description: "reads Claude Code's transcripts folder, read-only"}
  sim: {kind: program, description: plays the fixture as if sessions were running}
stocks:
  subagents-running: {unit: sessions, sensor: {projection: session, state: running, where: {role: subagent}, every: 30s}}
flows:
  subagents-finished: {from: subagents-running, sensor: {projection: session, entering: ran, where: {role: subagent}}}
blocks:
  play: {type: program, agent: sim, run: python3 sim/play.py, every: 5s}
  watch:
    type: program
    agent: watcher
    daemon: {run: python3 -m ergostat.claude_watch --root sim/state/projects --since 2d}
    description: Claude Code sessions and their subagents, as session items
dashboards:
  subagents:
    title: Claude Code's subagents
    nav: Subagents
    panels:
      - name: Running now, and spent
        query: {model: "all | projection session | items | where observed = true | count, sum cost_usd by role, state | as table"}
        size: full
      - name: Subagents, newest first
        query: {model: "all | projection session | items | where role = subagent | show id, parent, depth, agent_type, description, state, seconds, cost_usd | sort -first | as table"}
        on: {click: link}
        size: full
      - name: When each ran
        query: {model: "all | projection session | items | where observed = true | stays | as spans"}
        size: full
      - name: Spent by session
        query: {model: "all | projection session | items | where role = subagent | sum cost_usd by parent | as bars"}
        size: m
```

The README's second recipe points `--root` at `~/.claude/projects/<your project's folder>` (read-only; the copies are
scrubbed and kept in that run's own state folder). It has no goal: it is a measurement of a part of the world nothing
here acts on (sensors only), and says so.

## 9. What is new and what is reused

| Part | File | New or reused |
|---|---|---|
| `sessions:`, `with:` compiled and checked | `ergostat/resident/config.py` | extended (`Resident` gains `by`, `most`, `items_each`, `turns_at_once`, `warm`, `idle`, `keep`, `with_`) |
| sharing items out (sticky, caps, re-entry, waiting, ending) | `ergostat/resident/assign.py` | **new**, a pure function |
| a session's batch: its items only, `with:` members, per-session "since", the marks | `ergostat/resident/batch.py` | extended (`compose(..., key=)`, `queue` rows) |
| the round: lanes (a `Lane` per key: process, session id, cost base, usage), turns side by side, put-off, warm, idle | `ergostat/resident/wrapper.py` | extended (`Wrapper.turn` becomes `round`; today's single session is the lane `one`) |
| the protocol's two lines | `ergostat/resident/wrapper.py` `PROTOCOL` | extended |
| asks carry their key; answers go to that session | `ergostat/resident/inbox.py` | extended |
| the turn's trace (`saw` per key) | `ergostat/resident/__init__.py` `started` | extended |
| the session's relations `holds`, `parent` | `ergostat/spec/ir.py` `session_kind` | extended |
| a message about a held item or a session wakes its resident | `ergostat/messages/route.py` | extended |
| readings `sessions live`, `waiting for a session`, `sessions by`; `sessions` columns; the step `turns`; `queue`'s `session` | `ergostat/resident/api.py`, `ergostat/modelquery/rows.py`, `answer.py`, `parse.py`, `complete.py` | extended |
| `GET /api/resident/NAME` `sessions`, `waiting` | `ergostat/resident/api.py` | extended |
| the watcher | `ergostat/claude_watch.py` | **new** (reuses `sessionlog.Copy`, `costs/ai.py`, the daemon protocol) |
| the agent and session pages' panels | `ergostat/web/ui/src/lib/designs/current.json` | configuration |
| the stand-in: several actions in one turn (`acts`) | `tests/resident_fake_claude.py` | extended |
| SPEC §9.3 *A resident*: sessions, rounds, re-entry; §5a the session's relations | `docs/SPEC.md` | extended |
| examples | `examples/resident-desk/`, `examples/claude-code-watch/` | **new** |

Reused unchanged: the engine (a round is one run), the daemon supervision, the budget and the AI hold, claims and their
checks, the Inbox, the transcript reader, C1, C5, C8, C18 and the page frame.

## 10. Tests

All with `ai: false` or the scripted stand-in (`tests/resident_fake_claude.py`): never a real model, no sleeps (the
stand-in answers at once; order is read from its log, not from timing).

| File | What it proves |
|---|---|
| `tests/test_resident_assign.py` (new) | pure sharing out: `by: one` gives all to one; `item` one each; `topic` by affinity, a full key opening `login#2`, past `most` waiting; `pool` to the least held, ties to the warmest; sticky across calls; released on leaving the states; re-entry to a live session, to an ended one within `keep`, fresh past it; idle ending |
| `tests/test_resident_sessions.py` (new) | with the stand-in: two topics make two sessions with different `--session-id`s in **one run**; each is given only its own items; a closed process is taken up with `--resume` and its transcript copied on; a reopened ticket goes back to its session (`--resume` the same id, `BACK to you` in its batch); a message about `session/...` reaches that session alone, one about `block.desk` reaches each live one; handoff in one session leaves the other's id unchanged; the round's reserve puts a turn off and it goes first next round; `turns-at-once: 1` never has two open turns at once (the stand-in's log) |
| `tests/test_resident_fanout.py` (new) | lead and desk together: the lead's `open-ticket` (the stand-in calling it through its MCP server) makes tickets the desk takes; the lead's next batch has milestone/1 with its members' states and results; `close-milestone`'s claim verified; the group's progress 2 of 2 |
| `tests/test_claude_watch.py` (new) | on a synthetic fixture: a session and three subagents, one nested (depth 2, its `parent` the subagent), a finished one priced and `ran`, an unfinished one `running`; read again records nothing new; a grown file adds its lines only; a session ergostat started is not recorded twice and its subagent's `parent` is that item; the copy is scrubbed |
| `tests/test_resident.py` (existing) | must pass unchanged: `by: one` is the resident as built |
| `tests/test_resident_desk_example.py` (new) | `ergostat check` passes on both examples; each dashboard panel's query asked of `/api/query` answers (as the DASHBOARDS.md doc test does); with the stand-in, the desk example's scenario ends with milestone/1 closed and every ticket resolved |
| `tests/test_react_pages.py` (existing, browser) | the agent page of `desk` and a session page render with no page errors (one case added to its list) |

Run in the container: `scripts/in_container.sh uv run python -m pytest -q tests/test_resident*.py tests/test_claude_watch.py`.

## 11. The build plan: one agent, about four hours

| Stage | Time | Done when |
|---|---|---|
| 1. `config.py` keys and their errors; `assign.py`; `tests/test_resident_assign.py` | 50 min | the assign tests pass; `tests/test_resident.py` still passes |
| 2. `batch.py` per key (its items, `with:` members, `seqs`, the marks); the wrapper's lanes and round (threads, one lock round every record write, put-off, warm, idle, handoff per lane); asks with key; the stand-in's `acts`; `tests/test_resident_sessions.py` | 90 min | the sessions tests pass; `test_resident.py` passes |
| 3. the session kind's relations; `route.py` wakes; readings, `sessions` columns, `turns`, `queue`'s `session`; the API; `tests/test_resident_fanout.py` | 40 min | fan-out test passes; the model queries of section 6 answer |
| 4. `claude_watch.py` and its fixture; `tests/test_claude_watch.py` | 35 min | the watch tests pass |
| 5. both examples (YAML, prompts, sim, stand-in rules, README); `current.json` panels; `npm run build`, `npm run check`; `tests/test_resident_desk_example.py` | 35 min | `check` clean; the desk scenario ends as section 8.1 says with the stand-in |
| 6. SPEC §9.3 and §5a; resident-agents.md's *Not built* points here; a live check: the desk example, sonnet, about 4 minutes, at most $3 (the README records its table and its cost); screenshots of the agent page and a session page at 1280 wide, light and dark | 30 min | the README's live table written; pushed |

If time runs short, cut from the end of stage 6 first (the screenshots), then the watcher (stage 4): sessions and
fan-out are the owner's first idea.

## 12. Invariants

- **1, work not tasks:** nothing here is a ticket type; `ticket` and `milestone` are the example's own projections.
- **2, three roles:** each resident is a controller; its valves are its `actions:`; the watcher is a sensor and acts
  on nothing.
- **3, agents fill roles:** the block is the role; each session is the AI agent filling it, once per key.
- **4, the rung shown:** every resident block says its agent's kind; every observed session says `observed`.
- **6, the same discipline:** each turn measured and charged; sessions, items each, turns at once, the round's reserve,
  the day's budget, turns an hour.
- **7, disturbances:** the customers' tickets are a disturbance to the desk's loop, drawn as one.
- **10, events and metrics apart:** sessions, bindings and observed subagents are items folded from events.
- **11, defined and inferred:** observed sessions say so.
- **12, nothing of its own accord:** no `sessions:`, no sessions of many; no watcher block, nothing watched.

## 13. Open questions, each decided

1. **Rounds or a run per session?** Decided: rounds now (4.1). A run per session (lanes in the engine, keyed like a
   leased run) when a long run shows a session's p90 `waited` above twice the median turn: the agent page's *Who worked
   on what* and the `turns` rows make that visible.
2. **A message about the block, with several sessions.** Decided: it goes to every live session holding items (the
   owner speaking to the role: "hold all refunds today"); the first `answer` answers it, the others are kept on the
   message's history. A message for one session is sent from its page.
3. **Should sessions share what they learn?** Decided: not in the prototype. Affinity (`by: topic`) is the sharing; a
   per-key note beyond the handoff note can come later, as an item, if sessions of one key are seen repeating each
   other's work.
4. **A declared barrier for fan-in ("wake the lead when all members are done")?** Decided: no new key. The lead is woken
   by its members' events and given their states and the group's progress; if its turns are mostly "waiting on
   members" (measured: its `waiting` statuses), add `wake: {members: finished}` then.
5. **A program filling one key (the ladder per key)?** Decided: later. `by:` makes it possible (a key's rung); the ladder's
   moves (ladder-moves) would gain a key. Recorded in section 4.5.
6. **Watch Claude Code through its transcripts folder, or through its hooks?** Decided: the folder (works on past
   sessions, needs no change to the owner's Claude Code settings, and the meta files carry parent and depth). Hooks
   (`intake: hooks:` mapping SubagentStop to an event) can be added later for lower latency.
7. **Observed sessions in the built-in `session` projection, or one of the example's own?** Decided: built-in, marked
   `observed`: the session page, its Transcript and its relations then work with no new page. `check` refuses nothing
   new; a model that declares its own `session` projection keeps it (SPEC §12h).
8. **How many Claude processes may be open?** Decided: at most `most` (warm or working), at most `turns-at-once`
   working. The integrator's single process is the case `most: 1`.
9. **The word for a session no longer needed.** Decided: *ended* (and *taken up again*), never *retired*, which NOTES.md
   keeps for roles.
10. **Delivering a message into a running turn.** Still not built (as resident-agents.md says): it waits for that
    session's next turn.
