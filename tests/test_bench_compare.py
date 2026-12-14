"""The materialization-inference comparison harness (research/materialization-inference/bench/compare.py): every shipped modelling
method known, never the dev record, one unit a process written as a JSON line at once, a run resumed, and a method's
proposed-change counts carried into the table."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import compare  # noqa: E402

TEMPLATES = Path(__file__).resolve().parent.parent / "ergostat" / "library" / "templates"


def test_every_shipped_modelling_template_has_its_method():
    got = compare.known_methods()
    assert got[0] == "modelling2"
    shipped = sorted(p.name[len("modelling_"):] for p in TEMPLATES.iterdir() if p.name.startswith("modelling_"))
    assert sorted(got[1:]) == shipped
    assert "ensemble" not in got and "relax" not in got       # (drivers, not templates)


def test_units_never_hold_dev():
    a = type("A", (), dict(methods="all", suites="tuning,heldout", only=None, conditions="names,blind",
                           splits="all,time", seeds="0", budget=10.0, size="small"))()
    us = compare.units(a)
    assert us and all(u["kind"] != "dev" for u in us)
    assert len(us) == 23 * 2 * 2 * len({u["dataset"] for u in us})


def test_points_and_t90():
    assert compare.point((1.0, 3, 9.5)) == {"seconds": 1.0, "evaluations": 3, "best": 9.5}
    assert compare.point({"seconds": 2, "best": 1, "x": 0}) == {"seconds": 2, "evaluations": None, "best": 1}
    curve = [{"seconds": s, "best": b} for s, b in ((0, 10.0), (1, 5.0), (2, 1.5), (3, 1.0))]
    assert compare.t90(curve) == 2
    assert compare.t90(curve[:1]) is None
    assert len(compare.thin([{"seconds": i} for i in range(1000)], 100)) == 100


FAKE = '''
CHANGES = None

def run(events, apply_to=None, budget_s=60.0, seed=0, log=None, curve=None):
    global CHANGES
    import methods
    curve(0.0, 1, 10.0); curve({"seconds": 0.1, "evaluations": 2, "best": 2.0})
    CHANGES = {"proposed": 3, "simulated": 2, "dry_run": 2, "verified": 1, "reverted": 0}
    return methods.blob(events, apply_to)
'''


def test_run_resumes_and_reports_changes(tmp_path, monkeypatch):
    (tmp_path / "fakemethod.py").write_text(FAKE)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    out = tmp_path / "c.jsonl"
    cmd = [sys.executable, str(BENCH / "compare.py"), "run", "--methods", "methods:blob,fakemethod:run",
           "--suites", "tuning", "--only", "single", "--conditions", "names", "--splits", "all,time",
           "--budget", "5", "--slack", "60", "--data", str(tmp_path / "data"), "--out", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(rows) == 4 and all(r["status"] == "ok" for r in rows)
    fake = [r for r in rows if r["method"] == "fakemethod:run"]
    assert all(r["changes"]["verified"] == 1 and r["curve"] and r["budgeted"] for r in fake)
    assert "proposed" in p.stdout and "verified" in p.stdout
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)           # resumed: nothing run again
    assert p.returncode == 0 and "0 units to run (4 already" in p.stderr
    assert len(out.read_text().splitlines()) == 4
