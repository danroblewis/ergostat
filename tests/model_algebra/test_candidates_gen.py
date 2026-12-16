"""The page's candidates generated from the model's structure and the query language's own grammar
(layout/candidates_gen.py): no list by kind; the steps each selection takes read from the language's definitions
(complete.EXPANDS, READS, SHAPE_FOLLOWS), each candidate asked once, the empty and the failing left out and said, two
with the same answer one, titles that are data, bounded by measured facts."""

from __future__ import annotations

import time

from ergostat.layout import candidates_gen as CG
from ergostat.modelquery import complete as C
from ergostat.modelquery.answer import answer
from ergostat.modelquery.graph import graph_of
from ergostat.modelquery.parse import EXPAND, NOUN_KIND, SHAPES


def probe_of(w):
    return lambda q: answer(w.live, w.p, q, w.values, w.since, w.until, 60, time.monotonic() + 60)


def test_a_system_s_candidates_are_its_parts_and_the_grammar_s_steps(story1):
    got = CG.generate(story1.p.model, "chirp", story1.values, probe=probe_of(story1), most=80)
    cs = got["candidates"]
    assert 20 <= len(cs) <= 80 and got["counts"]["generated"] > len(cs)
    g = graph_of(story1.p.model)
    names = {n.name for n in g.nodes.values()} | set(NOUN_KIND) | {"chirp", "all"}
    for c in cs:
        assert c["query"].startswith("chirp") and "?" not in c["says"], c
        head = c["says"].split(" ")[0]                  # (a title is data: a part's, a noun's or a scope's name, or the
        assert head in names or head in EXPAND or head in SHAPES or ":" in head, c["says"]   # language's step)
        assert c["says"] not in ("chirp", "all")
        assert not c["empty"] and c["panel"]
    assert len({c["says"] for c in cs}) >= 0.8 * len(cs)   # (titles tell them apart)
    queries = [c["query"] for c in cs]
    assert len(set(queries)) == len(queries)
    assert any(q.endswith("| as dynamics") for q in queries) and any(q.endswith("| as control") for q in queries)
    why = {d["why"].split(":")[0] for d in got["dropped"]}
    assert "empty" in why or "error" in why               # (what is left out is said)


def test_the_bound_ranks_by_distance_to_the_subject(story1):
    got = CG.generate(story1.p.model, "chirp | goal tasks-running-held", story1.values, probe=probe_of(story1),
                      most=30)
    assert got["counts"]["subject"] == ["goal.tasks-running-held"]
    ds = [c["distance"] for c in got["candidates"]]
    assert ds == sorted(ds)
    assert all(d["why"] == "past the first 30" for d in got["dropped"] if "past" in d["why"])


def test_one_item_s_steps_come_after_one_item(story1):
    got = CG.generate(story1.p.model, "all | item $item", story1.values, probe=probe_of(story1), most=200)
    qs = " ".join(c["query"] for c in got["candidates"])
    for step in ("lineage", "next", "changes", "through", "readers"):
        assert f"| {step} |" in qs, step
    got = CG.generate(story1.p.model, "chirp", story1.values, probe=None, most=5000)
    assert not any("| next |" in c["query"] for c in got["candidates"])   # (never after many)
    # (lineage sums over many items and kinds of thing since 2026-12-16: offered there too)
    assert any("| lineage |" in c["query"] for c in got["candidates"])


def test_the_steps_a_part_takes_are_the_language_s(story1):
    """READS is the language's own (beside EXPANDS): a step offered for a kind of part answers it; one that reads
    another kind is not offered."""
    m = story1.p.model
    sels = CG.selections(m, "chirp", story1.values)
    g = graph_of(m)
    block = next(s for s in sels if s["focus"] and s["focus"].startswith("block."))
    stock = next(s for s in sels if s["focus"] and s["focus"].startswith("stock."))
    assert CG._applies("runs", block, g, None, None) and not CG._applies("runs", stock, g, None, None)
    assert not CG._applies("steps", block, g, None, None)
    for step, kinds in C.READS.items():
        assert step in C.EXPANDS, step
        assert set(kinds) <= {"materialization", "goal", "block", "daemon", "item"}, step


def test_without_a_probe_nothing_is_asked_and_each_is_a_query_the_analyser_takes(story1):
    from ergostat.modelquery.complete import problem
    got = CG.generate(story1.p.model, "chirp | goal tasks-running-held", story1.values, probe=None, most=60)
    assert got["counts"]["asked"] == 0 and len(got["candidates"]) == 60
    for c in got["candidates"]:
        assert problem(story1.p.model, c["query"]) is None, c["query"]


def test_the_plan_offers_them_when_asked_for_the_general_candidates(story1):
    got = answer(story1.live, story1.p, "chirp", story1.values, story1.since, story1.until, 60,
                 time.monotonic() + 120, bare="plan-general")
    from ergostat.modelquery.answer import GENERAL_MOST
    assert got["plan"] and got["kind"] == "general" and got["candidates"] and got["sections"]
    assert got["generated"]["kept"] == len(got["candidates"])
    assert len(got["sections"]) + len(got.get("scoped") or []) + len(got["candidates"]) <= GENERAL_MOST
    assert all("chars" not in c for c in got["candidates"])


def test_the_plan_s_bound_is_the_page_model_s():
    from ergostat.modelquery.answer import GENERAL_MOST
    from ergostat.web.layout_solve import MOST_SECTIONS
    assert GENERAL_MOST == MOST_SECTIONS



def test_a_page_s_candidates_stay_in_its_slice(tmp_path):
    # (more filters never mean more content: $system at the top level is the top level's view, a nested system one box
    # (docs/proposals/model-algebra.md 4.4: "a child's inside parts cannot be chosen through the box"); no candidate
    # reaches inside it, and a named system offers its own parts alone)
    from ergostat import model as M
    (tmp_path / "ergostat.yaml").write_text(
        "name: nest\nstocks:\n  queue: {unit: tickets, system: inner}\n  spend: {unit: USD}\n"
        "goals:\n  queue-held: {stock: queue, hold: '<= 40', system: inner}\n  spend-held: {stock: spend, hold: '<= 1'}\n"
        "systems:\n  inner: {description: a system inside the top level}\n")
    m = M.load(tmp_path)
    top = set().union(*(s["parts"] for s in CG.selections(m, "$system", {"system": ""})))
    assert "goal.spend-held" in top and "system.inner" in top and not {"goal.queue-held", "stock.queue"} & top
    inner = set().union(*(s["parts"] for s in CG.selections(m, "$system", {"system": "inner"})))
    assert "goal.queue-held" in inner and not {"goal.spend-held", "stock.spend"} & inner
