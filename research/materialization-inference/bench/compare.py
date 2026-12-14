"""Every modelling method on the same datasets, at the same wall-clock budget and seed, in one table. See README.md
(*Comparing the methods*).

    uv run python compare.py run   [--methods all|NAME,...] [--suites tuning,heldout] [--only NAME,...] [--size small]
                                   [--budget 120] [--seeds 0] [--conditions names,blind] [--splits all,time]
                                   [--out compare.jsonl] [--retry] [--grace 1.5] [--slack 60]
    python3 compare.py table       [--out compare.jsonl] [--by method|dataset] [--markdown]
    python3 compare.py methods     the methods it knows

A *method* is modelling2 (``methods.modelling2``, ergostat's own inference, which takes no budget) or the ``run`` of a
``methods_X.py`` whose template ``modelling_X`` ships with ergostat (the 22 of uses.MODELLINGS), or any
``MODULE:FUNC``. Each is called with ``budget_s``, ``seed``, ``log`` and ``curve`` where its signature takes them.

A *unit* is one method on one dataset under one condition (names or blind) and one split (all or time) at one seed and
budget. Each unit runs in its own process (``PYTHONHASHSEED=0``, ``ERGOSTAT_HOME`` a temporary folder: never
~/.ergostat), killed at ``budget * grace + slack`` seconds (a method that overruns its budget, or modelling2 which has
none, is recorded as ``timeout``). Each finished unit is one JSON line appended to ``--out`` at once, so a stopped run
is resumed by running the same command again: the units already in the file are skipped (``--retry`` runs the ones
that timed out or failed again). The dev record (the owner's) is never run here.

**Proposed changes.** A method whose module sets ``CHANGES`` (a dict) after a run reports what its change pipeline did:
``{"proposed", "simulated", "dry_run", "verified", "reverted"}``, each a count (proposed: changes it would make to the
model; simulated: passed the simulation on the record; dry_run: passed the dry run; verified: written and still
better when scored again later; reverted: written and taken back). The table shows them once any method reports them.

**Dynamics.** On a dynamics dataset (``dyngen.py``: ``--suites dyn-tuning,dyn-heldout``), a method whose module sets
``DYNAMICS`` after a run (``dynscore.py``'s format: stocks, flows, loops, a predictor) has it scored against the
dataset's ``dynamics.json``, the held-out cut at the time split's (the whole-record split is scored on the same bins,
in-sample). The table's dynamics columns (``dynscore.COLS``) appear once any run has them; a method that gives no
dynamics shows ``-`` there.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

import bench  # noqa: E402
import dynscore  # noqa: E402
import scorer  # noqa: E402

CURVE_POINTS = 100            # a unit's anytime curve is kept to this many points (the first, the last, evenly between)
CHANGE_KEYS = ("proposed", "simulated", "dry_run", "verified", "reverted")


# --- the methods ------------------------------------------------------------------------------------------------

def known_methods() -> list[str]:
    """modelling2, then every methods_X.py whose template modelling_X ships with ergostat, by name."""
    shipped = {p.name for p in (REPO / "ergostat" / "library" / "templates").iterdir() if p.is_dir()}
    out = ["modelling2"]
    for f in sorted(HERE.glob("methods_*.py")):
        x = f.stem[len("methods_"):]
        if f"modelling_{x}" in shipped:
            out.append(x)
    return out


def resolve(name: str):
    """A method's name to (module, function)."""
    if name == "modelling2":
        import methods
        return methods, methods.modelling2
    if ":" in name:
        mod, fn = name.split(":", 1)
    else:
        mod, fn = f"methods_{name}", "run"
    m = importlib.import_module(mod)
    return m, getattr(m, fn)


def point(p) -> dict:
    """One anytime-curve point, as the methods give it (a tuple ``(seconds, evaluations, best)`` or a dict), as a dict."""
    if isinstance(p, dict):
        return {k: p.get(k) for k in ("seconds", "evaluations", "best")}
    p = list(p) + [None] * 3
    return {"seconds": p[0], "evaluations": p[1], "best": p[2]}


def thin(points: list, n: int = CURVE_POINTS) -> list:
    if len(points) <= n:
        return points
    step = (len(points) - 1) / (n - 1)
    return [points[round(i * step)] for i in range(n)]


def t90(curve: list) -> float | None:
    """The seconds until the curve's best had made 90% of the way from its first value to its last (either direction:
    some methods' best is bits, lower is better, others' a score), None for a curve with no movement."""
    pts = [p for p in curve if isinstance(p.get("best"), (int, float)) and isinstance(p.get("seconds"), (int, float))]
    if len(pts) < 2:
        return None
    b0, b1 = pts[0]["best"], pts[-1]["best"]
    if b1 == b0:
        return None
    for p in pts:
        if abs(p["best"] - b0) >= 0.9 * abs(b1 - b0):
            return p["seconds"]
    return pts[-1]["seconds"]


# --- one unit, in its own process --------------------------------------------------------------------------------

def one(a) -> None:
    """Run one unit and write its row to ``a.result``."""
    d = Path(a.dataset_dir)
    events, truth, key = bench.load(d)
    if a.condition == "blind":
        import blind as bl
        b = bl.Blind(values=True)
        events, key = [b.event(e) for e in events], b.key(key)
    if a.split == "time":
        cut = int(len(events) * bench.CUT)
        train, apply_to = events[:cut], events[cut:]
    else:
        train, apply_to = events, events
    scored = {e["id"]: truth[e["id"]] for e in apply_to if e["id"] in truth}
    mod, fn = resolve(a.method)
    if hasattr(mod, "CHANGES"):
        mod.CHANGES = None
    if hasattr(mod, "DYNAMICS"):
        mod.DYNAMICS = None
    params = inspect.signature(fn).parameters
    curve: list = []
    kw = {}
    if "budget_s" in params:
        kw["budget_s"] = a.budget
    if "seed" in params:
        kw["seed"] = a.seed
    if "log" in params:
        kw["log"] = lambda m: print("   " + str(m), file=sys.stderr, flush=True)
    if "curve" in params:
        kw["curve"] = lambda *p: curve.append(point(p[0] if len(p) == 1 else p))
    t0 = time.perf_counter()
    got = fn(train, None if a.split == "all" else apply_to, **kw)
    secs = time.perf_counter() - t0
    res = scorer.score(scored, got, key)
    if not curve and isinstance(getattr(fn, "curve", None), list):      # (a method that keeps its last run's curve)
        curve = [point(p) for p in fn.curve]
    read = len(train) + (len(apply_to) if a.split == "time" else 0)
    changes = getattr(mod, "CHANGES", None)
    dyn = None                                       # a dynamics dataset (dyngen.py): the method's DYNAMICS scored
    if (d / "dynamics.json").exists():
        cut_time = float(events[max(0, int(len(events) * bench.CUT) - 1)]["time"])
        dyn = dynscore.score(json.loads((d / "dynamics.json").read_text()), getattr(mod, "DYNAMICS", None),
                             cut_time)["summary"]
    row = {"status": "ok", "seconds": round(secs, 2), "us_per_event": round(1e6 * secs / max(1, read), 1),
           "budgeted": "budget_s" in params, "summary": res["summary"], "curve": thin(curve), "t90": t90(curve),
           "changes": {k: int(changes.get(k) or 0) for k in CHANGE_KEYS} if isinstance(changes, dict) else None,
           "dynamics": dyn}
    Path(a.result).write_text(json.dumps(row, default=str))


# --- the run -----------------------------------------------------------------------------------------------------

def unit_key(r: dict) -> tuple:
    return (r["method"], r["dataset"], r["condition"], r["split"], r["seed"], r["budget"], r["size"])


def done(out: Path, retry: bool) -> set:
    got = set()
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("status") == "ok" or not retry:
                    got.add(unit_key(r))
    return got


def units(a) -> list[dict]:
    methods = known_methods() if a.methods == "all" else a.methods.split(",")
    only = set(a.only.split(",")) if a.only else None
    sets = []
    for s in a.suites.split(","):
        for kind, case, seed in bench.datasets(s):                 # (never dev: no suite holds it)
            name = bench.ds_name(kind, case, seed)
            if only and name not in only and case not in only:
                continue
            sets.append((s, kind, case, seed, name))
    out = []
    for s, kind, case, dseed, name in sets:          # dataset-major: a dataset's units together, every method on it
        for cond in a.conditions.split(","):
            for split in a.splits.split(","):
                for seed in (int(x) for x in a.seeds.split(",")):
                    for m in methods:
                        out.append({"method": m, "suite": s, "dataset": name, "kind": kind, "case": case,
                                    "data_seed": dseed, "condition": cond, "split": split, "seed": seed,
                                    "budget": a.budget, "size": a.size})
    return out


def run(a) -> None:
    out = Path(a.out)
    skip = done(out, a.retry)
    todo = [u for u in units(a) if unit_key(u) not in skip]
    print(f"{len(todo)} units to run ({len(skip)} already in {out})", file=sys.stderr)
    limit = a.budget * a.grace + a.slack
    with tempfile.TemporaryDirectory(prefix="projcompare-") as tmp:
        home = Path(tmp) / "home"
        home.mkdir()
        env = {**os.environ, "PYTHONHASHSEED": "0", "ERGOSTAT_HOME": str(home)}
        for i, u in enumerate(todo, 1):
            d = bench.make_one(Path(a.data), a.size, u["kind"], u["case"], u["data_seed"])
            res = Path(tmp) / "result.json"
            res.unlink(missing_ok=True)
            cmd = [sys.executable, str(HERE / "compare.py"), "one", "--method", u["method"], "--dataset-dir", str(d),
                   "--condition", u["condition"], "--split", u["split"], "--seed", str(u["seed"]),
                   "--budget", str(a.budget), "--result", str(res)]
            t0 = time.perf_counter()
            err = ""
            try:
                p = subprocess.run(cmd, env=env, cwd=str(HERE), timeout=limit, stdout=subprocess.DEVNULL,
                                   stderr=None if a.verbose else subprocess.PIPE, text=True)
                if p.returncode == 0 and res.exists():
                    row = json.loads(res.read_text())
                else:
                    err = (p.stderr or "")[-2000:]
                    row = {"status": "error", "error": err}
            except subprocess.TimeoutExpired:
                row = {"status": "timeout"}
            row = {**u, **row, "wall": round(time.perf_counter() - t0, 2), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            with open(out, "a") as fh:
                fh.write(json.dumps(row, default=str) + "\n")
            s = row.get("summary") or {}
            print(f"[{i}/{len(todo)}] {u['method']:22} {u['dataset']:15} {u['condition']:5} {u['split']:4} "
                  f"{row['status']:7} {row['wall']:7.1f}s" + (f"  types R {s['types_R']:.2f} ev F1 {s['ev_F1']:.2f}"
                                                                 if s else ""), file=sys.stderr, flush=True)
            if err and not a.verbose:
                print("   " + err.strip().splitlines()[-1], file=sys.stderr)
    print(table(load_rows(out), a.by, a.markdown))


# --- the table ---------------------------------------------------------------------------------------------------

def load_rows(out: Path) -> list[dict]:
    """The rows of the file, the last one of each unit (a unit run again with --retry replaces its earlier row)."""
    rows: dict = {}
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                rows[unit_key(r)] = r
    return list(rows.values())


COLS = ("method", "runs", "ok", "timeout", "error", "types R", "types P", "key", "ev F1", "states", "finish", "us/ev",
        "budget used", "t90 s", "curve", "proposed", "simulated", "dry run", "verified", "reverted")


def aggregate(rows: list[dict]) -> list:
    ok = [r for r in rows if r.get("status") == "ok"]
    n = len(ok)
    mean = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731

    def share(a: str, b: str):
        tot = sum(r["summary"][b] for r in ok)
        return sum(r["summary"][a] for r in ok) / tot if tot else None
    t9 = [r["t90"] for r in ok if r.get("t90") is not None]
    budgeted = [r for r in ok if r.get("budgeted")]
    ch = [r["changes"] for r in ok if r.get("changes")]
    return [len(rows), n, sum(r.get("status") == "timeout" for r in rows), sum(r.get("status") == "error" for r in rows),
            mean([r["summary"]["types_R"] for r in ok]), mean([r["summary"]["types_P"] for r in ok]),
            share("key_ok", "true_types"), mean([r["summary"]["ev_F1"] for r in ok]), share("states_ok", "true_types"),
            share("finished_ok", "finished_of"), mean([r["us_per_event"] for r in ok]),
            mean([r["seconds"] / r["budget"] for r in budgeted]), mean(t9),
            f"{sum(bool(r.get('curve')) for r in ok)}/{n}",
            *([sum(c[k] for c in ch) for k in CHANGE_KEYS] if ch else ["-"] * len(CHANGE_KEYS))]


def table(rows: list[dict], by: str = "method", markdown: bool = False) -> str:
    """One line per method (types R, types P, ev F1 and us/ev are means over its runs; key, states and finish are
    shares of the true types, or of those that finish, summed over its runs), or per method and dataset."""
    groups: dict = {}
    for r in rows:
        g = (r["method"],) if by == "method" else (r["method"], r["dataset"])
        groups.setdefault(g, []).append(r)
    order = {m: i for i, m in enumerate(known_methods())}
    cols = COLS if by == "method" else ("method", "dataset", *COLS[1:])
    body = []
    for g in sorted(groups, key=lambda g: (order.get(g[0], len(order)), g)):
        body.append([*g, *aggregate(groups[g])])
    have_changes = any(x[-1] != "-" for x in body)
    if not have_changes:
        cols = cols[:-len(CHANGE_KEYS)]
        body = [x[:-len(CHANGE_KEYS)] for x in body]
    if any(r.get("dynamics") for r in rows):          # the dynamics columns, once any run has them ("-": no dynamics)
        cols = (*cols, *dynscore.COLS)
        body = [x + dynscore.mean_cells([r.get("dynamics") for r in groups[g] if r.get("status") == "ok"])
                for g, x in zip(sorted(groups, key=lambda g: (order.get(g[0], len(order)), g)), body)]

    def cell(v):
        if v is None:
            return "-"
        if isinstance(v, float):
            return f"{v:.0f}" if abs(v) >= 100 else f"{v:.2f}"
        return str(v)
    cells = [[cell(v) for v in x] for x in body]
    keys = 2 if by != "method" else 1
    if markdown:
        lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" if i < keys else "---:" for i in range(len(cols))) + "|"]
        lines += ["| " + " | ".join(x) + " |" for x in cells]
        return "\n".join(lines)
    w = [max([len(c)] + [len(x[i]) for x in cells]) for i, c in enumerate(cols)]
    fmt = lambda xs: "  ".join(v.ljust(w[i]) if i < keys else v.rjust(w[i]) for i, v in enumerate(xs))  # noqa: E731
    return "\n".join([fmt(cols)] + [fmt(x) for x in cells])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "table", "methods", "one"])
    ap.add_argument("--methods", default="all")
    ap.add_argument("--suites", default="tuning,heldout")
    ap.add_argument("--only", help="dataset names or cases, comma-separated (single, mix-101, aws)")
    ap.add_argument("--size", default="small", choices=list(bench.SIZES))
    ap.add_argument("--budget", type=float, default=120.0, help="wall-clock seconds each method gets on each unit")
    ap.add_argument("--seeds", default="0", help="the methods' seeds, comma-separated: every method gets each")
    ap.add_argument("--conditions", default="names,blind")
    ap.add_argument("--splits", default="all,time")
    ap.add_argument("--grace", type=float, default=1.5, help="a unit is killed at budget * grace + slack seconds")
    ap.add_argument("--slack", type=float, default=60.0)
    ap.add_argument("--retry", action="store_true", help="run the units that timed out or failed again")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--out", default=str(HERE / "data" / "compare.jsonl"))
    ap.add_argument("--by", default="method", choices=["method", "dataset"])
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--verbose", action="store_true", help="the methods' log on stderr")
    # (one unit, in its own process: what `run` starts)
    ap.add_argument("--method")
    ap.add_argument("--dataset-dir")
    ap.add_argument("--condition")
    ap.add_argument("--split")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--result")
    a = ap.parse_args()
    if a.command == "methods":
        print("\n".join(known_methods()))
    elif a.command == "one":
        one(a)
    elif a.command == "table":
        print(table(load_rows(Path(a.out)), a.by, a.markdown))
    else:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        run(a)


if __name__ == "__main__":
    main()
