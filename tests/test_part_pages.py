"""Every part of the Blocks diagram opens its detail when clicked (owner, 2026-12-05: "I would like this level of
introspection for all of the blocks in the control diagram"; then: a part's detail is a default dashboard per kind of
part, configurable): each node names its kind of part's page and the model query its panels read as ``$slice``
(blockdiagram.py ``part_pages``), every such page is in the page design, and what those panels ask answers."""

import json
import time
from pathlib import Path

import pytest

from ergostat import blockdiagram as bd
from ergostat import model as mdl
from ergostat.spec.dashboards import PART_KINDS

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "resident-agent"
DESIGN = json.loads((ROOT / "ergostat" / "web" / "ui" / "src" / "lib" / "designs" / "current.json").read_text())


def _nodes():
    return {n["id"]: n for n in bd.diagram(mdl.load(EX))["nodes"]}


def test_each_part_of_the_drawing_opens_its_kind_of_parts_page():
    nodes = _nodes()
    assert {k: (n["opens"]["page"], n["opens"]["part"]) for k, n in nodes.items()} == {
        "blk:feed": ("part-valve", "block.feed"), "blk:triage": ("part-controller", "block.triage"),
        "blk:fixer": ("part-controller", "block.fixer"),
        "proc:stock.unfixed": ("part-process", "stock.unfixed"), "psum:stock.unfixed": ("part-sum", "stock.unfixed"),
        "proc:stock.untriaged": ("part-process", "stock.untriaged"), "psum:stock.untriaged": ("part-sum", "stock.untriaged"),
        "dist:flow.reports": ("part-flow", "flow.reports"),
        "out:stock.untriaged": ("part-stock", "stock.untriaged"), "out:stock.unfixed": ("part-stock", "stock.unfixed"),
        "evs:triage": ("part-sampler", "block.triage"), "evs:fixer": ("part-sampler", "block.fixer"),
    }
    assert nodes["blk:fixer"]["opens"]["slice"] == "all | around block.fixer within 0"


def test_a_stocks_slice_is_it_and_exactly_what_is_next_to_it():
    """Its flows, the blocks whose valves move them, its sensors and its goals: never a neighbour's flow (declines
    drains untriaged, not unfixed) or a neighbour's goal."""
    sl = _nodes()["proc:stock.unfixed"]["opens"]["slice"]
    assert sl.startswith("all | where ")
    assert set(sl[len("all | where "):].split(" or ")) == {
        "id = stock.unfixed", "id = flow.triaging", "id = flow.fixes", "id = block.triage", "id = block.fixer",
        "id = sensor.unfixed.main", "id = goal.bugs-fixed"}


def test_the_dynamics_views_stocks_flows_and_gaps_open_their_pages():
    from ergostat.dynamics import opens
    m = mdl.load(EX)
    nodes = [{"id": "stock:unfixed"}, {"id": "flow:reports"}, {"id": "gap:bugs-fixed", "goal": "bugs-fixed"},
             {"id": "cloud:reports:in"}, {"id": "stock:found", "discovery": True}]
    opens(m.spec, nodes)
    assert [n.get("opens", {}).get("page") for n in nodes] == ["part-stock", "part-flow", "part-gap", None, None]


def test_an_event_sampler_is_named_by_what_starts_it():
    n = _nodes()["evs:triage"]
    assert n["label"] == "on issue.reported"           # drawn above its switch
    assert n["fn"]["name"] == "event" and n["mark"]["impulses"]           # its mark as before


def test_every_kind_of_part_has_its_page_packed_close():
    for k in PART_KINDS:
        page = DESIGN["pages"][f"part-{k}"]
        assert page.get("density") == "compact", k
        assert page["panels"][0]["kind"] in ("document", "datasheet"), f"{k}: its head first"   # (C19 took the head over)
        for p in page["panels"]:
            for q in p["query"] if isinstance(p["query"], list) else [p["query"]]:
                assert q["model"].startswith("$slice"), (k, q["model"])   # (bound to the part: derived from its slice)


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    from ergostat.store import Project
    from ergostat.web.server import Live
    p = Project(mdl.load(EX))
    p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "x"})
    p.events.add("issue.triaged", item="issue/1", source="triage", data={"severity": "high"})
    p.events.add("issue.reported", item="issue/2", source="feed", data={"title": "y"})
    return p, Live(p)


def test_what_each_parts_page_asks_answers(pair):
    """Every panel of every part's page, asked with the slice a node of the drawing gives it: an answer, never an
    error (an empty answer is the panel's own words)."""
    from ergostat.modelquery.answer import answer
    p, live = pair
    slices = {n["opens"]["page"]: n["opens"]["slice"] for n in _nodes().values() if n.get("opens")}
    slices["part-flow"] = _nodes()["dist:flow.reports"]["opens"]["slice"]
    slices["part-gap"] = "all | goal bugs-fixed"
    slices["part-sensor"] = "all | where id = sensor.unfixed.main"
    now = time.time()
    for page, sl in slices.items():
        for panel in DESIGN["pages"][page]["panels"]:
            for q in panel["query"] if isinstance(panel["query"], list) else [panel["query"]]:
                got = answer(live, p, q["model"], {"system": "", "slice": sl}, now - 3600, now + 5, 60,
                             time.monotonic() + 20, False)
                assert not got.get("error"), (page, q["model"], got.get("error"))


def test_a_stocks_own_items_are_those_it_counts(pair):
    """``counted`` on a stock's own slice (no goal in it): the items in the states its sensor counts."""
    from ergostat.modelquery.answer import answer
    p, live = pair
    now = time.time()
    got = answer(live, p, "$slice | where kind = stock | items | where counted | show state | as table",
                 {"system": "", "slice": _nodes()["proc:stock.unfixed"]["opens"]["slice"]}, now - 3600, now + 5, 60,
                 time.monotonic() + 20, False)
    cols = [c["name"] if isinstance(c, dict) else c for c in got["columns"]]
    assert [dict(zip(cols, r))["id"] for r in got["rows"]] == ["issue/1"]            # triaged; issue/2 is new


def test_a_project_writes_its_own_part_page_packed_close(tmp_path):
    """``pages: part-KIND:`` over the design's (configurable, as every page is), its ``density`` checked."""
    import shutil
    from ergostat.spec import read
    d = tmp_path / "p"
    shutil.copytree(EX, d)
    f = d / "ergostat.yaml"
    base = f.read_text()
    f.write_text(base + """
pages:
  part-stock:
    title: Ours
    density: compact
    panels:
      - name: Its level
        query: {model: "$slice | where kind = stock | as series"}
""")
    spec, probs = read(f)
    assert [str(x) for x in probs if x.level == "error"] == []
    assert spec.pages["part-stock"].density == "compact"
    f.write_text(base + """
pages:
  part-stock:
    density: tight
    panels:
      - name: Its level
        query: {model: "$slice | where kind = stock | as series"}
""")
    assert any("density: compact" in str(x) for x in read(f)[1] if x.level == "error")
