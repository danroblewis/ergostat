"""Scores the structure finder (SPEC §12e, *Discovery*) on examples/aws-sim's hidden quantity: the queries waiting for
a database connection in each service's pools (world.py ``World.db["wait"]``, printed by no stream). The result and
how it was read: docs/research/discovery-scoring.md. Run it in the container (the discover extra is installed there):

    scripts/in_container.sh uv run python scripts/discovery_score.py live --label outage --minutes 55
    scripts/in_container.sh uv run python scripts/discovery_score.py live --label control --minutes 55 --control
    scripts/in_container.sh uv run python scripts/discovery_score.py score .scoring/outage
    scripts/in_container.sh uv run python scripts/discovery_score.py research .scoring/outage --stocks api-connections-used,...

``live``: a copy of examples/aws-sim with AI off and ``discover: true``, three of its feeds (world, rds, lb) with
``--metrics``, and the pools' printed neighbours declared as stocks (connections in use, requests queued and in flight,
per service, each service a system of its own: api-service, checkout-service), each read from the labelled metrics by a PromQL sensor every 10 s, with an outside inflow and outflow
each and nothing between them; the world at ``--speed`` 6 (a simulated minute every 10 s, the sensors' step), a
dependency-outage 25 minutes in (none with ``--control``), on a weekday at 10:00 UTC on the world's calendar, when
the pools fill. The finder's own command is this file's ``search``, which runs the vendored search unchanged and keeps
each request and answer, with the hidden stocks' filtered levels (``run.py`` drops them), in ``.scoring/LABEL``.

``score``: each kept search against the true waiting, replayed from the world's definition (the world is
deterministic: ``World`` as the tests drive it); the truth is read only here, never given to the search.
``research``: a kept request searched again with fewer stocks or other free series (the cheap changes).

**Record once, then replay** (the fast loop): ``live`` also records the run, once it is over: every reading the
project has in VictoriaMetrics (``metrics.jsonl``: its own series and the free series) and its record (``state/``:
the events and the item index). ``replay`` then makes, offline and on the host, every search one run of the finder
would have made every ``--every`` seconds, from the recording, exactly as ``discovery.searches`` and ``findings``
make them live (the requests are the live run's own, step for step), runs them in parallel, and scores each finding
against the world's truth. A replay of 28 searches takes 15 to 50 s:

    scripts/in_container.sh uv run --extra discover python scripts/discovery_score.py live --label rec-outage --minutes 60
    uv run --extra discover python scripts/discovery_score.py replay .scoring/rec-outage --every 120
    uv run --extra discover python scripts/discovery_score.py replay .scoring/rec-outage --mode sdlab     # sdlab's way
    uv run --extra discover python scripts/discovery_score.py replay .scoring/rec-outage --boundary pairs

``--mode sdlab``: the same levels by sdlab's own entry point and defaults (``api.discover``, strategy kalman_lna, no
declared boundary, no free series); ``sdlab-all``: that with every stock in one search. ``--boundary none``: ergostat's
search without the model's boundary; ``pairs``: one search for each same-unit pair (A, B) with A's outside outflow and
B's outside inflow left open, where an A -> H -> B could go."""

from __future__ import annotations

import argparse
import json
import math
import re
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIM = ROOT / "examples" / "aws-sim"
SEARCH = ROOT / "ergostat" / "library" / "templates" / "modelling" / "discover"
SPEED = 6.0
RAW: dict = {}
STEP = 10.0                                   # the sensors' interval: a simulated minute at SPEED 6
LEAD = 25 * 60.0                              # real seconds from the start to the outage
SEED = 4                                      # its outage is 120 ms for 59 min: the api's pools fill (seed 6's: 71 ms)

STOCKS = {                                    # the pools' printed neighbours, read from the labelled metrics
    "api-connections-used": 'sum(db_client_connections_usage{service="api",state="used"})',
    "checkout-connections-used": 'sum(db_client_connections_usage{service="checkout",state="used"})',
    "api-requests-queued": 'sum(http_server_queued_requests{service="api"})',
    "checkout-requests-queued": 'sum(http_server_queued_requests{service="checkout"})',
    "api-requests-in-flight": 'sum(http_server_active_requests{service="api"})',
    "checkout-requests-in-flight": 'sum(http_server_active_requests{service="checkout"})',
}
UNITS = {"connections-used": "connections", "requests-queued": "requests", "requests-in-flight": "requests"}


# ---- the world

def world_def(now: float, control: bool) -> dict:
    """The world every feed shares: SPEED, the outage LEAD real seconds from now, at 10:00 UTC on a weekday of the
    world's calendar (``World.cal(sim) = start + sim``; ``real = start + sim / speed``)."""
    o = now // 60 * 60
    a = LEAD * SPEED                                          # the outage's offset from the origin, in simulated s
    c = datetime.fromtimestamp(o, timezone.utc).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
    while c.weekday() >= 5 or c.timestamp() < o + a + 6 * 3600:
        c += timedelta(days=1)
    start = (o * SPEED + a - c.timestamp()) / (SPEED - 1)
    sc = ["none"] if control else [f"dependency-outage@{int(a // 60)}m", "none"]
    return {"seed": SEED, "scenarios": sc, "start": start, "origin": o, "speed": SPEED}


def truth(d: dict, until: float) -> list[dict]:
    """Each simulated minute to real time ``until``: its real start, and each pool's true waiting (the hidden
    quantity), connections in use and size, and the database's read latency. Read only to score."""
    sys.path.insert(0, str(SIM))
    import world as W

    class Quiet:
        name = "score"

        def start(self, *a):
            pass

        def render(self, *a):
            pass

    w = W.World(d["seed"], d["scenarios"], d["start"], d["speed"], origin=d["origin"])
    dbs: list[dict] = []
    real_db = w.database
    w.database = lambda *a, **k: dbs.append(real_db(*a, **k)) or dbs[-1]
    st = {"_world": w, "held": [], "started": False}
    out = []
    while w.real((w.m + 1) * 60) <= until:
        m = w.m
        W.advance(st, Quiet(), w.real((m + 1) * 60), float("inf"))
        row = {"m": m, "real": w.real(m * 60), "read_ms": dbs[-1]["read_ms"]}
        for s in ("api", "checkout"):
            pl = w.last[s]["pool"]
            row[s] = {"waiting": pl["waiting"], "used": pl["used"], "max": pl["max"], "gave_up": pl["gave_up"]}
        out.append(row)
    return out


# ---- the model

def model(minutes: float, every: str, points: int, most: int, free: int) -> str:
    feeds = {"world-feed": "world.py live --state .world-sim.json --world .world.jsonl",
             "rds-feed": "rds_stream.py live --state .rds-sim.json", "lb-feed": "lb_stream.py live --state .lb-sim.json"}
    me = f"{sys.executable} {Path(__file__).resolve()} search --save {{save}}"
    y = ["name: chirp", "uses:", "  modelling:", "    use: modelling", "    with:",
         "      ai: false", "      discover: true", f"      discover-every: {every}", "      discover-after: 20",
         f"      discover-points: {points}", f"      discover-most: {most}", f"      discover-free: {free}",
         "      discover-budget: 100s", f"      discover-search: \"{me}\"", "daemons:"]
    for n, run in feeds.items():
        y += [f"  {n}:", f"    run: python3 {run} --every 5 --seed {SEED} --speed {SPEED:g} --metrics"]
    y += ["blocks:"] + [f"  {n}: {{type: program, daemon: {n}, metrics: true}}" for n in feeds]
    y += ["systems:", "  api-service: {description: the api service and its database pools}",
          "  checkout-service: {description: the checkout service and its database pools}"]
    y += ["stocks:"]
    for n, q in STOCKS.items():
        unit = next(u for k, u in UNITS.items() if n.endswith(k))
        y += [f"  {n}:", f"    unit: {unit}", f"    system: {n.split('-')[0]}-service",
              f"    sensor: {{query: {{source: promql, promql: '{q}'}}, every: {STEP:g}s}}"]
    y += ["flows:"]
    for n in STOCKS:
        unit = next(u for k, u in UNITS.items() if n.endswith(k))
        sy = n.split("-")[0] + "-service"
        y += [f"  {n}-in: {{to: {n}, unit: {unit}, system: {sy}}}", f"  {n}-out: {{from: {n}, unit: {unit}, system: {sy}}}"]
    return "\n".join(y) + "\n"


def live(a) -> int:
    out = (ROOT / ".scoring" / a.label).resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "searches").mkdir(parents=True)
    work = Path(os.environ.get("TMPDIR", "/tmp")) / f"discovery-{a.label}"
    if work.exists():
        shutil.rmtree(work)
    sim = work / "chirp"
    shutil.copytree(SIM, sim)
    (sim / "ergostat.yaml").write_text(model(a.minutes, a.every, a.points, a.most, a.free)
                                       .replace("{save}", str(out / "searches")))
    now = time.time()
    d = world_def(now, a.control)
    (sim / ".world.json").write_text(json.dumps(d))
    (out / "world.json").write_text(json.dumps(d))
    (out / "ergostat.yaml").write_text((sim / "ergostat.yaml").read_text())
    env = {**os.environ, "ERGOSTAT_HOME": str(work / "home")}
    chk = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(sim), "check"], cwd=sim, env=env,
                         capture_output=True, text=True)
    (out / "check.txt").write_text(chk.stdout + chk.stderr)
    print(f"check: exit {chk.returncode}; {chk.stdout.strip().splitlines()[-1] if chk.stdout.strip() else ''}",
          flush=True)
    log = open(out / "run.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "ergostat", "-C", str(sim), "run", "--foreground", "--port",
                          str(a.port)], cwd=sim, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        end = now + a.minutes * 60
        while time.time() < end and p.poll() is None:
            time.sleep(30)
            print(f"{(time.time() - now) / 60:5.1f} min: {len(list((out / 'searches').glob('*.answer.json')))} "
                  f"searches", flush=True)
        if p.poll() is not None:
            print("ergostat run ended early:\n" + (out / "run.log").read_text()[-3000:])
        items = subprocess.run([sys.executable, "-m", "ergostat", "--json", "-C", str(sim), "item", "--materialization",
                                "ergostat.discovery", "-n", "200"], cwd=sim, env=env, capture_output=True, text=True)
        (out / "findings.json").write_text(items.stdout or json.dumps({"error": items.stderr}))
        said = [f"== {x}\n{x.read_text(errors='replace')[-20000:]}" for x in sorted(work.rglob("*"))
                if x.is_file() and "structure-finder" in str(x) and x.stat().st_size < 50_000_000]
        (out / "finder.log").write_text("\n".join(said))
        (out / "until").write_text(str(time.time()))
        ex = subprocess.run([sys.executable, str(Path(__file__).resolve()), "export", str(sim), str(out)], cwd=sim,
                            env=env, capture_output=True, text=True)
        print(f"recorded: {ex.stdout.strip()} {ex.stderr.strip()[-400:]}", flush=True)
        return 0
    finally:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(30)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            os.killpg(p.pid, signal.SIGKILL)
        state = (out / "statedir").read_text().strip() if (out / "statedir").exists() else ""
        if state and Path(state).is_dir():                      # the record, copied once the run has stopped
            shutil.copytree(state, out / "state", dirs_exist_ok=True,
                            ignore=lambda d, names: [n for n in names if n.endswith((".sock", ".lock"))])


# ---- the recording: what a replay reads in place of the live stores

def export(a) -> int:
    """The project's every reading in VictoriaMetrics (its own series and the free series under labels of their own),
    as exported, one series a line: ``metrics.jsonl``; and where its record (events, the item index) is kept."""
    sys.path.insert(0, str(ROOT))
    from ergostat import model as mdl
    from ergostat.store import Project
    p = Project(mdl.load(Path(a.sim)))
    m = p.measurements
    rows = m._rows("{" + f'project="{m.project}"' + "}", 0, time.time() + 60)
    with open(Path(a.out) / "metrics.jsonl", "w") as fh:
        for metric, pts in rows:
            fh.write(json.dumps({"metric": metric, "points": pts}) + "\n")
    (Path(a.out) / "statedir").write_text(str(p.dir))
    print(f"{len(rows)} series, {sum(len(x) for _, x in rows)} readings; record at {p.dir}")
    return 0


# ---- the finder's command: the vendored search, unchanged, its request and answer kept

def run_search(req: dict) -> tuple[dict, dict]:
    """The vendored search (run.py's discover) on ``req``, and the hidden stocks' filtered levels it computes
    (kalman_lna's ``inferred_levels``, which run.py leaves out of its answer)."""
    sys.path.insert(0, str(SEARCH))
    import run as R
    from sdlab.discovery.strategies import kalman_lna
    got: dict = {}
    real = kalman_lna.identify

    def keep(*x, **k):
        r = real(*x, **k)
        got.update((r or {}).get("inferred_levels") or {})
        RAW["hidden"] = list((r or {}).get("hidden") or [])        # (kalman_lna's own list, before run.py reads it)
        return r
    kalman_lna.identify = keep
    try:
        return R.discover(req), got
    finally:
        kalman_lna.identify = real


def search(a) -> int:
    req = json.loads(sys.stdin.read())
    at = time.time()
    stem = Path(a.save) / f"{at:.0f}"
    Path(f"{stem}.request.json").write_text(json.dumps({**req, "at": at}))
    try:
        ans, levels = run_search(req)
    except BaseException as e:                                   # (said as the vendored run.py says it: its budget too)
        ans, levels = {"error": f"{type(e).__name__}: {e}"[:2000]}, {}
    Path(f"{stem}.answer.json").write_text(json.dumps({**ans, "inferred_levels": levels, "kalman_lna_hidden": RAW.get("hidden"), "took": time.time() - at}))
    sys.path.insert(0, str(SEARCH))
    import run as R
    from sdlab.discovery import api
    print(json.dumps(api.jsonable(ans)) if "error" not in ans else json.dumps(ans), flush=True)
    return 1 if "error" in ans else 0


# ---- the score

def corr(x: list[float], y: list[float]) -> float:
    pts = [(p, q) for p, q in zip(x, y) if p is not None and q is not None]
    n = len(pts)
    if n < 3:
        return 0.0
    mx, my = sum(p for p, _ in pts) / n, sum(q for _, q in pts) / n
    sxy = sum((p - mx) * (q - my) for p, q in pts)
    sxx, syy = sum((p - mx) ** 2 for p, _ in pts), sum((q - my) ** 2 for _, q in pts)
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0


def on_grid(rows: list[dict], at: float, n: int, key) -> list[float]:
    """The true minutes on a search's grid: step i ends ``(n - i - 1) * STEP`` before ``at``; each step the minute
    whose real start is the latest at or before the step's middle."""
    out, j = [], 0
    for i in range(n):
        mid = at - (n - i - 0.5) * STEP
        while j + 1 < len(rows) and rows[j + 1]["real"] <= mid:
            j += 1
        out.append(key(rows[j]) if rows and rows[0]["real"] <= mid else 0.0)
    return out


def best_lag(x: list[float], y: list[float], most: int = 12) -> tuple[float, int]:
    """The largest correlation of x with y shifted by up to ``most`` steps (positive: x later than y)."""
    best = (corr(x, y), 0)
    for lag in range(-most, most + 1):
        if lag:
            r = corr(x[lag:] if lag > 0 else x[:lag], y[:-lag] if lag > 0 else y[-lag:])
            best = max(best, (r, lag))
    return best


def score_one(req: dict, ans: dict, rows: list[dict]) -> dict:
    n = len(req["run"]["t"])
    at = req["at"]
    tw = {s: on_grid(rows, at, n, lambda r, s=s: r[s]["waiting"]) for s in ("api", "checkout")}
    out = {"at": at, "stocks": [s["id"] for s in req["stocks"]], "inputs": sorted(req.get("inputs") or {}),
           "error": ans.get("error"), "took": round(ans.get("took") or 0, 1), "hidden": ans.get("hidden") or [],
           "kalman_lna_hidden": ans.get("kalman_lna_hidden"),
           "between": [[f.get("from"), f.get("to")] for f in ans.get("flows") or [] if f.get("from") and f.get("to")],
           "reading": (ans.get("kalman") or {}).get("reading"),
           "true_waiting_steps": {s: sum(v > 0.5 for v in tw[s]) for s in tw},
           "true_waiting_max": {s: round(max(tw[s]), 1) for s in tw}, "levels": {}}
    for h, lv in (ans.get("inferred_levels") or {}).items():
        out["levels"][h] = {s: {"r": round(corr(lv, tw[s]), 3), "best": [round(x, 3) for x in best_lag(lv, tw[s])]}
                            for s in tw}
    out["inputs_vs_truth"] = {k: {s: round(corr(v, tw[s]), 3) for s in tw} for k, v in (req.get("inputs") or {}).items()}
    out["stocks_vs_truth"] = {k: {s: round(corr(v, tw[s]), 3) for s in tw} for k, v in req["run"]["levels"].items()}
    out["drivers"] = [{"to": g.get("to"), "from": g.get("from"), "reads": g.get("reads"), "gain": g.get("gain")}
                      for g in ans.get("gains") or []]
    return out


def score(a) -> int:
    d = Path(a.dir)
    w = json.loads((d / "world.json").read_text())
    reqs = sorted((d / "searches").glob("*.request.json"))
    until = max([json.loads(r.read_text())["at"] for r in reqs] or [time.time()])
    rows = truth(w, until)
    res = []
    for r in reqs:
        req = json.loads(r.read_text())
        ans = json.loads(Path(str(r).replace(".request.", ".answer.")).read_text()) \
            if Path(str(r).replace(".request.", ".answer.")).exists() else {"error": "no answer kept"}
        res.append(score_one(req, ans, rows))
    print(json.dumps({"world": w, "searches": res}, indent=1))
    return 0


def research(a) -> int:
    """A kept request searched again, changed: only ``--stocks``, the free series ``--inputs`` (names as the request
    has them, or ``none``), the boundary dropped (``--no-boundary``); scored as ``score`` does."""
    d = Path(a.dir)
    w = json.loads((d / "world.json").read_text())
    reqs = sorted((d / "searches").glob("*.request.json"))
    req = json.loads(reqs[a.which].read_text())
    keep = a.stocks.split(",") if a.stocks else [s["id"] for s in req["stocks"]]
    req["stocks"] = [s for s in req["stocks"] if s["id"] in keep]
    req["run"]["levels"] = {k: v for k, v in req["run"]["levels"].items() if k in keep}
    if "boundary" in req["run"]:
        req["run"]["boundary"] = {k: v for k, v in req["run"]["boundary"].items() if k in keep}
    if a.no_boundary:
        req["run"].pop("boundary", None)
    if a.inputs is not None:
        names = [] if a.inputs == "none" else a.inputs.split(",")
        req["inputs"] = {k: v for k, v in (req.get("inputs") or {}).items() if k in names}
        if not req["inputs"]:
            req.pop("inputs")
            for sides in (req["run"].get("boundary") or {}).values():
                for k in sides:
                    sides[k] = ["estimate"]
    req["budget"] = a.budget
    began = time.time()
    ans, levels = run_search(req)
    ans.update(inferred_levels=levels, took=time.time() - began)
    rows = truth(w, req["at"])
    out = score_one(req, ans, rows)
    out["flows"] = [{k: f.get(k) for k in ("from", "to", "rate")} for f in ans.get("flows") or []]
    out["trace"] = [t for t in ((ans.get("kalman") or {}).get("trace") or []) if "hidden" in str(t)]
    print(json.dumps(out, indent=1))
    return 0


# ---- the replay: the finder run offline against a recording, as ergostat runs it live

class Recorded:
    """A recording's readings (``metrics.jsonl``) in place of VictoriaMetrics: what the structure finder reads of them
    (``discovery.searches``: ``observe.measured``, ``free_series``), each worked out from the readings one by one, as
    ``Victoria`` does for a series of fewer than ``RAW_MOST`` readings."""

    name = "recorded"

    def __init__(self, path: Path):
        self.own: dict[str, list] = {}
        self.free: list[tuple[dict, list]] = []
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            pts = sorted((float(t), float(v)) for t, v in r["points"])
            if r["metric"].get("series"):
                self.own.setdefault(r["metric"]["series"], []).extend(pts)
            else:
                self.free.append((r["metric"], pts))
        for s, pts in self.own.items():                          # (of readings at one time, the later: ``_export``)
            pts.sort()
            self.own[s] = [p for i, p in enumerate(pts) if i + 1 == len(pts) or pts[i + 1][0] != p[0]]

    def _in(self, series, since, until):
        return [p for p in self.own.get(series) or [] if (since is None or since <= p[0]) and p[0] <= until]

    def count(self, series=None, since=None, until=None) -> int:
        until = until if until is not None else float("inf")
        return sum(len(self._in(s, since, until)) for s in ([series] if series else list(self.own)))

    def bucketed(self, series, since, until, n):
        w = max((until - since) / max(n, 1), 0.001)
        acc: dict[int, list] = {}
        for t, v in self._in(series, since, until):
            a = acc.setdefault(min(max(int((t - since) / w), 0), n - 1), [0.0, 0, t, v])
            a[0], a[1] = a[0] + v, a[1] + 1
            if t >= a[2]:
                a[2], a[3] = t, v
        return [(b, a[0] / a[1], a[2], a[3]) for b, a in sorted(acc.items())]

    def first(self, series, since, until):
        got = self._in(series, since, until)
        return got[0] if got else None

    def latest(self, series, before=None):
        got = self._in(series, None, before if before is not None else float("inf"))
        return got[-1] if got else None

    def range(self, series, since, until=None, last=None):
        got = self._in(series, since, until if until is not None else float("inf"))
        return got[-last:] if last else got

    def labelled(self, since, until, most, skip=lambda labels: False, marker=None):
        got = []
        for m, pts in self.free:
            if marker and not m.get(marker):
                continue
            inside = [p for p in pts if since <= p[0] <= until]
            if inside and not skip(m):
                got.append((inside[-1][0], m, inside))
        got.sort(key=lambda x: -x[0])
        return [({k: v for k, v in m.items() if k != "project"}, pts) for _, m, pts in got[:most]]


def recorded_project(d: Path, work: Path):
    """The recording's model and record, copied to ``work`` (a replay writes nothing to the recording), with its
    readings served by ``Recorded``."""
    sys.path.insert(0, str(ROOT))
    from ergostat import model as mdl
    from ergostat.store import Project
    if work.exists():
        shutil.rmtree(work)
    (work / "model").mkdir(parents=True)
    (work / "model" / "ergostat.yaml").write_text((d / "ergostat.yaml").read_text())
    if (d / "state").is_dir():
        shutil.copytree(d / "state", work / "state")
    else:
        (work / "state").mkdir()
    os.environ["ERGOSTAT_HOME"] = str(work / "home")
    p = Project(mdl.load(work / "model"), directory=work / "state", note=False)
    p.measurements = Recorded(d / "metrics.jsonl")
    return p


def sdlab_search(req: dict) -> tuple[dict, dict]:
    """The same levels searched the way sdlab runs kalman_lna: its own entry point (``api.discover``, strategy
    ``kalman_lna``) and defaults: no declared boundary (every outside flow a priced claim), no free series, its own
    budget. Its answer as sdlab gives it, with what ergostat would read of it beside (``hidden_of``, ``gains``,
    ``limits``), so ergostat's acceptance can be applied to the same answer."""
    sys.path.insert(0, str(SEARCH))
    import run as R
    from sdlab.discovery import api
    from sdlab.discovery.strategies import kalman_lna
    got: dict = {}
    real = kalman_lna.identify

    def keep(*x, **k):
        r = real(*x, **k)
        got["r"] = r or {}
        return r
    kalman_lna.identify = keep
    try:
        ans = api.discover({"stocks": req["stocks"], "run": {"t": req["run"]["t"], "levels": req["run"]["levels"]},
                            "strategy": "kalman_lna"})
    finally:
        kalman_lna.identify = real
    r = got.get("r") or {}
    stocks = req["stocks"]
    run = {"t": req["run"]["t"], "levels": req["run"]["levels"]}
    ans["sdlab_hidden"] = list(ans.get("hidden") or [])
    ans["hidden"] = R.hidden_of(r, [s["id"] for s in stocks], {})
    ans["gains"] = R.gains(ans.get("flows") or [], stocks, run, None)
    ans["limits"] = R.limits(ans.get("flows") or [], stocks, run, None, r.get("inferred_levels") or {})
    return api.jsonable(ans), r.get("inferred_levels") or {}


def _replay_one(job: tuple[dict, dict, str]) -> tuple[dict, dict, float]:
    req, info, mode = job
    began = time.time()
    try:
        if mode == "ergostat":
            ans, levels = run_search(req)
        else:
            signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("past 600 s")))
            signal.alarm(600)
            try:
                ans, levels = sdlab_search(req)
            finally:
                signal.alarm(0)
        ans["inferred_levels"] = levels
    except BaseException as e:                                   # (its budget too: said, as run.py says it)
        ans = {"error": f"{type(e).__name__}: {e}"[:2000]}
    return ans, info, time.time() - began


def judged(x: dict, rows: list[dict], label_control: bool) -> str:
    """A recorded finding against the world's truth (world.py): ``pool`` (what stands for the hidden queue: a stock
    nobody measures by connections in use, or their cap; in the control, where no pool fills, none is true), ``causal``
    (the database's latency driving a stock of a service on it: real, a request's database time is part of its time,
    but not the queue), ``coupling`` (queued requests moving into flight: real), ``other`` (a limit the world does
    have, not the pool's: the accept queue's), ``drift`` (an unexplained change, said apart), or ``false`` (structure
    the world lacks)."""
    about = " ".join(x.get("about") or [])
    if x["what"] == "drift":
        return "drift"
    if x["what"] == "flow" and re.fullmatch(r"(\w+)-requests-queued → \1-requests-in-flight", x["title"]):
        return "coupling"                                        # (a request does wait, then run: real, not the queue)
    if x["what"] == "driver" and all("aws_rds_" in s and "latency" in s for s in x.get("series") or ["-"]):
        return "causal"
    if x["what"] == "limit" and x.get("limit") is None:      # (a min of two proportional flows: no cap the world has)
        return "false"
    if x["what"] in ("hidden", "limit") and "connections-used" in about:
        return "false" if label_control else "pool"
    if x["what"] == "limit" and "requests-queued" in about and not label_control:
        return "other"                                           # (the accept queue's cap, a constant: real, not the pool)
    return "false"


def replay(a) -> int:
    """Every search one run of the finder would have made, every ``--every`` seconds of the recording, made offline
    from the recorded readings as ergostat makes them live (``discovery.searches``, ``findings``: the same request, the
    same doubts), run in parallel, and scored against the world's truth."""
    from concurrent.futures import ProcessPoolExecutor
    began = time.time()
    d = Path(a.dir).resolve()
    w = json.loads((d / "world.json").read_text())
    control = w["scenarios"] == ["none"]
    p = recorded_project(d, Path(a.work or (d.parent / f".replay-{d.name}")).resolve())
    from ergostat.numbers import discovery as dv
    spec = p.model.spec
    names = dv.stocks_of(spec)
    width = dv.width(spec, names)
    first = min(pts[0][0] for s, pts in p.measurements.own.items() if pts)
    last = max(pts[-1][0] for s, pts in p.measurements.own.items() if pts)
    nows = [float(x) for x in a.at.split(",")] if a.at else []
    t = first + a.points * width * dv.COVERED + 60
    while not a.at and t <= last + 1:
        nows.append(t)
        t += a.every
    jobs, why = [], []
    for now in nows:
        todo, no = dv.searches(p, a.points, a.most, a.free, a.budget, now=now)
        why += [f"{(now - w['origin']) / 60:.1f} min: {x}" for x in no]
        if a.mode == "sdlab-all" and todo:                        # every stock in one search, as sdlab takes a system
            req = {"stocks": [s for r, _ in todo for s in r["stocks"]], "budget": a.budget,
                   "run": {"t": todo[0][0]["run"]["t"], "levels": {k: v for r, _ in todo for k, v in r["run"]["levels"].items()}}}
            info = {**todo[0][1], "stocks": [s["id"] for s in req["stocks"]], "free": {}, "system": "all",
                    "steps": min(i["steps"] for _, i in todo)}
            todo = [(req, info)]
        elif a.mode == "sdlab":
            todo = [(r, {**i, "free": {}}) for r, i in todo]
        if a.boundary == "none":                                 # (sdlab's default: every outside flow a priced claim)
            todo = [({**r, "run": {k: v for k, v in r["run"].items() if k != "boundary"}}, i) for r, i in todo]
        elif a.boundary == "pairs":       # each same-unit pair's A -> outside and outside -> B left open for A -> H -> B
            more = []
            for r, i in todo:
                b, unit = r["run"].get("boundary") or {}, {s["id"]: s.get("unit") for s in r["stocks"]}
                for x in b:
                    for y in b:
                        if x != y and unit[x] == unit[y] and "out" in b[x] and "in" in b[y]:
                            nb = {s: {k: v for k, v in sides.items() if (s, k) not in ((x, "out"), (y, "in"))}
                                  for s, sides in b.items()}
                            more.append(({**r, "run": {**r["run"], "boundary": {s: v for s, v in nb.items() if v}}},
                                         {**i, "pair": [x, y]}))
            todo = more
        jobs += [({**req, "at": now}, info, a.mode) for req, info in todo]
    built = time.time() - began
    with ProcessPoolExecutor(max_workers=a.jobs) as ex:
        done = list(ex.map(_replay_one, jobs))
    rows = truth(w, last + 60)
    out, rec = [], []
    for (req, info, _m), (ans, _, took) in zip(jobs, done, strict=True):
        doubted: list[str] = []
        found = [] if ans.get("error") else dv.findings(ans, info, spec, why=doubted)
        s = score_one(req, {**ans, "took": took}, rows)
        s.update(minute=round((req["at"] - w["origin"]) / 60, 1), system=info.get("system"), pair=info.get("pair"),
                 free=[x["name"] for x in info["free"].values()],
                 limits=[{k: c.get(k) for k in ("from", "to", "expr", "limit", "binds", "gain")} for c in ans.get("limits") or []],
                 found=[{"what": x["what"], "title": x["title"], "gain": x.get("gain"),
                         "judged": judged(x, rows, control)} for x in found], doubted=doubted,
                 raw=[f"{f.get('from')}->{f.get('to')}" for f in ans.get("flows") or [] if f.get("from") and f.get("to")],
                 sdlab_hidden=ans.get("sdlab_hidden"))
        for x in s["found"]:            # a stock nobody measures is the pool's queue only when its level tracks it
            if x["what"] == "hidden" and x["judged"] == "pool":
                svc = x["title"].split("-")[0]
                r = max([v[svc]["best"][0] for k, v in s["levels"].items()] or [0.0])
                x["level_r"] = r
                x["judged"] = "pool" if r >= 0.5 else "false"
        out.append(s)
        rec += [x for x in s["found"]]
    pools = {svc: any(x["judged"] == "pool" and x["what"] == "hidden" and x["title"].startswith(svc)
                      for s in out for x in s["found"]) for svc in ("api", "checkout")}
    summary = {"label": d.name, "control": control, "windows": len(nows), "searches": len(jobs),
               "errors": sum(1 for s in out if s["error"]), "took_max": max([s["took"] for s in out] or [0]),
               "hidden_recall": f"{sum(pools.values())} of 2",
               "pool": sorted({x["title"] for x in rec if x["judged"] == "pool"}),
               "causal": sorted({x["title"] for x in rec if x["judged"] == "causal"}),
               "other": sorted({x["title"] for x in rec if x["judged"] == "other"}),
               "false": sorted({x["title"] for x in rec if x["judged"] == "false"}),
               "drifts": sorted({x["title"] for x in rec if x["judged"] == "drift"}),
               "coupling": sorted({x["title"] for x in rec if x["judged"] == "coupling"}),
               "limits_proposed": sum(len(s["limits"]) for s in out), "not_searched": why[:6],
               "built_s": round(built, 1), "wall_s": round(time.time() - began, 1)}
    (d.parent / f"replay-{d.name}{a.tag}.json").write_text(json.dumps({"summary": summary, "searches": out}, indent=1))
    for s in out:
        print(f"{s['minute']:6.1f} {s['system'] or '-':17} {s['took']:6.1f}s free={len(s['free'])} " + (f"pair={s['pair']} " if s.get('pair') else '') + f""
              f"hidden={s['hidden']} limits={len(s['limits'])} between={s['raw']} "
              f"found={[(x['title'], x['judged']) for x in s['found']]}"
              + (f" ERROR {s['error'][:120]}" if s["error"] else ""))
    print(json.dumps(summary, indent=1))
    return 0


def plan(a) -> int:
    """The world a live run would make now, and its true waiting over the run: checked before a run is started."""
    now = time.time()
    d = world_def(now, a.control)
    rows = truth(d, now + a.minutes * 60)
    for s in ("api", "checkout"):
        w = [r for r in rows if r["real"] >= now - 3600 and r[s]["waiting"] > 0.5]
        print(f"{s}: waiting > 0.5 in {len(w)} minutes" + (f", from {(w[0]['real'] - now) / 60:.1f} to "
              f"{(w[-1]['real'] - now) / 60:.1f} real min, at most {max(r[s]['waiting'] for r in w):.0f}" if w else ""))
    print(json.dumps(d))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--minutes", type=float, default=55)
    pl.add_argument("--control", action="store_true")
    lv = sub.add_parser("live")
    lv.add_argument("--label", required=True)
    lv.add_argument("--minutes", type=float, default=55)
    lv.add_argument("--control", action="store_true", help="no outage: the same world without it")
    lv.add_argument("--port", type=int, default=8799)
    lv.add_argument("--every", default="5m", help="discover-every")
    lv.add_argument("--points", type=int, default=240, help="discover-points")
    lv.add_argument("--most", type=int, default=4, help="discover-most")
    lv.add_argument("--free", type=int, default=4, help="discover-free")
    rp = sub.add_parser("replay")
    rp.add_argument("dir", help="a recording: .scoring/LABEL")
    rp.add_argument("--every", type=float, default=300.0, help="seconds between the finder's runs replayed")
    rp.add_argument("--at", default=None, help="the runs' times instead (epoch seconds, comma-separated)")
    rp.add_argument("--points", type=int, default=240)
    rp.add_argument("--most", type=int, default=4)
    rp.add_argument("--free", type=int, default=4)
    rp.add_argument("--budget", type=float, default=100.0)
    rp.add_argument("--jobs", type=int, default=6, help="searches run at once")
    rp.add_argument("--work", default=None)
    rp.add_argument("--tag", default="", help="a suffix for the replay's file")
    rp.add_argument("--boundary", choices=("declared", "none", "pairs"), default="declared",
                    help="none: the model's boundary not declared to the search; pairs: each same-unit pair's A -> outside and outside -> B left open, one search each")
    rp.add_argument("--mode", choices=("ergostat", "sdlab", "sdlab-all"), default="ergostat",
                    help="ergostat: as discovery.py and run.py search; sdlab: the same stocks by sdlab's own entry "
                         "point and defaults; sdlab-all: that, every stock in one search")
    ex = sub.add_parser("export")
    ex.add_argument("sim")
    ex.add_argument("out")
    s = sub.add_parser("search")
    s.add_argument("--save", required=True)
    sc = sub.add_parser("score")
    sc.add_argument("dir")
    rs = sub.add_parser("research")
    rs.add_argument("dir")
    rs.add_argument("--which", type=int, default=-1, help="which kept search (default the last)")
    rs.add_argument("--stocks", default=None)
    rs.add_argument("--inputs", default=None)
    rs.add_argument("--no-boundary", action="store_true")
    rs.add_argument("--budget", type=float, default=100.0)
    a = ap.parse_args()
    return {"plan": plan, "live": live, "search": search, "score": score, "research": research,
            "export": export, "replay": replay}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
