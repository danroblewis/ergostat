"""A short smoke of the online linear classifiers against modelling2 on one or two synthetic cases (names, the whole
record), each at the same budget: the scorer's types R/P and ev F1, the checks, and the anytime curve's last point.

    uv run python smoke_linear.py --cases mix --budget 90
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
import methods_passive_aggressive  # noqa: E402
import methods_perceptron  # noqa: E402
import scorer  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="mix")
    ap.add_argument("--seed", type=int, default=101)
    ap.add_argument("--budget", type=float, default=90.0)
    ap.add_argument("--methods", default="modelling2,perceptron,pa")
    a = ap.parse_args()
    for case in a.cases.split(","):
        d = bench.make_one(HERE / "data", "small", "syn", case, a.seed)
        events, truth, key = bench.load(d)
        for name in a.methods.split(","):
            pts = []
            log = lambda m: print("   " + m, file=sys.stderr)  # noqa: E731
            t0 = time.perf_counter()
            if name == "modelling2":
                got = methods.modelling2(events, log=log)
            else:
                fn = methods_perceptron.run if name == "perceptron" else methods_passive_aggressive.run
                got = fn(events, budget_s=a.budget, seed=1, log=log, curve=lambda *p: pts.append(p))
            secs = time.perf_counter() - t0
            res = scorer.score(truth, got, key)
            r = scorer.row(f"{case}-{a.seed}", name, "all", res["summary"], 1e6 * secs / len(events))
            print(scorer.table([r]).splitlines()[1], f" {secs:.1f}s", f"curve last {pts[-1] if pts else None}",
                  flush=True)


if __name__ == "__main__":
    main()
