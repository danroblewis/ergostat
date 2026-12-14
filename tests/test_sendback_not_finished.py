"""A sendback state no item has left yet is waiting, not finished (spec/finished.py): a pilot's ``claim-rejected``
(a claim the verifier did not find, back to be applied again) was inferred finished because nothing had left it yet,
and the item page's "Likely next" said "Nothing next: it is in a finished state". The model said otherwise: the state is
counted in a stock that a flow drains. Such a state is never inferred finished, and ``next`` names where the model
says it goes while the record has no move from it."""

from __future__ import annotations

import textwrap
import time

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec.finished import declared_next, finish_of, moved_on
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()

MODEL = """
name: review
materializations:
  comment:
    query: key.startswith('comment/')
    fields:
      state: {values: [received, agreed, applied, verified, rejected, claim-rejected, reopened]}
    events:
      received: {when: "type == 'comment.received'", state: set('received')}
      agreed: {when: "type == 'comment.agreed'", state: set('agreed')}
      applied: {when: "type == 'comment.applied'", state: set('applied')}
      verified: {when: "type == 'comment.verified'", state: set('verified')}
      rejected: {when: "type == 'comment.rejected'", state: set('rejected')}
      claim-rejected: {when: "type == 'comment.claim_rejected'", state: set('claim-rejected')}
      reopened: {when: "type == 'comment.reopened'", state: set('reopened')}
    moves-from: {reopened: [rejected]}
stocks:
  agreed-unapplied:
    unit: comments
    sensor: {materialization: comment, state: [agreed, claim-rejected]}
  applied-unverified:
    unit: comments
    sensor: {materialization: comment, state: applied}
flows:
  agreeing: {to: agreed-unapplied, sensor: {materialization: comment, entering: agreed}}
  claiming: {from: agreed-unapplied, to: applied-unverified, sensor: {materialization: comment, entering: applied}}
  verifying: {from: applied-unverified, sensor: {materialization: comment, entering: verified}}
  claims-rejected: {from: applied-unverified, to: agreed-unapplied, sensor: {materialization: comment, entering: claim-rejected}}
"""


def project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    return Project(m)


def test_a_state_the_model_moves_on_is_never_inferred_finished(tmp_path):
    spec = project(tmp_path).model.spec
    assert moved_on(spec, "comment") == {"agreed", "claim-rejected", "applied", "rejected"}
    got = finish_of(spec, "comment", {"received", "agreed", "applied"})
    assert got["from"] == "inferred"
    assert got["finished"] == ["verified", "reopened"], "claim-rejected and rejected have a way out: not ends"


def test_where_the_model_says_it_goes(tmp_path):
    spec = project(tmp_path).model.spec
    assert declared_next(spec, "comment", "claim-rejected") == ["applied"]
    assert declared_next(spec, "comment", "agreed") == ["applied"]
    assert declared_next(spec, "comment", "rejected") == ["reopened"]
    assert declared_next(spec, "comment", "verified") == []


def test_likely_next_for_a_sendback_state_never_left_yet(tmp_path):
    p = project(tmp_path)
    for t in ("comment.received", "comment.agreed", "comment.applied", "comment.claim_rejected"):
        p.events.add(t, item="comment/c1", source="pilot")
    got = answer(Live(p), p, "all | item $item | items | next | as table", {"item": "comment/c1"}, NOW - 3600, NOW + 5,
                 60, time.monotonic() + 10, False)
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    rows = [dict(zip(names, r, strict=False)) for r in got["rows"]]
    assert [(r["state"], r["moves"], r["finished"], r["from"]) for r in rows] == [("applied", 0, False, "claim-rejected")]
