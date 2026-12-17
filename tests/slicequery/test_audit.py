"""One test per finding of the shortcuts audit (2026-12-16: 26 places the old engine answered with less than the query
asks, by cap C, sample S, radius R, window W, heuristic H or greedy G): the same question asked of the new engine
(ergostat/slicequery) on a real project's store, its answer asserted equal to the truth counted straight from the store
(the item index's tables and the event log) or from the definition. Each finding's record is built past the old cap it
names (600 wanted modules past 500, 250 runs past 200, a cause chain of 12 past 4 hops, ...)."""

from __future__ import annotations

import textwrap
from collections import Counter

import pytest

from ergostat.slicequery import picture, render, store
from ergostat.slicequery.evaluate import evaluate
from ergostat.slicequery.graph import Graph
from ergostat.slicequery.parse import parse

T0 = 1_700_000_000.0
MODULES, WANTED, RUNS, CHAIN, CYCLE, OLD = 700, 600, 250, 12, 40, 10

MODEL = """
materializations:
  question:
    query: key.startswith('question/')
    fields:
      margin: number
      state:
        values: [asked, researching, answered]
    events:
      asked:
        when: type == 'question.asked'
        '...': data
        state: set('asked')
      ranked:
        when: type == 'question.ranked'
        '...': data
        state: set('researching')
      other:
        when: true
        '...': data
    relations:
      wants: module
  module:
    query: key.startswith('module/')
    fields:
      size: number
      state:
        values: [unread, read]
    events:
      added:
        when: type == 'module.added'
        '...': data
        state: set('unread')
      read:
        when: type == 'module.read'
        '...': data
        state: set('read')
      other:
        when: true
        '...': data
    relations:
      uses: module
blocks:
  rank: {type: program, run: 'true'}
  read-module: {type: program, run: 'true'}
  seed-old: {type: program, run: 'true'}
"""


def seed(ev) -> None:
    """The record: 700 modules (the first 10 added by seed-old alone), 600 of them wanted by question q0, 250 rank
    runs each reading a module, q0 ranked 600 times, a chain of 12 causes, a 40-module cycle of `uses`, and three
    modules each used by q1's wanted three (three equal paths between q1 and module m-z)."""
    evs = []

    def add(type, item, at, source=None, data=None, causedby=None, id=None):
        evs.append({"type": type, "item": item, "at": at, "source": source, "data": data or {}, "causedby": causedby,
                    "id": id})
    for i in range(MODULES):
        uses = {"uses": f"module/m{(i + 1) % CYCLE}"} if i < CYCLE else {}
        add("module.added", f"module/m{i}", T0 + i, source="seed-old" if i < OLD else None,
            data={"size": i % 7, **uses})
    add("module.added", "module/m-z", T0, data={"size": 1})
    for x in "abc":
        add("module.added", f"module/m-{x}", T0, data={"size": 1, "uses": "module/m-z"})
    add("question.asked", "question/q0", T0 + 1000, data={"wants": [f"module/m{i}" for i in range(WANTED)]})
    add("question.asked", "question/q1", T0 + 1000, data={"wants": ["module/m-a", "module/m-b", "module/m-c"]})
    add("question.asked", "question/q2", T0 + 1000)
    for r in range(RUNS):
        t = T0 + 2000 + r
        add("rank.ran", f"question/q2", t, source="rank", id=f"run{r}")
        add("module.read", f"module/m{100 + r}", t + 0.5, source="read-module", causedby=f"run{r}")
    for r in range(WANTED):
        add("question.ranked", "question/q0", T0 + 3000 + r, source="rank", data={"margin": r / WANTED})
    for c in range(CHAIN):
        add("question.ranked", "question/q2", T0 + 5000 + c, source="rank", id=f"chain{c}",
            causedby=f"chain{c - 1}" if c else None)
    ev.add_many(evs)


@pytest.fixture(scope="module")
def proj(tmp_path_factory):
    import os
    d = tmp_path_factory.mktemp("audit")
    home = d / "home"
    old = os.environ.get("ERGOSTAT_HOME")
    os.environ["ERGOSTAT_HOME"] = str(home)
    from ergostat import model as mdl
    from ergostat.store import Project
    (d / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    m = mdl.load(d)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    p = Project(m, note=False)
    seed(p.events)
    g = store.build(p)
    yield p, g
    if old is None:
        os.environ.pop("ERGOSTAT_HOME", None)
    else:
        os.environ["ERGOSTAT_HOME"] = old


def sql(p, q, *a):
    from ergostat.spec.itemindex import index_for
    ix = index_for(p.events, p.model.spec, False)
    with ix.snapshot():
        return ix.db.execute(q, a).fetchall()


def held(g: Graph, text: str, now=T0 + 10_000):
    a = evaluate(g, text, now=now)
    return a, Counter(g.kind[x] for x in a.slice.H)


def events(p) -> list[dict]:
    return p.events.query(n=None)


# --- C: caps

def test_01_every_stay_is_held_not_the_first_50(proj):
    p, g = proj
    _, c = held(g, "all | materializations module | moves")
    rid = {r for (r,) in sql(p, 'select rid from "items/module"')}
    assert c["move"] == sum(1 for (r,) in sql(p, "select rid from moves") if r in rid) > 50


def test_02_a_fields_elements_of_every_item_not_500(proj):
    p, g = proj
    _, c = held(g, "all | materializations module | items | where has size")
    assert c["item"] == MODULES + 4 > 500


def test_03_every_run_of_a_writer_not_100(proj):
    p, g = proj
    a, c = held(g, "all | blocks rank | follow ^source")
    truth = {e["id"] for e in events(p) if e["source"] == "rank"}
    assert picture.picture(a)["distinct_events"] == len(truth) == RUNS + WANTED + CHAIN


def test_04_a_blocks_runs_are_all_its_runs_not_the_newest_200(proj):
    p, g = proj
    a, c = held(g, "all | blocks rank | follow ^source | where type = rank.ran")
    assert c["event"] == RUNS > 200


def test_05_a_count_of_events_is_count_star_not_of_200_read(proj):
    p, g = proj
    a, c = held(g, "all | events")
    entries = sql(p, "select count(*) from item_events")[0][0]
    assert c["event"] >= entries and picture.picture(a)["distinct_events"] == len(events(p)) > 200
    out = render.draw(evaluate(g, "all | events | where type = question.ranked | as stat", now=T0 + 10_000))
    assert out["rows"][0][1] == WANTED + CHAIN


def test_06_a_writer_of_old_items_only_is_found_no_sample(proj):
    p, g = proj
    a, _ = held(g, "all | materializations module | items | events | follow source")
    names = {g.name[x] for x in a.slice.H if g.kind[x] == "block"}
    assert names == {"seed-old", "read-module", "rank"} - {"rank"}


def test_07_each_fields_setters_counted_over_every_item(proj):
    p, g = proj
    _, c = held(g, "all | materializations module | items | events | where source = seed-old")
    assert c["event"] == OLD


def test_08_follow_reaches_every_wanted_module_not_from_500(proj):
    p, g = proj
    _, c = held(g, "all | items question/q0 | follow wants")
    assert c["item"] == WANTED + 1 > 500


def test_09_follow_adds_every_related_item(proj):
    p, g = proj
    _, c = held(g, "all | materializations question | items | follow wants?")
    assert c["item"] == 3 + WANTED + 3


def test_10_an_items_changes_are_all_of_them_not_500(proj):
    p, g = proj
    _, c = held(g, "all | items question/q0 | events")
    assert c["event"] == WANTED + 1 > 500


# --- W: windows

def window_moves(p, lo, hi, kind):
    rid = {r for (r,) in sql(p, f'select rid from "items/{kind}"')}
    return sum(1 for r, t in sql(p, "select rid, t from moves") if r in rid and lo <= t <= hi)


def test_11_a_moves_count_and_times_are_of_one_window(proj):
    p, g = proj
    lo, hi = T0 + 2000, T0 + 2100
    a, c = held(g, f"all | materializations module | moves | during {lo} to {hi}")
    assert c["move"] == window_moves(p, lo, hi, "module") > 0
    assert all(lo <= g.time[x] <= hi for x in a.slice.H if g.kind[x] == "move")


def test_12_moves_of_a_materialization_and_of_its_items_agree(proj):
    p, g = proj
    lo, hi = T0 + 2000, T0 + 2100
    a1, _ = held(g, f"all | materializations module | moves | during {lo} to {hi}")
    a2, _ = held(g, f"all | materializations module | items | moves | during {lo} to {hi}")
    m = lambda a: {x for x in a.slice.H if g.kind[x] == "move"}      # noqa: E731
    assert m(a1) == m(a2)


def test_13_events_of_a_materialization_and_of_its_items_agree(proj):
    p, g = proj
    for w in ("", f" | during {T0 + 3000} to {T0 + 3100}"):
        a1, c1 = held(g, "all | materializations question | events" + w)
        a2, c2 = held(g, "all | materializations question | items | events" + w)
        assert c1["event"] == c2["event"] > 0


def test_14_a_writers_runs_in_the_window_are_windowed(proj):
    p, g = proj
    lo, hi = T0 + 3000, T0 + 3099
    _, c = held(g, f"all | blocks rank | follow ^source | during {lo} to {hi}")
    assert c["event"] == sum(1 for e in events(p) if e["source"] == "rank" and lo <= e["time"] <= hi) == 100


# --- S: samples

def test_15_the_time_strip_counts_every_held_timed_member(proj):
    p, g = proj
    a, c = held(g, "all | events")
    pic = picture.picture(a)
    assert sum(pic["time"]["counts"]) == c["event"]


def test_16_causes_follow_the_whole_chain_not_4_hops(proj):
    p, g = proj
    a, _ = held(g, f"all | events | where event = chain{CHAIN - 1} | follow caused-by+")
    assert {g.attrs[x]["event"] for x in a.slice.H} == {f"chain{c}" for c in range(CHAIN)}


def test_17_what_a_run_made_follows_every_hop(proj):
    p, g = proj
    a, _ = held(g, "all | events | where event = chain0 | follow ^caused-by+")
    assert {g.attrs[x]["event"] for x in a.slice.H} == {f"chain{c}" for c in range(CHAIN)}


# --- G, H: greedy and heuristic

def test_18_between_keeps_every_path_not_one_shortest(proj):
    p, g = proj
    a, _ = held(g, "all | between items question/q1 and items module/m-z")
    assert {g.name[x] for x in a.slice.H if g.kind[x] == "item"} == \
        {"question/q1", "module/m-a", "module/m-b", "module/m-c", "module/m-z"}


def test_19_follow_counts_edges_and_walks_past_what_was_narrowed(proj):
    p, g = proj
    got = [held(g, f"all | items module/m0 | follow uses{{1,{n}}}")[1]["item"] for n in (1, 2, 3)]
    assert got == [2, 3, 4]                       # (m0 and the modules 1, 2, 3 edges on)
    _, c = held(g, "all | items | where size = 0 | items module/m0 | follow uses+")
    assert c["item"] == CYCLE


def test_20_every_loop_is_followed_past_30_parts(proj):
    p, g = proj
    _, c = held(g, "all | items module/m0 | follow uses+")
    assert c["item"] == CYCLE > 30


def test_21_separable_parts_are_biconnected_components_not_a_hub_rule():
    """between on a hub (h, five neighbours) with a cycle through it: a simple path from a to z passes h once, so the
    cycle b, c is on none and neither is the spoke d; a hub rule would keep or cut them by degree."""
    nodes = [{"id": "s", "kind": "system", "name": "s"}] + [{"id": x, "kind": "stock", "name": x} for x in "habcdz"]
    contains = [["s", x] for x in "habcdz"]
    rels = [["a", "r", "h"], ["h", "r", "b"], ["b", "r", "c"], ["c", "r", "h"], ["h", "r", "z"], ["d", "r", "h"]]
    g = Graph(nodes, contains, rels)
    a = evaluate(g, "all | between stocks a and stocks z")
    assert {g.key[x] for x in a.slice.H} == {"a", "h", "z"}


def test_22_rows_have_one_order_whatever_the_filter(proj):
    p, g = proj
    t1 = render.draw(evaluate(g, "all | materializations module | items | where size = 0 | as table"))
    t2 = render.draw(evaluate(g, "all | materializations module | items | where size in (0, 1) | as table"))
    k1, k2 = t1["steps"], [s for s in t2["steps"] if s in set(t1["steps"])]
    assert k1 == k2 and len(k1) > 1


def test_23_every_items_events_not_the_first_50(proj):
    p, g = proj
    _, c = held(g, "all | materializations module | items | events")
    assert c["event"] == sum(1 for e in events(p) if (e["item"] or "").startswith("module/")) > 50


def test_24_a_large_slice_is_drawn_never_refused(proj):
    p, g = proj
    out = render.draw(evaluate(g, "all | materializations module | items | moves | as stat"))
    rid = {r for (r,) in sql(p, 'select rid from "items/module"')}
    assert out["rows"][0][1] == sum(1 for (r,) in sql(p, "select rid from moves") if r in rid) > 50


def test_25_a_fields_values_are_counted_over_every_held_item(proj):
    p, g = proj
    a, c = held(g, "all | materializations module | items")
    view = picture.view(a, picture.picture(a))
    box = next(b for b in view["boxes"] if b["name"] == "module")
    size = next(f for f in box["fields"] if f["name"] == "size")
    assert size["n"] == MODULES + 4 and size["distinct"] == 7
    assert dict((v, n) for v, n, _ in size["values"])[0] == sum(1 for i in range(MODULES) if i % 7 == 0)


def test_26_every_item_not_the_newest_5000(proj):
    p, g = proj
    _, c = held(g, "all | items")
    assert c["item"] == sum(sql(p, f'select count(*) from "items/{k}"')[0][0] for k in ("question", "module"))


def test_every_finding_has_a_test():
    import sys
    names = [n for n in dir(sys.modules[__name__]) if n.startswith("test_") and n[5:7].isdigit()]
    assert sorted(int(n[5:7]) for n in names) == list(range(1, 27))


def test_the_parser_reads_every_query_here():
    import re
    from pathlib import Path
    src = Path(__file__).read_text()
    for q in re.findall(r'"(all \|[^"]*)"', src):
        assert parse(q.replace("{{", "{").replace("}}", "}").replace("{n}", "2").replace("{lo}", "0").replace("{hi}", "1")
                     .replace("{CHAIN - 1}", "1"))


# (the mutants' extra checks: the audit's findings on graphs built here, no store)

def _chain_graph(n=8):
    nodes = [{"id": "s", "kind": "system", "name": "s"}] + [{"id": f"x{i}", "kind": "stock", "name": f"x{i}"} for i in range(n)]
    return Graph(nodes, [["s", f"x{i}"] for i in range(n)], [[f"x{i}", "r", f"x{i + 1}"] for i in range(n - 1)])


def test_C_no_cap_counts_or_reaches_less_than_all():
    g = _chain_graph()
    a = evaluate(g, "all | stocks | follow r")
    assert len(a.slice.H) == 8


def test_R_no_radius_in_follow_or_between():
    g = _chain_graph()
    assert len(evaluate(g, "all | stocks x0 | follow r+").slice.H) == 8
    assert len(evaluate(g, "all | between stocks x0 and stocks x7").slice.H) == 8


def test_G_between_keeps_every_path_not_one_shortest():
    nodes = [{"id": "s", "kind": "system", "name": "s"}] + [{"id": x, "kind": "stock", "name": x} for x in "abcde"]
    rels = [["a", "r", "b"], ["a", "r", "c"], ["a", "r", "d"], ["b", "r", "e"], ["c", "r", "e"], ["d", "r", "e"]]
    g = Graph(nodes, [["s", x] for x in "abcde"], rels)
    assert len(evaluate(g, "all | between stocks a and stocks e").slice.H) == 5


def test_S_no_sample_drops_an_old_member():
    nodes = [{"id": "s", "kind": "system", "name": "s"}, {"id": "m", "kind": "materialization", "name": "m"},
             {"id": "i", "kind": "item", "name": "i"}]
    nodes += [{"id": f"e{t}", "kind": "event", "name": f"e{t}", "attrs": {"time": t}} for t in range(10)]
    contains = [["s", "m"], ["m", "i"]] + [["i", f"e{t}"] for t in range(10)]
    g = Graph(nodes, contains, [])
    a = evaluate(g, "all | events", now=10)
    pic = picture.picture(a)
    assert sum(pic["time"]["counts"]) == 10
