"""Fan-out, fan-in and review as item states and residents (examples/resident-review; docs/proposals/
re-entrant-residents.md 16): the example run by the engine with the scripted stand-in (its sim/standin.json, never a
real model), its times compressed. The lead splits a change into three parts; the pool (a session per part, at most two
at once) writes them; the gather rule moves the change on once every part is done; the reviewer (another block, its own
session) sends the first draft back and approves the second; the lead (the same session each time, taken up again)
revises and closes it. The tracker refuses the moves the process does not allow."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec import items as its
from ergostat.spec import read
from ergostat.spec.engine import Engine
from ergostat.store import Project
from ergostat.web.server import Live

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "resident-review"
FAKE = HERE / "resident_fake_claude.py"


def compressed(tmp_path) -> Path:
    root = tmp_path / "review"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state"))
    y = (root / "ergostat.yaml").read_text()
    assert y.count("gap: 5s") == 3 and "every: 3s" in y
    y = y.replace("gap: 5s", "gap: 0.2s").replace("every: 3s", "every: 1s").replace("budget: {daily: 2, max-cost: 0.6}", "budget: {daily: 100, max-cost: 0.6}")   # (each run's ledger kept: two turns side by side each take a share)
    (root / "ergostat.yaml").write_text(y)
    sc = json.loads((root / "sim" / "scenario.json").read_text())
    for s in sc:
        s["at"] = 0
    (root / "sim" / "scenario.json").write_text(json.dumps(sc))
    return root


def wait_for(cond, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.2)
    return cond()


def state_of(p, id):
    it = its.one(p.events, p.model.spec, id)
    return it.state if it else None


def ask(p, text, values=None):
    now = time.time()
    got = answer(Live(p), p, text, values or {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
    assert not got.get("error"), (text, got)
    names = [c["name"] for c in got.get("columns") or []]
    return [dict(zip(names, r)) for r in got.get("rows") or []]


def test_the_example_passes_check_and_its_panels_answer():
    spec, probs = read(EXAMPLE / "ergostat.yaml")
    assert [str(p) for p in probs if p.level == "error"] == []
    lead, pool, rev = (spec.blocks[n].resident for n in ("lead", "pool", "reviewer"))
    assert (lead.by, lead.with_) == ("item", ("parts",)) and (pool.by, pool.most) == ("item", 2)
    assert rev.by == "item" and spec.blocks["reviewer"].agent != spec.blocks["lead"].agent
    p = Project(mdl.load(EXAMPLE))
    p.events.add("change.asked", item="change/1", source="feed", data={"title": "x"})
    for panel in yaml.safe_load((EXAMPLE / "ergostat.yaml").read_text())["dashboards"]["review"]["panels"]:
        ask(p, panel["query"]["model"])


def test_check_says_the_gather_rule_moves_within_one_stock():
    """The gather rule has no out: but its change.gathered moves a change between two states one stock counts:
    check says that (moves-within-stock), never no visible effect; feed, the world, has none."""
    from ergostat.spec.findings import find
    spec, _ = read(EXAMPLE / "ergostat.yaml")
    got = {(f.code, f.about) for f in find(spec, extremes=False)}
    assert ("moves-within-stock", "block.gather") in got
    assert ("no-visible-effect", "block.gather") not in got and ("no-visible-effect", "block.feed") in got


def test_split_pool_gather_review_revise_and_close(tmp_path, monkeypatch):
    root = compressed(tmp_path)
    log = tmp_path / "fake.log"
    monkeypatch.setenv("ERGOSTAT_CLAUDE", f"{shlex.quote(sys.executable)} {shlex.quote(str(FAKE))}")
    monkeypatch.setenv("FAKE_RULES", str(root / "sim" / "standin.json"))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    p = Project(mdl.load(root))
    said: list[str] = []
    e = Engine(p, say=said.append)
    e.start_all()
    try:
        assert wait_for(lambda: state_of(p, "change/1") == "split", 40), said[-20:]
        # the tracker refuses a move the process does not allow: no proposal before the parts are gathered
        early = subprocess.run([sys.executable, "sim/tracker.py", "propose", "change/1", "too early"], cwd=root,
                               capture_output=True, text=True, env=dict(os.environ))
        assert early.returncode == 1 and "only for a change that is gathered or revise" in early.stdout
        assert wait_for(lambda: state_of(p, "change/1") == "closed", 90), said[-30:]
        seq = [(x["type"], x["source"]) for x in p.events.query(n=None, type="change.*")]
        assert seq == [("change.asked", "feed"), ("change.split", "lead"), ("change.gathered", "gather"),
                       ("change.proposed", "lead"), ("change.returned", "reviewer"), ("change.proposed", "lead"),
                       ("change.approved", "reviewer"), ("change.closed", "lead")], seq
        # fan-out: three parts, each written by a session of its own (the pool), every part done before the gather
        parts = ask(p, "all | materialization part | items | show id, state, change | sort id | as table")
        assert [(r["id"], r["state"]) for r in parts] == [("part/1", "done"), ("part/2", "done"), ("part/3", "done")]
        pool = ask(p, "all | blocks | where name = pool and resident | sessions | show id, key | as table")
        assert sorted(r["key"] for r in pool) == ["part/1", "part/2", "part/3"]
        gathered = p.events.query(n=None, type="change.gathered")[0]
        done = [x["time"] for x in p.events.query(n=None, type="part.done")]
        assert len(done) == 3 and gathered["time"] >= max(done) and gathered["data"]["parts_done"] == "3 of 3 done"
        # at most two of the pool's sessions held a part at once: the third part waited for a seat
        holding = 0
        most = 0
        for x in p.events.query(n=None, type="hold.assigned,hold.released"):
            if not x["item"].startswith("session/pool-"):
                continue
            holding += 1 if x["type"] == "hold.assigned" else -1
            most = max(most, holding)
        assert most <= 2
        # at-once: 2: two of the pool's sessions took their turns together (their spans overlap)
        from ergostat.resident import TURNED
        spans = sorted((x["data"]["started"], x["data"]["ended"]) for x in p.events.query(n=None, type=TURNED)
                       if str(x["data"].get("session", "")).startswith("session/pool-"))
        assert len(spans) >= 3 and any(b[0] < a[1] for a, b in zip(spans, spans[1:])), spans
        # a part's change is its relation's one id, a link (never a list written out as text)
        assert {r["change"] for r in parts} == {"change/1"}, parts
        # re-entry: the lead's one session for change/1 took each of its turns; the reviewer's own session took both
        # reviews, the second given its first findings in the same conversation
        turns = [json.loads(x) for x in log.read_text().splitlines() if '"text"' in x]
        lead = {t["session"] for t in turns if "change/1 [" in t["text"] and "of lead" in t["text"]}
        rev = [t for t in turns if "change/1 [in-review]" in t["text"]]
        assert len(lead) == 1 and len(rev) == 2 and rev[0]["session"] == rev[1]["session"] and rev[1]["session"] not in lead
        assert "BACK to you" in rev[1]["text"]
        assert ask(p, "all | item change/1 | items | show id, sessions n | as table")[0]["sessions n"] >= 2
    finally:
        e.close()
