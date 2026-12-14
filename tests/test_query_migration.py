"""The migration of saved model queries to the model algebra's words (modelquery/migrate.py; docs/QUERYING.md, the
language changelog): ``check`` names a deprecated spelling in a note with its rewrite (never an error), a query that
no longer parses is an error at its line, and ``ergostat check --migrate-queries`` shows the rewrites (a dry run) and
on ``--write`` writes them, only once the installed engine speaks the new words."""

from __future__ import annotations

import json

import pytest

from ergostat.cli import main
from ergostat.modelquery import migrate as mg
from ergostat.spec import read

from .test_dashboards import MODEL

OLD = "all | where kind = materialization and name = ticket | items | as table"
NEW = "all | materialization ticket | items | as table"           # (today's parser reads it, so the note can be shown)
PANEL = "{panel: time-chart, query: {model: \"all | keep stock.queue, flow.closed | as series\"}, size: m}"


def _model(tmp_path, panel: str) -> str:
    text = MODEL.replace(PANEL, panel)
    assert text != MODEL
    (tmp_path / "ergostat.yaml").write_text(text)
    return text


def _line(text: str, part: str) -> int:
    return next(i for i, x in enumerate(text.splitlines(), 1) if part in x)


@pytest.fixture
def engine(monkeypatch):
    """The installed engine speaking the new words (its parser's ``ALGEBRA``), as it will once it lands."""
    monkeypatch.setattr(mg, "new_engine", lambda: True)


def test_a_query_that_no_longer_parses_is_an_error_at_its_line(tmp_path):
    text = _model(tmp_path, '{panel: table, query: {model: "all | where kind = | as table"}}')
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    got = [p for p in problems if p.level == "error"]
    assert [(p.code, p.where.line) for p in got] == [("bad-dashboard", _line(text, "where kind = |"))], got
    assert "query.model:" in got[0].message and "at character" in got[0].message


def test_a_deprecated_spelling_is_a_note_with_its_rewrite_not_an_error(tmp_path, engine):
    text = _model(tmp_path, f'{{panel: table, query: {{model: "{OLD}"}}}}')
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [p for p in problems if p.level == "error"], problems
    got = [p for p in problems if p.code == "deprecated-query"]
    assert [(p.level, p.where.line) for p in got] == [("note", _line(text, OLD))]
    assert NEW in got[0].message and "answer the same" in got[0].message


def test_no_note_until_the_engine_speaks_the_new_words(tmp_path, monkeypatch):
    """An older parser reads ``materialization ticket | items``, but a rewrite is never suggested before the new engine:
    ``goal $goal | show e`` parsed there too, and read the whole loop."""
    assert mg.new_engine()                       # (the installed one does: parse.ALGEBRA)
    monkeypatch.setattr(mg, "new_engine", lambda: False)
    _model(tmp_path, f'{{panel: table, query: {{model: "{OLD}"}}}}')
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [p for p in problems if p.code == "deprecated-query"]


def test_the_command_is_a_dry_run_by_default(tmp_path, capsys, engine):
    text = _model(tmp_path, f'{{panel: table, query: {{model: "{OLD}"}}}}')
    assert main(["-C", str(tmp_path), "check", "--migrate-queries"]) == 0
    out = capsys.readouterr().out
    assert f"ergostat.yaml:{_line(text, OLD)}" in out and f"- {OLD}" in out and f"+ {NEW}" in out
    assert "a dry run" in out
    assert (tmp_path / "ergostat.yaml").read_text() == text


def test_write_rewrites_the_model_s_dashboards_and_it_still_checks(tmp_path, capsys, engine):
    text = _model(tmp_path, f'{{panel: table, query: {{model: "{OLD}"}}}}')
    assert main(["-C", str(tmp_path), "check", "--migrate-queries", "--write", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)["queries"]
    assert [(x["old"], x["new"], x["written"]) for x in got] == [(OLD, NEW, True)]
    assert (tmp_path / "ergostat.yaml").read_text() == text.replace(OLD, NEW)
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [p for p in problems if p.level == "error" or p.code == "deprecated-query"], problems


def test_write_writes_nothing_before_the_engine_speaks_the_new_words(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(mg, "new_engine", lambda: False)        # (an older parser's: no ALGEBRA)
    text = _model(tmp_path, f'{{panel: table, query: {{model: "{OLD}"}}}}')
    assert main(["-C", str(tmp_path), "check", "--migrate-queries", "--write"]) == 0
    out = capsys.readouterr().out
    assert "does not speak the new words yet" in out
    assert (tmp_path / "ergostat.yaml").read_text() == text


def test_a_plain_yaml_value_is_written_and_read_back(tmp_path, engine, monkeypatch):
    monkeypatch.setattr(mg, "readable", lambda text: True)     # (the new parser's: today's does not read stocks)
    old = "all | where kind in (stock, flow) | as table"
    (tmp_path / "d.yaml").write_text(f"dashboards:\n  x:\n    panels:\n      - panel: table\n        query:\n"
                                     f"          model: {old}\n")
    got = mg.plan([tmp_path / "d.yaml"], write=True)
    assert [(x.rewrite.new, x.written) for x in got] == [("all | stocks, flows | as table", True)]
    import yaml
    assert yaml.safe_load((tmp_path / "d.yaml").read_text())["dashboards"]["x"]["panels"][0]["query"]["model"] == \
        "all | stocks, flows | as table"


def test_what_is_left_is_listed_with_why(tmp_path, capsys):
    left = "all | where kind = goal and name = short-queue | as table"
    _model(tmp_path, f'{{panel: table, query: {{model: "{left}"}}}}')
    assert main(["-C", str(tmp_path), "check", "--migrate-queries"]) == 0
    out = capsys.readouterr().out
    assert f"= {left}" in out and "whole submodel" in out


def test_the_shipped_designs_dry_run(capsys):
    """ergostat's own designs and presets: shown, none written. They are switched to the new words (written from
    $slice, 2026-12-04); what is left is on the pages another story owns (the agent's, a run's and an episode's)."""
    assert main(["check", "--migrate-queries", "--shipped", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    changed = [x for x in got["queries"] if x["rules"]]
    assert not any(x["written"] for x in got["queries"])
    assert all(x["line"] for x in changed), [x for x in changed if not x["line"]][:3]
