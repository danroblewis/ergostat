"""The first move down the ladder: a person helped by an AI (ergostat/assist.py; the ladder's contract). A person
block with `moving: {to: CANDIDATE, phase: assist}`: on an Inbox entry it is asked to answer, opened, the candidate
proposes questions (shown at once) and decides (recorded at once as ladder.decided, shown only after the person
answers); the answer records ladder.compared, folded into the role's agreement. AI off: nothing runs, and it says so.
No test spends AI: tests/fake_ai.py answers as scripted."""
from __future__ import annotations

from ergostat import assist
from ergostat import model as mdl
from ergostat.inbox import answer as ia
from ergostat.inbox import entries as en
from ergostat.store import Project
from ergostat.web.server import Live

from .test_query_drafter import prompts, scripted

ROLE = """
stocks:
  tickets: {unit: tickets}
flows:
  triaged: {from: tickets, unit: tickets}
blocks:
  triage:
    type: person
    ask: Triage the new tickets
    out: flow.triaged
    moving: {to: triage-ai, phase: assist}
  triage-ai:
    type: ai
    prompt: Triage the new tickets as the person would.
"""

SAID = {"questions": ["How many tickets came in today?", "Which tickets waited longest?", "Who filed most of them?"],
        "decision": {"done": 3, "why": "three tickets are new and none is urgent"}}


def project(tmp_path, ai: bool = True, more: str = "", pages: bool = False) -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text(
        "name: t\n" + ROLE + more + f"uses:\n  modelling:\n    use: modelling\n    with:\n      ai: {str(ai).lower()}\n"
        "      ai-daily: 5\n" + ("      pages: ask\n" if pages else ""))
    return Project(mdl.load(tmp_path))


def ask(p) -> str:
    """The person block asked, as the engine asks it: the Inbox entry's item id."""
    ev = p.events.add("person.asked", item="triage", source="ergostat", data={"command": 1, "ask": "Triage the new tickets"})
    en.entries(p, p.model.spec)
    return f"ergostat.inbox/person/triage@{ev['seq']}"


def test_the_decision_is_recorded_before_the_answer_and_shown_after(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [SAID])
    item = ask(p)
    got = assist.run(Live(p), p, item)
    assert got == {"assisted": True, "ran": True, "decided": True}
    d = assist.decided(p, "triage", item)
    assert d["item"] == "ergostat.ladder/triage" and d["data"]["decision"]["done"] == 3
    assert d["data"]["by"] == "triage-ai" and d["data"]["phase"] == "assist" and d["data"]["about"] == item
    assert d["data"]["run"] and len(d["data"]["questions"]) == 3
    assert "Triage the new tickets" in prompts(f)[0]
    assert p.events.query(n=None, item="triage-ai", type="agent.ran")       # its run, with its rung, in the costs
    # once an entry: opened again, nothing runs
    assert assist.run(Live(p), p, item) == {"assisted": True, "decided": True} and len(prompts(f)) == 1
    # before the answer: the questions shown, the decision not
    x = assist.rows(p, p.model.spec, item)
    assert x["state"] == "decided" and "decision" not in x and "after you answer" in x["said"]
    assert x["phase"] == "person, AI assisting"
    qs = [assist.question_link(q) for q in x["questions"]]
    assert len(qs) == 3 and qs[0].startswith("/query?source=model&q=%23%20How%20many") and qs[0].endswith("%21%21make")
    # the person answers: compared, revealed
    ia.answer(p, p.model.spec, item.split("/", 1)[1], "done", n=2)
    c = assist.compared(p, "triage", item)
    assert c["data"]["agree"] is False and c["data"]["incumbent"] == {"decision": {"done": 2.0}, "by": "owner"}
    x = assist.rows(p, p.model.spec, item)
    assert x["state"] == "revealed" and x["decision"] == "done 3" and "none is urgent" in x["why"] and x["agree"] is False
    assert "you said 2" in x["said"]


def test_agreement_is_folded_over_the_last_n(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [SAID])
    for n in (3, 3, 1):
        item = ask(p)
        assist.run(Live(p), p, item)
        ia.answer(p, p.model.spec, item.split("/", 1)[1], "done", n=n)
    assert assist.agreement(p, "triage") == (2, 3)
    assert assist.agreement(p, "triage", n=1) == (0, 1)
    assert assist.agreement_words(p, "triage") == "matched 2 of the last 3"


def test_the_cli_answer_compares_too(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [SAID])
    item = ask(p)
    assist.run(Live(p), p, item)
    ia.person_done(p, p.model.spec, p.model.spec.blocks["triage"], 3)          # ergostat block triage --done 3
    assert assist.compared(p, "triage", item)["data"]["agree"] is True


def test_ai_off_says_so_and_nothing_runs(tmp_path, monkeypatch):
    p = project(tmp_path, ai=False)
    f = scripted(tmp_path, monkeypatch, [SAID])
    item = ask(p)
    got = assist.run(Live(p), p, item)
    assert got["assisted"] and "AI is off" in got["off"] and not prompts(f)
    x = assist.rows(p, p.model.spec, item)
    assert x["state"] == "off" and "AI is off" in x["said"]
    assert not p.events.query(n=None, type="ladder.decided")


def test_an_entry_of_no_role_in_assist_runs_nothing(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [SAID])
    assert assist.run(Live(p), p, "ergostat.inbox/change/abc") == {"assisted": False}
    assert not prompts(f)


def test_the_model_query_reads_it(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [SAID])
    item = ask(p)
    assist.run(Live(p), p, item)
    from ergostat.query.drafter import run_query
    got = run_query(Live(p), p, "model", "all | item $item | questions | as table", "", 3600, {"item": item})
    assert not got.get("error"), got
    assert len(got["rows"]) == 3
    got = run_query(Live(p), p, "model", "all | item $item | assist | as table", "", 3600, {"item": item})
    assert not got.get("error"), got and len(got["rows"]) == 1


def test_the_roles_phase_and_agreement_are_readings(tmp_path, monkeypatch):
    p = project(tmp_path)
    scripted(tmp_path, monkeypatch, [SAID])
    for n in (3, 1):
        item = ask(p)
        assist.run(Live(p), p, item)
        ia.answer(p, p.model.spec, item.split("/", 1)[1], "done", n=n)
    from ergostat.query.drafter import run_query
    q = ("all | where kind = block and ladder | show name, ladder phase, moving to, agreement said, "
         "agreement share, sampled | as table")
    got = run_query(Live(p), p, "model", q, "", 3600, {})
    assert not got.get("error"), got
    assert got["rows"] == [["block.triage", "triage", "assist", "triage-ai", "matched 1 of the 2 sampled", 0.5, 2]]
    for gone in ("phase", "agreement", "agreed", "compared"):       # assist's own, said once by the ladder's
        got = run_query(Live(p), p, "model", f"all | where kind = block | show {gone} | as table", "", 3600, {})
        assert got.get("error") and f"{gone} is not a reading of these parts" in str(got["error"]), (gone, got)


def test_with_pages_on_a_question_opens_its_page_drafted_and_is_recorded_as_suggested(tmp_path, monkeypatch):
    from ergostat.query import pagedrafter as pd
    from ergostat.spec import items as its
    p = project(tmp_path, pages=True)
    page = {"dashboard": {"title": "New tickets", "panels": [
        {"title": "Its role's blocks", "source": "model", "kind": "table", "query": "all | where kind = block | show name | as table"},
        {"title": "How many blocks", "source": "model", "kind": "stat", "query": "all | where kind = block | show name | as table"}]}}
    f = scripted(tmp_path, monkeypatch, [SAID, page])
    item = ask(p)
    assist.run(Live(p), p, item)
    x = assist.rows(p, p.model.spec, item)
    link = assist.question_link(x["questions"][0], "", x["about"], x["candidate"], assist.pages_on(p.model.spec))
    assert link == f"/{item}?ask=How%20many%20tickets%20came%20in%20today%3F&from=triage-ai"
    got = pd.answer(Live(p), p, {"investigate": item, "question": SAID["questions"][0], "suggested": "triage-ai"})
    assert got["ok"] and got["question"] == SAID["questions"][0] and len(got["panels"]) == 2
    assert "How many tickets came in today?" in prompts(f)[1] and "triage" in prompts(f)[1]
    q = its.one(p.events, p.model.spec, got["of"])
    assert q.fields.get("investigated") == item and q.fields.get("suggested") == "triage-ai"
