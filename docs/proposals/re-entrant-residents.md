# Re-entrant residents: long-lived AI sessions bound to the work they hold

Status: **built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
Stages 1 to 6 of section 11 are built and on main: the Claude Code watcher (stage 6) in round 2, with an example of
the subagent and workflow patterns as residents (`examples/resident-review`). Section 15 says what round 1 built,
where it differs from this text, and what was not; section 16, round 2; section 17, round 3 (a designer, the watcher on a real folder; the guide: [RESIDENTS.md](../RESIDENTS.md)). The proposal, revised after two reviews the same day
(section 14 answers each finding), follows as written. It extends the resident agent as built
([resident-agents.md](resident-agents.md), SPEC §9.3, story 13). Its page needs no new component (the Bible check:
[bible/proposals/resident-sessions.md](../bible/proposals/resident-sessions.md)); its user story is
[story 15](../stories/15-which-session-holds-my-ticket.md). Watching Claude Code's own subagents, part of the first
draft, is now a proposal of its own: [claude-code-watch.md](claude-code-watch.md).

## 1. The idea, in plain words

Today a resident is **one** long-lived Claude Code session filling one controller's role: the integrator holds every
change in its states, in one conversation. The owner's idea (2026-12-04, condensed):

- A resident **bound to an item**: one session for one ticket in a queue, which wakes whenever that ticket has news,
  and goes back to sleep in between. A week later the ticket is reopened; the *same* conversation wakes up, still
  knowing what it tried. That is what **re-entrant** means here: the work comes back into a session that left off.
- A session may hold **several** items at once (one session working the login tickets, keeping what it learned on the
  first for the second).
- Residents bound to **bigger things**: a milestone of a project, a topic.
- A resident that **hands work out** to per-item residents and **gathers** what they found: Claude Code's subagent
  pattern (fan-out, fan-in), but as a control system, every part of it measured and bounded.
- Separately: watch Claude Code's own subagents ([claude-code-watch.md](claude-code-watch.md)).

An example to hold in mind throughout. A support desk gets tickets about *login*, *billing* and *docs*. The **desk**
resident keeps one session per topic: the login session holds ticket/1 and ticket/3; the billing session holds
ticket/2. A **lead** resident holds milestone/1 ("release 1.4: fix this week's login problems, and write the release
notes"); it opens ticket/4 (login) and ticket/5 (docs) for it, which the desk's sessions take up. When both are
resolved, the lead reads their results and asks to close the milestone with a summary; the tracker (the plant) closes
it only because every ticket in it is resolved. Later ticket/3 is reopened: it goes back to the login session, which
resumes its conversation and says "this is the 2FA code again; last time the clock skew was the cause".

## 2. The words

| Word | Means | Example |
|---|---|---|
| **resident** | an `ai` block with `resident:`: one role, filled by long-lived sessions (as built) | `desk` |
| **session** | one Claude Code conversation (its id, its transcript), an item `session/desk-login-1a2b3c4d` | the login session |
| **key** | what decides which session an item goes to: the item itself, or a field of it. Its raw value is kept in the session's `key` field; its id carries a slug of it (`login`, `acme-inc-eu`) | `login` (the topic) |
| **holder** | whatever holds an item for a role: today a session; later a person or a program (section 5.1) | the login session |
| **holds** | the items a holder is responsible for now | ticket/1, ticket/3 |
| **process** | the running `claude -p` behind a session: open while it works or is kept warm, closed between; a closed session is taken up again with `--resume` | |
| **round** | one run of the block: every session with news takes a turn, one after another | run 7: login, then billing |
| **ended** | a session that holds nothing and was idle long enough; it can still be **taken up again** within `keep:` | the billing session, 90 s after ticket/2 |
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
      items: {projection: ticket, states: [open, working, blocked, reopened], with: [milestone]}
      sessions:
        by: topic           # one | item | a field the projection declares (here: one session per topic)
        most: 3             # sessions holding items at once; more items wait for a session
        items-each: 2       # items one session holds at once; a full key opens a second session (login-2)
        warm: 20s           # its process kept open after a turn (the prompt cache lives about 5 minutes)
        idle: 90s           # a session holding nothing this long is ended
        keep: 1d            # an ended session is taken up again (--resume) for its items within this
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

`pool` (any session with room) and `turns-at-once` (turns side by side) were in the first draft; both are left out of
the prototype (section 14, A17 and B6). Turns in a round are taken **one after another**.

**Sticky.** Once an item is given to a session it stays with it until it leaves the states (finished, or moved
elsewhere). A full key opens a second session for the same key (`login-2`), while `most` allows; past `most`, the item
**waits for a session**, said in the queue (kind `seat`) and in the resident's reading `waiting for a session`.

Three ways a binding is undone, each recorded as a release with its `why`:

- **left**: the item left the states (resolved, or moved to a state the block does not hold);
- **rekeyed**: the item's key field changed (a ticket moved from `login` to `billing`): released from the old key's
  session, then given out again as a new item of the new key;
- **failed**: its session failed three turns in a row (could not be resumed, or its process died each time). The
  session is marked `failed` (the built-in state), its items are released and given out again, marked
  `FROM a failed session` (its last note and what it last said of each). A stuck session is therefore never a place
  items disappear into.

**Re-entry.** When an item leaves the states, its session remembers it held it (`held`, on the session item: 5.1). If
the item comes back (reopened) while that session is live, it goes back to it; if that session ended within `keep:`,
the session is **taken up again** (`--resume` its id, the same transcript); past `keep:` (or when Claude Code cannot
resume it) a fresh session for the key starts, given the old session's last handoff note and what it last said of the
item.

**`with:`** names relations of the item's projection (SPEC §5a, *Relations*: a declared field, or its derived inverse).
Each held item is given with its related items, briefly: id, state, the fields its projection shows, and for a group,
its progress (`spec/grouptally.py`: done, in progress, waiting, of the total). The lead below holds milestones `with:
[tickets]` (the inverse of the ticket's `milestone`); the desk holds tickets `with: [milestone]`. **A member's change
is news for its holder** (4.2): when ticket/4 is resolved, the session holding milestone/1 takes a turn on that wake.

**Refused by `check`** (`bad-resident`): `sessions:` keys it does not know; `items-each` with `by: item` other than 1;
`by:` a field the projection does not declare in `fields:` (a field reached only through `'...': data` is not
declared); `with:` a name that is no relation of the projection either way; `sessions:` without `items:` (nothing to
share out).

## 4. How it runs

### 4.1 A round: one run, the sessions with news each take a turn

As built, every wake of a resident is **one run** of its block (`agent.started`, `agent.ran`, its cost, its claims
checked), handed to its wrapper; the engine never runs a block twice at once, so what arrives meanwhile waits in the
record. That stays. What changes is inside the wrapper: the run is a **round**.

1. **Share out.** `resident/assign.py` (new, a pure function; section 5.1 says what it reads) says which new items go
   to which session (sticky), which are released and why (left, rekeyed, failed), which wait for a session, and which
   sessions to start or take up again. Each change is an event on the holder's item (5.1).
2. **Each session's batch.** `batch.compose(p, b, ctx, before=SESSION'S FIELDS, holds=ITS ITEMS)` works out what that
   session is given, from the model, as built (level-triggered), but only for its items and their members (4.2). A
   session whose batch has nothing new takes no turn.
3. **Turns, one after another.** The order: sessions with the owner's messages first, then the oldest unhandled news;
   a key that has taken more than its share of `turns-an-hour` (the block's limit divided by `most`, at least 2) in
   the last hour goes after the others. Each turn is the turn as built: its process opened (or taken up again with
   `--resume`), the batch sent, the result read, its status lines made claims, decisions and asks, each naming its
   session.
4. **The round's money and time.** Before each turn the wrapper asks the run's own ledger (costs/budget.py, the T1
   reserve: the file `ERGOSTAT_MAX_COST` caps) whether what the round has spent plus that session's last turn cost
   (none yet: the block's median turn) fits the run's reserve. A turn that does not fit is **put off**: not taken, its
   session first in line next round, said in the queue (kind `put off`, why: "the run's reserve, $0.60, is spent").
   After each turn its real cost is appended to the same ledger, so the resident and every other session the run
   starts are counted in one place. Each turn is given an equal share of what remains of the block's `timeout:` (what
   remains divided by the turns still to take). This is an estimate, not a hard bound: a turn in progress is not
   stopped when it passes its share, so a round may go over its reserve by at most one turn's cost; the day's budget is
   charged in full as always.
5. **After.** Each session past `handoff:` hands off (as built, per session).
6. **Between rounds.** The wrapper checks every 5 s, not only after a round: a process idle past `warm:` is closed
   (the session stays; its next turn resumes it); a session holding nothing past `idle:` ends (`session.ran`, `why:
   idle`). So a warm process lives at most `warm` plus 5 s.

**Cancel.** When the engine cancels the run (its timeout, ergostat stopping), the wrapper stops the turn in progress
(its process killed, as built), takes no further turn, and records the sessions not reached as put off. Their
processes stay as they were.

**Decision: rounds, not a run per session.** A run per session would let each session's loop keep its own time: one
slow login turn would not delay billing's next look. It needs the engine to run one block several times at once,
keyed by session. The engine already does that for leased items (`running` keyed `"block item"`, engine.py), so the
change is smaller than a new mechanism; estimated, it is: share-out moved before the run (the engine calls `assign`
and maps each waking event to its holder's session), one wrapper process per session or a wrapper serving several
runs at once, the run guard and the AI hold per key, and their tests: about a day for one agent, with most of the risk
in the engine's 3,400 lines. A round costs none of that; its price is dead time: one slow turn delays the others'
turns in the same round and the block's next wake. That price is **measured**: each turn records `waited` (seconds
from the oldest news in its batch to its turn's start), and the agent page draws it (6.1). Lanes in the engine are the
next step if a long run shows a session's p90 wait above twice the median turn (section 13, question 1).

### 4.2 What a session is given when it wakes

In order, as built, for its own items only:

1. **the owner's words**: a message about its session (`session/desk-login-...`) or about an item it holds
   (`ticket/3`). A message about the block itself, for a resident of many sessions: section 13, question 2;
2. **the Inbox's answers** to its own questions (asks carry its session);
3. **the goals** its block serves;
4. **its items**, each with its fields, its `with:` members (each member's state and the fields its projection shows,
   with what happened to the member since this session's last turn), what happened to the item since **this
   session's** last turn (the "since" mark is the session's own `seq`, 5.1), turns unhandled, what the session said of
   it last, and one of five marks:
   - `NEW to you` (first time in this session);
   - `BACK to you` (re-entry: "you worked this before; you last said: resolved, clock skew on the phone");
   - `FROM an ended session` (past `keep:`: the old session's last note and what it said of the item);
   - `FROM a failed session` (its items given out again, 3);
   - none (still yours, with news).
   An item has news when it or one of its members has an event since the session's last turn.
5. **"Also happened"** only for `by: one` (as built). A session of many never gets the other sessions' news.

The resident protocol (`wrapper.PROTOCOL`) gains two lines: "you hold only the items below; another session holds the
rest, and acting on them is refused", and, for a session given members, "the members are another role's work: read
their state and results, act only through your valves".

### 4.3 What a session may act on

A line in the prompt is not a bound. Each session's MCP config names a sandbox file of its own
(`sandbox/resident-NAME-KEY.json`, as the one file is today), rewritten at each turn with its `holds`. The actions
server (`actions/server.py`, `call`) then refuses an action whose arguments name an item of the resident's own
projection (`items.projection`) that this session does not hold: "refused: ticket/2 is held by another session of
desk". Arguments naming other items (the lead's members, a milestone a desk ticket belongs to) pass as today: those
are read, and the valves the owner granted decide what may change them. So two sessions of one block never act on the
same item: one controller per actuator, as the textbook asks.

### 4.4 Resume, context, handoff

- **Resume.** A closed process is opened again with `--resume SESSION_ID`, its transcript copied on from where it was
  (as built for a restart). The conversation is not sent again, but its prompt is read again by the model: within
  about 5 minutes of the last turn mostly from the cache, after that in full, uncached (at 60,000 tokens on sonnet,
  about $0.20 for that turn's reading). That is the price of re-entry after a long gap, and why `handoff:` keeps a
  session's context bounded.
- **Context.** Each session's context is measured at every turn (as built: the last request's input, cache read and
  written tokens), on the session's own item.
- **Handoff** is per session, as built: past `handoff:`, the session writes its state; the next turn of that key starts a
  fresh session with the note appended, holding the same items. We never send Claude Code's own `/compact`: the
  handoff is ergostat's compaction, written down and recorded.
- **Ending.** A session holding nothing for `idle:` ends: its process closed, `session.ran` with `why: idle`. No note
  is asked (it would spend tokens for nothing most of the time); its transcript is its memory if it is taken up again,
  when it moves from `ran` back to `running` (`session.started`, `how: again`).

### 4.5 The hierarchy: a lead over the desk (fan-out, fan-in)

Two resident blocks, two loops, one control system. They are **not** a cascade: in a cascade the outer controller's
output is the inner loop's setpoint. Here the lead's output is work added to the inner loop's stock: the outer loop is a
**supervisor that generates load** for the inner one, and the two loops are coupled through the shared stock of open
tickets. The inner goal (`tickets-open <= 2`) is pushed off by its own supervisor, as by the customers; that is drawn,
not hidden.

```
 the owner plans milestones ──► milestones-open ──► lead (AI, resident, a session per milestone)
   (a command input)                 │                    │ open-ticket (valve)            ▲ members' states
                                     │                    ▼                                │ and results (with:)
                       milestones-closed ◄── the tracker closes it      tickets-from-lead │
                       (only when every member is resolved)                    │           │
                                                                               ▼           │
 customers' tickets (a disturbance) ──────────────────────────────────► tickets-open ──► desk (AI, resident,
 reopens (a disturbance) ──────────────────────────────────────────────►      │          a session per topic)
                                                                              ▼
                                                                     resolutions (desk's valves)
```

- **The command input.** The owner's `milestone.planned` is a flow in, `milestones-planned`, from outside (invariant
  7): without it the Dynamics view would show a stock rising from nowhere and call it a residual.
- **Fan-out** is a valve: the lead's `open-ticket` action records `ticket.opened` with `milestone: milestone/1` and
  `origin: lead`. The ticket is an item in the desk's states, so the desk wakes and the ticket is given to its topic's
  session. Nothing passes between the two sessions except through the record.
- **Telling the inflows apart.** Customers' tickets are written with `origin: customer`. The two flows into
  `tickets-open` are measured separately, by `where:` on their sensors: `tickets-from-customers` (a disturbance: no
  valve of ours controls it) and `tickets-from-lead` (a controlled inflow, the lead's valve). Reopens are a second
  disturbance, measured as their own flow.
- **Fan-in** is measurement: the ticket's `milestone` relation is a group whose field folds by `replace` (one
  milestone per ticket), so milestone/1's progress (done 1 of 2) is counted by the item index (`grouptally.offered`
  needs exactly that), and the lead's session is woken by its members' events (`ticket.resolved` in its `on:`, and a
  member's change is news, 4.2) and given the milestone `with: [tickets]`: each member's state and `result`.
- **Done is measured, not declared.** When all members are resolved the lead asks to close the milestone with a summary
  built from the results (`close-milestone`). The tracker (in the example, `sim/desk.py`, playing the plant) closes it
  only when every ticket in it is resolved, and writes `milestone.closed` with `members: "2 of 2 resolved"`; otherwise
  it refuses, the action fails, and the milestone stays open. So `milestones-closed` measures the plant, not the
  lead's own valve, and the lead's claim is checked against what the tracker did.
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
      sessions: {by: item, most: 2, warm: 20s, idle: 2m}
      handoff: 60000
      gap: 20s
      turns-an-hour: 30
    on: {event: [milestone.planned, ticket.resolved, ticket.blocked], emits: []}
    every: 10m
    actions: [open-ticket, close-milestone, note-milestone]
    tools: []
    out: [flow.tickets-from-lead, flow.milestones-closed]
    affects: goal.milestones-delivered
    timeout: 10m
```

### 4.6 Rungs and the ladder

Each resident block shows its agent's kind (invariant 4): `lead` and `desk` are filled by agents of kind **ai**. The
sessions are that one agent filling one role many times over; they are not roles (invariant 3), and adding a session
is not designing the system: the owner's `sessions:` says how many may exist.

The Blocks view says so in the block: today its caption is `AI, resident`; for a resident of many it reads `AI,
resident, a session per topic, at most 3` (the `resident` mark's text, marks.py, read by the caption in Blocks.tsx).
In textbook terms the block is a bank of identical controllers on separate channels (one per topic): drawn as one block
with its multiplicity written in it, as a block diagram writes `×n` beside a block.

The binding is recorded so the refactor path (invariant 5) can act per key later. A topic whose tickets a program can
answer (password resets) could be held by a program while the others stay with AI sessions: the records (5.1) name a
**holder**, not a session, so a program or a person can hold an item with no change to them. Not in this prototype
(section 13, question 5).

### 4.7 Bounds (invariant 6)

| Bound | On | As built or new |
|---|---|---|
| `budget: {daily, max-cost}` | the model's day, and each run's reserve | built. **New**: the round's turns are counted against the run's own ledger, and a turn that does not fit is put off (4.1, step 4) |
| `turns-an-hour` | the whole block | built (counts turns, not rounds). **New**: a key past its share goes last in a round |
| `most`, `items-each` | sessions and what each holds | new: past them, items wait for a session |
| `warm` | how long an idle process stays open | new: open processes are at most `most` per resident |
| `timeout` | the round | built: each turn is given an equal share of what remains |
| what a session may act on | its own items | new: the actions server refuses the others (4.3) |
| actions, the AI hold, the run guard | as built | as built |

Processes on the owner's machine: at most `most` Claude processes per resident are open at once, and at most one per
resident works at once. The example's two residents open at most 5 (3 + 2), usually 1 or 2 with `warm: 20s`. The live
check (section 11, stage 6) counts them while it runs and says the most it saw.

## 5. Records: what the owner can look at

### 5.1 The holder's item: per-session state where it belongs

Every piece of state that belongs to **one** session lives on that session's item, written only by its own turns,
which never overlap (turns are one after another): so there is no map on a shared object that two sessions could
overwrite.

Each session stays an item of the built-in `session` projection, its id `session/NAME-KEY-<sid8>`: `KEY` is a slug of
the key's value (lowercase letters, digits and `-`, at most 24 characters; a second session of the key `login-2`), left
out for `by: one` so the integrator's ids are unchanged. No `#`, space or slash, so its page link and the message
router's id pattern (`messages/route.py`, `ID`) both work. Its fields:

| Field | Folded | Written by |
|---|---|---|
| `role` (the block), `key` (the raw value: `Acme Inc/EU`), `by` | replace | `session.started` |
| `holds`: the items it holds now (a **relation**, below) | `replace`: each event carries the **whole** list | `hold.assigned`, `hold.released` |
| `held`: every item it ever held (for re-entry) | `replace`, the whole list | the same two events |
| `seq` (the record's seq at its last turn), `unhandled` (item → turns unhandled), `waiting` (item → since when), `said` (item → what it last said of it), `note` (its last handoff note), `context`, `session_id` | replace | `session.turned`, `session.handoff` |
| `turns`, `cost_usd`, `tokens_in`, `tokens_out` | sum (as built for tokens) | `session.turned` |
| `failures` (turns failed in a row) | replace | `session.turned` |

The new event types `hold.assigned` `{item, holder, role, key, holds, held}` and `hold.released` `{item, holder, role,
why: left | rekeyed | failed, holds, held}` fold onto the **holder's** item (the event's key is the holder's id). They
name a holder, not a session: today only session items fold them; a person or a program holding items later needs
only its projection to fold the same two types (4.6). `session.turned` and `session.handoff` are new types on the
session item that change no state (it stays `running`).

`assign.py` is pure and knows nothing of Claude: its input is the items now in the block's states (id and key field),
the block's holders (id, key, state, `holds`, `held`, when it last held anything, `failures`), the rules (`by`,
`most`, `items-each`, `idle`, `keep`) and the time; its output is a list of moves (`assign`, `release` with why,
`wait`, `start`, `take up again`, `end`). The wrapper turns each move into its events.

The built-in `session` projection gains two **relations** (spec/ir.py `session_kind`), compiled per model:

- `holds`, folding by `replace`, its kinds the projections the model's residents hold (`items.projection` of each
  resident block: `ticket`, `milestone` in the example), its inverse `held_by` on each of those projections. So an
  item's page finds the sessions that hold it (`follow held_by`), and its work log (`with sessions`) includes them.
- `parent`, a session (its inverse `subagents`): used by [claude-code-watch.md](claude-code-watch.md); here only
  declared.

A model with no resident of many sessions compiles the session kind exactly as today.

### 5.2 The resident's object (`ergostat.resident/NAME`, sealed, as built)

Only what belongs to the **block** stays here: `turns`, `cost_usd`, `handoffs` (sum, as built); `session`,
`session_id`, `seq`, `unhandled`, `waiting` keep their meaning for `by: one` only, so the integrator's agent page and
its *What it knows* panel (`current.json`, its SQL reading `unhandled` and `waiting`) are unchanged. For a resident of
many sessions those fields are not written, and that panel is `quiet` (it has no rows); the sessions table (6.1)
carries the same facts per session. New fields, each written whole by the wrapper (its only writer) after each share-out:
`live` (the number of sessions holding items), `seats_waiting` (the items waiting for a session, replace). New event:
`ergostat.resident.waiting` (an item waits for a session, and why: "most: 3 sessions hold items"). `ergostat.resident.turn`
and `.turned` gain `session` and `waited`; their `unhandled` and `waiting` move to `session.turned` for a resident of
many.

### 5.3 A run and its sessions

`agent.started` of a resident's run (`resident.started`, engine.py) carries `sessions` (the list of session items given
a turn in the round; `session` stays, the first of them, for what reads it today), and `traces` keeps the list. The
message router's run-to-session map (`messages/route.py`, `running`) reads the list: a message about a running round
goes to the sessions in it that hold what the message is about, else to the first. `costs/ai.Usage.record()` says
`turns` (its result lines) apart from `sessions` (the distinct session ids), so a round of three turns in two sessions
says 3 turns, 2 sessions.

### 5.4 Its live state

`<state>/residents/NAME.json` gains `sessions`: key → `{session, state: busy | ready | closed, since, turn}`, for the
*Now* line only (busy for 40 s, in the login session). It is the wrapper's live file, as today, and no model-query row
joins it: what a page lists comes from the record (5.1). `GET /api/resident/NAME` gains `sessions` and `waiting`.

## 6. The page: panel kinds and components (no new component)

Every box below is a configured component of the Design Bible; the Bible check is
[resident-sessions.md](../bible/proposals/resident-sessions.md). New code is model-query readings, columns and one step
(ordinary reviewed code, the Bible's 5.1a) and configuration in `ergostat/web/ui/src/lib/designs/current.json` (then `npm
run build`, `npm run check`). The mockup answers [story 15](../stories/15-which-session-holds-my-ticket.md); it goes to
the owner as a mockup, and is built ahead of their approval only at their instruction of 2026-12-04.

### 6.1 The agent page of a resident with sessions (`/agents/desk`)

```
 desk                                                                                                         (A)
 AI agent, resident · a session per topic, at most 3 · 3 sessions hold items · holds tickets-answered
 Now                                                                                                          (B)
 busy for 40s, in the login session (turn 2 of 2 this round) · 1 waiting for a session · $0.42 today
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Its sessions                                                                                                 (C)
 session                        key      state    holds                 turns   context    cost   last turn
 session/desk-login-1a2b3c4d    login    running  ticket/3                  4    31,200   $0.21   40s ago
 session/desk-login-2-77e1f0aa  login    running  ticket/4                  1     9,800   $0.06   1m ago
 session/desk-billing-0c9d22aa  billing  running  ticket/2                  2     7,100   $0.03   2m ago
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Who worked on what, when                                                                                     (D)
 login     ██ t/1,t/3 ██          ███ t/1,t/3 ███          ██ t/3 ██
 login-2                          ██ t/4 ██
 billing    ███ t/2 ███                       ██ t/2 ██
          10:02         10:04          10:06         10:08
─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Waiting for its next round                                                                                   (E)
 arrived   what                               session   from
 20s ago   ticket.replied ticket/2            billing   customer
 1m ago    ticket/5 (waiting for a session)   -         lead
```

| Box | Component | Query (model query first) | New code |
|---|---|---|---|
| A | C8 Document (`agent` panel) | as today; the reading `about` says `a session per topic, at most 3 · 3 sessions hold items` | the reading's words |
| B | C8 Document (`now`) | as today, plus the readings `sessions live`, `waiting for a session` | 2 readings |
| C | C1 Table, `on: {click: link}` (B1: a row opens the session's page, the owner's rule of 2026-11-29: never a transcript beside the list), `quiet: true` | `all \| blocks \| where name = $agent and resident \| sessions \| where state = running \| show id, key, state, holds, turns, context, cost, last turn \| as table` | the `sessions` step's columns `state`, `key`, `holds`, `context`, `last turn` (from the session item) |
| D | C5 Spans, `lane: {column: key, link: session}`, `label: items`, `range: window`, `quiet: true` | `all \| blocks \| where name = $agent and resident \| turns \| as spans` | the step `turns` (rows `key`, `session`, `run`, `started`, `ended`, `items`, `cost`, `waited`), from `ergostat.resident.turn`/`.turned` |
| E | C1 Table (`queue`) | as today; rows gain `session` (its key) and the kinds `seat` and `put off` | a column, two kinds |

The *process* column of the first draft (open, closed) is dropped: it lived only in the live file, and a page row
joined from it would be a view stitched from two stores. *Now* (B) says the one busy session, from the live file, as
today's *Now* does.

The `chat` panel (story 13) stays for `by: one`; its query gains `and sessions by = one` (a reading) so a resident of
many shows no chat on its agent page: its sessions' pages do.

**Checked today** (the parser, `modelquery.parse`, at this commit): every query in this section and in section 8 parses
except those using the new step `turns`, which is new code. Section 8's model, with `sessions:` and `with:` taken out
(they are the new keys) and the `turns` panel left out, passes `ergostat check` at this commit (2 stocks, 6 flows, 8
sensors, 2 goals, 4 blocks, 3 agents; no errors, the craft notes of the integrator example), so its projections, flows with `where:`, the relation's fold,
actions and the other panels are known good. The selection is written `all | blocks | where name = $agent and resident`, as `check` now asks (`current.json` still
has the older `where kind = block and ...` three times, which answers the same). Answers need the new columns and relations; the stage-3 test asks each of
them of `/api/query`.

### 6.2 A session's page (`/session/desk-login-1a2b3c4d`)

| Box | Component | Query | New code |
|---|---|---|---|
| Its conversation | C18 Transcript, `send: {about: session, when: running, placeholder: "Say something to this session"}` | as today (`$slice \| items \| events \| as transcript`) | none: the option exists (built for story 13); the session page now configures it |
| What it holds | C1 Table, `quiet: true`, B1 | `$slice \| items \| follow holds \| show id, projection, state, last \| as table` | the relation (5.1) |

A message sent there is an `ergostat.message` about `session/...`; routing (messages/route.py) adds the resident block
that holds that session as a target, so it wakes the block and is given to that session alone.

### 6.3 An item's page (ticket/3) and a milestone's page

Nothing new is configured: the item's head counts `sessions n` through the new relation, and its work log (`with runs |
with sessions | events`) shows the session's conversation about it, the Transcript drawn in place (story 4). The
milestone's page shows its tickets through the group relation (story 10) and its progress. Stage 3's test proves the
first: on ticket/3's page, `follow held_by` returns its session.

## 7. Watching Claude Code's own subagents

Moved to its own proposal, [claude-code-watch.md](claude-code-watch.md), after both reviews (A12, B6). It is a separate
idea, it reads the owner's own conversations (a privacy question this one does not have), and it is built after this
one, last.

## 8. The example the owner runs: `examples/resident-desk/`

```
examples/resident-desk/
  README.md            what it shows, how to run it (live and with the stand-in), what a run looked like and cost
  ergostat.yaml        the model below
  prompts/desk.md      the desk's role: answer tickets in your topic, through your valves
  prompts/lead.md      the lead's role: break a milestone into tickets, gather their results, ask to close it
  sim/scenario.json    the customers' tickets and the owner's milestone, each at its time (seconds from the start)
  sim/feed.py          a program every 3s: writes what the scenario says is due (as the integrator's feed.py)
  sim/desk.py          the valves and the tracker: start, resolve, block, reply, open-ticket, close-milestone (closes
                       only when every ticket of the milestone is resolved, from its own world file), note-milestone
  sim/customer.py      the customer stand-in: replies to a blocked ticket, reopens ticket/3 once (re-entry)
  sim/standin.json     rules for the scripted stand-in (tests/resident_fake_claude.py): a run with no AI spend
```

The model (abridged; agents as in resident-integrator):

```yaml
name: resident-desk
agents:
  sim: {kind: program, description: "the customers, the tracker and the world's answers, programs, no AI"}
  desk-ai: {kind: ai, model: sonnet, description: "Claude Code sessions, resident, one per topic"}
  lead-ai: {kind: ai, model: sonnet, description: "Claude Code sessions, resident, one per milestone"}

projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state: {values: [open, working, blocked, resolved, reopened]}
      topic: {values: [login, billing, docs]}
      origin: {values: [customer, lead]}
      title: text
      result: text
      milestone: {fold: replace}      # one milestone per ticket: what grouptally counts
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
      title: text
      summary: text
      members: text
    events:
      planned: {when: type == 'milestone.planned', '...': data, state: set('planned')}
      noted:   {when: type == 'milestone.noted', '...': data, state: set('working')}
      closed:  {when: type == 'milestone.closed', '...': data, state: set('closed')}

stocks:
  tickets-open: {unit: tickets, sensor: {projection: ticket, state: [open, working, blocked, reopened], every: 30s}}
  milestones-open: {unit: milestones, sensor: {projection: milestone, state: [planned, working], every: 30s}}
flows:
  tickets-from-customers: {to: tickets-open, description: "a disturbance: no valve of ours controls it",
                           sensor: {projection: ticket, entering: open, where: {origin: customer}}}
  tickets-from-lead: {to: tickets-open, description: "the lead's open-ticket valve",
                      sensor: {projection: ticket, entering: open, where: {origin: lead}}}
  reopens: {to: tickets-open, description: "a disturbance: customers reopening", sensor: {projection: ticket, entering: reopened}}
  resolutions: {from: tickets-open, sensor: {projection: ticket, entering: resolved}}
  milestones-planned: {to: milestones-open, description: "the owner's command input",
                       sensor: {projection: milestone, entering: planned}}
  milestones-closed: {from: milestones-open, description: "closed by the tracker, only when every ticket is resolved",
                      sensor: {projection: milestone, entering: closed}}

goals:
  tickets-answered: {stock: tickets-open, hold: "<= 2", stall: {by: 1, within: 15m}}
  milestones-delivered: {stock: milestones-open, hold: "<= 0", stall: {by: 1, within: 30m}}

actions:
  start:          {run: "python3 sim/desk.py start {ticket}", gate: auto, args: {ticket: "ticket/N"}}
  resolve:        {run: "python3 sim/desk.py resolve {ticket} {result}", gate: auto,
                   args: {ticket: "ticket/N", result: "what was wrong and what you did, for the customer and the lead"}}
  block:          {run: "python3 sim/desk.py block {ticket} {why}", gate: auto, args: {ticket: "ticket/N", why: "what you need from the customer"}}
  reply:          {run: "python3 sim/desk.py reply {ticket} {text}", gate: auto, args: {ticket: "ticket/N", text: "to the customer"}}
  open-ticket:    {run: "python3 sim/desk.py open-ticket {milestone} {topic} {title}", gate: auto,
                   args: {milestone: "milestone/N", topic: "login, billing or docs", title: "what must be done"}}
  close-milestone: {run: "python3 sim/desk.py close-milestone {milestone} {summary}", gate: auto,
                   args: {milestone: "milestone/N", summary: "what was done, from its tickets' results"}}
  note-milestone: {run: "python3 sim/desk.py note-milestone {milestone} {text}", gate: auto, args: {milestone: "milestone/N", text: "progress"}}

blocks:
  feed:     {type: program, agent: sim, run: python3 sim/feed.py, every: 3s, out: [flow.tickets-from-customers, flow.milestones-planned]}
  customer: {type: program, agent: sim, run: python3 sim/customer.py, on: {event: [ticket.blocked, ticket.resolved], after: 20s, emits: [ticket.replied, ticket.reopened]}, out: flow.reopens}
  desk: ...        # section 3
  lead: ...        # section 4.5

dashboards:
  desk:
    title: The desk and its lead
    nav: Desk
    panels:
      - name: Goals
        query: {model: "all | goals | show name, state, value, keeps, how far, why | as table"}
        size: full
      - name: Sessions
        query: {model: "all | blocks | where resident | sessions | where state = running | show id, key, state, holds, turns, context, cost | as table"}
        on: {click: link}
        size: full
      - name: Who worked on what, when
        query: {model: "all | blocks | where resident | turns | as spans"}
        draw: {lane: {column: key, link: session}, label: items, range: window}
        size: full
      - name: Milestones and their tickets
        query: {model: "all | projection ticket | items | show milestone, id, state, topic, origin, result | sort milestone | as table"}
        draw: {group: [milestone], group_head: "{milestone}"}
        size: full

budget: {daily: 2, max-cost: 0.6}
```

**Its scenario, start to finish.** The order follows from the configuration above (`items-each: 2`, `most: 3`,
`blocked` held, `warm: 20s`, `idle: 90s`, `gap: 15s`, the customer's `after: 20s`); the times are approximate, since
each round waits for the last one's turns. With the stand-in every turn is near instant.

| about | What happens | Why, from the configuration | What the owner sees |
|---|---|---|---|
| 0 s | ticket/1 (login: "can't log in after a password reset"), ticket/2 (billing: "charged twice"), ticket/3 (login: "2FA code rejected") arrive, `origin: customer` | scenario.json | tickets-open 3, above its setpoint 2; tickets-from-customers 3 |
| 3 s | desk's round 1: **login** holds ticket/1, ticket/3 (full: 2 of 2); **billing** holds ticket/2; login's turn, then billing's | `by: topic`, `items-each: 2` | *Sessions*: 2 rows; *Who worked on what*: two lanes |
| 5 s | milestone/1 planned ("release 1.4: this week's login fixes, and release notes") | scenario.json | milestones-planned 1 |
| 8 s | lead's round 1: a session for milestone/1; it **opens ticket/4** (login: "reset tokens expire too soon") and **ticket/5** (docs: "draft the 1.4 release notes"), `origin: lead`: fan-out | `by: item` | tickets-from-lead 2 |
| 20 s | desk's round 2: ticket/4's key `login` is full, so **login-2** opens for it (3 sessions now: `most`); ticket/5 **waits for a session**. login resolves ticket/1; billing blocks ticket/2 (needs the invoice number) and still holds it | `items-each: 2`, `most: 3`, `blocked` in the states | *Waiting*: `ticket/5 (waiting for a session)`; ticket/1's claim verified |
| 40 s | the customer replies on ticket/2; desk's round 3: billing's process closed after `warm: 20s`, so it is **taken up again** (`--resume`) and resolves ticket/2; login-2 resolves ticket/4 ("token lifetime 5 min, set to 30") | customer `after: 20s`; `warm: 20s` | `how: resume` on billing's `session.started` |
| 45 s | lead's round 2, woken by ticket/4's resolution (a member's news): 1 of 2; it notes progress | `with: [tickets]`, member news | *Milestones and their tickets*: 1 of 2 |
| 60 s | desk's round 4: billing and login-2 hold nothing, so ticket/5 gets a **docs** session; login resolves ticket/3; docs resolves ticket/5 (the notes, as its result) | sessions holding items: 2 of 3 | 3 sessions holding items again, one of them docs |
| 65 s | lead's round 3: all members resolved; it asks to close milestone/1 with a summary from both results; the tracker closes it, `members: 2 of 2 resolved`: fan-in | the tracker's rule | milestones-open 0; the claim verified |
| 80 s | the customer **reopens ticket/3** ("still rejected on my phone") | customer `after: 20s` on ticket/3's resolution | reopens 1 |
| 95 s | desk's round: ticket/3 is `BACK to you` in **login**, taken up again (`--resume`) and answering from what it knew ("clock skew last time; ask for the phone's time setting") | `held`, `keep: 1d` | ticket/3's page: the same session's conversation, both visits |
| about 2.5 min | billing, login-2 and docs have held nothing for `idle: 90s`; they end | `idle: 90s` | *Sessions*: 1 row |

To show a handoff in a short run, lower `handoff:` to 10000 while it runs (as the integrator's README does).

**Running it.** As resident-integrator's README: copy it, its own `ERGOSTAT_HOME` and VictoriaMetrics on a free port,
`uv run --project /path/to/ergostat ergostat run --foreground --port N`. With no AI spend:
`ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=sim/standin.json` before it (the
stand-in's rules: a ticket in `open` is resolved, a milestone in `planned` opens two tickets, ...). Live it costs about
$0.50 to $1 with sonnet for the 3 minutes (each turn $0.02 to $0.08, most of it cache reads), within `daily: 2`.

## 9. What is new and what is reused

| Part | File | New or reused |
|---|---|---|
| `sessions:`, `with:` compiled and checked | `ergostat/resident/config.py` | extended (`Resident` gains `by`, `most`, `items_each`, `warm`, `idle`, `keep`, `with_`) |
| sharing items out (sticky, caps, rekeyed, failed, re-entry, waiting, ending) | `ergostat/resident/assign.py` | **new**, a pure function, no Claude in it |
| a session's batch: its items only, `with:` members and their news, its own "since", the marks | `ergostat/resident/batch.py` | extended (`compose(..., before=, holds=)`, `queue` rows) |
| the round: a `Lane` per session (process, session id, cost base, usage), turns one after another, the ledger, warm and idle on a 5 s timer, failures, handoff per lane, a clock passed in | `ergostat/resident/wrapper.py` | extended (`Wrapper.turn` becomes `round`; today's single session is the lane `one`) |
| the protocol's two lines | `ergostat/resident/wrapper.py` `PROTOCOL` | extended |
| a sandbox file per session; refusing another session's items | `ergostat/resident/wrapper.py`, `ergostat/actions/server.py` | extended |
| asks carry their session; answers go to that session | `ergostat/resident/inbox.py` | extended |
| the round's trace (`sessions`) | `ergostat/resident/__init__.py` `started`, `ergostat/spec/traces.py` | extended |
| `turns` apart from `sessions` | `ergostat/costs/ai.py` `Usage.record` | extended |
| the session's relations `holds`, `parent`; the types `hold.*`, `session.turned`, `session.handoff` | `ergostat/spec/ir.py` `session_kind` (per model) | extended |
| a message about a session or a held item wakes its resident; a run's sessions | `ergostat/messages/route.py` | extended |
| readings `sessions live`, `waiting for a session`, `sessions by`; `sessions` columns; the step `turns`; `queue`'s `session` and kinds | `ergostat/resident/api.py`, `ergostat/modelquery/rows.py`, `answer.py`, `parse.py`, `complete.py` | extended |
| the Blocks view's caption for a resident of many | `ergostat/marks.py`, `ergostat/web/ui/src/components/diagram/Blocks.tsx` | extended (text only) |
| `GET /api/resident/NAME` `sessions`, `waiting` | `ergostat/resident/api.py` | extended |
| the agent and session pages' panels | `ergostat/web/ui/src/lib/designs/current.json` | configuration |
| the stand-in: several actions in one turn (`acts`) | `tests/resident_fake_claude.py` | extended |
| SPEC §9.3 *A resident*: sessions, rounds, re-entry; §5a the session's relations | `docs/SPEC.md` | extended |
| the example | `examples/resident-desk/` | **new** |

Reused unchanged: the engine (a round is one run), the daemon supervision, the budget, its ledger and the AI hold,
claims and their checks, the Inbox, the transcript reader, C1, C5, C8, C18 and the page frame.

## 10. Tests

All with `ai: false` or the scripted stand-in (`tests/resident_fake_claude.py`): never a real model, no sleeps. The
wrapper takes a clock (`now=` a function, `time.time` by default), so `warm`, `idle` and `keep` are tested by moving the
clock, not by waiting; order is read from the stand-in's log, not from timing.

| File | What it proves |
|---|---|
| `tests/test_resident_assign.py` (new) | pure sharing out: `by: one` gives all to one; `item` one each; `topic` by affinity, a full key opening `login-2`, past `most` waiting; sticky across calls; released on leaving the states; rekeyed when the field changes; three failures release a session's items, given out again; re-entry to a live session, to an ended one within `keep`, fresh past it; idle ending; slugs (`Acme Inc/EU` → `acme-inc-eu`) |
| `tests/test_resident_sessions.py` (new) | with the stand-in and a moved clock: two topics make two sessions with different `--session-id`s in **one run**, one after another; each is given only its own items; **two sessions in two rounds, then a third round: each one's marks, unhandled counts and waits are still its own** (no session overwrote another's); a closed process is taken up with `--resume` and its transcript copied on; a reopened ticket goes back to its session (`--resume` the same id, `BACK to you`); the login session's `resolve ticket/2` (held by billing) is **refused** by the actions server; a message about `session/...` reaches that session alone; handoff in one session leaves the other's id unchanged; a turn that does not fit the run's ledger is put off and goes first next round; a failed session's items reach another session marked `FROM a failed session`; a session ended and taken up again reads `running` on its page |
| `tests/test_resident_fanout.py` (new) | a small lead and desk (`gap: 0`, the stand-in, no wall-clock waits): the lead's `open-ticket` (the stand-in calling it through its MCP server) makes tickets the desk takes; a member's resolution makes the lead take a turn on **that** wake; its batch has milestone/1 with its members' states and results; `close-milestone` before every member is resolved is refused by the tracker and the milestone stays open; after, it is closed, the claim verified, the group's progress 2 of 2; `tickets-from-customers` and `tickets-from-lead` count their own tickets only; on ticket/3's page `follow held_by` returns its session; every query of section 6 answers from `/api/query` |
| `tests/test_resident.py` (existing) | must pass unchanged: `by: one` is the resident as built |
| `tests/test_resident_desk_example.py` (new) | `ergostat check` passes on the example; each dashboard panel's query asked of `/api/query` answers (as the DASHBOARDS.md doc test does). It does **not** play the scenario's minutes: the fan-out test covers that behaviour compressed |
| `tests/test_react_pages.py` (existing, browser) | the agent page of `desk` and a session page render with no page errors (one case added to its list) |

Run in the container: `scripts/in_container.sh uv run python -m pytest -q tests/test_resident*.py`.

## 11. The build plan: one agent, today

The reviews were right that the first draft (pool, parallel turns, a watcher, two examples) was two to three days of
work. Cut to what one agent can finish today, about six hours:

| Stage | Time | Done when |
|---|---|---|
| 1. `config.py` keys and their errors; `assign.py` and the slug; `tests/test_resident_assign.py` | 50 min | the assign tests pass; `tests/test_resident.py` still passes |
| 2. the session kind's new fields, types and relations (5.1); `batch.py` per session (its items, members' news, the marks); the wrapper's lanes and round (one after another, the ledger, the clock, warm and idle timer, failures, handoff per lane); a sandbox file per session and the server's refusal; asks with their session; the stand-in's `acts`; `tests/test_resident_sessions.py` | 2 h 30 min | the sessions tests pass; `test_resident.py` passes |
| 3. `route.py` and the run's `sessions`; `Usage.record`; readings, `sessions` columns, the step `turns`, `queue`'s session and kinds; the API; the Blocks caption; `tests/test_resident_fanout.py` | 1 h 15 min | the fan-out test passes; every query of section 6 answers |
| 4. the example (YAML, prompts, sim with the tracker, stand-in rules, README); `current.json` panels; `npm run build`, `npm run check`; `tests/test_resident_desk_example.py` | 45 min | `check` clean; the stand-in run of the example ends as section 8's table says |
| 5. SPEC §9.3 and §5a; resident-agents.md's *Not built* points here; a live check on the host (the claude CLI needs the network the container lacks): the example, sonnet, about 3 minutes, at most $3, the Claude processes counted while it runs; the README records the table, the cost and the process count; screenshots of the agent page and a session page at 1280 wide, light and dark | 30 min | pushed |
| 6. only if time is left: [claude-code-watch.md](claude-code-watch.md) | | its own done-when |

If time runs short, cut from the end: the watcher, then the screenshots, then the Blocks caption. Stages 1 to 4 are the
owner's first idea and are not cut.

## 12. Invariants

- **1, work not tasks:** nothing here is a ticket type; `ticket` and `milestone` are the example's own projections.
- **2, three roles:** each resident is a controller; its valves are its `actions:`; the tracker is the plant.
- **3, agents fill roles:** the block is the role; each session is the AI agent filling it, once per key.
- **4, the rung shown:** every resident block says its agent's kind, and for many sessions how many and by what.
- **5, the refactor path:** the binding names a holder of any rung, so a key can later be held by a program.
- **6, the same discipline:** each turn measured, charged to the run's ledger and the day's budget; sessions, items
  each, turns an hour and each key's share, the round's reserve; and a session acts only on what it holds.
- **7, disturbances:** customers' tickets and reopens are disturbances, measured apart from the lead's controlled
  inflow; the owner's milestones are a command input, measured.
- **10, events and metrics apart:** sessions and bindings are items folded from events; the live file is only *Now*.
- **12, nothing of its own accord:** no `sessions:`, no sessions of many.

## 13. Open questions, each decided

1. **Rounds or a run per session?** Decided: rounds now (4.1), with the per-session run estimated at about a day. Built
   when a long run shows a session's p90 `waited` above twice the median turn: the agent page's *Who worked on what*
   and the `turns` rows make that visible.
2. **A message about the block, with several sessions.** Decided for the prototype: it goes to every live session
   holding items (the owner speaking to the role: "hold all refunds today"), which costs one turn per live session (3
   in the example, about $0.05 to $0.25). The first session's `answer` answers the message and finishes it, as
   `deliver` does today; the others are given it marked "already answered by the login session; for your
   information", and what they say of it is recorded on their own turn (`session.turned`'s `said`), not as answers to
   the message, so nothing is refused or dropped. A message for one session is sent from its page.
3. **Should sessions share what they learn?** Decided: not in the prototype. Affinity (`by: topic`) is the sharing; a
   per-key note beyond the handoff note can come later, as an item, if sessions of one key are seen repeating each
   other's work.
4. **A declared barrier for fan-in ("wake the lead when all members are done")?** Decided: no new key. A member's
   change is news for its holder (4.2), and the tracker refuses an early close. If the lead's turns are mostly
   "waiting on members" (measured: its `waiting` statuses), add `wake: {members: finished}` then.
5. **A program holding one key (the ladder per key)?** Decided: later. The records already name a holder of any rung
   (5.1); the ladder's moves (ladder-moves) would gain a key.
6. **`pool`, and turns side by side?** Decided: later, both. Turns one after another keep the per-session records
   free of races and the ledger exact; side by side is worth it only when the measured waits say so, and then a run
   per session (question 1) is the better fix.
7. **How many Claude processes may be open?** Decided: at most `most` per resident (warm or working), at most one
   working. The integrator's single process is the case `most: 1`.
8. **The word for a session no longer needed.** Decided: *ended* (and *taken up again*), never *retired*, which NOTES.md
   keeps for roles.
9. **Delivering a message into a running turn.** Still not built (as resident-agents.md says): it waits for that
   session's next turn.

## 14. Reviews answered

Two reviews of the first draft (commit c4e4961b0), both on 2026-12-04: **A**, on control engineering and the
invariants; **B**, on buildability and fit with the code. Each finding, and what changed:

| Finding | Answer |
|---|---|
| A1, B5: per-session state would be overwritten on the resident's shared object | Fixed: per-session state moved onto each session's item, written only by that session's turns, which never overlap (5.1); the object keeps the block's sums and, for `by: one`, its fields as built (5.2). `holds` and `held` are written whole on each change, folded by `replace`. A test runs two sessions over three rounds and checks each one's marks (10). The existing *What it knows* panel: unchanged for `by: one`, quiet for many (5.2) |
| A2: a session could act on another's items | Fixed: a sandbox file per session listing its `holds`; the actions server refuses an argument naming an item of the resident's projection the session does not hold (4.3); tested |
| A3: not a cascade; no inflow to `milestones-open`; the outer loop measured its own valve | Fixed: called a supervisor that generates load, two loops coupled through a stock (4.5); `milestones-planned` added as a command input; the tracker closes a milestone only when every member is resolved, so `milestones-closed` measures the plant (4.5, 8) |
| A4, B4: the disturbance flow counted the lead's tickets; the lead's flow unmeasured; undeclared moves; a goal and a flow shared a name | Fixed: `origin: customer` and `origin: lead`, `where:` on two sensors; `blocked` is in the stock (and in the desk's states); reopens a flow of their own; the goal renamed `milestones-delivered` (8) |
| A5, B2: `by: topic` on an undeclared field | Fixed: `topic`, `origin`, `title` declared; `check`'s rule says a field reached only through `'...': data` is not declared (3, 8) |
| A6: the group would not be counted | Fixed: the ticket's field `milestone: {fold: replace}` (8) |
| A7: `#` in session ids | Fixed: a slug in the id (`login-2`), the raw value in `key` (5.1); slugs tested |
| A8: the binding should name a holder of any rung | Taken: `hold.assigned`/`hold.released` name a holder, fold onto the holder's item; `assign.py` knows nothing of Claude (5.1, 4.6) |
| A9, B13: the round's reserve, overshoot, a second budget | Fixed: turns one after another, each counted against the run's own T1 ledger; put off when it does not fit; said plainly to be an estimate that can be passed by at most one turn (4.1) |
| A10: sticky with no failover; a changed key; fairness | Fixed: released after three failures in a row (`failed`), a changed key is `rekeyed`, a key past its share of `turns-an-hour` goes last (3, 4.1) |
| A11: rounds couple the loops; the timeout; cancel; warm checked only after a round; estimate a run per session | Answered: each turn an equal share of what remains; cancel defined; warm and idle on a 5 s timer; the run per session estimated at about a day, with why it waits for measurements (4.1) |
| A12, B6: the watcher's privacy and record growth; the scope | Split into [claude-code-watch.md](claude-code-watch.md), fixed there (no transcripts by default, a folder the owner names, read on demand), built last |
| A13: `role` for observed subagents; their rung | Fixed in claude-code-watch.md (`observed_as`, rung `ai`, observed) |
| A14: the queries unverified; `sessions` had no `state` | Each query parsed at this commit; `turns` is the one new step; `state` listed among the new columns; the stage-3 test asks every query of `/api/query` (6.1) |
| A15: one block, many sessions, in the diagram | Taken: the Blocks caption says `a session per topic, at most 3` (4.6) |
| A16: message cost; `Usage.record`; `ran` back to `running`; resume cost | All four said: 13 q2, 5.3, 4.4 and a test, 4.4 |
| A17, B6: the four-hour estimate; no story | Scope cut (no `pool`, no turns side by side, the watcher apart, one example), re-estimated at about six hours (11); story 15 written, the mockup goes to the owner as a mockup (6) |
| B1: fan-in never fires: a member's event is not news for its holder | Fixed: a member's change is news (3, 4.2); tested on that wake (10) |
| B3: the scenario contradicted its configuration | Fixed: `items-each: 2`, `blocked` held, `warm: 20s`, `idle: 90s`; the table recomputed, each step with the setting that causes it (8) |
| B7: a run has several sessions | Fixed: `sessions` on `agent.started` and in the trace, the router's run map reads it, `state` on the `sessions` rows (5.3, 6.1) |
| B8: the *process* column stitched two stores | Dropped; the live file feeds only *Now* (5.4, 6.1) |
| B9: wrong queries in the watch example | Fixed in claude-code-watch.md (no `stays` spans; `parent_id`; `sort -started`) |
| B10: the example test waited out the scenario; timers | Fixed: the wrapper takes a clock; the example test does not play the scenario; the fan-out test is compressed (10) |
| B11: does a built-in relation reach `ticket`? | Fixed: `holds` is compiled per model with the residents' projections as its kinds, its inverse `held_by` on each; tested (5.1, 10) |
| B12: several answers to one message | Decided: the first answers it, the rest are told it is answered and what they say is kept on their turn (13 q2) |
| B14: processes on this Mac | Capped and counted (4.7, 11 stage 5) |
| B15: no story; the Bible review empty | Story 15 written; both reviews' points on the page recorded in the Bible proposal's section 5 |


## 15. What was built (2026-12-04)

Built as a prototype ahead of approval, at the owner's instruction; the owner decides. Committed to main in stages, each with
its targeted tests passing in the container; one live run of the example with real Claude Code (sonnet, $0.91).

**Built, as written.** `sessions:` and `items.with:` compiled and checked (`resident/config.py`); the pure share-out
(`resident/assign.py`: sticky, `login-2`, waiting past `most`, released when left, rekeyed or failed three times,
re-entry to a live session or to an ended one within `keep`, a fresh one past it, idle ending, slugs); a round per run,
turns one after another, each session given only what it holds with its members and their news and its marks
(`resident/rounds.py`, `batch.compose_session`); each session's own state on its own item; warm and idle on a 5 s
timer; at most `most` processes; the run's T1 ledger asked before each turn (put off when it does not fit, first next
round); an equal share of the timeout per turn; handoff per session; a sandbox file per session and the actions
server refusing an item another session holds; messages routed to a session or to the holder of an item, one about
the block to every session holding items (the first answer answers it, the others are told so); asks carrying their
session; the session kind's `holds` relation (inverse `held_by`) for a model with a resident of many; `agent.started`'s
`sessions`; `Usage.record`'s `sessions` (distinct session ids) apart from its `results`; the model query's step
`turns`, the `sessions` step's new columns, the queue's `session` column and kinds `seat` and `put off`; `GET
/api/resident/NAME`'s `sessions` and `waiting`; the Blocks caption; the session page's *What it holds* and its
Transcript's send box; SPEC §9.3; `examples/resident-desk` with its README, stand-in rules and both runs recorded.

**Built differently, and why.**

- *The readings' names.* `sessions by`, `sessions live` and `its sessions` could not be written in a `where`: the
  parser reads `sessions` as the step and `by` as a keyword. They are `sharing` (one, item or the field), `holding
  sessions`, and `shared as` (*a session per topic, at most 3 · 3 sessions hold items*); `waiting for a session` as
  written.
- *What a session said of each item* is the session item's field `said_of`, not `said`: `session.ran` already writes
  `said` (its last words), which would have overwritten it at a session's end.
- *The agent page (6.1).* The page holds at most 24 panels (`check`'s limit) and had 24. Box C is the existing *Its AI
  sessions* table (now *Its sessions*), extended with `key`, `holds`, `context` and `last turn`, live sessions first;
  box D (*Who worked on what, when*) is not on the agent page but on the model's own dashboard (the example's *Desk*
  page has it). The chat panel shows only for a resident of one session (`sharing = one`); *What it knows* only for one
  (its SQL leaves out a resident whose object has `live`).
- *The session page's "What it holds"* reads `field holds`, not `follow holds`: every session's page has the panel,
  and a `follow` of a relation the session projection lacks (in a model with no resident of many) is refused, never
  quiet. `follow held_by` from a ticket works where the relation exists (tested).
- *A round that takes no turn costs nothing.* Such a run ended with no AI usage and was charged its whole reserve
  ($0.60) on the day's budget, so a few wakes with nothing new refused the next real turn. The engine now records
  `cost_usd: 0` for a resident's run that ended well with no AI usage (also true of the as-built resident of one
  session).
- *Implemented as a module of its own.* The round is `resident/rounds.py`, mixed into the wrapper; a resident of one
  session still runs the as-built `turn` unchanged (its tests pass unchanged).
- *The example's customer.* `sim/customer.py` answers each customer's blocked ticket once, in its own words, and never
  a ticket the lead opened: the first version answered every blocked login ticket with the same words, and the live
  AI and the stand-in customer looped. `warm` is 10 s in the example (20 s in section 8), so `--resume` shows within a
  short run.
- *No `gap: 0` in tests.* `gap:` must be more than 0; the sessions tests call the wrapper's round directly with a
  moved clock, and the fan-out test sets `gap: 0.2s`.

**Not built.**

- Stage 6, watching Claude Code's own subagents ([claude-code-watch.md](claude-code-watch.md)): cut first, as section
  11 planned.
- The `parent` relation (with its inverse `subagents`) is declared on the session kind but nothing writes it: it is
  the watcher's.
- `tickets-from-customers` and `tickets-from-lead` are tested by their items' `origin`, not by reading the two
  sensors' values in the fan-out test.
- A key past its share of `turns-an-hour` going last in a round, and `rekeyed` through the wrapper (not only in the
  pure share-out), are not tested.

**Fixed after an independent check (2026-12-04, the same day).**

- *Who did it.* An action's command runs with `$ERGOSTAT_ACTION_BY`, the block that asked for it, and `ergostat event
  --add` without `--as` records the event as said by that block (`actions/gate.py`, `cli/record.py`), so a ticket's
  fields say *set by desk, AI*, never *user* (invariants 4 and 6). A session's news leaves out the events its own
  block's acts recorded (`batch.others_since`): it no longer takes an extra turn to read its own act.
- *A round lets go what it finished.* After its turns a round shares out again: a resolved ticket is let go at once,
  not at the next wake, and an item that waited for a session is given out and takes its turn in a second pass of the
  same round (ticket/5 waited about one second in the stand-in run, not two minutes).
- *The sessions that worked an item.* The session kind gains the relation `held` (every item it ever held) with the
  inverse `sessions`, so an item's head counts them (*sessions 1*) and its work log follows them, past ones too (6.3).
- *Stopping.* When its wrapper stops (ergostat stopping, Ctrl-C included), each live session is recorded as ended
  (*ergostat stopped*) still holding its items; the first round after a start takes each up again with them
  (`assign.share`), its conversation resumed. Past `keep`, its items are given out marked *from an ended session*.
- *The session page.* Its box to say something to the session reads the page's `item` (it read a word `session` no
  page sets, so it drew nothing); a hold's move is one readable field, `last_move` (*took ticket/3 (back to it)*), not
  the five fields of the move folded onto the session; `last_turn` reads as a time and `waited` as a duration; no
  *expected done* for an AI session.
- *The Blocks views.* The full Blocks view's caption of a resident of many says its sessions (*desk · AI agent · a
  session per topic, at most 3*); in a loop row, the stock's sum moves right as far as the last actuator's caption
  and the other loops' valves' labels need, so neither is drawn over the other nor cut at the left edge.
- *The model's words.* The example's `feed` and `customer` are the world: they declare no `out:`, so the flows they
  write are disturbances, measured by their sensors (they were drawn as other loops' valves); `milestones-planned` is
  said to be a disturbance to the lead's loop and `milestones-closed` the lead's valve. `check` counts a resident that
  says what it affects as commanded by its items (no *acting on its own*), and a resident's states as taken (no
  *wait-unexplained*). Tickets and milestones declare their finished states.
- *The Desk page.* *Who worked on what, when* is drawn over the turns' own times with each bar's tickets beside it
  where they fit; *Each turn* lists the same as a table; *Tickets* replaces the grouped table whose heads were raw
  lists; costs say dollars. The agent page's `key` column is the key's value (`login`), as 5.1 says.
- The Inbox entry of a session's ask still links to the asked item (or the resident's object), not to the session.
  (Fixed in round 2: section 16.)

## 16. Round 2 (2026-12-04, the same day)

Built as a prototype ahead of approval, at the owner's instruction; the owner decides. Each stage committed to main
with its targeted tests passing in the container.

**Stage 6: Claude Code watched** ([claude-code-watch.md](claude-code-watch.md), its own status). `python -m
ergostat.claude_watch --root DIR` reads one Claude Code project folder read-only and prints session items for each
session, each subagent (its `parent`: the session, or at depth 2 the subagent that spawned it) and each workflow run
(its phases; its agents under it). The session projection's `parent` relation (inverse `subagents`) is now built in
for every model, not only one with a resident of many, so the watcher's items follow from any session's page (its new
panel *Its subagents*). `examples/claude-code-watch` plays a made-up folder; its README says how to point it at the
owner's own. Checked read-only on this machine's own folder: one session, 425 subagents, three workflows in the last
two days, read in about 5 s.

**The patterns as residents: `examples/resident-review`.** Claude Code's fan-out (a session spawning subagents),
fan-in (waiting for them all) and verify step (another agent checking the result) written as a control system:

- the **lead**, a resident of a session per change, splits a change into parts with its `open-part` valve;
- the **pool**, a resident of a session per part (`by: item`, `most: 2`), writes each part: two hold parts at once, a
  third waits for a seat;
- the **gather rule**, a program block of rung *rule*, moves a change to `gathered` once every part is done (fan-in);
- the **reviewer**, another agent, a session per change, approves a draft or sends it back (`ask-revision`);
- propose, review, revise are the change's states (`gathered`, `in-review`, `revise`, `approved`, `closed`); the lead's
  one session is taken up again at each step, and the reviewer's own session sees its first findings when the revision
  comes back. The tracker refuses every move the process does not allow.

Run with the stand-in (20 s, nothing spent) and live (sonnet for the lead and reviewer, haiku for the pool: one change
in 46 s, 9 turns, **$0.125**). Live, the reviewer found a real inconsistency (the docs part left the limits to be set
while the design fixed them) and the lead's revision fixed exactly that.

**The gaps round 1 left, closed.**

- A session's question in the Inbox links to **that session** (its page: what it holds, its conversation) and says
  which (*desk's session desk-login-1a2b3c4d asks about ticket/1: ...*); a resident of one session links as before.
- `last_turn` (and `began`, `last_run`, `first_seen`) read as times in an item's history, as `*_at` fields do; the
  watcher's `started_at` and `ended_at` read as times in a session's fields.
- Tested at last: an item whose key changes is let go by its session (*its key changed*) and taken by its new key's
  session, through the wrapper; a key past its share of `turns-an-hour` goes last in a round.
- The stand-in's rules take `nth` (the Nth time a session was given an item in a state), so a review can send back
  the first draft and approve the second.

**Not built, and why.**

- A session ergostat itself started is still recorded a second time if the watcher is pointed at the folder where
  that session's transcript lies (claude-code-watch.md section 3's last row): the watcher reads files, not the record.
  Met only when the watched folder is the one Claude Code keeps for a directory where ergostat's own AI blocks run
  (Claude Code names the folder after the working directory).

**Round 2's review, answered (2026-12-04, the afternoon).**

- **Turns side by side** (question 6, decided "later", built now at the owner's instruction for a working prototype;
  the owner decides): `sessions: {at-once: N}` (none: 1; at most `most`) lets up to N sessions take their turns
  together, each in its own process, each let through the breaker and the run's reserve before any of them starts.
  Per-session records stay race-free (each session's own item is written by its own turns only; 5.1); what two
  sessions share (the ledger, the block's turn counts) is taken before they start and settled after. The pool of
  `examples/resident-review` writes two parts at once (`at-once: 2`), woken 2 s after a part opens (`after: 2s`) so
  the lead's three parts are taken up together; the test asserts two of its turns overlap. A part's writer sees its
  change but not its sibling parts (they are written at the same time): the lead's prompt now puts in each part's
  title what it needs of the others.
- A relation's field (folded as its set of ids) reads as its one id in a table and in a turn's batch (`change/1`,
  a link), never as the JSON text `["change/1"]`.
- A watched session's page says what is known of it (watched, not run by ergostat; its turns, what it was asked,
  its last words) and draws no box to send to it.
- Tested by value at last: `tickets-from-customers` and `tickets-from-lead`, by their sensors (3 to 2 over the same
  window).
- The watcher: a workflow watched while it runs (Claude Code writes its journal only at its end) is an item from its
  agents' folder, its agents under it from their first look; what a first look got wrong is corrected
  (claude-code-watch.md).

## 17. Round 3 (2026-12-04, the late afternoon)

Built as a prototype ahead of approval, at the owner's instruction; the owner decides. A guide to every kind now
possible, each with its YAML and the example to run: [docs/RESIDENTS.md](../RESIDENTS.md).

- **A designer** (`examples/resident-designer`, `tests/test_resident_designer.py`): the two ideas of the day joined. A
  resident whose items are a built-in projection's, `{projection: ergostat.goal, states: [correcting, stuck]}`, a
  session per goal, woken by `goal.delayed` (the goal stayed off past its on-delay). `drafts: [loop-design]` serves
  its session the loop-design tools (no adopt), each step recorded with the block's agent as its maker, rung AI.
  It starts a design from the model's own loop, takes moves until one is better on the test, and leaves it, waiting
  on the owner. Live (haiku): one turn, 13 s, **$0.0045**; it took add-integral (missed 85% → 22%), noted the effort
  doubled, asked the owner whether to adopt and said it changed nothing. The engine now looks at the goals' words
  itself (every 5 s) when a block wakes on `goal.delayed`, `goal.stuck` or `goal.acting`: they were recorded only when
  a page or a status looked, so with no page open the designer would never have woken.
- **The watcher on a real folder** (claude-code-watch.md, its status): run read-only over this machine's whole
  folder (`--all --since 30d`: 5,000 sessions, 1,766 subagents, 31 workflows, 27 s); no file failed, but six formats
  were read wrongly or not at all, each now read and reproduced by hand in `tests/test_claude_watch.py` (a workflow's
  agent sent to the background: one item over its two files; a running workflow's live journal; `derived-from`,
  `continued-in`, `custom-title`, `agent-name`, compactions).
- **The gaps round 2 left.** A session ergostat started is no longer recorded twice by the watcher (`sessionlog.Kept`
  names it in `claude-sessions.jsonl` before it starts; its subagents are under ergostat's own item); `--transcripts`
  is built (a copy as each file grows, named as the item's `transcript`); `check` says what the gather rule does
  (`moves-within-stock`) and that a designer only drafts (`drafts-only`), never *no visible effect*.

**Not built, and why.** A design's name is the session's choice (the prompt
asks for the goal and the date). The scripted stand-in writes its transcripts under `~/.claude/projects` unless
`CLAUDE_CONFIG_DIR` is set (seen on the real folder: other runs' stand-in sessions, which the watcher reads as
sessions with no working folder).

## 18. Round 4 (2026-12-04, before the owner's try)

- **The designer holds only goals off past their on-delay.** A resident of `ergostat.goal` takes a goal only when
  its `goal.delayed` is newer than its last `loop.holding` (off past its on-delay this spell, declared or measured);
  a goal merely correcting for a moment is never taken. After another session's turn, a session's items are shared
  out again before its own: one that left its states while it waited (a goal back on, a ticket resolved) is let go
  and the session takes no turn (*left its states before its turn*). Round 3's "not built" (a goal merely correcting
  taken too) is closed.
- **A residual opened once.** The first look of a fresh record opened a newly significant residual twice (the second
  with no event): the running engine's item index did not yet hold the first. Fixed in `state.note_residuals`.
