# Claude Code as a control system

What control system a Claude Code session follows, read from its transcript, and how ergostat keeps it on track
without rewriting Claude Code (the owner, 2026-12-05: "the Claude Code session likely has leases for several
projection items ... figure out if the session is going through some sort of multi-phase process ... a pattern to
follow for re-engagement if it gives up ... limit tool calls ... have the event emissions and projection item state
machines trigger other side effects"). Built as a prototype ahead of the owner's approval; the owner decides.

The example is `examples/claude-code-loop` (its README says how to run it, and how to point it at your own sessions).
The code: `ergostat/claude_objects.py` (the labelling), `claude_watch.py --objects` (the sensor),
`claude_hook.py` (the hooks), `claude_mine.py` (the miner).

## 1. The objects a session holds

A session is not "a message pending, a message completed". It holds objects for a while, as a lease, and moves each
through a lifecycle. Each tool call and its result is evidence about one of them:

| Object | Item | Its moves (events) | What says it |
|---|---|---|---|
| a file | `file/cc-<sid8>/<path>` | read → edited (removed, moved) → failing / verified → committed → pushed; abandoned; restored | `Read`; `Edit`/`Write` with no error; a Bash command that says so plainly (§1.1); a test or check (a type check, a build, a lint) that ran after its last edit, failed or passed; `git commit` / `git push` that exited 0; the session ending with it edited and never verified. An edit after a verify moves it back to edited. A doc (`.md`, `.txt`...) needs no check. |
| a test command | `test/cc-<sid8>/<sig>` | passed ⇄ failed; abandoned | each run of a test runner (`pytest`, `npm test`, `go test`...), its exit and the counts it printed; a pass of the same runner supersedes its narrower earlier failure |
| a commit | `commit/<sha>` | made → pushed | `[branch sha] subject` printed by `git commit` |
| a todo | `todo/cc-<sid8>/<n>` | open → started → done; abandoned | `TaskCreate`/`TaskUpdate` (or `TodoWrite`) |
| a background command | `background/cc-<sid8>/<id>` | running → ended | `run_in_background`; Claude Code's task notification |
| a pull request | `pr/<n>` | opened | `gh pr create` that printed its address |
| the session's process | `process/cc-<sid8>` | its phase (below) | every call |

### 1.1 Files through Bash

Claude Code reads and changes most files through Bash, not Read and Edit. `ergostat/claude_bash.py` reads each
command line with a small shell tokenizer (quotes, pipes, `&&`, `||`, `;`, subshells, `$(...)`, redirections,
heredocs) and says which files it plainly reads (`cat`, `head`, `tail`, `less`, `wc`, `grep`/`rg` file arguments,
`sed -n`, `< f`), edits (`sed -i`, `perl -i`, `> f`, `>> f`, `tee f`, a heredoc into a file, `cp` and `mv` and `git mv`
destinations, `git checkout <commit> -- f`, an inline Python program's `open('f', 'w')` or `Path('f').write_text`),
removes (`rm`, `git rm`), moves (the `mv` source) and restores (`git checkout -- f`, `git restore f`). Relative paths
resolve against the cwd the transcript records for the call and any literal `cd` before them. **Never a guess:** a
path from a variable, a glob, a lost cwd (`cd $X`), a non-literal Python `open`, or a name with no suffix where a
directory may be meant (`grep -r`, `rg`, `rm -r`, `cp`, `mv`, `git restore`) is reported unknown and makes no object.
Each event keeps its tool call's id. In a line that runs a check, what comes before the check counts even when the
line failed (the check ran, so they did); otherwise a failed line changed nothing. A Bash file outside both the
session's folder and the folder the command ran in (a scratch file in /tmp), or a `.log`, is an object that owes no
check. A Bash call that changes a file of the session's work is an `edit` call.

Subagents are the watcher's own `session` items (each with its `parent`). **Declared or inferred (invariant 11):**
every state and move above is declared, in `claude_objects.py` (the rules) and the example's materializations (the
states); none is inferred by modelling. Modelling2/3 could draft the materializations from the labelled events (they are
ordinary `file.*`, `test.*` events); that is not done yet.

## 2. The process: mined from the owner's sessions

Each call has a kind (explore, plan, edit, verify, commit, delegate, ask, run), and the phase is the kind read in
context: **orient** (reading, searching), **plan** (todos), **edit**, **verify** (a test or check), **fix** (editing
or reading while a check it ran fails), **commit**, **delegate** (a subagent), **spinning** (the same check failing 4
runs in a row, or 25 calls with work held open and no progress), and when the turn ends **done** (nothing open),
**asking** (it ended on a question), or **gave-up** (it stopped holding files edited and not verified, or a check
failing).

`python -m ergostat.claude_mine --root ~/.claude/projects --all --days 30 --most 3000` read the owner's last 30 days
(re-mined 2026-12-06), read-only, keeping only tool kinds, phases, counts and times (no text, path or prompt): 3,000
transcripts, 4,136 episodes of top-level sessions (an episode is from one prompt of the owner's to the next) and 1,056
subagent runs. 450 session episodes and 670 subagent runs changed a file.

**What changed since the first mine (2026-12-05), and why.** Two things moved the numbers, and the same 3,000
transcripts were mined twice to tell them apart: once with the labelling before Bash calls made file objects (the
code at f0d7f27a9's parent) and once with today's (§1.1).

- *The window moved.* With the old labelling, today's window has 1,056 subagent runs (the first mine had 718) and 597
  of them changed a file (505); the session episodes that changed a file are 264 (244). The rest compares the two labellings
  on the same window.
- *Bash edits count as edits now.* Files changed by `sed -i`, redirections, heredocs, `cp`/`mv` and inline Python
  are edits, so more episodes are coding episodes: sessions 264 → 450, subagent runs 597 → 670, and the edits per
  run went up (subagent median 5 → 8, p90 31 → 39). The new coding episodes are mostly short and unchecked, or edits
  made while an earlier check still fails: sessions with edits never verified 117 → 150, with a check still failing
  45 → 139; subagent runs with edits never verified 87 → 133. A run that was "verified, not committed" with one
  `Edit` now often shows the Bash edits around it too (its median edits 1 → 4, checks 0 → 2).
- *The good runs barely moved.* Verified and committed subagent runs: 323 → 325, median 135 calls, about 25 minutes,
  14 checks, a fix loop in 63%. The shape of a good run is the same.

**Subagents (autonomous runs: one brief, one run)**, by how they ended:

| ended | runs | calls (median, p75) | minutes (median) | edits | checks run | with a fix loop | ended in |
|---|---|---|---|---|---|---|---|
| verified and committed | 325 (49%) | 135, 207 | 26 | 12 | 14 | 63% | done 86% |
| verified, not committed | 153 (23%) | 60, 123 | 10 | 4 | 2 | 30% | done or orient |
| edits never verified | 133 (20%) | 45, 74 | 13 | 6 | **0** | 2% | edit 59%, gave-up 36% |
| a check still failing | 54 (8%) | 133, 209 | 54 | 11 | 18 | 98% | gave-up 85% |

"Ended in edit" or "orient" is a run whose transcript has no turn end to read: of the subagent transcripts in the
window, about 180 end on a tool call that hands the report back to the script that started them, and about 170 stop
in the middle of a call; only an `end_turn` makes the phase done, asking or gave-up. The first mine's "gave-up 86%"
for unverified runs was a window with fewer such runs, not a change in how they behave.

**Top-level sessions (interactive)**: 79 episodes ended committed (median 13 calls, 5.7 minutes), 82 verified not
committed (5 calls), **150 with edits never verified** (median 5 calls, 2 edits, 0 checks: 129 of them ended
gave-up), and 139 with a check still failing (12 calls, 99% with a fix loop, 131 ended gave-up). The check that
fails is often one an earlier episode ran: a session's objects are held across the owner's prompts, and over half of
these episodes ran no check themselves (median 0, p75 1). The owner prompted again within 10 minutes after about four
in five episodes whatever their end (74% to 88%), so "prompted again soon" does not tell a good end from a bad one
here.

**What good looks like.** Not a handful of messages: a good autonomous run is about 135 calls in 26 minutes, and
its shape is

```
orient → edit → verify ⇄ fix → commit → done
```

The most common transitions in subagent runs: verify→orient 2,826, orient→edit 1,961, orient→verify 1,949,
edit→verify 1,770, verify→fix 1,022, fix→verify 947, verify→commit 561, commit→done 254. Reading (explore) is a large
share of the calls (median 26, p90 71); a long orient is normal and is **not** spinning. The fix loop (verify⇄fix) is
in two thirds of the good runs: it converges.

**What going wrong looks like**, two different failures:

- **Stopping early**: edits, no check at all, then the turn ends (`orient → edit → gave-up`, still the most common
  shape of a session episode, 103 of 450; the next is `orient → fix → gave-up`, 41, editing under a failing check
  and stopping). Short: a median of 5 calls in sessions, 45 in subagents. The cure is one concrete instruction: run
  the check that covers what you edited.
- **The loop that does not converge**: a check run 18 times (median), 133 calls, nearly an hour, ending with it
  still failing. The cure is a bound: stop the edit-and-test loop and say what fails and why.

## 3. The control loop it follows

```
 goal: nothing left unverified ─▶(−)─▶ stop hook ─▶ claude code ─▶ edits, commands ─▶ files edited ─▶ (stock)
                                  ▲    (outer)      (inner: the                          │
                                  │                  model's turn)                       │
                                  └──────── test and check results, tool outcomes ◀──────┘
```

- **Sensors**: the tool results (a test's exit and counts, an error), read from the transcript (the watcher) or by
  the hooks.
- **Controller**: the model's turn (the inner loop, a servo); the Stop hook and the PreToolUse hook (the outer loop,
  ergostat's).
- **Valves**: its edits and commands.
- **Stocks**: files edited and not verified, failing tests, open todos, uncommitted changes (`process` items carry
  each; the model's stocks `files-unverified`, `files-verified`, `tests-failing`, `sessions-off-track` count them over
  all sessions).

It is the inner loop of a cascade under the owner's goal: the owner's goal sets what the session is asked; the
session's own loop drives its stocks to zero; ergostat's hooks close the loop the session leaves open.

## 4. Keeping it on track, without rewriting Claude Code

Claude Code's hooks (https://code.claude.com/docs/en/hooks) are the sensors and valves; `python -m
ergostat.claude_hook` is the command each runs. Checked against the docs (2026-12-05):

- **PreToolUse** gets `tool_name`, `tool_input`, `tool_use_id`, `transcript_path`; it may answer
  `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason":
  ...}}`, and the model is told the reason as the call's result. Ergostat's refuses a call past `calls-per-turn` or
  past a phase's calls in a row (`orient-calls`, `fix-calls`), the model's parameters, with what to do instead.
- **Stop** gets `stop_hook_active` and `last_assistant_message`; `{"decision": "block", "reason": ...}` makes the
  session go on with the reason. Ergostat's sends it back when it would stop holding files edited and not verified,
  a check failing, or todos open, with the concrete reason ("2 files edited and not verified since (src/a.py,
  src/b.py): run the tests or checks that cover them"), at most `reengage-most` times in an episode. Claude Code caps
  stop-hook continuations at 8 in a row on its own. A session that ends on a question is never sent back.
- **PostToolUse** and **SessionEnd** only report.

The hooks write events to a file in the project's `.claude/`; the model's `relay` daemon records them. Nothing goes
over the network, and a hook that fails says nothing, so it is never in the session's way by accident. The hooks are
installed into **one** project's `.claude/settings.json` by `examples/claude-code-loop/sim/install_hooks.py`, never
into `~/.claude`.

## 5. Side effects from the objects' moves

The `process` materialization publishes its moves (`emit:`): `process.state-changed`, `process.verified-stop` (done, with
files changed, none unverified, no test failing), `process.fixed` (ended committed after a fix loop). Ordinary blocks
start on them (`on:`), no AI:

- `suite` (a program): on a verified stop, runs the project's suite: `suite/<session>` passed or failed;
- `merge-gate` (a rule): on `commit.made`, queues the commit: `gate/<sha>`;
- `kb` (a program): on a fix, writes a knowledge-base record from the session's objects (the test it ran, the files it
  fixed, its phases): `kb/<session>`.

## What modelling2 infers from the same events (a spike, 2026-12-05)

The example run with none of its object materializations declared and `uses: {modelling: {use: modelling2, with:
{accept: all}}}`, for about ten minutes: modelling2 wrote three materializations, all from the labelled events alone:

- `item`, keyed by the event's item, states **verified → committed → pushed** from `file.verified`, `file.committed`,
  `file.pushed`: the tail of the declared file lifecycle, found without being told;
- `session-2` and `session-3`, keyed by `data.session` and stateless: every object event of one session (its file
  reads and edits, its test runs, its commits; and the hooks' `process.*` events) gathered under the session that
  holds them. That is the lease seen from the other side: the objects grouped by their holder.

It did not find the first half of the file lifecycle (read, edited, failing) as states, nor the process's phases (the
phase is a field of `process.moved`, not an event type). So the declared materializations stay declared (invariant 11),
and the inferred `item` agrees with them where it reaches. One thing to fix in modelling2 found on the way: a model
whose `materializations:` is an empty map (`materializations: {}`) gets a second `materializations:` key from the writer, and every
change it drafts is refused as not compiling.

## Not yet

- Limits read live from goals: the limits are the model's parameters, written into the hooks at install time;
  changing them means installing again.
- Materialization inference: the states are declared; modelling2 infers part of them (above). Labelling the phase as an
  event type of its own (`process.entered-fix`, ...) would let it infer the process's states too.
- Re-engaging a session that has ended (not just stopped): a new `claude --resume` with the reason, as a block, would
  be a valve on the world and was not built.
