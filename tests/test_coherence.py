"""Coherence (coherence.py, SPEC §12l): the Process, Dynamics and Blocks views held against each other. A synthetic
model and record per finding, both directions of each pair; a coherent one agrees everywhere; too little record
says how much more it needs; the owner's thirteen disconnected stocks with a block whose events never appear give
the findings expected; and check, the MCP tool and the API say it."""

from __future__ import annotations

import json
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import coherence as co
from ergostat import model as mdl
from ergostat.spec import chains
from ergostat.store import Project

BASE = """
name: coh
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [new, doing, review, done]
    events:
      ticket-started:
        when: type == 'ticket.started'
        '...': data
        state: set('doing')
      ticket-submitted:
        when: type == 'ticket.submitted'
        '...': data
        state: set('review')
      ticket-merged:
        when: type == 'ticket.merged'
        '...': data
        state: set('done')
      ticket-reopened:
        when: type == 'ticket.reopened'
        '...': data
        state: set('doing')
      other:
        when: true
        '...': data
stocks:
  new: {unit: tickets, sensor: {materialization: ticket, state: new}}
  doing: {unit: tickets, sensor: {materialization: ticket, state: doing}}
  review: {unit: tickets, sensor: {materialization: ticket, state: review}}
flows:
  arriving: {to: new, sensor: {materialization: ticket, entering: new}}
  start: {from: new, to: doing, sensor: {materialization: ticket, entering: doing}}
  submit: {from: doing, to: review, sensor: {materialization: ticket, entering: review}}
  merge: {from: review, sensor: {materialization: ticket, entering: done}}
goals:
  new-clear: {stock: new, hold: "<= 0"}
  doing-clear: {stock: doing, hold: "<= 0"}
  review-clear: {stock: review, hold: "<= 0"}
blocks:
  starter: {type: program, run: 'true', goal: new-clear, takes: {materialization: ticket, at: new, to: [doing]}, out: flow.start}
  worker: {type: program, run: 'true', goal: doing-clear, takes: {materialization: ticket, at: doing, to: [review]}, out: flow.submit}
  merger: {type: program, run: 'true', goal: review-clear, takes: {materialization: ticket, at: review, to: [done]}, out: flow.merge}
"""

PATH = (("ticket.started", "starter"), ("ticket.submitted", "worker"), ("ticket.merged", "merger"))


def project(tmp_path: Path, text: str = BASE, name: str = "m") -> Project:
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(textwrap.dedent(text))
    chains._CACHE.clear()
    return Project(mdl.load(d))


def work(p: Project, n: int = 12, path=PATH, first: str = "ticket.opened", by: dict | None = None, extra=None) -> None:
    """``n`` tickets in the last hour, each through ``path``: (event type, the block whose run records it; None: from
    outside). ``by`` overrides who records a type; ``extra(i)`` more steps for ticket i."""
    t0 = time.time() - 3600
    for i in range(n):
        it, t = f"ticket/{i}", t0 + i * 60
        if first:
            p.events.add(first, item=it, source="person", at=t)
        steps = list(path) + list(extra(i) if extra else [])
        for j, (ty, b) in enumerate(steps):
            b = (by or {}).get(ty, b)
            at = t + 10 * j + 5
            if b is None:
                p.events.add(ty, item=it, source="person", at=at + 1)
                continue
            run = p.events.add("agent.started", item=b, source="ergostat", at=at)
            p.events.add(ty, item=it, source=b, causedby=run["id"], at=at + 1)


def found(p: Project) -> dict[str, dict]:
    got = co.of_project(p, p.model.spec)
    return got, {f"{f['code']}@{f['about']}": f for f in got["findings"]}


def mismatches(got: dict) -> list[str]:
    return sorted(f"{f['code']}@{f['about']}" for f in got["findings"] if f["level"] == "mismatch")


def test_a_coherent_model_and_record_agree_everywhere(tmp_path):
    p = project(tmp_path)
    work(p)
    got, _ = found(p)
    k = got["materializations"]["ticket"]
    assert mismatches(got) == [] and k["needs"] is None
    assert k["agree"] == k["compared"] and k["compared"] >= 15
    assert all(k["pairs"][x]["compared"] for x in co.PAIRS)            # every pair compared something
    assert co.score_line("ticket", k).startswith(f"ticket: {k['compared']} of {k['compared']} agree (100%)")


def test_too_little_record_says_how_much_more_it_needs(tmp_path):
    p = project(tmp_path)
    work(p, n=2)
    got, _ = found(p)
    k = got["materializations"]["ticket"]
    # both tickets are first seen as the record begins (within START_MARGIN): there already, so not arrivals (2 moves fewer)
    assert k["needs"].startswith("4 more moves and 1 more item of ticket in the window (has 6 moves of 2 items")
    assert k["pairs"]["process-dynamics"]["compared"] == 0 and k["pairs"]["blocks-process"]["compared"] == 0
    assert k["pairs"]["dynamics-blocks"]["compared"] > 0                # the model alone is always compared
    assert "needs" in co.score_line("ticket", k)


# ---- Process ↔ Dynamics

def test_rework_seen_needs_a_backward_flow(tmp_path):
    p = project(tmp_path)
    work(p, path=PATH[:2] + (("ticket.reopened", "worker"), ("ticket.submitted", "worker"), PATH[2]))
    got, by = found(p)
    f = by["rework-without-flow@stock.doing"]
    assert f["pair"] == "process-dynamics" and f["file"].endswith("ergostat.yaml") and f["line"] > 0
    assert "went back from review to doing" in f["message"]
    assert "flow review-to-doing from review to doing, measured as items of ticket entering doing" in f["fix"]
    assert f["links"] == ["move-without-flow@stock.doing"]              # check says it too: linked, not duplicated


def test_a_step_the_record_skips_and_an_order_it_contradicts(tmp_path):
    p = project(tmp_path)
    work(p, path=(("ticket.submitted", None), ("ticket.merged", "merger")))     # new straight to review
    got, by = found(p)
    f = by["chain-skipped@stock.review"]
    assert "went from new straight to review" in f["message"] and "only through doing" in f["message"]
    q = project(tmp_path, BASE.replace("start: {from: new, to: doing", "start: {from: review, to: doing")
                .replace("submit: {from: doing, to: review", "submit: {from: new, to: review"), "q")
    work(q)
    got, by = found(q)
    assert "order-contradicted@stock.review" in by
    assert "run the other way, from review to doing" in by["order-contradicted@stock.review"]["message"]


def test_arrivals_and_completions_match_the_chain_s_ends(tmp_path):
    text = BASE.replace("  merge: {from: review, sensor: {materialization: ticket, entering: done}}\n", "").replace(", out: flow.merge}", "}")
    text = text.replace("  arriving: {to: new, sensor: {materialization: ticket, entering: new}}\n", "")
    p = project(tmp_path, text)
    work(p)
    got, by = found(p)
    a = by["arrival-not-modelled@stock.new"]
    assert "arrived in new in the window" in a["message"] and "from outside to new" in a["fix"]
    assert a["links"] == ["state-stock-without-inflow@stock.new"]
    c = by["completion-not-modelled@stock.review"]
    assert "finished (review to done)" in c["message"] and "from review to outside" in c["fix"]


def test_a_modelled_flow_the_record_never_moved_is_said_not_counted(tmp_path):
    text = BASE.replace("flows:\n", "flows:\n  bounced: {from: review, to: new, sensor: {materialization: ticket, entering: new, "
                                    "where: {bounced: true}}}\n")
    p = project(tmp_path, text)
    work(p)
    got = co.compare(p.model.spec, p.events, problems=[], quiet={})
    f = next(x for x in got["findings"] if x["id"] == "flow-not-seen@materializations.ticket")
    assert f["level"] == "note" and "Quiet is not absent" in f["message"] and "in the window: bounced." in f["message"]
    assert got["materializations"]["ticket"]["unseen"] == ["bounced"] and mismatches(got) == []
    k = got["materializations"]["ticket"]
    assert k["agree"] == k["compared"]                                 # not counted against
    quiet = {"flow.bounced": {"says": "it never moved (at most 0 an hour)"}}
    g2 = co.compare(p.model.spec, p.events, problems=[], quiet=quiet)
    f2 = next(x for x in g2["findings"] if x["code"] == "flow-not-seen")
    assert "(bounced: not exercised by the record)" in f2["message"]


# ---- Dynamics ↔ Blocks

def test_a_stock_where_work_waits_needs_a_goal_and_a_loop(tmp_path):
    text = BASE.replace('  review-clear: {stock: review, hold: "<= 0"}\n', "") \
        .replace('  doing-clear: {stock: doing, hold: "<= 0"}\n', '  doing-clear: {stock: doing, hold: "<= 0"}\n  '
                 'doing-short: {stock: doing, hold: "<= 3"}\n').replace("goal: doing-clear, ", "")
    text = text.replace("merger: {type: program, run: 'true', goal: review-clear, ", "merger: {type: program, run: 'true', ")
    p = project(tmp_path, text)
    got, by = found(p)
    w = by["waiting-without-goal@stock.review"]
    assert w["pair"] == "dynamics-blocks" and 'review-clear: {stock: review, hold: "<= 0"}' in w["fix"]
    g = by["goal-without-loop@goal.doing-clear"]
    assert g["links"] == ["missing-feedback@goal.doing-clear"]


def test_a_flow_work_moves_is_moved_by_a_block_or_said_to_come_from_outside(tmp_path):
    text = BASE.replace("  submit: {from: doing, to: review, sensor: {materialization: ticket, entering: review}}",
                        "  submit: {from: doing, to: review}") \
        .replace("worker: {type: program, run: 'true', goal: doing-clear, takes: {materialization: ticket, at: doing, to: [review]}, "
                 "out: flow.submit}", "worker: {type: program, run: 'true', goal: doing-clear, out: flow.start}")
    text = text.replace("starter: {type: program, run: 'true', goal: new-clear, takes: {materialization: ticket, at: new, to: [doing]}, "
                        "out: flow.start}", "starter: {type: program, run: 'true', goal: new-clear, takes: {materialization: ticket, "
                        "at: new, to: [doing]}, out: block.worker}")
    p = project(tmp_path, text)
    got, by = found(p)
    f = by["flow-moved-by-nothing@flow.submit"]
    assert "no block moves it and nothing measures it" in f["message"] and "type: external, out: flow.submit" in f["fix"]
    assert "flow-moved-by-nothing@flow.arriving" not in by            # an observed rate from outside: said, fine
    assert got["materializations"]["ticket"]["movers"]["arriving"] == "outside (observed by its sensor)"
    assert got["materializations"]["ticket"]["movers"]["merge"] == "block merger"
    # a block that takes the items and moves no flow: the other direction
    q = project(tmp_path, BASE.replace(", out: flow.merge}", "}"), "q")
    got, by = found(q)
    assert by["block-moves-no-flow@block.merger"]["links"] == ["no-visible-effect@block.merger"]




# ---- Blocks ↔ Process

def test_a_block_seen_acting_on_work_it_does_not_declare(tmp_path):
    p = project(tmp_path)
    work(p, by={"ticket.merged": "worker"})
    got, by = found(p)
    f = by["acts-undeclared@block.worker"]
    assert f["pair"] == "blocks-process" and "from review to done 12 times" in f["message"]
    assert f["fix"].startswith("add review to its takes: at: (and done to its to:); or out: flow.merge")
    m = by["declared-not-seen-acting@block.merger"]
    assert "they were moved by block worker 12 times" in m["message"]


def test_a_move_from_outside_where_the_model_says_a_block_moves_it(tmp_path):
    p = project(tmp_path)
    work(p, by={"ticket.merged": None})
    got, by = found(p)
    f = by["moved-without-its-block@flow.merge"]
    assert "by outside ergostat (person)" in f["message"] and "block merger moves it" in f["message"]
    assert "type: external, out: flow.merge" in f["fix"]
    # said as an outside rate, it agrees
    text = BASE.replace(", out: flow.merge}", "}").replace("  merger: {type: program", "  merging: {type: external, "
                                                                                       "out: flow.merge}\n  merger: {type: program")
    q = project(tmp_path, text.replace("merger: {type: program, run: 'true', goal: review-clear, takes: {materialization: ticket, at: "
                                       "review, to: [done]}}\n", ""), "q")
    work(q, by={"ticket.merged": None})
    got, by = found(q)
    assert "moved-without-its-block@flow.merge" not in by


def test_check_says_coherence_in_its_text_and_json(tmp_path, capsys):
    from ergostat.cli import main
    p = project(tmp_path)
    work(p, by={"ticket.merged": "worker"})
    assert main(["-C", str(p.model.spec.root), "check"]) == 0
    out = capsys.readouterr().out
    assert "Coherence" in out and "ticket: " in out and "Blocks ↔ Process" in out and "acts-undeclared" in out
    main(["-C", str(p.model.spec.root), "check", "--json"])
    j = json.loads(capsys.readouterr().out)
    assert j["coherence"]["materializations"]["ticket"]["compared"] > 0
    assert any(f["id"] == "acts-undeclared@block.worker" for f in j["coherence"]["findings"])


def test_the_mcp_tool(tmp_path):
    from ergostat.mcp import TOOLS, Server
    p = project(tmp_path)
    work(p, by={"ticket.merged": None})
    assert any(t["name"] == "coherence" for t in TOOLS)
    r = Server(Path(p.model.spec.root)).call("coherence", {})
    got = json.loads(r["content"][0]["text"])
    assert any(f["id"] == "moved-without-its-block@flow.merge" for f in got["findings"])
    assert got["scores"][0].startswith("ticket: ")


@pytest.mark.parametrize("example", ["ticket-factory", "the-job", "small-requests", "coordinator"])
def test_the_examples_model_alone_has_no_dynamics_blocks_mismatch(example):
    """Without a record, only Dynamics ↔ Blocks compares: every example's chains have goals, loops and movers."""
    from ergostat.spec import read
    root = Path(__file__).resolve().parent.parent / "examples" / example
    spec, _ = read(root / "ergostat.yaml")
    got = co.compare(spec, None, problems=[])
    assert mismatches(got) == []
    assert all(k["needs"] == "a record (none yet)" for k in got["materializations"].values())


def _fresh(example: str, dest: Path) -> Path:
    import shutil
    import subprocess
    src = Path(__file__).resolve().parent.parent / "examples" / example
    files = subprocess.run(["git", "-C", str(src), "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    for f in files:
        (dest / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f, dest / f)
    return dest


@pytest.mark.slow
def test_the_coherent_examples_agree_after_a_short_run_on_their_stand_ins(tmp_path):
    """ticket-factory and coordinator, run on their stand-ins for half a minute (no page): where the record is enough to
    compare, every comparison agrees; the rest says how much more it needs."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "TF_OFFLINE": "1"}
    ds = [_fresh(x, tmp_path / x) for x in ("ticket-factory", "coordinator")]
    try:
        for d in ds:
            subprocess.run([sys.executable, "-m", "ergostat", "-C", str(d), "run", "--no-web"], env=env, check=True,
                           capture_output=True, timeout=60)
        time.sleep(25)
    finally:
        for d in ds:
            subprocess.run([sys.executable, "-m", "ergostat", "-C", str(d), "run", "--stop"], env=env, capture_output=True,
                           timeout=60)
    compared = 0
    for d in ds:
        p = Project(mdl.load(d))
        got = co.of_project(p, p.model.spec)
        assert mismatches(got) == [], (d.name, [f["message"] for f in got["findings"] if f["level"] == "mismatch"])
        compared += sum(x["compared"] for x in got["materializations"].values() if not x["needs"])
    assert compared > 20                                  # the record was compared, not only waited for


def _seeded(p: Project, t: float) -> None:
    """One ticket long before the rest, so the record began well before them: they arrive, they were not there."""
    p.events.add("ticket.opened", item="ticket/seed", source="person", at=t)


def test_an_arrival_its_first_event_moves_on_is_carried_by_the_first_state_s_arrival(tmp_path):
    # their first event is ticket.started: the fold (and every sensor) counts each arriving in new and moving on to
    # doing on that one event; the chain's arrival into new and its flow from new to doing carry them
    p = project(tmp_path)
    _seeded(p, time.time() - 7200)
    work(p, first="")
    got, by = found(p)
    assert "arrival-not-modelled@stock.doing" not in by
    assert got["materializations"]["ticket"]["initial"] == 1                 # the seed, there as the record began
    assert "arriving" not in by.get("flow-not-seen@materializations.ticket", {}).get("message", "")


def test_items_there_when_the_record_began_are_initial_stock_not_arrivals(tmp_path):
    # a record that begins with tickets already in doing, review: no flow from outside needs to bring them in
    text = BASE.replace("  arriving: {to: new, sensor: {materialization: ticket, entering: new}}\n", "")
    p = project(tmp_path, text)
    t0 = time.time() - 3600
    for i in range(12):
        p.events.add("ticket.submitted" if i % 2 else "ticket.started", item=f"ticket/{i}", source="person", at=t0 + i)
    for i in range(12):
        run = p.events.add("agent.started", item="merger", source="ergostat", at=t0 + 600 + i * 60)
        if i % 2:
            p.events.add("ticket.merged", item=f"ticket/{i}", source="merger", causedby=run["id"], at=t0 + 601 + i * 60)
    got, by = found(p)
    assert got["materializations"]["ticket"]["initial"] == 12
    assert not [x for x in by if x.startswith("arrival-not-modelled@")]


def test_an_arrival_later_in_the_record_with_no_flow_in_is_still_said(tmp_path):
    text = BASE.replace("  arriving: {to: new, sensor: {materialization: ticket, entering: new}}\n", "")
    p = project(tmp_path, text)
    _seeded(p, time.time() - 7200)
    work(p, first="")
    got, by = found(p)
    a = by["arrival-not-modelled@stock.doing"]
    assert "arriving in new and moving on to doing on that one event" in a["message"]
    # the arrival goes where the sensors count it: into new (one measured entering doing would count every start again)
    assert a["fix"] == "flow new-arriving from outside to new, measured as items of ticket entering new"


DRAFTED = """
name: coh
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [new, doing, done]
    events:
      ticket-started:
        when: type == 'ticket.started'
        '...': data
        state: set('doing')
      ticket-merged:
        when: type == 'ticket.merged'
        '...': data
        state: set('done')
      other:
        when: true
        '...': data
stocks:
  tickets-new: {unit: tickets, inferred: true, sensor: {materialization: ticket, state: new}}
  tickets-doing: {unit: tickets, inferred: true, sensor: {materialization: ticket, state: doing}}
flows:
  tickets-doing-to-done: {from: tickets-doing, inferred: true, sensor: {materialization: ticket, entering: done}}
"""


def _rule_on(p: Project, code: str, about: str) -> tuple[dict, dict]:
    from ergostat.numbers import requests as rq
    from ergostat.numbers import rules as ru
    got, by = found(p)
    assert f"{code}@{about}" in by
    rs = {x["about"]: x for x in rq.gather(p, p.model.spec, extremes=False) if x["code"] == code}
    if about in rs:                                             # raised (not linked to a finding check says already):
        assert rs[about]["tier"] == "rule" and rq.rule_own(rs[about])   # a chain modelling drafted: never the ai tier's
    assert rq._drafted(p.model.spec, about)
    r = rs.get(about) or {"id": "x", "source": "coherence", "code": code, "about": about, "tier": "rule", "own": "rule"}
    return r, ru.arrival(p, p.model.spec, r)


def _flows(raw: dict) -> str:
    return "\n".join(line for f in raw["edit"]["files"] for h in f["hunks"] for line in h["new"])


def test_the_rule_tier_draws_an_arrival_a_drafted_chain_lacks_measured_from_first_events(tmp_path):
    p = project(tmp_path, DRAFTED)
    _seeded(p, time.time() - 7200)
    t0 = time.time() - 3600
    for i in range(12):
        p.events.add("ticket.opened", item=f"ticket/{i}", source="person", at=t0 + i * 60)
        p.events.add("ticket.started", item=f"ticket/{i}", source="person", at=t0 + i * 60 + 5)
    r, raw = _rule_on(p, "arrival-not-modelled", "stock.tickets-new")
    said = _flows(raw)
    assert "tickets-arrived-new:" in said and "to: tickets-new" in said
    assert "sensor: {materialization: ticket, entering: new, from: outside}" in said
    assert "equation" not in said                               # arrivals are the world's: measured, no guessed rate
    assert raw["reasons"][0]["evidence"] == "coherence:arrival-not-modelled@stock.tickets-new"


def test_an_arrival_moved_on_at_once_draws_the_path_the_sensors_count_not_a_second_arrival(tmp_path):
    p = project(tmp_path, DRAFTED)
    _seeded(p, time.time() - 7200)
    t0 = time.time() - 3600
    for i in range(12):                                         # first seen in doing: arrived in new and moved on at once
        p.events.add("ticket.started", item=f"ticket/{i}", source="person", at=t0 + i * 60)
    r, raw = _rule_on(p, "arrival-not-modelled", "stock.tickets-doing")
    said = _flows(raw)
    assert "sensor: {materialization: ticket, entering: new, from: outside}" in said
    assert "from: tickets-new" in said and "sensor: {materialization: ticket, entering: doing, from: new}" in said
    assert "entering: doing}" not in said                      # never every move into doing counted again
