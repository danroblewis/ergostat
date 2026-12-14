"""Saved queries and remarks (the owner, 2026-12-05; savedqueries.py): a query looked at is an object of the built-in
materialization ergostat.query, folded from its events; the nav bar's are the pinned and the most used; a remark is an
event no agent is asked, which a block may be started by."""
from __future__ import annotations

import json
import time

from ergostat import model as mdl
from ergostat import savedqueries as sq
from ergostat.store import Project
from ergostat.web.server import Live

from .test_series import MODEL

Q = "all | goals | show name, state | as table"


def project(tmp_path, more: str = "") -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text(("name: t\n" + more) if more else MODEL)
    return Project(mdl.load(tmp_path))


def post(p, path, body):
    return sq.post(Live(p), path, json.dumps(body).encode())


def test_a_query_looked_at_is_an_object_with_its_dwell_and_looks(tmp_path):
    p = project(tmp_path)
    assert sq.QUERY in p.model.spec.items and sq.REMARK in p.model.spec.items
    code, got = post(p, "queries/looked", {"source": "model", "text": Q, "dwell": 20, "first": True, "kind": "table"})
    assert code == 200, got
    iid = got["id"]
    assert iid == sq.item_id("model", Q)
    post(p, "queries/looked", {"source": "model", "text": Q, "dwell": 45})
    # the same question written differently is the same object
    post(p, "queries/looked", {"source": "model", "text": "all |  goals | show name, state", "dwell": 20, "first": True})
    r = sq.one(p, iid)
    assert r["looked"] == 2 and r["dwell"] == 85 and r["state"] == "looked" and not r["named"]
    assert r["name"] == "goals" and r["kind"] == "table"
    bar = sq.listing(p)["bar"]
    assert [x["id"] for x in bar] == [iid]


def test_refused_requests_say_why(tmp_path):
    p = project(tmp_path)
    assert post(p, "queries/looked", {"source": "nope", "text": Q, "dwell": 3})[0] == 400
    assert post(p, "queries/looked", {"source": "model", "text": " ", "dwell": 3})[0] == 400
    assert post(p, "queries/looked", {"source": "model", "text": Q, "dwell": -1})[0] == 400
    assert post(p, "queries/name", {"id": "ergostat.query/none", "name": "x"})[0] == 400
    assert post(p, "remark", {"text": ""})[0] == 400


def test_the_bar_is_pinned_first_then_the_most_used_five_at_most(tmp_path):
    p = project(tmp_path)
    now = time.time()
    ids = []
    for i in range(7):
        ids.append(sq.looked(p, {"source": "sql", "text": f"select c{i} from items", "dwell": 20 + 10 * i, "first": True}, t=now)["id"])
    # an old one counts less than a new one with the same use
    old = sq.looked(p, {"source": "sql", "text": "select c99 from items", "dwell": 500, "first": True}, t=now - 30 * 86400)["id"]
    sq.pinned(p, ids[0], True)
    got = sq.listing(p)
    bar = [x["id"] for x in got["bar"]]
    assert len(bar) == sq.BAR and bar[0] == ids[0] and bar[1:] == [ids[6], ids[5], ids[4], ids[3]]
    assert old not in bar and old in [x["id"] for x in got["all"]]
    sq.removed(p, ids[6])
    assert ids[6] not in [x["id"] for x in sq.listing(p)["bar"]]
    # looked at again after removal: still off the bar until saved again
    sq.looked(p, {"source": "sql", "text": "select c6 from items", "dwell": 30, "first": True})
    assert ids[6] not in [x["id"] for x in sq.listing(p)["all"]]
    sq.saved(p, {"id": ids[6]})
    assert sq.one(p, ids[6])["pinned"] and ids[6] in [x["id"] for x in sq.listing(p)["bar"]]


def test_names_the_owners_and_a_blocks_and_the_words_when_none(tmp_path):
    p = project(tmp_path)
    iid = sq.looked(p, {"source": "model", "text": "# stuck goals\nall | goals | where state = stuck | as table",
                        "dwell": 20, "first": True})["id"]
    assert sq.one(p, iid)["name"] == "stuck goals"
    p.events.add(sq.AI_NAMED, item=iid, source="query-namer", data={"name": "Stuck goals", "named_by": "query-namer"})
    r = sq.one(p, iid)
    assert r["name"] == "Stuck goals" and r["named_by"] == "query-namer"
    code, got = post(p, "queries/name", {"id": iid, "name": "  What is stuck  "})
    assert code == 200 and sq.one(p, iid)["name"] == "What is stuck"
    assert sq.words_name("model", "all | materialization ticket | items | where state = open | show id | as table") \
        == "ticket · items · where state = open"


def test_a_proposal_waits_then_is_accepted_or_dismissed(tmp_path):
    p = project(tmp_path)
    a = sq.item_id("model", Q)
    p.events.add(sq.PROPOSED, item=a, source="companion", data={
        "source": "model", "text": Q, "name": "Goals now", "why": "you asked about goals twice", "proposed_by": "companion",
        "panels": [{"source": "model", "text": Q}, {"source": "model", "text": "all | blocks | as table", "title": "Blocks"}]})
    got = sq.listing(p)
    assert [x["id"] for x in got["proposals"]] == [a] and not got["bar"]
    assert got["proposals"][0]["why"] == "you asked about goals twice" and len(got["proposals"][0]["panels"]) == 2
    code, saved = post(p, "queries/save", {"id": a})
    assert code == 200 and saved["name"] == "Goals now"
    got = sq.listing(p)
    assert not got["proposals"] and [x["id"] for x in got["bar"]] == [a] and got["bar"][0]["pinned"]
    b = sq.item_id("sql", "select 1")
    p.events.add(sq.PROPOSED, item=b, source="companion", data={"source": "sql", "text": "select 1", "name": "One"})
    post(p, "queries/dismiss", {"id": b})
    got = sq.listing(p)
    assert not got["proposals"] and b not in [x["id"] for x in got["all"]]


def test_a_remark_is_recorded_to_no_one_and_a_block_may_be_started_by_it(tmp_path):
    p = project(tmp_path, """
blocks:
  listener:
    type: program
    run: "true"
    on: {event: [ergostat.remark.said, ergostat.query.looked], emits: [query.named]}
""")
    probs = [x for x in p.model.spec.problems if x.code == "bad-trigger"] if hasattr(p.model.spec, "problems") else []
    assert not probs
    assert p.model.spec.blocks["listener"].on is not None
    code, got = post(p, "remark", {"text": "the billing queue matters more this week", "where": "/query"})
    assert code == 200 and got["id"].startswith(sq.REMARK + "/")
    e = p.events.query(n=1, type=sq.SAID)[0]
    assert e["data"]["text"] == "the billing queue matters more this week" and not p.events.query(n=1, type="ergostat.message.*")


def test_a_block_may_not_say_ergostats_own_query_events(tmp_path):
    import pytest
    from ergostat.model import ModelError
    with pytest.raises(ModelError, match="ergostat.query.named is ergostat's own record"):
        project(tmp_path, """
blocks:
  sayer:
    type: program
    run: "true"
    on: {event: ergostat.remark.said, emits: [ergostat.query.named]}
""")


def test_the_companion_example_names_and_proposes_through_its_actions(tmp_path):
    """examples/query-companion: its valves (sim/companion.py) say query.named and query.proposed; a name already
    given is never written over, a query that cannot be read is never proposed, and one dismissed is not proposed again."""
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    d = tmp_path / "qc"
    shutil.copytree(root / "examples" / "query-companion", d)
    env = {**os.environ, "ERGOSTAT_HOME": str(tmp_path / "home")}
    p = Project(mdl.load(d))
    iid = sq.looked(p, {"source": "model", "text": Q, "dwell": 25, "first": True})["id"]

    def act(*args):
        return subprocess.run([sys.executable, str(d / "sim" / "companion.py"), *args], capture_output=True, text=True,
                              env=env, cwd=d, timeout=120)
    assert act("name", iid, "Goals and their state").returncode == 0
    assert act("name", iid, "Something else").returncode == 1
    p = Project(mdl.load(d))
    assert sq.one(p, iid)["name"] == "Goals and their state" and sq.one(p, iid)["named_by"] == "namer"
    assert act("propose", "Broken", "why", "all | | as").returncode == 1
    got = act("propose", "Orders beside goals", "you looked at goals", "all | goals | as table",
              "all | materialization order | items | as table")
    assert got.returncode == 0, got.stderr
    p = Project(mdl.load(d))
    (prop,) = sq.listing(p)["proposals"]
    assert prop["name"] == "Orders beside goals" and len(prop["panels"]) == 2 and prop["by"] == "companion"
    sq.dismissed(p, prop["id"])
    assert act("propose", "Orders beside goals", "again", "all | goals | as table",
               "all | materialization order | items | as table").returncode == 1
