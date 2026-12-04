# The end-to-end modelling bench

The code-only benches beside this folder (`compare.py`, `dynbench.py`, `dyntraps.py`) call the inference directly:
they never run the template, the judge, the change pipeline or the timing, which is where modelling's live bugs have
been. This bench runs a case the way the owner does (the engine, `use: modelling3`, `accept: all`, the case's streams
as daemons), then scores **what got written into the model** against the case's truth: not what was found, not what
was proposed.

It lives here, beside `dynscore.py` and `dyngen.py`, because it reuses both: `dynscore.score` matches what was written
to the truth by series and behaviour (names never compared), and `dyngen.make` is the dyn cases' streams and truth.

## Running a case

```sh
cd research/projection-inference/bench/e2e
uv run python e2e.py cases                                  # the cases and their targets
uv run python e2e.py run farm --live 20 --speed 10          # 20 minutes of the farm at 10x, then scored
uv run python e2e.py run dyn-workqueue --live 20            # a dyngen case streamed live (60x by default)
uv run python e2e.py run aws --live 20                      # aws-sim's streams (speed 1), against loops.yaml
uv run python e2e.py table                                  # every scored run so far (runs/rows.jsonl)
uv run python e2e.py score runs/farm-live-20261203-230500 --detail   # score a run again, with what matched what
uv run python e2e.py score --home H --model M --case farm --speed 4  # a finished run made some other way (read only)
```

Run it on the host, not in the container: a long container run corrupts SQLite on the mounted folder. Each run has a
folder of its own (`runs/CASE-MODE-STAMP`, git ignores `runs/`): `model/` (the case's model, which the run writes
into), `home/` (its `ERGOSTAT_HOME`, never `~/.ergostat`), `vm/` (its own VictoriaMetrics, on a free port, never
127.0.0.1:8428), `engine.log`, `run.json` (case, mode, speed, seed, minutes, wall time, the engine's CPU). It needs
`victoria-metrics` on the PATH (or `E2E_VICTORIA`). AI is off: modelling3 is programs only, and aws-sim's router runs
its free stand-in (`ERGOSTAT_AI=python3 route_ticket.py`).

Scoring only reads: the record's files (segments, head, or an `events.db` opened immutable), the model's YAML, and a
copy of the model compiled to fold the record through its projections. A home under `~/.ergostat` is refused unless
`--allow-dev`.

**`--replay`** is the same run on replay mode's virtual clock (`ergostat run --replay FILE --fast`), from a recording
of the case's streams (`dynstream.py --recording`, `farm_stream.py --record`, or `--recording FILE` from
`ergostat event --recording`). Until replay mode is on main, `--replay` says so and stops; the flags it passes are
the replay branch's as it stood (a TODO in `e2e.py` marks them to check when it lands).

## Reading the table

One row a run; times are minutes of the record from the run's first world event (at `--speed 10` a record minute is
ten of the farm's).

| column | what |
|---|---|
| min | the record's span |
| proj | projections written |
| stocks R, flows R, loops R | true ones matched by what was written / true ones (`dynscore`: a stock by its series, r >= 0.9; a flow by its ends; a loop by its sensor and valve; aws: a loop by the event types that show its controller, its period and lag) |
| sign | the share of matched loops with the truth's sign |
| setp err | the largest matched loop's setpoint error |
| lag x | the matched loop's lag over the truth's (in record seconds) |
| t proj, t stock, t stocks | the first projection written, the first stock written, every target stock written |
| t loop prop, judged, wr | a target loop's first proposal, the judge's first verdict on it, its writing |
| made, acc, refused, failed, superseded, reverted | model changes made, and steps of them (`ergostat.model-change`, `ergostat.pipeline-change`) |
| unexpl end | the share of the last tenth's world events no projection written by then reads (nor a records part counts) |
| runs/sim h, cpu s/sim h | the modelling template's block runs, and the engine's CPU (all of it), per simulated hour |
| pass | every target met (below the table, each failing run's blockers, in words) |

The JSON row (`--rows`) has the rest: `dyn` (dynscore's whole summary: precision, conservation, decoys, cascades),
`loops` (each matched loop's sign, setpoint, lag, rung, when written), `timeline` (each projection, stock, flow and
loop, with a loop's verdict and why), `friction` (final states, the commonest reasons for each refusal or failure, the
structure items turned down or unexpressed and why), `coverage` (the curve over the run), `cost`, `blockers`, and
`detail` (what was matched to what, and every part written).

## The cases

| case | streams | truth | targets |
|---|---|---|---|
| `farm` | examples/modelling3-farm (`farm_stream.py`), 10x | its `truth.json` (states and laws), laid on the run's own record | both stocks and the dispatcher's loop written; its sign right, setpoint within 2, lag within x2 |
| `dyn-workqueue`, `dyn-autoscale`, `dyn-inventory`, `dyn-accounts`, `dyn-fulfil`, `dyn-farm`, `dyn-lagged` | the dyngen case (`dynstream.py`, one daemon a source), 60x | its `dynamics.json`, laid on the run's own record event by event | every stock (not dormant) and every loop written, signs right, lags within x2 |
| `aws` | examples/aws-sim's ten streams (speed 1) | `loops.yaml` (9 controllers; no stock series) | the ReplicaSet's and the HPA's loops written (phase A of the handover) |

A truth's times are in the case's own seconds; the run's `--speed` scales them to the record's.

## Adding a case

1. **Its truth**, in the common form (`truth.py`'s docstring): the true stocks as `{type, state}` of an object kind,
   the flows as the event families that count them, the loops (sensor, setpoint, what they act on, sign, lag), the
   decoys; and how to tell each event's object and state (by its type, `objects.kinds`, or event by event,
   `objects.records`). Write an adapter beside `farm`, `dyn` and `aws_loops` if it comes from a file of its own.
2. **Its model folder**: a `Case` in `cases.py` (`kind`, default speed and minutes, `setup` writing the streams as
   daemons and `modelling3` with `accept: all`; `recording` for `--replay`).
3. **Its targets**: what must be written (stocks, loops), and the tolerances.
4. A test in `tests/test_e2e_bench.py` that its truth laid on its own events is what it says.
