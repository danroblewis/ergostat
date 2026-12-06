"""Every page is laid out by the page solver (the owner, 2026-12-06: "i think we should just always use the solver, we
dont need a config anymore, not just dashboards or whatever"; NOTES.md, Invariant 14). No hand/solve switch is read
(`ergostat.layout`, `layoutMode`), no page key chooses it (`layout:` on a dashboard is said once as a finding, never an
error that stops a model), and no page draws its panels on a grid of its own: a page's panels go through the solver
(SolvedDashboard, or the Query page's slice view, which solves its sections), the YAML's grid drawn only while it is
being edited. The browser side (each route drawn solved) is in tests/test_react_pages.py."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from ergostat.spec import read

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "ergostat" / "web" / "ui" / "src"
FIXTURE = ROOT / "tests" / "fixtures" / "model-query"


def sources() -> dict[Path, str]:
    return {p: p.read_text() for p in SRC.rglob("*.ts*") if "node_modules" not in p.parts}


def test_no_layout_switch_is_read_anywhere():
    for p, s in sources().items():
        assert "layoutMode" not in s, p
        assert not re.search(r"""["']ergostat\.layout["']""", s), p
    env = (SRC / "lib" / "env.ts").read_text()
    assert not re.search(r"\blayout:\s*\"ergostat", env)


def test_the_yaml_grid_is_drawn_only_inside_the_solver_or_while_editing():
    # (DashboardView draws a list of panels on the grid: the solver's renderer, and the editor's preview of the YAML)
    users = sorted(p.relative_to(SRC).as_posix() for p, s in sources().items() if "<DashboardView" in s)
    assert users == ["components/panels/DashboardView.tsx", "components/panels/EditableDashboard.tsx"], users
    ed = (SRC / "components" / "panels" / "EditableDashboard.tsx").read_text()
    # (not editing: the solver; the grid only after it, for editing)
    solved = ed.index("if (!ed.editing) {")
    assert "<SolvedDashboard" in ed[solved:ed.index("<DashboardView", solved)]
    # a page draws a panel by itself only where it is not a page's layout: a chat in the Query page's assistant, and
    # the slice view's sections (each placed by the solver: SliceView solves them)
    pages = sorted(p.relative_to(SRC).as_posix() for p, s in sources().items()
                   if "<PanelBox" in s and p.relative_to(SRC).parts[0] == "pages")
    assert pages == ["pages/query/Assistant.tsx", "pages/query/SliceView.tsx"], pages
    slice_view = (SRC / "pages" / "query" / "SliceView.tsx").read_text()
    assert "solve(" in slice_view and "const solving" not in slice_view


def test_a_dashboards_layout_key_is_a_finding_never_an_error(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(FIXTURE, d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + "\ndashboards:\n  desk:\n    title: The desk\n    layout: solve\n"
                 "    panels:\n      - {panel: document, title: Alpha, draw: {text: The first.}}\n")
    _, problems = read(f)
    assert [x for x in problems if x.level == "error"] == []
    (found,) = [x for x in problems if x.code == "removed-key"]
    assert found.level == "finding" and "solver" in found.message
