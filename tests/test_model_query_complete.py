"""Type-directed completion at the cursor (modelquery/complete.py ``suggest``; GET /api/query/complete), and the
analyser's diagnostics with their severity (GET /api/query/check): an error-recovering read of the text before the
cursor gives the type held there (20.2) and what may come next, the names after a singular those of the slice the steps
before it left, read from the model's graph alone."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.complete import suggest
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
CURSOR = "‸"


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    d = tmp_path_factory.mktemp("complete") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    return Project(mdl.load(d))


def labels(p, text: str) -> list[str]:
    before = text.split(CURSOR)[0]
    return [o["label"] for o in suggest(p.model, before, {"system": "chirp"})["options"]]


# (text with its cursor, what must be offered, what must not be)
CASES = [
    # the start
    ("‸", {"chirp", "modelling", "all", "$system"}, {"goals"}),
    ("ch‸", {"chirp"}, set()),
    # after | on a slice: the steps a slice takes
    ("all | ‸", {"goals", "blocks", "goal", "block", "where", "during", "since", "as of", "loops through", "items",
                 "runs", "events", "against", "as"}, {"stays", "compare"}),
    # after | on rows: the conversions those rows take, and shaping; no slice step
    ("all | materialization task | items | ‸", {"stays", "compare", "events", "show", "where", "as", "against"},
     {"goals", "goal", "during", "loops through"}),
    ("all | events | ‸", {"where", "show", "as"}, {"items", "goals", "during"}),
    # after a plural noun: the words for that kind
    ("all | goals ‸", {"met", "stuck", "correcting", "unmeasured", "in", "not"}, {"ai", "failing"}),
    ("all | blocks ‸", {"ai", "person", "rule", "failing", "ran", "in"}, {"stuck"}),
    ("all | blocks in ‸", {"chirp", "modelling"}, {"ai"}),
    # after a singular: its names, those of the slice so far
    ("all | goal ‸", {"pending-short"}, {"events-explained"}),     # (modelling's: ergostat's own, 2026-12-16)
    ("ergostat | goal ‸", {"events-explained"}, {"pending-short"}),
    ("chirp | goal ‸", {"pending-short"}, {"events-explained", "model-fits"}),
    ("modelling | goal ‸", {"events-explained", "model-fits"}, {"pending-short"}),
    ("chirp | block ‸", {"starter"}, {"drafter"}),
    ("all | goal pending-short | keep ‸", {"stock.tasks-pending", "block.starter"}, {"block.drafter"}),
    # after show or where on rows: the columns those rows have
    ("all | materialization task | items | show ‸", {"id", "state", "first", "last", "cost"}, {"rung"}),
    ("all | materialization task | states | where ‸", {"state", "items now", "median stay"}, {"rung"}),
    ("all | goals | where ‸", {"kind", "name", "state", "rung"}, set()),
    ("all | goals | where state = ‸", {"met", "stuck"}, set()),
    # after as: only the renderings the type allows, and of on a slice
    ("all | goals | as ‸", {"table", "control", "dynamics", "series", "of", "stat"}, {"log", "transcript"}),
    ("all | events | as ‸", {"log", "transcript", "table"}, {"control", "dynamics", "of"}),
    ("all | as of ‸", {"$window"}, set()),
    # time words and against
    ("all | during ‸", {"1h", "1d", "$window"}, set()),
    ("all | since ‸", {"start"}, set()),
    ("all | goals | against ‸", {"1h", "1d", "1w"}, {"$window"}),
    ("all | goals | against 1d ‸", {"ago"}, set()),
    ("all | loops ‸", {"through"}, set()),
    # inside groups: a member's start
    ("all | (‸", {"goals", "goal", "blocks"}, {"as", "during"}),
    ("all | (goals stuck; ‸", {"goals", "stocks"}, {"as"}),
    ("(‸", {"chirp", "all"}, {"goals"}),
    ("all | in (‸", {"chirp", "all"}, set()),
    ("all | as (‸", {"control", "dynamics", "table"}, set()),
]


@pytest.mark.parametrize("text, offered, not_offered", CASES, ids=[c[0] for c in CASES])
def test_what_is_offered_at_the_cursor(chirp, text, offered, not_offered):
    got = set(labels(chirp, text))
    assert offered <= got, sorted(offered - got)
    assert not (not_offered & got), sorted(not_offered & got)


def test_each_suggestion_says_what_it_is(chirp):
    got = suggest(chirp.model, "chirp | goal ", {"system": "chirp"})
    one = next(o for o in got["options"] if o["label"] == "pending-short")
    assert "goal" in one["detail"] and "chirp" in one["detail"]          # (what it is, and the system it is in)
    assert got["held"] == "slice" and got["from"] == len("chirp | goal ")
    steps = suggest(chirp.model, "all | materialization task | items | ", {})
    assert steps["held"] == "rows:items" and all(o.get("detail") for o in steps["options"])


def test_the_word_being_typed_is_replaced_from_where_it_begins(chirp):
    got = suggest(chirp.model, "chirp | goal pend", {"system": "chirp"})
    assert got["from"] == len("chirp | goal ") and "pending-short" in [o["label"] for o in got["options"]]


def test_a_completion_is_quick(chirp):
    """Within 50 ms on the fixture, the graph built once a model load (as the editor asks it on every key)."""
    suggest(chirp.model, "all | goal ", {})                       # (the graph, made once)
    for text in ("all | ", "chirp | goals | where state = ", "chirp | goal pending-short | keep ", "all | goals | as ",
                 "all | materialization task | items | show ", "modelling | goal "):
        t0 = time.perf_counter()
        suggest(chirp.model, text, {"system": "chirp"})
        assert (time.perf_counter() - t0) * 1000 < 50, text


def test_the_api_completes_and_checks_with_severities(chirp):
    live = Live(chirp)
    got = _answer(live, "query/complete", {"text": ["chirp | goal "], "values": ['{"system": "chirp"}']}, chirp)
    assert [o["label"] for o in got["options"]][:1] == ["pending-short"]
    said = _answer(live, "query/check", {"source": ["model"],
                                         "text": ["all | materialization task | items | with runs | as table"]}, chirp)
    assert [(d["severity"], d["code"]) for d in said["diagnostics"]] == [("warning", "widening")]
    assert "error" not in said
    alias = _answer(live, "query/check", {"source": ["model"], "text": ["all | where kind = goal | as table"]}, chirp)
    assert [d["severity"] for d in alias["diagnostics"]] == ["info"]
    panel = _answer(live, "query/check", {"source": ["model"], "text": ["all | goals"], "panel": ["1"]}, chirp)
    assert [(d["severity"], d["code"]) for d in panel["diagnostics"]] == [("error", "panel-needs-as")]
    bad = _answer(live, "query/check", {"source": ["model"], "text": ["all | goal nosuch | as table"]}, chirp)
    assert bad["error"] == "nosuch is not a goal of the model" and bad["diagnostics"][0]["severity"] == "error"
