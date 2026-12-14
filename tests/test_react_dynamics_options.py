"""C9 Dynamics' drawing options (the Design Bible C9; the component sheet's Options; v1's proposals 2, 3 and 9, v2's
proposal 3): diagram panels from model queries, each with one option, drawn with no page error and the option's
drawing there: the readable stock and flow (level and unit apart, the flow's label in short lines with its rung word
and block, a filled pipe head, a bowtie valve), loops marked, an SD array by a field from a query beside the model
query's own answer (the flow's rate by source), a dashed frame for a materialization with no chain yet, Level 1 (levels only, the chain's prefix cut), and a snake
whose rows turn back."""

from __future__ import annotations

import os
import time

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.modelquery.answer import answer
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

STATES = ("provisioning", "pending", "activating", "running", "deactivating", "stopping", "deprovisioning")
FLOWS = ("pending", "activating", "running", "deactivating", "stopping", "deprovisioning")


def model_text() -> str:
    """chirp: task's chain of seven stocks, a failure flow that skips four, a goal on tasks-pending held by a program,
    and volume, a materialization that counts nothing yet."""
    stocks = "".join(f"  tasks-{s}:\n    system: chirp\n    unit: tasks\n    sensor: {{materialization: task, state: {s}}}\n"
                     for s in STATES)
    flows = ("  tasks-started:\n    system: chirp\n    to: tasks-provisioning\n"
             "    sensor: {materialization: task, entering: provisioning}\n")
    flows += "".join(f"  tasks-to-{b}:\n    system: chirp\n    from: tasks-{a}\n    to: tasks-{b}\n"
                     for a, b in zip(STATES, FLOWS))
    flows += "  tasks-stopped:\n    system: chirp\n    from: tasks-deprovisioning\n"
    flows += "  tasks-failed-to-start:\n    system: chirp\n    from: tasks-pending\n    to: tasks-deprovisioning\n"
    return f"""name: chirp-snake
systems:
  chirp:
    description: what arrives, waits, runs and stops
materializations:
  task:
    query: key.startswith('task/')
    fields:
      state:
        values: [{", ".join(STATES)}]
    events:
      task-moved:
        when: type == 'task.moved'
        '...': data
  volume:
    query: key.startswith('volume/')
    events:
      volume-seen:
        when: type == 'volume.seen'
        '...': data
stocks:
{stocks}flows:
{flows}goals:
  pending-short:
    system: chirp
    stock: tasks-pending
    hold: "<= 10"
blocks:
  starter:
    type: program
    system: chirp
    goal: pending-short
    until: "<= 5"
    run: echo 1
    out: flow.tasks-to-activating
  ec2-feed:
    type: program
    system: chirp
    run: echo 2
    every: 1m
    out: flow.tasks-started
"""


BOARD = """
dashboards:
  dynamics:
    title: Dynamics, each option
    panels:
      - panel: diagram
        title: Readable
        query: {model: "chirp | as dynamics"}
        draw: {loops: [pending-short]}
        size: full
      - panel: diagram
        title: By source
        query: {model: "chirp | as dynamics"}
        draw: {subscript: {flow: tasks-started, by: source}}
        size: full
      - panel: diagram
        title: Pending
        query: {model: "chirp | as dynamics"}
        draw: {pending: true}
        size: full
      - panel: diagram
        title: Levels
        query: {model: "chirp | drop edges information | as dynamics"}
        draw: {levels-only: true}
        compact: true
        size: full
      - panel: diagram
        title: Snake
        query: {model: "chirp | as dynamics"}
        draw: {layout: snake, per-row: 4, pending: true}
        size: full
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("dynamics") / "chirp"
    d.mkdir()
    (d / "ergostat.yaml").write_text(model_text() + BOARD)
    assert [x for x in read(d / "ergostat.yaml")[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    for n in range(1, 6):
        p.events.add("task.moved", item=f"task/{n}", source="ec2-feed" if n % 2 else "ebs-feed",    # two collectors
                     data={"state": STATES[n % len(STATES)]}, at=now - 300 + 10 * n)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def test_the_answer_says_each_valve_s_block_and_the_materializations_with_no_chain(site):
    p, _ = site
    now = time.time()
    got = answer(Live(p), p, "chirp | as dynamics", {"system": "chirp"}, now - 3600, now, 60, time.monotonic() + 10)
    blocks = {n["id"]: n.get("block") for n in got["nodes"] if n["kind"] in ("valve", "disturbance")}
    assert blocks["flow:tasks-started"] == {"name": "ec2-feed", "rung": "program"}
    assert blocks["flow:tasks-to-activating"] == {"name": "starter", "rung": "program"}
    assert blocks["flow:tasks-stopped"] is None                      # a disturbance: no block moves it
    started = next(n for n in got["nodes"] if n["id"] == "flow:tasks-started")         # its arrivals, by collector
    assert [x["value"] for x in started["by"]["source"]] == ["ec2-feed", "ebs-feed"]
    assert [x["materialization"] for x in got["pending"]] == ["volume"]   # task counts its stocks; volume nothing yet
    assert "not drafted" in got["pending"][0]["says"]


def panel(pg, title: str):
    return pg.locator(".panel", has=pg.locator(f"text={title}")).first


def test_each_option_draws_with_no_page_error(browser, site):
    _, url = site
    pg = opened(browser, url + "/dynamics")
    pg.locator(".panel-form-diagram svg .node.k-stock").first.wait_for(timeout=WAIT)
    readable = pg.locator(".panel-form-diagram").nth(0)
    readable.locator(".node.k-stock .sd-value").first.wait_for(timeout=WAIT)        # no sensor has read a level here:
    assert readable.locator(".node.k-stock .sd-value").first.text_content() == "not read"     # said in words, never "– tasks"
    assert "program block ec2-feed" in readable.locator(".sd-flow-block").all_text_contents()   # rung word and block
    assert readable.locator(".pipe-head").count() >= 7 and readable.locator(".sd-valve").count() >= 8
    assert "pending-short" in readable.locator(".sd-loop-mark").first.text_content()            # ↻ B1 pending-short
    by = pg.locator(".panel-form-diagram").nth(1)
    by.locator("text=tasks-started[source: ec2-feed]").wait_for(timeout=WAIT)                  # an SD array element
    assert by.locator("text=tasks-started[source: ebs-feed]").count() == 1
    pending = pg.locator(".panel-form-diagram").nth(2)
    pending.locator(".sd-pending[data-pending=volume]").wait_for(timeout=WAIT)
    assert "no stocks yet" in pending.locator(".sd-pending").text_content()
    levels = pg.locator(".panel-form-diagram").nth(3)
    levels.locator(".node.k-stock").first.wait_for(timeout=WAIT)
    names = levels.locator(".sd-stock-name").all_text_contents()
    assert "running" in names and "tasks-running" not in names                                 # the prefix cut
    assert levels.locator(".sd-flow-name").count() == 0 and levels.locator(".sd-valve").count() == 0
    snake = pg.locator(".panel-form-diagram").nth(4)
    snake.locator(".node.k-stock").nth(6).wait_for(timeout=WAIT)
    ys = sorted({round(float(t.split(",")[1].rstrip(")"))) for t in
                 snake.locator(".node.k-stock").evaluate_all("ns => ns.map(n => n.getAttribute('transform'))")})
    assert len(ys) == 2                                                                         # two rows
    boxes = {n: snake.locator(f".node[data-id='stock:tasks-{n}'] rect.sd-stock").bounding_box() for n in STATES}
    x = {n: round(b["x"] + b["width"] / 2) for n, b in boxes.items()}                         # each stock's centre
    assert x["running"] == x["deactivating"] and x["deprovisioning"] < x["stopping"] < x["deactivating"]   # it turns back
    assert snake.locator(".sd-pending[data-pending=volume]").count() == 1
    assert settled(pg) == []
    if os.environ.get("DYNAMICS_SHOTS"):                       # a look at each, kept where it says
        for i in range(5):
            pg.locator(".panel-form-diagram").nth(i).screenshot(path=f"{os.environ['DYNAMICS_SHOTS']}/dynamics-{i}.png")
    pg.close()
