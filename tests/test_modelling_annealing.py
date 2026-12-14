"""modelling_annealing (docs/MODELLING_ANNEALING.md): materializations inferred by simulated annealing over their structure.
Its settings load; it never sits beside another modelling; its temperature is a stock held by a goal, cooled by the
walk and reheated by new data; the walk is deterministic given its seed and never drafts a structure worse than the
best it saw; and a stream of events no materialization takes becomes a materialization written under accept: all."""

from __future__ import annotations

import json
import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_annealing as ma
from ergostat.numbers.projinfer import flat
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import store as st
from ergostat.numbers.projinfer_annealing import anneal as an
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_annealing
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(p: Project, n: int = 40, at: float | None = None, first: int = 0) -> None:
    t = at or time.time() - 3600
    rng = random.Random(3)
    for i in range(first, first + n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def test_it_loads_under_its_settings_and_brings_its_loop(tmp_path):
    for i, w in enumerate(["{accept: all}", "{seed: 7, t0: 1, cooling: 0.9, t-min: 0.01, reheat: 0.5, steps: 10}",
                           "{unexplained-bits: 0, violation-bits: 20, fitness: 0.9, every: 1m}"]):
        f = tmp_path / str(i) / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text(MODEL.replace("{WITH}", w))
        spec, problems = read(f, extremes=False)
        assert not [str(x) for x in problems if x.level == "error"], w
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert "temperature" in spec.stocks and "temperature" in str(vars(spec.goals["annealed"]))
    assert {"cooling", "reheating"} <= set(spec.flows) and {"energy", "acceptance"} <= set(spec.auxiliaries)
    assert spec.blocks["annealer"].type == "program" and spec.blocks["judge"].type == "judge"
    assert not [b for b in spec.blocks.values() if b.type == "ai"]


def test_never_beside_another_modelling(tmp_path):
    for other in ("modelling", "modelling2"):
        f = tmp_path / other / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: modelling_annealing}}\n")
        _, problems = read(f, extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"], other


def _ctx(seed: int = 4):
    """Tickets keyed by (org, number), the number restarting in each org; and orders keyed by one id."""
    rng = random.Random(seed)
    evs = []
    t = 0.0
    for k in range(80):
        org, num = f"org-{k % 4}", str(100 + k // 4)
        for s in ["opened", "assigned", "closed"]:
            t += rng.random() * 3
            evs.append({"id": f"e{len(evs)}", "time": t, "type": f"ticket.{s}", "source": "desk",
                        "data": {"org": org, "number": num, "host": f"h{rng.randrange(3)}"}})
        oid = f"ord-{k}"
        for s in ["created", "paid"]:
            t += rng.random() * 3
            evs.append({"id": f"e{len(evs)}", "time": t, "type": f"order.{s}", "source": "shop",
                        "data": {"order_id": oid, "total": rng.randrange(1000)}})
    rows = [flat.flatten(e) for e in evs]
    times = [e["time"] for e in evs]
    res = inf.infer(times, rows)
    return an.Context(rows, times, res)


def test_the_walk_is_the_same_given_its_seed_and_keeps_the_best():
    ctx = _ctx()
    a, b = {}, {}
    an.walk(ctx, a, steps=60, seed=3)
    an.walk(_ctx(), b, steps=60, seed=3)
    assert json.dumps(a["best"], sort_keys=True) == json.dumps(b["best"], sort_keys=True)
    assert a["steps"] == 60 and a["T"] < an.T0                     # each step cooled it
    assert a["best_energy"] <= a["seed_energy"] + 1e-9              # never worse than infer's own structure
    assert a["best_energy"] <= a["energy"] + 1e-9                   # nor than where the walk stands
    assert abs(ctx.energy(an.restore(ctx, a["best"], a["classes"])[0]) - a["best_energy"]) < 1e-4


def test_a_merge_of_objects_and_a_key_of_few_values_cost_more_than_the_objects():
    ctx = _ctx()
    seed, _ = an.seed_of(ctx)
    base = [an._plain(k) for k in seed]
    e0 = ctx.energy(base)
    order = next(k for k in base if any("order" in c for c in k["own"]))
    merged = [k for k in base if k is not order]
    n = next(i for i, k in enumerate(merged) if any("ticket" in c for c in k["own"]))
    tick = merged[n]
    c = sorted(tick["own"])[0]
    assert not ctx.ok_key(c, ["data.host"])                          # three values: never a key
    worse = [*merged[:n], {**tick, "own": {**tick["own"], c: ["data.number"]}}, *merged[n + 1:], order]
    assert ctx.energy(worse) > e0                                    # the number alone merges four orgs' tickets


def test_heat_raises_the_temperature_to_at_least_its_level():
    s = {"T": 0.001}
    an.heat(s, 0.1)
    assert s["T"] == 0.1
    an.heat(s, 0.05)
    assert s["T"] == 0.1


def test_a_stream_becomes_a_written_materialization_and_the_walk_rests_when_cold(tmp_path, monkeypatch, capsys):
    p = project(tmp_path, "{accept: all, steps: 400, t0: 0.05, t-min: 0.01}")
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert ma.main(["temperature"]) == 0
    assert float(capsys.readouterr().out.split()[-1]) == 0.0        # nothing folded: nothing to search, cold
    assert ma.main(["fold"]) == 0
    assert (tmp_path / "state" / "modelling_annealing" / "infer.db").exists() or \
        any(Path(p.dir).glob("modelling_annealing/infer.db"))       # its own state, never modelling2's
    assert not (Path(p.dir) / "modelling2" / "infer.db").exists()
    capsys.readouterr()
    assert ma.main(["temperature"]) == 0
    assert float(capsys.readouterr().out.split()[-1]) > 0.01        # new data: hot
    assert ma.main(["anneal", "--steps", "400", "--t0", "0.05", "--t-min", "0.01"]) == 0
    with st.opened(p, Path(p.dir) / "modelling_annealing" / "infer.db") as c:
        s = st.meta(c, "anneal")
    assert s["T"] <= 0.01 and s["best"]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    assert ma.main(["temperature"]) == 0
    assert float(capsys.readouterr().out.split()[-1]) <= 0.01      # cold: goal annealed met
    steps = s["steps"]
    assert ma.main(["anneal", "--t-min", "0.01"]) == 0             # cold and nothing new: it rests
    with st.opened(p, Path(p.dir) / "modelling_annealing" / "infer.db") as c:
        assert st.meta(c, "anneal")["steps"] == steps
    orders(p, 40, at=time.time(), first=200)
    assert ma.main(["fold", "--reheat", "0.5"]) == 0
    capsys.readouterr()
    assert ma.main(["temperature"]) == 0
    assert float(capsys.readouterr().out.split()[-1]) == 0.5       # reheated by the new data
