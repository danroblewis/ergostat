"""Story 7 on the page (docs/stories/07-an-item-as-a-node.md), over the "Story 1 at 15 minutes" fixture with its goal
stuck: a task's page reads what it is, its life with the likely next states, who shaped each field, what reads it now,
its neighbours, its timeline and its work log, in that order; and story 6's list of a projection's objects comes
first on its page, with the rest folded while the address chooses a state. No page errors."""

from __future__ import annotations

import pytest

from tests.test_react_item_stuck import href, site, story1  # noqa: F401
from tests.test_react_pages import WAIT, browser, opened  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ORDER = ["What it is", "Where it is", "Likely next", "Each field, and who set it", "What reads it now",
         "What it touched", "Its timeline", "Its work log"]


def test_an_item_s_page_reads_it_as_a_node_in_four_graphs(browser, site):  # noqa: F811
    url, task = site
    pg = opened(browser, url + href(task))
    pg.set_viewport_size({"width": 1280, "height": 900})
    for title in ORDER:
        pg.locator(f'article.panel[aria-label="{title}"]').first.wait_for(timeout=WAIT)
    tops = [pg.locator(f'article.panel[aria-label="{t}"]').first.bounding_box()["y"] for t in ORDER]
    assert tops == sorted(tops), list(zip(ORDER, tops, strict=True))       # (the story's order, top to bottom)
    lineage = pg.locator('article.panel[aria-label="Each field, and who set it"]')
    lineage.locator("tbody tr").first.wait_for(timeout=WAIT)
    reads = pg.locator('article.panel[aria-label="What reads it now"]')
    reads.get_by_text("tasks-running-held").first.wait_for(timeout=WAIT)
    for row in ("Its life", "Who shapes it", "Who depends on it", "Its neighbours", "Over time"):
        assert pg.locator(f"section.dash-row[aria-label='{row}']").count() == 1


def test_a_list_filtered_to_a_state_leads_with_its_objects_and_folds_the_rest(browser, site):  # noqa: F811
    url, _task = site
    pg = opened(browser, url + "/task?var-state=running")
    objects = pg.locator('article.panel[aria-label="Its objects"]')
    objects.locator("tbody tr").first.wait_for(timeout=WAIT)
    about = pg.locator("section.dash-row[aria-label='About this kind of item']")
    assert about.get_attribute("class").split().count("is-folded") == 1        # (a state chosen: folded)
    pg = opened(browser, url + "/task")
    pg.locator("section.dash-row[aria-label='About this kind of item']").wait_for(timeout=WAIT)
    assert "is-folded" not in (pg.locator("section.dash-row[aria-label='About this kind of item']")
                               .get_attribute("class") or "")
