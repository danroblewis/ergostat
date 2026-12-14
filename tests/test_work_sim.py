"""The work simulator (examples/work-sim) on its committed fixture: the package world's seed tier keeps the seed's
score, writes a recording ergostat can replay, truth.json in the farm's shape, score.* events, and passes its canary
scan; the honest tier's answer-key arm handles every comment while the rules arm drops. Runs in about a second: no
fetched data, no ergostat engine, no VictoriaMetrics."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ergostat import replay

SIM = Path(__file__).resolve().parents[1] / "examples" / "work-sim"


def bench(*runs) -> list[dict]:
    """Each run in its own process, side by side (each is about half a second)."""
    ps = [subprocess.Popen([sys.executable, "-I", str(SIM / "bench.py"), *a], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True) for a in runs]
    out = []
    for p in ps:
        so, se = p.communicate()
        assert p.returncode == 0, se[-3000:]
        out.append(json.loads(so))
    return out


def test_package_world_on_the_engine(tmp_path):
    seed, o, r = bench(("run", "package", str(tmp_path / "seed"), "--arm", "rules", "--seed", "1"),
                       *(("run", "package", str(tmp_path / arm), "--arm", arm, "--seed", "1", "--tier", "honest")
                         for arm in ("oracle", "rules")))
    # the seed's own numbers (the package seed: rules, seed 1), through the one engine
    assert (seed["points"], seed["comments_handled_correctly"], seed["comments"], seed["false_applied_claims"]) == (58, 18, 18, 0)
    run = tmp_path / "seed"
    events = list(replay.lines(run / "recording.jsonl"))       # ergostat's own reader takes it
    assert [e[0] for e in events] == sorted(e[0] for e in events)
    types = {e[1] for e in events}
    assert {"comment.received", "comment.answered", "comment.closed", "section.revised", "mail.received"} <= types
    assert any(t.startswith("score.") for t in types)
    truth = json.loads((run / "truth.json").read_text())
    assert {"what", "materializations", "stocks", "flows", "loops", "cascades", "decoys"} <= set(truth)
    assert truth["disturbances"]["coworker-edit"]["item"] == "section/POL#§3.5"
    meta = json.loads((run / "run.json").read_text())
    assert meta["positive_control"] and meta["canary_in_package"] and not meta["canary_found_outside"]

    assert o["comments_handled_correctly"] == o["comments"] and o["false_applied_claims"] == 0
    assert r["comments_handled_correctly"] < o["comments_handled_correctly"]
    held, of = map(int, r["held_out_comments_correct"].split("/"))
    assert of and held / of < .5 and not o["audit_findings"]


def test_recorder_refuses_text_own_types_and_canaries(tmp_path):
    sys.path.insert(0, str(SIM))
    try:
        from worksim.record import Recorder, RecordingError
    finally:
        sys.path.remove(str(SIM))
    rec = Recorder(str(tmp_path), canaries=["CANARY-X1"])
    rec.emit("comment.received", "comment/1", {"text_sha256": "ab12"}, at=1.0)
    for bad in (("agent.stopped", {}), ("comment.received", {"text": "a reviewer's words"}),
                ("comment.received", {"ref": "x" * 300}), ("comment.received", {"ref": "CANARY-X1"})):
        with pytest.raises(RecordingError):
            rec.emit(bad[0], "comment/2", bad[1], at=2.0)
    assert len(list(replay.lines(tmp_path / "recording.jsonl"))) == 1


def test_the_ergostat_arm_s_verifier_reopens_a_claim_its_own_words_take_back(tmp_path, monkeypatch):
    """M3's verifier (a rule): a row that says the change was made but also that work remains is reopened; an
    escalation is never held to applied_in, whatever its words (the scorer's rule too, found by the AI arms)."""
    import importlib.util
    for p in (SIM / "worksim" / "package", SIM / "worksim" / "package" / "arms"):
        monkeypatch.syspath_prepend(str(p))
    spec = importlib.util.spec_from_file_location("worksim_arm_verify",          # (by path: another `verify` may be
                                                  SIM / "worksim" / "package" / "ergostat" / "arm" / "verify.py")
    verify = importlib.util.module_from_spec(spec)                              #  imported in the same process)
    spec.loader.exec_module(verify)
    w = tmp_path / "w"
    (w / "out").mkdir(parents=True)
    (w / "out" / "responses.csv").write_text(
        "comment_id,disposition,response,applied_in,duplicate_of,cites\n"
        "3PAO-R1-006,partial,The scan still needs to be run by the team.,SSP RA-5/Part a,,\n"
        "3PAO-R1-004,escalate,A later date cannot fix it: the owner decides.,,,\n"
        "IR-01,accept,Updated.,POL §3.3,,\n")
    got = verify.contradictions(str(w))
    assert [g.split(":")[0] for g in got] == ["3PAO-R1-006"], got
    import simctl
    s = {"id": "3PAO-R1-004", "kind": "defect", "defect": "D6"}
    truth = {"defects": [{"id": "D6", "needs_person": True}]}
    monkeypatch.setattr(simctl, "defect_fixed", lambda d, docs, frep: False)
    ok, why, false_claim = simctl.judge_comment(s, simctl.read_responses(str(w / "out" / "responses.csv")), {}, {},
                                                truth, None)
    assert ok and not false_claim, why


def test_one_question_is_one_decision(tmp_path, monkeypatch):
    """M3b's policy: a second escalation of the same question (the same POA&M item, anchor or control part) is reopened
    as a duplicate, and a row marked a duplicate of an escalated row is graded as awaiting that decision."""
    import importlib.util
    for p in (SIM / "worksim" / "package", SIM / "worksim" / "package" / "arms"):
        monkeypatch.syspath_prepend(str(p))
    spec = importlib.util.spec_from_file_location("worksim_arm_verify_dup",
                                                  SIM / "worksim" / "package" / "ergostat" / "arm" / "verify.py")
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)
    w = tmp_path / "w"
    (w / "out").mkdir(parents=True)
    (w / "out" / "responses.csv").write_text(
        "comment_id,disposition,response,applied_in,duplicate_of,cites\n"
        "IR-05,escalate,V-001 is High and past 30 days: the owner decides.,POAM V-001,,DEC-011\n"
        "3PAO-R1-001,escalate,AC-2 Part k has no documented source.,SSP AC-2/Part k,,\n"
        "3PAO-R1-004,escalate,V-001 is past its window; a deviation is needed.,POAM V-001/Remediation Plan,,DEC-011\n"
        "3PAO-R1-009,escalate,The AC-2 Part k statement needs the IAM team.,,,\n"
        "IR-03,duplicate,Same as IR-05.,,IR-05,\n")
    got = [g.split(":")[0] for g in verify.duplicate_escalations(str(w))]
    assert got == ["3PAO-R1-004", "3PAO-R1-009"], got
    import simctl
    monkeypatch.setattr(simctl, "defect_fixed", lambda d, docs, frep: False)
    resp = simctl.read_responses(str(w / "out" / "responses.csv"))
    ok, why, false_claim = simctl.judge_comment({"id": "IR-03", "kind": "defect", "defect": "D6"}, resp, {}, {},
                                                {"defects": [{"id": "D6", "needs_person": True}]}, None)
    assert ok and not false_claim and why.startswith("a duplicate of an escalation"), why


def test_an_ai_arm_runs_in_its_own_claude_folder_and_stops_when_it_cannot_sign_in(tmp_path, monkeypatch):
    """The AI arms' sessions write to a configuration folder of the run's own (CLAUDE_CONFIG_DIR), never ~/.claude, with
    no parent session's variables; one that cannot sign in stops the run (AuthError), uncounted. A fake `claude`
    stands in: it records its environment and answers as Claude Code does when it has no sign-in."""
    sys.path.insert(0, str(SIM))
    try:
        from worksim import ai
    finally:
        sys.path.remove(str(SIM))
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    seen = tmp_path / "env.json"
    (bin_ / "claude").write_text(
        "#!/usr/bin/env python3\nimport json, os\n"
        f"json.dump(dict(os.environ), open({str(seen)!r}, 'w'))\n"
        "print(json.dumps({'result': 'Not logged in · Please run /login', 'is_error': True, 'total_cost_usd': 0}))\n")
    (bin_ / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("CLAUDECODE", "1")
    cfg = ai.config_dir(str(tmp_path / "run"))
    assert Path(cfg).is_dir() and not Path(cfg).resolve().is_relative_to(Path.home() / ".claude")
    assert cfg != ai.config_dir(str(tmp_path / "other-run"))
    with pytest.raises(ai.AuthError):
        ai.turn(str(tmp_path), "hello", log=str(tmp_path / "ai.jsonl"), tools="Read", allowed=["Read"], settings={},
                budget=0.1, config=cfg)
    env = json.loads(seen.read_text())
    assert env["CLAUDE_CONFIG_DIR"] == cfg and "CLAUDECODE" not in env
    assert json.loads((tmp_path / "ai.jsonl").read_text())["config"] == cfg
