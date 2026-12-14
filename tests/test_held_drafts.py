"""Drafts come typed, and the owner may overrule the reviewer (SPEC §12e, *Unexplained events*): a field with no type
gets, in ``materialization try`` and ``review``, the narrowest type its folded values all fit, and a judge's note saying so
(never one the reviewer reads); a group held after the reviewer turned its drafts away offers, when its latest draft
passed the judge, to accept that draft as written: the owner's change, written through the path any accepted change
takes; and the held group's inbox entry is fields (a title, why it waits, the findings whole, links, labelled buttons),
said the same way by the CLI."""

from __future__ import annotations

import json

from ergostat.inbox import answer as an
from ergostat.inbox import entries as en
from ergostat.numbers import drafter as dr
from ergostat.numbers import proposals as pr
from ergostat.numbers import requests as rq
from ergostat.numbers import reviewer as rv
from ergostat.numbers import unexplained as ux
from ergostat.spec import trying
from ergostat.spec.fields import narrowest
from tests.test_materialization_review import judged_draft
from tests.test_unexplained_events import DEPLOY, MODEL, emit, project

UNTYPED = DEPLOY.replace("  service: text\n", "  service: text\n  seconds:\n").replace(
    "    service: data.service\n", "    service: data.service\n    seconds: data.seconds\n")


def test_the_narrowest_type_every_value_fits():
    assert narrowest([1, 2, None]) == "integer" and narrowest([1, 2.5]) == "number"
    assert narrowest([True, False]) == "boolean" and narrowest(["2026-11-29T10:00:00Z", "2026-11-28"]) == "time"
    assert narrowest(["a", "2026-11-29"]) == "text" and narrowest([{"a": 1}]) == "map"
    assert narrowest([[1, 2], [3]]) == "list of integer" and narrowest([[], []]) == "list"
    assert narrowest([1, "a"]) is None and narrowest([None]) is None


def test_try_and_review_suggest_a_type_for_an_untyped_field(tmp_path):
    from ergostat.spec import workbench
    p = project(tmp_path)
    emit(p)
    r = trying.run(p, "deploy", UNTYPED, keep=False)
    by = {f["field"]: f for f in r["fields"]}
    assert by["seconds"]["suggest"] == "integer" and "suggest" not in by["service"]
    assert "no type: give it type: integer" in trying.text_of(r)
    w = workbench.review(p, {"name": "deploy", "yaml": UNTYPED})
    by = {f["field"]: f for f in w["fields"]}
    assert by["seconds"]["suggest"] == "integer" and "suggest" not in by["service"]


def test_the_judge_notes_an_untyped_field_for_the_drafter_not_the_reviewer(tmp_path, monkeypatch):
    p, x = judged_draft(tmp_path, monkeypatch, UNTYPED)
    assert x["state"] == "reviewing", x["verdict"]                 # a note never fails it
    (g,) = [g for g in x["verdict"]["evidence"]["findings"] if g["check"] == "type"]
    assert g["level"] == "note" and g["part"] == "seconds" and "type: integer" in g["says"]
    assert "for the reviewer" not in x["verdict"]["why"] or "seconds has no type" not in x["verdict"]["why"]
    assert "seconds has no type" not in rv.prompt(p, p.model.spec, x)

    def call(text, model, timeout=None):                           # sent back for something else
        return {"result": json.dumps({"review": {"verdict": "revise", "findings": [
            {"check": "exit", "part": "state", "says": "state 'done' has no exit"}], "summary": "s"}}), "usd": 0.01}
    rv.run(p, call=call)
    ux.sync(p)
    (r,) = ux.open_requests(p)
    text = dr.prompt(p, p.model.spec, [r], tmp_path)                # the drafter's revise round sees it
    assert "seconds has no type" in text and "type: integer" in text


def held(tmp_path, monkeypatch, body=DEPLOY):
    """A group the drafter tried twice, its latest draft passed by the judge and rejected by the reviewer."""
    p, x = judged_draft(tmp_path, monkeypatch, body)
    says = "state 'done' has no exit: no kind of event moves a deploy on from it, and it is not final:"

    def call(text, model, timeout=None):
        return {"result": json.dumps({"review": {"verdict": "reject", "findings": [
            {"check": "exit", "part": "state", "says": says}, {"check": "key", "says": "service alone is coarse"},
            {"check": "time", "says": "no time:"}], "summary": "s"}}), "usd": 0.01}
    rv.run(p, call=call)
    assert pr.changes(p)[x["id"]][0] == "rejected"
    ux.sync(p)
    (r,) = ux.open_requests(p)
    rq.mark(p, r, r["state"], tried={"ai": dr.TRIES})
    dr.run(p, daily=1.0)                                            # tried out: held for the owner
    r = rq.stored(p)[r["id"]]
    assert r["state"] == "held" and r["owner"]
    return p, x, r, says


def test_a_held_group_whose_draft_the_judge_passed_offers_accept(tmp_path, monkeypatch, capsys):
    p, x, r, says = held(tmp_path, monkeypatch)
    assert r["why"] == "the reviewer rejected the drafter's deploy, 2 tries"
    assert r["findings"][0] == {"by": "reviewer", "check": "exit", "part": "state", "says": says}
    assert r["draft"] == x["id"]
    (e,) = [e for e in en.entries(p, p.model.spec) if e["kind"] == "request"]
    assert e["verbs"] == ["accept", "approve", "deny"]
    assert [b["label"] for b in e["buttons"]] == ["Accept deploy", "Try again", "Ignore"]
    assert e["title"] == "deployer: 3 deploy.finished events no materialization takes" and e["summary"] == e["title"]
    assert e["waits"] == r["why"] and e["details"][0]["says"] == says and [d["by"] for d in e["details"]][:4] == ["reviewer"] * 3 + ["judge"]
    assert e["links"][0] == {"label": "Open deploy in the workbench", "materialization": "deploy",
                             "link": f"/?workbench=deploy&proposal={x['id']}"}
    from ergostat.cli import main
    capsys.readouterr()
    assert main(["-C", str(tmp_path), "inbox", e["id"]]) == 0
    out = capsys.readouterr().out
    assert "    found:\n      - exit (state): " + says in out and "the reviewer rejected the drafter's deploy" in out
    assert f"Accept deploy: ergostat inbox {e['id']} --accept" in out and "Try again: " in out and "Ignore: " in out


def test_accepting_writes_the_draft_as_the_owners_change(tmp_path, monkeypatch):
    p, x, r, _ = held(tmp_path, monkeypatch)
    got = an.answer(p, p.model.spec, f"request/{r['id']}", "accept")
    assert got["said"].startswith("accepted: materialization deploy written as drafted")
    assert "deploy" in p.model.spec.items
    (y,) = [y for y in pr.stored(p).values() if y.get("overrules") == x["id"]]
    assert y["state"] == "accepted" and y["made_by"] == "owner" and y["by"] == "owner"
    assert y["drafted"]["deploy"] == x["drafted"]["deploy"]         # as drafted, its YAML kept
    assert "inferred:" in (tmp_path / "ergostat.yaml").read_text()   # still says it was drafted (invariant 11)
    assert rq.stored(p)[r["id"]]["state"] == "answered"
    assert not [e for e in en.entries(p, p.model.spec) if e["kind"] == "request"]


def test_no_accept_when_the_latest_draft_failed_the_judge(tmp_path, monkeypatch):
    from tests.test_materialization_review import ZONE
    p, x = judged_draft(tmp_path, monkeypatch, ZONE)
    assert x["state"] == "failed"
    ux.sync(p)
    (r,) = [r for r in rq.stored(p).values() if r.get("source") == "events"]
    rq.mark(p, r, r["state"], tried={"ai": dr.TRIES})
    dr.run(p, daily=1.0)
    r = rq.stored(p)[r["id"]]
    assert r["state"] == "held"
    (e,) = [e for e in en.entries(p, p.model.spec) if e["kind"] == "request"]
    assert "accept" not in e["verbs"] and e["verbs"] == ["approve", "deny"]
    assert e["links"][0]["materialization"] == "deploy"                   # still opened in the workbench
    try:
        an.answer(p, p.model.spec, e["id"], "accept")
        raise AssertionError("accepted")
    except an.AnswerError as err:
        assert "--approve" in str(err) or "answered with" in str(err)


def test_other_entries_keep_their_shape():
    e = en.shaped({"id": "action/1", "kind": "action", "summary": "s", "verbs": ["approve", "deny"]})
    assert e["title"] == "s" and e["details"] == [] and e["links"] == []
    assert e["buttons"] == [{"verb": "approve", "label": "Approve"}, {"verb": "deny", "label": "Deny"}]
    assert MODEL                                                     # (the model the others share)
