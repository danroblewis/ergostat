"""The new engine asked as a panel asks it (slicequery/api.py), and which engine answers (query/engine.py): a text the
new grammar reads strictly goes to it when the entry says `engine: auto` (the Query page), any other keeps the model
query engine. Every slice renders in every `as` on a real store (invariant 15, rule 2)."""

from __future__ import annotations

import json

from ergostat.query.engine import _new_engine
from ergostat.query.parse import SourceQuery
from ergostat.slicequery import is_new
from ergostat.slicequery.api import ask, bind
from ergostat.slicequery.parse import RENDERINGS

from .test_audit import MODULES, proj  # noqa: F401  (the store-backed project, built once)


def test_no_as_answers_the_slice_picture(proj):  # noqa: F811
    p, _ = proj
    out = ask(p, "all | materializations module | where size = 0")
    assert (out["shape"], out["panel"], out["engine"]) == ("slice", "slice-picture", "slice")
    held = sum(1 for i in range(MODULES) if i % 7 == 0)
    box = next(b for b in out["boxes"] if b["name"] == "module")
    assert sum(r["held"] for r in box["rows"]) == held
    assert [s["step"] for s in out["steps"]] == ["all", "materializations module", "where size = 0"]
    json.dumps(out)                                   # (JSON as it is sent)


def test_every_rendering_draws_every_slice(proj):  # noqa: F811
    p, _ = proj
    for start in ("all", "all | items", "all | materializations module | where size = 99", "all | blocks rank"):
        for r in RENDERINGS:
            out = ask(p, f"{start} | as {r}")
            assert out.get("error") is None and out["engine"] == "slice", (start, r)
            json.dumps(out)


def test_as_process_counts_the_held_moves_exactly(proj):  # noqa: F811
    p, g = proj
    out = ask(p, "all | materializations module | as process")
    moves = sum(1 for x in range(g.n) if g.kind[x] == "move" and g.key[x].startswith("move.module/"))
    assert sum(e["count"] for e in out["edges"]) == moves


def test_the_text_decides_the_engine():
    q = lambda text, engine="auto": SourceQuery("q", "model", text, engine=engine)      # noqa: E731
    assert _new_engine(q("all | materializations lead | where margin > 0.1"), {})
    assert _new_engine(q("all | between goals g and materializations lead"), {})
    assert _new_engine(q("$system | stocks", "auto"), {"system": "code-split"})
    assert not _new_engine(q("all | materialization lead | items | count"), {})        # (the old grammar's)
    assert not _new_engine(q("all | materializations lead | as datasheet"), {})
    assert not _new_engine(q("all | materializations lead", None), {})                 # (not asked for: old engine)
    assert _new_engine(q("anything at all", "slice"), {})


def test_words_are_bound_before_reading():
    assert bind("$system | stocks", {"system": "code-split"}) == "code-split | stocks"
    assert bind("$system | stocks", {}) == "$system | stocks"
    assert is_new("code-split | stocks")
