"""A resident agent filling several blocks (owner, 2026-12-05: "treat resident agents like daemons ... they fill
multiple roles"): ``resident:`` on the agent makes one long-lived Claude Code session serve every ``ai`` block naming
it (ergostat/resident/shared.py). Run with the scripted stand-in (tests/resident_fake_claude.py), never a real model."""

import json
import shlex
import sys
import textwrap

import pytest

from ergostat import model as mdl
from ergostat.resident import TURN, TURNED, group, home, item_of
from ergostat.spec import read
from ergostat.store import Project
from tests.test_resident import LAST, SAID, _said, events, fake, state_of, wait_for  # noqa: F401  (its fixtures)

MODEL = """
name: pair
agents:
  fixer-ai:
    kind: ai
    model: haiku
    resident: {gap: 1s}
materializations:
  issue:
    query: key.startswith('issue/')
    fields:
      state: {values: [new, triaged, fixed, wontfix]}
    events:
      reported: {when: type == 'issue.reported', '...': data, state: set('new')}
      triaged:  {when: type == 'issue.triaged', state: set('triaged')}
      fixed:    {when: type == 'issue.fixed', state: set('fixed')}
stocks:
  untriaged:
    sensor: {materialization: issue, state: new, every: 1m}
  unfixed:
    sensor: {materialization: issue, state: triaged, every: 1m}
goals:
  all-triaged: {stock: untriaged, hold: "<= 0"}
  all-fixed: {stock: unfixed, hold: "<= 0"}
actions:
  triage:
    run: @PY@ -m ergostat -C @ROOT@ event --add issue.triaged --item {issue}
    gate: auto
    args: {issue: the issue's id}
  fix:
    run: @PY@ -m ergostat -C @ROOT@ event --add issue.fixed --item {issue}
    gate: auto
    args: {issue: the issue's id}
blocks:
  triage:
    type: ai
    agent: fixer-ai
    prompt: You triage issues.
    resident: {items: {materialization: issue, states: [new]}}
    on: {event: [issue.reported], emits: []}
    actions: [triage]
    tools: []
    affects: goal.all-triaged
    timeout: 2m
  fixer:
    type: ai
    agent: fixer-ai
    prompt: You fix triaged issues.
    resident: {items: {materialization: issue, states: [triaged]}}
    on: {event: [issue.triaged], emits: []}
    actions: [fix]
    tools: []
    affects: goal.all-fixed
    timeout: 2m
"""


def filled() -> str:
    return textwrap.dedent(MODEL).replace("@PY@", "python3").replace("@ROOT@", ".")


def project(tmp_path, text=None) -> Project:
    root = tmp_path / "m"
    root.mkdir(exist_ok=True)
    (root / "ergostat.yaml").write_text(text or textwrap.dedent(MODEL).replace("@PY@", shlex.quote(sys.executable))
                                        .replace("@ROOT@", shlex.quote(str(root))))
    return Project(mdl.load(root))


def test_one_daemon_for_the_agent_taking_both_blocks_runs(tmp_path):
    spec = project(tmp_path).model.spec
    assert [b.name for b in group(spec, "fixer-ai")] == ["triage", "fixer"]
    for n in ("triage", "fixer"):
        b = spec.blocks[n]
        assert b.params["daemon"] == "resident.fixer-ai" and home(b) == "fixer-ai"
    d = spec.daemons["resident.fixer-ai"]
    assert "ergostat.resident.wrapper fixer-ai" in d.run and d.concurrency == 2
    assert "resident.triage" not in spec.daemons and "resident.fixer" not in spec.daemons
    assert spec.agents["fixer-ai"].resident["gap"] == 1


@pytest.mark.parametrize("change, says", [
    ("resident: {items: {materialization: issue, states: [new]}}",
     "resident: {items: {materialization: issue, states: [new]}, handoff: 20000}"),
])
def test_a_bound_said_on_a_block_it_shares_is_an_error(tmp_path, change, says):
    root = tmp_path / "m"
    root.mkdir()
    (root / "ergostat.yaml").write_text(filled().replace(change, says, 1))
    _, probs = read(root / "ergostat.yaml")
    assert any("agents.fixer-ai.resident" in x.message for x in probs if x.level == "error"), [str(x) for x in probs]


def test_only_an_ai_agent_is_resident(tmp_path):
    root = tmp_path / "m"
    root.mkdir()
    (root / "ergostat.yaml").write_text(filled().replace("kind: ai\n    model: haiku",
                                                                       "kind: program", 1))
    _, probs = read(root / "ergostat.yaml")
    assert any("only an ai agent" in x.message for x in probs if x.level == "error"), [str(x) for x in probs]


def test_one_session_serves_both_blocks_each_acting_through_its_own_valves(tmp_path, fake):
    from ergostat.spec.engine import Engine
    fake.rules(rules={"new": {"act": "triage", "args": {"issue": "{item}"},
                              "status": {"is": "done", "state": "triaged", "says": "triaged it"}},
                      "triaged": {"act": "fix", "args": {"issue": "{item}"},
                                  "status": {"is": "done", "state": "fixed", "says": "fixed it"}}})
    p = project(tmp_path)
    SAID.clear()
    LAST.append(p)
    e = Engine(p, say=SAID.append)
    e.start_all()
    try:
        assert wait_for(lambda: "triage" in e.triggers.at and "fixer" in e.triggers.at, 20)
        p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "it crashes"})
        assert wait_for(lambda: state_of(p, "issue/1") == "fixed", 60), [g["text"][:200] for g in fake.given()]
        given = [g for g in fake.given() if "text" in g]
        assert len({g["session"] for g in given}) == 1                # one session for both roles
        first = given[0]["text"]
        assert "# Block triage" in first and "# Block fixer" in first and "issue/1 [new]" in first
        assert "mcp__actions__triage" in first and "mcp__actions__fix" in first
        # each act is the block's whose valve it used
        acts = {(x["data"]["action"], x["data"]["block"]) for x in events(p, "ergostat.action.requested")}
        assert acts == {("triage", "triage"), ("fix", "fixer")}
        # each block's runs and costs stay its own
        for n in ("triage", "fixer"):
            ran = wait_for(lambda n=n: events(p, "agent.ran", n))
            assert ran and all((r["data"].get("ai") or {}).get("cost_usd") is not None for r in ran)
        # one object for the session: its turns name each block's share
        turns = events(p, TURNED, item_of("fixer-ai"))
        assert turns and all("blocks" in t["data"] for t in turns if not t["data"].get("error"))
        assert not events(p, TURN, item_of("triage")) and not events(p, TURN, item_of("fixer"))
    finally:
        e.close()


def test_each_call_in_its_chat_says_the_item_it_acted_on_and_the_fields_it_changed(tmp_path, fake):
    """The chat's acted-on lines (owner, 2026-12-05): a tool call that asked for an action is known by its id (the
    action's ``tool_use``, which Claude Code sends in the call's ``_meta``), and the events the action's command
    recorded by the action's cause; the transcript answer gives the call each item they changed, with its fields
    before and after, folded from those events. A call is never matched by its words."""
    from ergostat.modelquery.answer import transcript
    from ergostat.spec.engine import Engine
    from ergostat.transcripts import Ingester
    fake.rules(rules={"new": {"act": "triage", "args": {"issue": "{item}"},
                              "status": {"is": "done", "state": "triaged", "says": "triaged it"}},
                      "triaged": {"act": "fix", "args": {"issue": "{item}"},
                                  "status": {"is": "done", "state": "fixed", "says": "fixed it"}}})
    p = project(tmp_path)
    SAID.clear()
    LAST.append(p)
    e = Engine(p, say=SAID.append)
    e.start_all()
    try:
        assert wait_for(lambda: "triage" in e.triggers.at and "fixer" in e.triggers.at, 20)
        p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "it crashes"})
        assert wait_for(lambda: state_of(p, "issue/1") == "fixed", 60)
    finally:
        e.close()
    asked = events(p, "ergostat.action.requested")
    assert asked and all(str(a["data"].get("tool_use") or "").startswith("toolu_") for a in asked)
    made = [x for x in p.events.query(n=None, item="issue/1") if x["type"] in ("issue.triaged", "issue.fixed")]
    assert {x["causedby"] for x in made} == {a["id"] for a in asked}      # each caused by its action's request
    session = asked[0]["data"]["session"]
    Ingester(p, p.model.spec).once()
    got = transcript(p.events.query(n=None, item=session), p)
    calls = [c for x in got["events"] if x["type"] == "claude.tool-use" for c in x["data"]["tool_calls"]]
    notes = {c["name"]: c.get("notes") for c in calls}
    assert notes["mcp__actions__triage"] == [{"item": "issue/1", "how": "id", "via": "its action", "action": next(
        a["item"] for a in asked if a["data"]["action"] == "triage"),
        "changes": [{"field": "state", "from": "new", "to": "triaged"}]}], notes
    assert notes["mcp__actions__fix"][0]["changes"] == [{"field": "state", "from": "triaged", "to": "fixed"}]
    assert "notes" not in json.dumps(p.events.query(n=None, item=session))   # the record's own events unchanged
    # each status line: its claim known by the message that made it (said_in), and the item's hold in that claim's run
    claims = events(p, "ergostat.claim.made")
    assert claims and all(str(c["data"].get("said_in") or "").startswith("msg_") for c in claims)
    status = [ln for x in got["events"] for m in x["data"].get("messages") or ()
              for ln in (m.get("reply") or {}).get("lines") or () if ln["kind"] == "status"]
    assert {(ln["item"], ln["state"]) for ln in status} == {("issue/1", "triaged"), ("issue/1", "fixed")}
    assert all(ln.get("claim") for ln in status)
    vias = sorted(ln["notes"][0]["via"] for ln in status)
    assert vias == ["held this turn, by fixer", "held this turn, by triage"], vias
    # what it held, a frame over its turns: issue/1 held by triage in the first, by fixer in the second
    framed = [[(f["item"], f["via"], f["first"]) for f in t.get("frames") or ()] for t in got["turns"]]
    assert framed[0] == [("issue/1", "held, by triage", True)], framed
    assert ("issue/1", "held, by fixer", True) in framed[1], framed   # a new holder: a new stretch


def test_its_page_readings_name_the_agent_and_its_blocks(tmp_path):
    from ergostat.resident.api import get, reading
    p = project(tmp_path)
    spec = p.model.spec
    assert reading(p, spec, "fixer", "shared as") == "one session of fixer-ai, filling triage and fixer"
    assert reading(p, spec, "fixer", "state item") == "ergostat.resident/fixer-ai"
    code, data = get(p, "triage")
    assert code == 200 and data["agent"] == "fixer-ai" and data["blocks"] == ["triage", "fixer"]
    assert json.dumps(data)


def test_it_hands_off_and_a_fresh_session_takes_both_blocks_up(tmp_path, fake):
    """Past the agent's handoff it writes its state; the next turn, of either block, starts a fresh session from it."""
    from ergostat.resident import HANDOFF, STARTED
    from ergostat.spec.engine import Engine
    fake.rules(context_start=12000, context_step=1000, note="tracking issue/1: high, being fixed",
               rules={"new": {"act": "triage", "args": {"issue": "{item}"},
                              "status": {"is": "done", "state": "triaged", "says": "triaged"}},
                      "triaged": {"act": "fix", "args": {"issue": "{item}"},
                                  "status": {"is": "done", "state": "fixed", "says": "fixed"}}})
    p = project(tmp_path)
    text = (p.model.spec.root / "ergostat.yaml").read_text().replace("resident: {gap: 1s}",
                                                                     "resident: {gap: 1s, handoff: 10000}")
    p = project(tmp_path, text)
    LAST.append(p)
    e = Engine(p, say=SAID.append)
    e.start_all()
    try:
        assert wait_for(lambda: "triage" in e.triggers.at and "fixer" in e.triggers.at, 20)
        p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "it crashes"})
        assert wait_for(lambda: state_of(p, "issue/1") == "fixed", 60)
        assert wait_for(lambda: len(events(p, HANDOFF, item_of("fixer-ai"))) >= 1)
        hows = [x["data"]["how"] for x in events(p, STARTED, item_of("fixer-ai"))]
        assert hows[0] == "fresh" and "handoff" in hows[1:], hows
        given = [g for g in fake.given() if "text" in g and not g["text"].startswith("Your context")]
        assert len({g["session"] for g in given}) == 2          # the second session took up the fixer's turn
    finally:
        e.close()


def test_the_example_passes_check_and_its_panels_answer():
    """examples/resident-agent: one agent, the triage controller and the fixer actuator; its dashboard's queries."""
    import time
    from pathlib import Path

    import yaml

    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    ex = Path(__file__).resolve().parent.parent / "examples" / "resident-agent"
    spec, probs = read(ex / "ergostat.yaml")
    assert [str(x) for x in probs if x.level == "error"] == []
    assert [b.name for b in group(spec, "fixer-ai")] == ["triage", "fixer"]
    standin = json.loads((ex / "sim" / "standin.json").read_text())
    assert set(standin["rules"]) >= {"new", "triaged", "issue/2"}
    p = Project(mdl.load(ex))
    p.events.add("issue.reported", item="issue/1", source="feed", data={"title": "x"})
    doc = yaml.safe_load((ex / "ergostat.yaml").read_text())
    now = time.time()
    for panel in doc["dashboards"]["pair"]["panels"]:
        got = answer(Live(p), p, panel["query"]["model"], {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
        assert not got.get("error"), (panel["name"], got)
