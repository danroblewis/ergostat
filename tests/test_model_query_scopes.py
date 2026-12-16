"""The scope graph (modelquery/scopes.py; docs/proposals/model-shaped-pages.md 3): each view's separable parts, the
truly separable parts, the context, the overlaps between scopes across views; a drawing's segments; the ``scope`` and
``scopes`` steps."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.graph import graph_of
from ergostat.modelquery.scopes import compute, scopes_of
from ergostat.store import Project
from ergostat.web.server import Live
from tests.test_model_query import ask, chirp  # noqa: F401  (the fixture)

TWO = """\
name: two
budget:
  daily: 5
  max-cost: 1
stocks:
  queue:
    unit: things
    sensor: {run: echo 1, every: 1m}
  backlog:
    unit: things
    sensor: {run: echo 1, every: 1m}
flows:
  fill:
    to: queue
  drain:
    from: queue
  arrive:
    to: backlog
  serve:
    from: backlog
goals:
  keep-full:
    stock: queue
    hold: ">= 5"
  keep-low:
    stock: backlog
    hold: "<= 3"
blocks:
  filler:
    type: program
    goal: keep-full
    until: ">= 8"
    run: echo 1
    out: flow.fill
  server:
    type: program
    goal: keep-low
    until: "<= 1"
    run: echo 1
    out: flow.serve
"""


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    d = tmp_path_factory.mktemp("sc") / "two"
    d.mkdir()
    (d / "ergostat.yaml").write_text(TWO)
    p = Project(mdl.load(d))
    return p, Live(p)


def at(pl, text):
    p, live = pl
    now = time.time()
    return answer(live, p, text, {}, now - 3600, now, 60, time.monotonic() + 10)


def test_two_unlinked_halves_are_two_parts_in_every_view_and_the_budget_is_context(two):
    m = two[0].model
    g = graph_of(m)
    sg = compute(g, m, set(g.nodes))
    c = sg.counts()
    assert c["model"] == 2 and c["dynamics"] == 2 and c["control"] == 2 and c["loop"] == 2
    assert "budget.daily" in sg.context
    names = {s.id for s in sg.scopes}
    assert {"model:keep-full", "model:keep-low", "dynamics:queue", "dynamics:backlog", "control:keep-full",
            "loop:keep-low"} <= names
    # each scope falls in exactly one truly separable part, and the two halves never overlap
    for s in sg.scopes:
        assert len(s.parts) == 1
    halves = {s.id: s.parts[0] for s in sg.scopes}
    for e in sg.edges:
        assert halves[e["a"]] == halves[e["b"]]
    # the views overlap where they share elements: the dynamics part inside its truly separable part
    e = next(x for x in sg.edges if {x["a"], x["b"]} == {"model:keep-full", "dynamics:queue"})
    assert e["contains"] == "model:keep-full" and 0 < e["jaccard"] < 1
    # the blocks go with the part whose roles they fill
    assert "block.filler" in sg.by_id("model:keep-full").elements


def test_the_scope_graph_is_kept_per_slice(two):
    m = two[0].model
    g = graph_of(m)
    assert scopes_of(g, m, set(g.nodes)) is scopes_of(g, m, set(g.nodes))


def test_a_drawing_says_its_segments_in_the_models_scopes(two):
    got = at(two, "all | as dynamics")
    segs = [s for s in got["segments"] if not s.get("rest")]
    assert sorted(s["scope"] for s in segs) == ["dynamics:backlog", "dynamics:queue"]
    assert all(len(s["scopes"]) == 1 for s in segs)
    drawn = {n["id"] for n in got["nodes"]}
    assert set().union(*(set(s["nodes"]) for s in got["segments"])) | set(got["segments_loose"]) == drawn
    assert got["scope_graph"]["counts"]["dynamics"] == 2
    ctl = at(two, "all | as control")
    assert {s["scope"] for s in ctl["segments"] if s["scope"]} == {"control:keep-full", "control:keep-low"}


def test_scope_keeps_one_part_and_scopes_lists_them(two):
    rows = at(two, "all | scope dynamics:queue | as table")["rows"]
    assert {r[0] for r in rows} == {"stock.queue", "flow.fill", "flow.drain"}
    assert {r[0] for r in at(two, "all | scope keep-low | goals | as table")["rows"]} == {"goal.keep-low"}
    listed = at(two, "all | scopes | where view = control | as table")
    names = [c["name"] for c in listed["columns"]]
    assert [r[names.index("scope")] for r in listed["rows"]] == ["control:keep-full", "control:keep-low"]
    one = at(two, "all | scope dynamics:queue | scopes | as table")
    assert all("model:keep-full" in r[names.index("parts")] for r in one["rows"])
    with pytest.raises(QueryError, match="not a scope of this slice"):
        at(two, "all | scope nothing | as table")
    graph = at(two, "all | scopes | as graph")
    assert graph["shape"] == "graph"


def test_chirps_own_part_is_one_and_modelling_is_context(chirp):  # noqa: F811
    m = chirp[0].model
    g = graph_of(m)
    sg = compute(g, m, set(g.nodes))
    assert sg.counts()["model"] == 1 and "goal.model-fits" in sg.context
    assert any(s.view == "lifecycle" and s.name == "task" for s in sg.scopes)
    got = ask(chirp, "(all; ergostat) | as dynamics")
    assert any(s.get("context") for s in got["segments"])


def test_the_plan_offers_each_parts_diagram_and_questions_with_its_scope(two):
    p, live = two
    now = time.time()
    plan = answer(live, p, "all", {}, now - 3600, now, 60, time.monotonic() + 10, bare="plan")
    sc = [c for c in plan["candidates"] if c.get("scope")]
    ids = {c["id"] for c in sc}
    assert {"scope-model:keep-full", "scope-model:keep-low"} <= ids
    assert "scope-goals-model:keep-full" in ids and "scope-stocks-model:keep-low" in ids
    # one candidate per element set and question: a part the same in two views is asked once
    keys = [(tuple(c["scope"]["elements"]), c["id"].split("-")[1] if c["id"].count("-") > 1 else "d") for c in sc]
    assert len(keys) == len(set(keys))
    for c in sc:
        assert c["scope"]["view"] and c["scope"]["elements"] and c["query"].startswith("all | scope ")
        assert len(c["scope"]["parts"]) == 1
        assert 0 < c["scope"]["share"] < 1                # (a part answers a share of its view's question)
    from ergostat.modelquery.candidates import MOST_SCOPED
    assert len(sc) <= MOST_SCOPED
    for c in sc[:4]:                                  # (each is answered)
        answer(live, p, c["query"], {}, now - 3600, now, 60, time.monotonic() + 10)


def test_the_bare_plan_offers_each_drawing_cut_by_the_scope_graph_beside_its_sections(two):
    p, live = two
    now = time.time()
    plan = answer(live, p, "all", {}, now - 3600, now, 60, time.monotonic() + 10, bare="plan")
    assert all("scope" not in s for s in plan["sections"])            # (the slice as written is unchanged)
    sc = plan["scoped"]
    assert {(s["section"], s["scope"]["id"]) for s in sc} >= {("dynamics", "dynamics:queue"), ("dynamics", "dynamics:backlog"),
                                                               ("control", "control:keep-full"), ("control", "control:keep-low")}
    for s in sc:
        got = answer(live, p, s["query"], {}, now - 3600, now, 60, time.monotonic() + 10, bare=s["ask"])
        assert got["shape"] == s["section"] and got["nodes"]
