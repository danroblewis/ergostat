"""A loop design as an object (ergostat/loopdesign/record.py, reduce.py, cli/loopdesign.py, the MCP tools): its steps
fold into one item of ergostat.loop-design, each with who made it and their rung; epochs, the best step within one, the
verdict of a reality step; the file rewritten each step and never read as a model; reduce and expand on the example's
backlog loop; the CLI's commands end to end; and an AI's steps through the MCP tools, with its maker derived."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.cli import main
from ergostat.loopdesign import DesignError
from ergostat.loopdesign import record as R
from ergostat.mcp import Server
from ergostat.spec import items as its
from ergostat.store import Project

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "loop-design"


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path / "home"))
    d = tmp_path / "desk"
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("loop-designs"))
    return d


def project(d: Path) -> Project:
    return Project(mdl.load(d))


def test_steps_fold_into_one_item_with_epochs_and_the_best(proj):
    p = project(proj)
    R.new(p, "tonight", "queue-short")
    one = R.step(p, "tonight", "tune", ["desk.gain=8"])
    assert one["verdict"] == "better" and one["epoch"] == 1
    hard = R.step(p, "tonight", "dead-time", ["reviewer=15m"])
    assert hard["verdict"] == "harder" and hard["epoch"] == 2 and hard["verdict_said"].startswith("the test got harder")
    R.step(p, "tonight", "tune", ["desk.gain=2"])
    it = its.one(p.events, p.model.spec, "ergostat.loop-design/tonight")
    assert it is not None and it.state == "designing"
    assert [s["n"] for s in it.fields["steps"]] == [0, 1, 2, 3]
    assert it.fields["step"] == 3 and it.fields["epoch"] == 2
    assert it.fields["best"] in (2, 3)                      # the best of epoch 2, never of epoch 1
    assert all(s["rung"] == "person" and s["by"] == "the owner" for s in it.fields["steps"])


def test_back_records_the_old_design_as_a_new_step(proj):
    p = project(proj)
    R.new(p, "t", "queue-short")
    R.step(p, "t", "tune", ["desk.gain=8"])
    R.back(p, "t", 0)
    st = R.steps_of(p, "t")
    assert len(st) == 3 and st[2]["yaml"].split("\n", 1)[1] == st[0]["yaml"].split("\n", 1)[1]


def test_makers_are_derived_never_claimed(proj):
    text = (proj / "ergostat.yaml").read_text()          # (the example declares designer, the AI that designs by MCP)
    (proj / "ergostat.yaml").write_text(text.replace("agents:\n", "agents:\n  helper: {kind: ai}\n", 1))
    p = project(proj)
    spec = p.model.spec
    assert R.maker_cli(spec, None) == R.OWNER
    assert R.maker_cli(spec, "helper") == R.Maker("helper", "ai")
    with pytest.raises(DesignError):
        R.maker_cli(spec, "somebody")                        # --by of a name the model does not declare
    assert R.maker_mcp(spec, "somebody") == R.Maker("an undeclared agent", "ai")
    assert R.maker_mcp(spec, "somebody").said() == "an undeclared agent (AI)"
    assert R.maker_mcp(spec, "helper").rung == "ai"


def test_auto_makes_design_moves_only_and_records_only_what_it_made(proj):
    p = project(proj)
    R.new(p, "a", "queue-short")
    before = len(R.steps_of(p, "a"))
    got = R.auto(p, "a", 2)
    st = R.steps_of(p, "a")
    made = [s for s in st[before:]]
    assert len(made) == len([g for g in got if "verdict_said" in g])
    assert all(s["kind"] == "design" and s["by"] == "ergostat loop-design auto" and s["rung"] == "program" for s in made)
    from ergostat.loopdesign import moves as M
    assert all(s["move"]["op"] in M.DESIGN_OPS and s["move"]["op"] != "add-outer-loop" for s in made)
    assert all(s["verdict"] == "better" for s in made)       # never a mixed step: only one judged better


def test_auto_after_an_integral_makes_only_better_steps(proj):
    p = project(proj)
    R.new(p, "t", "queue-short")
    R.step(p, "t", "tune", ["desk.gain=8"])
    R.step(p, "t", "dead-time", ["reviewer=15m"])
    R.step(p, "t", "tune-simc")
    R.step(p, "t", "add-integral", ["desk"])
    n = len(R.steps_of(p, "t"))
    R.auto(p, "t", 3)
    assert all(s["verdict"] == "better" for s in R.steps_of(p, "t")[n:])


def test_the_file_is_rewritten_each_step_and_an_edit_is_recorded_with_its_diff(proj):
    p = project(proj)
    R.new(p, "f", "queue-short")
    f = proj / "loop-designs" / "f.loop-design.yaml"
    assert f.is_file() and "step 0" in f.read_text()
    R.step(p, "f", "tune", ["desk.gain=8"])
    assert "gain: 8" in f.read_text()
    f.write_text(f.read_text().replace("gain: 8", "gain: 5"))
    assert "edited since step 1" in (R.show(p, "f")["edited"] or "")
    got = R.step(p, "f", "edit")
    assert got["kind"] == "design"
    with pytest.raises(DesignError, match="nothing to record"):
        R.step(p, "f", "edit")                              # the file unchanged since: no step
    assert len(R.steps_of(p, "f")) == 3
    st = R.steps_of(p, "f")
    assert "-    gain: 8" in st[-1]["diff"] or "gain: 8" in st[-1]["diff"]
    # check and the loader never take the folder for a model
    assert mdl.load(proj).spec is not None
    from ergostat import spec as S
    _, problems = S.read(proj / "ergostat.yaml", extremes=False)
    assert not [x for x in problems if x.level == "error"]


def test_a_refused_move_records_nothing(proj):
    p = project(proj)
    R.new(p, "r", "queue-short")
    with pytest.raises(DesignError):
        R.step(p, "r", "tune", ["desk.gain=lots"])
    assert len(R.steps_of(p, "r")) == 1


def test_reduce_and_expand_the_backlog_loop(proj):
    p = project(proj)
    got = R.new(p, "backlog", "backlog-low", reduce=True)
    assert [op for op, _ in got["path"]] == ["add-limit", "add-delay"]
    d0 = R.show(p, "backlog")
    import yaml
    b0 = yaml.safe_load(d0["yaml"].split("\n", 1)[1])["blocks"]
    assert set(b0) == {"pctl", "clerk"} and b0["pctl"]["out"] == "block.clerk" and b0["clerk"]["type"] == "person"
    R.expand(p, "backlog")
    R.expand(p, "backlog")
    with pytest.raises(DesignError):
        R.expand(p, "backlog")                              # nothing left to put back
    b = yaml.safe_load(R.show(p, "backlog")["yaml"].split("\n", 1)[1])["blocks"]
    # wired as the model writes it, in its own words
    assert b["pctl"]["out"] == "block.lim" and b["lim"]["in"] == "block.pctl" and b["lim"]["max"] == 6
    assert b["lim"]["out"] == "block.dl" and b["dl"]["in"] == "block.lim" and b["dl"]["out"] == "block.clerk"
    assert b["dl"]["delay"] == "15m"
    assert b["lim"]["description"] == p.model.spec.blocks["lim"].description
    st = R.steps_of(p, "backlog")
    assert "keeps swinging" in st[-1]["scores"]["swings"]["said"]   # the 15-minute wait back: watch it swing
    assert "keeps swinging" in st[-1]["verdict_said"]


def test_expand_is_offered_as_a_candidate_while_parts_are_left_out(proj):
    p = project(proj)
    R.new(p, "backlog", "backlog-low", reduce=True)
    rows = R.next_moves(p, "backlog")["rows"]
    assert rows[0]["id"] == "expand" and rows[0]["said"].startswith("put back the next part: limited")
    from ergostat.loopdesign.page import act
    got = act(p, "backlog", "make", {"id": "backlog|expand"}, "owner")
    assert got["said"].startswith("put back") and got["n"] == 1


def test_back_keeps_the_test_as_it_is_now_and_says_so(proj):
    p = project(proj)
    R.new(p, "t", "queue-short")
    R.step(p, "t", "tune", ["desk.gain=8"])
    R.step(p, "t", "dead-time", ["reviewer=15m"])
    with pytest.raises(DesignError, match="loop now"):
        R.back(p, "t", 1)                                   # step 1's loop is the loop now (only reality changed)
    R.step(p, "t", "tune", ["desk.gain=3"])
    got = R.back(p, "t", 1)
    import yaml
    d = yaml.safe_load(R.show(p, "t")["yaml"].split("\n", 1)[1])
    assert d["reality"] == {"reviewer": {"dead-time": "15m"}} and d["blocks"]["desk"]["gain"] == 8
    assert got["epoch"] == 2 and any("kept from now" in n and "dead-time" in n for n in got["notes"])
    with pytest.raises(DesignError):
        R.back(p, "t", got["n"])                            # the design now: nothing to go back to


def test_adopt_keeps_the_model_s_own_words(proj):
    p = project(proj)
    R.new(p, "t", "queue-short")
    R.step(p, "t", "tune", ["desk.gain=8"])
    out = R.adopt_print(p, "t")
    assert "gain: 8" in out
    assert "asks for more reviewing the further the queue is over 10" in out
    assert "the controller: Kp" not in out and "Take from queue" not in out


def test_adopt_prints_the_new_auxiliaries_parameters_and_changed_goals(proj):
    import yaml
    p = project(proj)
    R.new(p, "t", "queue-short")
    for op, args in (("add-integral", ["desk"]), ("add-cascade", []), ("add-sensor", ["arrivals", "mix=sum"])):
        R.step(p, "t", op, args)
    out = R.adopt_print(p, "t")
    got = yaml.safe_load(out)
    assert "served-rate" in got["auxiliaries"] and "queue-mixed" in got["auxiliaries"]
    assert got["goals"]["queue-short"]["auxiliary"] == "queue-mixed"
    assert "arrivals-ahead" in got["parameters"]
    assert "goal queue-short (now holds queue-mixed)" in out
    # pasted into the model, it compiles
    m = yaml.safe_load((proj / "ergostat.yaml").read_text())
    for k, v in got.items():
        m.setdefault(k, {}).update(v)
    (proj / "ergostat.yaml").write_text(yaml.safe_dump(m, sort_keys=False))
    from ergostat import spec as S
    spec, problems = S.read(proj / "ergostat.yaml", extremes=False)
    assert not [x for x in problems if x.level == "error"], [x.message for x in problems if x.level == "error"]


def test_a_block_that_decides_and_acts_stays_one_part(proj):
    (proj / "ergostat.yaml").write_text("""\
name: triage
stocks:
  backlog: {unit: items, initial: 2, sensor: {manual: true}, description: "items to file"}
flows:
  filed: {to: backlog, rate: 3, description: "items to file"}
  cleared: {from: backlog, description: "items filed"}
goals:
  backlog-low: {stock: backlog, hold: "<= 5", description: "at most 5"}
blocks:
  triage: {type: ai, goal: backlog-low, prompt: "File what you can.", out: flow.cleared, description: "decides and files"}
""")
    p = project(proj)
    with pytest.raises(DesignError, match="stand-in"):
        R.new(p, "t1", "backlog-low", reduce=True)
    R.new(p, "t2", "backlog-low", reduce=True, stand_in=True)
    import yaml
    d = yaml.safe_load(R.show(p, "t2")["yaml"].split("\n", 1)[1])
    assert "triage-stand-in" in d["stand-ins"] and d["blocks"]["triage"]["type"] == "ai"
    assert "triage-stand-in" not in R.adopt_print(p, "t2").split("left out")[0].split("\n", 2)[-1]


def test_the_cli_end_to_end(proj, capsys):
    d = str(proj)
    assert main(["-C", d, "loop-design", "new", "tonight", "--goal", "queue-short"]) == 0
    assert main(["-C", d, "loop-design", "next", "tonight"]) == 0
    assert "add-integral desk" in capsys.readouterr().out
    assert main(["-C", d, "loop-design", "step", "tonight", "tune", "desk.gain=8", "--why", "less offset"]) == 0
    assert main(["-C", d, "loop-design", "step", "tonight", "dead-time", "reviewer=15m"]) == 0
    assert main(["-C", d, "loop-design", "step", "tonight", "tune-simc"]) == 0
    assert main(["-C", d, "loop-design", "step", "tonight", "add-integral", "desk"]) == 0
    capsys.readouterr()
    assert main(["-C", d, "loop-design", "play", "tonight"]) == 0
    out = capsys.readouterr().out
    assert "step 4" in out and "why: less offset" in out and "the test got harder" in out
    assert main(["-C", d, "loop-design", "show", "tonight", "--json"]) == 0
    js = json.loads(capsys.readouterr().out)
    assert js["n"] == 4 and js["table"][0]["score"] == "missed"
    assert main(["-C", d, "loop-design", "adopt", "tonight", "--print"]) == 0
    out = capsys.readouterr().out
    assert "desk-i" in out and "reality" not in out.split("\n", 2)[2]
    assert main(["-C", d, "loop-design", "step", "tonight", "tune", "desk.gain=1", "--by", "nobody"]) == 2
    assert main(["-C", d, "loop-design", "list"]) == 0
    capsys.readouterr()
    assert main(["-C", d, "loop-design", "--json", "show", "tonight"]) == 0    # --json before the verb too
    assert json.loads(capsys.readouterr().out)["name"] == "tonight"
    assert main(["-C", d, "check"]) in (0, 1)              # the folder never breaks the model


def test_an_ai_designs_through_the_mcp_tools(proj, monkeypatch):
    s = Server(proj)

    def call(tool, **a):
        got = s.call(tool, a)
        assert not got.get("isError"), got
        t = got["content"][0]["text"]
        return json.loads(t) if t[:1] in "[{" else t
    call("loop_design_new", name="ai", goal="queue-short")
    nx = call("loop_design_next", name="ai")
    first = nx["rows"][0]
    got = call("loop_design_step", name="ai", move=first["move"], args=first["args"], why="the best candidate")
    assert got["by"] == "an undeclared agent (AI)"
    assert call("loop_design_show", name="ai")["steps"][-1]["rung"] == "ai"
    bad = s.call("loop_design_step", {"name": "ai", "move": "tune", "args": ["desk.gain=lots"]})
    assert bad.get("isError")
    assert "step 1" in call("loop_design_play", name="ai")
    assert not any(t["name"] == "loop_design_adopt" for t in __import__("ergostat.mcp", fromlist=["TOOLS"]).TOOLS)


def test_the_example_s_designer_designs_the_dead_time_task_through_mcp(proj):
    """examples/loop-design/AGENT.md's task as a scripted AI would make it (ai-design.sh runs a real one): the truth
    first, then design moves, each recorded as designer's, rung AI, and played back."""
    s = Server(proj)

    def call(tool, **a):
        got = s.call(tool, {**a, "by": "designer"})
        assert not got.get("isError"), got
        t = got["content"][0]["text"]
        return json.loads(t) if t[:1] in "[{" else t
    call("loop_design_new", name="ai-desk", goal="queue-short")
    assert call("loop_design_step", name="ai-desk", move="dead-time", args=["reviewer=15m"])["verdict"] == "harder"
    for move, args in (("add-integral", ["desk"]), ("add-cascade", []), ("add-feedforward", ["from=arrivals"])):
        got = call("loop_design_step", name="ai-desk", move=move, args=args, why=f"{move}: the brief's order")
        assert got["by"] == "designer (AI)"
    st = call("loop_design_show", name="ai-desk")["steps"]
    assert [x["rung"] for x in st] == ["ai"] * 5 and st[-1]["epoch"] == 2
    played = call("loop_design_play", name="ai-desk")
    assert "by designer (ai)" in played and "add-feedforward: the brief's order" in played
