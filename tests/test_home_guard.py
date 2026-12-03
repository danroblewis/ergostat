"""The test suite never writes under the owner's ~/.ergostat (ergostat/homedir.py): the run names it forbidden in
FORBIDDEN_ERGOSTAT_HOME (tests/conftest.py), which survives an environment that strips every ERGOSTAT_* variable, so a
test or a process it starts that loses ERGOSTAT_HOME fails instead of leaving a project folder there."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from ergostat import homedir, store

REAL = Path.home() / ".ergostat"


def test_the_run_forbids_the_owners_home_and_each_test_has_its_own():
    assert os.environ[homedir.GUARD] == str(REAL)
    assert store.home() != REAL and REAL not in store.home().parents


def test_losing_ergostat_home_in_process_is_refused(monkeypatch, tmp_path):
    monkeypatch.delenv("ERGOSTAT_HOME")
    with pytest.raises(homedir.ForbiddenHome, match="forbidden"):
        store.home()
    with pytest.raises(homedir.ForbiddenHome):
        store.state_dir("leak", tmp_path)
    monkeypatch.setenv("ERGOSTAT_HOME", str(REAL) + "/")               # named outright: refused too
    with pytest.raises(homedir.ForbiddenHome):
        store.home()


def test_a_subprocess_that_strips_ergostat_variables_is_refused(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ERGOSTAT_")}
    got = subprocess.run([sys.executable, "-c", "from ergostat import store; print(store.state_dir('leak', None))"],
                         capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)
    assert got.returncode != 0 and "ForbiddenHome" in got.stderr, got.stdout + got.stderr


def test_the_owner_keeps_the_default_home(monkeypatch, tmp_path):
    """No guard, no ERGOSTAT_HOME (the owner's shell): ~/.ergostat, as always; another home than the forbidden one is
    left alone."""
    monkeypatch.delenv(homedir.GUARD)
    monkeypatch.delenv("ERGOSTAT_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert store.home() == tmp_path / ".ergostat"
    monkeypatch.setenv(homedir.GUARD, str(REAL))
    assert store.home() == tmp_path / ".ergostat"                       # (HOME moved: not the forbidden folder)
