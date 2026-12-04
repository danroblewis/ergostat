"""The dialog (the Design Bible's B3 with a panel, docs/bible/proposals/dialogs.md) as the model checks it: a `beside:
ID` (a table column's, a click's `{beside: ID}`) names a panel a page design has on the row's page, never one on the
page it is opened from; and C18 with `send:` is a chat, oldest first (`order: newest` refused), `height:` its pixels."""

from __future__ import annotations

import yaml

from ergostat.spec import dashboards as D
from tests.test_page_designs import errors, model

RUNS = "all | where kind = block and name = $agent | runs | as table"
CHAT = "all | where kind = block and name = $agent and resident | sessions | sort -started | first 1 | events | as transcript"


def board(panel: dict, page: str = "agent") -> str:
    return yaml.safe_dump({"dashboards": {"mine": {"title": "Mine", "page": page, "panels": [panel]}}}, sort_keys=False)


def said(tmp_path, panel: dict, page: str = "agent") -> list[str]:
    return [e.message for e in errors(model(tmp_path, board(panel, page)))]


def test_the_designs_item_pages_have_did_and_the_agent_page_chat():
    ids = D.design_panel_ids()
    assert {"did", "woke", "output"} <= ids["item"] and {"chat", "its-runs", "now"} <= ids["agent"]


def test_a_runs_tables_did_cell_opens_the_run_pages_did(tmp_path):
    ok = {"name": "Its runs", "query": {"model": RUNS}, "on": {"click": "link"},
          "draw": {"columns": [{"name": "id"}, {"name": "did", "beside": "did"}]}}
    assert said(tmp_path / "a", ok) == []
    bad = {**ok, "draw": {"columns": [{"name": "did", "beside": "what-it-did"}]}}
    (m,) = said(tmp_path / "b", bad)
    assert "no item page has a panel 'what-it-did'" in m and "did" in m


def test_a_click_beside_names_a_panel_and_never_one_of_its_own_page(tmp_path):
    ok = {"name": "Its runs", "query": {"model": RUNS}, "on": {"click": {"beside": "did"}}}
    assert said(tmp_path / "a", ok) == []
    (m,) = said(tmp_path / "b", {**ok, "on": {"click": {"beside": "nothing-such"}}})
    assert "no item page has a panel 'nothing-such'" in m
    # on an item's own page, a dialog of an item page's panel is a missing variable (B2), never a dialog
    own = {"name": "Its runs", "query": {"model": "all | item $item | items | as table"}, "on": {"click": {"beside": "did"}}}
    (m,) = said(tmp_path / "c", own, page="item")
    assert "a missing variable (B2), never a dialog" in m


def test_a_chat_reads_oldest_first_and_its_height_is_pixels(tmp_path):
    chat = {"name": "Its conversation", "query": {"model": CHAT},
            "draw": {"send": {"about": "agent"}, "height": 480}}
    assert said(tmp_path / "a", chat) == []
    (m,) = said(tmp_path / "b", {**chat, "draw": {**chat["draw"], "order": "newest"}})
    assert "with send:, a chat reads oldest first" in m
    (m,) = said(tmp_path / "c", {**chat, "draw": {**chat["draw"], "height": 20}})
    assert "draw.height" in m
    assert said(tmp_path / "d", {**chat, "draw": {"order": "newest"}}) == []   # (no box: a session read newest first)
