"""modelling_naive_bayes and modelling_lda (numbers/projgen): modelling2 with a generative model of the events each kind
of object produces, learned by folding. Their settings load; neither sits beside another modelling template; a stream
becomes a written materialization and its events are learned, each scored before it is learned; the key search is spared
for a family the model explains; naive Bayes learns and unlearns exactly by the fold's sign and quarantines the
implausible; discriminant analysis climbs its rungs only while the simpler one misses; both are deterministic given
the seed."""

from __future__ import annotations

import json
import random
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import generative as gen
from ergostat.library.run import modelling_lda as mlda
from ergostat.library.run import modelling_naive_bayes as mnb
from ergostat.numbers.projgen import da as dam
from ergostat.numbers.projgen import learner as ln
from ergostat.numbers.projgen import nb as nbm
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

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


def orders(p: Project, n: int = 40, at: float | None = None, first: int = 0) -> None:
    t = at or time.time() - 3600
    rng = random.Random(3 + first)
    for i in range(first, first + n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + (i - first) * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


@pytest.mark.parametrize("use,settings", [
    ("modelling_naive_bayes", ["seed: 7", "confidence: 0.8", "doubt: 0.2", "error: 2", "limit: 20", "eta: 0.5",
                               "floor: 0.1", "residual: 10", "batch: 500", "fitness: 0.9", "every: 5s"]),
    ("modelling_lda", ["seed: 7", "confidence: 0.8", "doubt: 0.2", "error: 2", "top: 3", "ridge: 0.1", "batch: 500",
                       "fitness: 0.9", "every: 5s"])])
def test_each_loads_under_its_settings_with_no_ai(tmp_path, use, settings):
    f = tmp_path / "ergostat.yaml"
    f.write_text(MODEL.replace("{USE}", use).replace("{WITH}", "{accept: all, " + ", ".join(settings) + "}"))
    spec, problems = read(f, extremes=False)
    assert not [str(x) for x in problems if x.level == "error"]
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    own = ["learner"] + (["reweighter", "reviewer"] if use == "modelling_naive_bayes" else ["escalator"])
    for n in ("profiler", "key-finder", "candidate-finder", "validator", "candidate-writer", "drift-checker", *own):
        assert spec.blocks[n].type == "program" and use in str(spec.blocks[n].params.get("run")), n
    assert "--seed 7" in str(spec.blocks["learner"].params.get("run"))


@pytest.mark.parametrize("use", ["modelling_naive_bayes", "modelling_lda"])
def test_never_beside_another_modelling(tmp_path, use):
    (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  modelling: {{use: {use}}}\n  m2: {{use: modelling2}}\n")
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


@pytest.mark.parametrize("use,main", [("modelling_naive_bayes", mnb.main), ("modelling_lda", mlda.main)])
def test_a_stream_is_written_learned_and_then_its_search_spared(tmp_path, monkeypatch, capsys, use, main):
    p = project(tmp_path, use)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    for cmd in (["unexplained"], ["fold"], ["profile"], ["learn"], ["keys-due"]):
        assert main(cmd) == 0
    assert int(capsys.readouterr().out.split()[-1]) >= 1        # a new family: the model cannot explain it yet
    assert main(["keys"]) == 0
    assert "  order:" in (tmp_path / "ergostat.yaml").read_text()
    assert (Path(p.dir) / use / "infer.db").exists() and not (Path(p.dir) / "modelling2").exists()
    assert main(["learn"]) == 0
    capsys.readouterr()
    assert main(["learned"]) == 0 and int(capsys.readouterr().out) > 50
    assert main(["arrival-error"]) == 0 and float(capsys.readouterr().out) == 100.0   # scored by an empty model
    # more of the same orders: the model explains them before any search, and the search is spared
    orders(Project(mdl.load(tmp_path)), 60, at=time.time() - 600, first=40)
    assert main(["fold"]) == 0 and main(["learn"]) == 0
    capsys.readouterr()
    assert main(["arrival-error"]) == 0 and float(capsys.readouterr().out) < 50.0   # the new ones guessed right
    with _opened(p, use) as c:                                 # before they were learned
        n, right = c.execute("select count(*), sum(aright) from gen where seq > 106").fetchone()
        assert n >= 170 and right >= 0.9 * n
    assert main(["keys-due"]) == 0 and int(capsys.readouterr().out) == 0
    assert main(["spared"]) == 0 and int(capsys.readouterr().out) >= 1
    with _opened(p, use) as c:
        assert not st.families_due(c)                          # marked searched: spared, not forgotten


def _opened(p, use):
    return st.opened(p, Path(p.dir) / use / "infer.db")


def test_naive_bayes_unlearns_exactly_and_quarantines_the_implausible():
    m = nbm.NB(3, floor=0.01)
    rng = random.Random(1)
    a = [(["f=a", "w=x"], [rng.gauss(0, 1), rng.gauss(5, 1), None]) for _ in range(50)]
    b = [(["f=b", "w=y"], [rng.gauss(4, 1), rng.gauss(0, 1), 1.0]) for _ in range(50)]
    for t, x in a:
        m.fold(t, x, "A")
    before = json.dumps(m.state(), sort_keys=True)
    for t, x in b:
        m.fold(t, x, "B")
    assert max(m.posterior(["f=b", "w=y"], [4.0, 0.0, 1.0]).items(), key=lambda kv: kv[1])[0] == "B"
    for t, x in b:
        m.fold(t, x, "B", -1.0)
    assert m.kinds() == ["A"]
    after = m.state()
    for k, v in json.loads(before)["k"]["A"].items():
        got = after["k"]["A"][k]
        assert got == v if not isinstance(v, list) else all(abs(g - w) < 1e-6 for g, w in zip(got, v, strict=True))
    ok, _ = m.plausible(["f=a"], [0.0, 5.0, None], "A", 40)
    bad, d2 = m.plausible(["f=a"], [30.0, -20.0, None], "A", 40)
    assert ok and not bad and d2 > 40


def _blobs(seed: int, n: int = 150):
    """Two kinds with the same mean on most features, told apart by their spread: nearest mean cannot, QDA can."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        k = "A" if i % 2 else "B"
        s = 0.2 if k == "A" else 3.0
        out.append((["f=same"], [rng.gauss(0, s) for _ in range(8)], k))
    return out


def test_discriminant_analysis_climbs_only_while_it_misses():
    m = dam.DA(seed=3, ridge=0.01)
    data = _blobs(5)
    for t, x, k in data:
        m.fold(t, x, k)

    def err(rung):
        return sum(max((p := m.posterior(t, x, rung)), key=p.get) != k for t, x, k in data) / len(data)
    assert err(0) > 0.1 and err(1) > 0.1               # shared covariances: the spreads are not told apart
    assert err(5) < 0.05                               # the kinds' own: they are
    # the loop: from rung 0, up one a miss, at rest at the first rung that meets the goal
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("create table meta(k text primary key, v text)")
    c.execute("create table sample(seq integer primary key, fam text, stratum text, ev text, h integer, r integer)")
    ln.tables(c)
    s = ln.Settings(method="lda", seed=3, error=5.0)
    M = ln.Model(c, s)
    for i, (t, x, k) in enumerate(data):
        M.fold(t, x, k, 1.0)
        c.execute("insert into gen(id, seq, fam, toks, x, label, w, state, r) values (?, ?, 'f', ?, ?, ?, 1, 'learned', ?)",
                  (f"e{i}", i, json.dumps(t), json.dumps(x), k, ln._h(3, i)))
    M.save(c)
    results = []
    while (got := ln.evaluate(c, s)) is not None:
        results.append((got["rung"], got["result"]))
        if got["result"] != "failed":
            break
    assert results[0] == (0, "failed") and results[-1][1] == "passed" and results[-1][0] >= 2
    assert ln.evaluate(c, s) is None                   # at rest: nothing new to judge


def test_the_learner_is_deterministic_given_the_seed(tmp_path):
    def once(d: Path, method: str) -> str:
        p = project(d, "modelling_naive_bayes" if method == "nb" else "modelling_lda")
        orders(p, 30, at=1_700_000_000.0)
        db = d / "infer.db"
        st.fold(p, path=db, backfill=10_000)
        s = ln.Settings(method=method, seed=11)
        with st.opened(p, db) as c:
            ln.step(c, s)
        gen.m2.search(None, db)
        with st.opened(p, db) as c:
            ln.step(c, s)
            ln.step(c, s)
            return json.dumps(st.meta(c, "gen")["model"], sort_keys=True)
    for method in ("nb", "lda"):
        a = tmp_path / f"{method}-a"
        b = tmp_path / f"{method}-b"
        a.mkdir()
        b.mkdir()
        assert once(a, method) == once(b, method)
