"""Fixtures of the model algebra's corpus: Story 1's world, and generated worlds by seed (each built once a process,
in the test run's own temporary folders: the run's ERGOSTAT_HOME, never ~/.ergostat)."""

from __future__ import annotations

import pytest

from . import worlds

_GENERATED: dict[int, object] = {}


@pytest.fixture(scope="session")
def story1(tmp_path_factory):
    return worlds.story1_world(tmp_path_factory.mktemp("algebra-story1"))


@pytest.fixture(scope="session")
def generated(tmp_path_factory):
    """``generated(seed)``: the world drawn from seed, or the next seed's when it does not load."""
    def get(seed: int):
        s = seed
        while True:
            if s not in _GENERATED:
                _GENERATED[s] = worlds.generated_world(s, tmp_path_factory.mktemp(f"algebra-gen{s}") / "m")
            if _GENERATED[s] is not None:
                return _GENERATED[s]
            s += 10_000
    return get
