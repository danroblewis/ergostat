"""A goal made from a query on the Query page (owner, 2026-11-30: "Make a goal from this"): the query and the owner's
setpoint drafted as the goal and the sensor that reads it, shown as YAML, written on Save as the owner's own declared
model, and the model it leaves passes check (numbers/goalfrom.py)."""
from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.numbers import goalfrom as gf
from ergostat.numbers import proposals as pr
from ergostat.spec import engine, read
from ergostat.store import Project
from ergostat.web.server import Live

from .test_series import spec_project

SNAP = {"at": 0.0, "window": 3600}
COUNT = "SELECT count(*) AS n FROM item_list WHERE materialization = 'pr' AND state = 'review'"


def ask(source, text, **kw):
    return {"source": source, "text": text, "direction": "<=", "level": 3, **kw}


def checked(tmp_path):
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], [str(x) for x in problems if x.level == "error"]
    return spec


def test_a_model_query_of_one_part_makes_a_goal_on_that_part(tmp_path):
    p = spec_project(tmp_path)
    d = gf.draft(Live(p), p, ask("model", "all | keep flow.merging | as series", direction=">=", level=0.5))
    assert d["yaml"] == 'goals:\n  merging-held:\n    flow: merging\n    hold: ">= 0.5"'
    assert d["name"] == "merging-held" and d["file"] == "ergostat.yaml" and "flow.merging's rate" in d["reads"]
    before = (tmp_path / "ergostat.yaml").read_text()
    assert "merging-held" not in before                              # a draft writes nothing
    got = gf.save(Live(p), p, ask("model", "all | keep flow.merging | as series", direction=">=", level=0.5,
                                  expect=d["hash"]), {**SNAP, "at": time.time()})
    assert got["status"] == "accepted" and got["goal"] == "merging-held" and got["kind"] == "control"
    text = (tmp_path / "ergostat.yaml").read_text()
    added = '  merging-held:\n    flow: merging\n    hold: ">= 0.5"\n'
    assert added in text and text.replace(added, "") == before                # in its goals:, as declared: no inferred:
    assert text.index(added) > text.index("goals:") and "inferred" not in text
    spec = checked(tmp_path)
    g = spec.goals["merging-held"]
    assert (g.of.kind, g.of.name, g.hold.op, g.hold.value) == ("flow", "merging", ">=", 0.5)
    changed = [e for e in p.events.query(n=None, type="ergostat.model.changed")]
    assert changed and changed[-1]["data"]["accepted_by"] == "owner" and changed[-1]["data"]["kind"] == "control"


def test_a_model_query_of_several_series_or_no_quantity_says_to_choose_one(tmp_path):
    p = spec_project(tmp_path)
    with pytest.raises(gf.GoalError, match="answers 2 series.*choose one"):
        gf.draft(Live(p), p, ask("model", "all | keep stock.in-review, flow.merging | as series"))
    with pytest.raises(gf.GoalError, match="holds one number"):
        gf.draft(Live(p), p, ask("model", "all | keep stock.in-review, flow.merging | as table"))
    with pytest.raises(gf.GoalError, match="is in prs, not hours"):
        gf.draft(Live(p), p, ask("model", "all | keep stock.in-review | as series", unit="hours"))


def test_a_sql_query_of_one_number_is_read_by_the_goal_s_own_sensor(tmp_path):
    p = spec_project(tmp_path)
    now = time.time()
    for n in range(3):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 600 + n)
        p.events.add("pr.review-asked", item=f"pr/{n}", at=now - 500 + n)
    d = gf.draft(Live(p), p, ask("sql", COUNT, unit="prs", name="review-queue"))
    assert d["now"] == 3.0 and "every minute" in d["reads"]
    assert d["yaml"] == ('goals:\n  review-queue:\n    query: "' + COUNT + '"\n    source: sql\n    hold: "<= 3"\n'
                         '    unit: prs')
    gf.save(Live(p), p, ask("sql", COUNT, unit="prs", name="review-queue"), {**SNAP, "at": now})
    spec = checked(tmp_path)
    s = spec.auxiliaries["review-queue"].sensors["main"]
    assert s.query == {"source": "sql", "sql": COUNT} and s.every == 60
    p2 = Project(mdl.load(tmp_path))
    assert engine.read_sensor(p2.model.spec, s, p2.events) == (3.0, "")


def test_a_sql_query_that_is_not_one_number_is_refused_saying_how_to_reduce_it(tmp_path):
    p = spec_project(tmp_path)
    for n in range(2):
        p.events.add("pr.opened", item=f"pr/{n}")
    with pytest.raises(gf.GoalError, match="answers 2 rows.*reduce"):
        gf.draft(Live(p), p, ask("sql", "SELECT id FROM item_list WHERE materialization = 'pr'"))
    with pytest.raises(gf.GoalError, match="sensor has no page"):
        gf.draft(Live(p), p, ask("sql", "SELECT count(*) FROM item_list WHERE materialization = :materialization"))


def test_an_events_query_is_counted_in_sql_instead(tmp_path):
    p = spec_project(tmp_path)
    with pytest.raises(gf.GoalError, match="events view"):
        gf.draft(Live(p), p, ask("events", "type == 'pr.opened'"))


def test_a_promql_query_of_one_series_is_the_goal_s_query(tmp_path, monkeypatch):
    p = spec_project(tmp_path)
    from ergostat import datasources
    answers = {"n": 1}

    def query(spec, name, text, g, seconds, given=None, store=None, project=None, **kw):
        return {"series": [{"name": f"s{i}", "values": [1.0, 2.5]} for i in range(answers["n"])]}
    monkeypatch.setattr(datasources, "query", query)
    q = 'sum(rate(ergostat_events_total{type="pr.opened"}[1h]))'
    d = gf.draft(Live(p), p, ask("promql", q, level=10, unit="per hour"))
    assert d["now"] == 2.5 and d["yaml"].splitlines()[2] == '    query: "sum(rate(ergostat_events_total{type=\\"pr.opened\\"}[1h]))"'
    gf.save(Live(p), p, ask("promql", q, level=10, unit="per hour"), {**SNAP, "at": time.time()})
    spec = checked(tmp_path)
    assert spec.auxiliaries["query-held"].sensors["main"].query == {"source": "ergostat", "promql": q}
    answers["n"] = 2
    with pytest.raises(gf.GoalError, match="answers 2 series.*sum"):
        gf.draft(Live(p), p, ask("promql", "rate(x[5m])"))
    with pytest.raises(gf.GoalError, match="has no page"):
        gf.draft(Live(p), p, ask("promql", "x{system=\"$system\"}"))


def test_the_setpoint_and_the_name_are_checked_and_a_stale_preview_is_not_written(tmp_path):
    p = spec_project(tmp_path)
    m = "all | keep flow.merging | as series"
    with pytest.raises(gf.GoalError, match="direction"):
        gf.draft(Live(p), p, ask("model", m, direction="<>"))
    with pytest.raises(gf.GoalError, match="level is a number"):
        gf.draft(Live(p), p, ask("model", m, level="lots"))
    with pytest.raises(gf.GoalError, match="already"):
        gf.draft(Live(p), p, ask("model", m, name="few-in-review"))
    with pytest.raises(pr.ProposalError, match="changed since it was shown"):
        gf.save(Live(p), p, ask("model", m, expect="0" * 16), {**SNAP, "at": time.time()})
    assert "merging-held" not in (tmp_path / "ergostat.yaml").read_text()


def test_the_page_drafts_and_saves_through_the_api(tmp_path):
    import json

    from ergostat.web.numbers_api import goal
    p = spec_project(tmp_path)
    live = Live(p)
    body = json.dumps(ask("model", "all | keep flow.merging | as series")).encode()
    code, d = goal(live, "goals/draft", body, 3600)
    assert code == 200 and "edit" not in d and d["hold"] == "<= 3"
    code, got = goal(live, "goals/save", json.dumps({**json.loads(body), "expect": d["hash"]}).encode(), 3600)
    assert code == 200 and got["goal"] == "merging-held"
    assert goal(live, "goals/draft", json.dumps(ask("events", "true")).encode(), 3600)[0] == 409
