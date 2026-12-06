#!/usr/bin/env python3
"""The end-to-end modelling bench: run a case live (or, once replay mode lands, replayed fast), then score what got
WRITTEN into its model against the case's truth. README.md beside this file says how to run a case, read the table
and add a case.

    uv run python e2e.py cases
    uv run python e2e.py run CASE [--live MINUTES | --replay [--minutes M]] [--speed X] [--seed N] [--dir DIR]
                                  [--rows FILE]
    uv run python e2e.py score RUN_DIR [--case CASE] [--speed X] [--rows FILE] [--detail]
    uv run python e2e.py score --home HOME --model MODEL --case CASE [--speed X] [--label NAME] [--rows FILE]
    python3 e2e.py table [--rows FILE] [--markdown] [--legacy]   # per-part grades (parts.py); --legacy: the old columns

A run's folder (``--dir``; default ``runs/CASE-STAMP`` here, never tracked) holds ``model/`` (its ergostat.yaml,
which the run writes into), ``home/`` (its ERGOSTAT_HOME: never ~/.ergostat), ``vm/`` (its own VictoriaMetrics, on a
port of its own: never 127.0.0.1:8428), ``engine.log`` and ``run.json`` (what was run: case, mode, speed, seed, the
minutes, the engine's CPU). Each scored run is one JSON line appended to ``--rows`` (default ``runs/rows.jsonl``).
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import cases as cs  # noqa: E402
import e2escore  # noqa: E402

RUNS = HERE / "runs"
ROWS = RUNS / "rows.jsonl"
VM_BIN = os.environ.get("E2E_VICTORIA", "victoria-metrics")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_vm(d: Path) -> tuple[subprocess.Popen, str]:
    """The run's own VictoriaMetrics, on a free port, its data in ``d``. Its retention is a century: a replay's
    readings are stamped on the recording's clock (the farm's and dyngen's recordings are months in the past), and a
    sample older than the retention is dropped as it arrives, so a 7-day one kept no reading at all and every judge
    that reads a stock's series (a loop's decisions held out) waited for ever (docs/DEVELOPMENT.md, *Replaying*)."""
    port = free_port()
    d.mkdir(parents=True, exist_ok=True)
    log = open(d.parent / "vm.log", "w")
    p = subprocess.Popen([VM_BIN, f"-httpListenAddr=127.0.0.1:{port}", f"-storageDataPath={d}",
                          "-retentionPeriod=100y", "-loggerLevel=ERROR"], stdout=log, stderr=log,
                         start_new_session=True)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/health", timeout=1).read()
            return p, url
        except OSError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit(f"VictoriaMetrics did not start on {url} (vm.log)")


def stop(p: subprocess.Popen, grace: float = 60.0) -> None:
    """A process group stopped: SIGTERM, then SIGKILL past the grace."""
    if p.poll() is not None:
        return
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        p.wait(grace)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait(10)


def engine_has_replay() -> bool:
    out = subprocess.run([sys.executable, "-m", "ergostat", "run", "--help"], capture_output=True, text=True).stdout
    return "--replay" in out


def cmd_run(a) -> int:
    case = cs.CASES[a.case]
    speed = a.speed if a.speed is not None else (1.0 if a.replay else case.speed)
    minutes = a.live if a.live is not None else a.minutes if a.minutes is not None else case.minutes
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d = Path(a.dir) if a.dir else RUNS / f"{a.case}-{'replay' if a.replay else 'live'}-{stamp}"
    if d.exists() and any(d.iterdir()):
        raise SystemExit(f"{d} is not empty: a run writes a folder of its own")
    d.mkdir(parents=True, exist_ok=True)
    model, home = d / "model", d / "home"
    home.mkdir()
    start = time.time() + 5.0
    env_more = case.setup(model, speed, a.seed, start)
    vm, url = start_vm(d / "vm")
    env = {**os.environ, "ERGOSTAT_HOME": str(home), "ERGOSTAT_METRICS_URL": url, **env_more}
    env.pop("ERGOSTAT_STATE_DIR", None)
    port = free_port()
    argv = [sys.executable, "-m", "ergostat", "run", "--foreground", "--port", str(port), "-C", str(model)]
    meta = {"case": a.case, "mode": "replay" if a.replay else "live", "speed": speed, "seed": a.seed,
            "minutes": minutes, "dir": str(d), "home": str(home), "model": str(model), "metrics": url,
            "commit": subprocess.run(["git", "-C", str(HERE), "rev-parse", "--short", "HEAD"], capture_output=True,
                                     text=True).stdout.strip()}
    if a.replay:
        if not engine_has_replay():
            vm.kill()
            raise SystemExit("--replay: this ergostat has no `run --replay` yet (replay mode, in progress). "
                             "Use --live MINUTES meanwhile.")
        # replay mode (docs/DEVELOPMENT.md, *Replaying a recording*): ergostat run --replay FILE [--fast | --speed X]
        # [--seed N] [--for DURATION]; a recording is JSON lines {at, event, source, item, data}. --for is simulated
        # time from the first event, and the record's clock is the recording's, so the truth's time scale is 1.
        rec = case.recording(d / "recording.jsonl", minutes, a.seed, start) if not a.recording else Path(a.recording)
        argv += ["--replay", str(rec), "--seed", str(a.seed), "--for", f"{int(minutes * 60)}s"]
        argv += ["--fast"] if a.replay_speed is None else ["--speed", str(a.replay_speed)]
        if a.serial:
            argv += ["--serial"]
        meta["serial"] = bool(a.serial)
        meta["recording"] = str(rec)
        meta["sources"] = sorted({json.loads(x).get("source") or "replay" for x in open(rec) if x.strip()})
    def _term(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)                # (stopped: the engine and its VictoriaMetrics stopped too)
    log = open(d / "engine.log", "w")
    print(f"{a.case}: {meta['mode']}, speed {speed:g}, {minutes:g} min; folder {d}", flush=True)
    t_start = time.time()
    ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    eng = subprocess.Popen(argv, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                           cwd=str(model))
    try:
        if a.replay:
            eng.wait()
        else:
            deadline = t_start + minutes * 60
            while time.time() < deadline and eng.poll() is None:
                time.sleep(5)
            if eng.poll() is not None:
                print(f"the engine stopped early (exit {eng.returncode}): {d / 'engine.log'}", flush=True)
    except KeyboardInterrupt:
        print("interrupted: stopping the engine, then scoring what was written", flush=True)
    finally:
        stop(eng)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        stop(vm, 20)
    meta["wall_s"] = round(time.time() - t_start, 1)
    meta["cpu_s"] = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 1)
    (d / "run.json").write_text(json.dumps(meta, indent=2))
    return score_dir(d, a.rows, a.detail)


def score_dir(d: Path, rows: str | None, detail: bool = False, case: str | None = None, speed: float | None = None,
              label: str | None = None) -> int:
    meta = json.loads((d / "run.json").read_text())
    if case:
        meta["case"] = case
    if speed is not None:
        meta["speed"] = speed
    row = e2escore.score_run(Path(meta["home"]), Path(meta["model"]), meta, label=label)
    emit(row, rows, detail)
    return 0


def emit(row: dict, rows: str | None, detail: bool) -> None:
    out = Path(rows) if rows else ROWS
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "a") as f:
        f.write(json.dumps(row, default=str) + "\n")
    print(e2escore.table([row]))
    if detail:
        print(json.dumps(row.get("detail"), indent=1, default=str))


def owners(home: str) -> bool:
    """A home under the owner's real ~/.ergostat (the dev record): never scored unless asked (--allow-dev)."""
    real = (Path.home() / ".ergostat").resolve()
    p = Path(home).expanduser().resolve()
    return p == real or real in p.parents


def cmd_score(a) -> int:
    home = a.home or (json.loads((Path(a.run_dir) / "run.json").read_text())["home"] if a.run_dir else None)
    if home and owners(home) and not a.allow_dev:
        raise SystemExit(f"{home} is the owner's real record (~/.ergostat): not scored without --allow-dev")
    if a.run_dir:
        return score_dir(Path(a.run_dir), a.rows, a.detail, a.case, a.speed, a.label)
    if not (a.home and a.model and a.case):
        raise SystemExit("score: a run's folder, or --home, --model and --case")
    meta = {"case": a.case, "mode": a.mode, "speed": a.speed or 1.0, "seed": a.seed, "home": a.home,
            "model": a.model, "cpu_s": None}
    row = e2escore.score_run(Path(a.home), Path(a.model), meta, label=a.label)
    emit(row, a.rows, a.detail)
    return 0


def cmd_table(a) -> int:
    p = Path(a.rows) if a.rows else ROWS
    rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []
    print(e2escore.table(rows, markdown=a.markdown, legacy=a.legacy))
    return 0


def cmd_cases(_a) -> int:
    for n, c in cs.CASES.items():
        print(f"{n:16} {c.kind:5} speed {c.speed:g}, {c.minutes:g} min; targets {json.dumps(c.targets)}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a case live (or replayed), then score it")
    r.add_argument("case", choices=list(cs.CASES))
    g = r.add_mutually_exclusive_group()
    g.add_argument("--live", type=float, metavar="MINUTES", help="run the engine this long against the case's stream")
    g.add_argument("--replay", action="store_true", help="replay the case's recording on the virtual clock "
                                                         "(ergostat run --replay: replay mode)")
    r.add_argument("--minutes", type=float, help="with --replay: this many simulated minutes of the case")
    r.add_argument("--speed", type=float, help="the stream's simulated seconds a real second (live)")
    r.add_argument("--replay-speed", type=float, help="with --replay: X simulated seconds a second instead of --fast")
    r.add_argument("--recording", help="with --replay: this recording instead of one made from the case")
    r.add_argument("--serial", action="store_true", help="with --replay: one child process at a time, in a fixed "
                                                         "order (ergostat run --serial): the same record each time")
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--dir", help="the run's folder (default runs/CASE-MODE-STAMP)")
    r.add_argument("--rows", help=f"append the scored row here (default {ROWS})")
    r.add_argument("--detail", action="store_true", help="print what was matched to what, and the timeline")
    s = sub.add_parser("score", help="score a finished run (read only)")
    s.add_argument("run_dir", nargs="?", help="a folder `run` made (its run.json)")
    s.add_argument("--home", help="a finished run's ERGOSTAT_HOME (or its project's state folder)")
    s.add_argument("--model", help="its model folder (default: the repo its home names)")
    s.add_argument("--case", choices=list(cs.CASES))
    s.add_argument("--speed", type=float, help="the stream's speed it ran at (the truth's times scale by it)")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--mode", default="live")
    s.add_argument("--label", help="a name for the row (default the folder's)")
    s.add_argument("--rows")
    s.add_argument("--detail", action="store_true")
    s.add_argument("--allow-dev", action="store_true", help="score a home under ~/.ergostat (the owner's own record)")
    t = sub.add_parser("table", help="the rows as a table")
    t.add_argument("--rows")
    t.add_argument("--markdown", action="store_true")
    t.add_argument("--legacy", action="store_true", help="the columns before the per-part grades")
    sub.add_parser("cases", help="the cases and their targets")
    a = ap.parse_args(argv)
    return {"run": cmd_run, "score": cmd_score, "table": cmd_table, "cases": cmd_cases}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
