"""``against``: a slice with itself at another time (docs/proposals/model-algebra.md 9.9, D11; modelquery/against.py),
on a record built to differ by a known set: two tasks arrive in the last hour, none a day before."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError, parse
from ergostat.modelquery.against import without
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()
D = 86400


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("against") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/3", at=NOW - 2 * D)
    p.events.add("task.started", item="task/3", at=NOW - 2 * D + 60)
    p.events.add("task.stopped", item="task/3", at=NOW - 2 * D + 120)
    p.events.add("task.arrived", item="task/1", at=NOW - 2 * D)
    p.events.add("task.started", item="task/1", at=NOW - 3000)
    p.events.add("task.arrived", item="task/2", at=NOW - 3000)
    return p, Live(p)


def ask(pl, text):
    p, live = pl
    return answer(live, p, text, {"system": "chirp"}, NOW - 7200, NOW, 60, time.monotonic() + 10)


def test_the_step_is_taken_out_with_its_pipe():
    text = "all | goals | show state | against 1d ago | as table"
    q = parse(text)
    assert without(text, next(s for s in q.steps if s.name == "against")) == "all | goals | show state | as table"


def test_a_table_says_now_then_and_what_changed(built):
    got = ask(built, "all | materialization task | states | show arrivals | against 1d ago | as table")
    names = [c["name"] for c in got["columns"]]
    assert names == ["state", "arrivals", "arrivals then", "change"]
    rows = {r[0]: dict(zip(names, r)) for r in got["rows"]}
    # (in the last two hours a task arrived in pending and one in running; a day before, none)
    assert rows["pending"]["arrivals then"] == 0 and rows["pending"]["arrivals"] > 0
    assert rows["pending"]["change"] == "changed: arrivals" and rows["running"]["change"] == "changed: arrivals"
    assert rows["stopped"]["change"] == ""
    assert got["against"] == {"added": 0, "removed": 0, "changed": 2, "ago": "1d", "seconds": float(D)}


def test_a_drawing_is_today_s_marked(built):
    got = ask(built, "chirp | goal pending-short | against 1d ago | as control")
    plain = ask(built, "chirp | goal pending-short | as control")
    assert [n["id"] for n in got["nodes"]] == [n["id"] for n in plain["nodes"]]
    assert set(got["against"]) >= {"added", "removed", "changed", "loops"}


@pytest.mark.parametrize("text, says", [
    ("all | goals | against 1d ago", "against draws one rendering"),
    ("all | goals | against 1d ago | as stat", "not as stat"),
    ("all | events | against 1d ago | as log", "not as log"),
    ("all | goals | against (all | stocks) | as table", "is a later phase"),
    ("all | goals | against 1d | as table", "ago goes here"),
    ("all | goals | against 1d ago | against 2d ago | as table", "one against a query"),
])
def test_what_against_refuses(built, text, says):
    with pytest.raises(QueryError, match=says.replace("(", r"\(")):
        ask(built, text)
