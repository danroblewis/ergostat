"""The dynamics bench (research/materialization-inference/bench: dyngen.py, dynscore.py): every case's truth conserves, the
answer key scores perfect, a decoy is correlated but never a stock, persistence scores no skill, matching ignores
names, and compare.py's table shows the dynamics columns only when a run has them. The traps are what they say: the
wrong root (requests most of the record, customers the system), a dormant backlog (kept at no cost, and reported), a
pool held full, and a sensor read several bins late; every case has three seeds or more in each suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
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
    assert s["dormant_kept"] == s["dormant_true"]
    if name in ("autoscale", "inventory"):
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


def _make(case):
    return dyngen.make(case, 7, 2500)


def test_three_seeds_a_case_in_each_suite():
    for suite in ("dyn-tuning", "dyn-heldout"):
        seeds = {}
        for _, c, seed in bench.datasets(suite):
            seeds.setdefault(c, set()).add(seed)
        assert set(seeds) == set(dyngen.CASES)
        assert all(len(v) >= 3 for v in seeds.values()), (suite, seeds)
    assert not {s for *_, s in bench.datasets("dyn-tuning")} & {s for *_, s in bench.datasets("dyn-heldout")}


def test_wrong_root_requests_are_the_record_customers_the_system():
    recs, key, dyn = _make("accounts")
    req = [r for r in recs if r[1] == "api" and r[2].startswith("request.")]
    assert len(req) / len(recs) > 0.75
    types = {t.split(":")[1] for t in key["types"]}
    assert types == {"request", "customer"}
    # every true stock is of customers, none of requests (served in a second: only the cloud)
    assert {x["of"]["type"].split(":")[1] for x in dyn["stocks"].values()} == {"customer"}
    assert any(x["of"]["type"].endswith(":request") for x in dyn["sinks"].values())
    # customers have no event family of their own: every event about one is a request event
    about = [r for r in recs if any(o[0].endswith(":customer") for o in r[4])]
    assert about and all(r[2].startswith("request.") for r in about)
    assert dyn["loops"]["onboarding"]["sensor"] == "trial"


def test_dormant_backlog_kept_at_no_cost_and_reported():
    _, _, dyn = _make("fulfil")
    dormant = [s for s, x in dyn["stocks"].items() if x.get("dormant")]
    assert dormant == ["held"] and dyn["failures"] and dyn["loops"]["retry"].get("dormant")
    lv = dyn["stocks"]["held"]["levels"]
    assert sum(1 for v in lv if v == 0) / len(lv) > 0.9 and max(lv) > 10
    nz = [b for b, v in enumerate(lv) if v]
    assert nz[-1] < 0.6 * dyn["bins"]                    # the outage is over before the cut: nothing to predict after it
    o = dynscore.oracle(dyn)
    t0, step = dyn["t0"], dyn["step"]

    def hold(t_end, h, st):
        b = round((t_end - t0) / step) - 1
        return {s: [x["levels"][b]] * h for s, x in dyn["stocks"].items()}
    kept = dynscore.score(dyn, {"stocks": o["stocks"], "predict": o["predict"]})["summary"]
    dropped = dynscore.score(dyn, {"stocks": {s: x for s, x in o["stocks"].items() if s != "held"},
                                   "predict": o["predict"]})["summary"]
    assert (kept["dormant_kept"], kept["dormant_true"]) == (1, 1)
    assert (dropped["dormant_kept"], dropped["dormant_true"]) == (0, 1)
    assert kept["stocks_P"] == dropped["stocks_P"] == 1.0 and kept["stocks_R"] > dropped["stocks_R"]
    assert kept["skill_1"] == dropped["skill_1"] == 1.0 and kept["skill_h"] == dropped["skill_h"]
    p_kept = dynscore.score(dyn, {"stocks": o["stocks"], "predict": hold})["summary"]
    assert p_kept["skill_1"] == 0.0                        # keeping it adds nothing to predict, and charges nothing
    assert dynscore.cells(kept)[dynscore.COLS.index("dormant")] == "1/1"


def test_pool_held_full_barely_moves_while_its_flows_are_large():
    _, _, dyn = _make("farm")
    lim = dyn["loops"]["dispatcher"]["setpoint"]
    lv = dyn["stocks"]["rendering"]["levels"][12:]           # past the first hour's fill
    mean = sum(lv) / len(lv)
    sd = (sum((v - mean) ** 2 for v in lv) / len(lv)) ** 0.5
    through = sum(dyn["flows"]["admit"]["counts"]) / dyn["bins"]
    assert max(lv) <= lim and mean > 0.8 * lim
    assert sd < 0.15 * mean and through > 1.0


def test_sensor_read_several_bins_late():
    recs, _, dyn = _make("lagged")
    lp = dyn["loops"]["scaler"]
    assert lp["sensor_delay_s"] >= 4 * dyn["step"] and lp["lag_s"] > lp["sensor_delay_s"]
    times = [(b + 1) * dyn["step"] for b in range(dyn["bins"])]
    reading = dynscore.held([[r[0], r[3]["value"]] for r in recs if r[2] == "queue.depth"], times)
    w = dyn["stocks"]["waiting"]["levels"]
    best = max(range(12), key=lambda k: dynscore.corr(reading[k:], w[:len(w) - k]))
    assert best >= lp["sensor_delay_s"] / dyn["step"]      # the reading is the queue as it was, six bins or more ago


def test_points_at_one_moment_hold_the_last():
    # ten orders booked at one instant: the level after it is the last point, not the largest
    pts = [[0.0, 0.0]] + [[5.0, float(v)] for v in range(10, -1, -1)]
    assert dynscore.held(pts, [10.0]) == [0.0]
