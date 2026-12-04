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
  controls it), `tickets-from-lead` (the lead's valve) and `reopens` (a disturbance); it drains through `resolutions`
  (the desk's valves). `milestones-open` fills from `milestones-planned` (the owner's command) and drains through
  `milestones-closed` (the tracker).
- **Goals.** `tickets-answered`: at most 2 tickets open. `milestones-delivered`: no milestone left open.
- **The two loops** are not a cascade: the lead does not set the desk's goal, it adds work to the desk's stock. In
  control terms the lead is a supervisor that generates load for the inner loop; the two loops are coupled through the
  stock of open tickets.
- **Bounds.** `budget: {daily: 2, max-cost: 0.6}`: two dollars a day for the whole model, each round reserving 0.6. The
  desk: `turns-an-hour: 60`, `gap: 15s`; the lead: 30 and 20 s. At most 3 + 2 Claude processes, usually one or two.

The other parts: `feed` (a program, every 3 s, plays `sim/scenario.json`: three customers' tickets at once, the owner's
milestone at 5 s) and `customer` (a program, 20 s after a ticket is blocked or resolved: answers a customer's blocked
ticket once, and reopens ticket/3 once).

## Running it

You need ergostat checked out (here `/path/to/ergostat`), `uv`, VictoriaMetrics, and, for the live run, Claude Code
(`claude`) signed in. Everything below uses its own folders and port, never your own `~/.ergostat` or VictoriaMetrics.

```sh
cp -R /path/to/ergostat/examples/resident-desk /tmp/desk && cd /tmp/desk
victoria-metrics -storageDataPath=/tmp/desk-vm -httpListenAddr=127.0.0.1:18431 &
export ERGOSTAT_HOME=/tmp/desk-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18431
```

**Without AI** (the scripted stand-in plays Claude Code; nothing is spent):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  uv run --project /path/to/ergostat ergostat run --foreground --port 18790
```

**Live** (real Claude Code, sonnet; about $1 for the first three minutes, see below):

```sh
uv run --project /path/to/ergostat ergostat run --foreground --port 18790
```

Run it under `uv run` as shown: the programs in `sim/` call `python3`, which must find ergostat. Open
http://127.0.0.1:18790 and look at:

- **Desk** (in the nav bar): the goals, the sessions holding tickets now (each row opens that session's page), *Who
  worked on what, when* (a lane per session, each turn a bar labelled with the tickets it was given), and the
  milestones with their tickets.
- **Agents → desk** and **Agents → lead**: the head says *a session per topic, at most 3 · 3 sessions hold items*;
  *Now* says how many sessions hold items and how many tickets wait for a session; *Waiting for its next turn* says, for
  each thing waiting, which session it waits for; *Its sessions* lists every session, live ones first, with what each
  holds, its context and its last turn.
- A **session's page** (click a session): what it holds, and its whole conversation, both visits if a ticket came back,
  with a box at the bottom to say something to that one session.
- **ticket/3** and **milestone/1**: a ticket's history and the sessions that worked it; a milestone's tickets.
- **Diagrams → Blocks**: the desk's loop row says *AI, resident, a session per topic, at most 3*.

Stop it with Ctrl-C. `sim/state/` keeps the feed's place and the tracker's world: delete it to play the scenario again.
To talk to a session: its page's box, or `ergostat message --about session/desk-login-... "..."`; a message about a
ticket goes to the session that holds it, one about `block.desk` to every session holding tickets (the first answer
answers it).

## What you will see: the stand-in run (2026-12-04)

Times from the first event. With the stand-in every turn takes under a second, so the order is set by the
configuration alone (`gap: 15s`, `items-each: 2`, `most: 3`, the customer's 20 s, `warm: 10s`, `idle: 90s`).

| t | What happened | Why, from the configuration |
|---|---|---|
| 0.5 s | ticket/1 (login), ticket/2 (billing), ticket/3 (login) arrive from customers | `sim/scenario.json` |
| 0.6 s | the desk's first round: the **login** session holds ticket/1 and ticket/3 (full), the **billing** session ticket/2; each takes a turn, one after the other, and blocks its tickets on the customer | `by: topic`, `items-each: 2` |
| 6.5 s | milestone/1 planned; the lead opens a session for it, which **opens ticket/4 (login) and ticket/5 (docs)** | `by: item`; the lead's `open-ticket` |
| 16.7 s | the desk's next round: login is full, so a second session **login-2** takes ticket/4 and resolves it; ticket/5 **waits for a session** (3 sessions hold tickets) | `items-each: 2`, `most: 3` |
| 21 s | the customers reply to ticket/1, 2, 3 | the customer's 20 s |
| 27 s | the lead's turn, **woken by ticket/4's resolution** (a member's news): 1 of 2 resolved, it waits | `with: [tickets]` |
| 32 s | login-2 holds nothing, so ticket/5 gets a **docs** session; login resolves ticket/1 and ticket/3, billing ticket/2, docs ticket/5 | |
| 47 s | the lead sees both tickets resolved and asks to close; the tracker closes milestone/1, **2 of 2 resolved** | the tracker's rule |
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

## Tests

`tests/test_resident_assign.py` (sharing items out), `tests/test_resident_sessions.py` (rounds, each session's own
state, resume, re-entry, refusals, messages, handoff, the run's reserve, failures), `tests/test_resident_fanout.py` (this
example, compressed to seconds, with the stand-in), `tests/test_resident_desk_example.py` (`check` and the dashboard's
queries), and a browser case in `tests/test_react_pages.py`. None runs a real model.
