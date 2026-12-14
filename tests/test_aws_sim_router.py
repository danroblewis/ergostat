"""The ladder's example in examples/aws-sim (README, *The ladder's example*): the ticket router, an AI role of the
example's own started by each new helpdesk ticket, its decision an event the materialization routed-ticket folds into the
ticket's queue. With AI off its free stand-in (route_ticket.py, run as ``ERGOSTAT_AI``) routes by the ticket's category,
costs nothing, and gives modelling's role drafter runs it drafts a rule from with no AI. No test spends AI."""

import shutil
import sys
from pathlib import Path

from ergostat import model as mdl
from ergostat.ladder import inputs
from ergostat.ladder.draft import run as dr
from ergostat.spec import engine as eng_mod
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project

ROOT = Path(__file__).resolve().parent.parent
CATS = ["billing", "bug", "howto", "access", "outage", "feature", "slow"]
TEAM = {"billing": "billing", "bug": "engineering", "outage": "engineering", "slow": "engineering",
        "howto": "support", "access": "support", "feature": "support"}


def quiet(d: Path) -> Project:
    shutil.copytree(ROOT / "examples" / "aws-sim", d)
    (d / "ergostat.yaml").write_text((d / "ergostat.example.yaml").read_text().replace("ai: true", "ai: false"))
    return Project(mdl.load(d))


def test_the_router_is_a_role_the_drafter_drafts_for_and_the_example_checks_clean(tmp_path):
    p = quiet(tmp_path / "chirp")
    spec = p.model.spec
    assert not [x for x in p.model.problems if x.level == "error"], p.model.problems
    b = spec.blocks["route-ticket"]
    assert b.type == "ai" and b.on.events == ["helpdesk.webhook"] and b.on.where == {"type": "ticket.created"}
    assert inputs.on(spec) and inputs.eligible(spec, "route-ticket")
    found = {x.code for x in p.model.problems if "route-ticket" in str(x) or "router" in str(x) or "routed" in str(x)}
    assert not found & {"ai-unbounded", "no-visible-effect", "missing-feedback", "no-description"}, found


def test_its_stand_in_routes_each_ticket_and_the_role_drafter_drafts_a_rule_with_no_ai(tmp_path, monkeypatch):
    p = quiet(tmp_path / "chirp")
    monkeypatch.chdir(tmp_path / "chirp")
    monkeypatch.setattr(eng_mod, "AI_COMMAND", f"{sys.executable} route_ticket.py")
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["route-ticket"]
    for i in range(dr.MIN_KEPT + 4):
        cat = CATS[i % len(CATS)]
        ev = p.events.add("helpdesk.webhook", source="helpdesk-feed",
                          data={"type": "ticket.created", "ticket": {"id": 900 + i, "subject": f"about {cat}",
                                                                     "category": cat, "priority": "normal"}})
        e.run_block(b, "event", extra={"event": ev})
    got = p.events.query(n=None, type="ticket.routed")
    assert len(got) == dr.MIN_KEPT + 4 and got[0]["item"] == "ticket/900" and got[0]["data"] == {"queue": "billing"}
    it = its.one(p.events, p.model.spec, "ticket/901", "routed-ticket")
    assert it is not None and it.fields["queue"] == TEAM["bug"]
    assert not p.events.query(n=None, type="agent.failed")
    out = dr.run(p, ai=False)
    assert [(x["role"], x["rung"]) for x in out["drafted"]] == [("route-ticket", "rule")], out


def test_the_ladder_says_the_routers_next_step_a_drafted_candidate(tmp_path):
    from ergostat.ladder import moves
    p = quiet(tmp_path / "chirp")
    got = moves.next_step(p, p.model.spec, "route-ticket")
    assert got == {"step": "a cheaper candidate drafted for it (a rule, else a program)",
                   "when": f"0 runs kept of the {dr.MIN_KEPT} a draft needs"}
    assert moves.next_step(p, p.model.spec, "helpdesk-feed") is None
