"""Claude Code as a control system (docs/CLAUDE-CODE-LOOP.md): the objects a session holds and its process
(ergostat/claude_objects.py), read by the watcher (``--objects``), mined (claude_mine.py), and kept on track by its
hooks (claude_hook.py), on made-up sessions only (examples/claude-code-loop/sim: written by hand, no real session's
words), no AI."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ergostat import claude_hook as ch
from ergostat import claude_mine as cm
from ergostat import claude_objects as co
from ergostat import claude_watch as cw

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "claude-code-loop"
sys.path.insert(0, str(EXAMPLE / "sim"))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"ccl_{name}", EXAMPLE / "sim" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


play = _load("play")
session = _load("session")
install_hooks = _load("install_hooks")


def labelled(script) -> tuple[dict, list]:
    st = co.fresh()
    news = []
    for _, line in script.lines:
        co.label(line, st)
        news += st["news"]
        st["news"] = []
    return st, news


def phases(news) -> list[str]:
    return co.compress([d["phase"] for e, _, d in news if e == "process.moved"])


def test_a_good_session_orients_plans_edits_verifies_commits_and_is_done():
    st, news = labelled(play.good(0))
    assert phases(news) == ["orient", "plan", "edit", "verify", "plan", "commit", "done"]
    files = {i: e for e, i, _ in news if i.startswith("file/")}
    assert files["file/{owner}/src/export.py"] == "file.pushed"
    assert st["files"] == {"src/export.py": "pushed", "tests/test_export.py": "pushed"}
    assert co.outcome(st) == "committed" and co.reason(st) == ""
    assert ["commit.made", "commit/1a2b3c4"] in [[e, i] for e, i, _ in news]
    assert [e for e, i, _ in news if i.startswith("todo/")] == ["todo.opened", "todo.opened", "todo.done", "todo.done"]


def test_a_fix_loop_moves_its_file_failing_then_verified_then_committed():
    st, news = labelled(play.fix(0))
    assert phases(news) == ["orient", "verify", "fix", "verify", "fix", "verify", "commit", "done"]
    moves = [e for e, i, _ in news if i == "file/{owner}/src/parser.py"]
    assert moves == ["file.read", "file.edited", "file.failed", "file.edited", "file.verified", "file.committed"]
    assert st["fixes"] == 2 and co.outcome(st) == "committed"


def test_a_session_that_stops_with_edits_unverified_gave_up_and_says_what_is_open():
    st, news = labelled(play.giveup(0))
    assert phases(news)[-1] == "gave-up"
    assert co.outcome(st) == "unverified"
    why = co.reason(st)
    assert "2 files edited and not verified since (src/importer.py, src/cache.py)" in why
    co.ended(st)
    assert [i for e, i, _ in st["news"] if e == "file.abandoned"] == ["file/{owner}/src/importer.py",
                                                                      "file/{owner}/src/cache.py"]
    assert [d["outcome"] for e, _, d in st["news"] if e == "process.ended"] == ["unverified"]


def test_the_same_failure_over_and_over_is_spinning():
    st, news = labelled(play.spin(0))
    p = phases(news)
    assert "spinning" in p and p[-1] == "gave-up"
    assert co.outcome(st) == "failing"
    assert "still failing: `uv run pytest tests/test_upload.py`" in co.reason(st)


def test_a_doc_edited_needs_no_check_and_a_pass_of_the_runner_supersedes_its_narrower_failure():
    from transcript import Script
    s = Script("d0c00001-0000-0000-0000-000000000000").prompt("tidy")
    s.edit("README.md")
    s.bash("pytest tests/test_a.py", "1 failed", code=1).edit("src/a.py").bash("pytest", "40 passed")
    st, _ = labelled(s.say("done"))
    assert co.open_now(st)["unverified"] == [] and co.open_now(st)["failing"] == []
    assert st["phase"] == "done"


def test_the_watcher_names_the_objects_for_each_session_and_ends_them(tmp_path):
    root = tmp_path / "projects" / "demo"
    play.write(root, 0.0, 1.0, 1e9, 0)
    got = []
    t = [max(p.stat().st_mtime for p in root.glob("*.jsonl"))]
    w = cw.Watch(root, tmp_path / "w.json", 1e9, 200, 60.0, 30.0, now=lambda: t[0], emit=got.append, objects=True)
    w.look()
    items = {g["item"] for g in got}
    assert {"file/cc-600d0001/src/export.py", "test/cc-f1c00002/d5e9661e", "commit/3f2a9c1",
            "process/cc-9a7e0003", "todo/cc-600d0001/1"} <= items
    assert all("{" not in g["item"] for g in got)
    sess = [g["data"].get("session") for g in got if g["event"] == "file.edited"]
    assert set(sess) == {"session/cc-600d0001", "session/cc-f1c00002", "session/cc-9a7e0003",
                         "session/cc-5b1d0004"}
    got.clear()
    t[0] += 120                                      # quiet past --idle: each session ends, and says what it left
    w.look()
    ended = {g["item"]: g["data"]["outcome"] for g in got if g["event"] == "process.ended"}
    assert ended == {"process/cc-600d0001": "committed", "process/cc-f1c00002": "committed",
                     "process/cc-9a7e0003": "unverified", "process/cc-5b1d0004": "failing"}
    assert sorted(g["item"] for g in got if g["event"] == "file.abandoned") == [
        "file/cc-5b1d0004/src/upload.py", "file/cc-9a7e0003/src/cache.py", "file/cc-9a7e0003/src/importer.py"]
    got.clear()
    w.look()
    assert got == []


def test_the_miner_keeps_no_text_and_tells_good_from_gave_up(tmp_path):
    root = tmp_path / "projects" / "demo"
    play.write(root, 0.0, 1.0, 1e9, 0)
    out = tmp_path / "mined.json"
    assert cm.main(["--root", str(root), "--json", str(out)]) == 0
    text = out.read_text()
    for word in ("export", "parser", "importer", "upload", "src/", "pytest", "json flag"):
        assert word not in text
    s = json.loads(text)["sessions"]
    assert s["coding_episodes"] == 4
    by = s["by_outcome"]
    assert by["committed"]["episodes"] == 2 and by["unverified"]["episodes"] == 1 and by["failing"]["episodes"] == 1
    assert by["committed"]["ended_in"] == {"done": 2} and by["unverified"]["ended_in"] == {"gave-up": 1}


def _project(tmp_path, **params):
    model = tmp_path / "model.yaml"
    model.write_text((EXAMPLE / "ergostat.yaml").read_text())
    if params:
        import yaml
        spec = yaml.safe_load(model.read_text())
        spec["parameters"].update(params)
        model.write_text(yaml.safe_dump(spec))
    proj = tmp_path / "project"
    install_hooks.install(proj, model)
    return proj


def test_install_writes_only_the_projects_claude_folder_and_keeps_other_hooks(tmp_path):
    proj = tmp_path / "project"
    (proj / ".claude").mkdir(parents=True)
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
    (proj / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [mine]}, "model": "x"}))
    install_hooks.install(proj, EXAMPLE / "ergostat.yaml")
    install_hooks.install(proj, EXAMPLE / "ergostat.yaml")          # again: replaced, never doubled
    s = json.loads((proj / ".claude" / "settings.json").read_text())
    assert s["model"] == "x" and s["hooks"]["PreToolUse"][0] == mine and len(s["hooks"]["PreToolUse"]) == 2
    assert [len(s["hooks"][k]) for k in ("PostToolUse", "Stop", "SessionEnd")] == [1, 1, 1]
    cfg = json.loads((proj / ".claude" / "ergostat-loop.json").read_text())
    assert cfg["limits"] == {"calls_turn": 200, "phase": {"orient": 12, "fix": 40}}
    assert sorted(p.name for p in (proj / ".claude").iterdir()) == ["ergostat-loop.json", "settings.json"]
    with pytest.raises(SystemExit):
        install_hooks.install(Path.home() / ".claude" / "x", EXAMPLE / "ergostat.yaml")


def test_the_stop_hook_sends_a_session_back_with_what_is_open_and_then_lets_it_stop(tmp_path):
    proj = _project(tmp_path)
    log = session.reengaged(proj, tmp_path / "hooked", 0.0)
    assert log[0].startswith("re-engaged: stop 1 -> sent back: Not done yet: 1 file edited and not verified since "
                             "(src/dates.py): run the tests or checks that cover it")
    assert log[1] == "re-engaged: stop 2 -> let stop"
    ev = [json.loads(x) for x in (proj / ".claude" / "ergostat-events.jsonl").read_text().splitlines()]
    assert [e["event"] for e in ev if e["event"] == "process.reengaged"] == ["process.reengaged"]
    moves = [e["data"]["phase"] for e in ev if e["event"] == "process.moved"]
    assert co.compress(moves)[-4:] == ["gave-up", "verify", "fix", "verify"] or co.compress(moves)[-1] == "done"
    assert co.compress(moves)[-1] == "done"
    assert [e["event"] for e in ev if e["item"] == "file/cc-7e0e0005/src/dates.py"][-1] == "file.verified"
    assert [e["data"]["outcome"] for e in ev if e["event"] == "process.ended"] == ["verified"]


def test_the_pre_hook_refuses_a_call_past_the_phase_limit_and_says_why(tmp_path):
    proj = _project(tmp_path)
    log = session.limited(proj, tmp_path / "hooked", 0.0)
    assert log[0].startswith("limited: 12 calls ran, then refused: This would be call 13 in a row in the orient "
                             "phase; the limit is 12")
    assert log[1] == "limited: stop -> let stop"
    ev = [json.loads(x) for x in (proj / ".claude" / "ergostat-events.jsonl").read_text().splitlines()]
    assert [e["data"]["phase"] for e in ev if e["event"] == "process.refused"] == ["orient"]


def test_without_the_stop_limit_a_session_is_never_sent_back_more_than_reengage_most(tmp_path):
    proj = _project(tmp_path, **{"reengage-most": 1})
    c = session.Claude("0e0e0007-0000-0000-0000-000000000007", proj, tmp_path / "hooked", 0.0)
    c.s.prompt("change it")
    c.flush()
    c.edit("src/x.py")
    assert c.stop("done") is not None
    assert c.stop("still done") is None                 # sent back once (reengage-most: 1), then let stop


def test_a_hook_that_cannot_work_says_nothing_and_exits_0(tmp_path):
    p = subprocess.run([sys.executable, "-m", "ergostat.claude_hook", "stop", "--config", str(tmp_path / "none.json")],
                       input="not json", capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout == ""


def test_the_relay_prints_each_event_once(tmp_path):
    ev = tmp_path / "e.jsonl"
    ev.write_text('{"event": "a", "item": "x/1", "data": {}}\n{"event": "b"')
    out = subprocess.run([sys.executable, "-m", "ergostat.claude_hook", "relay", "--events", str(ev), "--once"],
                         capture_output=True, text=True).stdout
    assert out.splitlines() == ['{"event": "a", "item": "x/1", "data": {}}']
    with open(ev, "a") as f:
        f.write(', "item": "x/2", "data": {}}\n')
    out = subprocess.run([sys.executable, "-m", "ergostat.claude_hook", "relay", "--events", str(ev), "--once"],
                         capture_output=True, text=True).stdout
    assert out.splitlines() == ['{"event": "b", "item": "x/2", "data": {}}']
    assert ch.relay  # (the module's relay is what the daemon runs)


def test_the_example_passes_check_and_its_panels_answer_and_its_materializations_fold_the_objects(tmp_path):
    import time

    import yaml

    from ergostat import model as mdl
    from ergostat.modelquery.answer import answer
    from ergostat.spec import read
    from ergostat.store import Project
    from ergostat.web.server import Live
    spec, probs = read(EXAMPLE / "ergostat.yaml")
    assert [str(p) for p in probs if p.level == "error"] == []
    p = Project(mdl.load(EXAMPLE))
    root = tmp_path / "projects" / "demo"
    play.write(root, 0.0, 1.0, 1e9, 0)
    got = []
    t = [max(f.stat().st_mtime for f in root.glob("*.jsonl")) + 600]
    w = cw.Watch(root, tmp_path / "w.json", 1e9, 200, 60.0, 30.0, now=lambda: t[0], emit=got.append, objects=True)
    w.look()
    for g in got:
        p.events.add(g["event"], item=g["item"], source="watch", data=g["data"])
    now = time.time()
    doc = yaml.safe_load((EXAMPLE / "ergostat.yaml").read_text())
    rows = {}
    for panel in doc["dashboards"]["loop"]["panels"]:
        a = answer(Live(p), p, panel["query"]["model"], {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
        assert not a.get("error"), (panel["name"], a)
        rows[panel["name"]] = json.dumps(a)
    assert "process/cc-9a7e0003" in rows["Sessions"] and "unverified" in rows["Sessions"]
    assert "file/cc-9a7e0003/src/importer.py" in rows["Files held"] and "abandoned" in rows["Files held"]
    assert "file/cc-600d0001/src/export.py" in rows["Files held"]
    assert "commit/1a2b3c4" in rows["Commits"]


def test_the_pre_hook_refuses_past_calls_per_turn_and_a_new_prompt_starts_the_count_again(tmp_path):
    proj = _project(tmp_path, **{"calls-per-turn": 3, "orient-calls": 100})
    c = session.Claude("0e0e0008-0000-0000-0000-000000000008", proj, tmp_path / "hooked", 0.0)
    c.s.prompt("look around")
    c.flush()
    assert [c.read(f"a{k}.py") for k in range(4)] == [True, True, True, False]
    assert "This would be tool call 4 since the owner's last message; the limit is 3" in c.refused
    c.s.prompt("and again")
    c.flush()
    assert c.read("b.py") is True
