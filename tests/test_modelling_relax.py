"""The modelling templates over a continuous relaxation of the structure (numbers/projinfer_relax):
modelling_evolution_strategies (docs/MODELLING_EVOLUTION_STRATEGIES.md) and modelling_adaptive_gain
(docs/MODELLING_ADAPTIVE_GAIN.md). AI off, the project's own state in a temporary folder."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import relax as rl
from ergostat.numbers.projinfer import flat
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import joins, keys
from ergostat.numbers.projinfer import store as st
from ergostat.numbers.projinfer_relax import es
from ergostat.numbers.projinfer_relax import relax as rx
from ergostat.numbers.projinfer_relax import search as rs
from ergostat.spec import read
from ergostat.store import Project

TEMPLATES = {"modelling_evolution_strategies": ("relax:es", es)}
try:
    from ergostat.numbers.projinfer_relax import gain
    if (Path(rl.__file__).parent / "modelling_adaptive_gain.py").is_file():
        TEMPLATES["modelling_adaptive_gain"] = ("relax:gain", gain)
except ImportError:                                   # (the second template not here yet)
    pass

MODEL = """\
name: t
uses:
  modelling:
    use: {USE}
    with: {WITH}
"""


def project(tmp_path: Path, use: str, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{USE}", use).replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def orders(p: Project | None, n: int = 40, at: float | None = None) -> list[dict]:
    """A shop's orders: each created, paid, then shipped (a few cancelled), keyed by order_id; a host of a few values
    on every event (a coarse key: objects merged)."""
    t = at or time.time() - 3600
    rng = random.Random(3)
    out = []
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            data = {"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2),
                    "host": f"h{rng.randrange(3)}"}
            at_ = t + i * 30 + k * 7 + rng.random()
            if p is not None:
                p.events.add(f"order.{s}", source="shop", at=at_, data=data)
            out.append({"id": f"e{len(out)}", "time": at_, "type": f"order.{s}", "source": "shop", "data": data})
    return out


def sample(n: int = 80):
    evs = orders(None, n)
    rows = [flat.flatten(e) for e in evs]
    times = [e["time"] for e in evs]
    return times, rows


@pytest.mark.parametrize("use", sorted(TEMPLATES))
def test_it_loads_brings_its_blocks_and_no_ai(tmp_path, use):
    p = project(tmp_path, use, "{accept: all, seed: 7, budget: 5}")
    spec, problems = read(p.model.path, extremes=False)
    assert not [x for x in problems if x.level == "error"]
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert spec.blocks["judge"].type == "judge"
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    assert use in str(spec.blocks["key-finder"].params.get("run"))
    assert "improver" in spec.blocks and spec.blocks["improver"].type == "program"


@pytest.mark.parametrize("use", sorted(TEMPLATES))
def test_never_beside_another_modelling(tmp_path, use):
    for other in ("modelling", "modelling2"):
        (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: {use}}}\n")
        _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def test_the_relaxation_rounds_to_the_inferences_own_structure_and_penalises_a_merge():
    times, rows = sample()
    seen: dict = {}
    with rx.patched(seen=seen):
        res = inf.infer(times, rows)
    R = rx.Relaxation(res, seen, rows, times, list(inf.cls_of_row))
    assert R.choices and len(R.dims) == len(R.default)
    assert R.rounded(R.fill(None)) == R.own()             # untouched, it writes what the inference chose
    own = R.score(R.own())
    # every class keyed by its host (a few values: orders merged) breaks the lifecycle invariant
    coarse = dict(R.own())
    for ch, opts in R.choices:
        if ch.startswith("k:") and "data.host" in opts:
            coarse[ch] = "data.host"
    if coarse != R.own():
        assert R.score(coarse)["broken"] > own["broken"]
        assert R.loss(coarse) > R.loss(R.own())
    # a structure drawn from the soft weights is one of the choices' options, with a gradient for each parameter
    s, g = R.sample(R.fill(None), random.Random(1))
    assert set(s) == set(R.options) and all(s[ch] in R.options[ch] for ch in s) and len(g) == len(R.dims)


def test_the_thresholds_are_put_back():
    before = (keys.FDR, keys.GAIN, joins.FLOOR, joins.bh.__defaults__)
    z = rx.threshold_z()
    vals = rx.threshold_values(z)
    for k, v in vals.items():                              # (its own values, through the sigmoid and back)
        m, n = k.split(".")
        assert v == pytest.approx(rx._current(rx._mods()[m], n), rel=1e-6)
    with rx.thresholds({**vals, "keys.FDR": 0.05, "joins.Q": 0.03}):
        assert keys.FDR == 0.05 and joins.bh.__defaults__[-1] == 0.03
    assert (keys.FDR, keys.GAIN, joins.FLOOR, joins.bh.__defaults__) == before


@pytest.mark.parametrize("use", sorted(TEMPLATES))
def test_a_search_is_the_same_given_its_seed_and_never_worse_than_the_inference(use):
    key, method = TEMPLATES[use]
    times, rows = sample()
    args = (times, rows, None, None, None)
    got = []
    for _ in range(2):
        state: dict = {"fresh": True}
        out = rs.run(method, args, state, {**method.defaults(), "seed": 3, "budget": 30.0, "thresholds": 1},
                     loop=True)
        assert out["bits"] <= out["own_bits"]
        got.append((out["structure"], state["theta"], state["z"], out["bits"]))
    assert got[0] == got[1]


@pytest.mark.parametrize("use", sorted(TEMPLATES))
def test_a_stream_becomes_a_written_materialization_and_the_method_is_seen(tmp_path, monkeypatch, capsys, use):
    from ergostat.library.run import __main__ as run_main
    key, method = TEMPLATES[use]
    p = project(tmp_path, use)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert run_main.main([use, "fold"]) == 0
    assert run_main.main([use, "profile"]) == 0
    assert run_main.main([use, "keys", "--seed", "1", "--budget", "5"]) == 0
    keyed = [e["data"] for e in p.events.query(n=None, type="ergostat.key.keyed")]
    assert any(k["key"] == "data.order_id" for k in keyed), keyed
    assert "  order:" in (tmp_path / "ergostat.yaml").read_text()
    with st.opened(p) as c:
        state = st.meta(c, key)
    assert state["runs"] == 1 and state["theta"] and state["bits"] <= state["own_bits"]
    capsys.readouterr()
    assert run_main.main([use, "loss"]) == 0
    assert float(capsys.readouterr().out) == state["bits"]
    assert run_main.main([use, "unsettled"]) == 0
    assert capsys.readouterr().out.strip() in ("0", "1")
    assert run_main.main([use, "improve", "--seed", "1", "--budget", "5"]) == 0
    if use == "modelling_evolution_strategies":
        p = again(p)
        gens = p.events.query(n=None, type="es-generation.*")
        assert gens and {e["type"] for e in gens} == {"es-generation.scored", "es-generation.updated"}
        from ergostat.library.run.common import items
        got = items(p, "es-generation")
        assert got and got[0].state == "updated"          # (each generation's members folded, then its update)
        f = got[0].fields
        assert f["members"] == 2 * es.defaults()["pairs"] and f["fitness_sd"] is not None and f["sigma"] > 0
        assert run_main.main([use, "step-size"]) == 0
        capsys.readouterr()
        assert run_main.main([use, "sigma"]) == 0
        assert 0.05 <= float(capsys.readouterr().out) <= 6.0
    else:
        p = again(p)
        from ergostat.library.run.common import items
        got = items(p, "ag-parameter")
        assert got and {i.state for i in got} <= {"growing", "shrinking", "still", "settled"}
        assert all(0.01 <= i.fields["step"] <= 2.0 for i in got)
        capsys.readouterr()
        for s in ("gain", "step-size", "fall", "growing", "shrinking", "settled"):
            assert run_main.main([use, s]) == 0
        assert float(capsys.readouterr().out.split()[0]) > 0          # the gain


def test_the_bold_driver_takes_a_rise_back_and_halves_the_gain():
    state = {"gain": 1.0, "fall": -0.01, "theta": {"a": 1.0}, "theta_prev": {"a": 0.0}}
    assert gain.take_back(state).startswith("taken back")
    assert state["theta"] == {"a": 0.0} and state["gain"] == 0.5 and state["fall"] == 0.0
    assert gain.take_back(state) == "nothing to take back"
    assert gain.bold({"gain": 1.0}, risen=False, fallen=True) == "1 -> 1.1"
