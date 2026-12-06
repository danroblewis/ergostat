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
    assert {"what", "projections", "stocks", "flows", "loops", "cascades", "decoys"} <= set(truth)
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
