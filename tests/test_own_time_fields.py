"""Ergostat's own materializations' time fields said as times (the owner, 2026-12-01: an engine fault's "since: 1,796,155,303"):
its materializations declare no fields, so ``spec/ir.OWN_TIMES`` names the fields its events write a time into; an item's
own fields (``item I | items | fields``) and its materialization's list (``items | show ...``) type them ``time`` (a duration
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
materializations:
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
    got = ask(timed, "(all; ergostat) | materialization ergostat.fault | items | show id, what, why, since | as table")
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


def test_a_fault_about_another_object_links_it_and_says_its_words(tmp_path):
    """A fault about another object (accept: all giving up on an Inbox entry: inbox/policy.about_of) carries that
    object's item, linked on the fault's page, and its own words, among its first fields."""
    from ergostat.faults import Faults
    d = tmp_path / "f"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: f\n")
    p = Project(mdl.load(d))
    Faults(p).failed("accept-all/request/abc", "it still waits", "accept: all's answer to request/abc",
                     {"about": "ergostat.modelling-request/abc", "entry": "ergostat.inbox/request/abc",
                      "asked": "rds-feed: 12 events no materialization takes", "waits": "the reviewer turned it away"})
    got = answer(Live(p), p, "all | item $item | items | fields | as document",
                 {"item": "ergostat.fault/accept-all/request/abc"}, NOW - 3600, time.time() + 1, 60,
                 time.monotonic() + 10, False)
    r = dict(zip([c["name"] for c in got["columns"]], got["rows"][0], strict=True))
    assert r["about"]["text"] == "ergostat.modelling-request/abc" and "modelling-request/abc" in r["about"]["to"]
    assert r["asked"] == "rds-feed: 12 events no materialization takes" and r["waits"] == "the reviewer turned it away"
    assert [c["name"] for c in got["columns"]][:5] == ["what", "why", "about", "asked", "waits"]
