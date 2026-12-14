"""What modelling3 assumed, and the few questions it asks (story 21, numbers/assumptions.py): each choice an object of
ergostat.assumption, the most valuable open ones as Inbox questions, an answer a declared fact the next pass keeps."""

from __future__ import annotations

import time

from ergostat.numbers import assumptions as asm
from ergostat.numbers import dyndraft as dd

from .test_modelling3 import JOBS, _recorded, farm, project

OBSERVED = """\
agents:
  dispatch-decision-controller: {kind: program, external: true}
blocks:
  observed-dispatch-decision: {type: external, agent: dispatch-decision-controller}
"""


def _rival(m: dict, r2: float) -> str:
    """The farm's dispatcher with another stock fitting its decisions at ``r2``: the backlog (correlated stocks in a
    chain, askhuman-2's identifiability)."""
    lp = next(iter(m["loops"].values()))
    lags = m["controllers"][lp["decides"]]["lags"]
    lags["job:submitted"] = {**lags[lp["sensor"]], "r2": r2}
    return lp["decides"]


def test_a_pass_says_its_law_slips_ends_and_the_stock_it_watches(tmp_path):
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    rows = {r["about"]: r for r in asm.drafted(m, p.model.spec, [])}
    slips = rows["slips"]
    assert slips["of"] == "observed-dispatch-decision" and slips["slips"] < asm.PROGRAM, slips
    assert slips["reading"] == "a program could do this" and "its law: action =" in slips["says"]
    end = rows["end"]
    assert end["of"] == "job" and end["says"].startswith("finished: none of the") and end["sure"] == "settled"
    assert rows["sensor"]["sure"] == "settled" and not rows["sensor"].get("ask")      # one candidate: nothing to ask
    _rival(m, 0.97)
    sensor = {r["about"]: r for r in asm.drafted(m, p.model.spec, [])}["sensor"]
    assert sensor["ask"] and sensor["sure"] == "can't tell" and [r["reading"] for r in sensor["readings"]] == [
        "job-started", "job-submitted"], sensor
    assert sensor["value"] > 0 and sensor["lean"] < asm.LEAN                # near even: worth asking, the owner's


def test_a_question_is_asked_in_the_inbox_and_its_answer_is_kept_by_the_next_pass(tmp_path):
    from ergostat.inbox import answer as an
    from ergostat.inbox import entries as en
    from ergostat.inbox import policy
    p = project(tmp_path, JOBS)
    spec = p.model.spec
    m, _ = dd.infer(None, spec, evs=farm())
    decides = _rival(m, 0.99)
    rows = asm.drafted(m, spec, [])
    kept, n = asm.sync(p, rows, {})
    assert n["asked"] == 1 and n["said"] >= 2, n
    again, n2 = asm.sync(p, rows, kept)                                # said once: the same pass writes nothing
    assert n2["asked"] == n2["said"] == 0
    es = [e for e in en.entries(p, spec) if e["kind"] == "ask"]
    assert len(es) == 1, es
    e = es[0]
    assert e["type"] == "question" and [b["label"] for b in e["buttons"]] == ["job-started", "job-submitted"]
    assert e["from"] == {"name": "modelling", "rung": "program"} and e["verbs"] == ["approve", "pick-2"]
    assert policy.choose(p, spec, e, time.time()) is None              # near even: the owner's (asks: structure)
    said = an.answer(p, spec, e["id"], "pick-2")
    assert "job-submitted" in said["said"], said
    assert not [x for x in en.entries(p, spec) if x["kind"] == "ask"]          # answered: no longer asked
    d = asm.declared(p, spec)
    assert d["sensors"] == {decides: "job:submitted"}
    asm.apply(m, d)                                                     # the next pass reads the loop at it
    lp = next(iter(m["loops"].values()))
    assert lp["sensor"] == "job:submitted" and lp["evidence"]["declared"]
    loop = next(x for x in dd.drafts(m, spec) if x["what"] == "loop")
    assert loop["sensor"] == "job-submitted", loop
    kept2, _ = asm.sync(p, [r for r in rows if r["about"] != "sensor"], again, asm.answered_keys(p, spec))
    assert kept2[dd.key_of("sensor", decides)]["state"] == "answered"     # the answer stands, whatever is drafted


def test_policy_answers_a_question_the_record_leans_to_and_says_so(tmp_path):
    from ergostat.inbox import entries as en
    from ergostat.inbox import policy
    p = project(tmp_path, JOBS)
    spec = p.model.spec
    m, _ = dd.infer(None, spec, evs=farm())
    _rival(m, 0.93)                                                     # a margin of 0.05 at R² 0.98: leans 0.75
    asm.sync(p, asm.drafted(m, spec, []), {})
    e = next(x for x in en.entries(p, spec) if x["kind"] == "ask")
    assert e.get("policy_verb") == "approve" and not e.get("owners")
    assert policy.choose(p, spec, e, time.time()) == "approve"
    policy._answer(p, spec, e, "approve", "judge")
    _, _, got = __import__("ergostat.spec.items", fromlist=["x"]).in_states(p.events, spec, asm.KIND, ["answered"],
                                                                            items=True)
    assert [(i.fields["reading"], i.fields["rung"]) for i in got] == [("job-started", "program")]


def test_the_slip_band_and_who_answers_by_policy():
    assert asm.band(0.004) == "a program could do this"
    assert asm.band(0.3) == "follows its law mostly"
    assert asm.band(0.7) == "a relation, perhaps not a controller"
    assert asm.slips([(0, 0, 1), (1, 10, -1), (2, 5, 0)], (5.0, -1.0)) == (0.0, 2)
    assert asm.slips([(0, 0, -1), (1, 10, 1)], (5.0, -1.0)) == (1.0, 2)
    even, leans = {"about": "sensor", "lean": 0.5}, {"about": "sensor", "lean": 0.9}
    assert asm.policy_verb(even, "structure") is None and asm.policy_verb(even, "all") == "approve"
    assert asm.policy_verb(leans, "structure") == "approve" and asm.policy_verb(leans, "owner") is None


def test_the_pages_read_what_was_assumed_by_a_model_query(tmp_path):
    """The materialization page's *What modelling assumed* and a controller's *Its loop, as modelling found it* are the row
    word ``assumptions`` drawn by a table (lib/designs/current.json): configuration, no new component."""
    import json
    from pathlib import Path

    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p = project(tmp_path, JOBS + OBSERVED)
    spec = p.model.spec
    m, _ = dd.infer(None, spec, evs=farm())
    asm.sync(p, asm.drafted(m, spec, []), {})
    design = json.loads((Path(__file__).resolve().parent.parent / "ergostat/web/ui/src/lib/designs/current.json")
                        .read_text())
    flat = lambda ps: [y for x in ps for y in ([x] if "row" not in x else flat(x["panels"]))]   # noqa: E731
    q = {k: next(x for x in flat(design["pages"][k]["panels"]) if x.get("id") == "assumed")["query"]["model"]
         for k in ("materialization", "part-controller")}
    now = time.time()
    rows = lambda text: answer(Live(p), p, text, {}, now - 3600, now, 60, time.monotonic() + 30, False)  # noqa: E731
    said = json.dumps(rows(q["materialization"].replace("$slice", "all | materialization job")), default=str)
    assert "finished: none of the" in said and "observed-dispatch" not in said, said[:2000]
    said = json.dumps(rows(q["part-controller"].replace("$slice", "all | block observed-dispatch-decision")), default=str)
    assert "a program could do this" in said and "it watches job-started" in said and "finished:" not in said, said[:2000]


def test_the_structure_finder_says_what_it_assumed_once_a_pass(tmp_path):
    from ergostat.library.run import modelling3 as m3
    from ergostat.spec import items as its
    p = project(tmp_path, JOBS)
    _recorded(p, farm(days=1.0))
    with m3.own_state():
        got = m3.find(p, 50_000, 1.25, budget=0)
    assert "asked" in got, got
    _, _, items = its.in_states(p.events, p.model.spec, asm.KIND, items=True)
    abouts = {(i.fields.get("about"), i.state) for i in items}
    assert ("slips", "said") in abouts and ("end", "said") in abouts, abouts
    n = len(p.events.query(n=None, type=f"{asm.KIND}.*"))
    with m3.own_state():
        m3.find(p, 50_000, 1.25, budget=0)
    assert len(p.events.query(n=None, type=f"{asm.KIND}.*")) == n          # nothing new said: nothing written
