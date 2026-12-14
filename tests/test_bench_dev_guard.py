"""The materialization-inference bench never builds or reads the dev dataset (the owner's real record under ~/.ergostat)
unless asked for by its exact name with --allow-dev; an unknown dataset kind is an error, never a fallback."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import bench  # noqa: E402
import real  # noqa: E402


def test_no_suite_holds_dev():
    for suite in ("tuning", "heldout", "all"):
        assert all(kind != "dev" for kind, _, _ in bench.datasets(suite))
    assert bench.datasets("heldout", dev=True)[-1] == bench.DEV


def test_dev_only_by_name_and_flag():
    assert bench.wants_dev(None, True) is False
    assert bench.wants_dev("single,aws", True) is False
    assert bench.wants_dev("dev", True) is True
    with pytest.raises(SystemExit):
        bench.wants_dev("dev", False)


def test_make_one_refuses_dev_and_unknown_kinds(tmp_path):
    with pytest.raises(ValueError):
        bench.make_one(tmp_path, "small", "dev", "dev", 0)
    with pytest.raises(ValueError):
        bench.make_one(tmp_path, "small", "real", "x", 1)
    with pytest.raises(ValueError):
        real.make_dev(tmp_path / "dev")
    assert not any(tmp_path.iterdir())


def test_cli_dev_without_flag_is_an_error(tmp_path):
    for args in (["bench.py", "make", "--only", "dev"], ["bench.py", "run", "--only", "dev", "--suite", "heldout"],
                 ["real.py", "dev", str(tmp_path / "out")]):
        got = subprocess.run([sys.executable, *args, "--data", str(tmp_path)] if args[0] == "bench.py"
                             else [sys.executable, *args], cwd=BENCH, capture_output=True, text=True,
                             env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})
        assert got.returncode != 0 and "allow-dev" in got.stderr, got.stderr
    assert not (tmp_path / "out").exists() and not (tmp_path / "dev").exists()
