"""The joint score (ergostat/numbers/dyninfer/bits.py, stage 2 of the joint structure search): it ranks the true
structure above the known traps on held-out time (research/materialization-inference/bench/dyntraps.py), and its delta by
the dependency cone is the full re-score's difference exactly. On small records of the dynamics bench's generator."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ergostat.numbers.dyninfer import bits as bt

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import dyngen  # noqa: E402
import dyntraps  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """The truth of a few cases (the answer key's materializations and loops on dyninfer's stocks and flows)."""
    out = {}
    root = tmp_path_factory.mktemp("dyn")
    for case in ("workqueue", "autoscale", "fulfil"):
        d = root / case
        dyngen.write(case, 101, d, 5000 if case == "fulfil" else 3000)    # (held is dormant over the bench's days)
        ds = dyntraps.Dataset(d)
        from ergostat.numbers.dyninfer.record import Record
        step = bt.step_for(Record(ds.events, ds.materializations(ds.rows), ds.cut))
        m = dyntraps.truth_model(ds, ds.rows, step)
        m["materialization_bits"] = ds.materialization_bits(ds.rows, "truth")
        sc = bt.Scorer(m["record"], step)
        out[case] = (ds, m, step, sc, sc.score(m))
    return out


def _full(m, t, step, base):
    return bt.Scorer(m["record"], step).score(t)["total"] - base["total"]


@pytest.mark.slow
def test_delta_by_the_cone_is_the_full_rescore(made):
    for case, (ds, m, step, sc, base) in made.items():
        n = 0
        for kind, label, t in dyntraps.traps(ds, m, step, case):
            t.setdefault("materialization_bits", m["materialization_bits"])
            d = sc.delta(m, t)
            assert d["delta"] == pytest.approx(_full(m, t, step, base), abs=1e-3), (case, kind, label)
            if kind in ("flip a loop's sign", "wrong lag", "remove a loop"):
                assert d["recomputed"] < d["parts"] / 2, (case, kind)       # only the cone is scored again
            n += 1
        assert n >= 10, case


def test_the_truth_beats_its_traps(made):
    ds, m, step, sc, base = made["workqueue"]
    lp = next(iter(m["loops"]))
    waiting = next(s for s in m["stocks"] if s.endswith(":waiting"))
    for t in (dyntraps.drop_stock(m, waiting, step), dyntraps.drop_loop(m, lp, step), dyntraps.flip_sign(m, lp),
              dyntraps.wrong_lag(m, lp, step)):
        assert sc.score(t)["total"] > base["total"]


def test_a_flipped_loop_explains_nothing(made):
    ds, m, step, sc, base = made["workqueue"]
    lp = next(iter(m["loops"]))
    t = dyntraps.flip_sign(m, lp)
    got = sc.score(t)
    gone = dyntraps.drop_loop(m, lp, step)
    # its actions' weights are held to its sign: flipped, the error is never used, so the data cost no less than
    # with no loop at all (and the loop is still charged)
    assert got["data"] >= sc.score(gone)["data"] - 1.0
    assert got["total"] > base["total"]


def test_a_decoy_loop_never_pays(made):
    for case in ("workqueue", "autoscale"):
        ds, m, step, sc, base = made[case]
        for kind, label, t in dyntraps.traps(ds, m, step, case):
            if kind == "add a decoy loop":
                got = sc.score(t)
                assert got["total"] > base["total"], (case, label)
                assert not any(v for n, v in got["closed"].items() if "decoy" in n)     # a decoy closes nothing


def test_the_cascade_pays_for_its_nesting(made):
    ds, m, step, sc, base = made["autoscale"]
    inner = [n for n, lp in m["loops"].items() if isinstance(lp.get("setpoint"), dict)]
    assert inner
    assert sc.score(dyntraps.drop_cascade(m, inner[0]))["total"] > base["total"]


def test_the_dormant_backlog_is_kept_by_the_extremes(made):
    ds, m, step, sc, base = made["fulfil"]
    held = [s for s, x in m["stocks"].items() if x.get("dormant")]
    assert held and base["extremes"]["bits"] == 0.0
    t = dyntraps.drop_stock(m, held[0], step)
    got = sc.score(t)
    assert got["extremes"]["failures"] and got["total"] > base["total"]     # the orders it held sent to the cloud
    # dormant structure is neither charged nor credited, and a flow the held-out record never moves is not charged
    assert base["by_layer"]["stocks"] == got["by_layer"]["stocks"]


def test_bits_add_up(made):
    ds, m, step, sc, base = made["autoscale"]
    tot = base["data"] + base["materializations"] + base["structure"] + base["extremes"]["bits"]
    assert base["total"] == pytest.approx(tot, abs=0.01)
    assert base["data"] == pytest.approx(sum(base["parts"].values()), abs=0.05)
    assert base["by_layer"]["conservation"] == 0.0                    # the stocks conserve: their residual costs nothing
    assert all(base["closed"].values())                               # both loops of the cascade close
    lower = bt.Scorer(m["record"], step, b_loop=sc.b_loop + 10).score(m)
    assert lower["total"] == pytest.approx(base["total"] - 10 * len(m["loops"]), abs=0.01)
