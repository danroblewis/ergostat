"""The record's events on a dashboard (SPEC §4f): since round 7 a log (C7) of the event query, the events kind deleted.
The Events page's log asks no query of its own (`events: ""`: the record's newest events), keeps its filter in the
page's address (`address: true`, its remotes' links among it) and says how its query was read (`read: true`); a
dashboard that still names the events kind is an error at its line that says the panel to write, and an item's AI
sessions are a transcript of the model query's `item I | sessions`."""

import pytest

from ergostat.cli import main
from tests.test_dashboards import MODEL, errors, write

LOG = ('{panel: log, query: {events: "", system: $system}, draw: {fold: true, filter: [query, unexplained, scope, '
       'remotes, runs], address: true, read: true}}')
RECORD = MODEL.replace("dashboards:\n", f"""dashboards:
  record:
    title: The record
    panels:
      - {LOG}
      - {{panel: log, query: {{events: "type == 'ticket.opened'", item: ticket/1}}, draw: {{read: true}}}}
""")


def test_the_events_pages_log_checks_and_keeps_its_options_as_written(tmp_path):
    from ergostat.spec import read
    spec, problems = read(write(tmp_path, RECORD) / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    d = spec.dashboards["record"]
    assert [p.panel for p in d.panels] == ["log", "log"]
    assert d.panels[0].params["query"] == {"events": "", "system": "$system"}
    assert d.panels[0].params["draw"] == {"fold": True, "filter": ["query", "unexplained", "scope", "remotes", "runs"],
                                          "address": True, "read": True}
    assert main(["-C", str(tmp_path), "check"]) == 0


@pytest.mark.parametrize("new, said", [
    ("{panel: log, query: {events: 3}}", "the event query"),
    ("{panel: log, query: {events: \"data.(\"}}", "query.events"),
    ("{panel: log, query: {events: \"\"}, draw: {filter: [query, everything]}}", "draw.filter: a list of"),
])
def test_a_wrong_log_is_an_error_at_its_line(tmp_path, new, said):
    text = RECORD.replace(LOG, new)
    got = errors(tmp_path, text)
    line = next(i for i, x in enumerate(text.splitlines(), 1) if new in x)
    assert [(p.code, p.where.line if p.where else None) for p in got] == [("bad-dashboard", line)], got
    assert said in str(got[0]), got


@pytest.mark.parametrize("old, says", [
    ("{panel: events, system: $system, filter: true}", "{panel: log, query: {events: \"\", system: $system}"),
    ("{panel: events, sessions: $item, quiet: true}", "all | item $item | sessions | events | as log"),
])
def test_a_dashboard_naming_the_deleted_events_kind_says_the_panel_to_write(tmp_path, old, says):
    text = RECORD.replace(LOG, old)
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"], got
    assert says in str(got[0]), got
