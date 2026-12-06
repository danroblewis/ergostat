"""Pilot B (2026-12-06): the Agents page's roster showed a resident block (its daemon collects) with no cost beside
its own "$0.272" last turn, and its group's total "$0". What a block's runs cost is shown whenever the record has it;
a collector with no runs is blank."""

from types import SimpleNamespace

from ergostat.modelquery import rows


def _cost(monkeypatch, use, collects, agent=None):
    monkeypatch.setattr(rows, "_use", lambda a, n: use)
    monkeypatch.setattr(rows, "_agent", lambda a, n: agent or {})
    monkeypatch.setattr(rows, "_collects", lambda a, n: collects)
    return rows._cost(SimpleNamespace(), SimpleNamespace(name="pr-agent"))


def test_a_resident_s_turns_cost_is_shown_though_its_daemon_collects(monkeypatch):
    assert _cost(monkeypatch, {"cost_usd": 0.272}, {"name": "resident.pr-agent"}) == 0.272


def test_a_collector_with_no_runs_costed_is_blank(monkeypatch):
    assert _cost(monkeypatch, {}, {"name": "collector"}) is None


def test_a_scheduled_program_that_spent_nothing_is_zero(monkeypatch):
    assert _cost(monkeypatch, {}, None, {"every": 5}) == 0.0
