"""The dynamics bench: the scorer checked against the answer key, and the layered baseline's stage 2 scored, on the
dynamics datasets (``dyngen.py``). See README.md (*Dynamics*).

    python3 dynbench.py selfcheck [--suite dyn-tuning] [--size small]     the answer key as a method: all 1.0
    python3 dynbench.py baseline  [--suite dyn-tuning] [--size small] [--conditions names,blind] [--splits all,time]
                                  [--markdown] [--detail]

``baseline`` runs four rows on each dataset, none of which needs a budget:

- ``persistence``: the true stocks themselves, read off the answer key's materializations and quantities, no flows, no
  loops, predicting that nothing changes (skill 0 by construction: the floor every layer must beat);
- ``stage2-true``: ``dynbase.on_true_materializations``: modelling_least_squares stage 2 (``lsqdynamics``) given the answer
  key's materializations: each true materialization's states as stocks, transitions as flows, laws fitted on the training events.
  What stage 2 reaches with perfect materializations;
- ``dyninfer-true``: the layered baseline of the joint structure search (stage 1, ``ergostat/numbers/dyninfer``) given
  the answer key's materializations: its stocks of states and quantities, flows, loops and cascades, and its predictor;
- ``oracle``: the answer key itself (``dynscore.oracle``), the ceiling.

The layered baseline on inferred materializations (modelling_least_squares with its stage 2) runs through compare.py:
``uv run python compare.py run --methods least_squares --suites dyn-tuning``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bench  # noqa: E402
import blind as bl  # noqa: E402
import dynbase  # noqa: E402
import dynscore  # noqa: E402


def persistence(truth_dyn: dict) -> dict:
    o = dynscore.oracle(truth_dyn)
    t0, step = truth_dyn["t0"], truth_dyn["step"]

    def predict(t_end, h, st):
        b = round((t_end - t0) / step) - 1
        return {s: [x["levels"][b]] * h for s, x in truth_dyn["stocks"].items()}
    return {"stocks": o["stocks"], "flows": {}, "loops": {}, "predict": predict}


def dyninfer_true(events: list[dict], truth: dict, cut: float | None) -> dict:
    """Stage 1 (``ergostat/numbers/dyninfer``) given the answer key's materializations: what the layered baseline reaches
    with perfect materializations, so its dynamics errors are told apart from modelling2's materialization errors."""
    if str(dynbase.REPO) not in sys.path:
        sys.path.insert(0, str(dynbase.REPO))
    from ergostat.numbers import dyninfer
    return dyninfer.bench(dyninfer.infer(events, dynbase.true_materializations(events, truth), cut))


def rows(a) -> list:
    out = []
    for kind, case, seed in bench.datasets(a.suite):
        d = bench.make_one(Path(a.data), a.size, kind, case, seed)
        events, truth, key = bench.load(d)
        td = json.loads((d / "dynamics.json").read_text())
        cut_i = max(0, int(len(events) * bench.CUT) - 1)
        cut_time = float(events[cut_i]["time"])
        for cond in a.conditions.split(","):
            evs = events
            if cond == "blind":
                b = bl.Blind(values=True)
                evs = [b.event(e) for e in events]
            for split in a.splits.split(","):
                fit_cut = cut_time if split == "time" else None
                for name, got in (("persistence", lambda: persistence(td)),
                                  ("stage2-true", lambda: dynbase.on_true_materializations(evs, truth, fit_cut)),
                                  ("dyninfer-true", lambda: dyninfer_true(evs, truth, fit_cut)),
                                  ("oracle", lambda: dynscore.oracle(td))):
                    if a.only_method and name not in a.only_method.split(","):
                        continue
                    res = dynscore.score(td, got(), cut_time)
                    out.append({"method": name, "dataset": bench.ds_name(kind, case, seed), "condition": cond,
                                "split": split, **res})
    return out


def table(rs: list, markdown: bool) -> str:
    cols = ("method", "dataset", "names", "split", *dynscore.COLS)

    def cell(v):
        if v is None:
            return "-"
        if isinstance(v, float):
            return f"{v:.2f}"
        return str(v)
    body = [[r["method"], r["dataset"], r["condition"], r["split"], *map(cell, dynscore.cells(r["summary"]))]
            for r in rs]
    if markdown:
        return "\n".join(["| " + " | ".join(cols) + " |", "|" + "|".join("---" if i < 4 else "---:" for i in range(len(cols))) + "|"]
                         + ["| " + " | ".join(x) + " |" for x in body])
    w = [max([len(c)] + [len(x[i]) for x in body]) for i, c in enumerate(cols)]
    return "\n".join("  ".join(v.ljust(w[i]) if i < 4 else v.rjust(w[i]) for i, v in enumerate(x)) for x in [list(cols)] + body)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["selfcheck", "baseline"])
    ap.add_argument("--suite", default="dyn-tuning", choices=["dyn-tuning", "dyn-heldout"])
    ap.add_argument("--size", default="small", choices=list(bench.SIZES))
    ap.add_argument("--conditions", default="names,blind")
    ap.add_argument("--splits", default="all,time")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--only-method", dest="only", default=None, help="these rows only (comma-separated)")
    a = ap.parse_args()
    a.only_method = "oracle" if a.command == "selfcheck" else a.only
    rs = rows(a)
    print(table(rs, a.markdown))
    if a.detail:
        for r in rs:
            print(f"\n{r['method']} {r['dataset']} {r['condition']} {r['split']}: {json.dumps(r['detail'], default=str)}")
    if a.command == "selfcheck":
        bad = [r for r in rs if not all(r["summary"][k] == 1.0 for k in
                                        ("stocks_P", "stocks_R", "flows_P", "flows_R", "loops_P", "loops_R", "sign_ok",
                                         "lag_ok", "skill_1", "skill_h"))
               or r["summary"]["conserv"] not in (0, 0.0) or r["summary"]["depth_found"] != r["summary"]["depth_true"]
               or r["summary"]["cascades_found"] != r["summary"]["cascades_true"] or r["summary"]["decoy_used"]
               or r["summary"]["dormant_kept"] != r["summary"]["dormant_true"]]
        print(f"\noracle: {len(rs) - len(bad)} of {len(rs)} runs perfect"
              + (f"; not: {[(r['dataset'], r['condition'], r['split']) for r in bad]}" if bad else ""))


if __name__ == "__main__":
    main()
