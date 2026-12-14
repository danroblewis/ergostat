"""Pilot B (2026-12-06): ``ergostat why`` on a PR waiting on its reviewer said "Next: whoever records pr.pushed" with
``ergostat event --add pr.pushed``, i.e. to fake the event. When a block of the model records what happens to the item
outside (a collector: it recorded the events that move it on), the wait is said as that block's, with no command to
record its event by hand; an item moved by hand keeps the old answer."""

from __future__ import annotations

import textwrap

from ergostat import model as mdl
from ergostat.store import Project

MODEL = """
name: prs
materializations:
  pr:
    query: key.startswith('pr/')
    finished: [merged]
    fields:
      state: {values: [asked, ci-running, review-wait, merged]}
    events:
      asked:  {when: type == 'pr.asked', state: set('asked')}
      pushed: {when: type == 'pr.pushed', state: set('ci-running')}
      green:  {when: type == 'pr.checks_green', state: set('review-wait')}
      merged: {when: type == 'pr.merged', state: set('merged')}
blocks:
  collector: {type: program, run: "true", every: 1h}
"""


def _project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    return Project(m)


def test_a_wait_a_collector_records_is_the_collector_s_never_a_faked_event(tmp_path):
    from ergostat.why import answer
    p = _project(tmp_path)
    p.events.add("pr.merged", item="pr/0", source="collector")       # (an earlier PR, merged as the collector saw)
    for t in ("pr.asked", "pr.pushed", "pr.checks_green"):
        p.events.add(t, item="pr/1", source="collector")
    r = answer(p, "pr/1")["root"]
    assert r["kind"] == "work" and r["owner"].startswith("collector"), r
    assert r["command"] is None and "waiting outside ergostat" in r["says"] and "pr.merged" in r["says"], r


def test_an_item_moved_by_hand_still_names_whoever_records_its_next_event(tmp_path):
    from ergostat.why import answer
    p = _project(tmp_path)
    for t in ("pr.asked", "pr.pushed", "pr.checks_green"):
        p.events.add(t, item="pr/2", source="cli")
    r = answer(p, "pr/2")["root"]
    assert r["kind"] == "work" and r["owner"].startswith("whoever records"), r
    assert r["command"].startswith("ergostat event --add"), r
