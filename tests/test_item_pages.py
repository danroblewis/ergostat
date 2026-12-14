"""One item's own page (SPEC §4f, *One item's own page*): on an item's page, Save offers this item only, every item of
its materialization, and every item of every materialization. The first is kept under the item's materialization, by the item's key
(a declared materialization's ``dashboards: items: KEY:``, a built-in's, as ergostat.goal's or ergostat.agent's, under
``pages: P: items: KEY:`` in the main file); ``check`` reads it as the materialization's show: (an item no longer there is a
warning, never an error); Save writes it, the owner's comments kept, and Revert takes it out with the holders it
leaves empty; GET /api/routes hands it to the page."""

from __future__ import annotations

import time

from ergostat import model as mdl
from ergostat.cli.spec_cmds import item_pages_gone
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live, _answer
from tests.test_dashboards import MODEL, project, write

OWN = MODEL.replace("""      other:
        when: true
        '...': data
""", """      other:
        when: true
        '...': data
    dashboards:                    # the owner's: ticket 3 alone
      items:
        "3":
          title: Three
          panels:
            - {panel: document, size: full, draw: {text: "Only three."}}
""") + """\
pages:
  ergostat.goal:
    items:
      short-queue:                 # this goal alone
        panels:
          - {panel: table, query: {model: "all | goal $goal | funnel | as table"}, size: full}
"""


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def errors(problems) -> list:
    return [p for p in problems if p.level == "error"]


def test_an_items_own_page_is_read_under_its_materialization_by_its_key(tmp_path):
    spec, problems = read(write(tmp_path, OWN) / "ergostat.yaml")
    assert errors(problems) == []
    assert set(spec.item_pages) == {"ticket", "ergostat.goal"}
    three = spec.item_pages["ticket"]["3"]
    assert three.title == "Three" and three.panels[0].params["draw"]["text"] == "Only three." and three.role == "item"
    assert spec.item_pages["ergostat.goal"]["short-queue"].panels[0].params["query"]["model"] == "all | goal $goal | funnel | as table"
    assert "ergostat.goal" not in spec.pages and not any(".items." in n for n in spec.dashboards)
    assert not [p for p in problems if p.code == "item-page-gone"]


def test_check_reads_it_as_show_and_an_item_gone_is_a_warning(tmp_path):
    bad = OWN.replace("{panel: document, size: full, draw: {text: \"Only three.\"}}", "{panel: document, nav: true, draw: {text: x}}") \
        .replace("goal $goal", "goal $agent")
    _, problems = read(write(tmp_path, bad) / "ergostat.yaml")
    said = [str(p) for p in errors(problems)]
    assert any("dashboards.items.3" in s and "nav" in s for s in said), said
    assert any("pages.ergostat.goal.items.short-queue" in s and "$agent" in s for s in said), said
    gone = OWN.replace("      short-queue:                 # this goal alone", "      long-gone:")
    _, problems = read(write(tmp_path, gone) / "ergostat.yaml")
    assert errors(problems) == []
    found = [p for p in problems if p.code == "item-page-gone"]
    assert len(found) == 1 and found[0].level == "finding" and "long-gone" in str(found[0])
    nope = OWN.replace("  ergostat.goal:\n", "  ergostat.nothing:\n")       # not a materialization: not a page's name
    _, problems = read(write(tmp_path, nope) / "ergostat.yaml")
    assert any("pages.ergostat.nothing" in str(p) for p in errors(problems))


def test_check_says_an_item_the_record_no_longer_holds(tmp_path):
    p = project(tmp_path, OWN)                                 # tickets 0 to 5 are in the record
    assert item_pages_gone(p.model.path, p.model.spec) == []
    (tmp_path / "ergostat.yaml").write_text(OWN.replace('"3":', '"99":'))
    q = Project(mdl.load(tmp_path))
    got = item_pages_gone(q.model.path, q.model.spec)
    assert [x.code for x in got] == ["item-page-gone"] and "99" in str(got[0]) and got[0].level == "finding"


def test_save_for_one_item_writes_under_its_materialization_keeping_the_file_and_revert_takes_it_out(tmp_path):
    text = "# my model, as I wrote it\n" + MODEL.replace("  ticket:\n", "  ticket:     # the desk's tickets\n")
    p = project(tmp_path, text)
    draft = {"level": "item", "materialization": "ticket", "item": "1", "title": "One",
             "panels": [{"panel": "document", "size": "full", "id": "p1", "draw": {"text": "Just one."}}]}
    x = display.save(p, draft, snap())
    assert x["status"] == "accepted" and x["dashboard"] == "ticket.items.1"
    after = p.model.path.read_text()
    assert "# my model, as I wrote it" in after and "  ticket:     # the desk's tickets\n" in after
    assert ('    dashboards:\n      items:\n        "1":\n          title: "One"\n          panels:\n'
            '            - {"draw": {"text": "Just one."}, "panel": "document", "size": "full"}\n') in after
    p2 = Project(mdl.load(tmp_path))
    assert set(p2.model.spec.item_pages["ticket"]) == {"1"}
    # another item beside it, then the first saved again in its place
    display.save(p2, {**draft, "item": "ticket-two", "panels": [{"panel": "document", "draw": {"text": "Two."}}]}, snap())
    p3 = Project(mdl.load(tmp_path))
    display.save(p3, {**draft, "panels": [{"panel": "document", "draw": {"text": "Again."}}]}, snap())
    p4 = Project(mdl.load(tmp_path))
    assert set(p4.model.spec.item_pages["ticket"]) == {"1", "ticket-two"}
    assert p4.model.spec.item_pages["ticket"]["1"].panels[0].params["draw"]["text"] == "Again."
    assert "\n        ticket-two:\n" in p4.model.path.read_text()        # a key YAML reads as written: unquoted
    display.reset(p4, {"level": "item", "materialization": "ticket", "item": "1"}, snap())
    p5 = Project(mdl.load(tmp_path))
    assert set(p5.model.spec.item_pages["ticket"]) == {"ticket-two"}
    display.reset(p5, {"level": "item", "materialization": "ticket", "item": "ticket-two"}, snap())
    assert p5.model.path.read_text() == text                  # the last taken out: items: and dashboards: with it
    try:
        display.reset(Project(mdl.load(tmp_path)), {"level": "item", "materialization": "ticket", "item": "1"}, snap())
    except pr.ProposalError as e:
        assert "no own page" in str(e)
    else:
        raise AssertionError("reset what is not there")


def test_save_for_one_item_beside_the_materializations_show(tmp_path):
    text = MODEL.replace("""      other:
        when: true
        '...': data
""", """      other:
        when: true
        '...': data
    dashboards:
      show:                        # every ticket
        panels:
          - {panel: document, query: {model: "all | item $item | items | fields | as document"}}
""")
    p = project(tmp_path, text)
    display.save(p, {"level": "item", "materialization": "ticket", "item": "2", "panels": [{"panel": "document", "draw": {"text": "2"}}]}, snap())
    after = p.model.path.read_text()
    assert "      show:                        # every ticket\n" in after and "\n      items:\n        \"2\":\n" in after
    q = Project(mdl.load(tmp_path))
    assert "ticket.show" in q.model.spec.dashboards and "2" in q.model.spec.item_pages["ticket"]
    display.reset(q, {"level": "item", "materialization": "ticket", "item": "2"}, snap())
    assert p.model.path.read_text() == text                   # dashboards: kept: show: is still in it


def test_save_for_one_goal_writes_pages_in_the_main_file_and_revert_takes_it_out(tmp_path):
    text = "# mine\n" + MODEL + "pages:\n  overview:   # every overview\n    panels:\n      - {panel: document, draw: {text: x}}\n"
    p = project(tmp_path, text)
    display.save(p, {"level": "item", "materialization": "ergostat.goal", "item": "short-queue",
                     "panels": [{"panel": "table", "query": {"model": "all | goal $goal | funnel | as table"}}]}, snap())
    after = p.model.path.read_text()
    assert after.startswith(text.rstrip("\n")) and "\n  ergostat.goal:\n    items:\n      short-queue:\n" in after
    q = Project(mdl.load(tmp_path))
    assert "short-queue" in q.model.spec.item_pages["ergostat.goal"] and set(q.model.spec.pages) == {"overview"}
    display.reset(q, {"level": "item", "materialization": "ergostat.goal", "item": "short-queue"}, snap())
    assert p.model.path.read_text() == text                   # pages: kept: overview is still in it
    (tmp_path / "ergostat.yaml").write_text(MODEL)
    r = Project(mdl.load(tmp_path))                           # no pages: at all: made, then taken out whole
    display.save(r, {"level": "item", "materialization": "ergostat.goal", "item": "short-queue",
                     "panels": [{"panel": "document", "draw": {"text": "x"}}]}, snap())
    display.reset(Project(mdl.load(tmp_path)), {"level": "item", "materialization": "ergostat.goal", "item": "short-queue"},
                  snap())
    assert r.model.path.read_text().rstrip() == MODEL.rstrip()


def test_save_for_one_item_refuses_what_is_not_an_item(tmp_path):
    p = project(tmp_path)
    before = p.model.path.read_text()
    for draft in ({"level": "item", "materialization": "nothing", "item": "1"},
                  {"level": "item", "materialization": "ticket", "item": ""},
                  {"level": "item", "materialization": "ticket", "item": "1", "panels": [{"panel": "table", "query": {"model": "all | materialization $agent | counted | as table"}}]}):
        try:
            display.save(p, {"panels": [{"panel": "document", "draw": {"text": "x"}}], **draft}, snap())
        except pr.ProposalError:
            pass
        else:
            raise AssertionError(f"saved {draft}")
    assert p.model.path.read_text() == before


def test_the_routes_hand_the_page_each_items_own(tmp_path):
    p = Project(mdl.load(write(tmp_path, OWN)))
    got = _answer(Live(p), "routes", {}, p)["items"]
    assert set(got) == {"ticket", "ergostat.goal"} and got["ticket"]["3"]["title"] == "Three"
    assert got["ergostat.goal"]["short-queue"]["panels"][0]["query"]["model"] == "all | goal $goal | funnel | as table"
