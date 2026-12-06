# The work simulator

A bench of human-paced, multi-round work for ergostat: a FedRAMP package under review, a pull request across days of
CI and review, and a real document review replayed on a calendar. Three worlds on **one engine**: one clock, one
recording format (ergostat's replay recording, references and hashes only), one canary scan, one scorer that also
writes its numbers as `score.*` events, and one `truth.json` per run in `examples/modelling3-farm`'s shape so the
modelling e2e scoreboard can score modelling on these worlds later. Standard library only; no AI anywhere (milestones
M0 and M1 of the plan; the AI arms are M2 and later). Everything is public material or fictional; no employer is named.

```sh
sh fetch.sh DATA                                   # the public sources (once; not committed)
python3 -I bench.py run package RUN --arm rules --seed 1                       # the committed fixture, no DATA
python3 -I bench.py run package RUN --arm rules --seed 3 --tier honest         # milestone M1's honest tier
python3 -I bench.py run package RUN --arm rules --tier template --data DATA    # the real Appendix A, filled in place
python3 -I bench.py sweep package OUT --arms none,naive,rules,oracle --seeds 1-10 --tier honest
python3 -I bench.py exit-m1 OUT --seeds 1-10       # M1's exit test (stops the line if it fails)
python3 -I bench.py run pr RUN --arm cascade --data DATA/cac-content [--flake-scale 13]
python3 -I bench.py run calendar RUN --arm programs --data DATA --port 18467 [--behind]
python3 -I bench.py board OUT
```

`tests/test_work_sim.py` runs the package world on the fixture (about a second).

## A run

Every run folder holds:

| file | what |
|---|---|
| `recording.jsonl` | what ergostat would see, in its replay format (`ergostat run --replay RUN/recording.jsonl`), ending with the score as `score.*` events (labels: module, arm, tier, seed) |
| `truth.json` | the world as it really is, in the farm's shape: projections, stocks, flows (with the event families that count them), loops, decoys, and the disturbances modelling must name as residuals |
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
not anyone's skill). The repository's own tests are **never run**: "Run Tests" is a static stand-in and says so.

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

## Still fake or open

- Detection probabilities are invented; the phrasings were written in one session (not the arm's) and are still one
  author's. The person's minutes (calendar) are guesses. The PR's hidden acceptance is static predicates.
- `truth.json` is written for every run; adding these worlds to the e2e scoreboard needs an adapter in
  `research/projection-inference/bench/e2e/truth.py` (its farm adapter maps the same keys by hand).
- Owner decisions the plan lists: may this bench be a page-design copy target beside aws-sim; does it join or replace a
  modelling bench; may the container run a downloaded repository's tests.

## Data and licences

`fetch.sh` writes every source into its own folder under DATA; nothing fetched is committed. The FedRAMP templates'
repository states no licence, so the committed fixture (`worksim/package/fixture/template-structure.json`) holds only
their structure: control titles, parameter and part labels, the FedRAMP Assignment values and the POA&M and inventory
column headers, never their prose. The company (Ferrowind Systems, Inc.), its system and every person are fictional.
