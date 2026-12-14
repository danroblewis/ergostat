# The Supervisor: a resident agent that builds an SRE's loops on request

The prototype of [docs/proposals/supervisor.md](../../docs/proposals/supervisor.md). The owner, an SRE, talks to the
**Supervisor**, a resident AI agent (SPEC §9.3, *A resident*). It reads the model, the record and the items through
read tools, and changes the model **only by proposing**: each change is checked, dry-run on the whole model, judged and
written by the `accept:` policy, and can be undone. It never edits a file and never acts on the world.

Everything here is invented and generic: an organisation of four teams (payments, search, identity, storage), their
chat, their ticket queue and their pages.

## The model, as it starts

- **Three collectors** (daemons; `sim/world.py` says what each prints): `chat-feed` (`chat.message`, `chat.reaction`
  in team channels), `tickets-feed` (`ticket.created|assigned|status|commented`), `paging-feed`
  (`page.triggered|acknowledged|resolved`, `incident.opened|mitigated|resolved`). The world runs in 10-minute cycles.
  In each cycle one team has an **outage** (a page, an incident thread, an incident, a P1 ticket; mitigated after 4
  minutes), one reviews a **postmortem** of an earlier outage (a thread that says "outage" often, and nothing is down),
  one cuts a **release**, and one **asks SRE for help**. Around them there is ordinary chatter, ordinary tickets and
  low-urgency pages.
- **Three materializations**: `thread`, `ticket`, `page`.
- **The owner's notification channel**: the action `notify` (`sim/notify.py`, a stand-in for a message to the owner,
  written to `sim/state/notifications.jsonl`), and a program the owner already had, `sim/notify_items.py MATERIALIZATION
  STATE [FIELD ...]`, which tells the owner about each item newly in a state.
- **The Supervisor**: `type: ai`, `resident:`, `sees: all` (its read tools), `tools: []` and `actions: []` (no file,
  no shell, no valve on the world), prompt `prompts/supervisor.md`. A **judge** with `accept: all`.
- `budget: {daily: 5, max-cost: 2}`.

There are no stocks, goals or loops. Each one below was added by the Supervisor because the owner asked for it.

## What is new in ergostat for it

- **`sees:`** on an `ai` block (`ergostat/actions/sees.py`): read tools that ergostat's MCP server serves beside the
  session's valves. They are `query` (the model query, SQL, PromQL or the events language, as the Query page asks),
  `model_file` (the model's own YAML), `changes` (recent model changes and their state), and the read-only tools of
  `ergostat mcp` (`explain`, `check`, `items`, `events_query`, `materialization_try`, `try_change` ...). They run in ergostat's
  process, outside the session's sandbox, and only read. The tools that write are never served.
- **`asked:ergostat.message/ID`** evidence (`numbers/improve.py`): the owner's message, sent to the block that
  proposes. It supports any change that block makes. The judge passes such a change on `check` and the dry run, because
  the record cannot yet say anything about a loop that does not exist. A finding the change makes is reported in the
  verdict and does not refuse it.
- **`verify:`** on a proposal: what its maker will measure to know the change works. It is kept on the change.
- A materialization a block adds is stamped `# inferred: ergostat.model-change/ID`, as modelling's are (invariant 11).

## Running it

It runs the real Claude Code (`claude` signed in). Use its own state folder and its own VictoriaMetrics, never the
ones you use:

```sh
cp -R examples/supervisor-sre /tmp/ss && cd /tmp/ss
victoria-metrics -storageDataPath=/tmp/ss-vm -httpListenAddr=127.0.0.1:18461 &
export ERGOSTAT_HOME=/tmp/ss-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18461
uv run --project /path/to/ergostat ergostat run --foreground --port 18871
```

Talk to it with `ergostat message --about block.supervisor "..."`, or with the page's `POST /api/message` (`"about":
"block.supervisor"`). Read its answers with `ergostat messages ID`, and its changes with `ergostat item --materialization
ergostat.model-change`. Its turns are on `ergostat item ergostat.resident/supervisor`, and its session is an item of
its own (`session/supervisor-...`). Revert any change from its page. To start over, delete `sim/state/`.

## The live run (2026-12-04)

Real Claude Code 2.1.333, sonnet, with its own `ERGOSTAT_HOME` and VictoriaMetrics. Clock times; the world began at
03:03:35, so payments' outage began at 03:04:35 (its page), with its incident thread from 03:04:45.

| Asked | Owner asked | The Supervisor | Written |
|---|---|---|---|
| 03:05:22 | (a) "add a loop that tells me when a team seems to be in an outage, with the threads that show it" | Read the model file, the materializations, the record's shape, and the chat messages that mention outage, 500s or an incident. It tried a draft materialization on the record (4 events matched, all payments) and the whole change with `try_change`, then proposed **one change**: materialization `team-outage` keyed by team (in-outage on a message saying outage, "500s" or "declaring an incident" unless it says postmortem or drill, and on `incident.opened`; recovered on mitigated, resolved or "all clear"; it keeps `threads` and `signs`); stock `teams-in-outage`; goal `no-team-in-outage` (`<= 0`); block `outage-notifier` (`goal:` it, every 30 s, `notify_items.py team-outage in-outage threads signs`, `actions: [notify]`). Its answer listed each part, the evidence, what `try_change` said (3 findings: a notification loop has no feedback and moves no flow; "I expect these because the loop only tells you"), its limits, and what to verify. Turn: 42 s, **$0.18**. | passed ("a change the owner asked for: it compiles, checks and passes the dry run on the whole model") and written by policy at 03:06:04, every part stamped `inferred:`. The notifier ran at once and told the owner: **payments** (thread/payments-1, with its words) and **search** (thread/search-2: "nice writeup. the outage timeline section is really clear") |
| 03:06:26 | (b) "why does it think team search is in an outage?" | Read `team-outage/search`'s `lineage` (the model query: each field's **set in**, the event that set it), the events that mention search, and its own changes. Answered with the thread and the messages: "eli: 'nice writeup. the outage timeline section is really clear' ... My rule skipped [the first message] because it says 'postmortem', but it judges each message on its own." In the **same turn** it proposed a revised rule (the word "outage" alone no longer counts; "this is an outage", "we have an outage", "having an outage", "500s", "declaring an incident" do), tried on the record first: "search drops out and payments stays". Turn: 28 s, **$0.23** | passed and written at 03:07:05; `team-outage` folded again: search gone, `teams-in-outage` 2 → 1, no further notification |
| 03:07:18 | (c) "that rule is wrong, it fires on the word 'outage' in a postmortem" | Read its changes, the file, and the postmortem thread's messages. Tried the materialization again, and read the goal's `loop.off` and the notifier's runs. Answered that the fix from (b) was already written, so it proposed no new change, and said what is still not covered ("a postmortem reply such as 'the 500s lasted 40 minutes', without the word 'postmortem', would still fire it"). Turn: 22 s, **$0.14** | nothing new |
| 03:08:49 | (d) "can you make me a dashboard of it: which teams are in an outage now, the threads that show it, and how that changed today" | Found the materialization views (`team_outage`, `thread`, `transitions`) and ran each panel's query on the record. Its first try was refused for its kind ("it changes dashboards: alone: a display change"), so it proposed a `display` change: dashboard `team-outages` with a stat (how many now), a table (which teams, since when, threads, signs), a table (the threads, joined from `thread`), a time chart (`teams_in_outage`) and a table (what changed today, from `transitions`). It said what the page should show now and that it had not seen it drawn. Turn: 33 s, **$0.74** (its session was resumed after a wrapper restart, so its cache was written afresh) | passed and written at 03:09:22; each panel's query answers (0 teams now; payments' thread; payments in-outage 03:04:50, recovered 03:08:51 on `incident.mitigated`) |

**Cost:** 4 turns, **$1.29** in all (sonnet), within the day's $5. It is idle between asks and spends nothing then.

**What the run showed that needs work** (each is in the proposal's open questions):

- In (b) it proposed a fix when the owner had only asked why. It cited the "why" message as `asked:`, and the change
  was written. That was useful here, but `asked:` evidence should perhaps be limited to a message that asks for a
  change, or a fix offered this way should wait for a yes.
- The revised rule was recorded as a `parameter` change, because `improve.kind_of` reads an edited `when:` expression
  as a value. It was passed on the `asked` path regardless, but the label is wrong.
- Its next turn is not told what became of its proposals. It reads `changes` itself (it did in (b) and (c)). The batch
  could carry its own changes' verdicts.
- The dashboard's panels are SQL. CLAUDE.md asks for model queries first. The prompt names the model query, but the
  agent went to the views it could join.
- Its read tools read the project their server loaded. A change written mid-session was not seen until a fix in this
  branch (`actions/server.py`: the project is read again when the model's files change), and the wrapper was
  restarted to load that fix before (d).
- The `spec` tool returns the whole SPEC (1.25 M characters). It was refused for its size, and nothing came of it.

## Tests

`tests/test_supervisor.py` runs it with the scripted stand-in for Claude Code (`tests/resident_fake_claude.py`, its
`message` rule), never a real model. It covers: the example checks; `sees:` compiled and refused for a tool that is not a read tool;
the actions server serves the read tools and none that write, and recording nothing; `asked:` evidence only for the
block it was sent to and only from the owner; an asked change judged by check and written under `accept: all`; a change
to who decides refused; and the whole path: a chat message wakes the resident, its session calls `model_file`, `query`
and `try_change` on its own MCP server, proposes, answers, and the judge writes the change.
