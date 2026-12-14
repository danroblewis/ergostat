"""``ergostat run --replay FILE``: a recording's events recorded at their own times on a virtual clock, in place of the
daemons, the engine's schedules on that clock, and the run's end when the recording's is (ergostat/replay.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.store import Project

T0 = 1_790_000_000.0
FARM = Path(__file__).resolve().parent.parent / "examples" / "modelling3-farm"


def replay(root: Path, rec: Path, *args: str, timeout: float = 600) -> tuple[subprocess.CompletedProcess, float]:
    began = time.monotonic()
    p = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(root), "run", "--replay", str(rec), *args],
                       capture_output=True, text=True, timeout=timeout)
    return p, time.monotonic() - began


def test_a_recording_is_replayed_at_its_own_times_and_the_schedules_follow_its_clock(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: tally\nstocks:\n  ticks:\n    unit: reads\n"
                                            "    sensor: {run: \"echo 1\", every: 1m}\n")
    rec = tmp_path / "rec.jsonl"
    rec.write_text("".join(json.dumps({"at": T0 + 60 * i + 7, "event": "thing.seen", "source": "world",
                                       "data": {"n": i}}) + "\n" for i in range(30)))
    p, took = replay(tmp_path, rec, "--after", "2m")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "replay: 30 events recorded, 31.0 simulated minutes" in p.stdout
    assert took < 30                                         # (half an hour of the world)
    pr = Project(mdl.load(tmp_path))
    seen = pr.events.query(n=None, type="thing.seen")
    assert [e["time"] for e in seen] == [T0 + 60 * i + 7 for i in range(30)]
    assert {e["source"] for e in seen} == {"world"}
    readings = pr.measurements.range("sensor/ticks.main", T0 - 10, T0 + 3600)
    p2, _ = replay(tmp_path, rec, timeout=60)                    # (again on the same record: refused)
    assert p2.returncode == 2 and "starts from an empty record" in p2.stderr
    assert [t for t, _ in readings] == [T0 + 6 + 60 * i for i in range(32)]   # a reading a simulated minute, from a
    # second before the first event (where the clock starts)


def test_a_bad_recording_is_refused(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: tally\n")
    rec = tmp_path / "rec.jsonl"
    rec.write_text('{"at": 1, "event": "a.b"}\nnot json\n')
    p, _ = replay(tmp_path, rec, timeout=60)
    assert p.returncode == 2 and "rec.jsonl:2" in p.stderr
    p, _ = replay(tmp_path, rec, "--fast", "--speed", "2", timeout=60)
    assert p.returncode == 2 and "not both" in p.stderr


def test_the_record_gives_back_the_world_events_as_a_recording(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: tally\nblocks:\n  mine: {type: program, run: \"true\"}\n")
    pr = Project(mdl.load(tmp_path))
    for i in range(150):                                                         # (more than a query's default)
        pr.events.add("thing.seen", source="world", data={"n": i}, at=T0 - 150 + i)
    pr.events.add("thing.seen", source="mine", data={"n": 2}, at=T0 + 1)          # a block's: made again by a replay
    pr.events.add("loop.off", source="ergostat", item="g", at=T0 + 2)              # ergostat's own
    out = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(tmp_path), "event", "--recording"],
                         capture_output=True, text=True, check=True).stdout
    assert [json.loads(x) for x in out.splitlines()] == [{"at": T0 - 150 + i, "event": "thing.seen", "source": "world",
                                                           "data": {"n": i}} for i in range(150)]


@pytest.mark.slow
def test_the_farm_replayed_drafts_its_materialization_in_simulated_minutes(tmp_path):
    """modelling3 on the render farm's first seven minutes (examples/modelling3-farm): the job materialization is drafted and
    written (live, about five minutes in), here in well under the seven minutes it takes live."""
    root = tmp_path / "farm"
    root.mkdir()
    shutil.copy(FARM / "ergostat.yaml", root)
    rec = tmp_path / "farm.jsonl"
    with open(rec, "w") as f:
        subprocess.run([sys.executable, str(FARM / "farm_stream.py"), "--record", "7"], stdout=f, check=True)
    p, took = replay(root, rec)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "replay: " in p.stdout and "events recorded" in p.stdout
    assert "\nmaterializations:\n  job:\n" in (root / "ergostat.yaml").read_text(), p.stdout
    assert took < 7 * 60
