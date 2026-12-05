# A support desk and its lead: residents of many sessions

A small support desk run by two **resident agents**, each filled by several long-lived Claude Code sessions
([docs/proposals/re-entrant-residents.md](../../docs/proposals/re-entrant-residents.md), SPEC §9.3, *A resident of many
sessions*). Built on 2026-12-04 as a prototype ahead of the owner's approval, at the owner's instruction; the owner
decides.

- The **desk** keeps one session per topic (login, billing, docs). A session holds at most two tickets; a third login
  ticket opens a second login session (`login-2`); with three sessions holding tickets, a fourth topic's ticket
  **waits for a session**. A ticket stays with its session until it is resolved; if it comes back (reopened), it goes
  back to the **same conversation**, which remembers what it tried.
- The **lead** keeps one session per milestone. It breaks the owner's milestone into tickets for the desk (its
  `open-ticket` valve: fan-out), is woken each time one of those tickets changes (fan-in), and asks the tracker to close
  the milestone when they are all resolved. The tracker (`sim/desk.py`, playing the world) closes it **only** when every
  ticket of it is resolved, so "closed" is measured, not just said.

## The model, in plain words

- **Tickets** (projection `ticket`): open, working, blocked, resolved, reopened. Each says its `topic`, its `origin`
  (`customer` or `lead`) and, for the lead's, its `milestone`.
- **Milestones** (projection `milestone`): planned, working, closed. A milestone's tickets are its members: the page
  counts them (1 of 2 resolved).
- **Stocks and flows.** `tickets-open` fills from three flows: `tickets-from-customers` (a disturbance: nothing of ours
  controls it), `tickets-from-lead` (the lead's valve: to the desk's loop, another loop's valve, never a disturbance)
  and `reopens` (a disturbance); it drains through `resolutions` (the desk's valves). `milestones-open` fills from
  `milestones-planned` (to the lead's loop a disturbance: the owner's milestones arrive as work it must clear) and
  drains through `milestones-closed` (the lead's valve, `close-milestone`, which the tracker carries out only when every
  ticket is resolved).
- **The world is not a valve.** `feed` and `customer` play the customers and the owner; they declare no `out:`, so
  what they write is measured by the flows' sensors as disturbances (invariant 7). `ergostat check` says each has "no
  visible effect" as a valve: right, for the world.
- **Goals.** `tickets-answered`: at most 2 tickets open. `milestones-delivered`: no milestone left open.
- **The two loops** are not a cascade: the lead does not set the desk's goal, it adds work to the desk's stock. In
  control terms the lead is a supervisor that generates load for the inner loop; the two loops are coupled through the
  stock of open tickets.
- **Bounds.** `budget: {daily: 2, max-cost: 0.6, feedback: on}`: two dollars a day for the whole model, each round
  reserving 0.6 (the backstop: no turn takes more than its share of it), and each topic's turns capped at 3 times what
  its own turns have cost (95th percentile), learned from the record (*What a topic costs*, below). The
  desk: `turns-an-hour: 60`, `gap: 15s`; the lead: 30 and 20 s. At most 3 + 2 Claude processes, usually one or two.

The other parts: `feed` (a program, every 3 s, plays `sim/scenario.json`: three customers' tickets at once, the owner's
milestone at 5 s) and `customer` (a program, 20 s after a ticket is blocked or resolved: answers a customer's blocked
ticket once, and reopens ticket/3 once).

## Running it

You need ergostat checked out (here `/path/to/ergostat`), `uv`, VictoriaMetrics, and, for the live run, Claude Code
(`claude`) signed in. Everything below uses its own folders and port, never your own `~/.ergostat` or VictoriaMetrics.

```sh
cp -R /path/to/ergostat/examples/resident-desk /tmp/desk && cd /tmp/desk
victoria-metrics -storageDataPath=/tmp/desk-vm -httpListenAddr=127.0.0.1:18431 -retentionPeriod=1y &
export ERGOSTAT_HOME=/tmp/desk-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18431
```

**Without AI** (the scripted stand-in plays Claude Code; nothing is spent; `CLAUDE_CONFIG_DIR` keeps the stand-in's
transcripts out of your own `~/.claude/projects`):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/desk-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18790
```

**Live** (real Claude Code, sonnet; about $1 for the first three minutes, see below):

```sh
uv run --project /path/to/ergostat ergostat run --foreground --port 18790
```

Run it under `uv run` as shown: the programs in `sim/` call `python3`, which must find ergostat. Open
http://127.0.0.1:18790 and look at:

- **Desk** (in the nav bar): the goals; *Sessions*, the sessions running now and what each holds (a resolved ticket
  is let go by the round that resolved it; each row opens that session's page); *Who worked on what, when*, a lane per
  session, a bar per turn over the turns' own times, its tickets beside it where they fit (hover a bar for them);
  *Each turn*, the same as a table, newest first: which session, what it was given, how long it waited and what it
  cost; and *Tickets*, each with its state, origin and, for the lead's, its milestone.
- **Agents → desk** and **Agents → lead**: the head says *a session per topic, at most 3 · 3 sessions hold items*;
  *Now* says how many sessions hold items and how many tickets wait for a session; *Waiting for its next turn* (shown
  only while something waits) says, for each thing waiting, which session it waits for; *Its sessions* lists every session, live ones first, with what each
  holds, its context and its last turn.
- A **session's page** (click a session): what it holds (while it holds something), its last move (*took ticket/3 (back to it)*, *let go of
  ticket/3: it left the block's states (finished)*), and its whole conversation, both visits if a ticket came back,
  with a box at the bottom to say something to that one session while it runs.
- **ticket/3** and **milestone/1**: the head counts the *sessions* that worked it (every session that held it, now or
  before); each field says who set it, by its block and rung (*state resolved, set by desk, AI*), never "user".
- **Diagrams → Blocks**: the desk block's caption says *desk · AI agent · a session per topic, at most 3*; the agent
  page's *Its loop* says the same under the desk, with the lead's tickets drawn from below as another loop's valve.

**How long to wait.** With the stand-in, give it a minute before reading the page: milestone/1 closes at about 27 s
and ticket/3 comes back to its session at 53 s (the table below). Live, give it about three minutes. A session holding
nothing ends after its `idle:` (90 s for the desk's, 2 min for the lead's), so 2 to 3 minutes after its last turn
*Its sessions* shows it ended (*idle*): that is the configuration, not a fault, and a ticket that comes back within
`keep:` takes its session up again.

Stop it with Ctrl-C: each live session is recorded as ended (*ergostat stopped*), still holding its tickets, and the
next start takes each up again with them, its conversation resumed. `sim/state/` keeps the feed's place and the tracker's world: delete it to play the scenario again.
**To say hello**: open **Agents → desk** (or **lead**), type in the box under *Its conversation* (`hello`), and press
Send (or ⌘↵). The answer shows under the box within a turn (about a second with the stand-in, 5 to 15 s live), *desk,
AI agent, in session/desk-login-… answered: …*, and in the conversation above it, without a reload. A message about
`block.desk` goes to every session holding tickets (the first answer answers it); with none running (all ended
*idle*), the session that ran last is taken up again, its conversation resumed, and with none ever, one is opened for
your words (`desk-owner`). A session's own page has the same box, for that one session, running or ended (an ended
one is taken up again). From a terminal: `ergostat message --about block.desk "hello"` (or `--about
session/desk-login-...`, or a ticket's id: the session that holds it).

## What you will see: the stand-in run (2026-12-04)

Times from the first event. With the stand-in every turn takes under a second, so the order is set by the
configuration alone (`gap: 15s`, `items-each: 2`, `most: 3`, the customer's 20 s, `warm: 10s`, `idle: 90s`).

| t | What happened | Why, from the configuration |
|---|---|---|
| 0.5 s | ticket/1 (login), ticket/2 (billing), ticket/3 (login) arrive from customers | `sim/scenario.json` |
| 0.6 s | the desk's first round: the **login** session holds ticket/1 and ticket/3 (full), the **billing** session ticket/2; each takes a turn, one after the other, and blocks its tickets on the customer | `by: topic`, `items-each: 2` |
| 6.5 s | milestone/1 planned; the lead opens a session for it, which **opens ticket/4 (login) and ticket/5 (docs)** | `by: item`; the lead's `open-ticket` |
| 16 s | the desk's next round: login is full, so a second session **login-2** takes ticket/4 and resolves it; ticket/5 **waits for a session** (3 sessions hold tickets) until, in the same round, login-2 lets ticket/4 go and a **docs** session takes ticket/5 and resolves it | `items-each: 2`, `most: 3`; a round lets go what it finished |
| 21 s | the customers reply to ticket/1, 2, 3 | the customer's 20 s |
| 27 s | the lead's turn, **woken by its tickets' resolutions** (members' news): 2 of 2 resolved, it asks to close; the tracker closes milestone/1, **2 of 2 resolved** | `with: [tickets]`, the tracker's rule |
| 32 s | login resolves ticket/1 and ticket/3, billing ticket/2; each is let go by that round | |
| 53 s | the customer **reopens ticket/3**; it goes **BACK** to the login session that resolved it | `held`, `keep: 1d` |
| 2 to 3 min | sessions holding nothing for 90 s **end** (`session.ran`, why idle) | `idle: 90s` |

## The live run (2026-12-04)

Real Claude Code 2.1.333, sonnet, its own `ERGOSTAT_HOME` and VictoriaMetrics, about three minutes, then stopped. It
cost **$0.91**: 17 rounds, 21 turns in 5 sessions (login, billing, login-2, docs, and the lead's), each turn $0.02 to
$0.09. At most **4** Claude processes were open at once (sampled every second; usually 1 to 3). Every session after
its first turn was taken up again with `--resume` (its process closed after 10 s idle).

- The login session blocked ticket/1 and ticket/3 with real questions ("is your phone's time set to automatic?"),
  resolved ticket/3 from the customer's reply, and when ticket/3 was **reopened** 20 s later it was still that
  session's (no round had let it go in between), so the same conversation took it up again and wrote: *"Last time we
  had you set the phone clock to automatic, and the code is still rejected. Please tell us which authenticator app you
  use ..."*. (In the stand-in run the ticket had been let go first, and came back marked *BACK to you*.)
- The price of rounds showed: with real turns of 5 to 10 s, one round of three turns took about 30 s, so ticket/5 waited
  for a session for about two minutes, until a round began after ticket/4 was resolved (the proposal's section 4.1:
  measured by each turn's `waited`, on *Who worked on what, when*).
- The lead opened two tickets (login fixes, release notes), was woken by each change to them, noted progress on the
  milestone twice (once correcting its own note), and closed it with a summary built from both results once the
  tracker could see both resolved: *"2 of 2 resolved"*.
- The checks worked: four of the desk's claims were **contradicted** (it said a ticket was still blocked while the
  customer's reply had moved it to working), and said so on the agent page.
- What the run taught: the first customer stand-in answered every blocked login ticket with the same words, so the AI
  kept asking and the customer kept repeating. `sim/customer.py` now answers each ticket once, in its own words, and
  never a ticket the lead opened.

## After the fixes: the live run again (2026-12-04)

The same, after an independent check: real Claude Code, sonnet, about three minutes, **$0.33** (12 turns), then
Ctrl-C. Every ticket and milestone act was said by `desk` or `lead`, never `user`; ticket/5 got its docs session in
the round that let ticket/4 go (no two-minute wait); resolved tickets were let go by the round that resolved them;
ticket/3, reopened, went back to its login session, which this time found the real cause (a new phone, its 2FA secret
not carried over). At Ctrl-C the five live sessions were recorded as ended, *ergostat stopped*, and no Claude process
was left. This time the AI desk blocked both of the lead's tickets, asking the lead which login fixes were meant (the
lead's titles were vague), and the lead said it waits on the owner: the milestone stayed open. A reply to the lead's
session from its page (or `ergostat message --about session/lead-milestone-1-...`) moves it on.

## What a topic costs (2026-12-05)

Each topic is a **line of work** of the desk (docs/proposals/cost-feedback.md, SPEC §9.9): its turns' costs are
measured, compared each day with what that topic's turns cost when its line was learned, and, with `feedback: on`,
each turn is stopped at a cap learned from them. To see it without weeks of waiting, `sim/history.py` writes eight
weeks of the desk's turns before today (none spent: tokens priced as sonnet's), in which login's turns came to cost
about 2.5 times as much four weeks ago (their context grew from about 20k tokens to 60k), and runs the day's check as
the engine would have four weeks ago. VictoriaMetrics must keep two months (`-retentionPeriod=1y`, above). In the
example's folder, with the settings above:

```sh
uv run --project /path/to/ergostat python sim/history.py
uv run --project /path/to/ergostat ergostat cost --check
```

What it said (2026-12-05):

```
LINE            STATE   A TURN NOW  REFERENCE  ×     STOPS (7 D)  CAP
login (desk)    rising  $0.089      $0.042     2.1×  0            $0.32
billing (desk)  steady  $0.040      $0.040     1.0×  0            $0.25
docs (desk)     steady  $0.029      $0.029     1.0×  0            $0.25
login (desk): $0.089 a turn over the last 14 days at today's prices, $0.042 when learned (10-10 to 11-06); 14 of 14
session-days above it, for 14 days. Context a turn 61k tokens, 20k tokens when learned; output a turn 7k tokens, 4k
tokens when learned; capped at $0.32 a turn (3 × p95 $0.11 of 168 turns)
billing (desk): $0.040 a turn, learned from 112 costs (10-10 to 11-06); capped at $0.25 a turn (the floor, $0.25)
docs (desk): $0.029 a turn, learned from 56 costs (10-10 to 11-06); capped at $0.25 a turn (the floor, $0.25)
```

Then run the desk with `sim/costs.json`, the stand-in of the run above with one turn that runs away (the first turn
given ticket/4, the lead's login ticket, streams messages of $0.19 each, each a call to resolve left without its
result):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/costs.json \
  CLAUDE_CONFIG_DIR=/tmp/desk-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18790
```

What you will see, about 16 s in: the **login-2** session's turn on ticket/4 is interrupted after its second message,
at **$0.37** of its **$0.32** cap (login's learned cap; it can pass it by one call), recorded on the turn as *stopped:
cap*, not as a failure; its session is kept and told at its next turn (the heartbeat's, or news of ticket/4) that its
last turn was stopped while `mcp__actions__resolve` had no result. The other turns go as before; the stand-in reports
$0 a turn, and the meter's price of its tokens (about $0.001) is kept beside it (`metered`) since the two differ.

- **Agents**: *Standing out* counts *1 costs more*; the desk's row says *desk · costs more: 2.1× a turn (login)*, with
  the words beside it.
- **Agents → desk**, *What it did*: *cost by line*, each topic's line in words.
- **Goals → tickets-answered**, *Its parts along the loop*: the desk's controller and valve rows in amber, *costs more:
  2.1× a turn (login)*. The goal stays *met*: a cost rise is not a stuck goal, and nothing goes to the Inbox.
- `ergostat cost --json` for the same as data; `ergostat cost --rebase desk/login` takes login's cost now as its
  reference (learned again from the next 28 days).

## Tests

`tests/test_resident_assign.py` (sharing items out), `tests/test_resident_sessions.py` (rounds, each session's own
state, resume, re-entry, refusals, messages, handoff, the run's reserve, failures), `tests/test_resident_fanout.py` (this
example, compressed to seconds, with the stand-in), `tests/test_resident_desk_example.py` (`check`, the dashboard's
queries, and `sim/history.py`'s login rise), `tests/test_spend_resident.py` (a turn stopped at its cap), and a browser case in `tests/test_react_pages.py`. None runs a real model.
