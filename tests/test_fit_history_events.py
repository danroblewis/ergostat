"""The fit per model version and each parameter's estimate over time are in the record (SPEC §12e): an
``ergostat.model.fitted`` event when a version is first fitted or its fit moves beyond noise, on its ``ergostat.fit``
object; an ``ergostat.parameter.estimated`` when an estimate changes, on its ``ergostat.parameter`` object. A dashboard
charts the fit over time from them (``item_numbers``), and no side file holds them."""

from __future__ import annotations

import copy
import json

import pytest

from ergostat.numbers import estimate as es
from ergostat.numbers import fit as ft
from ergostat.numbers import version as ver
from ergostat.spec import items as its
from ergostat.spec.ir import FIT, PARAMETER
from tests.test_numbers import queue_project
from tests.test_query_engine import _ask, _series


def test_a_versions_fit_is_an_event_on_change_only(tmp_path):
    p, snap = queue_project(tmp_path)
    _, _, got = ft.compute(p, snap)
    first = ft.record(p, got, 3600)
    assert first and ft.record(p, got, 3600) is None                        # the same fit: nothing written
    nudged = copy.deepcopy(got)
    nudged["total"]["nmse"] = got["total"]["nmse"] * 1.01 + 1e-4             # noise
    assert ft.record(p, nudged, 3600) is None
    moved = copy.deepcopy(got)
    moved["total"]["nmse"] = got["total"]["nmse"] * 2 + 0.05                  # beyond noise
    assert ft.record(p, moved, 3600)
    evs = p.events.query(n=None, type=ft.FITTED)
    v = ver.version(p.model.spec)
    assert len(evs) == 2 and {e["item"] for e in evs} == {f"{FIT}/{v}"}
    assert evs[-1]["data"]["nmse"] == pytest.approx(moved["total"]["nmse"], rel=1e-5) and evs[-1]["data"]["stocks"]
    assert any(k.endswith("_nmse") for k in evs[-1]["data"])                  # each stock's, top-level
    it = its.one(p.events, p.model.spec, f"{FIT}/{v}")
    assert it.kind == FIT and it.state == "fitted" and it.fields["version"] == v
    assert not (p.dir / "fit" / "history.jsonl").exists()
    rows = ft.versions(p)
    assert len(rows) == 1 and rows[0]["fits"] == 2


def test_the_fit_over_time_is_charted_from_its_events(tmp_path):
    p, snap = queue_project(tmp_path)
    _, _, got = ft.compute(p, snap)
    until = snap["at"] // 1200 * 1200              # (on the 1200 s buckets, whatever the clock says: never two in one)
    t0 = until - 3600
    for i, x in enumerate((0.4, 0.2, 0.1)):
        g = copy.deepcopy(got)
        g["total"]["nmse"] = x
        ft.record(p, g, 3600, now=t0 + 1200 * i + 600)                       # (each mid-bucket)
    r = _ask(p, {"source": "items", "materialization": FIT, "field": "nmse", "agg": "last"}, since=3600.0,
             until=until, points=3)[0]
    assert r["step"] == 1200 and _series(r)["nmse"] == pytest.approx([0.4, 0.2, 0.1])   # the fit then


def test_a_fit_history_kept_before_is_read_into_the_record_once(tmp_path):
    p, snap = queue_project(tmp_path)
    f = p.dir / "fit" / "history.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"time": snap["at"] - 600 + i, "version": "v1", "structure": "s", "window": 3600.0,
             "total": {"nmse": 0.3 + 0.2 * i, "r2": 0.9}, "stocks": {}} for i in range(2)]
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert [h["version"] for h in ft.history(p)] == ["v1", "v1"] and not f.exists()
    assert len(ft.history(p)) == 2                                           # once only


def test_an_estimate_is_an_event_when_it_changes(tmp_path):
    p, snap = queue_project(tmp_path)
    got = es.estimate(p, snap)["k"]
    evs = p.events.query(n=None, type=es.ESTIMATED)
    assert len(evs) == 1 and evs[0]["item"] == f"{PARAMETER}/parts/k"
    d = evs[0]["data"]
    assert d["parameter"] == "k" and d["old"] is None and d["value"] == pytest.approx(got["value"]) and d["n"]
    es.estimate(p, snap)                                                     # the same record: the same estimate
    assert len(p.events.query(n=None, type=es.ESTIMATED)) == 1
    spec = p.model.spec
    es.said(p, spec, {"k": {**got, "value": got["value"] * 1.01}})          # within CHANGED: not a change
    assert len(p.events.query(n=None, type=es.ESTIMATED)) == 1
    es.said(p, spec, {"k": {**got, "value": got["value"] * 1.5}})
    last = p.events.query(n=None, type=es.ESTIMATED)[-1]["data"]
    assert last["old"] == pytest.approx(got["value"]) and last["value"] == pytest.approx(got["value"] * 1.5)
    it = its.one(p.events, spec, f"{PARAMETER}/parts/k")
    assert it.kind == PARAMETER and it.fields["value"] == pytest.approx(got["value"] * 1.5)
