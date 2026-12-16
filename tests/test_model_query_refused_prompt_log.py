"""The model query's round 5 (docs/roadmap/panels-consolidation.md): one item's refused changes (``item I | items |
refused``, from the item's fold, never the record's), a block's readings ``prompt`` and ``log`` (its files read as its
agent page reads them: inside the project only, never the state directory, the absolute paths taken out), a goal's
setpoint in its unit's words (a time kept in hours: ``≤ 21m``, never ``≤ 0.35``) with its ``unit``, and C8's
``log-tail`` and ``lines``, checked at load."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.runner import log_path
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r)) for r in got["rows"]]


@pytest.fixture
def chirp(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/9", data={"cost": 1}, at=NOW - 300)
    p.events.add("task.started", item="task/9", data={"cost": "lots"}, at=NOW - 200)     # (not a number: refused)
    p.events.add("task.stopped", item="task/9", data={"cost": 2}, at=NOW - 100)
    p.events.add("task.started", item="task/9", data={"cost": "more"}, at=NOW - 50)      # (refused again)
    p.events.add("task.arrived", item="task/8", data={"cost": 1}, at=NOW - 40)
    return p


REFUSED = "all | item $item | items | refused | as table"


def test_an_items_refused_changes_are_rows_newest_first_from_its_fold(chirp):
    got = ask(chirp, REFUSED, {"item": "task/9"})
    assert not got.get("error"), got
    rs = rows(got)
    assert [r["type"] for r in rs] == ["task.started", "task.started"] and rs[0]["time"] > rs[1]["time"]
    assert rs[0]["why"] == 'cost: "more" is not number' and rs[0]["form"] == "data" and rs[0]["event"]
    assert rs[0]["link"] == f"/query?source=events&match=task.started&from={rs[0]['time']}&to={rs[0]['time']}"
    from ergostat.spec import items as its
    assert [r["event"] for r in rs] == [r["event"] for r in reversed(its.fold(
        "task/9", chirp.events.query(n=None, item="task/9"), chirp.model.spec.items["task"]).refused)]
    # asked of its own events only (its key), never the record's
    assert [c["text"] for c in got["compiled"] if c["source"] == "events"] == ["key == 'task/9'"]


def test_an_item_with_nothing_refused_or_not_recorded_has_no_rows_never_an_error(chirp):
    for item in ("task/8", "task/none", "x/9"):
        got = ask(chirp, REFUSED, {"item": item})
        assert not got.get("error") and got["rows"] == [], (item, got)


def test_refused_follows_one_items_row(chirp):
    from ergostat.modelquery.parse import QueryError
    with pytest.raises(QueryError, match="refused follows one item .its fold.: item I | items | refused; these are 2"):
        ask(chirp, "all | materialization task | items | refused | as table")
    with pytest.raises(QueryError, match="refused follows one item's row"):
        ask(chirp, "all | materialization task | refused | as table")


# ---- a block's prompt and log

@pytest.fixture
def loop(tmp_path):
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    p = Project(mdl.load(d))
    return p


def reading(p, name, what):
    got = ask(p, f"(all; ergostat) | where kind = block and name = $agent | show {what} | as document", {"agent": name})
    assert not got.get("error"), got
    return got["value"].get(what)


def test_a_blocks_prompt_is_its_prompt_file_or_its_program(loop):
    assert reading(loop, "improver", "prompt").startswith("You are the improver")     # (ergostat's own template's file)
    assert reading(loop, "worker", "prompt").startswith("ls inbox | head -5")          # (a program: the command it runs)
    assert reading(loop, "keep-inbox-short", "prompt") is None                         # (a rule: its law is its definition)


def test_a_prompt_outside_the_project_or_under_the_state_directory_is_never_read(loop, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("the owner's token: abc123\n")
    inside = loop.dir / "token.md"                                                   # (under the state directory)
    inside.write_text("a token: def456\n")
    f = loop.model.path
    for where in (str(secret), str(inside)):
        f.write_text(f.read_text().replace("  worker:", f"  asker:\n    type: ai\n    prompt: {where}\n    run: echo 1\n"
                                                         f"    every: 1h\n  worker:", 1))
        p = Project(mdl.load(f.parent))
        assert "asker" in p.model.spec.blocks
        assert reading(p, "asker", "prompt") is None, where
        f.write_text(f.read_text().replace(f"  asker:\n    type: ai\n    prompt: {where}\n    run: echo 1\n    every: 1h\n", ""))


def test_a_blocks_log_is_its_last_lines_with_the_paths_taken_out(loop):
    root = str(Path(loop.model.spec.root).resolve())
    log_path(loop, "drop").write_text("".join(f"line {i} in {root}/inbox\n" for i in range(60)))
    got = reading(loop, "drop", "log").split("\n")
    assert len(got) == 40 and got[0] == "line 20 in inbox" and got[-1] == "line 59 in inbox"
    assert reading(loop, "worker", "log") is None                                     # (none yet)
    none = ask(loop, "all | where kind = block and name = $agent | where log | show log | as document", {"agent": "worker"})
    assert none["rows"] == []                                                          # (a quiet panel: not drawn)


# ---- a setpoint in its unit

TIMED = """\
name: timed
stocks:
  oldest-running:
    unit: hours
    sensor: {run: echo 0.2, every: 1m}
  oldest-waiting:
    sensor: {run: echo 0.1, every: 1m}
  backlog:
    unit: things
    sensor: {run: echo 3, every: 1m}
goals:
  running-on-time:
    stock: oldest-running
    hold: "<= 0.35"
  waiting-short:
    stock: oldest-waiting
    hold: "<= 21m"
  small-backlog:
    stock: backlog
    hold: "<= 20"
"""


def test_a_goal_kept_in_hours_says_its_setpoint_in_its_units_words(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(TIMED)
    p = Project(mdl.load(tmp_path))
    got = {r["name"]: r for r in rows(ask(p, "all | where kind = goal | show name, keeps, r, unit | as table"))}
    assert got["running-on-time"]["keeps"] == "oldest-running ≤ 21m" and got["running-on-time"]["unit"] == "hours"
    assert got["running-on-time"]["r"] == "≤ 21m"
    assert got["waiting-short"]["keeps"] == "oldest-waiting ≤ 21m" and got["waiting-short"]["unit"] == "h"
    assert got["small-backlog"]["keeps"] == "backlog ≤ 20" and got["small-backlog"]["unit"] == "things"
    from ergostat.state import goal_keeps
    spec = p.model.spec
    assert goal_keeps(spec, spec.goals["running-on-time"], "oldest-running", "<= 0.35") == "keeps oldest-running ≤ 21m"
    assert goal_keeps(spec, spec.goals["small-backlog"], "backlog", "<= 20") == "keeps backlog ≤ 20"


# ---- C8's log-tail and lines, checked at load

def test_a_documents_lines_are_checked_at_its_line(tmp_path):
    from tests.test_dashboards import MODEL, errors
    head = MODEL.split("dashboards:")[0] + "dashboards:\n  ops:\n    panels:\n"
    ok = ('      - {panel: document, query: {sql: "select \'a\' as t"}, draw: {format: log-tail, lines: 15}}\n')
    assert errors(tmp_path, head + ok) == []
    for bad in ("0", "true", "1001", "ten"):
        got = errors(tmp_path, head + ok.replace("lines: 15", f"lines: {bad}"))
        assert [p.code for p in got] == ["bad-dashboard"] and "draw.lines" in str(got[0]), (bad, got)
