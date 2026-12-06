# A resident's stop-check: an inner loop for resident sessions

Status: **proposal for the owner (2026-12-06); not built.** From the at-work PR pilot (index: [at-work.md](at-work.md)).

## The job

A resident holding a pull request is told "done means `sh accept.sh` passes". It ends its turn with the work written
but not committed or pushed, because a Bash command it did not expect was refused. Nothing reacts: no push means no CI,
no reviewer, no event. The owner finds it hours later and nudges it.

In the pilot, 3 of 6 first turns across all arms ended this way. The plain arm with a Claude Code Stop hook recovered
every time: the hook ran `accept.sh` and blocked the stop with its failures ("FAIL uncommitted changes ... FAIL not
pushed"). The ergostat resident could not, and needed the pilot's one owner intervention.

## The gap

- A gated resident starts `--restricted` (`ergostat/actions/sandbox.py`, `flags`): no user, project or local settings,
  so the owner cannot attach a Stop hook from `.claude/settings.json`.
- The only settings it gets are ergostat's own (`sandbox.settings`, passed as `--settings`): the OS sandbox and the
  write denies. They carry no `hooks`.
- `ergostat.claude_hook stop` exists, but only for interactive sessions wired by a project's settings
  (docs/CLAUDE-CODE-LOOP.md §4).
- The prompt asking "run accept.sh before you end" is a request, not a loop. The pilot's resident did not run it.

## Design

An option on a resident (`ai` block with `resident:`):

```yaml
blocks:
  pr-fixer:
    type: ai
    resident: {sessions: {by: item}}
    stop-check:
      run: sh ../accept.sh            # exits 0 when the turn may end
      most: 4                          # blocks in one turn, then let it stop (gave-up)
      timeout: 5m
```

- `sandbox.settings(cfg)` adds a `hooks.Stop` entry running `python -m ergostat.claude_hook stop-check` with the
  block's config. That hook runs `run:` in the session's workdir, inside the same OS sandbox. On a non-zero exit it
  answers `decision: block` with the command's last lines as the reason. On 0 it lets the session stop.
- It honours `stop_hook_active`, `most:`, and stops after two identical blocks in a row (the pilot hook's rule), so
  the session cannot spin. Claude Code's own cap of 8 still applies.
- Every block is an event, `session.stop_blocked` (item, reason hash, count). A turn that ends with the check still
  failing is `session.gave_up`, with the check's last exit. The second is a sensor reading, not text.
- Turn and dollar caps (`budget:`, `turns-an-hour:`) count the extra work as usual. Invariant 6 holds: the check is
  measured and bounded like any other part.
- `check` warns when a resident has `stop-check:` and no `budget:`.

`session.gave_up` is also the sensor the pilot asked for separately: "a turn ended, item unchanged, no valve called"
(gap UC3-3). A goal can count it, and the Inbox can show it as "pr/N: the turn ended with accept.sh failing (FAIL not
pushed)".

**To verify first:** that `--settings` hooks run under `--restricted`. The flag's documentation says it ignores user,
project and local settings, and the sandbox already works through `--settings`. If hooks are dropped there, the
fallback is the wrapper itself: after `claude -p` returns, run `run:`. On failure, resume the same session at once with
the output (one more turn, counted). That is a slower inner loop, but it needs no hook.

## Alternatives

- **A default `every:` backstop on residents.** It catches a dead turn only after the interval, and it costs a turn
  each time. Keep it as the outer loop's backstop, not the inner loop.
- **Drop `--restricted` for residents.** No: it is what keeps the owner's settings and tools out of the gated session.
- **Prompt-only ("run accept.sh before ending").** This is what failed in the pilot.

## What it would make worse

- A slow or flaky `run:` adds minutes and dollars to every turn. `timeout:` and `most:` bound it, and the cost is
  visible per turn.
- The check runs model-chosen state through the owner's command. It runs in the session's sandbox with its rights
  only, never outside it.
- A second way for a turn to end ("gave up at the check") that pages must say plainly. It is a fault of the loop, not
  of the item.
