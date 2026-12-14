"""Dashboards edited in place (SPEC §4f, *Editing in place*; §5a, a materialization's ``dashboards:``): a materialization's own
list and show dashboards, checked like ``dashboards:`` entries, display only, served bound to the materialization; Save
writes each edit where it belongs (a materialization's in the file the materialization is defined in) and accepts it at once;
Reset takes it out again."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.spec import dashboards as sd
from ergostat.spec import read
from ergostat.spec.ir import MODEL_CHANGE
from ergostat.store import Project
from ergostat.web import dashboard_api
from tests.test_dashboards import MODEL, project, write

OWN = MODEL.replace("""    otherwise: rest
""", """    otherwise: rest
    dashboards:
      list:
        title: Tickets, my way
        panels:
          - {panel: table, query: {model: "all | materialization $materialization | counted | as table"}, size: full}
          - {panel: table, query: {model: "all | materialization $materialization | counted | as table"}, size: full}
      show:
        panels:
          - {panel: document, query: {model: "all | item $item | items | fields | as document"}, size: full}
          - {panel: table, query: {model: "all | materialization $materialization | counted | as table"}}
""")
SUB = """\
defaults:
  system: desk
materializations:
  bug:
    query: key.startswith('bug/')
    fields:
      state:
        values: [open, fixed]
    events:
      bug-fixed:
        when: type == 'bug.fixed'
        '...': data
        state: set('fixed')
      other:
        when: true
        '...': data
"""


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def errors(problems) -> list[str]:
    return [str(p) for p in problems if p.level == "error"]


LIST = {"materialization": "ticket", "role": "list", "panels": [
    {"panel": "table", "query": {"model": "all | materialization $materialization | counted | as table"}, "size": "full",
     "fit": True, "id": "now"},
    {"panel": "document", "size": "s", "id": "p2", "draw": {"text": "Mine."}}]}


def test_save_writes_a_materialization_s_list_under_it_and_accepts_it_at_once(tmp_path):
    p = project(tmp_path)
    x = display.save(p, LIST, snap(), by="owner")
    assert x["status"] == "accepted" and x["dashboard"] == "ticket.list"
    text = p.model.path.read_text()
    block = text.split("  ticket:\n")[1].split("stocks:")[0]
    assert "    dashboards:\n      list:\n        panels:\n" in block and '"text": "Mine."' in block
    p2 = Project(mdl.load(tmp_path))
    d = p2.model.spec.dashboards["ticket.list"]
    assert [x.panel for x in d.panels] == ["table", "document"] and d.panels[0].size == "full"
    accepted = p2.events.query(n=None, type=f"{MODEL_CHANGE}.accepted")
    assert [e["source"] for e in accepted] == ["owner"]
    again = display.save(p2, {**LIST, "panels": LIST["panels"][:1]}, snap())       # saved again: in its place
    p3 = Project(mdl.load(tmp_path))
    assert again["status"] == "accepted" and p3.model.path.read_text().count("list:") == 1
    assert len(p3.model.spec.dashboards["ticket.list"].panels) == 1
    show = display.save(p3, {"materialization": "ticket", "role": "show",
                              "panels": [{"panel": "document", "query": {"model": "all | item $item | items | fields | as document"}}]}, snap())
    p4 = Project(mdl.load(tmp_path))
    assert show["dashboard"] == "ticket.show" and set(p4.model.spec.dashboards) >= {"ticket.list", "ticket.show"}
    display.reset(p4, {"materialization": "ticket", "role": "list"}, snap())
    p5 = Project(mdl.load(tmp_path))
    assert "ticket.list" not in p5.model.spec.dashboards and "ticket.show" in p5.model.spec.dashboards
    display.reset(p5, {"name": "ticket.show"}, snap())
    p6 = Project(mdl.load(tmp_path))
    assert "ticket.show" not in p6.model.spec.dashboards
    assert p6.model.path.read_text() == MODEL                                      # back as it was, to the line


def test_save_writes_a_materialization_defined_in_a_subsystem_s_file_into_that_file(tmp_path):
    write(tmp_path, MODEL.replace("dashboards:", "include: [desk.yaml]\ndashboards:"), desk=SUB)
    p = Project(mdl.load(tmp_path))
    main_before = p.model.path.read_text()
    display.save(p, {"materialization": "bug", "role": "show", "panels": [{"panel": "document", "query": {"model": "all | item $item | items | fields | as document"}}]},
                 snap())
    assert p.model.path.read_text() == main_before
    sub = (tmp_path / "desk.yaml").read_text()
    assert "  bug:\n" in sub and "    dashboards:\n      show:\n        panels:\n" in sub
    p2 = Project(mdl.load(tmp_path))
    assert p2.model.spec.dashboards["bug.show"].materialization == "bug"
    display.reset(p2, {"materialization": "bug", "role": "show"}, snap())
    assert (tmp_path / "desk.yaml").read_text() == SUB


def test_save_puts_a_page_s_dashboard_in_the_main_file_by_its_name_and_a_new_one_in_the_nav(tmp_path):
    p = project(tmp_path)
    goals = {"name": "goals", "title": "Goals", "panels": [{"panel": "table", "query": {"model": "all | where kind = goal | as table"}, "size": "full"}]}
    display.save(p, goals, snap())
    p2 = Project(mdl.load(tmp_path))
    assert p2.model.spec.dashboards["goals"].title == "Goals"
    new = {"name": "desk-board", "title": "Desk board", "nav": True, "new": True,
           "panels": [{"panel": "document", "draw": {"text": "hi"}}]}
    display.save(p2, new, snap())
    p3 = Project(mdl.load(tmp_path))
    assert p3.model.spec.dashboards["desk-board"].nav == ""                       # nav: true, its title in the nav
    with pytest.raises(pr.ProposalError, match="in the model already"):
        display.save(p3, new, snap())
    agent = {"name": "agent", "page": "agent", "panels": [{"panel": "document", "query": {"model": "all | where kind = block and name = $agent | show what | as document"}}]}
    display.save(p3, agent, snap())
    p4 = Project(mdl.load(tmp_path))
    assert p4.model.spec.dashboards["agent"].page == "agent"
    display.reset(p4, {"name": "goals"}, snap())
    p5 = Project(mdl.load(tmp_path))
    assert "goals" not in p5.model.spec.dashboards and "ops" in p5.model.spec.dashboards
    with pytest.raises(pr.ProposalError, match="no dashboard goals is saved"):
        display.reset(p5, {"name": "goals"}, snap())


def test_save_writes_the_order_and_sizes_arranged_on_the_page(tmp_path):
    """Arranged where it is drawn (panels dragged, edges dragged, the keyboard): the draft's order and each panel's
    size and tall are written as the panel editor's Size is, one panel a line in the order drawn; a built-in page's
    dashboard is copied into the owner's YAML so (D5)."""
    p = project(tmp_path)
    agents = {"name": "agents", "title": "Agents", "panels": [
        {"panel": "document", "size": "l", "tall": True, "id": "p2", "draw": {"text": "Second, now first."}},
        {"panel": "log", "query": {"events": ""}, "size": "full", "fit": True, "id": "p1"},
        {"panel": "document", "size": "s", "id": "p3", "draw": {"text": "Small."}}]}
    display.save(p, agents, snap())
    after = p.model.path.read_text().split("  agents:\n")[1].splitlines()
    block = "\n".join(after[:next((i for i, x in enumerate(after) if not x.startswith("    ")), len(after))])
    lines = [x for x in block.splitlines() if x.startswith("      - ")]
    assert len(lines) == 3
    assert '"Second, now first."' in lines[0] and '"size": "l-tall"' in lines[0] and '"tall"' not in lines[0]
    assert '"log"' in lines[1] and '"size": "full"' in lines[1] and '"fit": true' in lines[1]
    assert '"size": "s"' in lines[2] and '"id"' not in block
    d = Project(mdl.load(tmp_path)).model.spec.dashboards["agents"]
    assert [x.panel for x in d.panels] == ["document", "log", "document"]
    assert [x.size for x in d.panels] == ["l-tall", "full", "s"]


def test_save_keeps_a_system_file_s_dashboard_under_its_own_name(tmp_path):
    write(tmp_path, MODEL.replace("dashboards:", "include: [desk.yaml]\ndashboards:"), desk="""\
        defaults:
          system: desk
        dashboards:
          board:
            title: Board
            window: 1d
            panels:
              - {panel: time-chart, query: {model: "all | keep stock.queue | as series"}}
        """)
    p = Project(mdl.load(tmp_path))
    d = p.model.spec.dashboards["desk.board"]
    display.save(p, {"name": "desk.board", "title": "Board", "since": d.window,
                     "panels": [{"panel": "document", "draw": {"text": "now a note"}}]}, snap())
    sub = (tmp_path / "desk.yaml").read_text()
    assert "  board:\n" in sub and "desk.board" not in sub and "window: \"1d\"" in sub
    assert Project(mdl.load(tmp_path)).model.spec.dashboards["desk.board"].panels[0].panel == "document"


def test_save_refuses_what_check_would_refuse_and_writes_nothing(tmp_path):
    p = project(tmp_path)
    before = p.model.path.read_text()
    with pytest.raises(pr.ProposalError, match="does not pass check"):
        display.save(p, {**LIST, "panels": [{"panel": "document", "query": {"model": "all | item $item | items | fields | as document"}}]}, snap())   # a list has no $item
    with pytest.raises(pr.ProposalError, match="materialization"):
        display.save(p, {**LIST, "materialization": "epic"}, snap())
    assert p.model.path.read_text() == before and not pr.pending(p)


def test_the_page_saves_over_http_as_whoever_it_admits(tmp_path):
    import json
    import urllib.request

    from ergostat import web
    p = project(tmp_path)
    server, url = web.serve(p, 0)
    try:
        page = urllib.request.urlopen(url + "/goals").read().decode()
        token = page.split('name="ergostat-token" content="')[1].split('"')[0]
        req = urllib.request.Request(url + "/api/dashboards/save", data=json.dumps(LIST).encode(), method="POST",
                                     headers={"X-Ergostat-Token": token, "Content-Type": "application/json"})
        got = json.loads(urllib.request.urlopen(req).read())
        assert got["status"] == "accepted" and got["by"] == "owner"
        listed = json.loads(urllib.request.urlopen(url + "/api/routes").read())
        assert "ticket.list" in [d["name"] for d in listed["dashboards"]]
        kinds = json.loads(urllib.request.urlopen(url + "/api/panel-kinds").read())
        assert kinds["log"]["about"] == sd.ABOUT["log"] and "events" not in kinds   # (events: a log since round 7)
        assert "item-fields" not in kinds                           # (deleted: a document of the model query)
    finally:
        server.shutdown()
        server.server_close()
