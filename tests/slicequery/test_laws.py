"""The laws L1 to L12 of docs/proposals/query-language-fresh.md section 8, on the engine (ergostat/slicequery), each
over 300 generated graphs and pipelines (tests/slicequery/laws.py; gen.py's generator, seeded)."""

import pytest

from .laws import LAWS, check

GRAPHS, TRIES = 100, 3


@pytest.mark.parametrize("law", sorted(LAWS))
def test_law(law):
    assert check(LAWS[law], seed=sum(map(ord, law)), graphs=GRAPHS, tries=TRIES) is None


def test_bounded_repetition_on_a_chain():
    """`r{n,m}` on a chain, where every count is visible, against the derivative oracle (review 4)."""
    from ergostat.slicequery.graph import Graph
    from ergostat.slicequery.parse import parse_step
    from ergostat.slicequery.evaluate import apply
    from ergostat.slicequery.slice import Ctx, Slice
    from tests.slicequery.reference.graph import Graph as Ref
    from . import gen
    ids = "abcde"
    nodes = [{"id": "sys", "kind": "system", "name": "sys"}] + [{"id": x, "kind": "stock", "name": x} for x in ids]
    contains, rels = [["sys", x] for x in ids], [[x, "r1", y] for x, y in zip(ids, ids[1:])]
    g, ref = Graph(nodes, contains, rels), Ref([dict(n) for n in nodes], contains, rels)
    want = {"r1{0,0}": set(), "r1{0}": set(), "r1{1}": {"b"}, "r1{2}": {"c"}, "r1{0,2}": {"b", "c"},
            "r1{1,}": set("bcde"), "r1{3,1}": set(), "r1{2,3}": {"c", "d"}, "r1?": {"b"}, "r1*": set("bcde")}
    for path, ends in want.items():
        ctx = Ctx(g, frozenset(range(g.n)))
        got = apply(ctx, Slice(frozenset({g.index["a"]})), parse_step("follow " + path))
        assert {g.key[i] for i in got.H} - {"a"} == ends == gen.follow_ends(ref, path, {"a"}, set(ref.order)), path
