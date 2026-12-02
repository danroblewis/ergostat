"""modelling2 (SPEC §12e2): projections inferred from the raw event record by programs alone, no AI. Its settings
load; it never sits beside modelling; its fold is incremental and starts a bounded backfill from the record's end; and
a stream of events no projection takes becomes, step by step (fold, profile, keys, candidates, validate, write, the
judge), a projection written under accept: all, marked inferred, never twice."""

from __future__ import annotations

import itertools
import json
import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.numbers.projinfer import flat
from ergostat.numbers.projinfer import infer as inf
from ergostat.numbers.projinfer import store as st
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling2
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
    """A shop's orders: each created, paid, then shipped (a few cancelled), keyed by order_id, its customer constant."""
    t = at or time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def test_modelling2_loads_under_every_setting(tmp_path):
    values = {"accept": ["all", "auto", "owner"], "fitness": ["0.9", "1"], "coverage": ["0", "0.2"],
              "backfill": ["1000", "250000"], "ignore-events": ["['debug.*']", "[]"], "every": ["5s", "1m"]}
    bad = {}
    for i, combo in enumerate(itertools.product(*values.values())):
        if i % 7:                                      # a spread of the combinations, every value of each
            continue
        s = dict(zip(values, combo, strict=True))
        f = tmp_path / str(i) / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text(MODEL.replace("{WITH}", "{" + ", ".join(f"{k}: {v}" for k, v in s.items()) + "}"))
        _, problems = read(Path(f), extremes=False)
        errors = [str(x) for x in problems if x.level == "error"]
        if errors:
            bad[str(s)] = errors[:3]
    for k, vs in values.items():                       # each value at least once, the rest default
        for v in vs:
            f = tmp_path / f"one-{k}-{vs.index(v)}" / "ergostat.yaml"
            f.parent.mkdir()
            f.write_text(MODEL.replace("{WITH}", "{" + f"{k}: {v}" + "}"))
            _, problems = read(Path(f), extremes=False)
            if errs := [str(x) for x in problems if x.level == "error"]:
                bad[f"{k}={v}"] = errs[:3]
    assert not bad, bad


def test_modelling2_brings_its_projections_and_no_ai(tmp_path):
    spec, problems = read(project(tmp_path).model.path, extremes=False)
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert spec.blocks["judge"].type == "judge"
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "candidate-finder", "validator", "candidate-writer", "drift-checker"):
        assert spec.blocks[n].type == "program" and "modelling2" in str(spec.blocks[n].params.get("run")), n


def test_nothing_of_it_without_the_use(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: t\n")
    spec, _ = read(tmp_path / "ergostat.yaml")
    assert "ergostat.candidate" not in spec.items and not spec.blocks


def test_modelling_and_modelling2_are_never_both(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: t\nuses:\n  modelling: {use: modelling}\n  m2: {use: modelling2}\n")
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    errs = [x for x in problems if x.level == "error"]
    assert [x.code for x in errs] == ["two-modellings"], [str(x) for x in errs]
    assert "use one of modelling and modelling2" in errs[0].message


def test_the_fold_is_incremental_and_starts_from_the_record_end(tmp_path):
    p = project(tmp_path)
    orders(p, 40)
    last = p.events.last_seq()
    got = st.fold(p, backfill=50)
    assert got["read"] == 50                                  # the newest 50, never the record's start
    with st.opened(p) as c:
        assert st.meta(c, "backfill_from") == last - 50 and st.meta(c, "cursor") == last
    assert st.fold(p, backfill=50)["read"] == 0               # nothing new: nothing read
    orders(p, 2, at=time.time())
    assert st.fold(p, backfill=50)["read"] == 5               # only the new ones


def test_a_stream_becomes_a_written_projection_under_accept_all(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["unexplained"]) == 0
    assert m2.main(["fold"]) == 0
    assert int(capsys.readouterr().out.split()[-1]) > 0       # fields waiting
    assert m2.main(["profile"]) == 0
    fields = {e["data"]["path"]: e["type"] for e in p.events.query(n=None, type="ergostat.field.*")
              if e["type"] != "ergostat.field.new"}
    assert fields["data.order_id"] == "ergostat.field.identifier"
    assert fields["data.status"] == "ergostat.field.value"
    assert m2.main(["keys"]) == 0
    keyed = [e["data"] for e in p.events.query(n=None, type="ergostat.key.keyed")]
    assert any(k["key"] == "data.order_id" for k in keyed), keyed
    assert m2.main(["candidates"]) == 0
    assert m2.main(["validate"]) == 0
    (v,) = [e for e in p.events.query(n=None, type="ergostat.candidate.validated")]
    assert v["data"]["fitness"] >= 0.95 and v["data"]["violations"] == 0
    assert m2.main(["write"]) == 0
    got = jd.run(again(p), "judge")
    assert got["accepted"] == 1, got["verdicts"]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text      # marked inferred (invariant 11)
    p = again(p)
    assert "order" in p.model.spec.items
    assert m2.main(["write"]) == 0
    assert p.events.query(n=1, type="ergostat.candidate.written")
    # never twice: inferred again, the candidate duplicates the projection the model has now
    assert m2.main(["keys"]) == 0 and m2.main(["candidates"]) == 0
    assert len(p.events.query(n=None, type="ergostat.candidate.written")) == 1
    assert not pr.pending(p, p.model.spec)


def _composite(seed: int = 5):
    """Objects named by two fields together: a name reused in each namespace, every event saying both."""
    rng = random.Random(seed)
    rows, times = [], []
    t = 0.0
    for obj in range(60):
        ns, name = f"ns-{(obj * 7) % 20}", f"svc-{obj // 3}"         # a name in three of twenty namespaces
        for k, s in enumerate(["created", "ready", "deleted"]):
            t += rng.random()
            rows.append(flat.flatten({"id": f"e{len(rows)}", "type": "thing.changed", "source": "cluster",
                                      "data": {"namespace": ns, "name": name, "phase": s,
                                               "owner": f"team-{(obj // 3) % 4}", "seen": k}}))
            times.append(t)
    order = sorted(range(len(rows)), key=lambda i: rng.random())    # interleaved, as a stream delivers them
    return [times[i] for i in sorted(order)], [rows[i] for i in sorted(order)]


def test_the_key_search_finds_a_composite_key(tmp_path):
    times, rows = _composite()
    res = inf.infer(times, rows)
    keys = {tuple(s["key"]) for s in res["subjects"].values()}
    assert any(set(k) == {"data.namespace", "data.name"} for k in keys), keys
    (pj,) = [x for x in res["projections"] if x["items"] >= 50]
    assert pj["items"] == 60                                   # each (namespace, name) one object


def test_the_store_value_index_and_sample_stay_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "SAMPLE", 20)
    monkeypatch.setattr(st, "VALUES", 50)
    evs = [{"id": f"e{i}", "seq": i + 1, "time": float(i), "type": "x.y", "source": "s",
            "data": {"req": f"r{i}", "n": i % 3}} for i in range(500)]
    st.fold(None, events=evs, path=tmp_path / "db")
    with st.opened(None, tmp_path / "db") as c:
        assert c.execute("select count(*) from sample").fetchone()[0] <= 3 * 20
        assert c.execute("select count(*) from vc").fetchone()[0] <= 50
