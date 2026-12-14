# The pull-request example: a `pr` template, a gh collector and push, reply and rerun valves

Status: **proposal for the owner (2026-12-06); not built.** From the at-work PR pilot (index: [at-work.md](at-work.md)).
Invariants 1 and 12 hold. This is an example a person copies, like `examples/resident-review`. Ergostat ships no unit
of work: `pr` is the example's materialization, not a built-in kind.

## The job

A side task becomes a pull request, and then the misery begins. CI reports minutes later, a reviewer days later, and
the session that wrote the code has ended, so the owner becomes the sensor. The pilot showed a loop that fixes it:

- a setpoint written before the first prompt (`done.md` with an `ACCEPT_CMD`, the named checks, threads = 0, a scope
  list, caps);
- an inner loop (a Stop hook);
- an outer loop that resumes the *same* session on any change.

Ergostat's resident did this too, but every part had to be written for the pilot, in about 150 lines.

## The gap

- There is no example to copy. The pilot wrote `collector.py`, `rerun_rule.py` and the actions by hand (the pilot's
  `bench/`).
- States the watcher had to infer had no names.
- `ergostat why` told the owner to fake `pr.pushed` while the PR waited on a reviewer, because the model had no block
  for the outside party.
- Fields such as `check: Run Tests` and a FAILED log line never cleared after the merge, because a materialization merges
  `data` and has no idiom to clear a field.
- A gated action's ITEM column was empty in `ergostat actions`, because the action was not tied to `pr/N`.
- The collector wrote CI log tails and thread text into the record, which a work install must not do.

## Design: `examples/pr-cascade`

- **The `pr` materialization**, with these states: `asked`, `turn-ended-unpushed`, `ci-running`, `ci-red`,
  `ci-red-flaky`, `ci-red-not-mine`, `review-wait`, `thread-open`, `question-open`, `approved`, `merged`, `stalled`.
  A `thread` materialization is related `in` its pr. Fields that end with a state are cleared on the transition, which
  needs a small idiom (`clear: [check, log]` on a handler). That idiom is ordinary reviewed code, and the example is
  its first use.
- **`gh` collector** (a program block with `daemon:`): it polls `gh pr view --json` and the review threads for the
  repos listed. It records one event per change: check name and conclusion, thread id, author, state, and a SHA-256 of
  the text. **It never records the text itself.** The resident fetches text through a `view-thread` / `check-log`
  valve when it acts. It uses a token scoped to one repo, with no webhook and no tunnel.
- **Valves**, each tied to its item (`item: pr/{n}`, fixing the empty ITEM column):
  - `push`: auto, the session's own branch only, never `--force`.
  - `reply-thread`: approve, held for the owner. Reviewer-facing text is never covered by `accept: all`.
  - `rerun-check`: a rule, for checks on a flaky list, once per head. A flake is never "fixed" by editing tests.
  - `view-pr`, `check-log`, `view-thread`: auto, read-only.
- **The resident**: `sessions: {by: item}`, woken on `pr.asked`, `pr.checks_failed`, `thread.opened`,
  `pr.changes_requested`. It uses `stop-check: sh accept.sh` ([resident-stop-check.md](resident-stop-check.md)) and a
  budget, and a breaker moves the item to `stalled` after 3 red rounds with no improvement.
- **The outside party**: a `person` block `reviewer` outside the boundary that "acts" on `review-wait`. `why` then says
  "waiting on the reviewer (2 d)", never "record pr.pushed".
- **Goals**: `nothing-stalled`; `per: item` age in `review-wait`, which shows how long and never shows failing; threads
  open = 0 per pr.
- **`done.md` as the setpoint**: the README's first step, with a line for "the new check runs in CI" (registered and
  collected), which both pilot loops missed.
- **The simulator**: the pilot's world (a local bare repo, a `gh` shim, CI with real durations and a flake, the replayed
  reviewer), cut down to a fixture for the example's unit test, run AI-off with a scripted session.

## Alternatives

- **No example: point people at a hook and a watcher** (about 90 lines, no daemon). This is the right answer for one
  or two PRs, and the README should say so first. The example is for several PRs in flight over days.
- **A generic `github` connector in ergostat.** That is a built-in integration, against invariant 12's spirit. An example
  keeps it the owner's choice.

## What it would make worse

- It is another example to keep green as the resident and valve code changes. Its fixture test must be quick (under
  10 s) and AI-off.
- It tempts people to run it on a team repo. The README says it is a private instrument, scoped to one repo's token,
  that never merges.
- It depends on two other proposals (stop-check, and the field-clearing idiom). Without stop-check, the example's
  first turn can die unpushed, exactly as in the pilot.
