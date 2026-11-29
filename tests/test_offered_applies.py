"""A change is offered only when it would be written (owner, 2026-11-29: "it could validate before it asks me"): each
change waiting is tried on the files as they are, in memory, as Accept writes it (``proposals.fails``); one that fails
is remade on the files as they are, or superseded saying why, and never listed (``proposals.pending``), judged or
written by policy. And the cause of the edits that failed: a key added to a section's last part and a drafted chain's
entries put in at the same line, the key moved after the chain's entries when the chain was written first
(``proposals.rebase``), into the chain's last part, which had it already ("'description' is written twice")."""

from __future__ import annotations

import time
from pathlib import Path

from ergostat.numbers import chaindraft as cd
from ergostat.numbers import improve as im
from ergostat.numbers import proposals as pr
from ergostat.numbers import version as ver
from ergostat.numbers import yamledit as ye
from tests.test_chain_drafted import INSTANCE, again, fleet_record, project

BACKLOG = INSTANCE + """\
stocks:
  backlog:
    unit: instances
"""


def waiting(p, raw: dict, title: str) -> str:
    """A change recorded as made and checked against the model as it is (its fields as ``improve.validate`` keeps)."""
    spec = p.model.spec
    pid = pr._id("test", title, time.time())
    raw = {**raw, "edit": im.joined([ye.Edit.from_dict(d) for d in raw["edit"]["files"]])}
    pr.event(p, pid, "made", {"title": title, "made_by": "fixer", "created": time.time(), "version": ver.version(spec),
                              "structure": ver.structure(spec), **raw})
    pr.event(p, pid, "checked", {})
    return pid


def chain_change(p) -> str:
    raw = cd.draft(p, p.model.spec, "instance")
    new = [f"stock.{s}" for s in raw["chain"]["stocks"].values()] + [f"flow.{f}" for f in raw["chain"]["flows"]]
    return waiting(p, {**raw, "new_parts": new}, raw["title"])


def accept(p, pid: str) -> dict:
    return pr.accept(p, pid, {"at": time.time(), "window": 600})


def test_a_key_added_to_the_last_part_stays_with_it_when_a_chain_is_written_after_it(tmp_path):
    p = project(tmp_path / "m", BACKLOG)
    fleet_record(p)
    chain = chain_change(p)
    words = waiting(p, {"kind": "description", "parts": ["stock.backlog"],
                        "edit": im.joined(im._set(p.model.spec, {"part": "stock.backlog",
                                                                  "set": {"description": "instances not yet placed"}}))},
                    "backlog: a description")
    ((h,),) = [f["hunks"] for f in pr.stored(p)[words]["edit"]["files"]]
    (f,) = pr.stored(p)[chain]["edit"]["files"]
    assert h["line"] in {c["line"] for c in f["hunks"]}  # the two put in at one place: the chain's stocks, and the key
    accept(p, chain)                                    # the chain written first (the owner, or accept: auto)
    p = again(p)
    assert words in {x["id"] for x in pr.pending(p, p.model.spec)}      # carried, and offered: it applies as it is
    assert pr.fails(p, pr.stored(p)[words]) is None
    accept(p, words)
    p = again(p)
    assert p.model.spec.stocks["backlog"].description == "instances not yet placed"     # on the part it was made for
    last = [s for s in p.model.spec.stocks.values() if s.name.startswith("instances-")][-1]
    assert last.description != "instances not yet placed"


def test_a_change_that_would_leave_errors_is_never_offered_and_is_superseded_saying_why(tmp_path):
    p = project(tmp_path / "m", BACKLOG)
    path = Path(p.model.path)
    at = path.read_text().split("\n").index("    unit: instances") + 2
    twice = waiting(p, {"kind": "unit", "parts": ["stock.backlog"],
                        "edit": im.joined([ye.Edit(str(path), [ye.Hunk(at, [], ["    unit: items"])])])},
                    "backlog: a unit again")
    x = pr.stored(p)[twice]
    assert "'unit' is written twice" in pr.fails(p, x)
    assert twice not in {y["id"] for y in pr.pending(p, p.model.spec)}  # no button that leads to "would leave errors"
    pr.supersede(p, p.model.spec)
    state, f = pr.changes(p)[twice]
    assert state == "superseded" and f["why"].startswith("not offered: the model it leaves would have errors")
    assert "'unit' is written twice" in f["why"]


def test_a_drafted_chain_whose_lines_moved_is_remade_on_the_files_as_they_are(tmp_path):
    p = project(tmp_path / "m", BACKLOG)
    fleet_record(p)
    chain = chain_change(p)
    x = pr.stored(p)[chain]
    (f,) = x["edit"]["files"]
    wrong = {**f, "hunks": [{**h, "line": h["line"] - 1} for h in f["hunks"]]}   # as if a write had not moved it:
    pr.event(p, chain, "checked", {"edit": {**x["edit"], "files": [wrong]}})      # its stocks inside backlog
    assert pr.fails(p, pr.stored(p)[chain])
    pr.supersede(p, p.model.spec)
    state, y = pr.changes(p)[chain]
    assert state == "checked" and y["remade"] and pr.fails(p, {**y, "id": chain}) is None
    assert chain in {z["id"] for z in pr.pending(p, p.model.spec)}
    accept(p, chain)
    p = again(p)
    assert "instances-running" in p.model.spec.stocks and p.model.spec.stocks["backlog"].unit == "instances"


def test_a_suggested_goal_written_already_is_superseded_as_done_not_offered(tmp_path):
    p = project(tmp_path / "m")
    fleet_record(p)
    for f in cd.draft(p, p.model.spec, "instance")["edit"]["files"]:
        e = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"})
        Path(e.file).write_text(ye.apply(e))
    p = again(p)
    (raw,) = [r for r in cd.goals(p, p.model.spec, "instance") if r["goal"]["part"] == "stock.instances-pending"]
    new = [f"goal.{raw['goal']['name']}"]
    one, two = (waiting(p, {**raw, "new_parts": new}, f"{raw['title']} ({i})") for i in (1, 2))
    accept(p, one)
    p = again(p)
    state, f = pr.changes(p)[two]
    assert state == "superseded" and f["why"].startswith("done already: goal"), (state, f.get("why"))
    assert two not in {y["id"] for y in pr.pending(p, p.model.spec)}
