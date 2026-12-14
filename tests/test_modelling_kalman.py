"""modelling_kalman (docs/MODELLING_KALMAN.md): modelling2's inference, each candidate decided by a Kalman filter over its
structural parameters. The filter learns, gates an outlier batch, re-acquires a sustained innovation as drift and
settles only when its uncertainty is under the goal; the template loads, never beside another modelling, keeps its own
store, and a stream no materialization takes becomes a written materialization under accept: all."""

from __future__ import annotations

import textwrap
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_kalman as mk
from ergostat.numbers import projinfer_kalman as kf
from ergostat.spec import read
from ergostat.store import Project

from .test_modelling2 import again, orders

MODEL = "name: t\nuses:\n  modelling:\n    use: modelling_kalman\n    with: {WITH}\n"


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def batch(k: int, n: int, objs: int = 20, broken: int = 0, saved: float = 2.0) -> dict:
    """A fold's result over a batch: ``k`` of ``n`` events taken with a key, no violations."""
    return {"target": n, "fitness": k / n, "violations": 0,
            "score": {"objects": objs, "constraints": {"born_twice": broken}, "events": n, "saved": saved}}


def test_the_filter_learns_and_settles_under_the_goal():
    f = kf.prior()
    assert kf.decide(f, 0.95, 0.01) == (None, None)            # the prior: too uncertain to decide
    z, R = kf.observe(batch(10, 10, objs=4))
    kf.step(f, z, R, 1e-4, 0.999, 3)
    assert kf.uncertainty(f) > 0.01 and kf.decide(f, 0.95, 0.01)[0] is None   # ten events: not yet
    for _ in range(4):
        z, R = kf.observe(batch(40, 40))
        kf.step(f, z, R, 1e-4, 0.999, 3)
    assert kf.uncertainty(f) <= 0.01
    assert kf.decide(f, 0.95, 0.01) == ("validated", None)
    assert f["x"]["fit"] > 0.97 and f["outliers"] == 0


def test_a_settled_failing_estimate_is_rejected_with_its_reason():
    f = kf.prior()
    for _ in range(3):
        z, R = kf.observe(batch(30, 60))
        kf.step(f, z, R, 1e-4, 0.999, 3)
    state, why = kf.decide(f, 0.95, 0.01)
    assert state == "rejected" and "fitness" in why


def test_an_outlier_batch_is_gated_and_a_sustained_one_is_drift():
    f = kf.prior()
    for _ in range(5):
        z, R = kf.observe(batch(100, 100))
        kf.step(f, z, R, 1e-4, 0.999, 3)
    before = dict(f["x"])
    z, R = kf.observe(batch(40, 100))                          # one bad batch: an outlier, not learned from
    assert kf.step(f, z, R, 1e-4, 0.999, 3)["event"] == "gated"
    assert f["x"] == before
    z, R = kf.observe(batch(100, 100))                         # back to normal: the run of outliers ends
    assert kf.step(f, z, R, 1e-4, 0.999, 3)["event"] == "learned"
    events = []
    for _ in range(3):                                         # the level moved and stays: drift, re-acquired
        z, R = kf.observe(batch(40, 100))
        events.append(kf.step(f, z, R, 1e-4, 0.999, 3)["event"])
    assert events == ["gated", "gated", "drift"]
    assert abs(f["x"]["fit"] - 0.4) < 0.05 and f["drifts"] == 1
    assert kf.decide(f, 0.95, 0.01)[0] == "rejected"


def test_process_noise_follows_slow_drift_without_gating():
    f = kf.prior()
    k = 100
    for _ in range(40):                                        # a share falling a point a batch
        z, R = kf.observe(batch(k, 100))
        kf.step(f, z, R, 1e-3, 0.999, 3)
        k -= 1
    assert f["outliers"] == 0 and abs(f["x"]["fit"] - 0.62) < 0.05


def test_the_filter_is_deterministic():
    def go():
        f = kf.prior()
        for k in (90, 95, 99, 40, 97):
            z, R = kf.observe(batch(k, 100))
            kf.step(f, z, R, 1e-4, 0.999, 2)
        return kf.summary(f)
    assert go() == go()


def test_modelling_kalman_loads_with_its_knobs_and_no_ai(tmp_path):
    p = project(tmp_path, "{accept: all, uncertainty: 0.005, process-noise: 0.001, measurement-noise: 2, gate: 0.99, "
                          "drift-after: 2}")
    spec, _ = read(p.model.path, extremes=False)
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    run = str(spec.blocks["estimator"].params.get("run"))
    assert "modelling_kalman estimate" in run and "--settle 0.005" in run and "--drift-after 2" in run
    assert "uncertainty" in spec.stocks and "innovation" in spec.auxiliaries
    assert "validator" not in spec.blocks


def test_never_beside_another_modelling(tmp_path):
    for other in ("modelling", "modelling2"):
        (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: modelling_kalman}}\n")
        _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"], other


def test_a_stream_becomes_a_written_materialization_estimated_on_its_own_store(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert mk.main(["unexplained"]) == 0
    assert mk.main(["fold"]) == 0
    assert (Path(p.dir) / "modelling_kalman" / "infer.db").exists()
    assert not (Path(p.dir) / "modelling2").exists()           # its own store, never modelling2's
    assert mk.main(["profile"]) == 0
    assert mk.main(["keys"]) == 0                              # the search, then drafted, estimated, written at once
    v = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("kalman")]
    assert v and v[0]["kalman"]["uncertainty"] <= 0.01 and v[0]["fitness"] >= 0.95
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    p = again(p)
    assert "order" in p.model.spec.items
    capsys.readouterr()
    assert mk.main(["uncertainty"]) == 0 and float(capsys.readouterr().out) == 0.0
    assert mk.main(["drift"]) == 0                             # the written one tracked; nothing drifting
    assert not p.events.query(n=None, type="ergostat.candidate.drifting")


# ---- stage 2: stocks and flows from the materializations' states over time

FAKE_SEARCH = """import json, sys
req = json.load(sys.stdin)
a, b = [s["id"] for s in req["stocks"]][:2]
print(json.dumps({"strategy": "kalman_lna", "flows": [{"from": a, "to": b, "rate": {"form": "proportional", "k": 0.05}}],
                  "gains": [{"from": a, "to": b, "reads": [], "gain": 80.0}], "hidden": [], "nll": 1.0, "lag": 0}))
"""


def test_a_materializations_states_are_counted_over_time_as_stocks():
    from types import SimpleNamespace as NS

    from ergostat.numbers import projflows as pf
    items = [NS(moves=[{"time": float(i), "to": "open"}, {"time": i + 5.0, "to": "done"}]) for i in range(10)]
    lv = pf.levels(items, 20)
    assert set(lv["levels"]) == {"open", "done"}
    assert lv["levels"]["done"][-1] == 10 and max(lv["levels"]["open"]) <= 6
    assert all(o + d <= 10 for o, d in zip(lv["levels"]["open"], lv["levels"]["done"]))
    req, info = pf.request("Order", lv, 20, 5.0)
    assert sorted(s["id"] for s in req["stocks"]) == ["order-done", "order-open"]
    assert info["states"] == {"order-done": "done", "order-open": "open"} and req["budget"] == 5.0
    assert pf.levels(items[:3], 20) is None                   # too few objects to search


def test_the_flow_finder_records_inferred_findings_and_proposes_a_stable_flow(tmp_path, monkeypatch):
    import sys

    from ergostat.numbers import discovery as dv
    from ergostat.numbers.projinfer import store as st
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    for cmd in (["fold"], ["profile"], ["keys"]):
        assert mk.main(cmd) == 0
    p = again(p)
    assert "flow-finder" in p.model.spec.blocks and "ergostat.discovery" in p.model.spec.items
    fake = tmp_path / "fake_search.py"
    fake.write_text(FAKE_SEARCH)
    got = mk.flows_all(p, 5.0, 60, 1, mk.db(p), [sys.executable, str(fake)])
    assert got["searched"] == 1 and got["found"] == 1, got
    found = p.events.query(n=None, type="ergostat.discovery.found")
    assert found and found[0]["data"]["inferred"] is True and found[0]["source"] == "flow-finder"
    assert not mk._states_due(p, mk.db(p))                    # searched: due again only when its events grow
    for _ in range(2):                                         # found again by two more searches: strong and stable
        with st.opened(p, mk.db(p)) as c:
            st.set_meta(c, "flows", {})
        got = mk.flows_all(again(p), 5.0, 60, 1, mk.db(p), [sys.executable, str(fake)])
    assert got["proposed"] == 1, got
    made = [e for e in p.events.query(n=None, type="ergostat.model-change.made")
            if e["data"].get("made_by") == "flow-finder"]
    assert made and "a flow from order-" in made[0]["data"]["title"]
    assert dv.standing(again(p))
    from ergostat.numbers import proposals as pr
    assert pr.pending(again(p), again(p).model.spec)             # waiting as a change, never written another way
    assert "order-cancelled" not in (tmp_path / "ergostat.yaml").read_text()
