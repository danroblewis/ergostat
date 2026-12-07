"""The box says how its system is doing (docs/proposals/hierarchical-views.md, phase 3), on the page: on a copy of
examples/aws-sim (tests/fixtures/hierarchy: modelling with AI off, a drafted sessions chain with review inside it, the
owner's top-level stock and goal), the top-level Overview's Stocks and flows draws sessions as one closed module with
its measures, each a line with its sparkline, and its goals in its own words, quietly, not as the top level failing;
modelling one dashed box with none of its measures; the goal table the top level's own goal; the Inside table a row a
subsystem.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import os
import tempfile

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.store import Project
from tests.fixtures.hierarchy.build import build, readings
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

# (the drawing, or each of its parts: a drawing whose parts are not connected is drawn a panel a part)
DYNAMICS = ":is(.panel[aria-label='Stocks and flows'], .panel[aria-label^='Stocks and flows: '])"


@pytest.fixture
def site(tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    p = Project(mdl.load(build(tmp_path / "sim")))
    readings(p)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_the_top_levels_overview_draws_each_subsystem_as_a_box_that_says_how_it_is_doing(browser, site):
    _, url = site
    pg = opened(browser, f"{url}/overview")
    panel = pg.locator(DYNAMICS)
    panel.locator(".sys-measure").first.wait_for(timeout=WAIT)
    lines = panel.locator(".sys-measure text").all_text_contents()
    assert lines == ["sessions-running 10 sessions", "reviews-waiting 5 sessions"]
    assert panel.locator(".sys-measure path.sys-spark").count() == 2
    assert panel.locator(".sys-inside text").all_text_contents() == [
        "2 goals stuck inside: reviews-waiting-held, sessions-running-held", "5 unmeasured inside"]
    assert panel.locator("rect.sd-module.sys-off").count() == 0          # nothing the top level depends on is stuck
    assert panel.locator("rect.sd-module[stroke-dasharray]").count() == 1   # modelling: one dashed box
    goals = pg.locator(".panel[aria-label='Goals'] tbody tr")
    assert goals.count() == 1 and "backlog-low" in goals.first.inner_text()
    inside = pg.locator(".panel[aria-label='Inside'] tbody tr").all_inner_texts()
    assert len(inside) == 2 and any("sessions" in r and "2 goals stuck inside" in r for r in inside)


def test_a_goal_a_system_needs_is_a_row_of_its_goals_marked_with_where_it_is_and_its_box_heavy(browser, tmp_path):
    os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(dir=tmp_path)
    d = build(tmp_path / "sim")
    y = d / "ergostat.yaml"
    y.write_text(y.read_text().replace("systems:\n  sessions:\n",
                                       "systems:\n  sessions:\n    needs: [goal.reviews-waiting-held]\n", 1))
    p = Project(mdl.load(d))
    readings(p)
    server, url = web.serve(p, 0)
    try:
        pg = opened(browser, f"{url}/sessions/overview")
        rows = pg.locator(".panel[aria-label='Goals'] tbody tr")
        rows.first.wait_for(timeout=WAIT)
        said = rows.all_inner_texts()
        assert any("reviews-waiting-held" in r and "in review" in r for r in said)          # marked with where it is
        assert any("sessions-running-held" in r and "in " not in r.split("\t")[0] for r in said)   # its own: unmarked
        pg.locator(f"{DYNAMICS} rect.sd-module").first.wait_for(timeout=WAIT)
        assert pg.locator(f"{DYNAMICS} rect.sd-module.sys-off").count() == 1                # review's box: heavy
    finally:
        server.shutdown()
        server.server_close()
