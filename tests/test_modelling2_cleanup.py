"""modelling2's cleanup of the written projections (SPEC §12e2, *Cleanup*; numbers/projinfer/cleanup.py): each held
to fixed bars (one poor from the start removed, with the reason), retired for real (idle, or superseded by its
verified new version, only when nothing reads it, restored when its events come back), and similar pairs merged
(one object) or related (two objects sharing an id); each tried, simulated and dry-run before it is written, one at
a time."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat.library.run import modelling2 as m2
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.numbers.projinfer import cleanup as cl
from ergostat.store import Project

H = 3600.0
STAMP = "    # inferred: ergostat.model-change/0a1b2c3d (a test's)\n"

HEAD = """\
name: t
uses:
  modelling:
    use: modelling2
    with: {accept: all, shadow-windows: 0}
projections:
"""
# (no window in shadow: what is tested here is the cleanup; the change pipeline's shadow is test_changepipe.py's)

BEAT = """\
  beat:
{STAMP}    query: (source == 'agent' and type == 'host.beat')
    key: host
    fields:
      host: null
      load: null
    events:
      beat:
        when: source == 'agent' and type == 'host.beat'
        host: data.host
        load: data.load
"""

ORDER = """\
  order:
{STAMP}    query: (source == 'shop' and type == 'order.created') or (source == 'shop' and type == 'order.paid')
    key: order_id
    fields:
      order_id: null
      state:
        values: [created, paid]
      customer: null
      total: null
      status: null
    events:
      created:
        when: source == 'shop' and type == 'order.created'
        order_id: data.order_id
        state: set('created')
        customer: data.customer
        total: data.total
        status: data.status
      paid:
        when: source == 'shop' and type == 'order.paid'
        order_id: data.order_id
        state: set('paid')
        customer: data.customer
        total: data.total
        status: data.status
"""

SHIPPED = """\
  shipped:
{STAMP}    query: (source == 'shop' and type == 'order.shipped')
    key: order_id
    fields:
      order_id: null
      state:
        values: [shipped]
      customer: null
      total: null
      status: null
    events:
      shipped:
        when: source == 'shop' and type == 'order.shipped'
        order_id: data.order_id
        state: set('shipped')
        customer: data.customer
        total: data.total
        status: data.status
"""

LEGACY = """\
  legacy:
{STAMP}    query: (source == 'old' and type == 'legacy.thing')
    key: thing
    fields:
      thing: null
      size: null
    events:
      thing:
        when: source == 'old' and type == 'legacy.thing'
        thing: data.thing
        size: data.size
"""

RUN = """\
  run:
{STAMP}    query: (source == 'deploy' and type == 'ci.run')
    key: run
    fields:
      run: null
      author: null
      commit: null
      status: null
    events:
      run:
        when: source == 'deploy' and type == 'ci.run'
        run: data.run
        author: data.author
        commit: data.commit
        status: data.status
  rollout:
{STAMP}    query: (source == 'deploy' and type == 'cd.rollout')
    key: run
    fields:
      run: null
      service: null
      phase: null
    events:
      rollout:
        when: source == 'deploy' and type == 'cd.rollout'
        run: data.run
        service: data.service
        phase: data.phase
"""


@pytest.fixture(autouse=True)
def _every_look(monkeypatch):
    """A look at every call (in use, at most one each CLEANUP_EVERY)."""
    monkeypatch.setattr(m2, "CLEANUP_EVERY", 0.0)


def project(tmp_path: Path, *parts: str) -> Project:
    text = HEAD + "".join(x.replace("{STAMP}", STAMP) for x in parts)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def orders(p: Project, start: int, n: int, at: float, shipped: bool = True) -> None:
    rng = random.Random(start)
    for i in range(start, start + n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if shipped else ["created", "paid"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=at + (i - start) * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def beats(p: Project, n: int, at: float) -> None:
    for i in range(n):
        p.events.add("host.beat", source="agent", at=at + i * 20, data={"host": "h1", "load": round(i % 9 * 0.1, 2)})


def runs(p: Project, start: int, n: int, at: float) -> None:
    for i in range(start, start + n):
        rid = f"run-{900 + i}"
        t = at + (i - start) * 40
        for k, s in enumerate(["queued", "running", "passed"]):
            p.events.add("ci.run", source="deploy", at=t + k * 3,
                         data={"run": rid, "status": s, "author": f"dev{i % 4}", "commit": f"c{i:04x}"})
        for k, s in enumerate(["Progressing", "Complete"]):
            p.events.add("cd.rollout", source="deploy", at=t + 12 + k * 5,
                         data={"run": rid, "phase": s, "service": f"svc{i % 3}", "replicas": 3})


def look(p: Project) -> dict:
    assert m2.main(["fold"]) == 0
    return m2.cleanup_all(again(p))


def judged(p: Project, ahead: float = 2 * H) -> Project:
    jd.run(again(p), "judge", at=time.time() + ahead)
    return again(p)


def cleanups(p: Project) -> list[dict]:
    return [x for x in pr.stored(p).values() if x.get("cleanup")]


def test_health_is_held_to_fixed_bars(tmp_path):
    p = project(tmp_path, BEAT, ORDER)
    t = time.time() - 2 * H
    beats(p, 60, t)
    orders(p, 0, 40, t, shipped=False)
    spec = p.model.spec
    evs = p.events.query(n=None)
    beat = cl.health("beat", spec.items["beat"], evs)
    assert beat["nothing"] == "one object" and beat["poor"], beat
    assert "not objects" in beat["poor"][0]
    order = cl.health("order", spec.items["order"], evs)
    assert order["enough"] and not order["poor"], order
    assert order["keyed_share"] == 1.0 and order["explained_share"] >= 0.9


def test_a_projection_poor_from_the_start_is_removed_with_its_reason(tmp_path, monkeypatch):
    """A written projection keyed by a constant (one host): the healer never sees it (it holds its own level); held
    to the fixed bars it explains nothing, so its removal is proposed with the reason, simulated (its events go back
    to no projection: said, not a failure), and written by accept: all."""
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    monkeypatch.setattr(m2, "POOR_LOOKS", 2)
    p = project(tmp_path, BEAT, ORDER)
    monkeypatch.chdir(tmp_path)
    t = time.time() - 2 * H
    orders(p, 0, 40, t, shipped=False)
    beats(p, 60, t)
    got = look(p)
    assert got["looked"] and not got["proposed"], got
    orders(p, 40, 5, t + H, shipped=False)
    got = look(p)
    assert got["proposed"] and got["proposed"]["what"] == "poor", got
    x = cleanups(p)[0]
    assert "beat" in x["title"] and "one object" in x["reason"], x["reason"]
    p = judged(p)
    assert "beat" not in p.model.spec.items and "order" in p.model.spec.items
    x = pr.stored(p)[x["id"]]
    assert x["state"] == "accepted" and "go back to no projection" in x["verdict"]["why"], x["verdict"]
    orders(p, 45, 5, t + H, shipped=False)
    got = look(p)
    assert got["written"] == 1 and not got["proposed"], got


def test_an_idle_projection_is_retired_and_restored_when_its_events_come_back(tmp_path, monkeypatch):
    """A projection none of whose kinds of event came for longer than the idle window (of record), read by nothing:
    its removal proposed and written (reversible: the record keeps every event); when its events come again, the
    removal is undone through the judge."""
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    p = project(tmp_path, LEGACY, ORDER)
    monkeypatch.chdir(tmp_path)
    now = time.time()
    for i in range(40):
        for k in range(2):
            p.events.add("legacy.thing", source="old", at=now - 10 * 86400 + i * 60 + k, data={"thing": f"th-{i}", "size": i})
    orders(p, 0, 40, now - 2 * H, shipped=False)
    got = look(p)
    assert got["proposed"] and got["proposed"]["what"] == "idle", got
    p = judged(p)
    assert "legacy" not in p.model.spec.items
    orders(p, 40, 3, now - H, shipped=False)
    assert look(p)["written"] == 1
    for i in range(30):                                  # its events again, after the removal
        p.events.add("legacy.thing", source="old", at=now + 300 + i * 10, data={"thing": f"th-{100 + i}", "size": i})
    got = look(p)
    assert got["proposed"] and got["proposed"]["what"] == "revert", got
    p = judged(p)
    assert "legacy" in p.model.spec.items


def test_a_projection_read_by_a_stock_is_never_retired(tmp_path, monkeypatch):
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    p = project(tmp_path, LEGACY, ORDER)
    model = tmp_path / "ergostat.yaml"
    model.write_text(model.read_text() + "stocks:\n  things:\n    unit: things\n    sensor:\n      projection: legacy\n")
    p = again(p)
    monkeypatch.chdir(tmp_path)
    now = time.time()
    for i in range(40):
        p.events.add("legacy.thing", source="old", at=now - 10 * 86400 + i * 60, data={"thing": f"th-{i}", "size": i})
    orders(p, 0, 40, now - 2 * H, shipped=False)
    got = look(p)
    assert not got["proposed"] and any(f["what"] == "idle" and "stock.things" in f["says"] for f in got["found"]), got


def test_one_object_in_two_projections_is_merged(tmp_path, monkeypatch):
    """An order's lifecycle written in two (created and paid; shipped): the same ids, the same customer and total on
    each: one object. The merge passes the blunt invariant check, is simulated, and written: one projection reading
    all three kinds of event, the other gone."""
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    p = project(tmp_path, ORDER, SHIPPED)
    monkeypatch.chdir(tmp_path)
    t = time.time() - 2 * H
    orders(p, 0, 40, t)
    got = look(p)
    assert got["proposed"] and got["proposed"]["what"] == "merge", got
    x = cleanups(p)[0]
    assert "customer" in x["reason"] and "invariants" in x["reason"], x["reason"]
    orders(p, 40, 10, time.time() + 600)                 # held out: after the change was made
    p = judged(p)
    assert "shipped" not in p.model.spec.items, pr.stored(p)[x["id"]].get("verdict")
    k = p.model.spec.items["order"]
    e = p.events.query(n=1, type="order.shipped")[0]
    assert k.reads(e) and k.keys_of(e) == [e["data"]["order_id"]]
    assert "# inferred:" in (tmp_path / "ergostat.yaml").read_text()


def test_two_objects_sharing_an_id_are_related_not_merged(tmp_path, monkeypatch):
    """A CI run and the rollout named by its number: the same ids, nothing else in common: a relation (the
    rollout names its run: role, 1:1, inferred), never a merge."""
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    p = project(tmp_path, RUN)
    monkeypatch.chdir(tmp_path)
    runs(p, 0, 40, time.time() - 2 * H)
    got = look(p)
    assert got["proposed"] and got["proposed"]["what"] == "relation", got
    runs(p, 40, 10, time.time() + 600)
    p = judged(p)
    assert {"run", "rollout"} <= set(p.model.spec.items)
    body = yaml.safe_load((tmp_path / "ergostat.yaml").read_text())["projections"]["rollout"]
    rel = body["relations"]["run_ref"]
    assert rel["projection"] == "run" and rel["cardinality"] == "1:1" and rel["inferred"].startswith("ergostat.model-change/")
    assert p.model.spec.items["rollout"].relations["run_ref"].kinds == ["run"]


def test_a_merge_of_two_lifecycles_fails_the_blunt_check():
    """An order's lifecycle and a refund's, keyed by the same order id: merged they are two lifecycles in one kind
    (``score.blunt``): the merge is refused."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        two = """\
  refund:
{STAMP}    query: (source == 'shop' and type == 'refund.opened') or (source == 'shop' and type == 'refund.closed')
    key: order_id
    fields:
      order_id: null
      state:
        values: [opened, closed]
    events:
      opened:
        when: source == 'shop' and type == 'refund.opened'
        order_id: data.order_id
        state: set('opened')
      closed:
        when: source == 'shop' and type == 'refund.closed'
        order_id: data.order_id
        state: set('closed')
"""
        p = project(Path(d), ORDER, two)
        t = time.time() - 2 * H
        orders(p, 0, 40, t, shipped=False)
        for i in range(40):
            for k, s in enumerate(["opened", "closed"]):
                p.events.add(f"refund.{s}", source="shop", at=t + 5000 + i * 30 + k, data={"order_id": f"ord-{1000 + i}"})
        spec = p.model.spec
        evs = p.events.query(n=None)
        body = cl.merged(yaml.safe_load(ORDER.replace("{STAMP}", ""))["order"],
                         yaml.safe_load(two.replace("{STAMP}", ""))["refund"], [])
        k2 = m2._compiled_kind(p, "order", body)
        assert k2 is not None
        chk = cl.merge_check([("order", spec.items["order"]), ("refund", spec.items["refund"])], k2, "order", evs)
        assert not chk["ok"] and chk["parts"].get("lifecycles merged"), chk


def test_one_cleanup_at_a_time(tmp_path, monkeypatch):
    """A poor projection and a similar pair at once: one change proposed, the next only once it is decided."""
    monkeypatch.setattr(m2, "CLEANUP_LOOK", 1)
    monkeypatch.setattr(m2, "POOR_LOOKS", 1)
    p = project(tmp_path, BEAT, ORDER, SHIPPED)
    monkeypatch.chdir(tmp_path)
    t = time.time() - 2 * H
    orders(p, 0, 40, t)
    beats(p, 60, t)
    assert look(p)["proposed"]
    orders(p, 40, 3, t + H)
    got = look(p)
    assert not got["proposed"], got
    assert len(cleanups(p)) == 1



def test_a_projection_superseded_by_its_verified_new_version_is_removed(tmp_path, monkeypatch):
    """The key's format changed upstream and the healer wrote order-v2 beside order: once order-v2 holds at the bars
    for a few looks and nothing reads order, order's removal is proposed and written (the record keeps its events)."""
    from tests import test_modelling2 as tm
    p = tm._written_orders(tmp_path, monkeypatch, "{accept: all, shadow-windows: 0}")
    p = tm._heal(p, "keyformat")
    assert "order-v2" in p.model.spec.items and "order" in p.model.spec.items
    t = time.time() - 3600
    made = None
    for r in range(6):
        tm._drift_orders(p, 200 + r * 30, 30, t, "keyformat")
        assert m2.main(["fold"]) == 0 and m2.main(["drift"]) == 0
        made = made or next((x for x in cleanups(p) if x["cleanup"]["what"] == "superseded"), None)
        if made:
            break
    assert made and made["cleanup"]["projections"] == ["order"], [x["title"] for x in cleanups(p)]
    assert "order-v2" in made["reason"]
    p = judged(p)
    assert "order" not in p.model.spec.items and "order-v2" in p.model.spec.items



def _versions(tmp_path: Path, extra: str) -> Project:
    pods = """\
  pod-ip:
{STAMP}    query: (source == 'k8s' and type == 'pod')
    key: ip
    fields:
      ip: null
      state:
        values: [pod, target]
    events:
      pod:
        when: source == 'k8s' and type == 'pod'
        ip: data.ip
        state: set('pod')
  pod:
{STAMP}    query: (source == 'k8s' and type == 'pod')
    key: name
    fields:
      name: null
      state:
        values: [Pending, Running]
    events:
      pod:
        when: source == 'k8s' and type == 'pod'
        name: data.name
        state: data.phase
""".format(STAMP=STAMP)
    old_parts = """\
stocks:
  pod-ip-pod:
    inferred: ergostat.model-change/0a1b2c3d
    sensor: {projection: pod-ip, state: pod}
flows:
  pod-ip-new-to-pod:
    inferred: ergostat.model-change/0a1b2c3d
    to: pod-ip-pod
    sensor: {projection: pod-ip, entering: pod, over: 1h}
goals:
  pod-ip-pod-held:
    inferred: ergostat.model-change/0a1b2c3d
    stock: pod-ip-pod
    hold: ">= 3"
"""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text(HEAD + pods + old_parts + textwrap.dedent(extra))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def test_a_superseded_projections_own_parts_go_with_it_once_its_new_version_has_stocks(tmp_path):
    """aws-sim's pod-ip, drafted again as pod (keyed by name, its phase its state): the stocks, flows and goals
    modelling inferred on pod-ip read it, so the cleanup never removed it, and the engine folded both. Once pod has
    stocks of its own (modelling3 drafted them again there), pod-ip goes with its own parts, in one change; before,
    or while a part the owner declared or a block reads them, it stays."""
    p = _versions(tmp_path / "a", "")
    deps = m2.readers(p.model.spec, "pod-ip")
    assert set(deps) == {"stock.pod-ip-pod", "flow.pod-ip-new-to-pod", "goal.pod-ip-pod-held"}
    own, why = m2.moved_parts(p.model.spec, "pod-ip", "pod", deps)
    assert own == [] and "no stocks of its own" in why
    moved = "  pod-running:\n    inferred: ergostat.model-change/0a1b2c3d\n    sensor: {projection: pod, state: Running}\n"
    text = (tmp_path / "a" / "ergostat.yaml").read_text().replace("stocks:\n", "stocks:\n" + moved)
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path / "b"))
    own, why = m2.moved_parts(p.model.spec, "pod-ip", "pod", m2.readers(p.model.spec, "pod-ip"))
    assert own == ["flow.pod-ip-new-to-pod", "goal.pod-ip-pod-held", "stock.pod-ip-pod"] and why is None
    raw = m2._removal(p, p.model.spec, "pod-ip", "superseded", "test", "pod holds its objects", also=own)
    from ergostat.numbers import trial as tr
    from ergostat.numbers import yamledit as ye
    after = tr.spec_after(p, [ye.Edit.from_dict(d) for d in raw["edit"]["files"]])
    assert "pod-ip" not in after.items and "pod-ip-pod" not in after.stocks and "pod-running" in after.stocks
    assert "pod-ip-pod-held" not in after.goals and "pod-ip-new-to-pod" not in after.flows
    # a block reading its stock: it stays
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "ergostat.yaml").write_text(text + "blocks:\n  watcher: {type: external, in: stock.pod-ip-pod}\n")
    p = Project(mdl.load(tmp_path / "c"))
    own, why = m2.moved_parts(p.model.spec, "pod-ip", "pod", m2.readers(p.model.spec, "pod-ip"))
    assert own == [] and "watcher" in why
    # a stock the owner declared on it: it stays
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "ergostat.yaml").write_text(text.replace(
        "  pod-ip-pod:\n    inferred: ergostat.model-change/0a1b2c3d\n", "  pod-ip-pod:\n"))
    p = Project(mdl.load(tmp_path / "d"))
    assert m2.moved_parts(p.model.spec, "pod-ip", "pod", m2.readers(p.model.spec, "pod-ip"))[0] == []
