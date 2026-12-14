"""Aggregate, not per object (spec/craft.py, numbers/perobject.py; MODELLING-WELL.md): a stock that is one object's 0
or 1 (``one-object-stock``), a flow through which a few things pass in its window (``trickle-flow``) and a goal holding
one object (``one-object-loop``) are craft notes, each with its refactor; a dormant stock (empty most of the time,
filling when a valve fails), a rare flow read over a long window and ergostat's own parts are never noted; with no
record, the structure alone, the record "not judged yet"; and the scorecard counts a change that aggregates as
closing them."""

from __future__ import annotations

import shutil
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import exercised as ex
from ergostat.numbers import extremes as xs
from ergostat.numbers import perobject as po
from ergostat.numbers import scorecard as sc
from ergostat.spec import craft, read
from ergostat.store import Project

ROOT = Path(__file__).resolve().parent.parent
CODES = set(craft.PER_OBJECT)

DEPLOYMENT = """\
name: deploys
materializations:
  deployment:
    description: a deployment of a service
    query: type.startswith('deployment.')
    key: [name]
    fields:
      name: text
      state: {values: [short, ready]}
    events:
      deployment-short:
        when: type == 'deployment.short'
        name: data.name
        state: set('short')
      deployment-ready:
        when: type == 'deployment.ready'
        name: data.name
        state: set('ready')
stocks:
  checkout-short:
    unit: deployments
    description: whether checkout is short of its replicas
    sensor: {materialization: deployment, state: short, where: {name: checkout}}
goals:
  checkout-ready:
    description: checkout has all its replicas
    stock: checkout-short
    hold: "<= 0"
blocks:
  rescale:
    type: program
    description: scales a deployment up
    run: "true"
    goal: checkout-ready
    takes: {materialization: deployment, at: short, to: ready}
"""
AGGREGATE = (DEPLOYMENT.replace("checkout-short", "deployments-short").replace("checkout-ready", "all-ready")
             .replace(", where: {name: checkout}", "")
             .replace("whether checkout is short of its replicas", "deployments short of their desired replicas")
             .replace("checkout has all its replicas", "no deployment short"))

# a backlog read by a command: held orders, 0 nearly always, filling only while the carrier's link is down and the
# release valve cannot run
DORMANT = """\
name: shop
materializations:
  order:
    description: an order
    query: key.startswith('order/')
    fields:
      state: {values: [held, sent]}
    events:
      order-held:
        when: type == 'order.held'
        state: set('held')
      order-sent:
        when: type == 'order.sent'
        state: set('sent')
stocks:
  held-orders:
    unit: orders
    description: orders held while the carrier's link is down
    sensor: {run: "echo 0", every: 60s, description: held orders}
flows:
  holding:
    to: held-orders
    unit: orders
    description: orders held as the link fails
    sensor: {manual: true}
  releasing:
    from: held-orders
    unit: orders
    description: orders sent once the link is back
goals:
  none-held:
    description: no order held
    stock: held-orders
    hold: "<= 0"
blocks:
  release:
    type: program
    description: sends the held orders
    run: "true"
    goal: none-held
    takes: {materialization: order, at: held, to: sent}
    out: flow.releasing
"""
# the same reading with nothing in the model that moves it: a flag read off one machine
FLAG = """\
name: shop
stocks:
  carrier-down:
    unit: links
    description: whether the carrier's link is down
    sensor: {run: "echo 0", every: 60s, description: the carrier link's state}
goals:
  carrier-up:
    description: the carrier's link is up
    stock: carrier-down
    hold: "<= 0"
"""

PAGED = """\
name: pager
materializations:
  alert:
    description: an alert
    query: key.startswith('alert/')
    fields:
      state: {values: [firing, paged]}
    events:
      alert-fired:
        when: type == 'alert.fired'
        state: set('firing')
      alert-paged:
        when: type == 'alert.paged'
        state: set('paged')
stocks:
  firing-alerts:
    unit: alerts
    description: alerts firing, nobody paged yet
    sensor: {materialization: alert, state: firing}
flows:
  alerts-fired:
    to: firing-alerts
    unit: alerts
    description: alerts as they fire
    sensor: {materialization: alert, entering: firing, from: outside}
  alerts-paged:
    from: firing-alerts
    unit: alerts
    description: alerts someone was paged for
    sensor: {materialization: alert, entering: paged}
"""


def write(d: Path, text: str):
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(textwrap.dedent(text))
    return read(d / "ergostat.yaml", extremes=False)


def notes(problems, code: str | None = None) -> dict[str, str]:
    return {p.about: p.message for p in problems if p.code in ({code} if code else CODES)}


def readings(p: Project, series: str, values, every: float = 30.0) -> None:
    now = time.time()
    for i, v in enumerate(values):
        p.measurements.add(series, float(v), at=now - (len(values) - i) * every)
    ex._CACHE.clear()


def rejudged(p: Project):
    spec = p.model.spec
    _, problems = read(p.model.path, extremes=False)
    return po.rejudged(spec, problems, po.of_project(p, spec))


# ---- one-object-stock, one-object-loop


def test_a_stock_pinned_to_one_object_and_its_goal_are_noted_from_the_structure(tmp_path):
    _, problems = write(tmp_path, DEPLOYMENT)
    got = notes(problems)
    assert set(got) == {"stock.checkout-short", "goal.checkout-ready"}
    assert all(p.level == "note" for p in problems if p.code in CODES)
    stock = got["stock.checkout-short"]
    assert "where name checkout: one deployment at most" in stock and "the record: not judged yet" in stock
    assert "Deployments short of their desired replicas" in stock and '"<= 0"' in stock and "takes:" in stock
    loop = got["goal.checkout-ready"]
    assert "one deployment's 0 or 1" in loop and "rescale" in loop and "count of deployments off target" in loop


def test_the_count_across_objects_is_not_noted(tmp_path):
    _, problems = write(tmp_path, AGGREGATE)
    assert not notes(problems)


def test_a_pinned_stock_the_record_read_past_1_is_not_one_object(tmp_path):
    write(tmp_path, DEPLOYMENT)
    p = Project(mdl.load(tmp_path))
    readings(p, "sensor/checkout-short.main", [0, 1, 2, 1] * 60)          # two at once: the key is not its identity
    assert not notes(rejudged(p))
    p2 = Project(mdl.load(_copy(tmp_path, tmp_path / "b")))
    readings(p2, "sensor/checkout-short.main", [0, 1, 1, 0] * 60)
    got = notes(rejudged(p2))
    assert "the record never read it past 1 (" in got["stock.checkout-short"], got
    assert "no flow moves it in the model" in got["stock.checkout-short"]
    assert "goal.checkout-ready" in got


def test_a_short_record_is_not_judged_yet(tmp_path):
    write(tmp_path, DEPLOYMENT)
    p = Project(mdl.load(tmp_path))
    readings(p, "sensor/checkout-short.main", [0, 1, 0])
    got = notes(rejudged(p))["stock.checkout-short"]
    assert "the record: not judged yet (3 readings over" in got


def test_a_stock_read_by_a_command_is_judged_by_its_record(tmp_path):
    _, problems = write(tmp_path, FLAG)
    assert not notes(problems)                                       # the structure says nothing of what it reads
    p = Project(mdl.load(tmp_path))
    readings(p, "sensor/carrier-down.main", ([0] * 30 + [1] * 10) * 6)
    got = notes(rejudged(p))
    assert "the record has read only 0 and 1" in got["stock.carrier-down"] and "goal.carrier-up" in got
    p2 = Project(mdl.load(_copy(tmp_path, tmp_path / "level")))
    readings(p2, "sensor/carrier-down.main", ([0] * 30 + [0.5, 1] * 5) * 6)    # a level between: not a flag
    assert not notes(rejudged(p2))
    p3 = Project(mdl.load(_copy(tmp_path, tmp_path / "quiet")))
    readings(p3, "sensor/carrier-down.main", [0] * 240)              # never 1: quiet (not-exercised), not one object
    assert not notes(rejudged(p3))


def test_a_dormant_backlog_that_fills_when_its_valve_fails_is_never_noted(tmp_path):
    spec, problems = write(tmp_path, DORMANT)
    assert not [x for x in problems if x.level == "error"], [str(x) for x in problems if x.level == "error"]
    by = xs.peaks(spec, ["held-orders"])["held-orders"]["by"]
    assert by["block.release=empty-pool"] > 1                        # the valve failed: it fills
    p = Project(mdl.load(tmp_path))
    readings(p, "sensor/held-orders.main", ([0] * 38 + [1, 1]) * 6)  # on the record: 0, now and then 1
    assert not notes(rejudged(p))
    j = po.judge(spec, po.of_project(p, spec))["stocks"]["held-orders"]
    assert not j["one"] and j["extremes"].startswith("dormant: with ")
    assert not notes(problems)                                        # nor from its structure


def test_ergostats_own_parts_are_never_noted(tmp_path):
    spec, problems = write(tmp_path, AGGREGATE.replace("name: deploys\n", "name: deploys\nuses:\n  modelling: {use: modelling}\n"))
    assert not [x for x in problems if x.level == "error"], [str(x) for x in problems if x.level == "error"]
    made = [n for n, x in spec.stocks.items() if craft.ours(n, x)]
    assert made                                                      # the modelling loop's own stocks
    said = []
    craft.per_object(spec, lambda *a: said.append(a), {"stocks": {n: {"one": True, "opaque": True} for n in made},
                                                       "flows": {n: {"says": "x"} for n, f in spec.flows.items()
                                                                 if craft.ours(n, f)}})
    assert not said
    assert not notes(problems)


# ---- trickle-flow


def paged(tmp_path: Path, n: int, text: str = PAGED) -> Project:
    """A day of alerts, ``n`` paged, spread over it; the firing ones read every ten minutes."""
    write(tmp_path, text)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for i in range(n):
        t = now - 86400 + (i + 0.5) * 86400 / n
        p.events.add("alert.fired", item=f"alert/{i}", at=t)
        p.events.add("alert.paged", item=f"alert/{i}", at=t + 120)
    readings(p, "sensor/firing-alerts.main", [0] * 144, every=600.0)
    return p


def test_a_flow_a_few_things_pass_through_in_its_window_is_a_trickle(tmp_path):
    p = paged(tmp_path, 8)
    got = notes(rejudged(p), "trickle-flow")
    assert set(got) == {"flow.alerts-fired", "flow.alerts-paged"}, got
    said = got["flow.alerts-paged"]
    assert "alerts pass in an hour" in said and "longer time (over:" in said and "event that starts a decision" in said
    assert not notes(rejudged(p), "one-object-stock")


def test_a_rare_flow_read_over_a_long_window_is_not_a_trickle(tmp_path):
    p = paged(tmp_path, 8, PAGED.replace("entering: paged}", "entering: paged, over: 12h}")
              .replace("from: outside}", "from: outside, over: 12h}"))
    assert not notes(rejudged(p), "trickle-flow")


def test_a_busy_flow_is_not_a_trickle_and_no_record_judges_none(tmp_path):
    p = paged(tmp_path, 200)
    assert not notes(rejudged(p), "trickle-flow")
    _, problems = write(tmp_path / "none", PAGED)
    assert not notes(problems)


# ---- the scorecard, check and the examples


def test_the_scorecard_counts_a_change_that_aggregates_as_better(tmp_path):
    write(tmp_path, DEPLOYMENT)
    p = Project(mdl.load(tmp_path))
    _, before = read(p.model.path, extremes=False)
    after, problems = write(tmp_path / "after", DEPLOYMENT.replace(", where: {name: checkout}", ""))   # the same parts,
    card = sc.score(p, p.model.spec, before, after, problems)                                         # counting across
    assert {"one-object-stock@stock.checkout-short", "one-object-loop@goal.checkout-ready"} <= set(card["craft"]["closed"])
    assert not CODES & {x.split("@")[0] for x in card["craft"]["opened"]}
    assert card["verdict"] == "better", card["why"]


def test_a_one_object_loop_request_goes_through_the_accept_policy_like_any_craft_note(tmp_path):
    from ergostat.numbers import requests as rq
    write(tmp_path, DEPLOYMENT)
    p = Project(mdl.load(tmp_path))
    got = {r["code"]: r for r in rq.gather(p, p.model.spec, coherence=False, extremes=False)}
    for code in ("one-object-loop", "one-object-stock"):
        assert got[code]["source"] == "craft" and got[code]["tier"] == "ai"
        assert code not in rq.OWNER                                   # never held for the owner of itself
    for spec in (p.model.spec, write(tmp_path / "m", DEPLOYMENT.replace("name: deploys\n",
                                                                     "name: deploys\nuses:\n  modelling: {use: modelling}\n"))[0]):
        plain = {**got["one-object-loop"], "code": "no-description"}     # routed as any craft note is: the judge, the
        assert rq.approvable(spec, got["one-object-loop"]) == rq.approvable(spec, plain)   # dry run, the accept policy


def test_check_says_them_as_craft_notes(tmp_path, capsys, monkeypatch):
    from ergostat.cli import main
    write(tmp_path, DEPLOYMENT)
    monkeypatch.chdir(tmp_path)
    main(["check"])
    out = capsys.readouterr().out
    assert "one-object-stock" in out and "one-object-loop" in out and "not judged yet" in out


@pytest.mark.parametrize("name", ["ergostat.example.yaml", "reference.yaml"])
def test_the_shipped_examples_get_no_per_object_notes(tmp_path, name):
    d = tmp_path / "aws"
    shutil.copytree(ROOT / "examples" / "aws-sim", d)
    (d / "ergostat.yaml").write_text((d / name).read_text().replace("ai: true", "ai: false"))
    spec, problems = read(d / "ergostat.yaml", extremes=False)
    assert not [x for x in problems if x.level == "error"]
    assert not notes(po.rejudged(spec, problems, None))


def _copy(src: Path, dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "ergostat.yaml", dst / "ergostat.yaml")
    return dst
