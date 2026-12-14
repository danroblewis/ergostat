"""The joint structure search's cost against the record's size (stage 3, docs/proposals/joint-structure-search.md section 16): on
dyngen's cases at 5k, 20k and 50k events, the search's start built and scored, then 4 steps of the default scheduler,
each judged move's seconds, split into dynamics moves (re-scored by their cone) and materialization changes (stage 1's layers
built again): one JSON line a size. In the container:

    scripts/in_container.sh sh -c 'cd research/materialization-inference/bench && uv run python dyncost.py workqueue,inventory'
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import bench  # noqa: E402
import dyngen  # noqa: E402
import methods  # noqa: E402

from ergostat.numbers.dyninfer.search import schedule, system  # noqa: E402

PROJ = ("add a proj", "re-key", "split a proj", "merge proj", "merge two", "aggregate", "remove a proj")
for case in sys.argv[1].split(","):
    for n in (5000, 20000, 50000):
        d = Path(f"/tmp/dyncost/{case}-{n}")
        if not (d / "events.jsonl").exists():
            dyngen.write(case, 101, d, n)
        events, _, _ = bench.load(d)
        cut_i = max(0, int(len(events) * bench.CUT) - 1)
        train = events[:cut_i + 1]
        projs = methods.modelling2(train, events)
        t = time.perf_counter()
        ctx = system.Context(events, projs, float(events[cut_i]["time"]))
        t_ctx = time.perf_counter() - t
        t = time.perf_counter()
        ctx.score(ctx.system([]))
        t_base = time.perf_counter() - t
        a = schedule.Anneal(ctx, temperature=0.0, max_steps=4)
        got = a.run()
        dyn = [h["seconds"] for h in a.history if "seconds" in h and not h["kind"].startswith(PROJ)]
        prj = [h["seconds"] for h in a.history if "seconds" in h and h["kind"].startswith(PROJ)]
        n_tr = len(train)
        row = {"case": case, "events": len(events), "train": n_tr, "ctx_s": round(t_ctx, 2), "base_s": round(t_base, 2),
               "steps": len(a.steps), "step_s": [s["seconds"] for s in a.steps], "judged": [s["judged"] for s in a.steps],
               "dyn_move_ms": round(1000 * sum(dyn) / max(1, len(dyn)), 1),
               "proj_move_ms": round(1000 * sum(prj) / max(1, len(prj)), 1), "n_dyn": len(dyn), "n_proj": len(prj),
               "us_ev_step": round(1e6 * (sum(s["seconds"] for s in a.steps) / max(1, len(a.steps))) / n_tr, 1),
               "us_ev_dyn_move": round(1e6 * (sum(dyn) / max(1, len(dyn))) / n_tr, 2),
               "us_ev_proj_move": round(1e6 * (sum(prj) / max(1, len(prj))) / n_tr, 2), "converged": got["converged"]}
        print(json.dumps(row), flush=True)
