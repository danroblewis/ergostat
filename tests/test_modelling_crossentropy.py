"""modelling_crossentropy (docs/MODELLING_CROSSENTROPY.md): modelling2's steps with the key search's structural choices
made by the cross-entropy method. AI off, an isolated project in tmp_path, never ~/.ergostat."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_crossentropy as mx
from ergostat.numbers.projinfer import flat
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import store as st
from ergostat.numbers.projinfer_crossentropy import cem
from ergostat.numbers.projinfer_crossentropy.space import Space
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_crossentropy
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all, seed: 3}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(n: int = 60, seed: int = 3) -> list[dict]:
    """A shop's orders (created, paid, shipped; a few cancelled) keyed by an id, a host and a customer beside it."""
    rng = random.Random(seed)
    t, out = 1_700_000_000.0, []
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            out.append({"id": f"e{len(out)}", "type": f"order.{s}", "source": "shop",
                        "time": t + i * 30 + k * 7 + rng.random(),
                        "data": {"order_id": oid, "customer": cust, "host": f"h{rng.randrange(3)}",
                                 "total": round(10 + i * 1.5, 2)}})
    out.sort(key=lambda e: e["time"])
    return out


def space_of(evs: list[dict]) -> tuple[Space, dict, list, list]:
    rows = [flat.flatten(e) for e in evs]
    times = [float(e["time"]) for e in evs]
    res = inf.infer(times, rows)
    return Space(res, rows, times, list(inf.cls_of_row)), res, rows, times


def test_it_loads_brings_its_loop_and_no_ai(tmp_path):
    spec, problems = read(project(tmp_path).model.path, extremes=False)
    assert not [x for x in problems if x.level == "error"]
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    assert spec.blocks["structure-search"].type == "program"
    run = str(spec.blocks["structure-search"].params.get("run"))
    assert "modelling_crossentropy improve" in run and "--seed 3" in run and "--population 30" in run
    assert "structure-settled" in spec.goals and "decisions-open" in spec.stocks


def test_it_is_never_beside_another_modelling(tmp_path):
    for other in ("modelling", "modelling2"):
        f = tmp_path / other / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: modelling_crossentropy}}\n")
        _, problems = read(f, extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"], other


def test_the_inference_with_its_own_choices_is_the_inference():
    evs = orders()
    sp, res, rows, times = space_of(evs)
    again = inf.infer(times, rows, choose=sp.choose(sp.fill(None)))
    assert sorted(map(sorted, again["groups"].values())) == sorted(map(sorted, res["groups"].values()))
    assert {c: s["key"] for c, s in again["subjects"].items()} == {c: s["key"] for c, s in res["subjects"].items()}


def test_a_choice_moved_is_inferred_so():
    sp, res, rows, times = space_of(orders())
    s = sp.fill(None)
    c = next(c for c in sp.classes if c.endswith("order.cancelled"))
    s["k:" + c] = ""                                        # its events left unexplained
    got = inf.infer(times, rows, choose=sp.choose(s))
    assert c not in got["subjects"] and all(c not in cs for cs in got["groups"].values())


def test_the_search_is_seeded_settles_and_keeps_the_true_key():
    sp, *_ = space_of(orders())
    a = cem.search(sp, None, {"seed": 1, "generations": 12})
    sp2, *_ = space_of(orders())
    b = cem.search(sp2, None, {"seed": 1, "generations": 12})
    assert a["dist"] == b["dist"] and a["best"] == b["best"] and a["evals"] == b["evals"]
    assert a["history"][0]["entropy"] > a["entropy"]            # the elite agree: the entropy falls
    assert all(min(p.values()) > 0 for p in a["dist"].values())  # floored: nothing reaches 0
    assert all(a["chosen"]["k:" + c] == "data.order_id" for c in sp.classes)   # never the host nor the customer
    assert not a["changed"]


def test_new_data_reopens_a_settled_distribution():
    sp, *_ = space_of(orders())
    got = cem.search(sp, None, {"generations": 30})
    assert got["settled"]
    held = cem.search(sp, got, {"generations": 30})
    assert held["ran"] == 0                                   # settled: it rests
    opened = cem.search(sp, got, {"generations": 1}, reopen=True)
    assert opened["ran"] == 1 and opened["stable"] == 1 < got["stable"]   # (its count started again)


def test_the_key_finder_writes_the_materialization_with_its_own_state(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    for e in orders(40):
        p.events.add(e["type"], source=e["source"], at=e["time"], data=e["data"])
    monkeypatch.chdir(tmp_path)
    assert mx.main(["fold"]) == 0 and mx.main(["keys", "--seed", "3", "--generations", "4"]) == 0
    assert st.folder_of() == "modelling2"                           # (its own folder for the run only)
    assert (Path(p.dir) / "modelling_crossentropy" / "infer.db").exists()
    assert not (Path(p.dir) / "modelling2").exists()
    capsys.readouterr()
    assert mx.main(["entropy"]) == 0 and 0 <= float(capsys.readouterr().out) <= 1
    keyed = [e["data"] for e in p.events.query(n=None, type="ergostat.key.keyed")]
    assert any(k["key"] == "data.order_id" for k in keyed), keyed
    assert "# inferred:" in (tmp_path / "ergostat.yaml").read_text()
    assert mx.main(["open"]) == 0 and mx.main(["improve", "--generations", "2"]) == 0
    assert time.time()
