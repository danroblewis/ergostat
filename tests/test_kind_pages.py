"""Every item of a kind's page (SPEC §4f, *Every item of a kind*): an item whose key leads with a kind (an Inbox entry's
``change/KEY`` at /ergostat.inbox/change/KEY) has a save level between this item only and every item of its materialization:
every item of that kind. It is kept under the materialization by the kind (a declared materialization's ``dashboards: kinds:
KIND:``, a built-in's under ``pages: P: kinds: KIND:`` in the main file), drawn under an item's own and over the
materialization's show. A built-in materialization's own show (every Inbox entry's page) is saved under ``pages: P: show:``.
modelling's page promoter proposes the kind level for a page kept for one Inbox entry and asked again at its kind."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live, _answer
from tests.test_dashboards import MODEL, project, write

PANEL = {"panel": "document", "size": "full", "draw": {"text": "Every change."}}


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def errors(problems) -> list:
    return [p for p in problems if p.level == "error"]


def test_every_entry_of_a_kind_is_read_under_pages_and_handed_to_the_page(tmp_path):
    text = MODEL + """\
pages:
  ergostat.inbox:
    show:                          # every entry
      panels:
        - {panel: document, draw: {text: "Every entry."}}
    kinds:
      change:                      # every change entry
        panels:
          - {panel: document, draw: {text: "Every change."}}
    items:
      change/abc:                  # this entry alone
        panels:
          - {panel: document, draw: {text: "This one."}}
"""
    spec, problems = read(write(tmp_path, text) / "ergostat.yaml")
    assert errors(problems) == []
    assert spec.kind_pages["ergostat.inbox"]["change"].panels[0].params["draw"]["text"] == "Every change."
    assert spec.item_pages["ergostat.inbox"]["change/abc"].panels[0].params["draw"]["text"] == "This one."
    show = spec.dashboards["ergostat.inbox.show"]
    assert (show.materialization, show.role) == ("ergostat.inbox", "show")
    p = Project(mdl.load(tmp_path))
    got = _answer(Live(p), "routes", {}, p)
    assert got["kinds"]["ergostat.inbox"]["change"]["panels"][0]["draw"]["text"] == "Every change."
    assert any(d["name"] == "ergostat.inbox.show" and d["role"] == "show" for d in got["dashboards"])
    bad = text.replace("      change:                      # every change entry", "      change/x:")
    _, problems = read(write(tmp_path, bad) / "ergostat.yaml")
    assert any("kinds.change/x" in str(x) for x in errors(problems))


def test_save_for_every_inbox_entry_is_written_under_pages_not_refused(tmp_path):
    p = project(tmp_path, MODEL)
    x = display.save(p, {"materialization": "ergostat.inbox", "role": "show", "panels": [PANEL]}, snap())
    assert x["status"] == "accepted" and x["dashboard"] == "ergostat.inbox.show"
    assert "\npages:\n  ergostat.inbox:\n    show:\n      panels:\n" in p.model.path.read_text()
    q = Project(mdl.load(tmp_path))
    assert q.model.spec.dashboards["ergostat.inbox.show"].role == "show"
    display.save(q, {"name": "ergostat.inbox.show", "panels": [{**PANEL, "draw": {"text": "Again."}}]}, snap())
    r = Project(mdl.load(tmp_path))
    assert r.model.spec.dashboards["ergostat.inbox.show"].panels[0].params["draw"]["text"] == "Again."
    display.reset(r, {"materialization": "ergostat.inbox", "role": "show"}, snap())
    assert p.model.path.read_text().rstrip() == MODEL.rstrip()   # pages: taken out with it


def test_save_for_every_entry_of_a_kind_beside_this_entry_and_revert(tmp_path):
    text = "# mine\n" + MODEL
    p = project(tmp_path, text)
    display.save(p, {"level": "item", "materialization": "ergostat.inbox", "item": "change/abc", "panels": [PANEL]}, snap())
    q = Project(mdl.load(tmp_path))
    x = display.save(q, {"level": "kind", "materialization": "ergostat.inbox", "kind": "change", "panels": [PANEL]}, snap())
    assert x["dashboard"] == "ergostat.inbox.kinds.change"
    after = p.model.path.read_text()
    assert "\n  ergostat.inbox:\n    items:\n      change/abc:\n" in after and "\n    kinds:\n      change:\n" in after
    r = Project(mdl.load(tmp_path))
    assert set(r.model.spec.kind_pages["ergostat.inbox"]) == {"change"}
    display.save(r, {"level": "kind", "materialization": "ergostat.inbox", "kind": "request", "panels": [PANEL]}, snap())
    s = Project(mdl.load(tmp_path))
    assert set(s.model.spec.kind_pages["ergostat.inbox"]) == {"change", "request"}
    for k in ("change", "request"):
        display.reset(Project(mdl.load(tmp_path)), {"level": "kind", "materialization": "ergostat.inbox", "kind": k}, snap())
    display.reset(Project(mdl.load(tmp_path)), {"level": "item", "materialization": "ergostat.inbox", "item": "change/abc"}, snap())
    assert p.model.path.read_text().rstrip() == text.rstrip()
    for bad in ({"level": "kind", "materialization": "ergostat.inbox", "kind": "change/abc"},
                {"level": "kind", "materialization": "nothing", "kind": "change"},
                {"level": "kind", "materialization": "ergostat.inbox", "kind": ""}):
        with pytest.raises(pr.ProposalError):
            display.save(Project(mdl.load(tmp_path)), {**bad, "panels": [PANEL]}, snap())


def test_a_declared_materializations_kind_is_kept_under_its_own_dashboards(tmp_path):
    p = project(tmp_path, MODEL)
    display.save(p, {"level": "kind", "materialization": "ticket", "kind": "bug", "panels": [PANEL]}, snap())
    assert "    dashboards:\n      kinds:\n        bug:\n" in p.model.path.read_text()
    q = Project(mdl.load(tmp_path))
    assert "bug" in q.model.spec.kind_pages["ticket"]
    display.reset(q, {"level": "kind", "materialization": "ticket", "kind": "bug"}, snap())
    assert p.model.path.read_text() == MODEL
