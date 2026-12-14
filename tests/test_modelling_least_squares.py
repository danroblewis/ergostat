"""modelling_least_squares (docs/MODELLING_LEAST_SQUARES.md): modelling2 with a cheap model of its validator fitted by
ridge least squares from normal equations kept as folds. The solve is right; a lower degree's sums are a corner of the
higher's; the regulator raises the degree only while the goal is missed; the screen spares the check only when sure and
on target, audited by a seeded hash; the template loads, never beside modelling2, and a stream becomes a written
materialization on its own state."""

from __future__ import annotations

import random
import textwrap
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.library.run import modelling_least_squares as mls
from ergostat.numbers import leastsq as lq
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_least_squares
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def test_the_solve_recovers_a_linear_law_and_ridge_shrinks():
    rng = random.Random(1)
    n = lq.Normal(3)
    for _ in range(200):
        x = [rng.uniform(-2, 2) for _ in range(3)]
        n.add(x, 0.5 + 2 * x[0] - 1 * x[1] + 0 * x[2] + rng.gauss(0, 0.01))
    a, b = n.corner(1)
    w = lq.solve(a, b, 0.0)
    assert [round(v, 2) for v in w] == [0.5, 2.0, -1.0, 0.0]
    assert n.sse(w, 1) / n.n < 0.001
    shrunk = lq.solve(a, b, 1e4)
    assert abs(shrunk[1]) < abs(w[1]) and abs(shrunk[0] - 0.5) < 0.2       # the bias is free
    # the degree-1 sums are a corner of the degree-2 ones: the same as kept apart
    a2, _ = n.corner(2)
    assert len(a2) == lq.dim(3, 2) == 10 and [r[:4] for r in a2[:4]] == a


def _cand(i: int, items: int, kinds: int) -> dict:
    return {"id": f"c{i}", "items": items, "events": items * 3, "kinds": [f"k{j}" for j in range(kinds)],
            "states": [], "fields": ["a"], "key": ["x"], "families": [["s", "t"]], "links": []}


def test_the_regulator_raises_the_degree_only_while_the_goal_is_missed():
    rng = random.Random(2)
    s = lq.Screen()
    # a verdict that is an interaction (passes when objects AND kinds are both many, or both few): no line says it
    for i in range(300):
        items, kinds = rng.choice([2, 400]), rng.choice([1, 12])
        y = 1.0 if (items > 50) == (kinds > 6) else 0.0
        s.learn(_cand(i, items, kinds), y)
        if s.stale():
            s.solve(0.01)
        if s.escalate(0.1) == "raised":
            s.solve(0.01)
    assert s.degree == 2 and s.history and s.history[0]["to"] == "raised"
    assert s.good(0.1), s.error()                                  # the quadratic basis says it
    # a law a line says never raises it
    s = lq.Screen()
    for i in range(200):
        items = rng.choice([2, 400])
        s.learn(_cand(i, items, 3), 1.0 if items > 50 else 0.0)
        if s.stale():
            s.solve(0.01)
        assert s.escalate(0.1) is None
    assert s.degree == 1 and s.good(0.1)


def test_the_screen_spares_only_when_sure_and_on_target_and_audits_by_seed(tmp_path, monkeypatch):
    p = project(tmp_path)
    with mls.own_state():
        assert str(st.path_of(p)).endswith("modelling_least_squares/infer.db")
    db = tmp_path / "infer.db"
    s = lq.Screen()
    for i in range(60):                                            # taught: many objects pass, two objects fail
        items = 400 if i % 2 else 2
        s.learn(_cand(i, items, 3), 1.0 if items > 50 else 0.0)
    s.solve(1.0)
    s.recent = [0] * 20                                            # (on target)
    cands = {f"n{i}": {**_cand(i, 2 if i < 10 else 400, 3), "id": f"n{i}", "item": f"i{i}", "state": "folded",
                       "name": f"n{i}"} for i in range(20)}
    with st.opened(None, db) as c:
        st.set_meta(c, "candidates", cands)
        st.set_meta(c, mls.MODEL, s.state())
    checked = []
    monkeypatch.setattr(m2, "_validate_one", lambda p_, x, evs, f: (checked.append(x["id"]) or "validated",
                                                                     {"fitness": 1.0, "violations": 0}))
    monkeypatch.setattr(m2, "duplicate", lambda x, cs: None)
    got = mls.validate_all(None, 0.95, 50, db, ridge=1.0, target=0.1, screen=0.15, audit=0.0, seed=1)
    assert got["spared"] == 10 and got["checked"] == 10
    assert checked[0].startswith("n1") and not set(checked) & {f"n{i}" for i in range(10)}   # likeliest first
    with st.opened(None, db) as c:
        after = st.meta(c, "candidates")
        assert all(after[f"n{i}"]["state"] == "rejected" and after[f"n{i}"]["screened"] for i in range(10))
    # audited: the same seed, the same choice; another seed, another
    pick = [lq.checked_anyway(1, f"n{i}", 6, 0.3) for i in range(200)]
    assert pick == [lq.checked_anyway(1, f"n{i}", 6, 0.3) for i in range(200)]
    assert pick != [lq.checked_anyway(2, f"n{i}", 6, 0.3) for i in range(200)] and 30 < sum(pick) < 90
    # off target: nothing spared
    with st.opened(None, db) as c:
        st.set_meta(c, "candidates", {k: {**x, "state": "folded"} for k, x in cands.items()})
        st.set_meta(c, mls.MODEL, {**s.state(), "recent": [1] * 20})
    got = mls.validate_all(None, 0.95, 50, db, ridge=1.0, target=0.1, screen=0.15, audit=0.0, seed=1)
    assert got["spared"] == 0 and got["checked"] == 20


def test_it_loads_brings_its_parts_and_never_sits_beside_modelling2(tmp_path):
    spec, _ = read(project(tmp_path).model.path, extremes=False)
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "candidate-finder", "validator", "candidate-writer", "drift-checker", "solver",
              "escalator"):
        assert spec.blocks[n].type == "program" and "modelling_least_squares" in str(spec.blocks[n].params.get("run")), n
    assert {"screen-good", "screen-current"} <= set(spec.goals)
    f = tmp_path / "two" / "ergostat.yaml"
    f.parent.mkdir()
    f.write_text("name: t\nuses:\n  a: {use: modelling2}\n  b: {use: modelling_least_squares}\n")
    _, problems = read(f, extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]
    for w in ("{ridge: 0, target: 0.2, screen: 0.3, audit: 0, seed: 7}", "{ridge: 100, audit: 1}"):
        g = tmp_path / w.replace(" ", "").replace(":", "-").strip("{}").replace(",", "_") / "ergostat.yaml"
        g.parent.mkdir()
        g.write_text(MODEL.replace("{WITH}", w))
        _, problems = read(g, extremes=False)
        assert not [str(x) for x in problems if x.level == "error"], w


def test_a_stream_becomes_a_written_materialization_on_its_own_state(tmp_path, monkeypatch, capsys):
    from tests.test_modelling2 import again, orders
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert mls.main(["unexplained"]) == 0 and mls.main(["fold"]) == 0 and mls.main(["profile"]) == 0
    assert mls.main(["keys", "--fitness", "0.95", "--seed", "3"]) == 0
    assert (Path(p.dir) / "modelling_least_squares" / "infer.db").is_file()
    assert not (Path(p.dir) / "modelling2").exists()                          # never modelling2's state
    v = [e for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("fitness") is not None]
    assert v and v[0]["data"]["features"] and len(v[0]["data"]["features"]) == len(lq.RAW)
    assert "  order:" in (tmp_path / "ergostat.yaml").read_text()
    assert "order" in again(p).model.spec.items
    capsys.readouterr()
    for cmd, want in (("labels-summed", 1), ("basis-degree", 1), ("screen-error", -1), ("checks-spared", 0)):
        assert mls.main([cmd]) == 0
        got = float(capsys.readouterr().out.split()[-1])
        assert (got >= want if cmd == "labels-summed" else got == want), (cmd, got)


def test_stage2_fits_first_order_dynamics_that_beat_persistence_on_held_out_time():
    from ergostat.numbers import lsqdynamics as ld
    rng = random.Random(4)
    moves, t = [], 0.0
    for i in range(600):                                   # arrivals that slow down; open 120 s on average, review 40 s
        t += rng.expovariate(1 / (6 if i < 300 else 15))
        t1 = t + rng.expovariate(1 / 120)
        t2 = t1 + rng.expovariate(1 / 40)
        moves.append([{"time": t, "from": None, "to": "open"}, {"time": t1, "from": "open", "to": "review"},
                      {"time": t2, "from": "review", "to": "done"}])
    d = ld.dynamics(moves)
    law = {(f["from"], f["to"]): f for f in d["flows"]}
    assert set(law) == {(None, "open"), ("open", "review"), ("review", "done")}
    assert 20 < law[("open", "review")]["k_per_hour"]["open"] < 40           # 30 an hour an object
    assert 60 < law[("review", "done")]["k_per_hour"]["review"] < 110        # 90 an hour an object
    assert all(b["r2"] > 0.99 for b in d["balance"].values())               # the flows account for the stocks
    assert d["held_out"]["skill"] > 0.3 and d["held_out"]["nrmse"] < d["held_out"]["persistence_nrmse"]
    assert not d["exhausted"]
    assert "equation:" in ld.yaml_of("ticket", d) and "stock.ticket-open" in ld.yaml_of("ticket", d)
    assert ld.dynamics(moves[:3]) is None                                    # too few objects


def test_stage2_the_fitter_says_dynamics_on_the_candidate(tmp_path, monkeypatch, capsys):
    from tests.test_modelling2 import orders
    p = project(tmp_path, "{accept: owner}")
    orders(p, 60)
    monkeypatch.chdir(tmp_path)
    for cmd in (["fold"], ["profile"], ["keys"]):
        assert mls.main(cmd) == 0
    capsys.readouterr()
    assert mls.main(["dynamics-due"]) == 0
    assert int(capsys.readouterr().out.split()[-1]) >= 1
    assert mls.main(["dynamics"]) == 0 and mls.main(["dynamics-due"]) == 0
    assert int(capsys.readouterr().out.split()[-1]) == 0
    said = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.*") if "dynamics" in (e["data"] or {})]
    assert said and said[-1]["dynamics"]["flows"] and "stocks:" in said[-1]["dynamics_yaml"]
    assert mls.main(["dynamics-skill"]) == 0
    float(capsys.readouterr().out.split()[-1])
