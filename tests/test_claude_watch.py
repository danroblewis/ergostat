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
    # one word for how each ended, whoever said it (a meta, a workflow's journal, its agent's state)
    assert ran[f"{S}-a666666666"]["outcome"] == "finished"
    assert ran[f"{S}-wf-b1d0e5a7"]["outcome"] == "finished"
    wf_cost = ran[f"{S}-wf-b1d0e5a7"]["cost_usd"]       # a workflow's spend: its agents'
    assert wf_cost == pytest.approx(sum(ran[f"{S}-a{d * 9}"]["cost_usd"] for d in "567"), abs=1e-3)
    assert start[f"{S}-a333333333"]["model"] == "claude-haiku-5-5"   # its meta says inherit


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
    # a watched session's transcript says it is watched, its turns and last words, never that it said nothing
    tr = answer(Live(p), p, f"all | item {S}-a222222222 | items | events | as transcript", {}, now - 3600, now + 5, 60,
                time.monotonic() + 20, False)
    seen = tr["session"]["observed"]
    assert seen["observed_as"] == "subagent" and seen["turns"] == 4
    assert seen["said"] == "Review the proposal's costs: two findings, both small."


def test_tokens_are_sent_as_news_so_the_session_materialization_sums_them_right(tmp_path):
    """The session materialization sums tokens_in and tokens_out: progress and ran carry what is new, never the total again."""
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


def _line(**kw) -> str:
    return json.dumps(kw) + "\n"


def test_a_workflow_watched_while_it_runs_has_its_agents_under_it(tmp_path):
    """Claude Code writes a workflow's journal only when it ends: until then its agents' folder makes the workflow
    item, its agents under it from their first look; the journal, when it comes, corrects its name, phases and each
    agent's phase and label, and its turns and cost are its agents'."""
    root = tmp_path / "P"
    run = root / "s1" / "subagents" / "workflows" / "wf_abc"
    run.mkdir(parents=True)
    (root / "s1.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "go"}))
    (run / "agent-a1234567890.meta.json").write_text(json.dumps(
        {"agentType": "workflow", "description": "part one", "spawnDepth": 1, "model": "claude-opus-5-5"}))
    (run / "agent-a1234567890.jsonl").write_text(_line(
        type="assistant", timestamp="2026-12-04T10:00:05Z",
        message={"id": "m1", "model": "claude-opus-5-5", "content": [{"type": "text", "text": "done"}],
                 "usage": {"input_tokens": 5, "output_tokens": 1000}}))
    clock = Clock()
    w, got = watch(root, tmp_path, clock)
    w.look()
    first = {g["item"]: g["data"] for g in got if g["event"] == "session.started"}
    wf, agent = "session/cc-s1-wf-abc", "session/cc-s1-a123456789"
    assert first[wf]["observed_as"] == "workflow" and first[wf]["parent"] == ["session/cc-s1"]
    assert first[agent]["parent"] == [wf] and first[agent]["depth"] == 2
    (root / "s1" / "workflows").mkdir()
    (root / "s1" / "workflows" / "wf_abc.json").write_text(json.dumps(
        {"runId": "wf_abc", "workflowName": "wfname", "status": "completed", "phases": [{"title": "A"}],
         "workflowProgress": [{"type": "workflow_agent", "agentId": "a1234567890", "state": "done",
                               "phaseTitle": "A", "label": "one"}]}))
    del got[:]
    w.look()
    p = Project(mdl.load(EXAMPLE))
    for g in [{"event": "session.started", "item": i, "data": d} for i, d in first.items()] + got:
        p.events.add(g["event"], item=g["item"], source="watch", data=g["data"])
    now = time.time()
    rows = answer(Live(p), p, "all | materialization session | items | show id, parent, workflow, phase, label, outcome, "
                              "cost_usd, state | as table", {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
    got_rows = {r[0]: r[1:] for r in rows["rows"]}
    assert got_rows[wf][:2] == ["session/cc-s1", "wfname"] and got_rows[wf][4] == "finished"
    assert got_rows[wf][5] > 0 and got_rows[wf][5] == got_rows[agent][5]     # the workflow's cost: its agents'
    assert got_rows[agent][:5] == [wf, "wfname", "A", "one", "finished"]
    sub = answer(Live(p), p, f"all | item {wf} | items | follow subagents | show id | as table", {}, now - 3600, now + 5,
                 60, time.monotonic() + 20, False)
    assert [r[0] for r in sub["rows"]] == [agent]
    # (the parent said once: no parent_id beside it; a count and a where by the relation read the one id it holds)
    assert all("parent_id" not in g["data"] for g in got) and "parent_id" not in first[agent]
    by = answer(Live(p), p, "all | materialization session | items | where parent = 'session/cc-s1' | count by parent "
                            "| as table", {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
    assert by["rows"] == [["session/cc-s1", 1]]


def test_a_first_time_read_late_and_an_inherited_model_are_corrected(tmp_path):
    """A session's first line has no time: its started_at is corrected once a line with one is read; a subagent's
    meta that says its model is inherit is given the model its transcript names; stoppedByUser is stopped."""
    root = tmp_path / "P"
    sub = root / "s2" / "subagents"
    sub.mkdir(parents=True)
    (root / "s2.jsonl").write_text(_line(type="ai-title", aiTitle="A title"))
    (sub / "agent-b1234567890.meta.json").write_text(json.dumps(
        {"agentType": "general-purpose", "description": "look", "spawnDepth": 1, "model": "inherit",
         "stoppedByUser": True}))
    (sub / "agent-b1234567890.jsonl").write_text(_line(
        type="assistant", timestamp="2026-12-04T10:00:05Z",
        message={"id": "m1", "model": "claude-haiku-5-5", "content": [{"type": "text", "text": "ok"}],
                 "usage": {"input_tokens": 5, "output_tokens": 10}}))
    w, got = watch(root, tmp_path)
    w.look()
    with open(root / "s2.jsonl", "a") as f:
        f.write(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "go"}))
    w.look()
    s = [g for g in got if g["item"] == "session/cc-s2"]
    assert s[-1]["event"] == "session.progress" and s[-1]["data"]["started_at"] == cw._epoch("2026-12-04T10:00:00Z")
    a = [g["data"] for g in got if g["item"] == "session/cc-s2-b123456789"]
    assert a[0]["model"] == "claude-haiku-5-5" and a[-1]["outcome"] == "stopped"


# ---- formats met on a real machine's folder (2026-12-04, round 3), each reproduced by hand: no real session's words

def _asst(t: str, mid: str, text: str = "ok", out: int = 100, model: str = "claude-sonnet-5-5") -> str:
    return _line(type="assistant", timestamp=t, message={"id": mid, "model": model, "content": [{"type": "text",
                 "text": text}], "usage": {"input_tokens": 5, "output_tokens": out}})


def test_a_workflow_agent_sent_to_the_background_is_one_item_of_both_files(tmp_path):
    """A workflow's agent sent to the background goes on under ``subagents/`` with the same id (its first part under
    ``subagents/workflows/<run>/``): one item, never a second start with nothing in it; its turns and tokens both
    files'; its description and phase the workflow's meta; finished when the later meta says so."""
    root = tmp_path / "P"
    run = root / "s3" / "subagents" / "workflows" / "wf_def"
    run.mkdir(parents=True)
    (root / "s3.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "go"}))
    (run / "agent-c1234567890.meta.json").write_text(json.dumps(
        {"agentType": "general-purpose", "description": "build the parser", "spawnDepth": 1, "model": "opus",
         "workflowPhase": "Build"}))
    (run / "agent-c1234567890.jsonl").write_text(_asst("2026-12-04T10:00:05Z", "m1", out=300)
                                                 + _asst("2026-12-04T10:01:00Z", "m2", out=200))
    top = root / "s3" / "subagents"
    (top / "agent-c1234567890.meta.json").write_text(json.dumps(
        {"agentType": "general-purpose", "spawnDepth": 1, "requestShape": "background", "finished": True}))
    (top / "agent-c1234567890.jsonl").write_text(_asst("2026-12-04T10:02:00Z", "m3", "all built", out=50))
    w, got = watch(root, tmp_path)
    w.look()
    mine = [g for g in got if g["item"] == "session/cc-s3-c123456789"]
    assert [g["event"] for g in mine] == ["session.started", "session.ran"]
    st, ran = mine[0]["data"], mine[1]["data"]
    assert st["description"] == "build the parser" and st["phase"] == "Build" and st["files"] == 2
    assert st["parent"] == ["session/cc-s3-wf-def"]
    assert ran["turns"] == 3 and ran["tokens_out"] == 550 and ran["outcome"] == "finished"
    assert ran["said"] == "all built" and ran["seconds"] == 115.0


def test_a_running_workflows_live_journal_names_its_agents_and_says_who_finished(tmp_path):
    """While a workflow runs, Claude Code writes ``subagents/workflows/<run>/journal.jsonl`` (``launched``, then a
    ``started`` line per agent with its label and phase, a ``result`` line when it returns): its agents are labelled
    and phased from it, and one with a result has finished."""
    root = tmp_path / "P"
    run = root / "s4" / "subagents" / "workflows" / "wf_live"
    run.mkdir(parents=True)
    (root / "s4.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "go"}))
    for aid in ("d1234567890", "e1234567890"):
        (run / f"agent-{aid}.meta.json").write_text(json.dumps({"agentType": "workflow", "spawnDepth": 1}))
        (run / f"agent-{aid}.jsonl").write_text(_asst("2026-12-04T10:00:05Z", f"m-{aid}"))
    (run / "journal.jsonl").write_text(
        _line(type="launched")
        + _line(type="started", key="k1", agentId="d1234567890", label="triage r1", phase="Review")
        + _line(type="started", key="k2", agentId="e1234567890", label="fix r1", phase="Fix")
        + _line(type="result", key="k1", agentId="d1234567890", result="(its words)", toolsUsed=[], sessionId="s4"))
    w, got = watch(root, tmp_path)
    w.look()
    first = {g["item"]: g["data"] for g in got if g["event"] == "session.started"}
    d, e = first["session/cc-s4-d123456789"], first["session/cc-s4-e123456789"]
    assert (d["label"], d["phase"], e["label"], e["phase"]) == ("triage r1", "Review", "fix r1", "Fix")
    assert first["session/cc-s4-wf-live"]["agents"] == 2
    ran = {g["item"] for g in got if g["event"] == "session.ran"}
    assert "session/cc-s4-d123456789" in ran and "session/cc-s4-e123456789" not in ran
    assert "(its words)" not in json.dumps(got)        # what an agent returned stays in the journal


def test_derived_resumed_compacted_and_titled_sessions(tmp_path):
    """``derived-from`` (a ``claude -p`` started by another session's subprocess: its child; a resume or a compaction
    into a new id: said, not made a parent), ``continued-in``, ``custom-title`` and ``agent-name`` lines, and a
    compaction (its boundary counted; its summary never taken for the session's prompt)."""
    root = tmp_path / "P"
    root.mkdir()
    (root / "aaaa0001.jsonl").write_text(
        _line(type="user", timestamp="2026-12-04T09:00:00Z", message={"content": "plan the release"})
        + _asst("2026-12-04T09:00:05Z", "m1")
        + _line(type="continued-in", timestamp="2026-12-04T09:10:00Z", sessionId="aaaa0001",
                continuedInSessionId="bbbb0002"))
    (root / "bbbb0002.jsonl").write_text(
        _line(type="derived-from", v=1, sessionId="bbbb0002",
              sessions=[{"type": "claude_code_session", "id": "aaaa0001", "via": "compact", "started": "x"}])
        + _line(type="user", timestamp="2026-12-04T09:10:01Z", isCompactSummary=True, isVisibleInTranscriptOnly=True,
                message={"content": "This session is being continued from a previous conversation ..."})
        + _line(type="user", timestamp="2026-12-04T09:10:02Z", message={"content": "go on with the release"})
        + _asst("2026-12-04T09:10:05Z", "m2")
        + _line(type="system", subtype="compact_boundary", timestamp="2026-12-04T09:20:00Z")
        + _line(type="custom-title", customTitle="Release 1.4", sessionId="bbbb0002")
        + _line(type="agent-name", agentName="release-lead", sessionId="bbbb0002"))
    (root / "cccc0003.jsonl").write_text(
        _line(type="derived-from", v=1, sessionId="cccc0003",
              sessions=[{"type": "claude_code_session", "id": "bbbb0002", "via": "subprocess", "started": "x"}])
        + _line(type="user", timestamp="2026-12-04T09:15:00Z", message={"content": "check the notes"})
        + _asst("2026-12-04T09:15:05Z", "m3"))
    w, got = watch(root, tmp_path)
    w.look()
    first = {g["item"]: g["data"] for g in got if g["event"] == "session.started"}
    a, b, c = first["session/cc-aaaa0001"], first["session/cc-bbbb0002"], first["session/cc-cccc0003"]
    assert a["continued_in"] == "session/cc-bbbb0002" and "parent" not in a
    assert (b["derived_from"], b["derived_via"]) == ("session/cc-aaaa0001", "compact") and "parent" not in b
    assert b["title"] == "Release 1.4" and b["agent_name"] == "release-lead" and b["compactions"] == 1
    assert b["prompt"] == "go on with the release"
    assert (c["derived_via"], c["parent"]) == ("subprocess", ["session/cc-bbbb0002"]) and "parent_id" not in c


def test_a_session_ergostat_started_is_not_recorded_again_and_its_subagents_are_under_it(tmp_path):
    """ergostat names each session it starts before it starts (sessionlog.Kept → ``claude-sessions.jsonl`` in its
    state folder): the watcher records nothing for it, and its subagents' parent is ergostat's own item."""
    from ergostat import sessionlog
    state = tmp_path / "state"
    state.mkdir()
    sid = "f0f0f0f0-0000-4000-8000-000000000001"
    sessionlog.own(state, sid, "session/desk-login-f0f0f0f0")
    root = tmp_path / "P"
    sub = root / sid / "subagents"
    sub.mkdir(parents=True)
    (root / f"{sid}.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "x"})
                                       + _asst("2026-12-04T10:00:05Z", "m1"))
    (sub / "agent-f1234567890.meta.json").write_text(json.dumps({"agentType": "Explore", "spawnDepth": 1,
                                                                 "finished": True}))
    (sub / "agent-f1234567890.jsonl").write_text(_asst("2026-12-04T10:00:07Z", "m2"))
    got: list = []
    w = cw.Watch(root, tmp_path / "w.json", 86400.0, 200, 600.0, 60.0, now=time.time, emit=got.append,
                 own=state / sessionlog.OWN)
    w.look()
    items = {g["item"] for g in got}
    assert not [i for i in items if i == f"session/cc-{sid[:8]}"]
    assert got[0]["data"]["parent"] == ["session/desk-login-f0f0f0f0"]
    assert cw.OWN == sessionlog.OWN


def test_transcripts_copies_each_file_as_it_grows_and_names_it(tmp_path):
    """``--transcripts DIR``: each watched file's complete lines copied to ``DIR/<item>.jsonl`` as it grows, never
    again from the start, and the item's ``transcript`` names the copy; without it nothing is copied."""
    root = tmp_path / "P"
    root.mkdir()
    f = root / "abcd0001.jsonl"
    f.write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "x"}))
    dest = tmp_path / "copies"
    got: list = []
    w = cw.Watch(root, tmp_path / "w.json", 86400.0, 200, 600.0, 60.0, now=time.time, emit=got.append,
                 transcripts=dest)
    w.look()
    copy = dest / "cc-abcd0001.jsonl"
    assert got[0]["data"]["transcript"] == f"file:{copy.resolve()}"
    assert copy.read_text() == f.read_text()
    with open(f, "a") as fh:
        fh.write(_asst("2026-12-04T10:00:05Z", "m1") + '{"partial": ')
    w.look()
    assert copy.read_text().count("\n") == 2 and "partial" not in copy.read_text()


def test_a_session_compacted_or_resumed_under_its_own_id_is_derived_from_nothing(tmp_path):
    """A real ``derived-from`` line may name the session's own id (compacted or resumed in place): no ``derived_from``
    pointing at itself."""
    root = tmp_path / "P"
    root.mkdir()
    (root / "dddd0004.jsonl").write_text(
        _line(type="derived-from", v=1, sessionId="dddd0004",
              sessions=[{"type": "claude_code_session", "id": "dddd0004", "via": "compact", "started": "x"}])
        + _line(type="user", timestamp="2026-12-04T09:00:00Z", message={"content": "go on"})
        + _asst("2026-12-04T09:00:05Z", "m1"))
    w, got = watch(root, tmp_path)
    w.look()
    d = next(g["data"] for g in got if g["event"] == "session.started")
    assert "derived_from" not in d and "derived_via" not in d


def test_another_models_sessions_on_this_machine_are_not_recorded_nor_their_subagents(tmp_path, monkeypatch):
    """Each session any model starts is also listed in ``$ERGOSTAT_HOME/claude-sessions.jsonl``: a watcher in another
    model (its own state folder's list empty) records neither it nor its subagents."""
    from ergostat import sessionlog
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ERGOSTAT_HOME", str(home))
    other_state = tmp_path / "other-state"
    other_state.mkdir()
    sid = "e0e0e0e0-0000-4000-8000-000000000002"
    sessionlog.own(other_state, sid, "session/designer-goal-q-e0e0e0e0")
    assert sid in (home / sessionlog.OWN).read_text()
    root = tmp_path / "P"
    sub = root / sid / "subagents"
    sub.mkdir(parents=True)
    (root / f"{sid}.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "x"})
                                       + _asst("2026-12-04T10:00:05Z", "m1"))
    (sub / "agent-e1234567890.meta.json").write_text(json.dumps({"agentType": "Explore", "finished": True}))
    (sub / "agent-e1234567890.jsonl").write_text(_asst("2026-12-04T10:00:07Z", "m2"))
    (root / "abcd0005.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z",
                                               message={"content": "mine"}))
    mine = tmp_path / "my-state"
    mine.mkdir()
    got: list = []
    w = cw.Watch(root, tmp_path / "w.json", 86400.0, 200, 600.0, 60.0, now=time.time, emit=got.append,
                 own=mine / sessionlog.OWN, others=[home / sessionlog.OWN])
    w.look()
    assert {g["item"] for g in got} == {"session/cc-abcd0005"}


def test_transcripts_state_run_by_hand_is_beside_the_state_file(tmp_path, monkeypatch):
    """``--transcripts state`` with no daemon's state folder: ``sessions/`` beside ``--state``, never ``./state``."""
    monkeypatch.delenv("ERGOSTAT_STATE_DIR", raising=False)
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "P"
    root.mkdir()
    (root / "abcd0006.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z",
                                               message={"content": "x"}))
    st = tmp_path / "w" / "watch.json"
    cw.main(["--root", str(root), "--state", str(st), "--once", "--transcripts", "state"])
    assert (tmp_path / "w" / "sessions" / "cc-abcd0006.jsonl").exists()
    assert not (tmp_path / "state").exists()


def test_a_models_sessions_listed_only_in_its_state_folder_under_the_home_are_not_recorded(tmp_path):
    """Sessions started before the home's list was kept are in each model's state folder only
    (``$ERGOSTAT_HOME/<model>/claude-sessions.jsonl``): the watcher reads those too."""
    home = tmp_path / "home"
    (home / "desk-1234").mkdir(parents=True)
    sid = "c0c0c0c0-0000-4000-8000-000000000003"
    (home / "desk-1234" / cw.OWN).write_text(json.dumps({"sid": sid, "item": "session/desk-c0c0c0c0"}) + "\n")
    root = tmp_path / "P"
    root.mkdir()
    (root / f"{sid}.jsonl").write_text(_line(type="user", timestamp="2026-12-04T10:00:00Z", message={"content": "x"}))
    got: list = []
    w = cw.Watch(root, tmp_path / "w.json", 86400.0, 200, 600.0, 60.0, now=time.time, emit=got.append, home=home)
    w.look()
    assert got == []
