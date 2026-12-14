"""What check finds, as objects (SPEC §12e, *Findings*): each finding of the built-in materialization ``ergostat.finding``,
keyed CODE@ABOUT, opened, changed and resolved on a change alone; a stock read by ``ergostat.model.open-findings``
(``.unidentified-loops``, ``.unexplained``) lists them as its items; the Events query finds their events; a modelling
request for one links it."""

from __future__ import annotations

import time
from urllib.parse import parse_qs

from ergostat import model as mdl
from ergostat.eventquery import as_query, events_matching
from ergostat.numbers import findingobjects as fo
from ergostat.numbers import measures as ms
from ergostat.numbers import requests as rq
from ergostat.spec import item_sets
from ergostat.spec import items as its
from ergostat.spec.ir import FINDING
from ergostat.store import Project

MODEL = """\
name: t
stocks:
  findings:
    unit: findings
    description: what check finds about the model
    sensor:
      builtin: ergostat.model.open-findings
      every: 1m
  lonely:
    unit: jobs
    description: a stock nothing moves
"""


def project(tmp_path, text: str = MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(text)
    return Project(mdl.load(tmp_path))


def objects(p) -> dict:
    return {i.id.split("/", 1)[1]: i for i in its.fold_all(p.events, p.model.spec, FINDING, None, False)}


def finding_events(p) -> list[dict]:
    return p.events.query(n=None, type=f"{FINDING}.*")


def test_each_finding_is_an_object_opened_once_and_resolved_when_gone(tmp_path):
    p = project(tmp_path)
    n = ms.measure(p, "ergostat.model.open-findings")
    obs = objects(p)
    k = "stock-without-flows@stock.lonely"
    assert k in obs and obs[k].state == "open" and n >= 1
    f = obs[k].fields
    assert f["code"] == "stock-without-flows" and f["about"] == "stock.lonely" and f["level"] == "finding"
    assert f["source"] == "check" and f["says"].startswith("stock lonely") and f["where"].startswith("ergostat.yaml:")
    assert f["first_seen"] and f["resolved_at"] is None
    assert n == sum(1 for o in obs.values() if o.state == "open" and o.fields["level"] == "finding")
    seen = len(finding_events(p))
    ms.measure(p, "ergostat.model.open-findings")                  # nothing changed: nothing written
    assert len(finding_events(p)) == seen
    (tmp_path / "ergostat.yaml").write_text(MODEL.replace("  lonely:\n    unit: jobs\n    description: a stock nothing moves\n",
                                                          ""))
    p = Project(mdl.load(tmp_path))
    ms.measure(p, "ergostat.model.open-findings")
    o = objects(p)[k]
    assert o.state == "resolved" and o.fields["resolved_at"] and o.fields["first_seen"] == f["first_seen"]


def test_a_finding_whose_words_change_is_changed_not_opened_again(tmp_path):
    p = project(tmp_path)
    got = fo.check(p, [])                                          # (no problems: nothing)
    assert got == {"opened": 0, "changed": 0, "resolved": 0, "dismissed": 0}
    found = {"x@stock.a": {"code": "x", "about": "stock.a", "says": "one", "level": "finding", "where": None}}
    assert fo.sync(p, "check", found)["opened"] == 1
    found["x@stock.a"]["says"] = "two"
    assert fo.sync(p, "check", found) == {"opened": 0, "changed": 1, "resolved": 0, "dismissed": 0}
    assert fo.sync(p, "check", found) == {"opened": 0, "changed": 0, "resolved": 0, "dismissed": 0}
    o = objects(p)["x@stock.a"]
    assert o.state == "open" and o.fields["says"] == "two"
    assert fo.sync(p, "loops", {}) == {"opened": 0, "changed": 0, "resolved": 0, "dismissed": 0}   # another source's: kept


def test_the_stock_lists_the_open_findings_as_its_items(tmp_path):
    p = project(tmp_path)
    ms.measure(p, "ergostat.model.open-findings")
    got = item_sets.of_part(p.model.spec, "stock", "findings", 0, time.time(), p.model)
    assert got["set"]["materialization"] == [FINDING], got
    s = item_sets.parse({k: v for k, v in got["set"].items()})
    listed = item_sets.select(p.events, p.model.spec, s)
    ids = {i["id"] for i in listed["items"]}
    assert f"{FINDING}/stock-without-flows@stock.lonely" in ids
    assert all(objects(p)[i.split("/", 1)[1]].fields["level"] == "finding" for i in ids)   # no craft note among them
    assert listed["total"] == ms.measure(p, "ergostat.model.open-findings")


def test_unidentified_loops_and_residuals_are_findings_their_stocks_list(tmp_path):
    p = project(tmp_path, MODEL.replace("open-findings", "unidentified-loops"))
    fo.loops(p, ["g"])
    assert objects(p)["unidentified-loop@goal.g"].fields["source"] == "loops"
    got = item_sets.of_part(p.model.spec, "stock", "findings", 0, time.time(), p.model)
    assert parse_qs("&".join(f"{k}={v[0]}" for k, v in got["set"].items() if v))["where"] == ["source:loops"]
    fo.loops(p, [])
    assert objects(p)["unidentified-loop@goal.g"].state == "resolved"
    fo.residual_opened(p, "lonely", {"unexplained": 3.0, "change": 4.0, "hours": 1}, "e1")
    o = objects(p)["residual@stock.lonely"]
    assert o.state == "open" and o.fields["event"] == "e1" and "+3 of +4" in o.fields["says"]
    fo.residual_subsided(p, "lonely")
    assert objects(p)["residual@stock.lonely"].state == "resolved"


def test_the_events_query_finds_them(tmp_path):
    p = project(tmp_path)
    ms.measure(p, "ergostat.model.open-findings")
    hit, _ = events_matching(p.events, as_query("type.startswith('ergostat.finding.')"))
    assert hit and {e["type"] for e in hit} == {f"{FINDING}.opened"}


def test_a_request_links_its_finding_and_its_dismissal_dismisses_it(tmp_path):
    p = project(tmp_path)
    rq.sync(p, coherence=False)
    reqs = {r["code"]: r for r in rq.stored(p).values()}
    r = reqs["stock-without-flows"]
    assert r["finding"] == f"{FINDING}/stock-without-flows@stock.lonely"
    o = objects(p)["stock-without-flows@stock.lonely"]
    assert o.fields["request"] == rq.item_of(r["id"])
    from ergostat.inbox.entries import _request_link
    assert _request_link(r) == f"/item/{FINDING}/stock-without-flows@stock.lonely"
    rq.event(p, r["id"], "held", {"why": "test"})
    rq.answer(p, p.model.spec, r["id"], False, note="not now")
    n = len(finding_events(p))
    rq.sync(p, coherence=False)
    assert objects(p)["stock-without-flows@stock.lonely"].state == "dismissed"
    assert len(finding_events(p)) == n + 1
    rq.sync(p, coherence=False)                                      # nothing changed since: nothing written
    assert len(finding_events(p)) == n + 1


def test_a_residual_first_noted_on_a_fresh_record_is_opened_once(tmp_path, monkeypatch):
    """The first look of a fresh record (no residuals.json yet) opened a newly significant residual twice: once with
    its event, then again as one recorded before the objects were, when the item index did not hold the first yet (as
    under the running engine, whose index lags the record)."""
    from ergostat import state
    p = project(tmp_path)
    monkeypatch.setattr(fo, "stored", lambda p: {})
    r = {"significant": True, "unexplained": 3.0, "explained": 1.0, "change": 4.0, "hours": 1}
    state.note_residuals(p, {"lonely": r}, time.time())
    opened = [e for e in finding_events(p) if e["type"] == f"{FINDING}.opened"]
    assert len(opened) == 1 and opened[0]["data"]["event"]
