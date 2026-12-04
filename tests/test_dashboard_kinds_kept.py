"""A dashboard's panels of every kind (SPEC §4f): a diagram panel is declared by its address and checked, and Keep
keeps a draft's panels of any declared kind as they are written, not only its query panels."""

from __future__ import annotations

import time

from ergostat import model as mdl
from ergostat.cli import main
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.store import Project
from ergostat.web import dashboard_api
from tests.test_dashboard_keep import DRAFT
from tests.test_dashboards import project


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def test_a_draft_with_a_diagram_a_note_and_a_table_is_kept_as_written_and_checks(tmp_path):
    p = project(tmp_path)
    draft = {"title": "Ops", "panels": [
        {"id": "p1", "panel": "diagram", "title": "The system", "size": "full", "query": {"model": "all | as control"}},
        {"id": "p2", "panel": "document", "title": "Read me", "draw": {"text": "What this board is for"}, "size": "s"},
        {"id": "p3", "panel": "table", "title": "Goals", "size": "m", "tall": True,
         "query": {"model": "all | where kind = goal | show state | as table"}},
        DRAFT["panels"][0]]}
    x = display.keep(p, draft)
    pr.accept(p, x["id"], snap(), by="owner")
    assert main(["-C", str(tmp_path), "check"]) == 0
    d = Project(mdl.load(tmp_path)).model.spec.dashboards["ops"]
    assert [(q.panel, q.size) for q in d.panels] == [("diagram", "full"), ("document", "s"), ("table", "m-tall"), ("time-chart", "m-tall")]  # (a query draft: its component now)
    assert d.panels[0].params == {"query": {"model": "all | as control"}} and d.panels[1].params == {"draw": {"text": "What this board is for"}}
    assert "id" not in d.panels[0].params                          # the page's handle is never written


def test_a_diagram_panel_answers_its_model_query_and_one_with_an_address_is_refused(tmp_path):
    p = project(tmp_path)
    x = display.keep(p, {"title": "Pic", "panels": [{"panel": "diagram", "query": {"model": "all | as process"}}]})
    pr.accept(p, x["id"], snap(), by="owner")
    p2 = Project(mdl.load(tmp_path))
    from ergostat.web.server import Live
    got = dashboard_api.answer(Live(p2), p2, "pic", {}, wait=True)
    r = got["panels"][0]["answer"]["results"][0]
    assert r["shape"] == "process" and r["kind"] == "process" and r["meta"]["source"] == "model"
    bad = {"title": "Bad", "panels": [{"panel": "diagram", "address": "/diagram?view=blocks"}]}
    try:
        display.keep(p2, bad)
        raise AssertionError("kept")
    except pr.ProposalError as e:
        assert "a diagram panel needs query:" in str(e)          # (a draft keeps a kind's own keys alone)
    else:
        raise AssertionError("a diagram panel that is not a Diagram address was kept")


def test_the_schema_knows_every_kind_of_panel_and_each_kind_s_keys():
    """schema/ergostat.schema.json's panel part is written from spec/dashboards.py (scripts/panel_schema.py): a kind
    added to one and not the other is caught here."""
    import json
    from pathlib import Path

    from ergostat.spec import dashboards as d
    s = json.loads((Path(__file__).parent.parent / "schema" / "ergostat.schema.json").read_text())["$defs"]["panel"]
    assert s["properties"]["panel"]["enum"] == list(d.KINDS)
    by = {r["if"]["anyOf"][0]["properties"]["panel"]["const"]: r["then"] for r in s["allOf"]}
    assert all(r["if"]["anyOf"][1]["properties"]["kind"]["const"] == r["if"]["anyOf"][0]["properties"]["panel"]["const"]
               for r in s["allOf"])                                   # (kind: or panel:, its old word: model-algebra.md 13.1)
    assert s["properties"]["kind"]["enum"] == list(d.KINDS) and "required" not in s
    assert set(by) == set(d.KINDS)
    for kind, keys in d.KINDS.items():
        assert set(by[kind]["propertyNames"]["enum"]) == d.PANEL_KEYS | keys, kind
        needs = by[kind]["anyOf"][0] if kind == "document" else by[kind]     # (a document: its query, or draw: text)
        assert needs.get("required", [None])[0] == d.NEEDS.get(kind), kind


def test_a_dashboard_of_the_newer_kinds_is_valid_against_the_schema():
    import json
    from pathlib import Path

    jsonschema = __import__("pytest").importorskip("jsonschema")
    s = json.loads((Path(__file__).parent.parent / "schema" / "ergostat.schema.json").read_text())
    v = jsonschema.Draft202012Validator({"$schema": s["$schema"], "$defs": s["$defs"], "$ref": "#/$defs/panel"})
    good = [{"panel": "diagram", "query": {"model": "all | as control"}, "fit": True}, {"panel": "document", "query": {"model": "all | item ticket/1 | items | fields | as document"}},
            {"panel": "log", "query": {"events": ""}, "draw": {"address": True, "read": True}},
            {"panel": "table", "query": {"model": "all | loops | as table"}, "views": ["blocks"]},
            {"name": "Loops", "kind": "table", "query": {"sql": "select 1"}},                       # named panels (D16)
            {"name": "The system", "query": {"model": "all | as control"}}]                          # (its kind from its as)
    for x in good:
        assert not list(v.iter_errors(x)), x
    for x in ({"panel": "item-summary", "item": "ticket/2"}, {"panel": "table", "query": {"model": "all | loops | as table"}, "views": ["sideways"]}, {"panel": "diagram", "address": "/diagram"},
              {"panel": "log", "agent": "worker"}, {"kind": "diagram", "name": "X", "address": "/diagram"}, {"name": "X"}):
        assert list(v.iter_errors(x)), x
