"""The page designs (web/ui/src/lib/designs): the project's `page-design:` checked by the model, the sets the Python and
the page know the same, the project's default handed to the page (GET /api/routes), and design v2's default dashboards
(v2.json) checked as the model checks an owner's dashboards: every panel a kind it has, every option one its component
takes, every query one that reads."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat.spec import read
from ergostat.spec.dashboards import DESIGNS
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
UI = ROOT.parent / "ergostat" / "web" / "ui" / "src" / "lib" / "designs"
FIXTURE = ROOT / "fixtures" / "model-query"
# a page of one thing: the dashboard drawn in its place (spec/dashboards.py PAGES)
IN_PLACE = {"goal": "goal", "projection": "projection", "agent": "agent", "item": "item"}


def model(tmp_path: Path, extra: str = "") -> Path:
    d = tmp_path / "chirp"
    shutil.copytree(FIXTURE, d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + extra)
    return f


def errors(f: Path) -> list:
    return [x for x in read(f)[1] if x.level == "error"]


def test_page_design_is_one_of_the_sets(tmp_path):
    f = model(tmp_path, "page-design: v2\n")
    assert errors(f) == []
    assert read(f)[0].page_design == "v2"
    f.write_text(f.read_text().replace("page-design: v2", "page-design: v9"))
    (bad,) = errors(f)
    assert bad.code == "bad-page-design" and "current, v1, v2, v3" in bad.message


def test_page_design_unset_is_none_and_belongs_in_the_main_file(tmp_path):
    f = model(tmp_path, "include: [more.yaml]\n")
    assert read(f)[0].page_design == ""
    (f.parent / "more.yaml").write_text("page-design: v1\n")
    assert [x.code for x in errors(f)] == ["page-design-in-include"]


def test_the_page_knows_the_same_sets():
    said = re.search(r"export const DESIGNS = \[([^\]]*)\]", (UI / "index.ts").read_text()).group(1)
    assert tuple(re.findall(r'"([^"]+)"', said)) == DESIGNS == ("current", "v1", "v2", "v3")


def test_the_projects_design_is_handed_to_the_page(tmp_path):
    f = model(tmp_path, "page-design: v2\n")
    p = Project(mdl.load(f.parent))
    assert _answer(Live(p), "routes", {}, p)["design"] == "v2"


def _as_dashboards(pages: dict, items: dict) -> dict:
    """A design's pages as the model's dashboards: a page of the system by its name, a page of one thing in its place."""
    def plain(d_: dict, **more) -> dict:
        return {"title": d_["title"], **more, **({"variables": d_["variables"]} if d_.get("variables") else {}),
                "panels": [{k: v for k, v in d.items() if k != "id"} for d in d_["panels"]]}
    out = {}
    for name, page in pages.items():
        out[f"design-{name}" if name in IN_PLACE else name] = plain(page, **({"page": IN_PLACE[name]} if name in IN_PLACE else {}))
    for projection, page in items.items():
        out[f"design-item-{projection.replace('.', '-')}"] = plain(page, page="item")
    return out


@pytest.mark.parametrize("design", ["v2"])
def test_a_designs_dashboards_are_what_the_model_checks(tmp_path, design):
    s = json.loads((UI / f"{design}.json").read_text())
    boards = _as_dashboards(s["pages"], s.get("items", {}))
    assert set(s["pages"]) == {"overview", "goals", "goal", "projection", "diagrams"}
    f = model(tmp_path, yaml.safe_dump({"dashboards": boards}, sort_keys=False, allow_unicode=True))
    assert [str(e) for e in errors(f)] == []
