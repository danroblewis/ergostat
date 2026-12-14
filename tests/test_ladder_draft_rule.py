"""A rule drafted for an AI role with no AI (ergostat/ladder/inputs.py, ladder/draft/rule.py, offer.py, run.py;
docs/proposals/role-decomposition.md phase 2): the role's runs are kept only while modelling drafts replacements
(``ladder: draft``); a lookup or threshold on one or two input fields that reproduces 95% of them is replayed and
offered in the Inbox; approved, it is a block of its own that shadows the role, and agrees with it there."""

import sys
import textwrap

from ergostat import model as mdl
from ergostat.inbox import answer, entries
from ergostat.ladder import inputs
from ergostat.ladder import readings as rd
from ergostat.ladder.draft import offer, rule
from ergostat.ladder.draft import run as dr
from ergostat.spec.engine import Engine
from ergostat.store import Project

PY = sys.executable

ROLE = """
import json, sys
ctx = json.loads(sys.stdin.read().strip().splitlines()[-1])
ev = ctx["event"]
kind = {"pro": "priority", "free": "queue"}.get(ev["data"]["plan"], "review")
print(json.dumps({"decision": kind}))
print(json.dumps({"event": "ticket.sorted", "item": ev["item"], "data": {"queue": kind}}))
"""


def project(tmp_path, ladder: str = "draft", accept: str = "owner", programs: str = "ask") -> Project:
    (tmp_path / "role.py").write_text(ROLE)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""
        name: t
        uses:
          modelling: {{use: modelling, with: {{ladder: {ladder}, accept: {accept}, drafted-programs: {programs}}}}}
        materializations:
          ticket:
            query: type.startswith('ticket.')
            fields:
              plan: {{}}
              queue: {{}}
        blocks:
          triage:
            type: ai
            description: sorts each ticket into a queue
            prompt: Sort the ticket into a queue by its customer's plan.
            run: {PY} role.py
            every: 1h
        """))
    return Project(mdl.load(tmp_path))


PLANS = ["pro", "free", "free", "team", "pro", "free"]


def runs(p, n: int, start: int = 0) -> None:
    e = Engine(p, say=lambda s: None)
    for i in range(start, start + n):
        ev = p.events.add("ticket.opened", item=f"ticket/{i}", source="desk", data={"plan": PLANS[i % len(PLANS)],
                                                                                    "seats": i})
        e.run_block(p.model.spec.blocks["triage"], "event", extra={"event": ev})


def test_runs_are_kept_only_while_modelling_drafts_replacements(tmp_path):
    p = project(tmp_path, ladder="off")
    runs(p, 3)
    assert inputs.count(p, "triage") == 0 and not inputs.on(p.model.spec)
    p = project(tmp_path)
    runs(p, 3)
    got = inputs.kept(p, "triage")
    assert len(got) == 3 and got[0]["input"]["event"]["data"]["plan"] == "pro"
    assert got[0]["made"]["verdict"] == "priority"
    assert got[0]["made"]["events"] == [{"type": "ticket.sorted", "item": "ticket/0", "data": {"queue": "priority"}}]
    assert not inputs.eligible(p.model.spec, "role-drafter")       # modelling's own blocks are never drafted for


def test_kept_runs_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(inputs, "MOST", 4)
    p = project(tmp_path)
    runs(p, 7)
    got = inputs.kept(p, "triage")
    assert [k["input"]["event"]["item"] for k in got] == ["ticket/3", "ticket/4", "ticket/5", "ticket/6"]


def kept(pairs):
    return [{"run": str(i), "input": {"event": {"item": f"t/{i}", "data": d}},
             "made": {"outs": {}, "verdict": v, "events": [{"type": "t.sorted", "item": f"t/{i}", "data": {"q": v}}]}}
            for i, (d, v) in enumerate(pairs)]


def test_the_distiller_finds_a_lookup_and_never_a_field_unique_to_each_run():
    ks = kept([({"plan": p, "id": i}, {"pro": "a", "free": "b"}.get(p, "c")) for i, p in enumerate(PLANS * 4)])
    r = rule.distill(ks)
    assert r["kind"] == "lookup" and r["fields"] == ["event.data.plan"] and r["reproduced"] == [24, 24]
    got = rule.lines(rule.decide(r, {"event": {"item": "t/99", "data": {"plan": "free"}}}), "t/99")
    assert got == [{"decision": "b"}, {"event": "t.sorted", "item": "t/99", "data": {"q": "b"}}]


def test_the_distiller_finds_a_threshold_on_a_number():
    ks = kept([({"seats": s}, "big" if s >= 50 else "small") for s in range(0, 100, 4)])
    r = rule.distill(ks)
    assert r["kind"] == "threshold" and r["fields"] == ["event.data.seats"] and 44 < r["at"] < 52
    assert r["reproduced"][0] == r["reproduced"][1]


def test_a_role_that_drafts_or_acts_gets_no_rule():
    ks = kept([({"plan": "pro"}, "a")] * 3)
    ks[1]["made"]["actions"] = [{"action": "refund", "args": {}}]
    assert rule.distill(ks) is None


def test_a_rule_is_drafted_replayed_offered_and_once_approved_shadows_the_role(tmp_path):
    p = project(tmp_path)
    runs(p, dr.MIN_KEPT - 1)
    assert dr.run(p)["drafted"] == [] and offer.pending(p, p.model.spec, "triage") is None   # (too few kept)
    runs(p, 1, start=dr.MIN_KEPT - 1)
    got = dr.run(p)
    assert got["drafted"] == [{"role": "triage", "rung": "rule", "candidate": "triage-rule",
                               "said": f"agreed on {dr.MIN_KEPT} of the {dr.MIN_KEPT} kept runs"}]
    assert (tmp_path / "drafted" / "triage.rule.json").is_file()
    (e,) = [x for x in entries.entries(p) if x["id"] == "ladder/triage:draft"]
    assert "a lookup on event.data.plan" in e["summary"] and "+    drafted: role-drafter" in e["change"]["diff"]
    assert "moving: {to: triage-rule, phase: shadow, sample: 1}" in e["change"]["diff"]
    assert e["evidence"]["why"].startswith(f"Replayed on triage's kept runs: agreed on {dr.MIN_KEPT} of the")
    assert dr.run(p)["drafted"] == []                                  # one draft waits: not drafted again
    answer.answer(p, p.model.spec, e["id"], "approve")
    p = Project(mdl.load(tmp_path))
    spec = p.model.spec
    assert spec.blocks["triage"].moving.to == "triage-rule" and spec.blocks["triage"].moving.phase == "shadow"
    c = spec.blocks["triage-rule"]
    assert c.drafted == "role-drafter" and spec.agents[c.agent].kind == "rule" and c.every == 3600.0
    assert not [x for x in entries.entries(p) if x["id"] == "ladder/triage:draft"]
    runs(p, 6, start=100)                                              # the rule decides beside each run, compared
    r = rd.readings(p, spec, "triage")
    assert r["phase"] == "shadow" and r["agreement"]["said"] == "matched 6 of the 6 sampled"
    assert r["fields"]["fields"]["ticket.queue"] == {"agreed": 6, "n": 6}
    assert len(p.events.query(n=None, type="ticket.sorted")) == dr.MIN_KEPT + 6   # the rule's events never recorded


def test_a_draft_dropped_is_not_drafted_again_that_week(tmp_path):
    p = project(tmp_path)
    runs(p, dr.MIN_KEPT)
    dr.run(p)
    answer.answer(p, p.model.spec, "ladder/triage:draft", "deny")
    assert offer.pending(p, p.model.spec, "triage") is None
    assert dr.due(p, p.model.spec, "triage", __import__("time").time()) == "its last draft was dismissed this week"
    assert "moving" not in (tmp_path / "ergostat.yaml").read_text()


def test_accept_all_answers_a_drafted_rule_by_policy(tmp_path):
    from ergostat.inbox import policy
    p = project(tmp_path, accept="all")
    runs(p, dr.MIN_KEPT)
    dr.run(p)
    got = policy.run(p)
    assert [x["id"] for x in got["answered"]] == ["ladder/triage:draft"]
    p = Project(mdl.load(tmp_path))
    assert p.model.spec.blocks["triage"].moving.to == "triage-rule"
    moved = p.events.query(n=None, type="ladder.moved")[-1]
    assert moved["data"]["to"] == {"rung": "ai", "phase": "shadow", "candidate": "triage-rule"}


def test_an_event_about_an_item_an_input_field_names_is_reproduced_for_each_input():
    ks = [{"run": str(i), "input": {"event": {"item": None, "data": {"ticket": {"id": 100 + i, "category": c}}}},
           "made": {"outs": {}, "verdict": None, "events": [{"type": "ticket.routed", "item": f"ticket/{100 + i}",
                                                            "data": {"queue": {"bug": "Eng"}.get(c, "Support")}}]}}
          for i, c in enumerate(["bug", "howto", "bug", "billing"] * 6)]
    r = rule.distill(ks)
    assert r["fields"] == ["event.data.ticket.category"] and r["reproduced"] == [24, 24]
    ctx = {"event": {"data": {"ticket": {"id": 7, "category": "bug"}}}}
    assert rule.lines(rule.decide(r, ctx), None, rule.fields(ctx)) == \
        [{"event": "ticket.routed", "item": "ticket/7", "data": {"queue": "Eng"}}]


# ---- a rule an event rule can say: drafted as type: emit (docs/proposals/block-type-names.md §3)

ONLY_EVENTS = """
import json, sys
ctx = json.loads(sys.stdin.read().strip().splitlines()[-1])
ev = ctx["event"]
kind = {"pro": "priority", "free": "queue"}.get(ev["data"]["plan"])
if kind:
    print(json.dumps({"event": "ticket.sorted", "item": ev["item"], "data": {"queue": kind, "by": "rule"}}))
"""


def test_a_lookup_saying_one_event_or_nothing_is_said_as_an_emit_block():
    ks = [{"run": str(i), "input": {"event": {"item": f"t/{i}", "data": {"plan": p}}},
           "made": {"outs": {}, "verdict": None, "events": [] if p == "team" else
                    [{"type": "t.sorted", "item": f"t/{i}", "data": {"q": {"pro": "a"}.get(p, "b"), "by": "r"}}]}}
          for i, p in enumerate(PLANS * 4)]
    r = rule.distill(ks)
    em = rule.as_emit(r)
    assert em["event"] == "t.sorted" and "item" not in em and em["data"]["by"] == '"r"', em
    assert "data.plan" in em["when"] and "data.plan" in em["data"]["q"], em
    c = rule.emitter(em)
    for k in ks:
        ctx = k["input"]
        assert rule.emit_lines(c, ctx) == rule.lines(rule.decide(r, ctx), rule.item_of(ctx), rule.fields(ctx))
    assert rule.as_emit({**r, "default": {"outs": {}, "verdict": "x", "events": []}}) is None   # a decision: no emit


def test_a_role_that_only_says_an_event_gets_its_rule_drafted_as_type_emit(tmp_path):
    p = project(tmp_path)
    (tmp_path / "role.py").write_text(ONLY_EVENTS)
    runs(p, dr.MIN_KEPT)
    got = dr.run(p)
    assert got["drafted"] and got["drafted"][0]["rung"] == "rule", got
    assert not (tmp_path / "drafted" / "triage.rule.json").exists()          # no file, no process: all in its emit:
    (e,) = [x for x in entries.entries(p) if x["id"] == "ladder/triage:draft"]
    assert "+    type: emit" in e["change"]["diff"] and "type: emit" in e["change"]["summary"], e["change"]
    answer.answer(p, p.model.spec, e["id"], "approve")
    p = Project(mdl.load(tmp_path))
    spec = p.model.spec
    c = spec.blocks["triage-rule"]
    assert c.type == "emit" and c.event_rule and c.agent is None and "drafted-rule" not in spec.agents
    from ergostat.claims.record import rung_of
    assert rung_of(spec, "triage-rule") == "rule"
    runs(p, 6, start=100)                                              # it says its event beside each run, compared
    r = rd.readings(p, spec, "triage")
    assert r["phase"] == "shadow" and r["agreement"]["said"] == "matched 6 of the 6 sampled", r["agreement"]
