"""The dynamics bench (research/projection-inference/bench: dyngen.py, dynscore.py): every case's truth conserves, the
answer key scores perfect, a decoy is correlated but never a stock, persistence scores no skill, matching ignores
names, and compare.py's table shows the dynamics columns only when a run has them."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "research" / "projection-inference" / "bench"
sys.path.insert(0, str(BENCH))

import bench  # noqa: E402
import compare  # noqa: E402
import dyngen  # noqa: E402
import dynscore  # noqa: E402


@pytest.fixture(scope="module", params=list(dyngen.CASES))
def case(request):
    recs, key, dyn = dyngen.make(request.param, 7, 2500)
    return request.param, recs, key, dyn


def test_truth_conserves_and_the_key_scores_perfect(case):
    name, recs, key, dyn = case
    assert recs and key["types"] and dyn["stocks"] and dyn["flows"] and dyn["loops"] and dyn["decoys"]
    assert any(f["kind"] == "disturbance" for f in dyn["flows"].values())
    for s, x in dyn["stocks"].items():
        assert min(x["levels"]) >= 0, s
    s = dynscore.score(dyn, dynscore.oracle(dyn))["summary"]
    for k in ("stocks_P", "stocks_R", "flows_P", "flows_R", "loops_P", "loops_R", "sign_ok", "lag_ok", "skill_1"):
        assert s[k] == 1.0, (name, k, s[k])
    assert s["conserv"] == 0.0 and s["depth_found"] == s["depth_true"] and s["decoy_used"] == 0
    if name != "workqueue":
        assert dyn["cascades"] and dyn["depth"] == 2


def test_a_decoy_is_correlated_but_matches_no_stock(case):
    _, _, _, dyn = case
    for d in dyn["decoys"].values():
        rs = [abs(dynscore.corr(d["levels"], x["levels"])) for x in dyn["stocks"].values()]
        assert max(rs) < dynscore.STOCK_R
    decoy = next(iter(dyn["decoys"]))
    t0, step = dyn["t0"], dyn["step"]
    got = {"stocks": {"d": {"levels": [[t0 + (b + 0.5) * step, v] for b, v in
                                       enumerate(dyn["decoys"][decoy]["levels"]) if v is not None]}},
           "flows": {"f": {"from": None, "to": "d", "moves": []}}}
    s = dynscore.score(dyn, got)
    assert s["detail"]["to_decoy"] == {"d": decoy} and s["summary"]["decoy_used"] == 1
    assert s["summary"]["stocks_found"] == 0


def test_names_are_never_compared(case):
    _, _, _, dyn = case
    o = dynscore.oracle(dyn)
    ren = {s: f"x{i}" for i, s in enumerate(o["stocks"])}
    flip = lambda v: ren.get(v, v)  # noqa: E731
    got = {"stocks": {ren[s]: x for s, x in o["stocks"].items()},
           "flows": {f"y{f}": {**x, "from": flip(x["from"]), "to": flip(x["to"])} for f, x in o["flows"].items()}}
    s = dynscore.score(dyn, got)["summary"]
    assert s["stocks_R"] == 1.0 and s["flows_R"] == 1.0


def test_persistence_has_no_skill(case):
    _, _, _, dyn = case
    o = dynscore.oracle(dyn)
    t0, step = dyn["t0"], dyn["step"]

    def hold(t_end, h, st):
        b = round((t_end - t0) / step) - 1
        return {s: [x["levels"][b]] * h for s, x in dyn["stocks"].items()}
    s = dynscore.score(dyn, {"stocks": o["stocks"], "predict": hold})["summary"]
    assert s["skill_1"] == 0.0 and s["skill_h"] == 0.0


def test_dynamics_suites_apart_and_the_table_columns():
    assert all(k == "dyn" for k, _, _ in bench.datasets("dyn-tuning"))
    assert all(k != "dyn" for k, _, _ in bench.datasets("all"))
    summ = {"types_R": 1.0, "types_P": 1.0, "key_ok": 1, "true_types": 1, "ev_F1": 1.0, "states_ok": 1,
            "finished_ok": 1, "finished_of": 1}
    row = {"method": "m", "dataset": "d", "status": "ok", "summary": summ, "us_per_event": 1.0, "seconds": 1,
           "budget": 1, "budgeted": False, "t90": None, "curve": [], "changes": None}
    plain = compare.table([dict(row)])
    assert "stocks P" not in plain
    with_dyn = compare.table([dict(row, dynamics={**{k: 1.0 for k in ("stocks_P", "stocks_R", "flows_P", "flows_R",
                                                                       "conserv", "loops_P", "loops_R", "sign_ok",
                                                                       "lag_ok", "skill_1", "skill_h")},
                                                  "clouds_inferred": 1, "clouds_true": 1, "cascades_found": 0,
                                                  "cascades_true": 0, "depth_found": 1, "depth_true": 1,
                                                  "decoy_used": 0})])
    assert "stocks P" in with_dyn and "skill h" in with_dyn
