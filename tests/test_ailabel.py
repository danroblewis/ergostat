"""AI labels the programs' candidates (numbers/ailabel.py, insight report §5 step 7): the candidates are the programs'
(controller families, reactions), labellers answer by id, a loop is accepted only on unanimity plus a program re-check,
a split or a disagreement with a program's test is a question for the Inbox, and nothing is asked twice for the same
candidates. The labellers are stand-ins here (no AI, no money)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from ergostat.numbers import ailabel as al
from ergostat.numbers import dyninfer

BENCH = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench"
sys.path.insert(0, str(BENCH))

import dyngen  # noqa: E402


def _model(case: str = "fulfil", seed: int = 7, n: int = 5000):
    recs, _key, _dyn = dyngen.make(case, seed, n)
    events, materializations = [], {}
    for i, (t, src, typ, data, of) in enumerate(recs):
        eid = f"e{i:06d}"
        events.append({"id": eid, "time": dyngen.T0 + t, "type": typ, "source": src, "item": None, "data": data})
        for ty, o, s in of:
            materializations.setdefault(ty, {}).setdefault(eid, {})[str(o)] = s
    ps = [{"name": ty, "members": m} for ty, m in materializations.items()]
    cut = events[int(len(events) * 0.6) - 1]["time"]
    return dyninfer.infer(events, ps, cut)


_BUILT: dict = {}


def _fresh():
    """The fulfil model, built once and copied for each use (the steps change the model they are given)."""
    import copy
    if "m" not in _BUILT:
        _BUILT["m"] = _model("fulfil")
    return copy.deepcopy(_BUILT["m"])


@pytest.fixture()
def fulfil():
    return _fresh()


def _ids(m):
    return {n: x["id"] for n, x in al.stock_rows(m).items()}, {n: x["id"] for n, x in al.flow_rows(m).items()}


def _stand_in(answer_of, cost: float = 0.01):
    """A labeller answering ``answer_of(prompt, k)`` (k: which call), as ``modeller.call`` does."""
    calls = []

    def call(text, model, timeout):
        calls.append(text)
        return {"result": json.dumps(answer_of(text, len(calls) - 1)), "usd": cost, "seconds": 0.1}
    call.calls = calls
    return call


def test_the_candidates_are_the_programs_and_name_nothing_the_record_does_not(fulfil):
    rws = al.rows(fulfil)
    assert [r["decides"] for r in rws] == ["shop/dispatch.run"]       # (the conveyor reading: no valves, no candidate)
    r = rws[0]
    assert r["valves"] and r["evidence"] and r["program"][0]["claim"] == "kept"
    text = al.prompt(fulfil, rws)
    assert "C1" in text and "S1" in text and "Answer ONLY with JSON" in text
    assert al.prompt(fulfil, rws, seed=1) != text or len(rws) == 1  # (another order for another labeller)


def test_a_unanimous_setpoint_replaces_only_a_line_crossing_within_the_levels_kept(fulfil):
    m = _fresh()
    s, _ = _ids(m)
    lp = m["loops"]["loop:shop/dispatch.run"]
    ans = {"labels": [{"id": "C1", "role": "controller", "why": "drains packed",
                       "loops": [{"sensor": s[lp["sensor"]], "valves": [], "sign": lp["sign"], "lag_s": 150,
                                  "setpoint": 0}]}]}
    call = _stand_in(lambda t, k: ans)
    lab = al.label(m, call=call, n=3)
    assert len(call.calls) == 3
    assert lab["counts"]["confirmed"] == 1
    from ergostat.numbers import dyndraft as dd
    sp, how = dd.setpoint(m, lp)
    assert sp == 0 and how.startswith("labelled: 3 of 3")


def test_a_split_is_a_question_never_a_loop(fulfil):
    m = _fresh()
    s, _ = _ids(m)
    before = set(m["loops"])
    other = next(n for n in m["stocks"] if n != m["loops"]["loop:shop/dispatch.run"]["sensor"])

    def ans(t, k):
        return {"labels": [{"id": "C1", "role": "controller", "why": "x",
                            "loops": [{"sensor": s[other] if k == 0 else s["fulfil:order:packed"], "sign": 1, "lag_s": 1,
                                       "setpoint": None}]}]}
    lab = al.label(m, call=_stand_in(ans), n=3)
    assert set(m["loops"]) == before
    assert lab["counts"]["split"] == 1 and lab["asks"][0]["because"] == "the labellers disagree"
    qs = al.questions(m)
    assert qs and qs[0]["ask"] and qs[0]["lean"] == 0.5 and qs[0]["readings"][-1]["reading"] == "not a loop"


def test_an_agreed_second_loop_is_written_only_when_the_program_rechecks_it(fulfil):
    m = _fresh()
    s, f = _ids(m)
    held = "fulfil:order:held"
    rel = next(n for n, x in m["flows"].items() if x.get("from") == held)
    ans = {"labels": [{"id": "C1", "role": "controller", "why": "releases what it held",
                       "loops": [{"sensor": s["fulfil:order:packed"], "sign": 1, "lag_s": 150, "setpoint": 0},
                                 {"sensor": s[held], "valves": [f[rel]], "sign": 1, "lag_s": 170, "setpoint": 0}]}]}
    lab = al.label(m, call=_stand_in(lambda t, k: ans), n=3)
    chk = next(c for c in lab["checks"] if c["sensor"] == held)
    got = [lp for lp in m["loops"].values() if lp.get("sensor") == held]
    assert bool(got) == chk["ok"]
    if got:
        assert got[0]["labelled"]["by"] == "ai" and got[0]["valves"] == [rel] and got[0]["inferred"]
        from ergostat.numbers import dyndraft as dd
        assert any(d.get("sensor") and "labelled by AI" in d["says"] for d in dd.loop_drafts(m, _Spec(), []))
    # the wrong sign: the re-check refuses it, and it is asked
    m2 = _fresh()
    bad = {"labels": [{"id": "C1", "role": "controller", "why": "x",
                       "loops": [{"sensor": s["fulfil:order:queued"], "sign": -1, "lag_s": 1, "setpoint": None}]}]}
    lab2 = al.label(m2, call=_stand_in(lambda t, k: bad), n=3)
    assert not any(lp.get("sensor") == "fulfil:order:queued" for lp in m2["loops"].values())
    assert lab2["asks"] and "re-check" in lab2["asks"][0]["because"]


class _Spec:
    stocks, flows, goals, blocks, agents, items = {}, {}, {}, {}, {}, {}
    root = "."


def test_a_loop_a_program_test_refused_is_never_overruled_by_agreement():
    m = _fresh()
    s, _ = _ids(m)
    m["claims"]["loop:x"] = {"decides": "shop/dispatch.run", "sensor": "fulfil:order:queued", "kept": False,
                             "why": "open: what it moves never reaches what it senses"}
    ans = {"labels": [{"id": "C1", "role": "controller", "why": "x",
                       "loops": [{"sensor": s["fulfil:order:queued"], "sign": 1, "lag_s": 1, "setpoint": None}]}]}
    lab = al.label(m, call=_stand_in(lambda t, k: ans), n=3)
    assert lab["counts"]["refused"] == 1
    assert not any(lp.get("sensor") == "fulfil:order:queued" for lp in m["loops"].values())


def test_answers_are_kept_by_the_candidates_and_a_failed_labeller_applies_nothing(fulfil):
    m = _fresh()
    kept: dict = {}
    s, _ = _ids(m)
    ans = {"labels": [{"id": "C1", "role": "not", "why": "x", "loops": []}]}
    call = _stand_in(lambda t, k: ans)
    al.label(m, call=call, n=3, kept=kept)
    al.label(_fresh(), call=call, n=3, kept=kept)
    assert len(call.calls) == 3 and len(kept) == 1         # (the same candidates: no second ask)

    def failing(text, model, timeout):
        return {"result": "", "usd": 0.02, "error": "the call failed"}
    m3 = _fresh()
    loops = json.dumps(sorted(m3["loops"]))
    lab = al.label(m3, call=failing, n=3)
    assert lab["counts"]["failed"] == 3 and json.dumps(sorted(m3["loops"])) == loops


def test_the_owner_answering_a_label_question_is_kept_by_the_next_pass(fulfil):
    m = _fresh()
    al.answered(m, {"shop/dispatch.run": {"decides": "shop/dispatch.run", "not": True}})
    assert not any(lp.get("decides") == "shop/dispatch.run" for lp in m["loops"].values())
    m = _fresh()
    al.answered(m, {"shop/dispatch.run": {"decides": "shop/dispatch.run", "sensor": "fulfil:order:held", "sign": 1}})
    got = [lp for lp in m["loops"].values() if lp.get("sensor") == "fulfil:order:held"]
    assert got and got[0]["labelled"]["by"] == "owner"


def test_the_re_check_never_confirms_a_loop_by_a_number_the_controller_read():
    """A number its records carry that dyninfer reads as a reading of a stock (what it saw) tracks that stock by
    construction: the re-check, asked whether the controller acts on the stock, never answers by it (it did, at r 1.0,
    on accounts' invite decision and its waitlisted count)."""
    m = _model("accounts")
    assert (m["readings"].get("onboarding/invite.decision:waitlisted") or {}).get("stock") == \
        "accounts:customer:waitlisted"
    chk = al.recheck(m, "onboarding/invite.decision", "accounts:customer:waitlisted", 1)
    assert chk["action"] != "field:waitlisted" and not chk["ok"]


def test_the_owners_answer_is_never_relabelled(fulfil):
    """The owner answered "not a loop" of a controller (assumptions.apply, before the labelling step): labellers who
    agree it is one at another stock are not asked over the owner, and no loop of it is written."""
    from ergostat.numbers import assumptions as asm
    m = _fresh()
    s, f = _ids(m)
    asm.apply(m, {"sensors": {}, "labels": {"shop/dispatch.run": {"decides": "shop/dispatch.run", "not": True}}})
    held = "fulfil:order:held"
    rel = next(n for n, x in m["flows"].items() if x.get("from") == held)
    ans = {"labels": [{"id": "C1", "role": "controller", "why": "x",
                       "loops": [{"sensor": s[held], "valves": [f[rel]], "sign": 1, "lag_s": 170, "setpoint": 0}]}]}
    lab = al.label(m, call=_stand_in(lambda t, k: ans), n=3)
    assert lab["counts"]["owners"] == 1 and lab["counts"]["accepted"] == 0
    assert not any(lp.get("decides") == "shop/dispatch.run" for lp in m["loops"].values())


def test_a_reaction_all_agree_on_is_drafted_as_the_strong_ones_are():
    shapes = {"reactions": [{"says": "B follows A", "n": 4, "share": 0.7, "shuffled": 0.1, "p": 0.01, "lag_s": 30,
                             "covers": 0.25, "direct": True, "regular": False, "strong": False}]}
    m = {"stocks": {}, "flows": {}, "controllers": {}, "loops": {}, "claims": {}}
    ans = {"labels": [{"id": "R1", "role": "controller", "why": "a restart after a crash", "sign": 1}]}
    lab = al.label(m, None, shapes, call=_stand_in(lambda t, k: ans), n=3)
    assert al.promote(shapes, lab["accepted"]) == 1 and shapes["reactions"][0]["strong"]
    assert shapes["reactions"][0]["labelled"]["by"] == "ai"


@pytest.mark.slow
def test_the_structure_finder_labels_once_per_candidate_set_within_its_money(tmp_path, monkeypatch):
    """In the engine (modelling3's structure finder, ``--ai-label``): the labellers are asked on the first pass, their
    answers kept by the candidates' signature, so the next pass over the same candidates asks nothing; off, nothing is
    asked; a day's money spent, nothing is asked."""
    from ergostat.library.run import modelling3 as m3
    from tests import test_modelling3 as tm
    calls = tmp_path / "calls.log"
    ai = tmp_path / "ai"
    ai.write_text(f"#!{sys.executable}\nimport json, sys\nsys.stdin.read()\nopen({str(calls)!r}, 'a').write('x\\n')\n"
                  "print(json.dumps({'result': json.dumps({'labels': [{'id': 'C1', 'role': 'not', 'why': 'x', "
                  "'loops': []}]}), 'total_cost_usd': 0.01, 'usage': {}}))\n")
    ai.chmod(0o755)
    monkeypatch.setenv("ERGOSTAT_AI", str(ai))
    monkeypatch.delenv("ERGOSTAT_RUN", raising=False)
    (tmp_path / "m").mkdir()
    p = tm.project(tmp_path / "m", tm.JOBS)
    tm._recorded(p, tm.farm(days=1.0))
    n = lambda: len(calls.read_text().splitlines()) if calls.exists() else 0   # noqa: E731
    with m3.own_state():
        m3.find(p, 50_000, 1.25, budget=0, ai={"model": "off", "n": 3, "daily": 2.0})
        assert n() == 0
        m3.find(p, 50_000, 1.25, budget=0, ai={"model": "opus", "n": 3, "daily": 2.0})
        assert n() == 3
        m3.find(p, 50_000, 1.25, budget=0, ai={"model": "opus", "n": 3, "daily": 2.0})
        assert n() == 3                                   # (the same candidates: their answers kept)
        st = m3._store()
        with st.opened(p) as c:
            kept = st.meta(c, m3.LABELS, {})
        assert len(kept["answers"]) == 1 and sum(kept["spent"].values()) == pytest.approx(0.03)
        with st.opened(p) as c:
            st.set_meta(c, m3.LABELS, {"answers": {}, "spent": {k: 2.0 for k in kept["spent"]}})
        m3.find(p, 50_000, 1.25, budget=0, ai={"model": "opus", "n": 3, "daily": 2.0})
        assert n() == 3                                   # (the day's money spent: not asked)
