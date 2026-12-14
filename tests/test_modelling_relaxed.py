"""modelling_gradient, modelling_spsa and modelling_kiefer_wolfowitz (numbers/relax.py): modelling2 with its inference's
structure relaxed to real numbers and improved by a gradient. Each loads under its settings, never beside another
modelling, brings modelling2's materializations and no AI; the relaxation rounds to modelling2's own structure at its
start; each method is deterministic given its seed, takes its own number of evaluations a step (the draws and the
rounded one, two, two a weight), restarts its schedule when the data changes; and a stream of events becomes a written
materialization through the template's programs, as with modelling2."""

from __future__ import annotations

import json
import random
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.library.run import relaxed as rl
from ergostat.numbers import relax as rx
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import joins as jn
from ergostat.numbers.projinfer import keys as ks
from ergostat.spec import read
from ergostat.store import Project

NAMES = ("modelling_gradient", "modelling_spsa", "modelling_kiefer_wolfowitz")
MODEL = "name: t\nuses:\n  modelling:\n    use: {USE}\n    with: {WITH}\n"


def project(tmp_path: Path, use: str, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(MODEL.replace("{USE}", use).replace("{WITH}", with_))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(n: int = 60, seed: int = 3) -> list[dict]:
    """A shop's orders (created, paid, shipped; a few cancelled), keyed by order_id; a queue's readings beside them."""
    rng = random.Random(seed)
    t, out = time.time() - 7200, []
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            out.append({"id": f"e{len(out)}", "type": f"order.{s}", "source": "shop", "time": t + i * 30 + k * 7 +
                        rng.random(), "data": {"order_id": oid, "customer": cust, "status": s,
                                               "total": round(10 + i * 1.5, 2), "txn": f"tx-{rng.randrange(10**6)}"}})
        out.append({"id": f"e{len(out)}", "type": "queue.depth", "source": "shop", "time": t + i * 30 + 3,
                    "data": {"queue": "q1", "value": rng.randrange(50)}})
    out.sort(key=lambda e: e["time"])
    for n_, e in enumerate(out):
        e["seq"] = n_ + 1
    return out


@pytest.mark.parametrize("use", NAMES)
def test_each_loads_under_its_settings_and_brings_no_ai(tmp_path, use):
    knobs = {"modelling_gradient": "learning-rate: 0.3, momentum: 0.2, draws: 2, spread: 1",
             "modelling_spsa": "gain: 0.2, perturbation: 0.5, stability: 5, alpha: 0, gamma: 0",
             "modelling_kiefer_wolfowitz": "gain: 0.2, perturbation: 0.5, stability: 0, alpha: 0.602, gamma: 0.101"}
    p = project(tmp_path, use, "{accept: all, seed: 7, steps: 20, patience: 3, sample: 1000, " + knobs[use] + "}")
    spec, problems = read(p.model.path, extremes=False)
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"] and spec.blocks["judge"].type == "judge"
    for n in ("key-finder", "validator", "drift-checker"):            # modelling2's, under the tuned structure
        assert use in str(spec.blocks[n].params.get("run")), n
    for n in ("profiler", "candidate-finder", "candidate-writer"):     # modelling2's own programs
        assert "modelling2" in str(spec.blocks[n].params.get("run")), n
    runs = [str(b.params.get("run")) for b in spec.blocks.values() if b.type == "program"]
    assert any(f"{use} evaluate" in r and "--seed 7" in r for r in runs)
    assert any(f"{use} update" in r for r in runs)
    assert {"structure-loss", "loss-gain"} <= set(spec.auxiliaries)
    assert not [x for x in problems if x.level == "error"]


@pytest.mark.parametrize("other", ["modelling", "modelling2", "modelling_spsa"])
def test_never_beside_another_modelling(tmp_path, other):
    (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: modelling_gradient}}\n  b: {{use: {other}}}\n")
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def test_the_relaxation_rounds_to_modelling2_at_its_start_and_restores_the_inference():
    s = rx.Sample(orders())
    coords = rx.space(s)
    theta = rx.initial(coords)
    cfg = rx.config(theta, coords)
    assert cfg == rx.defaults()                                   # theta0 is modelling2's own structure
    before = (ks.FDR, ks.GAIN, jn.Q, jn.FLOOR, inf.SCORE_STATE, inf.DERIVED_SECOND)
    moved = rx.config([t + 3 for t in theta], coords)
    assert moved["thresholds"]["fitness"] > 0.95 and moved["switches"]["state-by-score"]
    with rx.applied(moved):
        assert ks.FDR == moved["thresholds"]["key-fdr"] and inf.SCORE_STATE
    assert (ks.FDR, ks.GAIN, jn.Q, jn.FLOOR, inf.SCORE_STATE, inf.DERIVED_SECOND) == before
    assert not inf.FORCE and not jn.OVERRIDE
    a = rx.loss(s, cfg)
    assert a["materializations"] >= 1 and a["explained"] > 0.5 and a["bits"] > 0
    assert rx.loss(s, cfg)["bits"] == a["bits"]                   # deterministic
    worse = rx.loss(s, {**cfg, "thresholds": {**cfg["thresholds"], "fitness": 1.0, "key-fdr": 1e-4}})
    assert worse["bits"] >= a["bits"]                             # fewer materializations kept: more left unexplained


@pytest.mark.parametrize("method,per_step", [("gradient", None), ("spsa", 2), ("kiefer_wolfowitz", "2p")])
def test_each_method_is_deterministic_and_takes_its_evaluations_a_step(method, per_step):
    s = rx.Sample(orders())
    opts = rx.settings(method, {"seed": 5, "steps": 3, "draws": 2})
    runs = []
    for _ in range(2):
        st = rx.start(method, s, opts)
        sizes = []
        while not st["done"]:
            sizes.append(len(st["pending"]))
            rx.evaluate(st, s)
            assert rx.update(st, opts) is not None
        runs.append((st["theta"], st["best"]["loss"], st["evals"], sizes))
    assert runs[0] == runs[1]                                     # the same seed, the same steps
    theta, best, _, sizes = runs[0]
    assert len(sizes) == 3 and best <= rx.start(method, s, opts)["anchor"]
    want = {"gradient": 1 + 2, "spsa": 2, "kiefer_wolfowitz": 2 * len(theta)}[method]
    assert sizes[0] == want
    assert rx.gains({"method": method, "k": 0}, opts)[("lr" if method == "gradient" else "a")] == \
        pytest.approx(opts["lr" if method == "gradient" else "a"])   # the first step's largest move is the gain
    later = rx.gains({"method": method, "k": 10}, opts)
    assert later.get("a", later.get("lr")) < opts.get("a", opts.get("lr"))  # a falling schedule


def test_the_delta_rule_is_the_draw_minus_its_probability():
    coords = [{"id": "s:x", "kind": "switch", "name": "state-by-score"},
              {"id": "k:c:", "kind": "key", "group": "c", "option": None, "first": True},
              {"id": "k:c:p", "kind": "key", "group": "c", "option": "data.p", "first": False}]
    theta = [0.0, 0.5, 0.0]
    cfg, g = rx.draw(theta, coords, random.Random(1), 0.5)
    y = 1.0 if cfg["switches"]["state-by-score"] else 0.0
    assert g[0] == pytest.approx(y - 0.5)
    p0 = 1 / (1 + pow(2.718281828459045, -0.5))
    picked = 1.0 if cfg["force"].get("c") is None else 0.0
    assert g[1] == pytest.approx(picked - p0, abs=1e-6) and g[1] + g[2] == pytest.approx(0.0, abs=1e-9)


def _record(p: Project, evs: list[dict]) -> None:
    for e in evs:
        p.events.add(e["type"], source=e["source"], at=e["time"], data=e["data"])


@pytest.mark.slow
@pytest.mark.parametrize("use", ["modelling_spsa"])
def test_a_stream_becomes_a_written_materialization_through_the_templates_programs(tmp_path, monkeypatch, capsys, use):
    p = project(tmp_path, use, "{accept: all, steps: 2, sample: 1000}")
    _record(p, orders(60))
    monkeypatch.chdir(tmp_path)
    run = rl.PROGRAMS[use]
    assert m2.main(["fold"]) == 0 and m2.main(["profile"]) == 0
    capsys.readouterr()
    assert run(["due"]) == 0 and capsys.readouterr().out.strip() == "1"      # the schedule is due to start
    while True:
        assert run(["evaluate", "--steps", "2", "--budget", "60"]) == 0
        assert run(["update", "--steps", "2"]) == 0
        s = rl.read(p, use.split("_", 1)[1])
        if s["done"]:
            break
    assert s["k"] == 2 and s["evals"] >= 5
    capsys.readouterr()
    assert run(["due"]) == 0 and capsys.readouterr().out.strip() == "0"      # it rests until the data changes
    assert run(["loss"]) == 0 and float(capsys.readouterr().out) > 0
    assert run(["keys-due"]) == 0 and int(capsys.readouterr().out) >= 1
    assert run(["keys"]) == 0                                     # modelling2's search under the best structure
    assert rl.read(p, "spsa")["applied"]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "# inferred:" in text                                  # written by the judge, marked inferred
    # more data: the record read grows by a quarter, and the schedule restarts (theta carried over)
    _record(p, [{**e, "time": e["time"] + 4000} for e in orders(40, seed=9)])
    assert m2.main(["fold"]) == 0
    capsys.readouterr()
    assert run(["due"]) == 0 and capsys.readouterr().out.strip() == "1"
    assert run(["evaluate", "--steps", "2", "--budget", "5"]) == 0
    s2 = rl.read(p, "spsa")
    assert s2["restarts"] == 1 and s2["k"] == 0 and not s2["done"]
