"""The project's own pages (``pages:`` in the main ergostat.yaml; SPEC §4f, *The project's own pages*): one dashboard per
page of ergostat's, drawn in every system over the chosen design's page and under any dashboard the model names for one
system or materialization. ``check`` reads each as it reads a dashboard (its page's name, its keys, its panels, its variables
and the address's words it may read); Save at the project's level writes it there, the owner's comments and the rest of
the file kept; Revert takes it out; GET /api/routes hands them to the page."""

from __future__ import annotations

import re
import time

from ergostat import model as mdl
from ergostat.numbers import display
from ergostat.numbers import proposals as pr
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live, _answer
from tests.test_dashboards import MODEL, project, write

PAGES = """\
# the owner's own words, kept
pages:
  overview:                        # every system's Overview
    title: Ours
    panels:
      - {panel: document, size: full, draw: {text: "Ours."}}
  item:
    panels:
      - {panel: document, query: {model: "all | item $item | items | fields | as document"}, size: full}
"""


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


def errors(problems) -> list:
    return [p for p in problems if p.level == "error"]


def test_pages_are_read_and_checked_as_dashboards(tmp_path):
    spec, problems = read(write(tmp_path, MODEL + PAGES) / "ergostat.yaml")
    assert errors(problems) == []
    assert set(spec.pages) == {"overview", "item"}
    assert spec.pages["overview"].title == "Ours" and [x.panel for x in spec.pages["overview"].panels] == ["document"]
    assert "$item" in spec.pages["item"].panels[0].params["query"]["model"]
    assert "pages.overview" not in spec.dashboards            # never a dashboard of its own address


def test_check_names_a_bad_page_its_keys_and_its_words_at_their_lines(tmp_path):
    bad = MODEL + """\
pages:
  front:
    panels: [{panel: document, draw: {text: x}}]
  overview:
    nav: true
    panels: [{panel: document, query: {model: "all | item $item | items | fields | as document"}}]
  goals:
    panels: [{panel: nope}]
"""
    _, problems = read(write(tmp_path, bad) / "ergostat.yaml")
    said = {str(p) for p in errors(problems)}
    line = len(MODEL.splitlines())
    assert any(f"ergostat.yaml:{line + 2}" in s and "pages.front: not one of ergostat's pages" in s for s in said), said
    assert any("pages.overview" in s and "nav" in s for s in said), said           # no nav: drawn at its own page
    assert any("pages.overview" in s and "$item" in s for s in said), said        # an Overview has no item
    assert any("pages.goals" in s and "nope" in s for s in said), said
    assert all(p.code in ("bad-dashboard", "unknown-key", "bad-name") or "pages" in str(p) for p in errors(problems))


def test_a_pages_variables_are_checked_by_its_page(tmp_path):
    ok = MODEL + """\
pages:
  materialization:
    variables: {state: {values: none, default: none}}
    panels: [{panel: table, query: {model: "all | materialization $materialization | items | where state = $state | as table"}}]
"""
    spec, problems = read(write(tmp_path, ok) / "ergostat.yaml")
    assert errors(problems) == [] and "state" in spec.pages["materialization"].variables
    bad = ok.replace("variables: {state:", "variables: {system:")              # a word every page binds itself
    _, problems = read(write(tmp_path, bad) / "ergostat.yaml")
    assert any("system" in str(p) for p in errors(problems))


def test_pages_belong_in_the_main_file(tmp_path):
    d = write(tmp_path, MODEL + "include: [more.yaml]\n", more=PAGES)
    _, problems = read(d / "ergostat.yaml")
    assert [p.code for p in errors(problems)] == ["pages-in-include"]


def test_save_at_the_projects_level_writes_pages_keeping_the_file_and_revert_takes_it_out(tmp_path):
    text = "# my model, as I wrote it\n" + MODEL.replace("systems:\n", "systems:   # the desks\n")
    p = project(tmp_path, text)
    draft = {"level": "project", "page": "overview", "title": "Overview", "system": "desk",
             "panels": [{"panel": "document", "size": "full", "id": "p1", "draw": {"text": "Everywhere."}}]}
    x = display.save(p, draft, snap())
    assert x["status"] == "accepted" and x["dashboard"] == "pages.overview"
    after = p.model.path.read_text()
    assert after.startswith(text)                             # the owner's file kept as written, comments and all
    assert after[len(text):] == ('\npages:\n  overview:\n    title: "Overview"\n    panels:\n'
                                 '      - {"draw": {"text": "Everywhere."}, "panel": "document", "size": "full"}\n')
    p2 = Project(mdl.load(tmp_path))
    assert set(p2.model.spec.pages) == {"overview"} and "overview" not in p2.model.spec.dashboards
    assert "desk.overview" not in p2.model.spec.dashboards   # the system it was saved from: not one of its own
    # saved again, in its place; another page beside it
    display.save(p2, {**draft, "panels": [{"panel": "document", "size": "s", "draw": {"text": "Again."}}]}, snap())
    p3 = Project(mdl.load(tmp_path))
    display.save(p3, {"level": "project", "page": "item", "panels": [{"panel": "document", "query": {"model": "all | item $item | items | fields | as document"}}]}, snap())
    p4 = Project(mdl.load(tmp_path))
    assert set(p4.model.spec.pages) == {"overview", "item"}
    assert p4.model.spec.pages["overview"].panels[0].params["draw"]["text"] == "Again."
    assert p4.model.path.read_text().count("pages:") == 1
    display.reset(p4, {"level": "project", "page": "overview"}, snap())
    p5 = Project(mdl.load(tmp_path))
    assert set(p5.model.spec.pages) == {"item"}
    display.reset(p5, {"level": "project", "page": "item"}, snap())
    assert p5.model.path.read_text().rstrip() == text.rstrip()   # the last taken out: pages: with it, as it was


def test_save_at_the_projects_level_refuses_what_check_refuses(tmp_path):
    p = project(tmp_path)
    before = p.model.path.read_text()
    for draft in ({"level": "project", "page": "front", "panels": [{"panel": "document", "draw": {"text": "x"}}]},
                  {"level": "system", "page": "overview", "panels": [{"panel": "document", "draw": {"text": "x"}}]},
                  {"level": "project", "page": "overview", "panels": [{"panel": "document", "query": {"model": "all | item $item | items | fields | as document"}}]}):
        try:
            display.save(p, draft, snap())
        except pr.ProposalError:
            pass
        else:
            raise AssertionError(f"saved {draft}")
    assert p.model.path.read_text() == before
    try:
        display.reset(p, {"level": "project", "page": "overview"}, snap())
    except pr.ProposalError as e:
        assert "no page pages.overview" in str(e)


def test_the_routes_hand_the_page_the_projects_pages(tmp_path):
    p = Project(mdl.load(write(tmp_path, MODEL + PAGES)))
    got = _answer(Live(p), "routes", {}, p)["pages"]
    assert set(got) == {"overview", "item"}
    assert got["overview"]["title"] == "Ours" and got["overview"]["panels"][0]["draw"]["text"] == "Ours."
    (tmp_path / "none").mkdir()
    q = Project(mdl.load(write(tmp_path / "none", MODEL)))
    assert _answer(Live(q), "routes", {}, q)["pages"] == {}


def test_the_schema_knows_the_pages_and_the_designs_check_knows():
    import json
    from pathlib import Path

    from ergostat.spec.dashboards import DESIGNS, PAGE_KINDS
    s = json.loads((Path(__file__).resolve().parent.parent / "schema" / "ergostat.schema.json").read_text())["properties"]
    assert s["pages"]["propertyNames"]["anyOf"][0]["enum"] == list(PAGE_KINDS)
    assert s["page-design"]["enum"] == list(DESIGNS)
    said = (Path(__file__).resolve().parent.parent / "ergostat/web/ui/src/lib/pages.ts").read_text()
    parts = re.findall(r'"([a-z]+)"', said.split("export const PART_KINDS =")[1].split(";")[0])   # (part-KIND: a part's detail)
    assert set(PAGE_KINDS) == set(re.findall(r'"([a-z]+)"', said.split("export type PageName =")[1].split(";")[0])) | {
        f"part-{k}" for k in parts}


def test_every_designs_pages_pass_check_as_the_projects_own(tmp_path):
    """What Copy as a design gives back is what a design holds: each design's pages, written as the project's pages:,
    pass check by the same page's words (so a design and the project's pages are the same kind of thing)."""
    import json

    import yaml

    from tests.test_page_designs import UI, model

    def entry(d: dict) -> dict:
        return {k: [entry(x) for x in v] if k == "panels" else v for k, v in d.items() if k != "id"}
    for design in ("current",):
        s = json.loads((UI / f"{design}.json").read_text())
        pages = {k: {**{x: v[x] for x in ("title", "variables") if v.get(x)}, "panels": [entry(x) for x in v["panels"]]}
                 for k, v in s["pages"].items()}
        f = model(tmp_path / design, yaml.safe_dump({"pages": pages}, sort_keys=False, allow_unicode=True))
        spec, problems = read(f)
        assert [str(e) for e in errors(problems)] == [], design
        assert set(spec.pages) == set(s["pages"])
