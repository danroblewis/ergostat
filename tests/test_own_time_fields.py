"""Ergostat's own projections' time fields said as times (the owner, 2026-12-01: an engine fault's "since: 1,796,155,303"):
its projections declare no fields, so ``spec/ir.OWN_TIMES`` names the fields its events write a time into; an item's
own fields (``item I | items | fields``) and its projection's list (``items | show ...``) type them ``time`` (a duration
``duration``) when every value reads as one, and a model's own field declared ``time`` is typed so too."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec.ir import own_type
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """\
name: timed
projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      due: time
      owner: text
    events:
      opened:
        when: type == 'ticket.opened'
        due: data.due
        owner: data.owner
"""


@pytest.fixture(scope="module")
def timed(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "timed"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    p.events.add("ergostat.fault.started", item="ergostat.fault/emit", source="ergostat",
                 data={"part": "emit", "what": "emit", "why": "it broke", "since": NOW - 600}, at=NOW - 600)
    p.events.add("ergostat.fault.cleared", item="ergostat.fault/emit", source="ergostat",
                 data={"part": "emit", "what": "emit", "why": "it broke", "since": NOW - 600, "lasted": 30.5},
                 at=NOW - 570)
    p.events.add("ticket.opened", item="ticket/1", data={"due": NOW + 86400, "owner": "ann"}, at=NOW - 100)
    return p, Live(p)


def ask(pl, q: str, item: str | None = None) -> dict:
    p, live = pl
    return answer(live, p, q, {"item": item} if item else {}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def types(got: dict) -> dict:
    return {c["name"]: c["type"] for c in got["columns"]}


def test_a_faults_since_is_a_time_and_lasted_a_duration(timed):
    got = ask(timed, "all | item $item | items | fields | as document", "ergostat.fault/emit")
    t = types(got)
    assert t["since"] == "time" and t["lasted"] == "duration" and t["why"] == "text"


def test_the_fault_list_types_since_as_a_time(timed):
    got = ask(timed, "all | projection ergostat.fault | items | show id, what, why, since | as table")
    assert types(got)["since"] == "time"


def test_a_models_declared_time_field_is_a_time(timed):
    got = ask(timed, "all | item $item | items | fields | as document", "ticket/1")
    assert types(got)["due"] == "time" and types(got)["owner"] == "text"


def test_own_type_reads_values_never_the_name_alone():
    assert own_type("ergostat.fault", "since", [NOW]) == "time"
    assert own_type("ergostat.fault", "since", ["2026-12-01T10:00:00Z"]) == "time"
    assert own_type("ergostat.fault", "since", [42]) is None             # (not the epoch's range)
    assert own_type("ergostat.fault", "since", ["yesterday"]) is None
    assert own_type("ticket", "since", [NOW]) is None                    # (a model's own says its types)
    assert own_type("ergostat.fault", "why", [NOW]) is None
