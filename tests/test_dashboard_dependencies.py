"""A panel that sets a variable and the panels that read it (story 20's prototype; the design panel's round 3): one
writer per name, a panel reads only what is chosen above it, and no panel reads what it sets itself."""

from __future__ import annotations

from tests.test_dashboard_behaviours import board

VARS = "    variables: {a: {values: none}, b: {values: none}}\n"


def test_a_chain_of_names_written_above_their_readers_checks(tmp_path):
    assert board(tmp_path, VARS + """\
    panels:
      - {panel: table, query: {sql: "select 1 as id"}, on: {click: {set: a, from: id}}}
      - {panel: table, query: {sql: "select :a as id"}, on: {click: {set: b, from: id}}}
      - {panel: table, query: {sql: "select :a as x, :b as y"}}
""") == []


def test_two_writers_a_reader_above_its_writer_and_a_panel_reading_its_own_name_fail(tmp_path):
    two = board(tmp_path, VARS + """\
    panels:
      - {panel: table, query: {sql: "select 1 as id"}, on: {click: {set: a, from: id}}}
      - {panel: table, query: {sql: "select 2 as id"}, on: {click: {set: a, from: id}}}
""")
    assert any("set by two panels" in m for m in two)
    above = board(tmp_path, VARS + """\
    panels:
      - {panel: table, query: {sql: "select :a as x"}}
      - {panel: table, query: {sql: "select 1 as id"}, on: {click: {set: a, from: id}}}
""")
    assert any("below it" in m for m in above)
    own = board(tmp_path, VARS + """\
    panels:
      - {panel: table, query: {sql: "select :a as id"}, on: {click: {set: a, from: id}}}
""")
    assert any("sets itself" in m for m in own)
