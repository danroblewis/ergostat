"""modelling_perceptron and modelling_passive_aggressive: modelling2 with its validator steered by an online linear
classifier learned from the validator's own verdicts (numbers/linear.py). They load, bring modelling2's parts and the
classifier's (its stocks, goal and trainer) with no AI, never sit beside another modelling; the classifier's rules are
the perceptron's and PA-I's, deterministic given a seed; it orders the checks (the most doubtful first), spares the
check of what it is sure of once trusted, and a stream becomes a written materialization as under modelling2."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.library.run import modelling_linear as ml
from ergostat.numbers import linear as lin
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

NAMES = {"perceptron": "modelling_perceptron", "pa": "modelling_passive_aggressive"}


def project(tmp_path: Path, name: str, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""\
        name: t
        uses:
          modelling:
            use: {name}
            with: {with_}
        """))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


@pytest.mark.parametrize("kind", list(NAMES))
def test_it_loads_with_the_classifiers_parts_and_no_ai(tmp_path, kind):
    knob = "doubt: 1" if kind == "perceptron" else "aggressiveness: 2"
    p = project(tmp_path, NAMES[kind], "{accept: all, seed: 7, mistakes: 0.1, explore: 0.5, checks: 3, epochs: 2, "
                + knob + "}")
    spec = p.model.spec
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert spec.blocks["judge"].type == "judge" and not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "candidate-finder", "validator", "candidate-writer", "drift-checker",
              "trainer"):
        assert spec.blocks[n].type == "program" and NAMES[kind] in str(spec.blocks[n].params.get("run")), n
    assert "--seed 7" in str(spec.blocks["validator"].params.get("run"))
    assert "--most 3" in str(spec.blocks["validator"].params.get("run"))
    assert {"verdicts-kept", "verdicts-wrong", "checks-spared"} <= set(spec.stocks)
    assert "classifier-error" in spec.auxiliaries and "classifier-good" in spec.goals


@pytest.mark.parametrize("other", ["modelling", "modelling2", "modelling_passive_aggressive"])
def test_never_beside_another_modelling(tmp_path, other):
    (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: modelling_perceptron}}\n  b: {{use: {other}}}\n")
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def _points(n: int, seed: int):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        x = [rng.gauss(0, 1) for _ in range(len(lin.FEATURES))]
        out.append((x, 1 if x[0] + 0.5 * x[1] > 0.2 else -1))
    return out


@pytest.mark.parametrize("kind", ["perceptron", "pa"])
def test_the_classifier_learns_a_separable_rule_and_is_deterministic(kind):
    def train(seed):
        m = lin.Model(kind)
        pts = _points(300, seed)
        for x, _ in pts:
            m.see(x)
        for i, (x, y) in enumerate(pts):
            m.learn(x, y, f"c{i}", C=1.0)
        for _ in range(3):
            m.epoch(seed, 1.0)
        return m
    m = train(3)
    assert m.error() < 0.1, m.error()
    assert m.mistakes < m.checks / 2                 # mistakes fall as it learns
    assert train(3).dump() == m.dump()               # the same seed: the same weights
    assert lin.Model.load(m.dump(), kind).dump() == m.dump()
    assert lin.Model.load(m.dump(), "pa" if kind == "perceptron" else "perceptron").checks == 0   # another kind: fresh


def test_pa_steps_are_capped_at_the_aggressiveness():
    m = lin.Model("pa")
    z = [3.0] * len(lin.FEATURES) + [1.0]
    got = m.step(z, 1, C=0.001)
    assert got["tau"] == 0.001 and m.capped == 1
    n2 = sum(v * v for v in z)
    m2_ = lin.Model("pa")
    assert m2_.step(z, 1, C=100)["tau"] == pytest.approx(1.0 / n2, rel=1e-4)
    assert m2_.step(z, 1, C=100)["tau"] == 0.0           # right by the margin now: passive


def _cands(n: int, seed: int) -> dict:
    rng = random.Random(seed)
    out = {}
    for i in range(n):
        good = i % 2 == 0
        ev = rng.randint(200, 400) if good else rng.randint(8, 30)
        out[f"c{i}"] = {"id": f"c{i}", "item": f"x-{i}", "name": f"x{i}", "state": "folded", "events": ev,
                        "items": ev // 4 if good else ev, "kinds": ["a", "b", "c"] if good else ["a"],
                        "states": ["a", "b"] if good else [], "fields": [], "families": [["s", "t"]],
                        "key": ["data.k"], "variants": {"full": f"v{i}"}, "classes": ["c"], "target": []}
    return out


@pytest.mark.parametrize("kind", ["perceptron", "pa"])
def test_the_validator_is_steered_doubtful_first_and_spares_sure_rejections(tmp_path, monkeypatch, kind):
    db = tmp_path / "infer.db"
    st.fold(None, events=[{"id": "e1", "seq": 1, "time": 1.0, "type": "t", "source": "s", "data": {"k": "a"}}], path=db)
    checked = []

    def check(p, x, evs, fitness):                    # the expensive check, as a rule the classifier can learn
        checked.append(x["id"])
        return ("validated", {"fitness": 1.0, "violations": 0}) if x["events"] >= 100 else \
            ("rejected", {"fitness": 0.5, "violations": 0})
    monkeypatch.setattr(m2, "_validate_one", check)
    monkeypatch.setattr(m2, "duplicate", lambda x, cands: None)
    for rnd in range(4):                              # rounds of candidates: the first all checked (nothing trusted)
        cands = _cands(20, rnd)
        cands = {f"{k}-{rnd}": {**v, "id": f"{k}-{rnd}"} for k, v in cands.items()}
        with st.opened(None, db) as c:
            st.set_meta(c, "candidates", cands)
        got = ml.validate_all(None, 0.95, most=20, path=db, kind=kind, seed=1, explore=0.0, goal=0.2)
        assert got["checked"] + got["spared"] == 20
    with st.opened(None, db) as c:
        m = lin.Model.load(st.meta(c, ml.META), kind)
        cands = st.meta(c, "candidates")
    assert m.spared > 0 and len(checked) < 80           # the check spared where it was sure
    assert m.error() <= 0.2
    spared = [x for x in cands.values() if x.get("ruled") == "classifier"]
    assert spared and all(x["events"] < 100 and x["state"] == "rejected" for x in spared)   # and right to be
    # the order: the most doubtful first
    margins = {"a": 0.1, "b": -3.0, "c": 1.5}
    assert [x["id"] for x in lin.order([{"id": k} for k in margins], margins, 0)] == ["a", "c", "b"]


def orders(p: Project, n: int = 40) -> None:
    t = time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


@pytest.mark.parametrize("kind", ["perceptron", "pa"])
def test_a_stream_becomes_a_written_materialization(tmp_path, monkeypatch, capsys, kind):
    from ergostat.library.run import __main__ as run
    p = project(tmp_path, NAMES[kind])
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    name = NAMES[kind]
    assert run.main([name, "unexplained"]) == 0
    assert run.main([name, "fold"]) == 0
    assert run.main([name, "profile"]) == 0
    assert run.main([name, "keys", "--seed", "3"]) == 0
    v = [e for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("fitness") is not None]
    assert v and "margin" in v[0]["data"] and v[0]["data"]["classifier"]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    capsys.readouterr()
    for s in ("examples", "wrong", "error", "spared", "loss"):
        assert run.main([name, s]) == 0
    said = capsys.readouterr().out.split()
    assert int(said[0]) >= 1 and float(said[2]) <= 1
    assert run.main([name, "learn", "--epochs", "2"]) == 0
