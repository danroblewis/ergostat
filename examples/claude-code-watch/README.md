# Claude Code's own sessions, subagents and workflows

Ergostat watching **Claude Code** itself: each session in one project folder, each subagent it spawned (and each that
a subagent spawned), and each workflow run with its phases and agents, as items you can open, query and count
([docs/proposals/claude-code-watch.md](../../docs/proposals/claude-code-watch.md)). Built on 2026-12-04 as a prototype
ahead of the owner's approval, at the owner's instruction; the owner decides.

It is a **measurement**: sensors and a collector, no goal, no valve. Nothing here acts on Claude Code.

## What it reads, and what it keeps

`python -m ergostat.claude_watch --root DIR` reads one Claude Code project folder **read-only** (it never writes
there), each file from where it left off (its place kept in `--state`):

| Claude Code writes | The item it becomes |
|---|---|
| `<folder>/<session>.jsonl` | `session/cc-<sid8>`: `observed_as: claude-code`, its title, workdir, model |
| `<session>/subagents/agent-<id>.meta.json` and `.jsonl` | `session/cc-<sid8>-<agent10>`: `observed_as: subagent`, `parent` (the session, or at depth 2 the subagent that spawned it), `depth`, `agent_type`, `description`, `model`, `prompt` (its first line) |
| `<session>/subagents/workflows/<run>/agent-*` | a subagent whose `parent` is the workflow `session/cc-<sid8>-wf-<run8>` (made from this folder alone while the workflow runs), with its `phase` and `label` |
| `<session>/subagents/workflows/<run>/journal.jsonl` (a running workflow's live journal) | each agent's `label` and `phase` while the workflow runs, and which agents have returned |
| `<session>/workflows/wf_*.json` (a workflow's final journal, written by Claude Code when the workflow ends) | the workflow `session/cc-<sid8>-wf-<run8>`, corrected: `observed_as: workflow`, its name, `phases`, `agents`, and each agent's `phase` and `label` |

Each is `session.started` (`how: observed`) when first seen and `session.ran` when it ended (a subagent whose meta
says finished, a workflow whose journal says so, or a file that has not grown for `--idle`), with `turns`, `tokens_in`,
`tokens_out`, `cost_usd`, `seconds`, `outcome` and `said` (its last words, 300 characters). `outcome` is one word
whoever said it: `finished`, `failed` or `stopped` (a meta's `stoppedByUser`, a cancelled workflow), or `idle` when the
watcher only saw the file go quiet. The cost is an **estimate** from each assistant message's tokens
(`costs/prices.py`); it is charged to no budget, since ergostat ran none of it; a workflow's turns and cost are its
agents'. A session that grows again is `session.started` again (`how: again`). What a first look got wrong or could
not know yet (a workflow's journal, a first line with no time, a meta whose model is `inherit`) is corrected by a
`session.progress` with the changed fields.

**It copies no transcript.** Only the tree, the tokens, the cost and two short heads (the first line of a prompt, the
last words). Your sessions may hold pasted keys or a client's name: those stay in Claude Code's files. Still, the heads
land in your ergostat record: point it at a project whose prompts you are content to keep there.

**Bounds.** `--root` is one project's folder; Claude Code's whole `~/.claude/projects` folder is refused unless you add
`--all`. `--since 2d` (sessions whose files changed in the last two days) and `--most 200` (sessions, the newest). Its
first look at a busy project reads every recent transcript once (here: 558 MB in about 5 s); after that only new lines.

The `parent` relation (its inverse `subagents`) is built into the session materialization, so a session's page and the
model query follow it: `all | item session/cc-5e551011 | items | follow subagents`.

## Running it on the made-up folder

```sh
cp -R /path/to/ergostat/examples/claude-code-watch /tmp/ccw && cd /tmp/ccw
victoria-metrics -storageDataPath=/tmp/ccw-vm -httpListenAddr=127.0.0.1:18461 &
export ERGOSTAT_HOME=/tmp/ccw-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18461
uv run --project /path/to/ergostat ergostat run --foreground --port 18796
```

`play` (a program block, every 5 s) writes `sim/state/projects/demo/` a few lines at a time, about two minutes of a
session's life at four times speed, its times ending at the moment the play began (so it reads as a session of a few
minutes ago): a session asks three reviewers (subagents, depth 1); the second reviewer spawns a
fourth to check the numbers (depth 2); the third reviewer never finishes; then a workflow, *build-pipeline*, runs two
phases with three agents, its journal written only at its end, as Claude Code does. Nothing in it is from a real
session. Open http://127.0.0.1:18796 and look at
**Subagents** in the nav bar:

- *Now*: how many sessions, subagents and workflows are running or ran, and what they spent;
- *Sessions*: each session seen (a row opens its page: its subagents follow from it);
- *Fan-out*: how many subagents each parent spawned and what they spent (a workflow is a parent of its own, its cost
  never counted again under its session); *Spent under each parent*, the same as bars;
- *Subagents, newest first*: its parent, depth, what it was asked, its model, how it ended, turns, time, cost;
- *Workflows* and *A workflow's agents by phase*.

Each panel's menu has **Open in Query**, to ask more (`... | where depth = 2`, `... | sum cost_usd by model`).
After two quiet minutes (`--idle 2m`) the unfinished reviewer and the session itself are recorded as ended, `outcome:
idle`. Delete `sim/state/` to play it again.

## Running it on your own sessions (read-only)

Point `--root` at **one** of your project folders, in place of the made-up one, and keep its state beside your copy:

```sh
cp -R /path/to/ergostat/examples/claude-code-watch /tmp/mine && cd /tmp/mine
ls ~/.claude/projects/                       # one folder per project: -Users-you-yourproject
```

In `ergostat.yaml`, delete the `play` block and change the watcher's line to:

```yaml
      run: python3 -m ergostat.claude_watch --root ~/.claude/projects/-Users-you-yourproject --state .state/watch.json --since 2d --most 200
```

Then run it as above, with an `ERGOSTAT_HOME` of its own (never one you use for anything else) and your own free
ports. Or try the watcher alone first, printing what it would record and writing nothing but its state file:

```sh
uv run --project /path/to/ergostat python -m ergostat.claude_watch --root ~/.claude/projects/-Users-you-yourproject \
  --state /tmp/watch.json --once | head
```

**Its transcripts too** (`--transcripts state`): each watched file is copied, as it grows, into the state folder's
`sessions/` (run by hand with `--once`, `sessions/` beside the `--state` file; `--transcripts DIR` names another), and the item's `transcript` names the copy, so its page shows the conversation (the engine reads it into
`claude.*` events). Nothing is scrubbed (ergostat gave these sessions nothing to scrub): a key or a name pasted into
a session is copied into the record. Off unless you add it.

**Ergostat's own sessions are not recorded twice.** Each session ergostat starts is named, before it starts, in
`claude-sessions.jsonl` in its model's state folder and in `$ERGOSTAT_HOME` (`~/.ergostat`). The watcher, run as the
model's daemon, reads its own model's list (`--own FILE` names another): it records nothing for that session, and that
session's subagents are under ergostat's own item. It also reads the home's list and each model's state folder's list under the home (sessions started before the
home's list was kept), every model's on this machine: the
sessions of any other model (a designer, a desk, a review) are recorded by that model, never here, nor their subagents.

**Checked on a real folder** (2026-12-04, read-only, `--all --since 30d`: 5,000 sessions, 1,766 subagents, 31
workflows, 27 s, no file failed). What real folders hold beyond the made-up one, each read now and reproduced by hand
in the tests: a workflow's agent sent to the background (one item over its two files), a running workflow's live
`journal.jsonl`, sessions derived from another (`derived-from`: by a subprocess, its child; by a resume or a
compaction, said; one compacted or resumed under its own id derived from nothing), `continued-in`, `custom-title` and `agent-name` lines, and compactions (counted; their summary is
never the session's prompt).

## Tests

`tests/test_claude_watch.py`, on the made-up folder (`sim/play.py`), no AI: the tree (depth 1 under the session, depth
2 under its subagent, a workflow's agents under the workflow, also while it runs with no journal yet), prices and
outcomes (one word each), a workflow's cost its agents', a late first time and an inherited model corrected, nothing recorded twice, a grown
file read on from where it was, quiet past `--idle` ending and growth starting again, no transcript copied, the whole
projects folder refused without `--all`, `--most`, the example's `check` and every panel's query, and `follow
subagents`.
