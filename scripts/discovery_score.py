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
``research``: a kept request searched again with fewer stocks or other free series (the cheap changes)."""

from __future__ import annotations

import argparse
import json
import math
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
        items = subprocess.run([sys.executable, "-m", "ergostat", "--json", "-C", str(sim), "item", "--projection",
                                "ergostat.discovery", "-n", "200"], cwd=sim, env=env, capture_output=True, text=True)
        (out / "findings.json").write_text(items.stdout or json.dumps({"error": items.stderr}))
        said = [f"== {x}\n{x.read_text(errors='replace')[-20000:]}" for x in sorted(work.rglob("*"))
                if x.is_file() and "structure-finder" in str(x) and x.stat().st_size < 50_000_000]
        (out / "finder.log").write_text("\n".join(said))
        (out / "until").write_text(str(time.time()))
        return 0
    finally:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(30)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            os.killpg(p.pid, signal.SIGKILL)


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
    return {"plan": plan, "live": live, "search": search, "score": score, "research": research}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
