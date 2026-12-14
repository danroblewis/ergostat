"""modelling_active (docs/MODELLING_ACTIVE.md): modelling2's inference with active learning choosing where the expensive
checks go. It loads under its settings and never beside another modelling; its state is its own; each event is
predicted before it is learned; the most uncertain candidates are checked first, under a budget, and a checked one
is not asked again on the same evidence; outliers are quarantined and released when their shape comes back; and a
stream of orders becomes a written materialization under accept: all."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_active as ma
from ergostat.numbers import projinfer_active as act
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_active
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def orders(p: Project, n: int = 40, at: float | None = None) -> None:
    t = at or time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def test_it_loads_under_its_settings_and_brings_its_parts(tmp_path):
    for i, w in enumerate(["{accept: all}", "{budget: 1, uncertainty: 0.5, quarantine: 0, seed: 7}",
                           "{accept: owner, fitness: 0.9, coverage: 0.2, backfill: 1000, every: 1m}"]):
        f = tmp_path / str(i) / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text(MODEL.replace("{WITH}", w))
        spec, problems = read(f, extremes=False)
        assert not [str(x) for x in problems if x.level == "error"], w
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert {"quarantined", "families-uncertain", "candidates-uncertain"} <= set(spec.stocks)
    assert "prequential-error" in spec.auxiliaries
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "verifier", "candidate-finder", "candidate-writer", "drift-checker"):
        assert "modelling_active" in str(spec.blocks[n].params.get("run")), n


def test_never_beside_another_modelling(tmp_path):
    for other in ("modelling", "modelling2"):
        (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: modelling_active}}\n")
        _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"], other


def test_each_event_is_predicted_before_it_is_learned():
    s = {"n": 0}
    kinds = ["a", "b", "c"] * 30
    stats = {"fam": {}, "cand": {"x": {**s, "fams": {"f": [{"paths": ["k"], "any": False}]}}}}
    for i, k in enumerate(kinds):                    # objects of three events each: a, then b, then c
        act.step_event(stats, {"f": ["x"]}, "f", {"k": f"o{i // 3}", "s": k}, set())
    x = stats["cand"]["x"]
    assert x["n"] == 90 and x["seen"] == 90 and act.beta(x)[0] > 0.95
    x["state_path"] = None
    bits, base, hit = act.predict(x, "f", "o5")      # o5 ended: a new object's first is predicted as a start
    assert hit is False or bits >= 0                  # (a prediction, without learning it)
    assert x["n"] == 90


def test_the_most_uncertain_are_checked_first_and_not_twice_on_the_same_evidence():
    stats = {"fam": {}, "cand": {"new": {"n": 0}, "sure": {"n": 500, "a": 490.0, "b": 2.0},
                                 "moved": {"n": 500, "a": 470.0, "b": 30.0}}}
    cands = {k: {"state": "folded" if k == "new" else "validated", "id": k} for k in stats["cand"]}
    act.checked(stats["cand"]["sure"], True)
    stats["cand"]["moved"].update({"decision": "pass", "mu0": 0.99, "n_at": 400, "L0": None})
    order = act.ranked(stats, cands, 0.2, seed=0, step=1)
    assert [i for _, i in order] == ["new", "moved"]   # never checked first, then the one whose keyed share fell
    act.checked(stats["cand"]["moved"], True)
    assert [i for _, i in act.ranked(stats, cands, 0.2, 0, 2)] == ["new"]   # no fresh evidence: not asked again
    assert act.ranked(stats, cands, 0.2, 5, 3) == act.ranked(stats, cands, 0.2, 5, 3)   # seeded: the same


def test_an_outlier_is_quarantined_and_released_when_its_shape_comes_back(tmp_path):
    db = tmp_path / "infer.db"
    evs = [{"id": f"e{i}", "seq": i + 1, "time": float(i), "type": "x.done", "source": "s",
            "data": {"run": f"r{i // 3}", "n": i}} for i in range(100)]
    odd = [{"id": f"o{i}", "seq": 101 + i, "time": 100.0 + i, "type": "x.done", "source": "s",
            "data": {"run": f"r{i}", "weird": True}} for i in range(3)]
    act.fold(None, path=db, events=evs)
    got = act.fold(None, path=db, events=odd[:1])
    assert got["held"] == 1
    with act.opened(None, db) as c:
        assert c.execute("select count(*) from quar").fetchone()[0] == 1
    got = act.fold(None, path=db, events=odd[1:])
    assert got["released"] == 3                       # its shape came back: a new kind of event, not noise
    with act.opened(None, db) as c:
        assert c.execute("select count(*) from quar").fetchone()[0] == 0
    assert act.fold(None, path=db, events=odd[:1], quarantine=0)["held"] == 0


def test_a_stream_becomes_a_written_materialization_under_accept_all_in_its_own_state(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert ma.main(["unexplained"]) == 0
    assert ma.main(["fold"]) == 0
    assert (Path(p.dir) / "modelling_active" / "infer.db").exists()
    assert not (Path(p.dir) / "modelling2" / "infer.db").exists()     # its own state, never modelling2's
    assert st.folder_of() == "modelling2"                              # (the store's own folder given back)
    assert ma.main(["profile"]) == 0
    capsys.readouterr()
    assert ma.main(["families"]) == 0 and int(capsys.readouterr().out.split()[-1]) > 0
    assert ma.main(["keys"]) == 0
    v = [e for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("fitness") is not None]
    assert v and v[0]["data"]["fitness"] >= 0.95 and v[0]["data"]["checked_by"] == "verifier"
    assert v[0]["data"]["uncertainty"] == 1.0                          # never checked: as uncertain as can be
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    p = again(p)
    assert "order" in p.model.spec.items
    orders(p, 30, at=time.time() + 10)                                 # more of the same: learned, predicted
    assert ma.main(["fold"]) == 0
    capsys.readouterr()
    assert ma.main(["families"]) == 0 and int(capsys.readouterr().out.split()[-1]) == 0   # at rest: nothing doubted
    assert ma.main(["uncertain"]) == 0 and int(capsys.readouterr().out.split()[-1]) == 0
    assert ma.main(["error"]) == 0 and 0 <= float(capsys.readouterr().out.split()[-1]) <= 0.5
    assert ma.main(["keys"]) == 0 and ma.main(["verify"]) == 0
    assert len(p.events.query(n=None, type="ergostat.candidate.written")) == 1
