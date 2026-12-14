"""Placing agents (docs/MODELLING-WELL.md, *Placing agents*; owner, 2026-12-05): which blocks an agent fills, judged
from the model by ``check``'s advisory notes (spec/placement.py: ``agent-unrelated-blocks``, ``agent-over-capacity``),
and its load over the window as a block's model-query readings (modelquery/load.py), which the Agents page's roster
draws: how busy each agent was, what waits for it, what it cost, and which is the bottleneck."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.numbers.requests import NOT_MODELLING
from ergostat.spec import craft, read
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "fixtures" / "placement"
CODES = ("agent-unrelated-blocks", "agent-over-capacity")
NOW = time.time()


def model(tmp_path: Path, edit=lambda s: s) -> Path:
    d = tmp_path / "m"
    shutil.copytree(FIXTURE, d)
    f = d / "ergostat.yaml"
    f.write_text(edit(f.read_text()))
    return f


def placed(f: Path) -> dict[str, tuple[str, str]]:
    _, problems = read(f, extremes=False)
    assert not [p for p in problems if p.level == "error"], problems
    return {p.about: (p.code, p.message, p.level) for p in problems if p.code in CODES}


def test_the_codes_are_craft_notes_never_sent_to_modelling():
    assert set(CODES) <= set(craft.CODES) and set(CODES) <= NOT_MODELLING


def test_a_block_sharing_nothing_with_its_agents_others_and_an_agent_asked_too_much_are_noted(tmp_path):
    got = placed(model(tmp_path))
    assert set(got) == {"block.digest", "agent.desk"}
    code, says, level = got["block.digest"]
    assert code == "agent-unrelated-blocks" and level == "note"
    assert "its block digest shares nothing with triage, fixer" in says and "an agent of its own" in says
    code, says, level = got["agent.desk"]
    assert code == "agent-over-capacity" and level == "note"
    assert "may ask for 3 at once (triage: 1; fixer: 2)" in says and "Raise its at-once to 3" in says


def test_blocks_on_the_same_items_or_adjacent_share_context_and_a_right_sized_agent_is_quiet(tmp_path):
    f = model(tmp_path, lambda s: s.replace("    at-once: 1\n", "    at-once: 3\n")
              .replace("    agent: desk\n    prompt: write the week's digest", "    agent: writer\n    prompt: write the week's digest")
              .replace("  feed:\n", "  writer: {kind: ai, model: haiku}\n  feed:\n"))
    assert placed(f) == {}


def test_the_guide_s_example_passes_check_with_no_placement_note(tmp_path):
    doc = (ROOT.parent / "docs" / "MODELLING-WELL.md").read_text()
    snippet = doc.split("### Placing agents")[1].split("```yaml\n")[1].split("```")[0]
    fixture = FIXTURE.joinpath("ergostat.yaml").read_text()
    parts = fixture.split("agents:\n")[0] + "materializations:" + fixture.split("materializations:")[1].split("blocks:\n")[0]
    d = tmp_path / "doc"
    d.mkdir()
    (d / "ergostat.yaml").write_text(parts + snippet + "budget: {daily: 1, max-cost: 0.2}\n")
    assert placed(d / "ergostat.yaml") == {}


# ---- the load: a block's readings over the window


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    f = model(tmp_path_factory.mktemp("placement"))
    p = Project(mdl.load(f.parent))
    add = p.events.add
    for i in range(6):
        add("ticket.opened", item=f"ticket/{i}", at=NOW - 3000 + i)
    for i in range(2):
        add("ticket.triaged", item=f"ticket/{i}", at=NOW - 2000 + i)
    for k, (blk, t, s) in enumerate((("triage", NOW - 2500, 600), ("triage", NOW - 1800, 900), ("fixer", NOW - 800, 300))):
        run = add("agent.started", item=blk, source="ergostat", at=t, data={"trigger": "lease", "item": f"ticket/{k}"})["id"]
        add("agent.ran", item=blk, source="ergostat", causedby=run, at=t + s,
            data={"exit": 0, "seconds": float(s), "cost_usd": 0.1})
    return p, Live(p)


def rows(pl, text: str) -> dict[str, dict]:
    p, live = pl
    got = answer(live, p, text, {}, NOW - 3600, NOW, 60, time.monotonic() + 20, False)
    names = [c["name"] for c in got["columns"]]
    return {r[names.index("name")]: dict(zip(names, r, strict=True)) for r in got["rows"]}


ROSTER = ("all | blocks | show name, agent, agent kind, agent blocks, shares its agent with, agent at once, busy, waiting, "
          "agent busy, agent waiting, agent cost, bottleneck, agent says | sort -agent busy, agent, name | as table")


def test_each_block_says_its_agent_its_share_of_the_window_and_what_waits_for_it(desk):
    rs = rows(desk, ROSTER)
    t, fx, dg, it = rs["triage"], rs["fixer"], rs["digest"], rs["intake"]
    assert (t["agent"], t["agent kind"], t["agent at once"]) == ("desk", "ai", 1)
    assert t["agent blocks"] == ["triage", "fixer", "digest"] and t["shares its agent with"] == ["fixer", "digest"]
    assert t["busy"] == pytest.approx(1500 / 3600) and fx["busy"] == pytest.approx(300 / 3600) and dg["busy"] == 0
    assert (t["waiting"], fx["waiting"], dg["waiting"]) == (4, 2, None)     # (the digest takes no items)
    assert t["agent busy"] == pytest.approx(1800 / 3600) and t["agent waiting"] == 6
    assert t["agent cost"] == pytest.approx(0.3)
    assert it["agent"] == "feed" and it["agent blocks"] == ["intake"] and it["agent waiting"] is None


def test_the_busiest_agent_with_work_waiting_is_the_bottleneck_and_says_so_in_a_line(desk):
    rs = rows(desk, ROSTER)
    assert rs["triage"]["bottleneck"] == rs["digest"]["bottleneck"] == "the bottleneck"
    assert rs["intake"]["bottleneck"] is None
    says = rs["fixer"]["agent says"]
    assert says.startswith("an AI agent (haiku) filling 3 blocks, one at a time; busy 50% of the window, 6 waiting, $0.30")
    assert says.endswith("the bottleneck, the busiest agent with work waiting for it")
    assert list(rs)[:3] == ["digest", "fixer", "triage"]          # (sorted by the agent's load: desk first)
    assert rows(desk, "all | blocks | where bottleneck = 'the bottleneck' | show name | as table").keys() == {
        "triage", "fixer", "digest"}


def test_the_agents_page_has_the_roster_grouped_by_agent_and_the_agent_page_its_agent():
    pages = json.loads((ROOT.parent / "ergostat/web/ui/src/lib/designs/current.json").read_text())["pages"]
    roster = next(x for x in pages["agents"]["panels"] if x["id"] == "roster")
    assert roster["draw"]["group"] == ["agent"] and "{agent says}" in roster["draw"]["group_head"]
    assert "agent says" in roster["query"]["model"] and "busy" in roster["query"]["model"]
    first = pages["agent"]["panels"][1]                  # (after the page's query, every page's first)
    assert pages["agent"]["panels"][0]["kind"] == "page-query"
    assert "agent says" in first["query"]["model"] and "shares its agent with" in first["query"]["model"]
