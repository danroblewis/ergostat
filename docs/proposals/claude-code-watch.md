# Watching Claude Code's own subagents, as session items

Status: **built as a prototype ahead of approval, at the owner's instruction of 2026-12-04; the owner decides.**
Built in round 2 of re-entrant-residents.md (its section 16): `ergostat/claude_watch.py`, `examples/claude-code-watch`,
`tests/test_claude_watch.py`. Where it differs from this text: workflows are read too (a workflow's journal,
`<session>/workflows/wf_*.json`, is an item of its own, `observed_as: workflow`, with its `phases`, and its agents,
under `<session>/subagents/workflows/<run>/`, are subagents whose `parent` is the workflow, with `phase` and `label`);
a subagent's `prompt` is the first line of its own first message, not looked up in the parent's `Agent` call; the
whole projects folder is refused unless `--all` is given (so the owner can still choose it); `session.progress` says
a running one's turns, tokens and cost (tokens as what is new since the last event, since the materialization sums them);
times (`started_at`, `ended_at`) are seconds since the epoch; heads are 300 characters. Round 3 (the same day):
`--transcripts DIR` (or `state`: the state folder's `sessions/`, which the engine reads into `claude.*` events) copies
each watched file as it grows and names the copy as the item's `transcript`; a session ergostat itself started is
recognised (`sessionlog.Kept` names each one, before it starts, in `claude-sessions.jsonl` in the state folder; the
watcher, run as the project's daemon, reads it: nothing is recorded for that session again, and its subagents' and
workflows' `parent` is ergostat's own item). **Formats met on this machine's real folder** (read-only, `--all --since
30d`: 5,000 sessions, 1,766 subagents, 31 workflows in 27 s; no file failed), each now read and reproduced by hand in
`tests/test_claude_watch.py`: a workflow's agent sent to the background, which goes on under `subagents/` with the
same id (one item, both files' turns and cost; it was started twice, the second time with nothing in it); a running
workflow's live `subagents/workflows/<run>/journal.jsonl` (its agents' labels and phases, and who returned, before the
end journal is written); `derived-from` lines (a session started by another's subprocess is its child, `parent`; one
resumed or compacted into a new id says `derived_from` and `derived_via`), `continued-in` (`continued_in`),
`custom-title` and `agent-name` lines in the transcript, and compactions (`compactions` counted; the compaction's
summary never taken for the session's `prompt`). Originally:
**proposal, 2026-12-04**. Split out of [re-entrant-residents.md](re-entrant-residents.md) after its two reviews
(A12, A13, B6, B9: section 6 here). To be built today only after that proposal's stages 1 to 5, as a prototype at the
owner's instruction of 2026-12-04; the owner decides. Its page needs no new component (the Bible check:
[bible/proposals/resident-sessions.md](../bible/proposals/resident-sessions.md), questions 5a to 5d).

## 1. The idea, in plain words

When a Claude Code session spawns subagents (the `Agent` tool), each one is a conversation of its own, with its own
cost, and a subagent can spawn more. Today the owner sees none of that in ergostat. The idea: a **watcher** reads Claude
Code's transcripts folder for one project, read-only, and records each session and each subagent as an item, with its
parent, its depth, how long it ran, what it cost and what it said last. Example: the owner's session spawned three
subagents to review a proposal, and one of them spawned a fourth; ergostat shows the four as rows under the session,
with $0.31, $0.12, $0.08 and $0.02 beside them.

## 2. What Claude Code writes (checked on this machine, Claude Code 2.1.333)

Beside each session's transcript, `~/.claude/projects/<folder>/<session-id>/subagents/agent-<id>.jsonl` (the
subagent's conversation) and `agent-<id>.meta.json`: its `agentType`, `description`, `model`, `toolUseId` (the parent's
`Agent` tool call that spawned it), `spawnDepth`, `finished`, and, **only at depth 2 or more**, `parentAgentId`. So:

- a depth-1 subagent's parent is the session whose folder it is in;
- a deeper one's parent is `parentAgentId`;
- its prompt is the input of the parent's `Agent` call with that `toolUseId`, found in the parent's transcript.

The meta has no field saying whether a subagent ran in the background; it is not recorded.

## 3. The watcher

A collector the owner names in their model (nothing watches anything of its own accord: invariant 12): a program block
with a daemon, `python -m ergostat.claude_watch --root DIR`, new (`ergostat/claude_watch.py`). It reads the folder
incrementally (each file's offset kept in its state, as `transcripts.json` does), never writes to it, and prints events
(the daemon protocol's own events, SPEC §9.7) onto items of the built-in `session` materialization.

| Seen | Event | Item and fields |
|---|---|---|
| a session file | `session.started` (`how: observed`) | `session/cc-<sid8>`: `observed_as: claude-code`, `agent_kind: ai`, `session_id`, `workdir`, `model` |
| it stops growing for `--idle` (10m) / grows again | `session.ran` / `session.started` (`how: again`) | |
| a subagent's meta file | `session.started` (`how: observed`) | `session/cc-<sid8>-<agentid8>`: `observed_as: subagent`, `agent_kind: ai`, `parent` (the relation, 5.1 of re-entrant-residents; a count or a sum by it reads the one id it holds: until 2026-12-04 a plain `parent_id` beside it said the same again), `depth`, `agent_type`, `description`, `model`, `prompt` (its first 500 characters) |
| its meta says finished | `session.ran` | `turns`, `seconds`, `tokens_in`, `tokens_out`, `cost_usd` (priced from each assistant line's usage by `costs/ai.py`), `said` (its last assistant text, first 500 characters) |
| a session ergostat itself started (its `session_id` already on a `session/...` item) | nothing for the session; its subagents name **that** item as `parent` | so a resident's own subagents appear under its session |

`role` is left empty: in ergostat a role is a part of the owner's control system (invariant 3), and the `sessions` step
finds a block's sessions by `role`. An observed subagent fills no role in the model. Its rung is said: `agent_kind: ai`,
and the page shows it as *ai, observed* (invariant 4).

**Bounds on what it reads and keeps** (the review's privacy and growth points):

- **One folder the owner names.** `--root` must be one project's folder; the watcher refuses Claude Code's whole
  `projects` folder (a root whose subfolders hold session files), saying "name one project's folder".
- **No transcripts by default.** It records the tree, the tokens, the cost and the two short heads (`prompt`, `said`).
  The owner's own sessions were not started by ergostat, so ergostat's secret scrubbing (`sessionlog.Copy`, which
  removes the credentials ergostat itself passed) would remove nothing from them: a pasted key or a client's name
  would be copied into the record. `--transcripts` copies them anyway, for a folder the owner chooses, and the README
  says plainly what it copies.
- **Bounded.** `--since 2d` (sessions whose files changed in the last two days) and `--most 200` (sessions; the newest
  kept). A subagent transcript can be 20 MB; with no copy, the record grows by a few events per subagent, not by its
  conversation.
- Reading a transcript on demand from the session page, without folding it into the record, is not in this prototype:
  it would need an endpoint a panel calls (the Bible's 4.2 stop). Later, by its own Bible proposal if wanted.

**Costs are not charged twice.** Claude Code's `total_cost_usd` for a session already includes what its subagents
spent, and observed sessions are not runs of any block, so their `cost_usd` is information (a breakdown), never added
to the day's budget or the costs page's AI spend.

**Defined and observed stay apart** (invariant 11): `observed_as` and `how: observed` on every item the watcher makes.

## 4. The example: `examples/claude-code-watch/`

```
examples/claude-code-watch/
  README.md            what it shows; running it on the fixture, and on one of your own project folders (read-only)
  ergostat.yaml        the watcher, a stock and a flow, a dashboard
  sim/projects/demo/   a synthetic Claude Code project folder: one session that spawns three subagents, one of which
                       spawns one more (depth 2), all generic words
  sim/play.py          copies the fixture into sim/state/projects/demo line by line over 2 minutes, so it appears live
```

```yaml
name: claude-code-watch
agents:
  watcher: {kind: program, description: "reads one Claude Code project folder, read-only"}
  sim: {kind: program, description: plays the fixture as if sessions were running}
stocks:
  subagents-running: {unit: sessions, sensor: {materialization: session, state: running, where: {observed_as: subagent}, every: 30s}}
flows:
  subagents-finished: {from: subagents-running, sensor: {materialization: session, entering: ran, where: {observed_as: subagent}}}
blocks:
  play: {type: program, agent: sim, run: python3 sim/play.py, every: 5s}
  watch:
    type: program
    agent: watcher
    daemon: {run: python3 -m ergostat.claude_watch --root sim/state/projects/demo --since 2d}
    description: Claude Code sessions and their subagents, as session items
dashboards:
  subagents:
    title: Claude Code's subagents
    nav: Subagents
    panels:
      - name: Running now, and spent
        query: {model: "all | materialization session | items | where observed_as = subagent | count, sum cost_usd by state | as table"}
        size: full
      - name: Subagents, newest first
        query: {model: "all | materialization session | items | where observed_as = subagent | show id, parent, depth, agent_type, description, state, seconds, cost_usd | sort -started | as table"}
        on: {click: link}
        size: full
      - name: Spent under each session
        query: {model: "all | materialization session | items | where observed_as = subagent | sum cost_usd by parent | as bars"}
        size: m
```

Checked at this commit: every query above parses (`modelquery.parse`), and the model passes `ergostat check` (1 stock,
1 flow, 2 sensors, 1 block, 1 collector: the `watch` daemon is read as a collector; only craft notes). The first draft's "when each ran" (`stays | as spans`)
is dropped: `stays` has no span profile, and `spans` follows one item. Story 4's states as spans on one subagent's page
already show it.

The README's second recipe points `--root` at one of `~/.claude/projects/<a project's folder>`. It has no goal: it is
a measurement of a part of the world nothing here acts on (sensors only), and says so.

## 5. Tests

`tests/test_claude_watch.py` (new), on a synthetic fixture, no AI: a session and three subagents, one nested (depth 2,
its `parent` the subagent; depth 1's `parent` the session, from the folder); a finished one priced and `ran`, an
unfinished one `running`; read again records nothing new; a grown file adds its lines only; a session ergostat started
is not recorded twice and its subagent's `parent` is that item; no transcript is copied without `--transcripts`; a root
that is the whole projects folder is refused; `--most` keeps the newest.

## 6. Reviews answered

| Finding | Answer |
|---|---|
| A12: the owner's sessions copied whole; the record grows without bound; a separate idea | No copies by default; one named folder; `--since`, `--most`; split into this proposal; parents at depth 1 inferred from the folder and the missing `async` said (2, 3) |
| A13: `role: subagent`; `agent_type` with no rung | `observed_as`, `role` empty, `agent_kind: ai` shown as *ai, observed* (3) |
| B6: scope | Built last, after the residents' sessions, and cut first |
| B9: `stays \| as spans`; grouping by a set; `sort -first` | Dropped; `parent_id` a plain field; `sort -started` (4) |
