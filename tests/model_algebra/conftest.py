"""Fixtures of the model algebra's corpus: Story 1's world, and generated worlds by seed (each built once a module, in
the test run's own temporary folders: the run's ERGOSTAT_HOME, never ~/.ergostat)."""

from __future__ import annotations

import contextlib
import os

import pytest

from . import worlds


@contextlib.contextmanager
def session_home(tmp_path_factory):
    """A world kept for the whole session keeps its state under a home of its own: a test's home (tests/conftest.py
    ``home``) is removed as that test passes (pyproject.toml's tmp_path_retention_policy), and a world first asked
    inside a test (request.getfixturevalue) would otherwise be built under it."""
    was = os.environ.get("ERGOSTAT_HOME")
    os.environ["ERGOSTAT_HOME"] = str(tmp_path_factory.mktemp("algebra-home"))
    try:
        yield
    finally:
        if was is None:
            os.environ.pop("ERGOSTAT_HOME", None)
        else:
            os.environ["ERGOSTAT_HOME"] = was


@pytest.fixture(scope="session")
def story1(tmp_path_factory):
    with session_home(tmp_path_factory):
        return worlds.story1_world(tmp_path_factory.mktemp("algebra-story1"))


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    """``generated(seed)``: the world drawn from seed, or the next seed's when it does not load. Each is built once and
    kept while the module's tests run (the laws ask the same models), then let go with the module: a worker that goes
    on to other tests does not carry the worlds, their records and their answers with it for the rest of the run."""
    built: dict[int, object] = {}

    def get(seed: int):
        s = seed
        while True:
            if s not in built:
                with session_home(tmp_path_factory):
                    built[s] = worlds.generated_world(s, tmp_path_factory.mktemp(f"algebra-gen{s}") / "m")
            if built[s] is not None:
                return built[s]
            s += 10_000
    yield get
    built.clear()
