"""The items group's kinds of panel (SPEC §4f): the kinds' overview, every kind's newest, a kind's states, model,
definition and paged list, and each part of one item. Each checks in a model's dashboards:, a wrong parameter is
refused at its line, and /api/dashboard answers each as its own endpoint does."""

import time

import pytest

from ergostat import model as mdl
from ergostat.spec.dashboards import query
from ergostat.store import Project
from ergostat.web import dashboard_api, server
from tests.test_dashboards import MODEL, errors, project

BOARD = """\
  items:
    title: Items, as the pages draw them
    panels:
      - {panel: projections, states: all, size: full, fit: true}
      - {panel: items-by-projection, q: t1, finished: show, per_projection: 10}
      - {panel: projection-model, projection: ticket}
      - {panel: item-summary, item: ticket/1}
      - {panel: item-why, item: ticket/4}
      - {panel: item-fields, item: ticket/1}
"""
TEXT = MODEL + BOARD


def test_each_kind_checks_and_round_trips(tmp_path):
    from ergostat.spec import read
    from ergostat.spec.dashboards import plain
    from tests.test_dashboards import write
    assert errors(tmp_path, TEXT) == []
    spec, _ = read(write(tmp_path, TEXT) / "ergostat.yaml")
    got = plain(spec.dashboards["items"])["panels"]
    assert [p["panel"] for p in got] == ["projections", "items-by-projection", "projection-model",
                                        "item-summary", "item-why", "item-fields"]
    assert got[0]["fit"] is True


@pytest.mark.parametrize("old, new, code, about", [
    ("{panel: projections, states: all, size: full, fit: true}", "{panel: projections, states: every}", "bad-dashboard", ""),
    ("{panel: items-by-projection, q: t1, finished: show, per_projection: 10}", "{panel: items-by-projection, per_projection: 0}", "bad-dashboard", ""),
    ("{panel: items-by-projection, q: t1, finished: show, per_projection: 10}", "{panel: items-by-projection, finished: yes}", "bad-dashboard", ""),
    ("{panel: projection-model, projection: ticket}", "{panel: projection-model, projection: tickets}", "unknown-ref", "projections.tickets"),
    ("{panel: item-summary, item: ticket/1}", "{panel: item-summary}", "bad-dashboard", ""),
    ("{panel: item-why, item: ticket/4}", "{panel: item-why, item: 4}", "bad-dashboard", ""),
    ("{panel: item-fields, item: ticket/1}", "{panel: item-fields, item: [ticket/1]}", "bad-dashboard", ""),
    ("{panel: item-fields, item: ticket/1}", "{panel: item-moves, item: ticket/1}", "bad-dashboard", ""),
    ("{panel: item-fields, item: ticket/1}", "{panel: item-fields, item: ticket/1, n: 0}", "unknown-key", ""),
])
def test_a_wrong_parameter_is_refused_at_its_line(tmp_path, old, new, code, about):
    text = TEXT.replace(old, new)
    assert text != TEXT
    got = errors(tmp_path, text)
    line = next(i for i, x in enumerate(text.splitlines(), 1) if new.strip() in x)
    assert [(p.code, p.about, p.where.line if p.where else None) for p in got] == [(code, about, line)], got


def test_an_item_of_any_id_checks_whether_recorded_or_not(tmp_path):
    assert errors(tmp_path, TEXT.replace("item: ticket/4}", "item: not/recorded}")) == []


def test_the_dashboard_answers_each_panel_as_its_own_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    project(tmp_path, TEXT)
    p = Project(mdl.load(tmp_path))
    live = server.Live(p)
    got = dashboard_api.answer(live, p, "items", {}, wait=True)
    assert all("answer" in x for x in got["panels"]), [x for x in got["panels"] if "answer" not in x]
    by = {x["panel"]["panel"]: x["answer"] for x in got["panels"]}
    assert "ticket" in {k["name"] for k in by["projections"]["projections"]}
    assert by["projection-model"]["projection"] == "ticket" and by["projection-model"]["counted_in"]
    assert [i["id"] for i in by["items-by-projection"]["items"]] == ["ticket/1"]          # searched: t1 alone
    for k in ("item-summary", "item-fields"):
        assert by[k]["id"] == "ticket/1" and "history" not in by[k], k
    assert by["item-why"]["known"] and not by["item-why"]["done"]                  # ticket/4 is doing, not done
    # each the very answer its endpoint gives, asked on its own of the same moment (why: only as the record is now)
    at = time.time() - 5
    past = dashboard_api.answer(live, p, "items", {"at": [str(at)]}, wait=True)
    for x in past["panels"]:
        decl = x["panel"]
        if decl["panel"] == "item-why":
            assert "never at=" in x["error"]
            continue
        params = {k: v for k, v in decl.items() if k not in ("panel", "title", "size", "note", "fit")}
        path = dashboard_api.PATHS[decl["panel"]]
        for k in [k for k in params if "{" + k + "}" in path]:
            path = path.replace("{" + k + "}", params.pop(k).replace("/", "%2F"))
        alone = server.api(live, path, {"since": [str(past["window"])], "at": [str(at)],
                                        **dashboard_api.FIXED.get(decl["panel"], {}), **query(params)})
        if decl["panel"] == "projection-model":   # asked alone it also carries its body as
            assert isinstance(alone.pop("yaml"), str) and "yaml" not in x["answer"]   # written, for the editor
        assert alone == x["answer"], decl["panel"]


@pytest.mark.parametrize("kind, says", [("item-field-chart", "items | numbers | as series"),
                                        ("item-events-histogram", "items | buckets | as series")])
def test_a_deleted_item_chart_is_a_model_error_saying_the_time_chart_to_write(tmp_path, kind, says):
    text = TEXT.replace("      - {panel: item-fields, item: ticket/1}\n",
                        f"      - {{panel: item-fields, item: ticket/1}}\n      - {{panel: {kind}, item: ticket/1}}\n")
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"], got
    assert "time-chart" in got[0].message and says in got[0].message and "ticket/1" in got[0].message
