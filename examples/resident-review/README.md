# Fan-out, fan-in and review: Claude Code's subagent patterns as a control system

What a Claude Code session does with subagents and workflows (hand a task out to several agents, wait for them all,
have another agent check the result, fix what it found) written explicitly in ergostat: as **item states**, **resident
sessions** and a **rule**, every part measured and bounded
([docs/proposals/re-entrant-residents.md](../../docs/proposals/re-entrant-residents.md), section 16). Built on
2026-12-04 as a prototype ahead of the owner's approval, at the owner's instruction; the owner decides.

| Claude Code | Here |
|---|---|
| a session spawns subagents for parts of a task | the **lead** (a session per change) opens **parts** with its `open-part` valve |
| each subagent is a conversation of its own | the **pool**: a session per part, at most two at once (`most: 2`); the third part waits for a seat |
| the parent waits for them all | the **gather rule** (a program block, rung *rule*): a change whose every part is done moves to `gathered` |
| a verify step by another agent | the **reviewer**: another agent, a session per change, never the lead's |
| propose, review, revise | the change's states: `gathered` → `in-review` → `revise` → `in-review` → `approved` → `closed` |
| the parent remembers what it did | the lead's **same** session is taken up again at each step (*took change/1 (back to it)*), and the reviewer's own session sees its first findings when the revision comes back |

The **tracker** (`sim/tracker.py`, the plant) refuses every move the process does not allow: no proposal before the
parts are gathered, no review of a change not in review, no close before approval. So each state is measured, not
just said.

## The model

- **Projections.** `change` (asked, split, gathered, in-review, revise, approved, closed) and `part` (open, done), a
  part's `change` a relation (its inverse `parts`: the lead is given a change with its parts, `with: [parts]`).
- **Stocks and flows.** `changes-open` (the change everywhere but with the reviewer) fills from `changes-asked` (a
  disturbance: the owner's asks) and from `reviews` (the reviewer's valves, back to the lead), drains through
  `proposals` (the lead's, into `in-review`) and `changes-closed` (the lead's). `parts-open` fills from `parts-opened`
  (the lead's fan-out) and drains through `parts-written` (the pool's).
- **Goals.** `changes-delivered` (no change left open), `reviews-done` (no draft waiting for review),
  `parts-written-soon` (no part unwritten).
- **Bounds.** `budget: {daily: 2, max-cost: 0.6}`; the lead sonnet, the pool haiku, the reviewer sonnet; at most 2 + 2
  + 2 Claude processes, usually one.
- `ergostat check`: ok; it says `feed` and `gather` have "no visible effect" as valves. Right for `feed` (the world);
  `gather` moves a change between two states of one stock, which no flow counts.

## Running it

```sh
cp -R /path/to/ergostat/examples/resident-review /tmp/review && cd /tmp/review
victoria-metrics -storageDataPath=/tmp/review-vm -httpListenAddr=127.0.0.1:18463 &
export ERGOSTAT_HOME=/tmp/review-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18463
```

**Without AI** (the scripted stand-in plays Claude Code; nothing is spent):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/review-claude uv run --project /path/to/ergostat ergostat run --foreground --port 18797
```

**Live** (real Claude Code; about $0.30 for one change):

```sh
uv run --project /path/to/ergostat ergostat run --foreground --port 18797
```

Open http://127.0.0.1:18797 and look at **Review** in the nav bar: the goals; *Changes* (its state, its parts done,
how many revisions, the verdict); *Parts* (each part, its change, what was written); *Who worked on what, when* (a lane
per session: the lead's one lane, a pool lane per part, the reviewer's); *Each turn*. Then **change/1**: its history
is the whole process, each step said by the block that took it (*by lead*, *by gather*, *by reviewer*), and its head
counts the sessions that worked it. `sim/state/` keeps the feed's place and the tracker's world: delete it to play
again. Stop with Ctrl-C.

## What you will see: the stand-in run (2026-12-04)

| t | What happened |
|---|---|
| 0 s | change/1 asked; the lead's session for it takes it and opens part/1, part/2, part/3 (change/1 `split`); it lets go of the change |
| 0.5 s | the pool's sessions take part/1 and part/2 (two at once) and write them; part/3 **waits for a seat** |
| 6 s | the next round: part/3's own session writes it |
| 7 s | the **gather rule**: 3 of 3 done, change/1 `gathered`; the lead's session takes it **back** and proposes |
| 8 s | the reviewer's session sends it back: two findings (the retry header, bursts) |
| 13 s | the lead's same session revises and proposes again; the reviewer's same session (it sees its first findings) approves |
| 18 s | the lead closes it; the pool's sessions, idle 30 s, end |

## Tests

`tests/test_resident_review.py`: `check` and every panel's query; the whole process with the stand-in, compressed:
the order of the steps and who took each, the tracker refusing an early proposal, three parts each with its own pool
session, at most two at once, the gather after the last part, the lead's one session and the reviewer's one session
across both reviews. No real model.
