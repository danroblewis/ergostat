"""The Query page's assistant (the owner, 2026-12-06: "open an AI agent session on the Query page that knows the query and
the panels I'm looking at ... a TENTATIVE change: the page shows what would happen if the change were made"): the
modelling template's `assistant: ask` loop (ergostat/query/assistant.py, previews.py). Each ask an ergostat.query-ask
item; its conversation a session; a change previewed (exact from the record, or simulated from the model) and proposed
as a model change, then applied or denied as that change goes; answered down the ladder, the program first. No test
spends AI: tests/fake_ai.py answers as scripted."""
from __future__ import annotations

import json
import time

from ergostat import model as mdl
from ergostat.numbers import proposals as pr
from ergostat.query import assistant as qa
from ergostat.query import previews as pv
from ergostat.spec.ir import Setpoint
from ergostat.store import Project
from ergostat.web.server import Live

from .test_query_drafter import prompts, scripted
from .test_series import MODEL


def project(tmp_path, ai: bool = False, assistant: str | None = "ask") -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    w = {"ai": "true" if ai else "false", "ai-daily": "5", **({"assistant": assistant} if assistant else {})}
    text = MODEL + "uses:\n  modelling:\n    use: modelling\n    with:\n" + "".join(f"      {k}: {v}\n" for k, v in w.items())
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for n in range(4):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 600 + n, data={"size": n * 10 if n else "big"})
    return p


def ask(p, words: str, conv: str = "conv01", query: str = "all | materialization pr | items | as table") -> dict:
    a, code, out = qa.begin(Live(p), p, {"text": words, "conversation": conv, "context": {"query": query}}, 3600.0)
    assert code == 202, out
    qa.work(a)
    return next(x for x in qa.asks_of(p, p.model.spec, conv) if x["id"] == out["id"])


def test_the_template_declares_the_role_its_blocks_and_its_materialization(tmp_path):
    spec = project(tmp_path).model.spec
    assert qa.RULE in spec.blocks and qa.AI not in spec.blocks          # (ai: false: the program rung alone)
    assert {"asks-open", "changes-asked-waiting"} <= set(spec.stocks)
    assert {"asks-made", "asks-answered", "changes-asked", "changes-asked-applied", "changes-asked-denied",
            "asks-failed"} <= set(spec.flows)
    assert qa.MATERIALIZATION in spec.items
    from ergostat.claims.record import rung_of
    assert rung_of(spec, qa.RULE) == "program"
    with_ai = project(tmp_path / "ai", ai=True).model.spec
    assert rung_of(with_ai, qa.AI) == "ai" and "asks-answered-by-ai" in with_ai.flows
    off = project(tmp_path / "off", assistant=None).model.spec
    assert qa.RULE not in off.blocks and qa.MATERIALIZATION not in off.items and "asks-open" not in off.stocks


def test_the_program_reads_its_forms_and_nothing_else(tmp_path):
    spec = project(tmp_path).model.spec
    assert qa.read("set goal few-in-review to <= 1", spec) == {"what": "goal", "goal": "few-in-review", "op": "<=",
                                                               "value": 1.0}
    assert qa.read("goal few-in-review at 3", spec)["op"] == "<="           # (its own op kept)
    assert qa.read("make pr.size a number", spec) == {"what": "field", "materialization": "pr", "field": "size", "type": "number"}
    assert qa.read("make size of pr an integer", spec)["type"] == "integer"
    assert qa.read("show it as table", spec) == {"what": "shape", "shape": "table"}
    assert qa.read("What is on this page?", spec) == {"what": "describe"}
    assert qa.read("set goal nope to 3", spec) is None                      # (a part the model does not have)
    assert qa.read("why is it slow", spec) is None
    assert qa.with_shape("all | materialization pr | items | as table", "series") == "all | materialization pr | items | as series"
    assert qa.with_shape("all | materialization pr", "table") == "all | materialization pr | as table"


def test_off_nothing_is_asked(tmp_path):
    p = project(tmp_path, assistant=None)
    a, code, out = qa.begin(Live(p), p, {"text": "hi", "conversation": "conv01"}, 3600.0)
    assert a is None and code == 409 and out["off"]
    assert qa.get(p, {})["on"] is False
    p2 = project(tmp_path / "on")
    assert qa.begin(Live(p2), p2, {"text": "hi", "conversation": "NO"}, 3600.0)[1] == 400


def test_what_the_page_shows_is_answered_in_a_session_by_the_program(tmp_path):
    p = project(tmp_path)
    x = ask(p, "what is on this page")
    assert x["state"] == "answered" and x["rung"] == "program" and x["block"] == qa.RULE
    assert "all | materialization pr | items | as table" in x["answer"] and "4 rows" in x["answer"]
    assert x["answer"].startswith("*Given:* the query `all | materialization pr | items | as table`, 1 section")
    assert not ask(p, "what is on this page")["answer"].startswith("*Given:*")    # (said once, first)
    # its conversation: a session, the owner's words and the answer as claude.* lines (the Transcript draws them)
    evs = p.events.query(n=None, item=qa.session_of("conv01"))
    said = [m["text"] if "text" in m else m.get("head") for e in evs for m in (e["data"].get("messages") or [])]
    assert any("what is on this page" in str(s) for s in said) and len(said) == 4     # (two asks, two answers)
    assert p.events.query(n=None, item=qa.RULE, type="agent.ran")               # (a run of its block, its rung said)
    assert p.events.query(n=None, item=qa.RULE, type="agent.started")[0]["data"]["rung"].startswith("program")
    from ergostat.messages import record as mr
    assert mr.get(p, x["message"])["state"] == "answered"                      # (the owner's words: a message, answered)


def test_without_ai_an_ask_it_cannot_read_is_told_what_it_reads(tmp_path):
    x = ask(project(tmp_path), "why is review slow")
    assert x["state"] == "answered" and "set goal NAME" in x["answer"] and x["how"] == "not read"


def test_a_goal_held_at_a_setpoint_on_its_own_readings_counts_with_the_engines_hysteresis(tmp_path):
    spec = project(tmp_path).model.spec
    g = spec.goals["few-in-review"]                                            # <= 2, tolerance 1
    vals = [1, 2, 4, 3.5, 2.5, 1, 4, 1, None, 1]
    times = list(range(len(vals)))
    assert pv._stretches(vals, times, g, g.hold) == (2, 4.0, 9)              # (off past 3; 2.5 still off: back within 2)
    assert pv._stretches(vals, times, g, Setpoint("<=", 0.5)) == (1, 8.0, 9)  # (off past 1.5, never back within 0.5)


def test_a_setpoint_asked_for_is_previewed_exactly_and_simulated_then_proposed(tmp_path):
    p = project(tmp_path)
    x = ask(p, "set goal few-in-review to <= 1")
    assert x["state"] == "previewed" and x["change"], x.get("answer")
    exact, sim = x["preview"]
    assert exact["how"] == "exact" and exact["would"]["setpoint"] == "<= 1" and exact["was"]["setpoint"] == "<= 2"
    assert sim["how"] == "simulated" and "honesty" in sim
    names = [s["name"] for s in sim["scenarios"]]
    assert names == ["as things are", "arrivals ×3", "an outage", "a cost spike ×3"]
    assert "*Exact, from the record:*" in x["answer"] and "*Simulated, from the model:*" in x["answer"]
    assert "Honesty" in x["answer"] and f"ergostat.model-change/{x['change']}" in x["answer"]
    c = pr.stored(p)[x["change"]]                                              # proposed, by the block, the owner's
    assert c["made_by"] == qa.RULE and c["kind"] == "control" and "few-in-review" in c["title"]   # words its evidence
    assert '+     hold: "<= 1"' in c["edit"]["diff"]


def test_a_type_asked_for_refolds_the_objects_into_a_scratch_copy_and_says_what_would_not_fit(tmp_path):
    p = project(tmp_path)
    got = pv.refold(p, p.model.spec, "pr", "size", "number")
    assert got["objects"] == 4 and got["misfit"] == 1 and got["refused"] == 1 and got["differ"] == 1
    assert "pr/0" in got["examples"][0]
    x = ask(p, "make pr.size a number")
    assert x["preview"][0]["how"] == "exact"
    assert x["state"] in ("previewed", "failed")
    edit = qa.field_edit(p.model.spec, "pr", "size", "number")
    assert "size: {type: number}" in edit["diff"] and "@@ ergostat.yaml:6" in edit["diff"]   # (added under fields:)
    assert "type: integer" in qa.field_edit(p.model.spec, "pr", "state", "integer")["diff"]


def test_the_ai_rung_answers_what_the_program_does_not_read_and_says_a_change_in_its_words(tmp_path, monkeypatch):
    p = project(tmp_path, ai=True)
    f = scripted(tmp_path, monkeypatch, [
        {"answer": "Two prs wait in review; the goal allows two."},
        {"change": "set goal few-in-review to <= 1", "why": "fewer waiting, as you asked"},
    ])
    x = ask(p, "how many are waiting?")
    assert x["state"] == "answered" and x["rung"] == "ai" and "Two prs wait" in x["answer"]
    said = prompts(f)
    assert "## The page" in said[0] and "all | materialization pr | items | as table" in said[0]
    assert "few-in-review holds stock.in-review <= 2" in said[0] and "how many are waiting?" in said[0]
    y = ask(p, "make fewer wait")
    assert y["state"] == "previewed" and y["rung"] == "ai" and y["preview"][0]["how"] == "exact"
    assert y["block"] == qa.RULE                         # (carried out by the program, in a run of its own)
    lines = [str(m) for e in p.events.query(n=None, item=qa.session_of("conv01")) for m in e["data"].get("messages") or []]
    assert any("fewer waiting, as you asked" in x for x in lines)
    assert "Earlier in this conversation" in prompts(f)[1]
    assert pr.stored(p)[y["change"]]["made_by"] == qa.RULE
    assert len(p.events.query(n=None, item=qa.AI, type="agent.ran")) == 2


def test_an_asks_change_dismissed_is_denied_and_the_page_reads_it(tmp_path):
    p = project(tmp_path)
    x = ask(p, "set goal few-in-review to <= 1")
    pr.dismiss(p, x["change"], "not now")
    got = qa.get(p, {"conversation": ["conv01"]})
    assert got["on"] and [a["state"] for a in got["asks"]] == ["denied"]
    assert json.dumps(got)                                                      # (the page's answer is plain JSON)
