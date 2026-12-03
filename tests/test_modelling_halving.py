"""modelling_halving (docs/MODELLING_HALVING.md): modelling2's programs with the inference's settings searched by
successive halving. Its settings load; it never sits beside another modelling template; its rungs are nested slices of
whole objects; the incumbent is replaced only by a challenger beating it on the same slice; the bracket's size falls
as the incumbent keeps its place and is restored on new data; it is deterministic given the seed; and a stream of
events becomes a written projection under accept: all, in its own state folder."""

from __future__ import annotations

import json
import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.library.run import modelling_halving as mh
from ergostat.numbers import projhalving as ph
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import keys as ks
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_halving
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(p: Project, n: int = 40, at: float | None = None) -> None:
    t = at or time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def test_it_loads_with_its_settings_and_brings_no_ai(tmp_path):
    for i, w in enumerate(["{accept: all}", "{eta: 2, trials: 9, slice: 100, seed: 7, margin: 0.1, budget: 30}",
                           "{trials: 0}", "{accept: owner, fitness: 0.9, every: 1m}"]):
        d = tmp_path / str(i)
        d.mkdir()
        spec, problems = read(project(d, w).model.path, extremes=False)
        assert not [x for x in problems if x.level == "error"], w
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "rung-runner", "candidate-finder", "validator", "drift-checker"):
        assert spec.blocks[n].type == "program" and "modelling_halving" in str(spec.blocks[n].params.get("run")), n
    assert {"challengers", "trials-open"} <= set(spec.stocks) and "incumbent-lead" in spec.auxiliaries
    assert "bracket-closed" in spec.goals


def test_never_beside_another_modelling(tmp_path):
    for other in ("modelling", "modelling2"):
        (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: modelling_halving}}\n")
        _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"], other


def test_the_rungs_halve_and_grow_to_the_whole_sample():
    assert ph.schedule(27, 3, 250, 100_000) == [(27, 250), (9, 750), (3, 2250), (1, 6750)]
    assert ph.schedule(27, 3, 250, 1000) == [(27, 250), (9, 750), (3, 1000)]
    assert ph.schedule(0, 3, 250, 1000) == []
    assert ph.schedule(3, 3, 250, 1000) == [(3, 250), (1, 750)]


def test_slices_are_nested_and_keep_objects_whole():
    rows = [({"id": f"e{i}", "time": float(i), "obj": i % 50}, st.hv(f"o{i % 50}"), None) for i in range(1000)]
    o = ph.order(rows, seed=4)
    small, large = ph.sliced(o, 100), ph.sliced(o, 300)
    assert {e["id"] for e in small} <= {e["id"] for e in large}
    whole = {e["obj"] for e in small}
    assert sum(1 for e in ph.sliced(o, 100) if e["obj"] in whole) >= 80   # (the last object may be cut at the edge)
    assert ph.order(rows, seed=4) == o and ph.order(rows, seed=5) != o


def test_challengers_are_seeded_and_never_the_incumbent():
    a = ph.challengers({}, 9, random.Random("1/1"))
    b = ph.challengers({}, 9, random.Random("1/1"))
    assert a == b and len(a) == 9 and all(ph.diff(c) for c in a)
    assert len({json.dumps(c, sort_keys=True) for c in a}) == 9
    with ph.applied(a[0]):
        assert ph.defaults() == ph.norm(a[0])
    assert ph.defaults() == ph.norm({}) and ks.FDR == 0.01 and inf.KEY_EVIDENCE is None     # put back


def test_the_incumbent_keeps_its_place_unless_beaten_on_the_same_slice(monkeypatch):
    calls = []

    def fake(cfg, evs, *ctx):
        calls.append((ph.diff(cfg).get("keys.FDR"), len(evs)))
        bits = {0.05: 90.0, 0.001: 100.0}.get(ph.diff(cfg).get("keys.FDR"), 100.0)
        return {"bits": bits * len(evs), "events": len(evs), "per_event": bits}
    monkeypatch.setattr(ph, "trial", fake)
    ordered = [{"id": f"e{i}", "time": float(i)} for i in range(2000)]
    state = {}
    br = {"number": 1, "configs": [{**ph.defaults(), "keys.FDR": 0.05}] + [{**ph.defaults(), "keys.FDR": 0.001}] * 8,
          "rung": 0, "alive": list(range(9)), "scores": {}, "evaluations": 0, "seconds": 0.0}
    got = ph.run(br, state, ordered, (None, None, None, None), 3, 100, 0.02)
    assert got["challenger"] and got["config"]["keys.FDR"] == 0.05 and got["lead"] == 10.0
    last = [c for c in calls if c[1] == got["slice"]]
    assert (None, got["slice"]) in last and (0.05, got["slice"]) in last     # the same events for both
    ph.after(state, got, 27, 3)
    assert state["challengers"] == 27 and state["incumbent"]["keys.FDR"] == 0.05
    # a challenger no better: the incumbent kept, the next bracket eta times smaller, to none (at rest), woken again
    for n in (9, 3, 0):
        ph.after(state, {"challenger": False, "lead": 0.0}, 27, 3)
        assert state["challengers"] == n
    ph.wake(state, 27, "new kinds of event")
    assert state["challengers"] == 27


def test_a_stream_becomes_a_written_projection_in_its_own_state(tmp_path, monkeypatch, capsys):
    p = project(tmp_path, "{accept: all, trials: 3, slice: 50}")
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert mh.main(["unexplained"]) == 0
    assert mh.main(["fold"]) == 0
    assert mh.main(["profile"]) == 0
    assert mh.main(["keys", "--trials", "3", "--slice", "50"]) == 0
    assert (Path(p.dir) / "modelling_halving" / "infer.db").exists() and not (Path(p.dir) / "modelling2").exists()
    assert st.DIR == "modelling2"                                            # (put back for modelling2)
    keyed = [e["data"] for e in p.events.query(n=None, type="ergostat.key.keyed")]
    assert any(k["key"] == "data.order_id" for k in keyed), keyed
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    capsys.readouterr()
    assert mh.main(["challengers"]) == 0 and mh.main(["trials-open"]) == 0 and mh.main(["lead"]) == 0
    out = capsys.readouterr().out.split()
    assert int(out[0]) in (0, 3) and int(out[1]) == 0         # (none after the incumbent kept it: at rest; 3 if replaced)
    st.DIR = "modelling_halving"
    try:
        with st.opened(p) as c:
            s = st.meta(c, mh.STATE)
    finally:
        st.DIR = "modelling2"
    assert s["brackets"] == 1 and s["history"][0]["evaluations"] >= 2


def _bracket(tmp_path: Path, seed: int) -> str:
    d = tmp_path / f"s{seed}-{len(list(tmp_path.iterdir()))}"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: det\n")
    (d / "state").mkdir()
    p = Project(mdl.load(d), d / "state")
    db = d / "infer.db"
    rng = random.Random(9)
    evs, t = [], 1000.0
    for i in range(80):
        for k, s in enumerate(["open", "work", "close"]):
            t += rng.random() * 5
            evs.append({"id": f"e{len(evs)}", "time": t, "type": f"job.{s}", "source": "ci", "seq": len(evs) + 1,
                        "data": {"job": f"j-{i}", "runner": f"r{i % 4}", "step": s}})
    st.fold(p, events=evs, path=db)
    a = mh._args(["--trials", "5", "--slice", "60", "--seed", str(seed)])
    got = mh.bracket(p, a, db, log=lambda *x: None)
    with st.opened(p, db) as c:
        return json.dumps([got["crowned"]["evaluations"], st.meta(c, mh.STATE)["history"][0]["lead"],
                           st.meta(c, "drafts")], sort_keys=True)


def test_the_search_is_the_same_given_the_seed(tmp_path):
    assert _bracket(tmp_path, 3) == _bracket(tmp_path, 3)
