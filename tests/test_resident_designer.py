"""A designer: a resident AI agent bound to a goal (examples/resident-designer; docs/RESIDENTS.md). When the goal stays
off (missed past its on-delay: goal.delayed), its session wakes, starts a loop design from the model's own loop, makes
steps through the loop-design tools (drafts: [loop-design]) until one is better on the test, and leaves the design for
the owner: nothing in the model changes and nothing is adopted. Run by the engine with the scripted stand-in (its
sim/standin.json, never a real model)."""

import json
import shlex
import shutil
import sys
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.actions import sandbox as sb
from ergostat.actions import sees
from ergostat.loopdesign import record as ld
from ergostat.spec import items as its
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "resident-designer"
FAKE = HERE / "resident_fake_claude.py"


def wait_for(cond, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.2)
    return cond()


def test_the_example_passes_check_and_says_the_designer_only_drafts():
    spec, probs = read(EXAMPLE / "ergostat.yaml")
    assert [str(p) for p in probs if p.level == "error"] == []
    codes = {(p.code, p.about) for p in probs}
    assert ("drafts-only", "block.designer") in codes and ("no-visible-effect", "block.designer") not in codes
    d = spec.blocks["designer"]
    assert d.resident.projection == "ergostat.goal" and d.resident.by == "item"
    assert sees.draft_names(d.params["drafts"]) == list(sees.DRAFTS["loop-design"])
    assert "loop_design_adopt" not in sees.DRAFTS["loop-design"]


def test_drafts_are_served_as_the_sessions_tools_and_an_unknown_one_is_refused(tmp_path):
    cfg = {"drafts": sees.draft_names(["loop-design"]), "file": str(tmp_path / "x.json"), "tools": []}
    flags = sb.flags(cfg)
    assert "--mcp-config" in flags and "mcp__actions" in flags[flags.index("--allowedTools") + 1]
    tools = {t["name"]: t for t in sees.tools(cfg)}
    assert set(tools) == set(sees.DRAFTS["loop-design"]) and "a draft" in tools["loop_design_step"]["description"]
    y = (EXAMPLE / "ergostat.yaml").read_text().replace("drafts: [loop-design]", "drafts: [model-change]")
    (tmp_path / "ergostat.yaml").write_text(y)
    _, probs = read(tmp_path / "ergostat.yaml")
    assert any("drafts" in str(p) and p.level == "error" for p in probs)


def test_a_goal_that_stays_off_wakes_its_designer_which_leaves_a_better_design(tmp_path, monkeypatch):
    root = tmp_path / "designer"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state"))
    y = (root / "ergostat.yaml").read_text()
    y = y.replace("on-delay: 20s", "on-delay: 3s").replace("gap: 10s", "gap: 0.2s")
    (root / "ergostat.yaml").write_text(y)
    (root / "sim" / "state").mkdir(parents=True, exist_ok=True)
    (root / "sim" / "state" / "world.json").write_text(json.dumps({"queue": 18.0}))   # off from the start
    log = tmp_path / "fake.log"
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(root / "sim" / "standin.json"))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = Project(mdl.load(root))
    before = (root / "ergostat.yaml").read_text()
    said: list[str] = []
    e = Engine(p, say=said.append)
    e.start_all()
    try:
        assert wait_for(lambda: p.events.query(n=None, type="goal.delayed"), 60), said[-20:]
        assert wait_for(lambda: len(ld.steps_of(p, "queue-short-1")) >= 2, 60), said[-30:]
        steps = ld.steps_of(p, "queue-short-1")
        # step 0 the model's own loop, reduced; step 1 the designer's move, better on the test; every step its own,
        # made by its agent with its rung (AI), never the owner's
        assert all(s["by"] == "designer-ai" and s["rung"] == "ai" for s in steps), steps
        assert steps[-1]["move"]["op"] == "add-integral" and steps[-1]["verdict"] == "better", steps[-1]
        assert "integral" in steps[-1]["why"]
        # its session held the goal and said what it left (done: no question in the Inbox, nothing to approve);
        # nothing adopted, the model unchanged
        it = wait_for(lambda: (x := its.one(p.events, p.model.spec, "ergostat.goal/queue-short")) and x, 10)
        assert it is not None
        assert not p.events.query(n=None, type="ergostat.loop-design.adopted")
        assert (root / "ergostat.yaml").read_text() == before
        turns = [json.loads(x) for x in log.read_text().splitlines() if '"text"' in x]
        assert turns and "ergostat.goal/queue-short [" in turns[0]["text"]
        assert wait_for(lambda: [x for x in p.events.query(n=None, type="session.started")
                                 if str(x["item"]).startswith("session/designer-")], 10)
        ran = wait_for(lambda: [x for x in p.events.query(n=None, type="agent.ran") if x["item"] == "designer"], 10)
        assert ran and ran[0]["data"].get("item") == "ergostat.goal/queue-short"     # the run names the goal it held
        assert not p.events.query(n=None, type="ergostat.inbox.asked")
        assert not [x for x in p.events.query(n=None, type="agent.refused") if x["item"] == "designer"]
        # the design keeps the model's own sensor (a program's reading, every 2 s), never a person's by hand
        y0 = (root / "loop-designs" / "queue-short-1.loop-design.yaml").read_text()
        assert "sim/world.py read" in y0 and "manual" not in y0
    finally:
        e.close()
