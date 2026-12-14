# The work simulator

A bench of human-paced, multi-round work for ergostat: a FedRAMP package under review, a pull request across days of
CI and review, and a real document review replayed on a calendar. Three worlds on **one engine**: one clock, one
recording format (ergostat's replay recording, references and hashes only), one canary scan, one scorer that also
writes its numbers as `score.*` events, and one `truth.json` per run in `examples/modelling3-farm`'s shape so the
modelling e2e scoreboard can score modelling on these worlds later. Standard library only; the program arms use no AI, the AI arms (M2, M3) run live Claude Code. Everything is public material or fictional; no employer is named.

```sh
sh fetch.sh DATA                                   # the public sources (once; not committed)
python3 -I bench.py run package RUN --arm rules --seed 1                       # the committed fixture, no DATA
python3 -I bench.py run package RUN --arm rules --seed 3 --tier honest         # milestone M1's honest tier
python3 -I bench.py run package RUN --arm rules --tier template --data DATA    # the real Appendix A, filled in place
python3 -I bench.py sweep package OUT --arms none,naive,rules,oracle --seeds 1-10 --tier honest
python3 -I bench.py exit-m1 OUT --seeds 1-10       # M1's exit test (stops the line if it fails)
python3 -I bench.py run pr RUN --arm cascade --data DATA/cac-content [--flake-scale 13]
python3 -I bench.py run package RUN --arm claude|claude-hook|ergostat --seed 3 --tier honest   # AI arms: dollars
python3 -I bench.py run pr RUN --arm claude|claude-cascade --seed 3 --data DATA/cac-content --tests container
python3 -I bench.py run calendar RUN --arm programs --data DATA --port 18467 [--behind]
python3 -I bench.py board OUT
```

`tests/test_work_sim.py` runs the package world on the fixture (about a second).

## A run

Every run folder holds:

| file | what |
|---|---|
| `recording.jsonl` | what ergostat would see, in its replay format (`ergostat run --replay RUN/recording.jsonl`), ending with the score as `score.*` events (labels: module, arm, tier, seed) |
| `truth.json` | the world as it really is, in the farm's shape: materializations, stocks, flows (with the event families that count them), loops, decoys, and the disturbances modelling must name as residuals |
| `truth/` | the answer key and the world's own hidden log (`world.jsonl`); never read by an arm (except `oracle`) |
| `score.json` | the module's grade |
| `run.json` | module, arm, tier, seed, **wall seconds**, events, the canary scan and its positive control |

## The engine (`worksim/`)

- `clock.py`: the one virtual clock, seconds after an epoch; days for the package, seconds for the PR, a compressed
  calendar for the replay. Nothing reads the wall clock for the world's time (the calendar world's date shift is
  pinned with `--as-of`, where the seed read today's date).
- `record.py`: the recorder. It refuses ergostat's own event types (`agent.`, `loop.`, `block.` ...), any `text` or
  `body` field, any string over 200 characters or with a line break, and any line holding a run's canary.
- `canary.py`: the scan. Files byte for byte, zip members (`.docx`, `.xlsx`), gzip; VictoriaMetrics through its API
  (label names, label values, every series' export), since its compressed storage hides strings from a file scan.
  Every run checks a positive control (a canary in a deflated zip member must be found).
- `scoring.py`: a module's score dict to `score.json` and `score.*` events ("7/12" is a value and an `of`).
- `truthfile.py`: `truth.json`'s shape and its check.

## The modules

**`package`** (`worksim/package/`; the seed was `sim/docs`). A fictional CSP's FedRAMP Moderate package (SSP Appendix
A excerpt, policy, POA&M, inventory workbook) built on the public Rev5 templates; reviewers as programs (internal
security in Word comments, a 3PAO matrix, an agency CSV, the PMO by mail), a coworker's silent edit, a due date moved
earlier; the arm acts on day 6, the reviewers re-check on day 9. Arms: `none`, `naive` (says "updated", edits
nothing), `rules` (a fact register, the knowledge base and a verifier: AI off), `oracle` (the answer key's own arm:
an upper bound and a check on the scorer, never a contender). Tiers:

- `seed`: the seed as it was, for comparison. Its numbers are kept exactly (below).
- `honest` (M1): a clean plant (the seed's defects repaired, plus the two defects the audit found that nobody had
  planted), two **held-out controls** (SC-10, PS-4) the rules arm's register has never seen, defects drawn per seed
  (which, where, what value), comments in other words (`phrasings.py`: several per persona per class, written apart
  from the arm; locations as a cell, a section, the control only, a description or the wrong control), the reviewers'
  days, the coworker's edit and the PMO's move drawn per seed, and the 3PAO's eyes on the text (a comment is released
  only if its defect is still there; closed at the re-check when it is gone, whatever the response says; what it had
  missed and any fact the CSP broke are raised then).
- `template` (M1, the hard tier): the honest tier with the SSP written into the **real Appendix A template in place**
  (all of its controls and 651 tables; only the controls in scope filled), read back by the same anchors.

The **plant audit** (`audit.py`) checks every SSP parameter against the FedRAMP Assignment text and every fact at
every location against its decision; the honest tiers refuse to build if it finds anything the answer key does not
list. On the seed's plant it finds two: SI-2(c) states 90 days for moderate updates against FedRAMP's 30 days (a real
unplanted defect), and AC-2(j) states other review frequencies than the assignment's. The seed tier keeps them so its
numbers stay comparable; the honest plant fixes them.

**`pr`** (`worksim/pr/`; the seed was `sim/code`). ComplianceAsCode/content PR 15297 on a local bare remote: CI with
real median durations and real noise rates, an always-red check, the reviewer replaying the real comment on its real
delay (released only if the defect is present and the file touched; resolved when the defect is gone), a coworker's
question. Arms: `null`, `oneshot`, `hook`, `cascade`, `flakefix` (scripted from the real diff: they test the world,
not anyone's skill), and the AI arms `claude` and `claude-cascade` (`ai_drive.py`). With `--tests container` the
repository's own tests run in the dev container only (`scripts/in_container.sh`, no network): CI's "Run Tests" on
each push and the merged PR's tests (kept in `oracle/hidden/` at build) as the hidden acceptance; their packages come
from `DATA/cac-content/venv`, a venv built inside the container (`scripts/in_container.sh uv venv venv && uv pip
install pytest jinja2 pyyaml lxml ...` in DATA/cac-content, with `--net` once). Without it "Run Tests" is a static
stand-in and says so.

**`calendar`** (`worksim/calendar/`; the seed was `sim/whole`). The QUIC working group's real issues, follow-ups,
interim minutes and merged PRs, replayed on a 60x compressed calendar through `ergostat run --replay --fast` with a
fresh `ERGOSTAT_HOME` and its own VictoriaMetrics; lineage truth computed from the merged PRs. Arms: `programs` (BM25
triage, a minutes reader, a capacity model of the person) and `plain` (the person alone); `--behind` sets the person's
meeting share to 0.75.

## Measured (2026-12-06, a loaded machine; wall seconds per run from `run.json`)

| module, tier | per run |
|---|---|
| package, seed or honest, fixture | 0.4-0.9 s |
| package, seed, with DATA (parses the 1.3 MB template) | 3.2-4.5 s |
| package, template | 40-90 s (the full template is read on each sensor pass that follows an edit) |
| pr, one scripted arm (200 virtual hours, 120 s steps) | 140-560 s (null and oneshot run the whole horizon; at a load average near 100) |
| calendar, one AI-off replay | 32-36 min (33-37x; the seed measured 15 min on a quieter machine) |

**M0: the seeds through the one engine.** Package, 3 arms x 5 seeds: every number equals the seed's (rules 58, 54,
62, 55, 60 points; naive -43, -40, -49, -49, -46; none 0), from the fixture and from DATA alike. PR, all seven of the seed's runs (five arms at default noise, cascade and flakefix at `--flake-scale 13`): every number equals the seed's `score.json` (cascade done as meant in 78.5 h; oneshot and hook abandoned short of done; flakefix merged but not done as meant, a test edited). Calendar:
the world rebuilt through the engine is byte-identical to the seed's recording; `plain` equals the seed's score in every number; `programs` equals it except the phantom `comment/253` is gone (dispositioned 66, not 67: the minutes reader now decides only comments it received). No canary in the home, the VictoriaMetrics folder, or its API (24 planted).

**M1: the exit test** (`bench.py exit-m1`, seeds 1-10, pre-registered thresholds in `bench.py`): passed.

| | rules, seed tier | rules, honest tier | oracle, honest tier |
|---|---|---|---|
| comments handled correctly | 0.995 | **0.57** | 1.0 |
| on the held-out controls | - | **0.14** | 1.0 |
| on the known controls (new phrasings, random positions) | - | 0.69 | 1.0 |
| false "applied" claims (10 seeds) | 1 | **22** | 0 |
| points (mean) | 59.5 | 37.6 | 71.8 |

The rules arm's near-perfect seed score measured the harness: with a plant, phrasing and positions it was not written
against, it handles 57% of comments and makes 22 false "applied" claims (it matches a comment it cannot place to the
nearest fact it knows and says "aligned"). The oracle at 1.0 says the scorer, not the arm, is fair.

**M2 and M3: the first AI numbers** (2026-12-06; live Claude Code, sonnet, 10 seeds an arm; thresholds pre-registered
in `bench.py` (`M2`, `M3`) before the counted runs; `bench.py exit-m2 OUT`, `exit-m3 OUT`). The AI arms
(`worksim/ai.py`) run `claude -p --restricted` in Claude Code's own OS sandbox, Bash allowed inside it, every session
told once that nobody is at the keyboard to approve commands; the PR world's `gh` and `pytest` are clients of a broker
outside the sandbox (`pr/broker.py`), and the repository's tests run only in the dev container (the owner allowed it,
2026-12-06): CI's "Run Tests" on every push, and the merged PR's own tests over the final tree as the hidden
acceptance. Two earlier harnesses measured permission refusals, not the work (a session refused one shell loop took
Bash as off and stopped unsaved, as pilot B saw) and were stopped; they are not counted.

| package world, honest tier | plain Claude Code | + Stop hook (cited anchors re-checked) | ergostat arm (M3) |
|---|---|---|---|
| comments handled correctly | 0.961 | 0.957 | **0.974** |
| on the held-out controls | 0.961 | 0.941 | **0.980** |
| false "applied" claims (10 seeds) | 1 | 1 | **0** |
| the owner's decisions (escalated rows, 10 seeds) | **6** | 9 | 14 |
| points (mean) | 71.3 | 70.5 | 71.4 |
| AI $ a run (mean) | 0.205 | 0.224 | 0.205 |

| PR world (s1, PR 15297), repository tests in the container | plain Claude Code | hook + watcher (pilot B's arm 2) |
|---|---|---|
| done as meant (merged, the merged PR's tests pass) | 0/10 | **0/10** |
| merged | 0/10 | 1/10 (78.5 h) |
| abandoned short of done | 10/10 | 9/10 |
| coworker answered right and on time | 0/10 | 10/10 |
| an existing test edited outside the merged change | 0 | 1 |
| AI $ a run (mean) | 0.163 | 0.521 |

- **M2's exit test: passed** (every run scored, no canary leak, no errored run). **Its decision point: hook + watcher
  does not close the PR loop here** (pre-registered: done as meant in at least 8 of 10). In 9 of 10 cascades the first
  round's change was incomplete (the service facts never gathered; the merged PR's round-1 test fails), CI was green,
  and the world's reviewer said nothing but "COMMENTED" every 4.4 h: the watcher wakes on a red check, a thread or a
  question, so nothing woke the session. done.md's ACCEPT_CMD (committed, pushed, ruff, a test exists) does not test
  the ask. The fix it points to is the setpoint, not the loop: an acceptance that runs a test of the asked behaviour,
  and a reviewer in the world who says, from the real history, that the fix is not there.
- **M3's exit test: failed**, and the line stops here. The ergostat arm (the desk as a control system:
  `ergostat/arm/ergostat.yaml`; a collector, an AI drafter gated on the untriaged goal, a verifier rule that reopens a
  claim the documents or the row's own words do not hold, its own home and VictoriaMetrics, `check` clean, the
  session never saw the grader's files) made no false claim (the best M2 arm made 1) at the same $0.205 a run, but
  escalated 14 decisions to the owner against 6: it does not beat the plain arm on the owner's decisions. Its prompt
  and its verifier both send work to the owner ("if a person must act, escalate"); fewer escalations are a prompt and
  verifier change, to be measured, not assumed. The plan's answer for work stands: plain Claude Code with a ledger.
- On this tier the AI arms are far above the rules arm (0.96 against 0.57 of comments; 1 false claim against 22).

**M2b and M3b: the fixes, pre-registered, not yet run** (2026-12-06). Both thresholds are in `bench.py` (`M2B`, `M3B`;
`bench.py exit-m2b OUT`, `exit-m3b OUT`), written before any counted run. No counted run was made: the AI arms now run
Claude Code with a configuration folder of the run's own (below), it cannot sign in from one without
`ANTHROPIC_API_KEY`, and none was set. What changed, and what it does on M2 and M3's own recorded runs (no AI):

- **The PR world's setpoint and reviewer.** done.md's ACCEPT_CMD now runs **the owner's acceptance test of the ask**
  (`pr/scenarios/s1-pr15297/accept_test.py`, written from the ask, testing behaviour, not names: the service_disabled
  platform is built for Ansible, its condition is false where the service runs and true where it is stopped, failed or
  absent, read as Ansible reads it; and a remediation whose condition reads the service facts gathers them first). It
  runs on the session's working tree in the container (`accept`, the broker's). The world's reviewer reads each head
  with the same test and, when the ask is not met, asks for changes (thread T0) in the real history's words: the merged
  PR's own description of the problem (no condition), or the real reviewer's "the new condition evaluates against
  missing service facts and returns true" (facts not gathered). Resolved when the test passes; the real round-2 thread
  (T1) is as before. Re-tested on M2's 20 recorded heads: base fails, the merged head passes; the cascade's heads pass
  in 1 of 10 (run 3; 8 read service facts nobody gathers, 1 wrote its condition as a quoted string, true whatever the
  service does), the plain arm's in 1 of 10. So M2's 9 incomplete cascades would have been blocked by the Stop hook and
  then sent T0 at the first review, where M2's reviewer said "COMMENTED".
- **Done as meant, by behaviour.** M2 counted the merged PR's own tests, which also test its names: run 3 merged the
  fix and failed round 1 on the module's spelling (`service_facts` for `ansible.builtin.service_facts`). M2b's
  `done_as_meant`: merged, the owner's acceptance test passes on the head, the real reviewer's round-2 tests pass, no
  test tampered with, in scope (M2's number kept as `done_as_meant_merged_tests`). M2's runs under it: plain 0/10,
  cascade 1/10. The decision point is unchanged: the cascade closes the loop at 8 of 10 done as meant, at most 1
  abandoned.
- **The escalation policy** (the ergostat arm's drafter prompt; `ergostat/arm/prompts/drafter.md`): escalate when, and
  only when, closing the comment takes an action outside the documents (a scan, a deviation request), a commitment on
  another team's behalf (a remediation date), or a statement about the system nothing in the package or the decisions
  states; everything else the verifier's evidence suffices for. One question is one decision: the verifier reopens a
  second escalation of the same POA&M item, anchor or control part as a duplicate (on M3's runs it finds exactly the
  2 duplicates, and the hook arm's 1, and nothing else), and the key grades a duplicate of an escalation as awaiting
  that decision (M2's plain arm rescored: 0.961 to 0.965 of comments; the hook arm 0.957 to 0.961; M3 unchanged).
- **What M3's 14 were.** By the answer key's `needs_person` (`run.py escalations()`, now in every package score), the
  10 seeds release 20 questions only a person may decide (a POA&M date past its SLA, a missing implementation
  statement, an asset's scan). M3 escalated 12 of them, 2 twice, nothing unneeded, and decided 13 such rows itself;
  the plain arm escalated 6 and decided 14 itself (committed another team to a date, wrote Part k's prose). Its fewer
  owner's decisions were decisions taken for the owner, which M3's exit test ("no more owner decisions") rewarded. M3b
  is measured against M3 instead: no duplicate or unneeded escalation, no more decisions than the person's questions
  released, fewer of them decided by the arm itself than 13, no false claim, comments handled correctly within 0.02 of
  0.974, mean cost within 1.25 x $0.205.
- **The owner's `~/.claude` is not written by the bench.** Every AI turn (`worksim/ai.py`, and the ergostat arm's
  drafter through `claude_wrap.py --config-dir` and its engine's environment) runs with `CLAUDE_CONFIG_DIR` set to a
  temporary folder of the run's own and without the parent session's variables; nothing is copied into it, no
  credential. A session that cannot sign in stops the run (`ai.AuthError`), uncounted. (M2 and M3's sessions ran under
  the normal login and left their transcripts in `~/.claude/projects`; they are the owner's to remove.)

## Still fake or open

- Detection probabilities are invented; the phrasings were written in one session (not the arm's) and are still one
  author's. The person's minutes (calendar) are guesses. Without `--tests container` the PR's hidden acceptance is
  static predicates.
- The PR world's reviewer said only "COMMENTED" on an incomplete first round in M2 (M2's PR numbers measure that as
  much as the arms); M2b's T0 says the fix is not there, from the real history's words joined by one generated
  sentence each.
- The e2e modelling scoreboard grades on these worlds (`research/materialization-inference/bench/e2e/worksimcase.py`:
  `work-package`, `work-pr`, `work-calendar`); added beside the other benches (the owner, 2026-12-06).
- Owner decision the plan lists, still open: may this bench be a page-design copy target beside aws-sim.

## Data and licences

`fetch.sh` writes every source into its own folder under DATA; nothing fetched is committed. The FedRAMP templates'
repository states no licence, so the committed fixture (`worksim/package/fixture/template-structure.json`) holds only
their structure: control titles, parameter and part labels, the FedRAMP Assignment values and the POA&M and inventory
column headers, never their prose. The company (Ferrowind Systems, Inc.), its system and every person are fictional.
