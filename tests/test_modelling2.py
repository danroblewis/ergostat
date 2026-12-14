"""modelling2 (SPEC §12e2): materializations inferred from the raw event record by programs alone, no AI. Its settings
load; it never sits beside modelling; its fold is incremental and starts a bounded backfill from the record's end; and
a stream of events no materialization takes becomes, step by step (fold, profile, keys, candidates, validate, write, the
judge), a materialization written under accept: all, marked inferred, never twice."""

from __future__ import annotations

import itertools
import json
import random
import textwrap
import time

import yaml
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


def test_modelling2_brings_its_materializations_and_no_ai(tmp_path):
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
            {"type": "x.done", "source": "materialization:orders"}]
    assert [ux.own(e) for e in theirs] == [False] * len(theirs)
    assert [ux.own(e) for e in ours] == [True] * len(ours)
    evs = [{"id": f"e{i}", "seq": i + 1, "time": float(i), "data": {"run": f"r{i // 3}"}, **e}
           for i, e in enumerate(theirs + ours)]
    got = st.fold(None, events=evs, path=tmp_path / "db")
    assert got["own"] == len(ours)
    with st.opened(None, tmp_path / "db") as c:
        kept = {json.loads(r[0])["type"] for r in c.execute("select ev from sample")}
    assert kept == {e["type"] for e in theirs}


def test_a_stream_becomes_a_written_materialization_under_accept_all(tmp_path, monkeypatch, capsys):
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
    # never twice: inferred again, the candidate duplicates the materialization the model has now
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
    (pj,) = [x for x in res["materializations"] if x["items"] >= 50]
    assert pj["items"] == 60                                   # each (namespace, name) one object


def test_the_store_value_index_and_sample_stay_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "OBJECTS", 40)
    monkeypatch.setattr(st, "RESERVOIR", 20)
    monkeypatch.setattr(st, "RESERVOIR_FAMILY", 10)
    monkeypatch.setattr(st, "VALUES", 50)
    evs = [{"id": f"e{i}", "seq": i + 1, "time": float(i), "type": "x.y", "source": "s",
            "data": {"req": f"r{i % 200}", "n": i % 3}} for i in range(500)]
    evs += [{"id": f"m{i}", "seq": 1000 + i, "time": float(i), "type": "x.m", "source": "s", "data": {"v": i % 5}}
            for i in range(300)]
    st.fold(None, events=evs, path=tmp_path / "db")
    with st.opened(None, tmp_path / "db") as c:
        assert c.execute("select count(*) from sample where h is not null").fetchone()[0] <= 40
        assert c.execute("select count(*) from sample where r is not null").fetchone()[0] <= 20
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
    assert len(made) == 1 and "2 materializations" in made[0]["data"]["title"], [e["data"]["title"] for e in made]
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
def test_a_lifecycle_longer_than_the_window_is_one_materialization_named_for_its_object(tmp_path, monkeypatch, key, done_key,
                                                                                   numeric):
    """The owner's flags (2026-12-02), as they were drafted apart: created and done events share few of their fields
    (never a reason to split them), and may name the flag by other fields (name, flag; flag_id with numbers). One
    materialization, named for its object: the key field's stem (flag), or, when the key is a generic word (name), the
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
    newest events proposes the one materialization that takes all three, in place of the better-named half, and the other
    half taken away, one change through the judge (written under accept: all; a merge, with no window in shadow
    asked for here: test_changepipe.py has the shadow)."""
    p = project(tmp_path, "{accept: all, shadow-windows: 0}")
    flags(p)
    text = (tmp_path / "ergostat.yaml").read_text() + textwrap.dedent("""\
        materializations:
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
        (pj,) = [x for x in res["materializations"] if x["items"] >= 100]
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


def _lives(n: int = 300, seed: int = 9):
    """``n`` objects, each created, touched a few times (its id under another field) and closed, over a long record;
    a reading every 50 seconds with no id."""
    rng = random.Random(seed)
    evs = []
    for k in range(n):
        oid, t = f"ob-{k:05d}", rng.uniform(0, 100_000)
        evs.append({"type": "ob.created", "source": "s", "time": t, "data": {"oid": oid, "state": "new"}})
        for _ in range(rng.randint(1, 6)):
            t += rng.expovariate(1 / 2000)
            evs.append({"type": "ob.touched", "source": "s", "time": t,
                        "data": {"ref": oid, "by": f"u{rng.randint(1, 9)}"}})
        evs.append({"type": "ob.closed", "source": "s", "time": t + 500, "data": {"oid": oid, "state": "closed"}})
    evs += [{"type": "cpu", "source": "m", "time": float(t), "data": {"pct": rng.randint(1, 99)}}
            for t in range(0, 100_000, 50)]
    evs.sort(key=lambda e: e["time"])
    return [{**e, "id": f"e{i}", "seq": i + 1} for i, e in enumerate(evs)]


def test_the_sample_keeps_whole_objects_and_drops_them_wholesale(tmp_path, monkeypatch):
    """Sampled by the hash of an object's values, whatever field they sit in: each sampled object's events are all
    kept, the first and the last, when the sample is cut to its budget; the readings are a small uniform reservoir."""
    monkeypatch.setattr(st, "OBJECTS", 600)
    monkeypatch.setattr(st, "RESERVOIR", 100)
    monkeypatch.setattr(st, "RESERVOIR_FAMILY", 50)
    evs = _lives()
    for i in range(0, len(evs), 700):                          # folded in chunks, as the record grows
        st.fold(None, events=evs[i:i + 700], path=tmp_path / "db")
    with st.opened(None, tmp_path / "db") as c:
        kept = st.sample_events(c)
        assert st.meta(c, "m") < st.TOP and st.span(c) == (evs[0]["time"], evs[-1]["time"])

    def oid(e):
        return e["data"].get("oid") or e["data"].get("ref")
    every, mine = {}, {}
    for e in evs:
        if oid(e):
            every.setdefault(oid(e), []).append(e["id"])
    for e in kept:
        if oid(e):
            mine.setdefault(oid(e), []).append(e["id"])
    assert 30 <= len(mine) < len(every)                         # a share of the objects, bounded
    assert all(sorted(v) == sorted(every[k]) for k, v in mine.items())    # each one whole
    assert sum(1 for e in kept if e["type"] == "cpu") <= 100
    assert sum(1 for e in kept if oid(e)) <= 600


def test_a_series_is_named_by_all_its_words_however_long_its_field_names():
    """Readings with no handle are sampled by series, the hash of their words: the whole text, so long field names (a
    nested record's) never leave only the first few words in it and make every event of the family one series."""
    def row(name):
        return flat.flatten({"id": "e1", "type": "k8s.watch", "source": "k8s-feed",
                             "data": {"object": {"apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler",
                                                 "metadata": {"name": name, "namespace": "shop"}}}})
    assert st.series("k8s-feed/k8s.watch", row("web")) != st.series("k8s-feed/k8s.watch", row("api"))


def test_a_big_series_is_kept_in_blocks_of_time_never_dropped_whole(tmp_path, monkeypatch):
    """A series of readings bigger than its family's reservoir alone (one busy object reporting its status every
    minute, no field of it a handle) is never cut by its hash, which drops a series whole: whatever its hash, part of
    it is kept, in blocks of time spread over its life (its beat steady within a block), the family still bounded."""
    monkeypatch.setattr(st, "RESERVOIR", 100)
    monkeypatch.setattr(st, "RESERVOIR_FAMILY", 50)
    for label in ("web", "api", "search", "checkout", "busy", "hb"):
        evs, t = [], 0.0
        for i in range(900):
            t += 60.0
            evs.append({"id": f"b{i}", "time": t, "type": "watch", "source": "feed",
                        "data": {"name": label, "kind": "Autoscaler", "replicas": 3 + (i // 300), "util": i % 7}})
            if i % 10 == 0:                                    # and smaller series of the same family
                evs.append({"id": f"s{i}", "time": t + 1, "type": "watch", "source": "feed",
                            "data": {"zone": f"z{i % 120 // 10}", "kind": "Node", "phase": f"p{i % 30 // 10}"}})
        evs = [{**e, "seq": n + 1} for n, e in enumerate(evs)]
        db = tmp_path / f"{label}.db"
        for i in range(0, len(evs), 150):
            st.fold(None, events=evs[i:i + 150], path=db)
        with st.opened(None, db) as c:
            assert c.execute("select count(*) from sample where r is not null").fetchone()[0] <= 100
            kept = [e for e in st.sample_events(c) if e["id"].startswith("b")]
        assert kept, label
        ts = sorted(e["time"] for e in kept)
        assert ts[-1] - ts[0] >= 0.5 * (evs[-1]["time"] - evs[0]["time"]), label      # over its life, not its end
        assert len({e["data"]["replicas"] for e in kept}) >= 2, label                     # its status seen to change
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        assert sorted(gaps)[len(gaps) // 2] == 60.0, label                                # its beat kept


def test_start_and_finished_states_come_from_objects_seen_whole():
    """Objects cut by the record read's edges are censored: one that began before it is not evidence of where objects
    start, one that goes on after it not evidence of where they finish (uncensored, the thousand seen from their
    middle would leave no state a start)."""
    rows, times = [], []

    def ev(i, k, s, t):
        rows.append(flat.flatten({"id": i, "type": "t", "source": "s", "data": {"k": k, "s": s}}))
        times.append(t)
    for k in range(40):                                        # whole lives: open, review, done
        for j, s in enumerate(("open", "review", "done")):
            ev(f"a{k}-{j}", f"x{k:03d}", s, 10_000 + k * 1000 + j * 100)
    for k in range(1000):                                      # cut by the start, most of them: seen from review on
        ev(f"b{k}", f"y{k:04d}", "review", 1 + k * 0.04)
        ev(f"c{k}", f"y{k:04d}", "done", 101 + k * 0.04)
    for k in range(40):                                        # cut by the end: seen to review
        for j, s in enumerate(("open", "review")):
            ev(f"d{k}-{j}", f"z{k:03d}", s, 60_000 - 150 + k + j * 100)
    order = sorted(range(len(rows)), key=lambda i: times[i])
    rows, times = [rows[i] for i in order], [times[i] for i in order]
    res = inf.infer(times, rows, window=(0.0, 60_000.0))
    (pj,) = [x for x in res["materializations"] if x["items"] >= 100]
    stt = pj["states"] if pj["state_field"] else pj["class_states"]
    assert stt["censored"]["left"] >= 1000 and stt["censored"]["right"] >= 40, stt["censored"]
    assert stt["start"] == ["open"] and stt["finished"] == ["done"], stt


def test_an_infer_db_from_before_is_upgraded(tmp_path):
    """An infer.db written before the sample was of objects (no handle hashes, no ``field.ident``) opens, its sample
    given handle hashes, and folds on."""
    import sqlite3
    db = tmp_path / "infer.db"
    c = sqlite3.connect(db)
    c.executescript("""
        create table meta(k text primary key, v text);
        create table sample(seq integer primary key, fam text, stratum text, ev text);
        create index sample_fam on sample(fam, seq);
        create index sample_stratum on sample(stratum, seq);
        create table fam(fam text primary key, n integer, searched integer default 0);
        create table vc(v text primary key, n integer, last integer);
        create table field(path text primary key, n integer, keyable integer, numeric integer,
            tokens integer, vals text, many integer, types text, first real, last real, profiled integer default 0,
            state text);
        create table prof(path text primary key, p text);
    """)
    evs = _lives(60)
    vals = {f"ob-{k:05d}": [0, 0, 2] for k in range(60)}
    c.execute("insert into field(path, n, keyable, numeric, tokens, vals, many, types, first, last) values "
              "('data.oid', 120, 120, 0, 0, ?, 0, '{}', 0, 1)", (json.dumps(vals),))
    c.executemany("insert into sample(seq, fam, stratum, ev) values (?, ?, ?, ?)",
                  [(e["seq"], f"{e['source']}/{e['type']}", "x", json.dumps(e)) for e in evs[:500]])
    c.commit()
    c.close()
    with st.opened(None, db) as c:
        assert c.execute("select ident from field where path = 'data.oid'").fetchone()[0] == 1
        assert c.execute("select count(*) from sample where h is null and r is null").fetchone()[0] == 0
        assert c.execute("select count(*) from sample where h is not null").fetchone()[0] > 0
    assert st.fold(None, events=evs[500:], path=db)["read"] == len(evs) - 500


# ---- keys of several fields by a level-wise search (docs/proposals/modelling2-inference.md, step 3)

def _jobs(p: Project | None = None, n: int = 160, seed: int = 7):
    """Jobs named by (region, cluster, seq) together: the clusters' names reused in each region, the sequence
    restarting in each cluster, so no field alone and no pair is unique; each job queued, started and finished, its
    image set once; every event also carrying a constant and a host drawn at random."""
    rng = random.Random(seed)
    nxt: dict = {}
    evs = []
    t0 = time.time() - 7200
    for k in range(n):
        region, cluster = f"r{rng.randint(1, 3)}", f"c{rng.randint(1, 4)}"
        seq = nxt[(region, cluster)] = nxt.get((region, cluster), 0) + 1
        t = t0 + k * 30 + rng.random()
        for step in ("queued", "started", "finished"):
            data = {"region": region, "cluster": cluster, "seq": seq, "env": "prod", "host": f"h{rng.randint(1, 6)}"}
            if step == "queued":
                data["image"] = f"img-{rng.randint(1, 40)}"
            evs.append((t, f"job.{step}", data))
            t += rng.uniform(20, 400)
    evs.sort(key=lambda x: x[0])
    if p is not None:
        for t, typ, data in evs:
            p.events.add(typ, source="sched", at=t, data=data)
    return [t for t, _, _ in evs], [flat.flatten({"id": f"e{i}", "type": typ, "source": "sched", "data": data})
                                    for i, (_, typ, data) in enumerate(evs)]


def test_a_key_of_three_fields_is_found_level_by_level_and_never_a_constant():
    times, rows = _jobs()
    res = inf.infer(times, rows)
    keys = {c: tuple(s["key"]) for c, s in res["subjects"].items()}
    assert set(keys) == {"sched/job.queued", "sched/job.started", "sched/job.finished"}, keys
    assert all(set(k) == {"data.region", "data.cluster", "data.seq"} for k in keys.values()), keys
    tried = {t["path"]: t for s in res["subjects"].values() for t in s["tried"]}
    assert tried["data.env"]["passed"] is False                   # a constant is never a key
    (pj,) = res["materializations"]
    assert pj["items"] == 160 and pj["events"] == 480              # each job one object, its three kinds of event


def test_a_key_of_several_fields_is_drafted_whole_and_folds(tmp_path, monkeypatch):
    """The draft keeps every field of the key (never cut to one or two), each kind of event saying each, and the
    materialization written folds the record into one object a job."""
    p = project(tmp_path)
    _jobs(p)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    p = again(p)
    from ergostat.spec import workbench as wb
    got = [(n, k) for n, k in p.model.spec.items.items() if not n.startswith("ergostat.") and k.key is not None]
    assert len(got) == 1, [n for n, _ in got]
    name, kind = got[0]
    assert len(kind.key) == 3, kind.key
    evs = p.events.query(n=None, source="sched")
    items, *_ = wb.fold_all(kind, evs)
    assert len(items) == 160


def test_a_short_series_read_at_the_beat_of_the_long_ones_is_a_reading():
    """A volume that lived a quarter of an hour, read three times every four minutes, beside volumes read all day at
    that beat: readings, all of them. Three steps of one life a few seconds apart are not."""
    times, idx = [], {}
    for v in range(2):
        idx[f"long{v}"] = list(range(len(times), len(times) + 50))
        times += [v + 240.0 * k for k in range(50)]
    for v in range(4):
        idx[f"short{v}"] = list(range(len(times), len(times) + 3))
        times += [1000.0 * v + 240.0 * k for k in range(3)]
    assert inf.is_reading(None, times, idx)
    steps = {f"run{v}": [3 * v, 3 * v + 1, 3 * v + 2] for v in range(40)}
    assert not inf.is_reading(None, [100.0 * v + 3 * k for v in range(40) for k in range(3)], steps)


# ---- joins as inclusion dependencies, with overlap allowed (docs/proposals/modelling2-inference.md, step 4)

def _dispatch(seed: int = 5, days: int = 6, hashed: bool = False):
    """Couriers on shifts (one field: the courier; no attribute; every day), each delivering one order at a time: an
    assignment names the order, its courier and its vehicle; a delivery its order and courier. Accounts with transfers
    between two of them. A host drawn for every event (an envelope: never what an event is about)."""
    import hashlib
    rng = random.Random(seed)
    nm = (lambda x: "f" + hashlib.sha256(x.encode()).hexdigest()[:7]) if hashed else (lambda x: x)
    evs = []
    couriers = [f"c-{k:03d}" for k in range(1, 7)]
    k = 0
    for day in range(days):
        for j, cr in enumerate(rng.sample(couriers, 4)):
            v = f"v{j + 1:03d}"
            t = day * 86400 + 8 * 3600 + rng.uniform(0, 1800)
            evs.append((t, "courier.shift_started", {"courier": cr}))
            evs.append((t + 60, "vehicle.checked_out", {"vehicle": v, "courier": cr}))
            t += 600
            while t < day * 86400 + 17 * 3600:
                k += 1
                o = f"o{day:03d}{k:06d}"
                evs.append((t, "order.placed", {"order": o, "items": rng.randint(1, 5)}))
                t += rng.uniform(60, 900)
                evs.append((t, "order.assigned", {"order": o, "courier": cr, "vehicle": v}))
                t += rng.uniform(600, 3600)
                evs.append((t, "order.delivered", {"order": o, "courier": cr, "proof": f"p{rng.getrandbits(40):x}"}))
                t += rng.uniform(60, 1200)
            evs.append((t, "vehicle.returned", {"vehicle": v, "km": rng.randint(10, 300)}))
            evs.append((t + 60, "courier.shift_ended", {"courier": cr}))
    accounts = [f"AC{rng.randint(10 ** 7, 10 ** 8 - 1)}" for _ in range(40)]
    for a in accounts:
        evs.append((rng.uniform(0, 3600), "account.opened", {"account": a, "holder": f"h{rng.randint(1, 9)}"}))
    for _ in range(600):
        f, to = rng.sample(accounts, 2)
        evs.append((rng.uniform(3600, days * 86400), "transfer.posted", {"from": f, "to": to,
                                                                          "amount": round(rng.uniform(1, 900), 2)}))
    evs.sort(key=lambda x: x[0])
    rows = []
    for i, (_, typ, data) in enumerate(evs):
        data = {nm(a): b for a, b in {**data, "host": f"h{rng.randint(1, 3)}"}.items()}
        src = "bank" if typ.split(".")[0] in ("account", "transfer") else "dispatch"
        rows.append(flat.flatten({"id": f"e{i}", "type": typ, "source": src, "data": data}))
    return [t for t, _, _ in evs], rows, nm


def _types_of(pj) -> dict:
    return {c.split("/")[1]: v for c, v in pj["classes"].items()}


def test_an_event_about_several_objects_is_in_each_of_their_materializations():
    """An assignment is about its order, its courier and its vehicle; a delivery about its order and its courier: each
    in every one of those materializations, by the field naming that object; a courier's shifts keyed by the courier (no
    field of their own shows it: the values are those the orders are given); the host never anything's. The same with
    every field name hashed."""
    for hashed in (False, True):
        times, rows, nm = _dispatch(hashed=hashed)
        res = inf.infer(times, rows)
        by = {}
        for pj in res["materializations"]:
            t = _types_of(pj)
            if "order.placed" in t:
                by["order"] = t
            elif "courier.shift_started" in t:
                by["courier"] = t
            elif "vehicle.returned" in t:
                by["vehicle"] = t
        assert set(by) == {"order", "courier", "vehicle"}, [sorted(_types_of(p)) for p in res["materializations"]]
        assert set(by["order"]) == {"order.placed", "order.assigned", "order.delivered"}, by["order"]
        assert {"courier.shift_started", "courier.shift_ended", "order.assigned", "order.delivered"} <= set(by["courier"])
        assert by["courier"]["order.assigned"]["key"] == ["data." + nm("courier")]
        assert by["courier"]["order.assigned"]["via"] == "reference"
        assert by["vehicle"]["order.assigned"]["key"] == ["data." + nm("vehicle")]
        assert not any(r["member"] and r["field"] == "data." + nm("host") for r in res["references"])


def test_a_transfer_is_about_both_its_accounts_and_is_drafted_so(tmp_path):
    """A transfer names two accounts, each of its own kind: the account materialization takes it once for each, drafted as
    each([from, to]), and the workbench folds it into both accounts."""
    from ergostat.numbers.projinfer import draft as dr
    from ergostat.spec import workbench as wb
    times, rows, _ = _dispatch()
    res = inf.infer(times, rows)
    (pj,) = [p for p in res["materializations"] if "account.opened" in _types_of(p)]
    v = _types_of(pj)["transfer.posted"]
    assert v["any"] and sorted(v["key"]) == ["data.from", "data.to"], v
    d = dr.candidate(pj, rows, dr.presence(rows, inf.cls_of_row), list(res["classes"]))
    assert "each([data.to, data['from']])" in d["yaml"] or "each([data['from'], data.to])" in d["yaml"], d["yaml"]
    (tmp_path / "ergostat.yaml").write_text("name: t\nmaterializations:\n  account:\n"
                                            + textwrap.indent(d["yaml"], "    "))
    kind = mdl.load(tmp_path).spec.items["account"]
    e = {"id": "x", "time": 1.0, "source": "bank", "type": "transfer.posted", "data": {"from": "A1", "to": "B2"}}
    assert sorted(kind.keys_of(e)) == ["A1", "B2"]
    items, *_ = wb.fold_all(kind, [e])
    assert sorted(items) == ["A1", "B2"]


def test_a_kind_named_by_anothers_ids_with_a_life_of_its_own_is_a_relation_not_a_merge():
    """A rollout named by the run that built it (its run's number, from another source), most runs rolled out:
    contained one way, and it lives a life of its own (started, progressing, completed): a relation, two materializations.
    A run's finishing, also contained one way (not every run finished yet), is one kind of event: a step of the run."""
    rng = random.Random(8)
    evs = []
    for run in range(100, 260):
        t = run * 900.0
        evs.append((t, "ci", "run.started", {"run": run, "sha": f"{rng.getrandbits(40):x}"}))
        if run < 250:
            evs.append((t + 300, "ci", "run.finished", {"run": run, "ok": "yes"}))
            if rng.random() < 0.6:
                evs.append((t + 400, "cd", "rollout.started", {"run": run, "replicas": rng.randint(2, 9)}))
                for k in range(rng.randint(1, 3)):
                    evs.append((t + 450 + 30 * k, "cd", "rollout.progress", {"run": run, "pct": rng.randint(10, 95)}))
                evs.append((t + 600, "cd", "rollout.completed", {"run": run}))
    evs.sort(key=lambda x: x[0])
    rows = [flat.flatten({"id": f"e{i}", "type": typ, "source": src, "data": d}) for i, (_, src, typ, d) in enumerate(evs)]
    res = inf.infer([x[0] for x in evs], rows)
    kinds = sorted(sorted(_types_of(p)) for p in res["materializations"])
    assert kinds == [["rollout.completed", "rollout.progress", "rollout.started"], ["run.finished", "run.started"]], kinds
    (rel,) = res["relations"]
    assert rel["from"].startswith("cd/") and rel["to"].startswith("ci/"), rel
    (ro,) = [p for p in res["materializations"] if "rollout.started" in _types_of(p)]
    assert [(x["relation"], x["to"]) for x in ro["links"]] == [("child", rel["to"])]
    from ergostat.numbers.projinfer import draft as dr
    text = dr.related("key: run\nfields: {run: null}\n", [{"field": "run", "to": "run"}, {"field": "nope", "to": "x"}])
    assert "relations:\n  run:\n    materialization: run\n    precedence: false\n    inferred: ergostat.model-change/new" \
        in text and "nope" not in text, text


def test_modelling2_drafts_associations_with_their_role_cardinality_and_source(tmp_path):
    """docs/proposals/associations.md section 4: a drafted relation is an association stamped inferred, with the
    cardinality step 4 counted (a part of its key: N:1; one object each: 1:1; else left to the index's count), and the
    events about objects of two kinds (overlap) an association made from them, on the kind whose own events they are."""
    import yaml as y

    from ergostat.library.run import modelling2 as m2_
    from ergostat.numbers.projinfer import draft as dr
    text = dr.related("key: step\nfields: {step: null, run: null, node: null, host: null}\n",
                      [{"field": "run", "to": "run", "relation": "parent"},
                       {"field": "node", "to": "node", "relation": "reference", "why": "one of its objects each (1:1)"},
                       {"field": "host", "to": "host", "relation": "reference", "why": "several of its objects at once"},
                       {"field": None, "to": "courier", "relation": "overlap", "from": "order.assigned"}])
    rel = y.safe_load(text)["relations"]
    assert rel["run"]["cardinality"] == "N:1" and rel["node"]["cardinality"] == "1:1"
    assert "cardinality" not in rel["host"]                          # (not counted by step 4: the index counts it)
    assert rel["courier"] == {"materialization": "courier", "role": "named with", "from": "order.assigned",
                              "inferred": "ergostat.model-change/new"}
    # overlap: the dispatch's assignments are the orders' own and about couriers and vehicles too
    times, rows, _ = _dispatch()
    res = inf.infer(times, rows)
    drafts = {}
    for pj in res["materializations"]:
        t = _types_of(pj)
        name = "order" if "order.placed" in t else "courier" if "courier.shift_started" in t else \
            "vehicle" if "vehicle.returned" in t else pj["id"]
        drafts[name] = {"why": None, "links": [], "_own": [c for c, x in pj["classes"].items() if x["via"] != "reference"],
                        "_via": [c for c, x in pj["classes"].items() if x["via"] == "reference"]}
    m2_.overlap_links(drafts)
    made = {(x["to"], x["from"]) for x in drafts["order"]["links"] if x["relation"] == "overlap"}
    assert ("courier", "order.assigned") in made and ("vehicle", "order.assigned") in made, drafts["order"]["links"]
    # written, it folds: an assignment links its order to its courier
    model = ("materializations:\n  order:\n    query: type.startswith('order.')\n    key: order\n    fields:\n"
             "      order: text\n    events:\n      any:\n        when: true\n        order: data.order\n"
             "    relations:\n      courier: {materialization: courier, role: named with, from: order.assigned, inferred: true}\n"
             "  courier:\n    query: type == 'order.assigned'\n    key: courier\n    fields:\n      courier: text\n"
             "    events:\n      any:\n        when: true\n        courier: data.courier\n")
    (tmp_path / "ergostat.yaml").write_text(model)
    from ergostat.spec.itemindex import index_for
    from ergostat.store import Project
    p = Project(mdl.load(tmp_path))
    p.events.add("order.assigned", source="dispatch", data={"order": "o1", "courier": "c1"})
    ix = index_for(p.events, p.model.spec, False)
    ix.catch_up(p.events)
    assert ix.links_from(["o1"]) == [("o1", "courier", "c1")]


def test_the_chance_of_an_overlap_is_the_hypergeometric_tail():
    from math import comb

    from ergostat.numbers.projinfer import joins as jn
    for U, K, n in ((30, 8, 6), (50, 20, 12), (12, 12, 5)):
        for x in range(0, min(K, n) + 1):
            exact = sum(comb(K, k) * comb(U - K, n - k) for k in range(x, min(K, n) + 1)) / comb(U, n)
            assert abs(jn.tail(x, U, K, n) - exact) < 1e-9, (U, K, n, x)
    assert jn.bh([0.001, 0.2, 0.004, 0.03], q=0.05) == {0, 2, 3}


def _lifecycles(n: int = 300, seed: int = 2):
    """Orders through placed, paid, shipped (a tenth cancelled), each with its customer and region, interleaved."""
    rng = random.Random(seed)
    evs = []
    for i in range(n):
        t = i * 20.0 + rng.random() * 5
        cust, region = f"c{rng.randrange(40)}", rng.choice(["eu", "us", "ap"])
        steps = ["placed", "cancelled"] if i % 10 == 0 else ["placed", "paid", "shipped"]
        for s in steps:
            t += rng.expovariate(1 / 60)
            evs.append((t, f"o{i}", s, {"data.order": f"o{i}", "data.customer": cust, "data.region": region,
                                        "data.amount": str(rng.randrange(10, 500)), "data.req": f"r{rng.random()}"}))
    return sorted(evs)


def test_the_score_prefers_the_true_objects_to_a_merge_a_split_and_no_key():
    """The score (score.py): fitted on the earlier events, scored on the later; the true key codes them shortest, and
    each wrong key (one object for all, one an event, two objects merged, each cut in two) longer."""
    from ergostat.numbers.projinfer import score as sc
    evs = _lifecycles()

    def bits(obj, keys=()):                 # (keys: the fields the alternative names its objects by)
        return sc.code([(t, obj(o, n), k, None, v) for n, (t, o, k, v) in enumerate(evs)], key_fields=set(keys))
    truth = bits(lambda o, n: o, ["data.order"])
    assert truth["events"] and truth["bits"] < truth["raw"]
    for name, wrong in {"one object": lambda o, n: "x", "one an event": lambda o, n: n,
                        "two merged": lambda o, n: str(int(o[1:]) // 2), "cut in two": lambda o, n: f"{o}/{n % 2}",
                        "left unexplained": lambda o, n: None}.items():
        assert bits(wrong, ["data.order"] if name == "cut in two" else [])["bits"] > truth["bits"], name
    # the constraints hold the later events to what the earlier showed: ids reused once the fit is over (numbers that
    # restart) are objects born twice, their customer changed
    reused = bits(lambda o, n: f"o{int(o[1:]) % 165}", ["data.order"])["constraints"]
    assert reused.get("second birth", 0) > 50 and reused.get("merges", 0) > 50, reused
    assert not truth["constraints"].get("second birth") and not truth["constraints"].get("merges"), truth
    got = sc.posterior({"a": 10.0, "b": 11.0})
    assert abs(got["a"] - 2 / 3) < 1e-9 and sc.best({"a": 10.0, "b": 11.0})[0] == "a"


def test_the_evidence_of_objects_is_against_chance():
    """score.evidence: an order's id shows a bounded life, its kinds of event in order, its customer determined by it
    and the same in each window; a field of random values (an amount), a few hosts (a constant's like) and a customer
    holding several orders show none of it or less, and the object-ness log-odds ranks them so."""
    from ergostat.numbers.projinfer import score as sc
    evs = _lifecycles()
    for t, o, k, v in evs:
        v["data.host"] = f"h{int(o[1:]) % 3}"

    def ev(obj, keys):
        return sc.evidence([(t, obj(o, v), k, None, v) for t, o, k, v in evs], set(keys))
    truth = ev(lambda o, v: o, ["data.order"])
    assert truth["life"] > 2 and truth["order"] > 0.5 and truth["fd"] >= 0.9 and truth["stab"] == 1.0, truth
    amount = ev(lambda o, v: v["data.amount"], ["data.amount"])
    host = ev(lambda o, v: v["data.host"], ["data.host"])
    merged = ev(lambda o, v: v["data.customer"], ["data.customer"])
    for name, e in (("amount", amount), ("host", host)):
        assert abs(e["life"]) < 0.3 and abs(e["order"]) < 0.1 and e["fd"] < 0.1, (name, e)
    assert merged["life"] < truth["life"] and merged["order"] < truth["order"] and merged["fd"] < truth["fd"], merged
    bits = {n: sc.objectness(e, None)["bits"] for n, e in (("truth", truth), ("amount", amount), ("host", host),
                                                           ("merged", merged))}
    assert bits["truth"] > max(bits["amount"], bits["host"], bits["merged"]) + 5, bits
    assert sc.evidence([(t, o, k, None, v) for t, o, k, v in evs], {"data.order"}) == truth      # (deterministic)


def test_a_class_is_keyed_by_the_field_with_evidence_over_a_random_one():
    """A document updated by many editors, each at random: the editor field holds more values, but its groups are no
    more than chance; the document's id lives a while and is the same in each window. With the evidence on
    (infer.KEY_EVIDENCE, on in use), the document is the key; off, the field of more values is (as before)."""
    rng = random.Random(5)
    rows, times = [], []
    editors = [f"ed{k}" for k in range(150)]
    t = 0.0
    for d in range(12):
        start = d * 3000.0
        for k in range(40):
            t = start + k * 90 + rng.random() * 30
            rows.append(flat.flatten({"id": f"e{len(rows)}", "type": "doc.updated", "source": "docs",
                                      "data": {"doc": f"D{d:03d}", "editor": rng.choice(editors),
                                               "chars": rng.randrange(10, 9000)}}))
            times.append(t)
    order = sorted(range(len(rows)), key=lambda i: times[i])
    got, was = {}, inf.KEY_EVIDENCE
    for on in (None, 2.0):
        inf.KEY_EVIDENCE = on
        try:
            res = inf.infer([times[i] for i in order], [rows[i] for i in order])
        finally:
            inf.KEY_EVIDENCE = was
        (s,) = res["subjects"].values()
        got[on] = s["key"]
    assert got[2.0] == ["data.doc"], got
    assert got[None] == ["data.editor"], got


def test_a_state_field_is_chosen_by_what_it_predicts():
    """One kind of event whose status field moves each object through its life: it is the state, never a field drawn
    at random; and the score (infer.SCORE_STATE, off in use) chooses it too, coding the events shorter."""
    rng = random.Random(4)
    rows, times = [], []
    for i in range(200):
        t = i * 30.0
        for s in ("open", "review", "done"):
            t += rng.random() * 40 + 1
            rows.append(flat.flatten({"id": f"e{len(rows)}", "type": "ticket.changed", "source": "desk",
                                      "data": {"ticket": f"T-{i}", "status": s, "lane": rng.choice("abcde"),
                                               "who": f"u{i % 9}"}}))
            times.append(t)
    order = sorted(range(len(rows)), key=lambda i: times[i])
    for score in (False, True):
        inf.SCORE_STATE = score
        try:
            res = inf.infer([times[i] for i in order], [rows[i] for i in order])
        finally:
            inf.SCORE_STATE = False
        (pj,) = [x for x in res["materializations"] if x["items"] >= 100]
        assert pj["state_field"] == "data.status", (score, pj["state_field"], pj["state_alternatives"])
        assert pj["states"]["start"] == ["open"] and pj["states"]["finished"] == ["done"]


def test_a_validated_candidate_says_its_confidence_and_score_held_out(tmp_path, monkeypatch):
    """The validator scores each variant on the sample's later events, fitted on its earlier ones, and records the
    chosen one's posterior against the others and against leaving the events unexplained."""
    p = project(tmp_path, "{accept: owner}")
    orders(p, 60)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    (v,) = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.validated") if "confidence" in e["data"]]
    assert 0 < v["confidence"] <= 1 and v["held_out"]["events"] > 0, v
    assert v["saved_per_event"] > 0 and v["bits_per_event"] > 0, v
    assert "confidence" in p.model.spec.items["ergostat.candidate"].show


def test_two_candidates_taking_the_same_events_with_the_same_keys_are_one():
    """The validator's check across candidates: one taking most of another's events with mostly its keys is the same
    materialization again, and the one predicting its held-out events less well is turned away; two naming one id but
    taking other events (a CI run, the rollout named by it) are two."""
    a = {"id": "a", "name": "order", "state": "validated", "keys": list("abcdef"), "target": [f"e{i}" for i in range(20)],
         "score": {"saved": 5.0}}
    b = {**a, "id": "b", "name": "order-2", "target": [f"e{i}" for i in range(15)], "score": {"saved": 3.0}}
    c = {**b, "id": "c", "name": "rollout", "target": [f"r{i}" for i in range(15)]}
    assert m2.duplicate(b, [a, b])["name"] == "order"
    assert m2.duplicate(a, [a, b]) is None                   # (the better one is kept)
    assert m2.duplicate(c, [a, c]) is None                   # other events: another kind of object named by one id


def _det_records(tmp_path: Path) -> list[list[dict]]:
    """Two small records as a stream delivers them: orders beside jobs keyed by three fields; feature flags among builds."""
    out = []
    for n, fill in enumerate([lambda p: (orders(p, 60), _jobs(p, 120)), lambda p: flags(p, 80, noise=2)]):
        (tmp_path / f"rec{n}").mkdir()
        p = project(tmp_path / f"rec{n}")
        fill(p)
        out.append([{k: e.get(k) for k in ("id", "time", "type", "source", "item", "causedby", "data")}
                    for e in p.events.query(n=None)])
    return out


def _det_infer(records: list[list[dict]], order: list[int]) -> dict:
    """The inference as modelling2 runs it (the record folded in two chunks, the key search when a family is due, the
    candidates drafted and validated), on each record of ``order`` in turn in this process: each one's drafts and
    candidates as text, by its index."""
    import tempfile
    got: dict = {}
    for k in order:
        with tempfile.TemporaryDirectory(prefix="m2det-") as tmp:
            d = Path(tmp)
            (d / "ergostat.yaml").write_text("name: det\n")
            (d / "state").mkdir()
            p =Project(mdl.load(d), d / "state")
            db = d / "infer.db"
            evs = [{**e, "seq": i + 1} for i, e in enumerate(records[k])]
            half = len(evs) // 2
            for part in (evs[:half], evs[half:]):
                st.fold(p, events=part, path=db)
                with st.opened(p, db) as c:
                    due = st.families_due(c)
                if due:
                    m2.search(None, db)
                    m2.draft_candidates(p, db)
                    m2.validate_all(p, 0.95, most=1000, path=db)
            with st.opened(p, db) as c:
                drafts, cands = st.meta(c, "drafts", {}), st.meta(c, "candidates", {})
        for x in cands.values():
            x.pop("checked", None)                     # (when it was checked: a time)
        got.setdefault(str(k), []).append(json.dumps({"drafts": drafts, "candidates": cands}, sort_keys=True))
    return got


def test_the_inference_is_the_same_whatever_the_hash_seed_and_whatever_ran_before(tmp_path):
    """Same events in, same materializations out: under other hash seeds (a set's order differs with them), and with
    another record inferred before it in the same process (nothing of one search is left for the next)."""
    import os
    import subprocess
    import sys
    records = _det_records(tmp_path)
    assert all(len(r) > 300 for r in records)
    f = tmp_path / "records.json"
    f.write_text(json.dumps(records))
    here = _det_infer(records, [0, 1, 0, 1])
    assert here["0"][0] == here["0"][1] and here["1"][0] == here["1"][1]
    assert '"state": "validated"' in here["0"][0] and '"state": "validated"' in here["1"][0]   # (it found something)
    code = ("import json, sys; from tests import test_modelling2 as t; "
            "print(json.dumps(t._det_infer(json.load(open(sys.argv[1])), json.loads(sys.argv[2]))))")
    root = Path(__file__).resolve().parents[1]
    for seed, order in (("1", [1, 0]), ("2", [0, 1])):
        r = subprocess.run([sys.executable, "-c", code, str(f), json.dumps(order)], cwd=root, capture_output=True,
                           text=True, env={**os.environ, "PYTHONHASHSEED": seed}, timeout=600)
        assert r.returncode == 0, r.stderr[-3000:]
        there = json.loads(r.stdout.strip().splitlines()[-1])
        assert there["0"] == here["0"][:1] and there["1"] == here["1"][:1], seed


# ---- ids inside strings: template mining (docs/proposals/modelling2-inference.md, step 8)

from ergostat.numbers.projinfer import templates as tp  # noqa: E402


def _logs(p: Project | None = None, n: int = 120, seed: int = 11):
    """A worker's log lines, one kind of event: jobs queued, started on a worker and finished, their ids only inside
    the message ("Job 4f2a1c started on w-3"); cache readings as log lines too; a host at random."""
    rng = random.Random(seed)
    evs = []
    t0 = time.time() - 7200
    for k in range(n):
        j = "".join(rng.choice("0123456789abcdef") for _ in range(6))
        t = t0 + k * 40 + rng.random()
        for msg in (f"Job {j} queued by u{rng.randint(1000, 1020)}", f"Job {j} started on w-{rng.randint(1, 9)}",
                    f"Job {j} finished in {rng.randint(5, 9000)} ms"):
            evs.append((t, {"level": "info", "msg": msg, "host": f"h{rng.randint(1, 6)}"}))
            t += rng.uniform(10, 300)
        if k % 3 == 0:
            evs.append((t0 + k * 40 + 5, {"level": "debug", "msg": f"Cache hit ratio {rng.random():.3f} over "
                                                                 f"{rng.randint(100, 900)} lookups",
                                          "host": f"h{rng.randint(1, 6)}"}))
    evs.sort(key=lambda x: x[0])
    if p is not None:
        for t, data in evs:
            p.events.add("log", source="worker", at=t, data=data)
    return evs


def test_a_message_field_is_mined_into_templates_and_its_ids():
    m = tp.Miner()
    for _, data in _logs():
        m.add_row(flat.flatten({"type": "log", "source": "worker", "data": data}))
    msgs = m.messages()
    assert list(msgs) == ["data.msg"]                       # (the level and the host: single words, never mined)
    got = {" ".join(t) for t in msgs["data.msg"].values()}
    assert {"Job <*> queued by <*>", "Job <*> started on <*>", "Job <*> finished in <*> ms",
            "Cache hit ratio <*> over <*> lookups"} == got
    row = tp.derive({"data.msg": "Job 4f2a1c started on w-3"}, msgs)
    (k,) = [k for k, t in msgs["data.msg"].items() if t[2] == "started"]
    assert row["data.msg~tpl"] == f"t{k}"
    assert row[f"data.msg~tpl{k}.1"] == "4f2a1c" and row[f"data.msg~tpl{k}.4"] == "w-3"
    assert tp.derive({"data.msg": "something else entirely here"}, msgs) == {"data.msg": "something else entirely here"}
    kept = tp.Miner.load(json.loads(json.dumps(m.dump())))   # (kept between folds as JSON)
    assert kept.messages() == msgs


def test_prose_is_not_a_message_and_its_mining_stops():
    rng = random.Random(3)
    words = [f"w{''.join(rng.choice('abcdefgh') for _ in range(5))}" for _ in range(400)]
    m = tp.Miner()
    for _ in range(600):
        m.add("data.body", " ".join(rng.choice(words) for _ in range(rng.randint(4, 12))))
    assert m.messages() == {}
    assert m.f["data.body"]["free"] == 1 and m.f["data.body"]["tpl"] == []      # (bounded: nothing kept for it)


def test_the_expressions_of_a_template_and_its_ids_read_them_in_the_materialization_language():
    from ergostat.spec import handlers as hd
    t = ["Job", tp.WILD, "started", "on", tp.WILD]
    env = {"data": {"msg": "Job 4f2a1c, started on w-3."}}
    key = hd.compile_value(tp.expr("data.msg", 1))
    assert hd.evaluate(key, env) == "4f2a1c" and hd.evaluate(hd.compile_value(tp.expr("data.msg", 4)), env) == "w-3"
    when = hd.compile_value(" and ".join(tp.when("data.msg", t)))
    assert hd.evaluate(when, env) is True
    for other in ("Job 4f2a1c started on", "Job 4f2a1c started on w-3 now", "Job 4f2a1c queued on w-3", None):
        assert not hd.evaluate(when, {"data": {"msg": other}}), other
    assert hd.evaluate(key, {"data": {"msg": "Job"}}) is None


def test_an_id_inside_a_message_is_a_key_drafted_and_folded(tmp_path, monkeypatch):
    """The jobs inside one kind of log event: each template a kind of event, keyed by the id in its message, drafted
    in the materialization language (no new function) and folded into one object a job."""
    p = project(tmp_path)
    _logs(p)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    p = again(p)
    from ergostat.spec import workbench as wb
    got = [(n, k) for n, k in p.model.spec.items.items() if not n.startswith("ergostat.") and k.key is not None]
    assert [n for n, _ in got] == ["job"], [n for n, _ in got]
    kind = got[0][1]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "data.msg.split()[1]" in text and "data.msg.split()[2] == 'started'" in text, text
    items, *_ = wb.fold_all(kind, p.events.query(n=None, source="worker"))
    assert len(items) == 120


def test_a_numeric_key_and_a_relation_to_it_are_drafted_as_text_and_fold(tmp_path):
    """aws-sim's ids are numbers: an item's id and a relation's link are text (the fold refuses a number there), so a
    drafted key whose values are numbers, and a drafted relation's field, read them with str()."""
    import yaml as y

    from ergostat.numbers.projinfer import draft as dr
    from ergostat.spec import workbench as wb
    from ergostat.spec.itemindex import index_for
    rng = random.Random(6)
    evs = [("customer.created", j * 5.0, {"cid": 500 + j, "tier": rng.choice(["gold", "basic"])}) for j in range(20)]
    for k in range(200):
        inv, cust = 1000 + k, 500 + k % 20
        for j, typ in enumerate(("invoice.issued", "invoice.sent", "invoice.paid")):
            data = {"id": inv, "customer": cust, "amount": rng.randint(10, 900)} if j == 0 else {"id": inv}
            evs.append((typ, 200 + k * 60.0 + j * 20 + rng.random(), data))
    evs.sort(key=lambda x: x[1])
    rows = [flat.flatten({"id": f"e{n}", "type": typ, "source": "billing", "data": data})
            for n, (typ, _, data) in enumerate(evs)]
    times = [t for _, t, _ in evs]
    res = inf.infer(times, rows)
    pj = next(x for x in res["materializations"] if any("invoice." in c for c in x["classes"]))
    d = dr.candidate(pj, rows, dr.presence(rows, inf.cls_of_row), list(res["classes"]))
    body = y.safe_load(d["yaml"])
    keyf = body["key"]
    assert all(str(e[keyf]).startswith("str(") for e in body["events"].values()), d["yaml"]
    cust = d["paths"]["data.customer"]
    text = dr.related(d["yaml"], [{"field": cust, "to": "customer", "relation": "reference"}])
    body = y.safe_load(text)
    assert body["relations"][cust]["materialization"] == "customer"
    assert any(str(e.get(cust, "")).startswith("str(") for e in body["events"].values()), text
    model = {"materializations": {"invoice": body, "customer": {
        "query": "type == 'customer.created'", "key": "customer", "fields": {"customer": None},
        "events": {"created": {"when": "true", "customer": "str(data.cid)"}}}}}
    (tmp_path / "ergostat.yaml").write_text(y.safe_dump(model, sort_keys=False))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    p = Project(m)
    for typ, t, data in evs:
        p.events.add(typ, source="billing", at=1.7e9 + t, data=data)
    items, *_ = wb.fold_all(p.model.spec.items["invoice"], p.events.query(n=None, source="billing"))
    assert len(items) == 200 and not any(it.refused for it in items.values())
    assert items["1000"].fields[keyf] == "1000", items["1000"].fields
    ix = index_for(p.events, p.model.spec, False)
    ix.catch_up(p.events)
    assert ("1000", cust, "500") in ix.links_from(["1000"])


def _statuses(seed: int = 8, minutes: int = 240):
    """Four autoscalers posting their status every minute (a uid, a name their deployment shares, a fixed spec, a
    replica count held for a while then changed), their deployments now and then under the same names, and a metric
    series every minute (a target group's request counts and latencies, new at every reading)."""
    rng = random.Random(seed)
    names = ["web", "api", "search", "checkout"]
    uid = {n: f"{rng.getrandbits(64):016x}-hpa" for n in names}
    dep = {n: f"{rng.getrandbits(64):016x}-dep" for n in names}
    reps = {n: 3 for n in names}
    rows, times = [], []

    def add(t, typ, data):
        rows.append(flat.flatten({"id": f"e{len(rows)}", "type": typ, "source": "k8s", "data": data}))
        times.append(t)
    rv = 1
    for m in range(minutes):
        for n in names:
            if rng.random() < 0.08:
                reps[n] = max(2, min(12, reps[n] + rng.choice([-1, 1])))
            rv += 1
            add(m * 60.0 + rng.random(), "watch", {"type": "MODIFIED" if m else "ADDED", "object": {
                "kind": "HorizontalPodAutoscaler", "metadata": {"name": n, "uid": uid[n], "resourceVersion": str(rv)},
                "spec": {"maxReplicas": 10 + 5 * names.index(n), "target": n},
                "status": {"currentReplicas": reps[n], "cpu": rng.randint(20, 90)}}})
            if rng.random() < 0.05:
                rv += 1
                add(m * 60.0 + 5 + rng.random(), "watch", {"type": "MODIFIED", "object": {
                    "kind": "Deployment", "metadata": {"name": n, "uid": dep[n], "resourceVersion": str(rv)},
                    "spec": {"replicas": reps[n], "image": f"{n}:v{rng.randint(1, 3)}"},
                    "status": {"updatedReplicas": reps[n]}}})
            add(m * 60.0 + 30 + rng.random(), "metrics", {"group": f"tg-{n}", "requests": rng.randint(100, 9000),
                                                          "p50": round(rng.uniform(0.01, 0.2), 4),
                                                          "errors": rng.randint(0, 40)})
    order = sorted(range(len(rows)), key=lambda i: times[i])
    return [times[i] for i in order], [rows[i] for i in order]


def test_an_object_reporting_its_status_on_a_beat_is_not_a_metric_series():
    """Values only: the autoscalers post a status every minute, as a metric series does, but one key each (their uid,
    not the name a deployment shares), their spec fixed and a replica count held for a while: objects, their every
    status event theirs. The target groups' readings stay readings."""
    times, rows = _statuses()
    res = inf.infer(times, rows)
    hpa = [pj for pj in res["materializations"] for c, v in pj["classes"].items() if "HorizontalPodAutoscaler" in c]
    assert hpa, res["subjects"]
    c, v = next((c, v) for c, v in hpa[0]["classes"].items() if "HorizontalPodAutoscaler" in c)
    assert not v["reading"] and v["key"] == ["data.object.metadata.uid"], (v["key"], v.get("status"))
    assert hpa[0]["items"] == 4
    reads = [v for pj in res["materializations"] for c, v in pj["classes"].items() if c.startswith("k8s/metrics")]
    assert reads and all(v["reading"] for v in reads), reads
    st_ = inf.status_stats(rows, times, {k: ix for k, ix in hpa[0]["_item_rows"].items()}, v["key"])
    assert inf.reports_status(st_) and st_["state"] >= 1 and st_["attrs"] >= 1, st_


def _drift_orders(p: Project, start: int, n: int, at: float, how: str) -> None:
    """More orders after the change upstream: ``rename`` (customer -> customer_ref), ``newkind`` (an order.noted
    event naming each order by ``ref``), ``keyformat`` (ORD:1000 for ord-1000)."""
    rng = random.Random(start)
    if how == "keyformat":                         # the orders under way when it changed: their next event in the new form
        for i in range(start - n, start):
            p.events.add("order.shipped", source="shop", at=at + start * 30 - 5 + rng.random(),
                         data={"order_id": f"ORD:{1000 + i}", "status": "shipped", "total": round(10 + i * 1.5, 2),
                               "customer": f"cust-{i % 7}"})
    for i in range(start, start + n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        if how == "keyformat":
            oid = oid.upper().replace("-", ":")
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            d = {"order_id": oid, "status": s, "total": round(10 + i * 1.5, 2)}
            d["customer_ref" if how == "rename" else "customer"] = cust
            p.events.add(f"order.{s}", source="shop", at=at + i * 30 + k * 7 + rng.random(), data=d)
            if how == "newkind" and k == 1:
                p.events.add("order.noted", source="shop", at=at + i * 30 + k * 7 + 3, data={"ref": oid, "note": "ok"})


def _written_orders(tmp_path, monkeypatch, with_="{accept: all}") -> Project:
    p = project(tmp_path, with_)
    orders(p, 60, at=time.time() - 7200)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    p = again(p)
    assert "order" in p.model.spec.items
    assert m2.main(["drift"]) == 0                     # the healer's reference: the sample it was written on
    return p


def _heal(p: Project, how: str, rounds: int = 4) -> Project:
    t = time.time() - 3600
    for r in range(rounds):
        _drift_orders(p, 60 + r * 30, 30, t, how)
        assert m2.main(["fold"]) == 0 and m2.main(["drift"]) == 0
        jd.run(p, "judge")
        p = again(p)
    assert m2.main(["drift"]) == 0
    return again(p)


def test_a_renamed_field_is_healed_in_place_by_its_values(tmp_path, monkeypatch):
    """Upstream renames customer to customer_ref: the healer finds the order materialization's score fell (the field no
    longer carried), finds the new field by its values (the same customers), and writes (old or new) through the judge
    under accept: all, additive: the materialization keeps its name and its items, and the candidate says healed, what and
    why."""
    p = _written_orders(tmp_path, monkeypatch)
    p = _heal(p, "rename")
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "data.customer or data.customer_ref" in text, text
    healed = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["what"] == "renamed-field" and healed[0]["kind"] == "additive", healed
    assert "customer_ref" in healed[0]["why"]
    assert not [n for n in p.model.spec.items if n.startswith("order-v")]    # nothing breaking
    from ergostat.spec import workbench as wb
    items, *_ = wb.fold_all(p.model.spec.items["order"], p.events.query(n=None, source="shop"))
    late = [it for k, it in items.items() if int(str(k).split("-")[-1]) >= 1060]
    assert late and all(it.fields.get("customer") for it in late)


def test_a_new_kind_of_event_about_its_objects_is_added(tmp_path, monkeypatch):
    p = _written_orders(tmp_path, monkeypatch)
    p = _heal(p, "newkind")
    healed = [e["data"] for e in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["what"].startswith("new-kind"), healed
    k = p.model.spec.items["order"]
    e = next(x for x in p.events.query(n=None, type="order.noted"))
    assert k.reads(e) and k.keys_of(e) == [e["data"]["ref"]]


def test_a_key_format_change_is_a_new_version_beside_the_old_and_waits_while_a_goal_reads_it(tmp_path, monkeypatch):
    """The key's format changes upstream (ORD:1000 for ord-1000): no additive repair restores the score (objects born
    mid-life), so a breaking change is proposed, a new version beside the old; under accept: all it is written unless
    something reads the old materialization: with a stock counting its items, it waits for the owner."""
    from ergostat.library.run import modelling2 as m2_
    p = _written_orders(tmp_path, monkeypatch)
    model = tmp_path / "ergostat.yaml"
    model.write_text(model.read_text() + "stocks:\n  open-orders:\n    unit: orders\n    sensor:\n"
                                         "      materialization: order\n      state: created\n")
    p = again(p)
    assert m2_.dependents(p.model.spec, "order") == ["stock.open-orders"]
    p = _heal(p, "keyformat")
    made = [x for x in pr.stored(p).values() if (x.get("heals") or {}).get("kind") == "breaking"]
    assert made, [x.get("title") for x in pr.stored(p).values()]
    assert made[0]["heals"]["version"] == "order-v2" and made[0]["heals"]["owner"]
    assert "order-v2" not in p.model.spec.items                  # the owner's: never written by policy
    assert jd.owners(made[0], everything=True)


def test_without_change_nothing_is_healed(tmp_path, monkeypatch):
    p = _written_orders(tmp_path, monkeypatch)
    t = time.time() - 3600
    for r in range(4):
        _drift_orders(p, 60 + r * 30, 30, t, "none")
        assert m2.main(["fold"]) == 0 and m2.main(["drift"]) == 0
    assert not p.events.query(n=None, type="ergostat.candidate.drifting")
    assert not [x for x in pr.stored(p).values() if x.get("heals")]


def test_a_key_format_change_with_nothing_reading_it_is_written_as_a_new_version_under_accept_all(tmp_path, monkeypatch):
    p = _written_orders(tmp_path, monkeypatch, "{accept: all, shadow-windows: 0}")   # (a re-key: no window in shadow)
    p = _heal(p, "keyformat")
    assert "order-v2" in p.model.spec.items and "order" in p.model.spec.items      # beside the old, not over it
    k = p.model.spec.items["order-v2"]
    e = p.events.query(n=None, source="shop")
    assert {x for ev in e if k.reads(ev) for x in k.keys_of(ev)} >= {"ord1061"}  # ORD:1061 and ord-1061: one object
    healed = [x["data"] for x in p.events.query(n=None, type="ergostat.candidate.healed")]
    assert healed and healed[0]["kind"] == "breaking" and healed[0]["version"] == "order-v2"
    assert p.events.query(n=1, type="ergostat.candidate.retired")


# ---- keys the dots cannot say (a Kubernetes annotation's deployment.kubernetes.io/revision), and a change of several
# turned away for one of them (the owner's aws-sim under modelling3, 2026-12-03)

def test_a_key_with_dots_slashes_or_spaces_is_one_key_drafted_in_bracket_form():
    from ergostat.numbers.projinfer import draft as dr
    from ergostat.spec import handlers as hd
    e = {"type": "k8s.watch", "data": {"object": {"metadata": {
        "annotations": {"deployment.kubernetes.io/revision": "3"},
        "labels": {"app.kubernetes.io/name": "web", "team name": "core", "pod-template-hash": "7f9c"}}},
        "items": [{"a.b": 1}, {"a.b": 2}], "sub": [{"m": {"x.y": 5}}]}}
    row = flat.flatten(e)
    ann = "data.object.metadata.annotations['deployment.kubernetes.io/revision']"
    assert ann in row and row[ann] == "3"
    assert flat.split(ann)[-1] == "['deployment.kubernetes.io/revision']" and flat.split(ann)[:4] == \
        ["data", "object", "metadata", "annotations"]
    assert "data.object.metadata.labels.pod-template-hash" in row            # (a hyphen is no dot: as it was)
    want = {ann: "3", "data.object.metadata.labels['app.kubernetes.io/name']": "web",
            "data.object.metadata.labels.team name": "core", "data.items[]['a.b']": [1, 2],
            "data.sub[].m['x.y']": 5}
    for path, value in want.items():
        x = dr.expr_of(path)
        assert x is not None, path
        got = hd.evaluate(hd.compile_value(x, {"each": hd._each}), hd.env_of(e))
        assert (list(got) if not isinstance(got, (str, int)) else got) == value, (path, x, got)
    assert dr.expr_of(ann) == ann                                             # read back as it is written
    assert dr.expr_of("data.object.metadata.labels.team name") == "data.object.metadata.labels['team name']"
    taken: set = set()
    assert dr.field_name(ann, taken) == "deployment_kubernetes_io_revision"
    assert dr.field_name("data.object.metadata.labels['app.kubernetes.io/name']", taken) == "app_kubernetes_io_name"


def test_a_k8s_annotation_is_drafted_as_a_field_that_fills(tmp_path, monkeypatch):
    p = project(tmp_path)
    t = time.time() - 3600
    rng = random.Random(1)
    for i in range(40):
        for k, rev in enumerate(["1", "2", "3"]):
            p.events.add("k8s.watch", source="k8s", at=t + i * 30 + k * 7 + rng.random(),
                         data={"type": ["ADDED", "MODIFIED", "MODIFIED"][k], "object": {"kind": "Deployment",
                               "metadata": {"name": f"web-{i}", "uid": f"uid-{i:04d}a",
                                            "annotations": {"deployment.kubernetes.io/revision": rev},
                                            "labels": {"app.kubernetes.io/name": f"app{i % 5}"}},
                               "status": {"replicas": 3 + k}}})
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    failed = [x for x in pr.stored(p).values() if x["state"] == "failed"]
    assert not failed, [(x["verdict"] or {}).get("why") for x in failed]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "annotations['deployment.kubernetes.io/revision']" in text, text
    assert "annotations.deployment" not in text
    p = again(p)
    k = next(k for n, k in p.model.spec.items.items() if not n.startswith("ergostat.") and "revision" in str(
        {f: getattr(v, "text", v) for kn in k.kinds for f, v in kn.fields.items()}))
    assert k is not None


def test_a_change_of_several_turned_away_for_one_materialization_is_made_again_without_it(tmp_path, monkeypatch):
    """Three kinds of object drafted at once, one of them failing its own review: the other two are one change again
    at once, judged and written; the one that failed it is tried alone and turned away."""
    from ergostat.numbers import unexplained as ux
    p = project(tmp_path)
    orders(p, 40)
    t = time.time() - 1800
    for i in range(30):
        for k, s in enumerate(["booked", "boarded", "landed"]):
            p.events.add(f"flight.{s}", source="airline", at=t + i * 20 + k * 5,
                         data={"flight": f"FL{300 + i}", "gate": f"g{i % 5}", "phase": s})
        for k, s in enumerate(["packed", "sent", "delivered"]):
            p.events.add(f"parcel.{s}", source="post", at=t + i * 20 + k * 6 + 2,
                         data={"parcel": f"PX{900 + i}", "depot": f"d{i % 4}", "step": s})
    real = ux.materialization_findings

    def findings(kind, evs, took, got):
        out = real(kind, evs, took, got)
        if any(str(e.get("type", "")).startswith("flight.") for e in evs if e["id"] in took):
            out.append({"check": "fills", "level": "fail", "says": "gate is null on every one of 30 objects: "
                        "data.gate.x reads a path none of the events that map it carries"})
        return out
    monkeypatch.setattr(ux, "materialization_findings", findings)
    monkeypatch.chdir(tmp_path)
    assert m2.main(["fold"]) == 0 and m2.main(["keys"]) == 0
    made = {x["id"]: x for x in pr.stored(p).values()}
    titles = {x["title"]: x["state"] for x in made.values()}
    first = [x for x in made.values() if x["title"].startswith("3 materializations")]
    assert first and first[0]["state"] == "failed", titles
    assert first[0]["verdict"]["evidence"]["blamed"] == ["flight"], first[0]["verdict"]["evidence"]
    again_ = [x for x in made.values() if x["title"].startswith("2 materializations")]
    assert again_ and again_[0]["state"] in ("accepted", "verified"), titles
    assert "flight" not in again_[0]["title"]
    assert any(x["title"].startswith("materialization flight") and x["state"] == "failed" for x in made.values()), titles
    p = again(p)
    assert {"order", "parcel"} <= set(p.model.spec.items) and "flight" not in p.model.spec.items


def _named_alike(seed: int = 3, hashed: bool = False):
    """Kubernetes' shape (aws-sim, 2026-12-04): one source and type, objects of several kinds told by a field, the
    autoscaler and the Deployment of a service both named by the service, each its own uid; the autoscaler's status
    every minute, the Deployment's replicas when it scales, and an event about the autoscaler (its name and uid) when
    it rescales."""
    import hashlib
    import uuid
    rng = random.Random(seed)
    nm = (lambda x: "f" + hashlib.sha256(x.encode()).hexdigest()[:7]) if hashed else (lambda x: x)
    svcs = ["web", "api", "search", "checkout", "cart", "auth"]
    uid = {(k, s): str(uuid.UUID(int=rng.getrandbits(128))) for k in ("hpa", "dep") for s in svcs}
    evs = []
    for m in range(600):
        for s in svcs:
            t = m * 60 + rng.uniform(0, 5)
            evs.append((t, {"kind": "HorizontalPodAutoscaler", "name": s, "uid": uid["hpa", s],
                            "current": rng.randint(1, 9)}))
            if rng.random() < 0.08:
                evs.append((t + 1, {"kind": "Event", "reason": "SuccessfulRescale", "involved": s,
                                    "involved_uid": uid["hpa", s], "id": str(uuid.UUID(int=rng.getrandbits(128)))}))
                evs.append((t + 2, {"kind": "Deployment", "name": s, "uid": uid["dep", s], "replicas": rng.randint(2, 9)}))
    evs.sort(key=lambda x: x[0])
    rows = [flat.flatten({"id": f"e{i}", "type": "watch", "source": "k8s", "data": {nm(a): b for a, b in d.items()}})
            for i, (_, d) in enumerate(evs)]
    return [t for t, _ in evs], rows, nm


def test_two_kinds_of_object_named_alike_are_told_apart_by_their_own_uids():
    """aws-sim's autoscaler and Deployment of a service share its name: their classes' keys hold the same values both
    ways, and they were one materialization (with the rescale events), so no controller stood out. Each names its objects
    by its own uid too, never the other's: two kinds of object; the rescale events, naming the autoscaler's uid, are
    never the Deployment's. The same with every field name hashed."""
    from ergostat.numbers.projinfer import joins as jn
    for hashed in (False, True):
        times, rows, nm = _named_alike(hashed=hashed)
        res = inf.infer(times, rows)
        where = {}
        for i, pj in enumerate(res["materializations"]):
            for c in pj["classes"]:
                where[c] = i
        hpa = next(c for c in where if "HorizontalPodAutoscaler" in c)
        dep = next(c for c in where if "Deployment" in c)
        assert where[hpa] != where[dep], res["materializations"]
        resc = [c for c in where if "SuccessfulRescale" in c]
        assert all(where[c] != where[dep] for c in resc), res["materializations"]
    ids = {"a": {"": {"web": "web", "api": "api"}, "u": {"web": "1111-aaaa", "api": "2222-bbbb"}},
           "b": {"": {"web": "web", "api": "api"}, "u": {"web": "3333-cccc", "api": "4444-dddd"}},
           "c": {"": {"web": "web", "api": "api"}, "v": {"web": "1111-aaaa", "api": "2222-bbbb"}}}
    assert jn.identity(ids, "a", "b") is False and jn.identity(ids, "a", "c") is True and jn.identity(ids, "a", "z") is None


def test_a_family_of_readings_of_its_objects_is_never_healed_in_as_a_kind_of_event():
    """aws-sim (2026-12-04): the Deployment materialization drifted when its pods' metrics, a minute each, named it by their
    app label; the healer added them as a kind of event, and the Deployment's state became the kind of its last
    event (metrics, minute, deployment). A family whose events are readings of the objects they name (each one's at a
    steady interval) is no kind of event of their lives: never added; one that is not still is."""
    from ergostat.numbers.projinfer import heal
    body = heal.body_of("query: (source == 'k8s' and type == 'deployment')\nkey: name\nfields: {name: null}\n"
                        "events:\n  deployment: {when: source == 'k8s' and type == 'deployment', name: data.name}\n")
    evs, k = [], 0
    for m in range(30):
        for app in ("web", "api", "search"):
            k += 1
            evs.append({"id": f"m{k}", "time": 1.7e9 + 60 * m + 59, "source": "k8s", "type": "pod.metrics",
                        "data": {"labels": {"app": app}, "cpu": 0.1 * m}})
    h = {"orphans_by": {"k8s\x1fpod.metrics": {"n": 90, "fields": {"data.labels.app": 90}}}}
    assert heal.new_kind(body, h, set(), None, evs) is None
    assert heal.new_kind(body, h, set(), None)["families"] == [["k8s", "pod.metrics"]]   # (without the window: as before)
    rng = random.Random(1)
    evs2 = [{"id": f"r{i}", "time": 1.7e9 + rng.uniform(0, 1800), "source": "ci", "type": "rollout.started",
             "data": {"deployment": rng.choice(["web", "api", "search"])}} for i in range(12)]
    h2 = {"orphans_by": {"ci\x1frollout.started": {"n": 12, "fields": {"data.deployment": 12}}}}
    assert heal.new_kind(body, h2, set(), None, evs2)["families"] == [["ci", "rollout.started"]]


def test_a_materialization_drafted_again_in_shadow_is_no_duplicate_and_its_inferred_parts_wait_for_no_owner():
    """A written materialization drifting with no repair (``reinfer``: pod-ip, keying a pod and its load balancer target
    under one address, a fifth of what it reads) is drafted again from the larger record: a draft taking its events is
    its redraft, never turned away as its duplicate. The stocks modelling inferred on it are modelling's own (drafted
    again on the new version); a part the owner declared is the owner's to move."""
    from types import SimpleNamespace as NS
    spec = NS(items={"pod-ip": object(), "deployment": object()},
              stocks={"pod-ip-target": NS(inferred="ergostat.model-change/ab12"), "mine": NS(inferred=None)},
              flows={"pod-ip-new-to-target": NS(inferred="ergostat.model-change/ab12")}, auxiliaries={}, goals={})
    cands = {"a": {"name": "pod-ip", "state": "drifting", "reinfer": True, "item": "pod-ip-a"},
             "b": {"name": "deployment", "state": "drifting", "reinfer": None},
             "c": {"name": "gone", "state": "drifting", "reinfer": True}}
    assert set(m2.in_shadow(spec, cands)) == {"pod-ip"}
    assert m2.declared(spec, ["stock.pod-ip-target", "flow.pod-ip-new-to-target", "stock.mine", "dashboard.d"]) == \
        ["stock.mine", "dashboard.d"]
    assert m2._dup_of("duplicates materialization pod-ip: it takes x's events with a key already") == "pod-ip"
    assert m2._dup_of("none of its events is unexplained now") is None


def _pods(n: int = 60, seed: int = 5) -> list[dict]:
    """A Kubernetes watch: each pod ADDED Pending (its MODIFIED at times stamped first), MODIFIED again Pending then
    Running (and again Running), DELETED still saying Running; the kubelet's Events naming each pod by its
    involvedObject between."""
    rng = random.Random(seed)
    evs, t = [], 1.7e9
    for i in range(n):
        name, t0 = f"web-{i:03d}", t + i * 40 + rng.random() * 10
        first = (0, "ADDED", "Pending") if rng.random() < 0.6 else (2.5, "ADDED", "Pending")  # (watch order jitter)
        steps = [first, (2, "MODIFIED", "Pending"), (9, "MODIFIED", "Running")]
        steps += [(20 + 30 * k, "MODIFIED", "Running") for k in range(rng.randint(0, 3))]
        end = 600 + rng.random() * 600
        steps.append((end, "DELETED", "Running"))
        for dt, typ, phase in steps:
            evs.append({"time": t0 + dt, "source": "k8s", "type": "k8s.watch",
                        "data": {"type": typ, "object": {"kind": "Pod", "metadata": {"name": name, "uid": f"u{i}"},
                                                         "status": {"phase": phase}}}})
        for dt, reason in ((3, "Scheduled"), (6, "Pulled"), (8, "Started"), (end - 3, "Killing")):
            evs.append({"time": t0 + dt, "source": "k8s", "type": "k8s.watch",
                        "data": {"type": "ADDED", "object": {"kind": "Event", "reason": reason,
                                                             "metadata": {"name": f"{name}.{reason}"},
                                                             "involvedObject": {"kind": "Pod", "name": name}}}})
    evs.sort(key=lambda e: e["time"])
    for k, e in enumerate(evs):
        e["id"] = f"e{k}"
    return evs


def test_a_watched_objects_state_is_its_own_lifecycle_and_its_deletion_its_end(tmp_path, monkeypatch):
    """aws-sim's pods, with the watch's verbs not drafted as their lifecycle (``draft.WATCH`` off): the state a pod's
    own watch events say (its phase), never another kind's naming it (the kubelet's Events about it leave it as it
    was), and the DELETED event its end, though its phase still says Running: drafted so, the running pods are
    counted, the deleted ones gone (as the phase alone, a deleted pod stays Running for ever)."""
    from ergostat.numbers.projinfer import draft as dr
    from ergostat.spec import workbench as wb
    monkeypatch.setattr(dr, "WATCH", False)
    evs = _pods()
    rows = [flat.flatten(e) for e in evs]
    times = [e["time"] for e in evs]
    res = inf.infer(times, rows)
    (pj,) = [p for p in res["materializations"] if any("Pod" in c for c in p["classes"])]
    assert pj["state_field"] == "data.object.status.phase", pj["state_field"]
    # (the pod's watch events one kind here: the value of its type that ends a pod's life, its end)
    assert pj["end_field"] == {"path": "data.type", "value": "DELETED"}, pj["end_field"]
    d = dr.candidate(pj, rows, dr.presence(rows, inf.cls_of_row), list(res["classes"]))
    body = yaml.safe_load(d["yaml"])
    assert body["fields"]["state"]["values"][-1] == "deleted", body["fields"]["state"]
    for k, ev in body["events"].items():
        if "'Event'" in ev["when"]:
            assert "state" not in ev, (k, ev)
        else:
            assert ev["state"] == "'deleted' if data.type == 'DELETED' else data.object.status.phase", ev
    (tmp_path / "ergostat.yaml").write_text("name: t\nmaterializations:\n  pod:\n" + textwrap.indent(d["yaml"], "    "))
    kind = mdl.load(tmp_path).spec.items["pod"]
    items, *_ = wb.fold_all(kind, evs)
    states = {it.state for it in items.values()}
    assert states == {"deleted"}, states
    half = [e for e in evs if e["time"] <= evs[len(evs) // 2]["time"]]
    items, *_ = wb.fold_all(kind, half)
    live = sum(1 for it in items.values() if it.state in ("Pending", "Running"))
    true = len({e["data"]["object"]["metadata"]["name"] for e in half if e["data"]["object"]["kind"] == "Pod"}) - \
        sum(1 for e in half if e["data"]["type"] == "DELETED")
    assert live == true


def _watched(evs: list[dict], tmp_path, name: str = "pod"):
    """The materialization drafted of the pods' watch events in ``evs`` (and the kubelet's Events naming them), compiled."""
    from ergostat.numbers.projinfer import draft as dr
    rows = [flat.flatten(e) for e in evs]
    res = inf.infer([e["time"] for e in evs], rows)
    (pj,) = [p for p in res["materializations"] if any("Pod" in c for c in p["classes"])]
    d = dr.candidate(pj, rows, dr.presence(rows, inf.cls_of_row), list(res["classes"]))
    (tmp_path / "ergostat.yaml").write_text(f"name: t\nmaterializations:\n  {name}:\n" + textwrap.indent(d["yaml"], "    "))
    return pj, d, yaml.safe_load(d["yaml"]), mdl.load(tmp_path).spec.items[name]


def test_a_watch_of_objects_is_their_lifecycle_its_end_said_before_any_has_ended(tmp_path):
    """A watch of objects (a word on each of their own events saying the change: ADDED, MODIFIED, DELETED) is drafted
    as their lifecycle from their first listing, keyed by name: their end the watch's word for it, a kind of event of
    its own and an end state, said before the sample holds any (a stream saying ADDED says DELETED); their making a
    kind of its own, in the state their kind of event gives them; so the record after it ends them, and the live ones
    are counted as they come and go."""
    from ergostat.spec import workbench as wb
    evs = _pods()
    early = [e for e in evs if e["data"]["type"] != "DELETED" and e["time"] <= evs[0]["time"] + 400]
    assert len({e["data"]["object"]["metadata"]["name"] for e in early if e["data"]["object"]["kind"] == "Pod"}) >= 8
    for sample in (early, evs):                            # (from the first minutes, and with deletions in it)
        pj, d, body, kind = _watched(sample, tmp_path)
        assert pj["watch"]["create"] == "ADDED" and pj["watch"]["delete"] == "DELETED", pj["watch"]
        assert d["watch"] and d["ended"] and body["key"] == "metadata_name"
        assert body["fields"]["state"]["values"][-1] == "deleted", body["fields"]["state"]
        ev = body["events"]
        first = next(iter(ev))
        assert first == "deleted" and ev[first]["when"].endswith("data.type == 'DELETED'"), ev
        assert ev[first]["state"] == "set('deleted')"
        made = [k for k, x in ev.items() if x["when"].endswith("data.type == 'ADDED'")]
        assert made and all("state" in ev[k] for k in made), ev
        assert all("state" not in x for x in ev.values() if "'Event'" in x["when"]), ev    # (the kubelet's)
        items, *_ = wb.fold_all(kind, evs)                 # (the whole record)
        assert {it.state for it in items.values()} == {"deleted"}
        half = [e for e in evs if e["time"] <= evs[len(evs) // 2]["time"]]
        items, *_ = wb.fold_all(kind, half)
        true = len({e["data"]["object"]["metadata"]["name"] for e in half if e["data"]["object"]["kind"] == "Pod"}) \
            - sum(1 for e in half if e["data"]["type"] == "DELETED")
        assert sum(1 for it in items.values() if it.state not in (None, "deleted")) == true
    assert "DELETED" not in _watched(early, tmp_path)[0]["watch"]["seen"]


def test_a_watch_is_known_by_its_words_whatever_their_case_and_no_other_field_is_one():
    """The words of a change in any case and tense (created, updated: an audit log's; insert: a change feed's) are a
    watch, its end the word such a stream would say; a status of other words (open, closed) is none, nor a word of
    making that comes late in its objects' lives."""
    def stream(words, n=12):
        evs, t = [], 1.7e9
        for i in range(n):
            for k, w in enumerate(words):
                evs.append({"time": t + i * 30 + k * 5, "source": "audit", "type": "audit.change",
                            "data": {"action": w, "doc": {"id": f"doc-{i}", "owner": f"o{i % 3}"}}})
        evs.sort(key=lambda e: e["time"])
        for k, e in enumerate(evs):
            e["id"] = f"e{k}"
        return evs

    def watch(evs):
        rows = [flat.flatten(e) for e in evs]
        res = inf.infer([e["time"] for e in evs], rows)
        return [p.get("watch") for p in res["materializations"]]

    assert inf.verb_like("created", "delete") == "deleted" and inf.verb_like("insert", "delete") == "delete"
    assert inf.verb_like("Added", "update") == "Modified" and inf.verb_like("ADDED", "delete") == "DELETED"
    (w,) = [x for x in watch(stream(["created", "updated", "updated"])) if x]
    assert (w["path"], w["create"], w["update"], w["delete"]) == ("data.action", "created", "updated", "deleted"), w
    assert not any(watch(stream(["open", "updated", "closed"])))
    assert not any(watch(stream(["updated", "updated", "created"])))
