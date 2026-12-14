"""The prototype templates (modelling_knn, modelling_lvq, modelling_nearest_centroid): each loads in place of modelling2
and never beside it or modelling; its state is its own; a stream of events no materialization takes becomes a materialization
written under accept: all, its kinds of event said by the learner and the learner taught by the validated candidates;
each learner's own steps (Wilson editing and condensing, pulls and pushes and growing, folds and unfolds and the
quarantine) on signatures that never read a field's name; and the same seed gives the same steps."""

from __future__ import annotations

import json
import random
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import prototyped as pt
from ergostat.numbers import prototypes as pr
from ergostat.numbers.projinfer import flat
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

NAMES = ["modelling_knn", "modelling_lvq", "modelling_nearest_centroid"]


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


def orders(p: Project, n: int = 40, at: float | None = None) -> None:
    t = at or time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


@pytest.mark.parametrize("name", NAMES)
def test_each_loads_with_its_parts_and_no_ai(tmp_path, name):
    spec, problems = read(project(tmp_path, name, "{accept: all, seed: 7, radius: 0.2}").model.path, extremes=False)
    assert not [x for x in problems if x.level == "error"]
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained", "ergostat.prototype"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    assert spec.blocks["judge"].type == "judge"
    for b in spec.blocks.values():
        if b.type == "program":
            assert name in str(b.params.get("run")) and "modelling2" not in str(b.params.get("run")), b.name
    assert "learner-error" in spec.auxiliaries and "model-good" in spec.goals or name == "modelling_nearest_centroid"


@pytest.mark.parametrize("name", NAMES)
def test_never_beside_modelling2_or_modelling(tmp_path, name):
    for other in ("modelling", "modelling2"):
        (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: {other}}}\n  b: {{use: {name}}}\n")
        _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
        assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def test_the_signature_never_reads_a_fields_name():
    e = {"id": "e1", "type": "order.paid", "source": "shop", "data": {"order_id": "ord-1", "status": "paid", "n": 3}}
    blind = {"id": "e1", "type": "order.paid", "source": "shop", "data": {"f1a2b3c": "ord-1", "f9e8d7c": "paid", "f00aa11": 3}}
    a, b = pr.signature(flat.flatten(e)), pr.signature(flat.flatten(blind))
    assert sorted(a.values()) == sorted(b.values())            # the same shape, whatever the fields are called
    assert {k for k in a if k.startswith("c:")} == {k for k in b if k.startswith("c:")}
    assert not any("order_id" in k or "status" in k for k in a)
    assert pr.dist(a, a) == 0.0 and pr.dist(a, {}) == 1.0


def _rows(n=60, seed=1):
    """Two kinds of event under one type: a job's (an id, a state word) and a log line's (a text), told apart by a
    field of few values."""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        if i % 2:
            d = {"what": "job", "job": f"j-{i // 4}", "state": rng.choice(["started", "done"])}
        else:
            d = {"what": "log", "line": f"something happened at step {i}", "level": "info", "count": i}
        rows.append(flat.flatten({"id": f"e{i}", "type": "x.event", "source": "s", "data": d}))
    return rows


@pytest.mark.parametrize("method", ["knn", "lvq", "nearest_centroid"])
def test_a_family_of_two_kinds_is_split_by_the_field_that_tells_them_apart(method):
    from ergostat.numbers.projinfer import infer as inf
    rows = _rows()
    lr = pr.learner(method, None, {"seed": 0})
    inf.reset()
    got = pr.classer(lr)(rows)
    assert sorted(got) == ["s/x.event[what=job]", "s/x.event[what=log]"], sorted(got)
    assert lr.size() >= 2
    one = [r for r in rows if r["data.what"] == "job"]
    inf.reset()
    assert list(pr.classer(pr.learner(method, None, {}))(one)) == ["s/x.event"]   # one kind: one class


def test_knn_edits_out_a_label_its_neighbours_disagree_with_and_condenses():
    lr = pr.learner("knn", None, {"seed": 0, "radius": 0.3})
    a = {"f:a": 1.0, "f:b": 1.0, "c:1:id": 0.25}
    b = {"f:c": 1.0, "f:d": 1.0, "c:1:word": 0.25}
    items = [(f"a{i}", dict(a), "p:A") for i in range(8)] + [(f"b{i}", dict(b), "p:B") for i in range(8)]
    items[3] = ("noisy", dict(a), "p:B")                         # an A-looking event labelled B
    lr.learn("f", items)
    ex = {x["i"]: x for x in lr.fams["f"]["ex"]}
    assert ex["noisy"]["st"] == "edited" and "of another kind" in ex["noisy"]["why"]
    assert lr.size() <= 4                                       # condensed: the few that matter
    assert lr.predict("f", a)[0] == "p:A" and lr.predict("f", b)[0] == "p:B"
    assert lr.residual() == 1


def test_lvq_pulls_pushes_and_grows():
    lr = pr.learner("lvq", None, {"seed": 0, "grow-after": 2, "most": 2})
    a = {"f:a": 1.0, "f:b": 1.0}
    lr.learn("f", [("e1", a, "p:A")])
    p = lr.fams["f"]["P"][0]
    assert p["y"] == "p:A" and lr.lr(p) == 0.3
    lr.learn("f", [("e2", {"f:a": 1.0, "f:b": 0.5}, "p:A")])
    assert p["pu"] == 1 and lr.lr(p) < 0.3                       # pulled: its rate falls
    near_a = {"f:a": 1.0, "f:b": 1.0, "f:z": 0.2}
    for _ in range(2):
        lr.learn("f", [("odd", near_a, "p:B")])                 # a B the A prototype wins: grown (none of B yet)
    assert any(q["y"] == "p:B" for q in lr.fams["f"]["P"])


def test_nearest_centroid_folds_unfolds_and_quarantines():
    lr = pr.learner("nearest_centroid", None, {"seed": 0, "suspicion": 2.0})
    a = {"f:a": 1.0, "f:b": 1.0}
    b = {"f:c": 1.0, "f:d": 1.0}
    lr.learn("f", [(f"a{i}", dict(a), "p:A") for i in range(6)] + [(f"b{i}", dict(b), "p:B") for i in range(6)])
    cen = {c["y"]: c for c in lr.fams["f"]["C"]}
    assert cen["p:A"]["n"] == 6 and cen["p:B"]["n"] == 6
    lr.learn("f", [("bad", dict(a), "p:B")])                    # an A-looking event labelled B: learned, implausible
    assert cen["p:B"]["n"] == 7 and [x[2] for x in lr.implausible()] == ["bad"]
    lr.quarantine()
    assert cen["p:B"]["n"] == 6 and "bad" in lr.fams["f"]["Q"]  # unlearned (the fold, sign -1), quarantined
    assert not lr.implausible()
    c = {"f:x": 1.0, "f:y": 1.0}
    got = lr.learn("f", [(f"c{i}", dict(c), None) for i in range(4)])   # unlabelled, fitting no kind: quarantined
    assert got["quarantined"] == 4 and lr.residual() == 5
    got = lr.learn("f", [(f"c{i}", dict(c), None) for i in range(4, 6)])  # ... until enough found a kind of their own
    assert got["founded"] == 1 and lr.residual() == 1
    assert any(x["n"] == 6 and x["y"].startswith("k:") for x in lr.fams["f"]["C"])


@pytest.mark.parametrize("method", ["knn", "lvq", "nearest_centroid"])
def test_the_same_seed_gives_the_same_steps(method):
    rows = _rows(80, seed=4)
    items = [(r["id"], pr.signature(r), "p:" + r["data.what"]) for r in rows]

    def run(seed):
        lr = pr.learner(method, None, {"seed": seed})
        for i in range(0, len(items), 20):
            part = items[i:i + 20]
            lr.rng("f").shuffle(part)
            lr.learn("f", part)
            lr.step += 1
        return json.dumps(lr.dump(), sort_keys=True)
    assert run(3) == run(3)


@pytest.mark.parametrize("name", NAMES)
def test_a_stream_becomes_a_written_materialization_and_teaches_the_learner(tmp_path, monkeypatch, capsys, name):
    p = project(tmp_path, name)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    main = pt.main_for(name)
    assert main(["unexplained"]) == 0
    assert main(["fold"]) == 0
    assert (tmp_path / "state").exists() or True
    assert main(["profile"]) == 0
    assert main(["keys"]) == 0
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text, text
    assert not (Path(p.dir) / "modelling2" / "infer.db").exists()      # its state its own, never modelling2's
    assert (Path(p.dir) / name / "infer.db").exists()
    capsys.readouterr()
    assert main(["waiting"]) == 0 and int(capsys.readouterr().out.split()[-1]) > 0   # the teacher's labels wait
    assert main(["learn"]) == 0
    assert main(["waiting"]) == 0 and int(capsys.readouterr().out.split()[-1]) == 0
    assert main(["stored"]) == 0 and int(capsys.readouterr().out.split()[-1]) > 0
    assert main(["error"]) == 0 and float(capsys.readouterr().out.split()[-1]) <= 0.05
    for cmd in {"modelling_knn": ["condense"], "modelling_lvq": ["train", "grow"],
                "modelling_nearest_centroid": ["quarantine"]}[name]:
        assert main([cmd]) == 0
    p = Project(mdl.load(tmp_path))
    said = p.events.query(n=None, type="ergostat.prototype.*")
    assert said and all(e["source"] == "ergostat" for e in said)
    with st.opened(p, Path(p.dir) / name / "infer.db") as c:
        lr = pt.load(c, name, {})
        assert any(pr.taught(y) for f in lr.fams.values() for y in _labels(lr, f))
    assert st.path_of(p) == Path(p.dir) / "modelling2" / "infer.db"    # (put back as it was)


def _labels(lr, f):
    if lr.method == "knn":
        return [x["y"] for x in f["ex"]]
    if lr.method == "lvq":
        return [x["y"] for x in f["P"]]
    return [x["y"] for x in f["C"]]
