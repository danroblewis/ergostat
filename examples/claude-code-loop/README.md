# Claude Code's sessions as control loops

Each Claude Code session holds objects (the files it reads and edits, the tests it runs, its commits and todos) and
moves them through their lifecycles: a file is read, edited, verified by a test after its last edit, committed. The
session follows a process: orient, edit, verify, fix, commit, done; or it stops with work open (gave up), or spins.
This example shows them as items and stocks, keeps sessions on track with Claude Code's own hooks, and starts
ordinary blocks on the objects' moves. Why and what the owner's sessions showed: [docs/CLAUDE-CODE-LOOP.md](../../docs/CLAUDE-CODE-LOOP.md).
Built on 2026-12-05 as a prototype ahead of the owner's approval; the owner decides.

Everything it plays is made up (generic words); nothing is copied from a real session. No AI runs.

## Run it

```sh
cp -R /path/to/ergostat/examples/claude-code-loop /tmp/ccl && cd /tmp/ccl
victoria-metrics -storageDataPath=/tmp/ccl-vm -httpListenAddr=127.0.0.1:18563 &
export ERGOSTAT_HOME=/tmp/ccl-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18563
uv run --project /path/to/ergostat ergostat run --foreground --port 18893
```

Open http://127.0.0.1:18893 and click **Loop** in the nav bar. Over about three minutes:

- **play** writes four made-up sessions into `sim/state/projects/demo`, which **watch** reads (`claude_watch
  --objects`): a good one (orient, plan, edit, verify, commit, done: a dozen calls), a fix loop that converges (the
  parser test fails twice, then passes, committed), one that gives up (two files edited, never tested, "I've made it
  faster"), and one that spins (the same test failing five times in a row).
- **hooked** is a scripted stand-in for Claude Code in `sim/state/project`, whose `.claude/settings.json` has
  ergostat's hooks (written by `sim/install_hooks.py` from this model's parameters). It runs the hooks exactly as
  Claude Code does. One session edits a file and tries to stop: the Stop hook sends it back ("1 file edited and not
  verified since (src/dates.py): run the tests or checks that cover it"); it runs the test, fixes, passes, stops:
  done. The other reads and searches on and on: past `orient-calls` (12 here) the next call is refused ("Stop
  exploring: say what you found..."); it answers and stops.
- **relay** records what the hooks saw and did.

On **Loop**:

- *Sessions*: each session's phase now, what it holds open (files unverified, tests failing, todos), its calls, its
  fix loops, how often the hooks sent it back or refused a call, and how it ended (after two quiet minutes:
  committed, verified, unverified, failing).
- *What the hooks did*: each session sent back and why, each call refused and why.
- *Files held*: every file a session changed and where it is: edited, failing, verified, committed, pushed, or
  abandoned (the session ended with it never verified). A row opens the file's item, its moves in order.
- *Tests*, *Commits*, and *What the moves started*: the merge gate queued each commit (`merge-gate`, a rule on
  `commit.made`), the suite ran when a session stopped with every file verified (`suite`, a program on
  `process.verified-stop`), and the fix loop's session got a knowledge-base record (`kb`, a program on
  `process.fixed`; the record is in `sim/state/kb/`).

**Diagrams** shows the loop: *Dynamics*, files flowing from unverified to verified to committed (or abandoned);
*Blocks*, the goal "nothing left unverified" served by the Stop hook commanding Claude Code (a cascade: the hook
outside, the model's turn inside), and the PreToolUse hook holding "sessions on track".

Delete `sim/state/` to play it again.

## Your own sessions, read-only

Point the watcher at **one** of your project folders, in place of the made-up one (in your copy's `ergostat.yaml`):

```yaml
  watch:
    daemon:
      run: python3 -m ergostat.claude_watch --root ~/.claude/projects/-Users-you-yourproject --state sim/state/watch.json --objects --since 2d --most 200
```

It only reads Claude Code's folder. It keeps paths, commit subjects, test commands and todo subjects (100
characters) in your ergostat record; no output, file content or prompt. Remove `play` and `hooked` from your copy.

What your sessions' process looks like, as numbers only (no text, path or prompt is printed):

```sh
uv run --project /path/to/ergostat python -m ergostat.claude_mine --root ~/.claude/projects/-Users-you-yourproject
```

## Hooks in one project of yours

```sh
uv run --project /path/to/ergostat python sim/install_hooks.py /path/to/your/project
```

writes `/path/to/your/project/.claude/settings.json` (your other hooks are kept) and `.claude/ergostat-loop.json`
(the limits, from this model's `parameters:`: set `orient-calls` to about 80 for real work, the mined p90 being 75).
Then point **relay** at `/path/to/your/project/.claude/ergostat-events.jsonl`. It never touches `~/.claude`. To take
the hooks out, delete the entries whose command names `ergostat.claude_hook`, and `ergostat-loop.json`.
