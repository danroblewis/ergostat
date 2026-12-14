# One agent, two blocks: a resident agent filling several roles

One **resident AI agent** (`fixer-ai`) fills two blocks of a small bug tracker in **one** long-lived Claude Code
session (owner, 2026-12-05: "treat resident agents like daemons ... they fill multiple roles"; SPEC §9.3, *A resident
agent*; docs/RESIDENTS.md section 5). Built on 2026-12-05 as a prototype at the owner's instruction; the owner decides.

- **triage**, a controller: decides which bug reports are real bugs, and how bad (`triage`), or declines them (`decline`).
- **fixer**, an actuator: fixes the bugs triage let through (`fix`).

Each block keeps its own items, goals, valves, runs and cost. The agent only decides what the session knows: what it
learned triaging a report, it still knows when it fixes it; it recognises issue/4 as a duplicate of the issue/1 it fixed.

## The model, in plain words

- **Issues** (materialization `issue`): new, triaged, then fixed or declined.
- **Stocks**: `untriaged` (new reports) and `unfixed` (triaged bugs). `reports` fills `untriaged` (a disturbance:
  users report bugs, nothing of ours controls it); `triaging` moves a report to `unfixed`, `declines` drains it;
  `fixes` drains `unfixed`.
- **Goals**: `reports-triaged` (none left untriaged), `bugs-fixed` (at most one known bug unfixed).
- **The agent** `fixer-ai` says `resident:` with the session's bounds (`handoff`, `gap: 5s`, `turns-an-hour`). Both
  blocks name it with `agent: fixer-ai`, so ergostat runs one session for both, one daemon `resident.fixer-ai`.
- `feed` (a program, every 3 s) plays `sim/scenario.json`: issue/1 and issue/2 at once, issue/3 at 3 s, issue/4 (a
  duplicate of issue/1) at 20 s. `sim/tracker.py` is the valves' plant.

## Running it

You need ergostat checked out (here `/path/to/ergostat`), `uv` and VictoriaMetrics. Everything below uses its own
folders and port, never your own `~/.ergostat` or VictoriaMetrics.

```sh
cp -R /path/to/ergostat/examples/resident-agent /tmp/pair && cd /tmp/pair
victoria-metrics -storageDataPath=/tmp/pair-vm -httpListenAddr=127.0.0.1:18441 &
export ERGOSTAT_HOME=/tmp/pair-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18441
```

**Without AI** (a scripted stand-in plays Claude Code; nothing is spent):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/pair-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18797
```

**Live**: the same last line without the first three settings, with `claude` signed in (haiku; a few cents).

Open http://127.0.0.1:18797 and wait about 30 seconds. Then look at:

- **Pair** (in the nav bar): *The agent's blocks*, triage and fixer, each *filled by one session of fixer-ai, filling
  triage and fixer*, with the **same** session link. *Each turn, by block*: a row per block per turn; the same time on
  two rows is **one** turn that served both blocks (with the stand-in, the second turn: fixer's issue/1 and triage's
  issue/3 together). *Issues*: issue/1 and issue/3 fixed, issue/2 and issue/4 declined.
- **Agents → triage** and **Agents → fixer**: *shared as* names the agent and both blocks; *Its conversation* is the
  same conversation on both pages. Each turn reads `# Block triage: controller; its valves: mcp__actions__triage, ...`
  then `# Block fixer: actuator, not woken this turn; ...`: the session sees both roles' work every turn.
- **Query**: `all | materialization ergostat.action | items | show action, block, state | as table`: each act said by the
  block whose valve it used (triage's by triage, fix by fixer), never by the other.
- **To say something**: type in the box under *Its conversation* on either agent page; the one session answers, as
  that block.

Stop it with Ctrl-C. Start it again and the next turn takes up the **same** conversation (`--resume`). Past
`handoff:` tokens the session writes what it knows and a fresh one takes over, for both blocks.

## Tests

`tests/test_resident_agent.py`: the model compiles to one daemon; mistakes are said; one session serves both blocks
with each act and run its block's own; handoff; this example's `check` and dashboard queries. None runs a real model.
