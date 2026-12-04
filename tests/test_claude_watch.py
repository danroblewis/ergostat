"""The Claude Code watcher (ergostat/claude_watch.py, docs/proposals/claude-code-watch.md), on a made-up project folder
(examples/claude-code-watch/sim/play.py: written by hand, no real session's words), no AI."""

import importlib.util
import json
import time
from pathlib import Path

import pytest
import yaml

from ergostat import claude_watch as cw
from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "claude-code-watch"
spec_ = importlib.util.spec_from_file_location("ccw_play", EXAMPLE / "sim" / "play.py")
play = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(play)
S = "session/cc-5e551011"


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


def watch(root: Path, tmp: Path, clock=None, **kw) -> tuple[cw.Watch, list]:
    got: list = []
    args = {"since": 86400.0, "most": 200, "idle": 600.0, "progress": 60.0, **kw}
    w = cw.Watch(root, tmp / "watch.json", args["since"], args["most"], args["idle"], args["progress"],
                 kw.get("all_", False), now=clock or time.time, emit=got.append)
    return w, got


def by_item(lines: list) -> dict:
    out: dict = {}
    for line in lines:
        out.setdefault(line["item"], []).append(line)
    return out


@pytest.fixture
def demo(tmp_path):
    root = tmp_path / "projects" / "demo"
    play.write(root, 1e9, 0)
    return root


def test_the_tree_sessions_subagents_and_a_workflow(demo, tmp_path):
    w, got = watch(demo, tmp_path)
    w.look()
    items = by_item(got)
    start = {i: ls[0]["data"] for i, ls in items.items()}
    assert start[S]["observed_as"] == "claude-code" and start[S]["title"] == "Review the proposal and build it"
    assert all(d["how"] == "observed" and d["agent_kind"] for d in start.values())
    reviewers = [f"{S}-a111111111", f"{S}-a222222222", f"{S}-a333333333"]
    for r in reviewers:
        assert start[r]["parent"] == [S] and start[r]["depth"] == 1 and start[r]["observed_as"] == "subagent"
    checker = start[f"{S}-a444444444"]                 # depth 2: its parent the reviewer that spawned it
    assert checker["parent"] == [f"{S}-a222222222"] and checker["depth"] == 2
    assert checker["prompt"] == "Check each number in the cost table against the prices."
    wf = start[f"{S}-wf-b1d0e5a7"]
    assert (wf["observed_as"], wf["workflow"], wf["phases"], wf["parent"]) == (
        "workflow", "build-pipeline", ["Wave A: plan", "Wave B: build"], [S])
    agent = start[f"{S}-a666666666"]
    assert agent["parent"] == [f"{S}-wf-b1d0e5a7"] and agent["phase"] == "Wave B: build"
    assert agent["label"] == "build-parser" and agent["depth"] == 2
    # finished ones ran, priced; the unfinished reviewer and the session still run
    ran = {i: ls[-1]["data"] for i, ls in items.items() if ls[-1]["event"] == "session.ran"}
    assert set(ran) == {reviewers[0], reviewers[1], f"{S}-a444444444", f"{S}-wf-b1d0e5a7", f"{S}-a555555555",
                        f"{S}-a666666666", f"{S}-a777777777"}
    r1 = ran[reviewers[0]]
    assert r1["turns"] == 4 and r1["tokens_out"] == 3 * 400 + 900 and r1["cost_usd"] > 0
    assert r1["outcome"] == "finished" and r1["said"] == "Review the proposal's words: two findings, both small."
    assert r1["seconds"] == 120.0 and isinstance(r1["ended_at"], float)
    assert ran[f"{S}-a666666666"]["outcome"] == "done"
    assert ran[f"{S}-wf-b1d0e5a7"]["outcome"] == "completed"


def test_read_again_records_nothing_new(demo, tmp_path):
    w, got = watch(demo, tmp_path)
    w.look()
    n = len(got)
    w2, got2 = watch(demo, tmp_path)                   # (a restarted watcher: its place kept in its state file)
    w2.look()
    assert n > 0 and got2 == []


def test_a_grown_file_adds_its_lines_only(tmp_path):
    root = tmp_path / "projects" / "demo"
    done = play.write(root, 100, 0)                    # the first 100 seconds: reviewers started, none finished
    w, got = watch(root, tmp_path, progress=0.0)
    w.look()
    assert not [g for g in got if g["event"] == "session.ran"]
    play.write(root, 1e9, done)
    got.clear()
    w.look()
    r1 = by_item(got)[f"{S}-a111111111"]
    assert [g["event"] for g in r1] == ["session.ran"]
    assert r1[-1]["data"]["turns"] == 4                # each message counted once, never again from the start


def test_quiet_past_idle_ends_and_growing_again_starts_again(demo, tmp_path):
    clock = Clock()
    w, got = watch(demo, tmp_path, clock=clock, idle=120.0)
    w.look()
    clock.t += 300
    got.clear()
    w.look()
    ended = {g["item"]: g["data"] for g in got if g["event"] == "session.ran"}
    assert ended[f"{S}-a333333333"]["outcome"] == "idle"            # the reviewer that never finished
    assert ended[S]["outcome"] == "idle" and ended[S]["turns"] == 3
    with open(demo / f"{play.SID}.jsonl", "a") as f:                   # the owner types again
        f.write(json.dumps(play.said(500, 4, "And one more thing.")) + "\n")
    got.clear()
    clock.t = time.time()
    w.look()
    assert [(g["item"], g["event"], g["data"].get("how")) for g in got] == [(S, "session.started", "again")]


def test_no_transcript_is_copied(demo, tmp_path):
    w, got = watch(demo, tmp_path)
    w.look()
    words = json.dumps(got)
    assert "Reading part" not in words                 # what a subagent said along the way stays in its file
    for g in got:
        assert not set(g["data"]) & {"messages", "tool_calls", "tool_results", "thinking"}
        for k in ("prompt", "said", "description"):
            assert len(g["data"].get(k) or "") <= cw.HEAD + 1


def test_the_whole_projects_folder_is_refused_unless_all(demo, tmp_path):
    w, _ = watch(demo.parent, tmp_path)
    with pytest.raises(SystemExit, match="whole projects folder"):
        w.look()
    w, got = watch(demo.parent, tmp_path, all_=True)
    w.look()
    assert any(g["item"] == S for g in got)


def test_most_keeps_the_newest_sessions(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    for n in range(3):
        f = root / f"0000000{n}-0000-0000-0000-000000000000.jsonl"
        f.write_text(json.dumps(play.user(1, f"hello {n}")) + "\n")
        t = time.time() - 100 + n * 10
        import os
        os.utime(f, (t, t))
    w, got = watch(root, tmp_path, most=2)
    w.look()
    assert sorted(g["item"] for g in got) == ["session/cc-00000001", "session/cc-00000002"]


def test_a_root_not_there_yet_is_waited_for(tmp_path):
    w, got = watch(tmp_path / "nothing-yet", tmp_path)
    assert w.look() == 0 and got == []


def test_the_example_passes_check_and_its_panels_answer(demo, tmp_path):
    spec, probs = read(EXAMPLE / "ergostat.yaml")
    assert [str(p) for p in probs if p.level == "error"] == []
    assert "claude_watch" in spec.blocks["watch"].params["daemon"] or spec.daemons
    p = Project(mdl.load(EXAMPLE))
    w, got = watch(demo, tmp_path)
    w.look()
    for g in got:
        p.events.add(g["event"], item=g["item"], source="watch", data=g["data"])
    doc = yaml.safe_load((EXAMPLE / "ergostat.yaml").read_text())
    now = time.time()
    rows = {}
    for panel in doc["dashboards"]["subagents"]["panels"]:
        got_ = answer(Live(p), p, panel["query"]["model"], {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
        assert not got_.get("error"), (panel["name"], got_)
        rows[panel["name"]] = got_
    # the parent relation is written: a session's subagents, followed from it
    sub = answer(Live(p), p, f"all | item {S} | items | follow subagents | show id | as table", {}, now - 3600, now + 5, 60,
                 time.monotonic() + 20, False)
    assert not sub.get("error"), sub
    assert f"{S}-a111111111" in json.dumps(sub) and f"{S}-wf-b1d0e5a7" in json.dumps(sub)


def test_tokens_are_sent_as_news_so_the_session_projection_sums_them_right(tmp_path):
    """The session projection sums tokens_in and tokens_out: progress and ran carry what is new, never the total again."""
    root = tmp_path / "projects" / "demo"
    done = play.write(root, 40, 0)
    w, got = watch(root, tmp_path, progress=0.0)
    w.look()
    for upto in (100, 1e9):
        done = play.write(root, upto, done)
        w.look()
    r1 = [g["data"] for g in got if g["item"] == f"{S}-a111111111"]
    assert sum(d.get("tokens_out") or 0 for d in r1) == 3 * 400 + 900
    assert r1[-1]["turns"] == 4
