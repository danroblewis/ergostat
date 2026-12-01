"""The rough edges docs/QUERYING.md's writer found in the model query, each fixed (2026-11-30), on Story 1's record
(tests/fixtures/story1): where's comparisons of numbers and durations; an item's took; goal X | as document the goal's
own row; sort by any reading; item X | sessions as items | follow sessions; projection X | definition its own; inbox
narrowed by the selection; and a panel kind's name after as."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import parse
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("story1_build_fixes", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    p = story1.build(tmp_path_factory.mktemp("fixes") / "chirp", now, held=True)
    return p, Live(p), now


def ask(s, text: str, **more) -> dict:
    p, live, now = s
    values = {"system": "chirp", "item": story1.worked_task(p), "session": story1.WORKED, "agent": "drafter", **more}
    return answer(live, p, text, values, now - 900, time.time(), 60, time.monotonic() + 30, False)


def col(got: dict, name: str) -> list:
    i = [c["name"] for c in got["columns"]].index(name)
    return [r[i] for r in got["rows"]]


# ---- 1. where < > <= >=
def test_comparisons_parse():
    c = parse("all | where x <= 5m").steps[0].args["where"]
    assert c.op == "cmp" and c.value[0] == "<=" and c.value[1].text == "5m"
    assert parse("all | where x>=2 and y<1.5").steps[0].args["where"].op == "and"


def test_where_compares_numbers_of_items(seeded):
    every = col(ask(seeded, "chirp | projection task | items | show events | as table"), "events")
    assert every and len(set(every)) > 1
    cut = sorted(every)[len(every) // 2]
    got = col(ask(seeded, f"chirp | projection task | items | where events > {cut} | show events | as table"), "events")
    assert got and all(x > cut for x in got)        # (asked of the source: of every item, never of the 500 read)
    got = col(ask(seeded, f"chirp | projection task | items | where events <= {cut} | show events | as table"), "events")
    assert got and all(x <= cut for x in got)
    got = ask(seeded, f"chirp | projection task | items | where events > {cut} | show events | as table")
    assert "l.events > :w0" in got["compiled"][0]["text"]


def test_where_compares_numbers_of_rows_and_durations(seeded):
    took = col(ask(seeded, "all | where kind = block | runs | show took | as table"), "took")
    assert any(x is not None for x in took)
    got = col(ask(seeded, "all | where kind = block | runs | where took >= 0s | show took | as table"), "took")
    assert len(got) == sum(1 for x in took if x is not None)
    assert not ask(seeded, "all | where kind = block | runs | where took > 1000d | as table")["rows"]


def test_a_comparison_of_text_is_refused(seeded):
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | where kind = stock | where name > 3 | as table")
    assert "not a number or a duration" in e.value.reason
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | projection task | items | where events > soon | as table")
    assert "compare a number or a duration" in e.value.reason
