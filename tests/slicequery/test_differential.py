"""The engine (ergostat/slicequery) against the reference interpreter (tests/slicequery/reference, the design's
Appendix G.1) on the same graphs: generated ones, every pipeline of up to four steps from gen.py's pool, and the
code-split fixture (the design's section 9, its counts the reference's), when the fixture is on this machine.

One difference is the design's: the engine's `between` walks the model's own relations by default and the record's
with `through the record` (open question 3's proposed default); the reference always walks both. So an engine query
with `through the record` is compared with the reference's same query without it, and the engine's default `between`
is checked to hold no more than the reference's."""

from __future__ import annotations

import json
import os
import random
from collections import defaultdict

import pytest

from ergostat.slicequery.evaluate import evaluate
from ergostat.slicequery.graph import Graph

from . import gen
from .reference import lang as ref_lang
from .reference.graph import load as ref_load

FIXTURE = os.environ.get("ERGOSTAT_SLICE_FIXTURE",
                         "/private/tmp/claude-501/s/228137683527/scratchpad/qlang/fixture/code_split.json")


def both(g, ref, text, now=None):
    """(engine's held keys, reference's held ids, engine's text) for one query, under the reference's window."""
    lo, hi = ref.extent()
    now = hi if now is None else now
    e = evaluate(g, text, now=now, W=(lo, hi))
    r = ref_lang.run(ref, text.replace(" through the record", ""), now=now)   # (its page window: the extent too)
    return {g.key[x] for x in e.slice.H}, set(r.slice.H)


def test_generated_pipelines_agree():
    rng = random.Random(7)
    pool = [s for s in gen.ALL if not s.startswith("between") or "through the record" in s or " along " in s]
    tried = 0
    for g, ref in gen.graphs(11, 120):
        for _ in range(6):
            steps = gen.pipeline(rng, pool)
            text = " | ".join(["all", *steps])
            got, want = both(g, ref, text)
            assert got == want, (text, sorted(got ^ want)[:8])
            tried += 1
    assert tried == 720


def test_the_default_between_holds_no_more_than_through_the_record():
    for g, ref in gen.graphs(12, 120):
        for a, b in (("items", "blocks"), ("blocks b0", "materializations m0"), ("stocks", "items")):
            plain = evaluate(g, f"all | between {a} and {b}").slice.H
            rec = evaluate(g, f"all | between {a} and {b} through the record").slice.H
            assert plain <= rec or not plain


# ---- the fixture: the design's section 9 ----------------------------------------------------------------------------

def engine_load(path) -> Graph:
    d = json.load(open(path))
    inv = defaultdict(set)
    for _m, s in d["schema"].items():
        for r, spec in s["relations"].items():
            if spec.get("inverse"):
                inv[spec["inverse"]].add(r)
    for n in d["nodes"]:
        if n["kind"] == "kind":
            n["kind"] = "eventkind"
    return Graph(d["nodes"], d["contains"], d["relations"], inverses=inv, root=d["root"])


@pytest.fixture(scope="module")
def fixture():
    if not os.path.exists(FIXTURE):
        pytest.skip(f"the code-split fixture is not here ({FIXTURE})")
    return engine_load(FIXTURE), ref_load(FIXTURE)


EXAMPLES = {     # the design's section 9: each query's held count, the reference's on the fixture
    "all | materializations lead": 8103,
    "all | materializations lead | where serves = question/web": 5985,
    "all | materializations lead | where serves = question/web | where margin = 0.5008": 3981,
    "all | materializations question": 3669,
    "all | materializations question | where question.state = contested": 950,
    "all | materializations question | where question.state = contested | follow ^serves": 1924,
    "all | materializations question | where question.state = contested | follow ^serves | materializations lead": 974,
    "all | between goals leads-made and materializations lead along keeps/^counted-by": 3,
    "all | between goals leads-made and materializations lead through the record": 8835,
}


@pytest.mark.slow
def test_the_worked_examples_on_the_fixture(fixture):
    g, ref = fixture
    for text, n in EXAMPLES.items():
        got, want = both(g, ref, text)
        assert len(got) == len(want) == n, (text, len(got), len(want))
        assert got == want, text
    got, _ = both(g, ref, "all | materializations question | where question.state = contested | follow ^serves "
                          "| materializations lead | follow source")
    assert {g.name[g.index[k]] for k in got if k.startswith("block.")} == {"rank", "read-module"}
    plain, _ = both(g, ref, "all | between goals leads-made and materializations lead")
    rec, _ = both(g, ref, "all | between goals leads-made and materializations lead through the record")
    assert plain <= rec
    # (the default walks no edge of the record: what it holds of the record is lead's own contents, held whole)
    lead = g.index["materialization.lead"] if "materialization.lead" in g.index else None
    assert all(lead is not None and g.inside(g.index[k], lead) for k in plain if g.kind[g.index[k]] in ("event", "move"))


@pytest.mark.slow
def test_generated_pipelines_agree_on_the_fixture(fixture):
    g, ref = fixture
    rng = random.Random(3)
    nouns = ["materializations lead", "materializations question", "items", "states read", "blocks rank",
             "materializations module", "goals", "stocks"]
    tests = ["where state = read", "where margin > 0.1", "where lead.serves = question/web", "where type = valued",
             "without events", "where has value"]
    paths = ["follow serves", "follow ^serves", "follow source", "follow wants", "follow ^counted-by", "follow keeps"]
    for _ in range(25):
        steps = [rng.choice(nouns)] + [rng.choice(tests + paths + nouns) for _ in range(rng.randint(0, 3))]
        text = " | ".join(["all", *steps])
        got, want = both(g, ref, text)
        assert got == want, (text, len(got), len(want))
