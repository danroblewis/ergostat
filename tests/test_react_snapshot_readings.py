"""The panels the engine's snapshot drew through kinds of their own, now tables of the model query's readings (round 3
of docs/roadmap/panels-consolidation.md): the Agents page's daemons, the Goals page's quiet systems and a goal's
correction step by step with its changes' funnel. Each drawn on its default page with no page error; each quiet
(not drawn) while it has nothing to say.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_snapshot_readings.py
"""

from __future__ import annotations

import json
import time

import pytest

from ergostat import model as mdl
from ergostat import state as st
from ergostat import web
from ergostat.store import Project
from ergostat.web import server as ws
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened, project_with_items, settled  # noqa: F401

pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


def serve(p):
    server, url = web.serve(p, 0)
    return server, url


def stop(server):
    server.shutdown()
    server.server_close()


def test_the_daemons_are_a_quiet_table_of_the_daemon_parts(browser, tmp_path):  # noqa: F811
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = serve(p)
    try:
        pg = opened(browser, url + "/agents")                  # no daemon in the model: the panel is not drawn
        pg.locator(".panel-kind-graph, .panel-kind-table").first.wait_for(timeout=WAIT)
        assert settled(pg) == [] and pg.locator("[data-panel=daemons]").count() == 0
        pg.close()
    finally:
        stop(server)
    f = p.model.path
    f.write_text(f.read_text() + '\ndaemons:\n  tail:\n    run: "sleep 600"\n')
    p = Project(mdl.load(f.parent))
    now = time.time()
    (p.dir / "daemons.json").write_text(json.dumps({"at": now, "pid": 1, "daemons": {"tail": {
        "state": "running", "pid": 4242, "why": "", "alarm": None, "last_line": now - 3, "restarts": 2,
        "restarts_total": 5, "in_flight": 1, "concurrency": 4, "users": ["worker"], "cpu": 1.5, "memory": 25e6}}}))
    server, url = serve(p)
    try:
        pg = opened(browser, url + "/agents")
        row = pg.locator("[data-panel=daemons] tr[data-row='ergostat.daemon/tail']")
        row.wait_for(timeout=WAIT)
        text = row.inner_text()
        for words in ("tail", "running", "worker", "1 of 4", "25 MB"):
            assert words in text, (words, text)
        assert row.locator("a").get_attribute("href").endswith("/ergostat.daemon/tail")
        assert "Long-lived processes" in pg.locator("[data-panel=daemons]").inner_text()      # (its note)
        assert settled(pg) == []
        pg.close()
    finally:
        stop(server)


def test_the_quiet_systems_are_a_quiet_table_of_the_system_parts(browser, tmp_path, monkeypatch):  # noqa: F811
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = serve(p)
    try:
        pg = opened(browser, url + "/goals")                   # none quiet: not drawn
        pg.locator("[data-panel=attention]").first.wait_for(timeout=WAIT)
        assert settled(pg) == [] and pg.locator("[data-panel=quiet]").count() == 0
        pg.close()
        name = p.model.system_names()[0] if p.model.system_names() else None
        if name is None:
            pytest.skip("the fixture declares no system")
        monkeypatch.setattr(st, "quiet", lambda p_, snap, s: "all 2 goals met, nothing being worked" if s == name else None)
        pg = opened(browser, url + "/goals")
        row = pg.locator(f"[data-panel=quiet] tr[data-row='{name}']")
        row.wait_for(timeout=WAIT)
        assert "all 2 goals met, nothing being worked" in row.inner_text()
        assert settled(pg) == []
        pg.close()
    finally:
        stop(server)


def test_a_goal_met_draws_no_steps_and_one_stuck_draws_them_linked(browser, tmp_path):  # noqa: F811
    p = project_with_items(tmp_path / EXAMPLE)
    server, url = serve(p)
    try:
        pg = opened(browser, url + "/goals/inbox-short")
        pg.locator("[data-panel=off]").first.wait_for(timeout=WAIT)
        assert settled(pg) == []
        assert pg.locator("[data-panel=steps]").count() == 0 and pg.locator("[data-panel=funnel]").count() == 0
        pg.close()
    finally:
        stop(server)
    (s,) = p.model.spec.stocks["inbox"].sensors.values()
    for i in range(3):                                   # the inbox far past its setpoint: inbox-short stuck
        p.measurements.add(s.series, 40.0, time.time() - 20 + 5 * i)
    server, url = serve(p)
    try:
        pg = opened(browser, url + "/goals/inbox-short")
        steps = pg.locator("[data-panel=steps]")
        first = steps.locator("tr", has_text="it stops here")
        first.wait_for(timeout=WAIT)
        assert "the worker has never run" in first.inner_text()
        assert first.locator("a").get_attribute("href").endswith("/worker")
        assert "Where its loop stops, step by step" in steps.inner_text()
        assert settled(pg) == []
        pg.close()
    finally:
        stop(server)
