"""The parts wired to nothing in the model (the language's words ``unwired`` and ``wired``: modelquery/select.py
``wired``; NOTES.md, *A lonely block is not structure*): which parts they are, one list of them as a page candidate
(complete.LISTED, layout/candidates_gen.py), and its rows saying what a drawing of each alone says (the same
``state:PART:unwired`` takeaway), so a drawing of one block alone says nothing the list does not."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.layout import candidates_gen as CG
from ergostat.layout.takeaways import takeaways_for
from ergostat.modelquery import complete as C
from ergostat.modelquery.answer import answer
from ergostat.modelquery.complete import slice_parts, suggest
from ergostat.modelquery.graph import graph_of
from ergostat.store import Project
from ergostat.web.server import Live

LONE = """\
name: lone
stocks:
  queue:
    unit: things
    sensor: {run: echo 1, every: 1m}
flows:
  fill:
    to: queue
  drain:
    from: queue
goals:
  keep-full:
    stock: queue
    hold: ">= 5"
daemons:
  feed:
    run: echo '{"type":"x.seen","item":"x/1"}'
blocks:
  filler:
    type: program
    goal: keep-full
    until: ">= 8"
    run: echo 1
    out: flow.fill
  tidy:
    type: program
    run: echo 1
    every: 1h
  sweep:
    type: program
    run: echo 1
    every: 1h
  reader:
    type: program
    run: echo 1
    every: 1h
    in: stock.queue
  feeder:
    type: program
    daemon: feed
"""


@pytest.fixture(scope="module")
def lone(tmp_path_factory):
    d = tmp_path_factory.mktemp("uw") / "lone"
    d.mkdir()
    (d / "ergostat.yaml").write_text(LONE)
    p = Project(mdl.load(d))
    return p, Live(p)


def at(pl, text):
    p, live = pl
    now = time.time()
    return answer(live, p, text, {}, now - 3600, now, 60, time.monotonic() + 30)


def probe_of(pl):
    return lambda q: at(pl, q)


def test_unwired_is_a_part_on_no_edge_and_wired_its_complement(lone):
    m = lone[0].model
    assert slice_parts(m, "all | drop internal | where unwired", {}) == {"block.tidy", "block.sweep"}
    assert slice_parts(m, "all | blocks unwired", {}) == {"block.tidy", "block.sweep"}
    # (a block that reads a stock is wired by what it reads; one that fills a role, by the role; a collector is
    # neither: it records what it saw, drawn blank)
    assert slice_parts(m, "all | blocks wired", {}) == {"block.filler", "block.reader", "block.keep-keep-full"}
    assert "block.feeder" not in slice_parts(m, "all | blocks unwired", {}) | slice_parts(m, "all | blocks wired", {})
    assert slice_parts(m, "all | stocks, flows, goals unwired", {}) == set()
    rows = at(lone, "all | blocks not unwired | as table")["rows"]
    assert {r[0] for r in rows} == {"block.filler", "block.reader", "block.feeder", "block.keep-keep-full"}


def test_the_words_are_offered_after_a_noun(lone):
    m = lone[0].model
    got = [o["label"] for o in suggest(m, "all | blocks ", {})["options"]]
    assert "unwired" in got and "wired" in got


def test_a_drawing_of_an_unwired_block_and_the_list_say_the_same_proposition(lone):
    m = lone[0].model
    g = graph_of(m)
    ctx = {"graph": g, "base": "all"}
    q = "all | block tidy | as control"
    drawn = {t["key"] for t in takeaways_for({"id": "d", "query": q, "answer": at(lone, q)}, ctx)}
    assert "state:block.tidy:unwired" in drawn
    q = "all | drop internal | where unwired | show name, kind, rung, state | as table"
    a = at(lone, q)
    assert sorted(r[1] if isinstance(r, list) else r["name"] for r in a["rows"]) == ["sweep", "tidy"]
    listed = takeaways_for({"id": "l", "query": q, "answer": a}, ctx)
    keys = {t["key"] for t in listed}
    assert {"state:block.tidy:unwired", "state:block.sweep:unwired"} <= keys
    one = next(t for t in listed if t["key"] == "state:block.tidy:unwired")
    same = next(t for t in takeaways_for({"id": "d", "query": "all | block tidy | as control",
                                          "answer": at(lone, "all | block tidy | as control")}, ctx)
                if t["key"] == "state:block.tidy:unwired")
    assert one["says"] == same["says"] and one["level"] == same["level"] == "warning"
    # (a wired list says nothing of the sort)
    q = "all | blocks not unwired | show name | as table"
    assert not any(t["key"].endswith(":unwired") for t in takeaways_for({"id": "w", "query": q, "answer": at(lone, q)}, ctx))


def test_the_generator_offers_one_list_of_the_unwired_parts_from_the_language_s_data(lone):
    m = lone[0].model
    assert "unwired" in C.LISTED
    got = CG.generate(m, "all", {}, probe=probe_of(lone), most=60)
    lists = [c for c in got["candidates"] if "where unwired" in c["query"]]
    assert len(lists) == 1, [c["query"] for c in got["candidates"]]
    c = lists[0]
    assert c["query"].endswith("| as table") and c["says"].startswith("unwired")
    assert "rung" in c["query"] and "last run" in c["query"]       # (the columns its parts' kinds hold)
    a = at(lone, c["query"])
    keys = {t["key"] for t in takeaways_for({"id": c["id"], "query": c["query"], "answer": a},
                                            {"graph": graph_of(m), "base": "all"})}
    assert {"state:block.tidy:unwired", "state:block.sweep:unwired"} <= keys
    # (ranked with the single parts' drawings or before them: one selection step, more parts)
    lone_drawing = next((x for x in got["candidates"] if x["query"] == "all | drop internal | block tidy | as control"),
                        None)
    if lone_drawing is not None:
        assert (c["distance"], c["steps"], -c["parts"]) <= (lone_drawing["distance"], lone_drawing["steps"],
                                                             -lone_drawing["parts"])


def test_no_list_where_nothing_is_unwired(lone):
    got = CG.generate(lone[0].model, "all | goal keep-full", {}, probe=probe_of(lone), most=60)
    assert not any("where unwired" in c["query"] for c in got["candidates"])


def test_a_generation_cut_short_by_its_bound_says_so_and_is_not_kept(lone):
    """A generation whose probing ran past its bound (a busy engine: the stocks page asked 8 of 67 in 69 s and kept
    none) says it was cut (``counts.cut``), so the plan does not keep it for ten minutes as the model's structure."""
    whole = CG.generate(lone[0].model, "all", {}, probe=probe_of(lone), most=60)
    cut = CG.generate(lone[0].model, "all", {}, probe=probe_of(lone), most=60, seconds=0.0)
    assert whole["counts"]["cut"] is False and cut["counts"]["cut"] is True
