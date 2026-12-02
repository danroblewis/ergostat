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


def test_a_users_run_and_session_events_are_theirs_and_ergostats_own_are_left_out(tmp_path):
    """Ergostat's own events are known by where ergostat marks them (its source, its built-in items, the types only it
    may write), never by a type's name: a user's ``run.started`` or ``session.opened`` is read."""
    from ergostat.numbers import unexplained as ux
    theirs = [{"type": "run.started", "source": "ci"}, {"type": "session.opened", "source": "web"},
              {"type": "steptest.done", "source": "lab"}, {"type": "review.asked", "source": "git"},
              {"type": "cost.posted", "source": "billing"}]
    ours = [{"type": "run.refused", "source": "ergostat"}, {"type": "agent.ran", "source": "builder"},
            {"type": "controller.decided", "source": "keep-x"}, {"type": "valve.opened", "source": "judge"},
            {"type": "sensor.read", "source": "s"}, {"type": "steptest.approved", "source": "dan",
                                                     "item": "ergostat.steptest/t1"},
            {"type": "x.done", "source": "projection:orders"}]
    assert [ux.own(e) for e in theirs] == [False] * len(theirs)
    assert [ux.own(e) for e in ours] == [True] * len(ours)
    evs = [{"id": f"e{i}", "seq": i + 1, "time": float(i), "data": {"run": f"r{i // 3}"}, **e}
           for i, e in enumerate(theirs + ours)]
    got = st.fold(None, events=evs, path=tmp_path / "db")
    assert got["own"] == len(ours)
    with st.opened(None, tmp_path / "db") as c:
        kept = {json.loads(r[0])["type"] for r in c.execute("select ev from sample")}
    assert kept == {e["type"] for e in theirs}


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
    # the key finder's pass ran the rest back to back: candidate, validated, proposed, judged and written, at once
    v = [e for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("fitness") is not None]
    assert v and v[0]["data"]["fitness"] >= 0.95 and v[0]["data"]["violations"] == 0
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text      # marked inferred (invariant 11)
    p = again(p)
    assert "order" in p.model.spec.items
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


def test_several_validated_candidates_are_written_in_one_change(tmp_path, monkeypatch):
    """Two kinds of object at once: one change, judged and written once, the model reloaded once."""
    p = project(tmp_path)
    orders(p, 40)
    t = time.time() - 1800
    for i in range(30):
        for k, s in enumerate(["booked", "boarded", "landed"]):
            p.events.add(f"flight.{s}", source="airline", at=t + i * 20 + k * 5,
                         data={"flight": f"FL{300 + i}", "gate": f"g{i % 5}", "phase": s})
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    made = [e for e in p.events.query(n=None, type="ergostat.model-change.made")]
    assert len(made) == 1 and "2 projections" in made[0]["data"]["title"], [e["data"]["title"] for e in made]
    accepted = p.events.query(n=None, type="ergostat.model-change.accepted")
    assert len(accepted) == 1
    p = again(p)
    assert {"order", "flight"} <= set(p.model.spec.items)
    assert len(p.events.query(n=None, type="ergostat.candidate.written")) == 2


# ---- lifecycles longer than the backfill window (the owner's feature flags, 2026-12-02)

FLAG_TYPES = ("flag.created", "flag.updated", "flag.done")


def flags(p: Project, n: int = 300, days: float = 60.0, life: float = 20.0, noise: int = 6, key: str = "flag",
          done_key: str | None = None, numeric: bool = False) -> None:
    """Feature flags, each created, updated now and then, and done about ``life`` days later, created evenly over
    ``days``; with other work's events between, so the newest events cover only the last stretch: the flags created
    there mostly not done yet, those done there mostly created before it."""
    rng = random.Random(11)
    end = time.time() - 60
    start = end - days * 86400
    evs = []
    for i in range(n):
        born = start + days * 86400 * i / n + days * 86400 / n * rng.random()
        fid = 100000 + i if numeric else f"ff-{4000 + i}"
        evs.append((born, "flag.created", {key: fid, "owner": f"team-{i % 5}", "title": f"flag-{i}"}))
        for k in range(2):
            evs.append((born + life * 86400 * (k + 1) / 3, "flag.updated", {key: fid, "percent": 25 * (k + 1)}))
        evs.append((born + life * 86400 * (0.9 + 0.2 * rng.random()), "flag.done",
                    {done_key or key: fid, "by": f"team-{i % 5}"}))
    for j in range(n * noise):
        evs.append((start + days * 86400 * rng.random(), "build.finished", {"build": f"b{j}", "ms": 1000 + j % 97}))
    for t, typ, data in sorted(evs, key=lambda x: x[0]):
        if t < end:
            p.events.add(typ, source="flags" if typ.startswith("flag.") else "ci", at=t, data=data)


def takers(spec, types, source) -> dict:
    return {n: [t for t in types if k.reads({"type": t, "source": source, "data": {}})]
            for n, k in spec.items.items() if not n.startswith("ergostat.")}


import pytest  # noqa: E402


@pytest.mark.parametrize("key,done_key,numeric", [("flag", None, False), ("name", None, False),
                                                 ("name", "flag", False), ("name", "flag_id", True)])
def test_a_lifecycle_longer_than_the_window_is_one_projection_named_for_its_object(tmp_path, monkeypatch, key, done_key,
                                                                                   numeric):
    """The owner's flags (2026-12-02), as they were drafted apart: created and done events share few of their fields
    (never a reason to split them), and may name the flag by other fields (name, flag; flag_id with numbers). One
    projection, named for its object: the key field's stem (flag), or, when the key is a generic word (name), the
    family its types share (flag of flag.created), never a state (created)."""
    p = project(tmp_path)
    flags(p, key=key, done_key=done_key, numeric=numeric)
    total = p.events.last_seq()
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold", "--backfill", str(total // 5)]) == 0       # the newest fifth: about the last 12 days
    assert m2.main(["keys"]) == 0
    got = {n: t for n, t in takers(again(p).model.spec, FLAG_TYPES, "flags").items() if t}
    assert got == {"flag": list(FLAG_TYPES)}, got


def test_two_written_halves_are_widened_into_one(tmp_path, monkeypatch):
    """The owner's model already holds the flags split in two (written before the join was fixed): the search over the
    newest events proposes the one projection that takes all three, in place of the better-named half, and the other
    half taken away, one change through the judge (written under accept: all)."""
    p = project(tmp_path)
    flags(p)
    text = (tmp_path / "ergostat.yaml").read_text() + textwrap.dedent("""\
        projections:
          flag:
            query: (source == 'flags' and type == 'flag.done')
            key: flag
            fields: {flag: null}
            events:
              done: {when: source == 'flags' and type == 'flag.done', flag: data.flag}
          created:
            query: (source == 'flags' and type == 'flag.created')
            key: flag
            fields: {flag: null}
            events:
              created: {when: source == 'flags' and type == 'flag.created', flag: data.flag}
        """)
    (tmp_path / "ergostat.yaml").write_text(text)
    p = again(p)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold", "--backfill", str(p.events.last_seq() // 5)]) == 0
    assert m2.main(["keys"]) == 0
    got = {n: t for n, t in takers(again(p).model.spec, FLAG_TYPES, "flags").items() if t}
    assert got == {"flag": list(FLAG_TYPES)}, got


def test_two_objects_sharing_an_id_stay_apart(tmp_path, monkeypatch):
    """A CI run and the rollout named by the same run: other type families, other shapes: never joined."""
    p = project(tmp_path)
    t = time.time() - 3600
    for i in range(40):
        rid = f"run-{900 + i}"
        for k, s in enumerate(["queued", "running", "passed"]):
            p.events.add("ci.run", source="deploy", at=t + i * 40 + k * 3,
                         data={"run": rid, "status": s, "author": f"dev{i % 4}", "commit": f"c{i:04x}"})
        for k, s in enumerate(["Progressing", "Complete"]):
            p.events.add("cd.rollout", source="deploy", at=t + i * 40 + 12 + k * 5,
                         data={"run": rid, "phase": s, "service": f"svc{i % 3}", "replicas": 3})
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    got = {n: t for n, t in takers(again(p).model.spec, ("ci.run", "cd.rollout"), "deploy").items() if t}
    assert sorted(map(tuple, got.values())) == [("cd.rollout",), ("ci.run",)], got


def test_two_candidates_naming_the_same_objects_are_never_both_written():
    """A check across candidates: one whose key values are mostly another's (not its sibling from a split) is turned
    away, the larger kept."""
    big = {"id": "a", "name": "flag", "state": "written", "keys": [str(i) for i in range(40)], "group": 1}
    small = {"id": "b", "name": "created", "state": "validated", "keys": [str(i) for i in range(10, 30)], "group": 2}
    sibling = {**small, "id": "c", "group": 1}
    other = {**small, "id": "d", "keys": [f"x{i}" for i in range(20)]}
    assert m2.alike(small, [big, small])["name"] == "flag"
    assert m2.alike(sibling, [big, sibling]) is None          # (a CI run and its rollout share ids on purpose)
    assert m2.alike(other, [big, other]) is None
    assert m2.alike(big, [big, small]) is None                # the larger is kept


# ---- value profiles and domains (docs/proposals/modelling2-inference.md, step 1): never the fields' names

def _invoices(names: dict, seed: int = 4):
    """Invoices numbered 1000.., each issued, sent and paid, the number under another field on each kind of event,
    beside amounts drawn from the numbers' own range."""
    rng = random.Random(seed)
    rows, times = [], []
    for k in range(300):
        t0 = k * 100.0
        inv, total = 1000 + k, rng.randint(1000, 1300)
        for j, (typ, data) in enumerate([("invoice.issued", {names["a"]: inv, names["amt"]: total}),
                                         ("invoice.sent", {names["b"]: inv, "copies": rng.randint(1, 3)}),
                                         ("payment.received", {names["c"]: inv, names["pay"]: rng.randint(1000, 1300)})]):
            rows.append(flat.flatten({"id": f"e{len(rows)}", "type": typ, "source": "billing", "data": data}))
            times.append(t0 + j * 30 + rng.random())
    order = sorted(range(len(rows)), key=lambda i: times[i])
    return [times[i] for i in order], [rows[i] for i in order]


def test_numbers_under_other_fields_are_one_domain_and_amounts_are_not():
    from ergostat.numbers.projinfer import domains as dm
    from ergostat.numbers.projinfer import profile as pf
    times, rows = _invoices({"a": "id", "b": "doc_no", "c": "applies_to", "amt": "total", "pay": "payment_id"})
    rep, kept = dm.domains(pf.build(rows, times))
    assert rep["data.id"] == rep["data.doc_no"] == rep["data.applies_to"], kept
    assert "data.total" not in rep and "data.payment_id" not in rep, kept     # same range, other times: chance


def test_the_inference_is_the_same_whatever_the_fields_are_called():
    def keyed(names):
        times, rows = _invoices(names)
        res = inf.infer(times, rows)
        back = {v: k for k, v in names.items()}
        (pj,) = [x for x in res["projections"] if x["items"] >= 100]
        return pj["items"], sorted(back[k.split(".", 1)[1]] for c in pj["classes"].values() for k in c["key"])
    a = keyed({"a": "id", "b": "doc_no", "c": "applies_to", "amt": "total", "pay": "payment_id"})
    b = keyed({"a": "f3a91c2", "b": "f8820de", "c": "f01b2c3", "amt": "f77aa01", "pay": "f5e5e5e"})
    assert a == b == (300, ["a", "b", "c"]), (a, b)


def test_a_profile_merges_as_if_read_at_once():
    from ergostat.numbers.projinfer import profile as pf
    vals = [(f"v{i % 700}", float(i)) for i in range(3000)]
    whole, a, b = pf.Profile(), pf.Profile(), pf.Profile()
    for v, t in vals:
        whole.add(v, t)
    for v, t in vals[:1300]:
        a.add(v, t)
    for v, t in vals[1300:]:
        b.add(v, t)
    m = pf.Profile.load(a.dump()).merge(pf.Profile.load(b.dump()))
    assert m.kmv == whole.kmv and m.n == whole.n
    assert 500 < m.distinct() < 950                            # 700, estimated from the sketch
