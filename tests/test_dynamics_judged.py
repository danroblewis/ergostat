"""Stocks and flows modelling drafts from a materialization's states (stage 2: modelling_least_squares' fitted dynamics,
``numbers/lsqdynamics.py``; modelling_kalman's flow finder, ``numbers/projflows.py``) go through the judge as ordinary
changes: replayed on the record after they were made against persistence (``judge.baseline``: the new stocks with no
flow, held where their record starts), and written by the judge's policy when they pass (``accept: all``)."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.numbers import improve as im
from ergostat.numbers import judge as jd
from ergostat.numbers import lsqdynamics as ld
from ergostat.numbers import projflows as pf
from ergostat.numbers import proposals as pr
from ergostat.store import Project

MODEL = """\
name: t
blocks:
  judge: {{type: judge, accept: {accept}}}
materializations:
  ticket:
    query: source == 'desk'
    key: ticket_id
    fields:
      ticket_id: text
      state: {{values: [open, done]}}
    events:
      opened:
        when: source == 'desk' and type == 'ticket.opened'
        ticket_id: data.ticket_id
        state: set('open')
      closed:
        when: source == 'desk' and type == 'ticket.closed'
        ticket_id: data.ticket_id
        state: set('done')
"""

K = 1.0                    # each open ticket closes at this rate an hour (first-order: exponential stays)
CANDIDATE = "ergostat.candidate/c1"
HOURS = (0.5, 1.5, 3.0, 6.0, 12.0, 24.0)   # the judge looks as the record after the change grows


def project(d: Path, accept: str = "all") -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(textwrap.dedent(MODEL.format(accept=accept)))
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def tickets(p: Project, made: float, n: int = 300) -> None:
    """``n`` tickets opened half an hour before ``made``, each closed after an exponential stay of mean 1/K hours."""
    rng = random.Random(5)
    rows = []
    for i in range(n):
        t0 = made - 1800 + i * 0.1
        rows.append({"type": "ticket.opened", "source": "desk", "at": t0, "data": {"ticket_id": f"t-{i}"}})
        rows.append({"type": "ticket.closed", "source": "desk", "at": t0 + rng.expovariate(K) * 3600,
                     "data": {"ticket_id": f"t-{i}"}})
    rows.sort(key=lambda r: r["at"])
    p.events.add_many(rows)


def fitted(skill: float = 0.5, frm: str = "open", to: str = "done") -> dict:
    """A candidate's fitted dynamics, as ``lsqdynamics.dynamics`` says them: one first-order outflow."""
    return {"states": ["open", "done"], "order": 1, "held_out": {"skill": skill},
            "flows": [{"from": frm, "to": to, "moves": 100, "order": 1, "per_hour": 0.0, "k_per_hour": {frm: K}}]}


def said(p: Project, skill: float = 0.5) -> None:
    """The candidate's dynamics said on it, as the fitter says them (its evidence, ``dynamics:ITEM``)."""
    p.events.add("ergostat.candidate.written", item=CANDIDATE, source="ergostat",
                 data={"dynamics": {"skill": skill, "nrmse": 0.1, "persistence_nrmse": 0.4, "order": 1}})


def judged(p: Project, made: float, raw: dict) -> tuple[dict, Project]:
    got = im.submit(p, "dynamics-fitter", raw, at=made)
    assert got["status"] == "proposed", got
    for h in HOURS:                       # the judge's passes as the record after it grows
        p = again(p)
        jd.run(p, "judge", at=made + h * 3600)
        if pr.stored(p)[got["id"]]["state"] not in ("checked", "testing"):
            break
    return pr.stored(again(p))[got["id"]], again(p)


def test_the_proposal_is_its_states_as_stocks_and_its_flows_with_their_laws(tmp_path):
    p = project(tmp_path)
    raw = ld.proposal("ticket", fitted(), p.model.spec, CANDIDATE)
    assert raw["kind"] == "structure" and raw["dynamics"]["by"] == "modelling_least_squares"
    stocks, flows = raw["edit"]
    assert stocks["add"] == "stocks" and {stocks["name"], *(m["name"] for m in stocks["more"])} == {"ticket-open", "ticket-done"}
    assert flows["name"] == "ticket-open-to-done" and flows["set"]["equation"] == "1 * stock.ticket-open"
    assert flows["set"]["sensor"] == {"materialization": "ticket", "entering": "done", "over": "1h"}
    assert ld.proposal("ticket", fitted(skill=0.0), p.model.spec, CANDIDATE) is None     # no better than persistence
    arrivals = fitted()
    arrivals["flows"].append({"from": None, "to": "open", "moves": 9, "order": 1, "per_hour": 3.0, "k_per_hour": {}})
    new = ld.proposal("ticket", arrivals, p.model.spec, CANDIDATE)["edit"][1]["more"][0]
    assert new["name"] == "ticket-new-to-open" and "equation" not in new["set"] and "from" not in new["set"]   # measured


def test_the_baseline_holds_the_new_stocks_where_their_record_starts(tmp_path):
    from ergostat.numbers import trial as tr
    p = project(tmp_path)
    tickets(p, time.time() - 7200)
    said(p)
    got = im.submit(p, "dynamics-fitter", ld.proposal("ticket", fitted(), p.model.spec, CANDIDATE))
    x = pr.stored(p)[got["id"]]
    assert x["dynamics"] and x["kind"] == "structure" and x["new_chain"] and jd.drafted(x)
    after = tr.spec_after(p, tr.edits_of(x))
    base = jd.baseline(p.model.spec, after)
    assert set(base.stocks) == set(after.stocks) >= {"ticket-open", "ticket-done"}
    assert set(base.flows) == {"held-ticket-open", "held-ticket-done"}
    assert all(f.equation.text == "0" for f in base.flows.values())


def test_a_flow_better_than_persistence_passes_and_accept_all_writes_it(tmp_path):
    made = time.time() - 25 * 3600
    p = project(tmp_path)
    tickets(p, made)
    said(p)
    x, p = judged(p, made, ld.proposal("ticket", fitted(), p.model.spec, CANDIDATE))
    v = x.get("verdict") or {}
    assert x["state"] in ("accepted", "verified"), (x["state"], v.get("why"), x.get("undecided"))
    assert "stock.ticket-open" in v.get("scored", []) and "better near what it touches" in v["why"]
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "ticket-open-to-done:" in text and "1 * stock.ticket-open" in text
    assert "ticket-open-to-done" in p.model.spec.flows and "held-ticket-open" not in text


def test_a_flow_worse_than_persistence_fails_and_nothing_is_written(tmp_path):
    made = time.time() - 25 * 3600
    p = project(tmp_path)
    tickets(p, made)
    said(p)
    before = (tmp_path / "ergostat.yaml").read_text()
    x, p = judged(p, made, ld.proposal("ticket", fitted(frm="done", to="open"), p.model.spec, CANDIDATE))
    assert x["state"] == "failed", (x["state"], (x.get("verdict") or {}).get("why"), x.get("undecided"))
    assert (tmp_path / "ergostat.yaml").read_text() == before


def test_auto_writes_a_passed_one_of_its_own_new_stocks_and_owner_leaves_it(tmp_path):
    x = {"kind": "structure", "dynamics": {"by": "modelling_kalman"}, "rewires": True, "new_chain": True,
         "verdict": {"on": "events"}}
    assert not jd.owners(x, {"structure": "auto"}) and jd.drafted(x)
    assert jd.owners({**x, "new_chain": False}, {"structure": "auto"})     # it rewires what the model chains: the owner's


def test_the_flow_finders_proposal_is_drafted_dynamics(tmp_path):
    p = project(tmp_path)
    info = {"states": {"ticket-open": "open", "ticket-done": "done"}, "materialization": "ticket"}
    raw = pf.proposal({"what": "flow", "about": ["stock.ticket-open", "stock.ticket-done"], "id": "f1"}, info,
                      p.model.spec)
    assert raw["dynamics"] == {"by": "modelling_kalman", "materialization": "ticket", "finding": "f1"}


def test_the_fitter_proposes_a_written_candidates_dynamics_once_while_it_waits(tmp_path):
    from ergostat.library.run import modelling_least_squares as mls
    p = project(tmp_path)
    tickets(p, time.time() - 7200)
    said(p)
    x = {"state": "written", "name": "ticket", "item": "c1"}
    assert mls.propose_dynamics(p, x, fitted(), p.model.spec)
    mine = pr.stored(p)[x["dynamics_proposed"]]
    assert mine["made_by"] == "dynamics-fitter" and mine["dynamics"]["by"] == "modelling_least_squares"
    assert not mls.propose_dynamics(p, x, fitted(), p.model.spec)            # one at a time: it waits for the judge
    assert not mls.propose_dynamics(p, {"state": "validated", "name": "ticket", "item": "c1"}, fitted(), p.model.spec)
    assert not mls.propose_dynamics(p, {"state": "written", "name": "other", "item": "c2"}, fitted(), p.model.spec)
