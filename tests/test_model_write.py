"""Modelling never writes a model that has an error check did not have before (the owner, 2026-12-01: "I have had the
modelling system break my yaml several times"). Every write of the model's files goes through ``modelwrite.write``:
written, read back, its errors held against the model it replaces; any new error and nothing is written, a fault is
opened naming the change and the error, and the change is refused saying why, never tried again as it is."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.faults import FAULT, read_state
from ergostat.numbers import improve as im
from ergostat.numbers import modelwrite as mw
from ergostat.numbers import proposals as pr
from ergostat.numbers import version as ver
from ergostat.numbers import yamledit as ye
from ergostat.store import Project

MODEL = """\
name: m
stocks:
  backlog:
    unit: items
flows:
  spare:
    to: backlog
    unit: items
  done:
    from: backlog
    unit: items
"""


def project(d: Path, text: str = MODEL) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(text)
    return Project(mdl.load(d))


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def waiting(p, edit: ye.Edit, title: str, kind: str = "structure", parts=("flow.spare",)) -> str:
    """A change made and passed against the model as it is."""
    spec = p.model.spec
    pid = pr._id("test", title, time.time())
    pr.event(p, pid, "made", {"title": title, "kind": kind, "made_by": "fixer", "created": time.time(),
                              "version": ver.version(spec), "structure": ver.structure(spec), "parts": list(parts),
                              "edit": im.joined([edit])})
    pr.event(p, pid, "checked", {})
    return pid


def remove_spare(path: Path) -> ye.Edit:
    ls = path.read_text().split("\n")
    at = ls.index("  spare:") + 1
    return ye.Edit(str(path), [ye.Hunk(at, ls[at - 1:at + 2], [])])


def add_mover(path: Path) -> ye.Edit:
    n = len(path.read_text().rstrip("\n").split("\n"))
    return ye.Edit(str(path), [ye.Hunk(n + 1, [], ["blocks:", "  mover: {type: program, run: echo 1, out: flow.spare}"])])


def accept(p, pid: str) -> dict:
    return pr.accept(p, pid, {"at": time.time(), "window": 600})


def fault_events(p) -> list[dict]:
    return p.events.query(n=None, item=f"{FAULT}/{mw.PART}")


def test_two_changes_each_fine_alone_that_break_together_the_second_is_refused_and_nothing_written(tmp_path, monkeypatch):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    one = waiting(p, remove_spare(path), "spare taken away")
    two = waiting(p, add_mover(path), "mover moves spare", parts=("block.mover",))
    for pid in (one, two):                                   # each alone leaves the model without errors
        assert pr.fails(p, pr.stored(p)[pid]) is None
    monkeypatch.setattr(pr, "_supersede", lambda *a, **k: [])   # a carry that does not look again: the gap the write
    accept(p, one)                                              # itself must hold against
    p = again(p)
    assert "spare" not in p.model.spec.flows
    written = path.read_text()
    spec = p.model.spec
    pr.event(p, two, "checked", {"version": ver.version(spec), "structure": ver.structure(spec)})   # carried, wrongly
    with pytest.raises(pr.ProposalError) as e:
        accept(p, two)
    assert "check did not have before" in str(e.value) and "spare" in str(e.value)
    assert path.read_text() == written                          # nothing written
    assert not [x for x in mw.errors(path)]
    state, x = pr.changes(p)[two]
    assert state == "refused" and x["write_refused"] and any("spare" in s for s in x["errors"])
    assert two in x["why"] or "mover" in x["why"]
    assert two not in {y["id"] for y in pr.pending(p, p.model.spec)}   # never offered, judged or tried again
    with pytest.raises(pr.ProposalError, match="refused already"):
        accept(p, two)
    assert mw.PART in read_state(p.dir)                         # a fault, saying which change and which error
    (ev,) = [e for e in fault_events(p) if e["type"] == f"{FAULT}.started"]
    assert two in ev["data"]["why"] and "flow" in ev["data"]["why"] and "spare" in ev["data"]["why"]
    words = waiting(p, ye.add_key(path, path.read_text().split("\n").index("  backlog:") + 1, "description", "work waiting"),
                    "backlog: a description", kind="description", parts=("stock.backlog",))
    accept(p, words)                                            # the next write that goes through clears it
    assert mw.PART not in read_state(p.dir)
    assert fault_events(p)[-1]["type"] == f"{FAULT}.cleared"


def test_a_write_is_held_to_the_model_it_replaces_not_to_none(tmp_path):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    broken = MODEL + "goals:\n  full:\n    stock: nowhere\n    hold: '<= 3'\n"
    path.write_text(broken)                                     # an error already there (not modelling's)
    had = mw.errors(path)
    assert had
    above = broken.replace("name: m\n", "name: m\n# a backlog\n")   # every line below it moves down one
    after = mw.write(p, {str(path): above}, "a description")
    assert mw.key(after[0]) == mw.key(had[0])                   # the same error, moved: not a new one
    assert path.read_text() == above
    worse = above + "blocks:\n  mover: {type: program, run: echo 1, out: flow.nowhere}\n"
    with pytest.raises(mw.Refused) as e:
        mw.write(p, {str(path): worse}, "change x")
    assert any("nowhere" in s for s in e.value.errors) and path.read_text() == above


def test_several_files_are_written_together_or_not_at_all(tmp_path):
    more = tmp_path / "m" / "more.yaml"
    more.parent.mkdir(parents=True)
    more.write_text("stocks:\n  extra:\n    unit: items\n")
    p = project(tmp_path / "m", MODEL + "include: more.yaml\n")
    path = Path(p.model.path)
    good = {str(path): MODEL.replace("  spare:\n    to: backlog\n    unit: items\n", "") + "include: more.yaml\n",
            str(more): "stocks:\n  extra:\n    unit: items\nblocks:\n  mover: {type: program, run: echo 1, out: flow.spare}\n"}
    with pytest.raises(mw.Refused):
        mw.write(p, good, "two files")
    assert path.read_text() == MODEL + "include: more.yaml\n" and more.read_text() == "stocks:\n  extra:\n    unit: items\n"


# ---- modelling undoes its own breakage

BROKEN_BY = MODEL + "blocks:\n  mover: {type: program, run: echo 1, out: flow.spare}\n"


def written_by_hand(p, edit: ye.Edit, title: str) -> str:
    """A change written as an older ergostat could, with no check: applied, recorded accepted, in the history."""
    pid = waiting(p, edit, title)
    Path(edit.file).write_text(ye.apply(edit))
    pr.event(p, pid, "accepted", {"decided": time.time(), "by": "judge"})
    pr.written(p, pr.find(p, pid), "judge")
    return pid


def broken(tmp_path, policy: str) -> tuple[Project, str, str]:
    p = project(tmp_path / "m", "uses:\n  modelling: {use: modelling, with: {ai: false, accept: " + policy + "}}\n"
                + BROKEN_BY)
    path = Path(p.model.path)
    bad = written_by_hand(p, remove_spare(path), "spare taken away")
    at = path.read_text().split("\n").index("  backlog:") + 1       # a change after it: its lines move
    later = written_by_hand(p, ye.add_key(path, at, "description", "work waiting"), "backlog: a description")
    assert [e for e in mw.errors(path) if "spare" in str(e)]
    return p, bad, later


def test_a_change_that_broke_the_model_is_undone_by_policy_under_accept_all(tmp_path):
    from ergostat.numbers import undo
    p, bad, later = broken(tmp_path, "all")
    got = undo.offer(p, p.model.spec)                    # p: the last good model, as the engine runs it
    assert got["state"] == "accepted" and got["repairs"] == bad and got["kind"] == "revert"
    assert "by policy (accept: all)" in got["applied"]["policy"]
    path = Path(p.model.path)
    assert not mw.errors(path)
    spec = mdl.load(path.parent).spec
    assert "spare" in spec.flows and spec.stocks["backlog"].description == "work waiting"   # the later change kept
    assert pr.changes(p)[bad][0] == "regressed"
    (h,) = [e for e in p.events.query(n=None, type="ergostat.model.changed") if e["data"]["change"] == got["id"]]
    assert "spare" in h["data"]["diff"]
    assert undo.offer(p, p.model.spec) is None           # mended: nothing more


def test_the_running_engine_undoes_it_when_it_refuses_the_files(tmp_path, capsys):
    from ergostat.cli.running import _undo
    p, bad, _ = broken(tmp_path, "all")
    _undo(p)                                             # what the run does on each refusal of the files
    assert "undone by policy: Undo spare taken away" in capsys.readouterr().out
    assert not mw.errors(Path(p.model.path))


def test_under_another_policy_the_undoing_waits_for_the_owner_who_accepts_it(tmp_path):
    from ergostat.numbers import undo
    p, bad, _ = broken(tmp_path, "owner")
    path = Path(p.model.path)
    text = path.read_text()
    got = undo.offer(p, p.model.spec)
    assert got["status"] == "pending" and got["repairs"] == bad and path.read_text() == text
    assert undo.offer(p, p.model.spec)["id"] == got["id"]                  # proposed once
    assert got["id"] in {x["id"] for x in pr.pending(p, p.model.spec)}     # offered as any change: in the Inbox
    from ergostat.inbox.entries import entries
    assert f"change/{got['id']}" in {e["id"] for e in entries(p, p.model.spec)}
    pr.accept(p, got["id"], {"at": time.time(), "window": 600})
    assert not mw.errors(path) and pr.changes(p)[got["id"]][0] == "accepted"
