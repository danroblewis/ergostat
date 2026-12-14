"""The latency budget of docs/proposals/model-algebra.md 12.4 (D17), measured on Story 1's fixture. Each section's
query is asked once to warm the indexes, then three times; the fastest of the three is held to the budget (a
measurement taken so, never a bound raised). Marked serial: a time bound that holds on a quiet machine.

The sections are one serial test, each section measured and every one over its budget named: a serial test holds its
worker until no other test of the run is running (tests/conftest.py), minutes of a worker in a parallel run, so the
corpus has as few of them as it can (README.md, *What it costs*). The sections' own queries run today. The bare slice
(no ``as``: the first section within 300 ms, the whole of ``all`` within 1 s) is xfail(strict) against today's engine,
which has no bare slice: there it fails before it times anything, so it is serial only against another engine. The
doc's second measure, a record ten times longer (14.3), comes with phase 7."""

from __future__ import annotations

import time

import pytest

from .adapter import Refused, Unsupported, is_current, run

# (section, its query as the bare slice asks it under 12.3's bounds, the budget in ms)
SECTIONS = [
    ("structure", "all | as table", 50),
    ("parts", "all | first 50 | as table", 200),
    ("items", "all | materialization task | items | first 20 | as table", 200),
    ("runs", "all | runs | first 20 | as table", 200),
    ("dynamics", "all | as dynamics", 500),
    ("control", "all | as control", 500),
    ("process", "all | as process", 500),
    ("readings", "all | as series", 500),
    ("events", "all | events | first 50 | as log", 300),
]


def fastest(w, text: str, n: int = 3) -> float:
    run(text, w, written=True)
    best = float("inf")
    for _ in range(n):
        t = time.monotonic()
        run(text, w, written=True)
        best = min(best, (time.monotonic() - t) * 1000)
    return best


@pytest.mark.serial
def test_each_section_within_its_budget(story1):
    took = {section: fastest(story1, text) for section, text, _ in SECTIONS}
    over = [f"{section}: {text} took {took[section]:.0f} ms, its budget {budget} ms"
            for section, text, budget in SECTIONS if took[section] > budget]
    assert not over, "over the budget (12.4):\n  " + "\n  ".join(over)


def _bare(f):
    """xfail(strict) against today's engine, which has no bare slice and so times nothing; serial against another."""
    f = pytest.mark.xfail(is_current(), reason="no bare slice yet (12)", strict=True)(f)
    return f if is_current() else pytest.mark.serial(f)


@_bare
def test_the_first_section_of_bare_all_within_300_ms(story1):
    """The engine says when its first section was ready (``first_ms``, adapter.py): the first drawn 300 ms after Run."""
    got = run("all", story1, written=True)
    assert got.get("shape") == "slice"
    assert got.get("first_ms") is not None, "the answer says when its first section was ready (first_ms)"
    assert got["first_ms"] <= 300, f"the first section after {got['first_ms']:.0f} ms"


@_bare
def test_bare_all_within_1_s(story1):
    assert run("all", story1, written=True).get("shape") == "slice", "bare all renders the whole slice (12.2)"
    try:
        took = fastest(story1, "all", n=2)
    except (Refused, Unsupported) as e:
        pytest.fail(f"bare all: {getattr(e, 'reason', e)}")
    assert took <= 1000, f"bare all took {took:.0f} ms, its budget 1 s (12.4)"
