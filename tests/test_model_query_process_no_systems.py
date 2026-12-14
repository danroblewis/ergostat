"""`all | as process` on a model that declares no systems (the owner, 2026-12-03: "Is it possible to make a process
diagram? I have tried and I'm not seeing one", on examples/modelling3-farm): every materialization's map but ergostat's own,
as on a model with systems; `materialization P | as process` still draws P's alone, and the bare slice's Process section
is planned."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """\
name: plain
materializations:
  job:
    query: key.startswith('job/')
    fields:
      state:
        values: [queued, rendering, done]
    events:
      queued: {when: "type == 'job.queued'", state: set('queued')}
      rendering: {when: "type == 'job.started'", state: set('rendering')}
      done: {when: "type == 'job.done'", state: set('done')}
  node:
    query: key.startswith('node/')
    fields:
      state:
        values: [up, down]
    events:
      up: {when: "type == 'node.up'", state: set('up')}
"""


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "plain"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    assert not p.model.spec.systems
    for i in range(4):
        p.events.add("job.queued", item=f"job/{i}", at=NOW - 600 + i)
        p.events.add("job.started", item=f"job/{i}", at=NOW - 300 + i)
    p.events.add("job.done", item="job/0", at=NOW - 100)
    p.events.add("node.up", item="node/1", at=NOW - 500)
    return p, Live(p)


def ask(pl, text, bare=False):
    p, live = pl
    return answer(live, p, text, {}, NOW - 3600, NOW, 60, time.monotonic() + 10, False, bare=bare)


def names(got) -> list[str]:
    return sorted(str(x.get("name", x) if isinstance(x, dict) else x) for x in got.get("materializations") or [])


def test_all_as_process_draws_every_materialization_with_no_systems(plain):
    got = ask(plain, "all | as process")
    assert got["shape"] == "process"
    assert {"job", "node"} <= set(names(got)), names(got)       # (and the built-in session's, as with systems)
    assert not [k for k in names(got) if k.startswith("ergostat.")]
    assert got["nodes"], "its states drawn"


def test_one_materialization_still_draws_alone(plain):
    assert names(ask(plain, "all | materialization job | as process")) == ["job"]


def test_the_bare_slice_has_its_process_section(plain):
    plan = ask(plain, "all", bare="plan")
    assert "process" in [s["section"] for s in plan["sections"]], plan["absent"]
    sec = ask(plain, "all\n| as process", bare="process")
    assert {"job", "node"} <= set(names(sec)) and sec["cut_line"] == f"{len(names(sec))} materializations"
