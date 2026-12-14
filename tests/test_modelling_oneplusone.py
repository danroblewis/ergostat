"""modelling_oneplusone (docs/MODELLING_ONEPLUSONE.md): modelling2's plumbing, its materializations improved by a (1+1)
evolution strategy whose step size is held by Rechenberg's 1/5 success rule."""

from __future__ import annotations

import math
import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_oneplusone as m1
from ergostat.numbers.projinfer import store as st
from ergostat.numbers.projinfer_oneplusone import emit as em
from ergostat.numbers.projinfer_oneplusone import evolve as ev
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_oneplusone
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(n: int = 60, t0: float | None = None, seed: int = 3) -> list[dict]:
    """Orders created, paid, shipped (a few cancelled), keyed by order_id; each payment names its order under another
    field; every event a unique request id and one of three hosts."""
    t = t0 or time.time() - 7200
    rng = random.Random(seed)
    out = []
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            data = {"order_id": oid, "customer": cust, "status": s, "rq": f"r{rng.random():.12f}",
                    "host": f"h{rng.randrange(3)}"}
            if s == "paid":
                data = {"for_order": oid, "amount": round(10 + i * 1.5, 2), "rq": data["rq"], "host": data["host"]}
            out.append({"type": f"order.{s}", "source": "shop", "time": t + i * 30 + k * 7 + rng.random(), "data": data})
    return out


def test_it_loads_and_brings_its_loop_beside_modelling2s(tmp_path):
    p = project(tmp_path)
    spec = p.model.spec
    assert {"evolver", "step-size-controller", "key-finder", "judge"} <= set(spec.blocks)
    assert {"log-step-size", "children-kept", "children-refused"} <= set(spec.stocks)
    assert {"success-rate", "parent-unexplained"} <= set(spec.auxiliaries)
    assert {"one-fifth-success", "parent-explains"} <= set(spec.goals)
    assert "ergostat.candidate" in spec.items and not any(b.type == "ai" for b in spec.blocks.values())


def test_never_beside_modelling2(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: t\nuses:\n  a: {use: modelling2}\n  b: {use: modelling_oneplusone}\n")
    from ergostat.spec import read
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def test_the_step_size_controller_is_the_one_fifth_rule():
    s = ev.fresh(0)
    assert ev.success_rate(s) == 0.2 and ev.control(s) == 0.0          # no child yet: on target, no step
    s["outcomes"] = [True] * 20
    assert math.isclose(ev.control(s), 0.2 * 0.8)                      # every child kept: sigma grows
    s["outcomes"] = [False] * 20
    assert math.isclose(ev.control(s), -0.2 * 0.2)                     # none: it shrinks
    s["outcomes"] = [True] * 5 + [False] * 15                          # 0.25: within the deadband
    assert ev.control(s) == 0.0
    s["log_sigma"] = ev.LIMITS[1]
    s["outcomes"] = [True] * 20
    assert ev.control(s) == 0.0 and s["log_sigma"] == ev.LIMITS[1]      # kept within its limits


def _seeded(events):
    s = ev.fresh(7)
    s["parent"] = {"kinds": [{"fams": {"shop/order.created": ["data.order_id"]}, "state": None}]}
    ctx = ev.Ctx([{**e, "id": f"e{n}"} for n, e in enumerate(events)])
    return s, ctx


def test_a_generation_is_deterministic_given_the_seed_and_improves_on_the_seed():
    evs = orders(60, t0=1_000_000.0)
    runs = []
    for _ in range(2):
        s, ctx = _seeded(evs)
        sc = ev.Scorer(ctx)
        first = sc.total(s["parent"])
        for _ in range(150):
            ev.generation(s, ctx, sc)
            ev.control(s)
        runs.append((ev.canon(s["parent"]), s["kept"], s["log_sigma"], s["parent_score"]["bits"]))
    assert runs[0] == runs[1]
    assert runs[0][3] <= first["bits"] and s["parent_score"]["blunt"] <= first["blunt"]
    fams = {f: ps for k in s["parent"]["kinds"] for f, ps in k["fams"].items()}
    assert fams.get("shop/order.paid") == ["data.for_order"]          # the payments joined by their own field


def test_a_child_with_better_bits_and_a_worse_blunt_share_is_refused(monkeypatch):
    s, ctx = _seeded(orders(30, t0=1_000_000.0))
    sc = ev.Scorer(ctx)
    par = ev.canon(s["parent"])
    monkeypatch.setattr(sc, "total", lambda g: {"bits": 100.0, "blunt": 0.1} if ev.canon(g) == par
                        else {"bits": 50.0, "blunt": 0.5})
    r = ev.generation(s, ctx, sc)
    assert r["refused"] and not r["kept"] and s["refused"] == 1 and ev.canon(s["parent"]) == par


def test_a_kind_keyed_by_a_unique_or_constant_field_is_blunt():
    s, ctx = _seeded(orders(60, t0=1_000_000.0))
    sc = ev.Scorer(ctx)

    def g(p):
        return {"kinds": [{"fams": {"shop/order.created": [p], "shop/order.paid": ["data.for_order"],
                                    "shop/order.shipped": ["data.order_id"]}, "state": None}]}
    good = sc.total(g("data.order_id"))
    assert good["blunt"] < 0.2
    for p in ("data.rq", "data.host"):
        assert sc.total(g(p))["blunt"] > good["blunt"] + 0.1, p


def test_the_parent_is_drafted_as_a_materialization_that_compiles(tmp_path):
    from ergostat.spec import trying
    evs = orders(60, t0=1_000_000.0)
    s, ctx = _seeded(evs)
    g = {"kinds": [{"fams": {"shop/order.created": ["data.order_id"], "shop/order.paid": ["data.for_order"],
                             "shop/order.shipped": ["data.order_id"]}, "state": None}]}
    d = next(iter(em.drafts(g, ctx, {}).values()))
    p = project(tmp_path)
    after, _, errors = trying.compiled(p, d["name"], d["variants"]["full"])
    assert not errors and d["name"] in after.items, errors
    assert d["families"] and len(d["target"]) == d["events"] > 100


def test_the_programs_run_end_to_end_on_their_own_state(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    for e in orders(80):
        p.events.add(e["type"], source=e["source"], at=e["time"], data=e["data"])
    monkeypatch.chdir(tmp_path)
    for cmd in (["unexplained"], ["fold"], ["profile"], ["keys", "--seed", "3"],
                ["evolve", "--seed", "3", "--seconds", "3", "--generations", "40"], ["step-size"]):
        assert m1.main(cmd) == 0, cmd
    assert (Path(p.dir) / "modelling_oneplusone" / "infer.db").exists()
    assert not (Path(p.dir) / "modelling2").exists()                  # never modelling2's state
    with st.opened(p, Path(p.dir) / "modelling_oneplusone" / "infer.db") as c:
        s = st.meta(c, m1.ES)
    assert s["parent"]["kinds"] and s["children"] > 0
    capsys.readouterr()
    for cmd in ("success-rate", "log-step-size", "parent-unexplained", "children-kept"):
        assert m1.main([cmd]) == 0
    got = capsys.readouterr().out.split()
    assert 0 <= float(got[0]) <= 1 and float(got[2]) <= 0.2
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "# inferred:" in text                                      # written through the judge, marked inferred
