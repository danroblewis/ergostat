"""The "Story 1 at 15 minutes" fixture (tests/fixtures/story1): the record the design reviews and browser tests use."""

import importlib.util
import time
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    return story1.build(tmp_path_factory.mktemp("story1") / "chirp", now), now


def test_the_record_is_the_story(seeded):
    p, now = seeded
    events = p.events.query(n=None)
    assert len(events) > 15000
    ids = set(p.events.item_ids())
    assert any(i.startswith("ergostat.unexplained/") for i in ids)
    assert len([i for i in ids if i.startswith("ergostat.model-change/")]) == 3
    sessions = [i for i in ids if i.startswith("session/")]
    assert len(sessions) == 2
    for s in sessions:
        assert any(e["type"].startswith("claude.") for e in p.events.query(n=None, item=s))
    assert p.measurements.range("sensor/unexplained-events.main", now - 3600)


def test_the_record_began_fifteen_minutes_ago(seeded):
    p, now = seeded
    first = min(e["time"] for e in p.events.query(n=None))
    assert now - 16 * 60 <= first <= now - 14 * 60


def test_unexplained_arrived_is_read_by_source_from_the_tally(seeded):
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, "all | around stock.unexplained-events within 0 along flow | as dynamics", {}, now - 900, now,
                 60, time.monotonic() + 30)
    [n] = [n for n in got["nodes"] if n.get("id") == "flow:unexplained-arrived"]
    by = {x["value"]: x["rate"] for x in n["by"]["source"]}
    assert set(by) == {"ec2-feed", "ebs-feed", "rds-feed"} and all(r > 0 for r in by.values())   # (ecs-feed's: explained)
    assert list(by) == sorted(by, key=lambda s: -by[s])                                          # the most first
