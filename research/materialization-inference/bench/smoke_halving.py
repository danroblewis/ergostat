"""A short smoke of methods_halving against modelling2 on a few small synthetic cases, with the anytime curve.

    uv run python smoke_halving.py [--only composite3,numeric] [--budget 60] [--seed 1]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bench  # noqa: E402
import methods  # noqa: E402
import methods_halving  # noqa: E402
import scorer  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="composite3")
    ap.add_argument("--budget", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rows = []
    for case in a.only.split(","):
        d = bench.make_one(Path(bench.HERE / "data"), "small", "syn", case, 101)
        events, truth, key = bench.load(d)
        for name, fn in (("modelling2", lambda e: methods.modelling2(e)),
                         ("halving", lambda e: methods_halving.run(
                             e, budget_s=a.budget, seed=a.seed, log=lambda m: print("   " + m, file=sys.stderr),
                             curve=lambda s, n, b: print(f"   curve {s:7.2f}s {n:3d} trials best {b}", file=sys.stderr)))):
            t0 = time.perf_counter()
            got = fn(events)
            secs = time.perf_counter() - t0
            res = scorer.score({e["id"]: truth[e["id"]] for e in events if e["id"] in truth}, got, key)
            rows.append(scorer.row(f"{case}/{name}", "names", "all", res["summary"], 1e6 * secs / len(events)))
    print(scorer.table(rows))


if __name__ == "__main__":
    main()
