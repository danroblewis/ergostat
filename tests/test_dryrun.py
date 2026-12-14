"""The whole-model dry run before modelling writes any change (numbers/dryrun.py; the owner, 2026-12-02: modelling may
delete and modify materializations, stocks and flows, but it must be impossible for it to write YAML that does not compile
or check). A change's texts put over the model's files in memory, compiled, checked with no new error, every dependent
of a materialization still resolving; refused with the reasons otherwise, and nothing written. And several small changes to
one materialization, waiting, made one change (``improve._batch``)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import dryrun as dr
from ergostat.numbers import improve as im
from ergostat.numbers import modelwrite as mw
from ergostat.numbers import proposals as pr
from ergostat.numbers import version as ver
from ergostat.numbers import yamledit as ye
from ergostat.store import Project

MODEL = """\
name: m
stocks:
  open-tickets:
    unit: tickets
    sensor: {materialization: ticket, state: open, every: 1m}
materializations:
  ticket:
    query: source == 'desk'
    key: ticket
    fields:
      ticket: text
      state:
        values: [open, closed]
    events:
      any:
        when: true
        ticket: data.ticket
  note:
    query: source == 'notes'
    key: note
    fields:
      note: text
    events:
      any:
        when: true
        note: data.note
dashboards:
  desk:
    title: Desk
    panels:
      - {panel: bars, query: {preset: materialization-stays, materialization: note}, size: m}
"""


def project(d: Path, text: str = MODEL) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(text)
    return Project(mdl.load(d))


def without(text: str, start: str, end: str) -> str:
    return text[:text.index(start)] + text[text.index(end):]


def test_a_change_that_leaves_the_model_as_good_passes(tmp_path):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    got = dr.run(p, {str(path): MODEL.replace("note: text", "note: text\n      by: text")})
    assert got["ok"] and got["reasons"] == [] and got["after"] is not None


def test_a_change_that_does_not_compile_is_refused_saying_why(tmp_path):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    got = dr.run(p, {str(path): MODEL.replace("sensor: {materialization: ticket", "sensor: {materialization: nowhere")})
    assert not got["ok"] and got["new_errors"]
    got = dr.run(p, {str(path): MODEL + "stocks: [\n"})            # not YAML at all
    assert not got["ok"] and got["new_errors"]


def test_a_materialization_taken_away_while_something_reads_it_is_refused(tmp_path):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    no_note = without(MODEL, "  note:\n", "dashboards:")              # the dashboard still names it
    got = dr.run(p, {str(path): no_note})
    assert not got["ok"]
    assert any("dashboard desk" in r and "note" in r for r in got["reasons"]), got
    no_ticket = without(MODEL, "  ticket:\n", "  note:\n")           # the stock still counts its items
    got = dr.run(p, {str(path): no_ticket})
    assert not got["ok"] and any("ticket" in r for r in got["reasons"]), got
    nothing_reads = MODEL[:MODEL.index("dashboards:")]
    q = project(tmp_path / "q", nothing_reads)
    got = dr.run(q, {str(q.model.path): nothing_reads[:nothing_reads.index("  note:\n")]})
    assert got["ok"], got                                             # nothing reads it: it may go


def test_a_state_a_sensor_counts_taken_from_its_materialization_is_refused(tmp_path):
    p = project(tmp_path / "m")
    got = dr.run(p, {str(p.model.path): MODEL.replace("values: [open, closed]", "values: [new, closed]")})
    assert not got["ok"]
    assert any("open-tickets" in r and "open" in r for r in got["reasons"]), got


def test_the_write_refuses_before_a_byte_is_written(tmp_path, monkeypatch):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    touched = []
    monkeypatch.setattr(mw, "_put", lambda f, text: touched.append(f))
    with pytest.raises(mw.Refused) as e:
        mw.write(p, {str(path): without(MODEL, "  note:\n", "dashboards:")}, "change x (note taken away)")
    assert touched == [] and path.read_text() == MODEL
    assert "dry run" in str(e.value) and "dashboard desk" in str(e.value) and e.value.errors


def test_a_proposal_the_dry_run_refuses_is_never_proposed(tmp_path):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    ls = MODEL.split("\n")
    at = ls.index("        values: [open, closed]") + 1
    edit = ye.Edit(str(path), [ye.Hunk(at, [ls[at - 1]], ["        values: [new, closed]"])])
    got = im.submit(p, "modeller", {"kind": "structure", "parts": ["items.ticket"], "title": "ticket: open is new",
                                    "edit": {"files": [edit.as_dict()]}, "confidence": 0.6,
                                    "reasons": [{"says": "tickets are born new", "evidence": "rule:boundary"}]})
    assert got["status"] == "not-proposed" and "open-tickets" in got["why"], got
    assert path.read_text() == MODEL


def _waiting(p, title: str, edit: ye.Edit, parts) -> str:
    spec = p.model.spec
    pid = pr._id("test", title, time.time())
    pr.event(p, pid, "made", {"title": title, "kind": "structure", "said_kind": "structure", "made_by": "modeller",
                              "made": time.time(), "created": time.time(), "version": ver.version(spec),
                              "structure": ver.structure(spec), "parts": list(parts), "edit": im.joined([edit]),
                              "reasons": [{"says": "a first small change", "evidence": ["none"]}], "confidence": 0.6})
    pr.event(p, pid, "checked", {})
    return pid


def test_small_changes_to_one_materialization_are_batched_into_one(tmp_path, monkeypatch):
    p = project(tmp_path / "m")
    path = Path(p.model.path)
    ls = MODEL.split("\n")
    a = ls.index("      note: text") + 1
    first = _waiting(p, "note: by", ye.Edit(str(path), [ye.Hunk(a, [ls[a - 1]], [ls[a - 1], "      by: text"])]),
                     ["items.note"])
    raw_validate = im.validate

    def validate(p_, spec, by, raw, data=None):                       # the gate and the record left out: the batch
        es_ = im.edits(spec, raw.get("edit"))                         # is under test, not the replay
        texts = ye.apply_together(es_)
        try:
            dr.require(p_, texts, "it")
        except dr.Refused as e:
            raise im.ProposeError(str(e)) from None
        return {"kind": "structure", "said_kind": "structure", "parts": raw.get("parts") or [], "title": raw["title"],
                "edit": im.joined(es_), "reasons": raw.get("reasons"), "confidence": raw.get("confidence"),
                "materializations_changed": [r.split(".", 1)[1] for r in raw.get("parts") or []]}
    monkeypatch.setattr(im, "validate", validate)
    b = ls.index("    query: source == 'notes'") + 1
    second = ye.Edit(str(path), [ye.Hunk(b, [ls[b - 1]], ["    query: source == 'notes' or source == 'memos'"])])
    got = im.submit(p, "modeller", {"kind": "structure", "parts": ["items.note"], "title": "note: by read",
                                    "edit": {"files": [second.as_dict()]}, "confidence": 0.7,
                                    "reasons": [{"says": "a second small change", "evidence": "none"}]})
    assert got["status"] == "proposed" and got["batched"] == [first], got
    assert pr.batched_into(p, first) == got["id"]
    x = pr.stored(p)[got["id"]]
    assert first not in pr.stored(p) and x["batched"] == [first] and x["title"].startswith("2 changes to materialization note")
    texts = ye.apply_together([ye.Edit.from_dict(d) for d in x["edit"]["files"]])
    assert "      by: text" in texts[str(path)] and "'memos'" in texts[str(path)]
    assert dr.run(p, texts)["ok"]
    other = ye.Edit(str(path), [ye.Hunk(1, ["name: m"], ["name: m", "# the desk"])])
    alone = im.submit(p, "modeller", {"kind": "structure", "parts": ["items.ticket"], "title": "ticket, said",
                                      "edit": {"files": [other.as_dict()]}, "confidence": 0.7,
                                      "reasons": [{"says": "another materialization", "evidence": "none"}]})
    assert alone["status"] == "proposed" and not alone.get("batched")    # another materialization: its own change
    monkeypatch.setattr(im, "validate", raw_validate)
