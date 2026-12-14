"""modelling3 (docs/MODELLING3.md, SPEC §12e3a): modelling2's materializations, then dyninfer's stocks, flows, loops and
cascades drafted into the model through the judge. The template loads and never sits beside modelling2; inferred:
on goals, blocks and agents is the model's, out of its version; a materialization's stocks and flows are drafted (clouds,
measured flows, a law only where it can be written); an observed loop waits for its stocks and flows, then is
drafted as the existing parts (an external block on an agent of the rung its decisions show, a goal at its implied
setpoint, its valves driven by what it senses), proposed and checked; a loop is judged on its decisions held out."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.numbers import dyndraft as dd
from ergostat.numbers import loopjudge as lj
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling3
    with: {accept: all}
"""

JOBS = """\
materializations:
  job:
    query: source == 'farm' and type.startswith('job.')
    key: [job]
    fields:
      job: text
      state: {values: [submitted, started, finished]}
    events:
      submitted: {when: type == 'job.submitted', job: data.job, state: set('submitted')}
      started: {when: type == 'job.started', job: data.job, state: set('started')}
      finished: {when: type == 'job.finished', job: data.job, state: set('finished')}
"""


def project(tmp_path: Path, extra: str = "") -> Project:
    (tmp_path / "ergostat.yaml").write_text(MODEL + textwrap.dedent(extra))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def farm(days: float = 2.0, seed: int = 1, t0: float = 1.7e9, rate: float = 0.3) -> list[dict]:
    """A render farm: jobs submitted at random; a dispatcher every 5 minutes admits 20 less those rendering (oldest
    first), each started a few seconds after its record; a render takes an hour on average."""
    rng = random.Random(seed)
    evs, waiting, rendering, n = [], [], {}, 0
    t = t0
    while t < t0 + days * 86400:
        for _ in range(sum(1 for _ in range(4) if rng.random() < rate)):
            n += 1
            j = f"j{n:05d}"
            evs.append({"id": f"s{n}", "time": t - 1 - rng.random() * 50, "source": "farm", "type": "job.submitted",
                        "data": {"job": j}})
            waiting.append(j)
        for j, end in list(rendering.items()):
            if end <= t:
                del rendering[j]
                evs.append({"id": f"f{j}", "time": end, "source": "farm", "type": "job.finished", "data": {"job": j}})
        if int(t - t0) % 300 == 0:
            admit = max(0, min(len(waiting), 20 - len(rendering)))
            evs.append({"id": f"d{int(t)}", "time": t, "source": "farm", "type": "dispatch.decision",
                        "data": {"admitted": admit}})
            for k in range(admit):
                j = waiting.pop(0)
                rendering[j] = t + 3 + k + rng.expovariate(1 / 3600)
                evs.append({"id": f"a{j}", "time": t + 2 + k * 0.1, "source": "farm", "type": "job.started",
                            "data": {"job": j}})
        t += 60
    evs.sort(key=lambda e: e["time"])
    return evs


def test_it_loads_brings_its_parts_and_never_sits_beside_modelling2(tmp_path):
    spec, _ = read(project(tmp_path).model.path, extremes=False)
    assert {"ergostat.candidate", "ergostat.structure", "ergostat.pipeline-change"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    for n in ("profiler", "key-finder", "validator", "candidate-writer", "structure-finder", "structure-writer"):
        assert spec.blocks[n].type == "program" and "modelling3" in str(spec.blocks[n].params.get("run")), n
    assert {"dynamics-current", "structures-placed", "events-covered"} <= set(spec.goals)
    assert "structures-decided" not in spec.goals         # waiting on the judge's held-out record is no one's stall
    s = spec.stocks["structures-proposed"].sensors["main"]      # (a daemon of its own: one process its readings)
    assert s.run is None and "modelling3 serve follow" in spec.daemons[s.daemon].run
    f = tmp_path / "two" / "ergostat.yaml"
    f.parent.mkdir()
    f.write_text("name: t\nuses:\n  a: {use: modelling2}\n  b: {use: modelling3}\n")
    _, problems = read(f, extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


def test_inferred_on_goals_blocks_and_agents_is_out_of_the_version(tmp_path):
    from ergostat.numbers import version as ver
    body = """\
    name: t
    stocks:
      q: {unit: jobs}
    flows:
      served: {from: q}
    goals:
      short:
        stock: q
        hold: "<= 5"
        {G}
    agents:
      sched:
        kind: program
        external: true
        {A}
    blocks:
      watch:
        type: external
        agent: sched
        in: goal.short
        out: flow.served
        {B}
    """
    mark = "inferred: ergostat.model-change/abc123"
    specs = []
    for g, a, b in (("", "", ""), (mark, mark, mark)):
        d = tmp_path / str(len(specs))
        d.mkdir()
        (d / "ergostat.yaml").write_text(textwrap.dedent(body).replace("{G}", g).replace("{A}", a).replace("{B}", b))
        spec, problems = read(d / "ergostat.yaml", extremes=False)
        assert not [str(x) for x in problems if x.level == "error"]
        specs.append(spec)
    plain, marked = specs
    assert marked.goals["short"].inferred == marked.blocks["watch"].inferred == marked.agents["sched"].inferred == \
        "ergostat.model-change/abc123"
    assert plain.goals["short"].inferred is None
    assert ver.control(plain) == ver.control(marked) and ver.version(plain) == ver.version(marked)
    d = tmp_path / "bad"
    d.mkdir()
    (d / "ergostat.yaml").write_text(textwrap.dedent(body).replace("{G}", "inferred: yes please").replace("{A}", "")
                                     .replace("{B}", ""))
    _, problems = read(d / "ergostat.yaml", extremes=False)
    assert "bad-inferred" in {x.code for x in problems if x.level == "error"}


def test_a_proposal_marks_the_goals_blocks_and_agents_it_adds():
    from ergostat.numbers import improve as im
    from ergostat.spec.ir import Agent, Block, Goal, Spec
    before, after = Spec("a", Path("."), []), Spec("a", Path("."), [])
    after.goals["g"] = Goal("g", None, None)
    after.blocks["b"] = Block("b", "external")
    after.agents["a"] = Agent("a", "program", True)
    assert set(im._new_named(before, after)) == {("goals", "g"), ("blocks", "b"), ("agents", "a")}


def test_lsqdynamics_proposal_takes_clouds_sums_and_other_stocks():
    from ergostat.numbers import lsqdynamics as ld
    from ergostat.spec.ir import Spec
    dyn = {"states": ["open"], "held_out": {"skill": None}, "flows": [
        {"from": None, "to": "open", "per_hour": 0, "k_per_hour": {}, "measured": True, "sum": "qty"},
        {"from": "open", "to": None, "into": "done", "per_hour": 1.5, "k_per_hour": {"stock.other-a": 0.25},
         "measured": False, "measured_from": "open"}]}
    assert ld.proposal("po", dyn, Spec("a", Path("."), []), "x") is None                       # gated: no skill, nothing
    raw = ld.proposal("po", dyn, Spec("a", Path("."), []), "x", by="modelling3", gated=False, evidence="structure:x")
    flows = {f["name"]: f["set"] for e in raw["edit"] if e["add"] == "flows" for f in [e, *e.get("more", [])]}
    out = flows["po-open-to-done"]
    assert "to" not in out and out["sensor"] == {"materialization": "po", "entering": "done", "over": "1h", "from": "open"}
    assert out["equation"] == "1.5 + 0.25 * stock.other-a"
    assert flows["po-new-to-open"]["sensor"]["sum"] == "qty" and "equation" not in flows["po-new-to-open"]
    assert raw["reasons"][0]["evidence"] == "structure:x" and raw["dynamics"]["by"] == "modelling3"
    # (the farm at speed 10, 2026-12-03: a failure flow fitted as -80.7 + 6.14 rendering ran backwards below 13
    #  rendering, and the extreme-conditions tests failed the whole draft: a line that dips below 0 is one way)
    dyn["flows"][1].update(per_hour=-80.68, k_per_hour={"stock.other-a": 6.14})
    raw = ld.proposal("po", dyn, Spec("a", Path("."), []), "x", by="modelling3", gated=False, evidence="structure:x")
    flows = {f["name"]: f["set"] for e in raw["edit"] if e["add"] == "flows" for f in [e, *e.get("more", [])]}
    assert flows["po-open-to-done"]["equation"] == "MAX(0, -80.68 + 6.14 * stock.other-a)"


def test_a_farm_dispatcher_is_drafted_as_an_observed_loop_once_its_stocks_are_written(tmp_path):
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    evs = farm()
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=evs)
    assert m is not None and m["loops"], m.get("controllers")
    got = dd.drafts(m, p.model.spec)
    stocks = next(d for d in got if d["what"] == "stocks")
    assert set(stocks["stocks"]) == {"job-submitted", "job-started"} and stocks["raw"]["dynamics"]["by"] == "modelling3"
    flows = {f["name"]: f["set"] for e in stocks["raw"]["edit"] if e["add"] == "flows" for f in [e, *e.get("more", [])]}
    assert "to" not in flows["job-started-to-finished"]                      # finished: a cloud
    loop = next(d for d in got if d["what"] == "loop")
    assert loop["raw"] is None and "stock.job-started" in loop["waits"]       # it waits for its stocks and valves
    # the stocks and flows written (as the judge would): the loop is drafted, as the model's existing parts
    lines = ["stocks:"] + [f"  {s}: {{unit: objects, sensor: {{materialization: job, state: {s[4:]}}}}}"
                           for s in stocks["stocks"]] + ["flows:"]
    for n, f in flows.items():
        lines.append(f"  {n}: {{" + ", ".join(f"{k}: {v}" for k, v in (("from", f.get("from")), ("to", f.get("to")))
                                                if v) + "}")
    p = project(tmp_path, JOBS + "\n".join(lines) + "\n")
    got = dd.drafts(m, p.model.spec)
    loop = next(d for d in got if d["what"] == "loop")
    raw = loop["raw"]
    assert raw is not None and raw["kind"] == "control" and loop["rung"] == "program"
    assert loop["sensor"] == "job-started" and loop["valves"] == ["job-submitted-to-started"]
    assert 18 <= loop["setpoint"] <= 22, loop["setpoint"]                     # the pool's 20, implied by its decisions
    # (fitted on the decisions the backlog did not cap, with its valves' window; both carried for the loop's judge)
    assert raw["loop"]["sources"] == ["job-submitted"] and 0 < raw["loop"]["window_s"] <= 10
    assert abs(raw["loop"]["fit"][1] + 1) < 0.15, raw["loop"]["fit"]            # it admits 20 - rendering
    edits = {e.get("add") or e.get("part"): e for e in raw["edit"]}
    assert edits["blocks"]["set"]["type"] == "external" and edits["blocks"]["set"]["in"] == f"goal.{loop['goal']}"
    assert edits["agents"]["set"] == {**edits["agents"]["set"], "kind": "program", "external": True}
    assert edits["goals"]["set"]["hold"].startswith(">=")                    # it fills the pool when under
    assert edits["flow.job-submitted-to-started"]["set"] == {"driven-by": "-stock.job-started"}
    # proposed through ergostat's check: it compiles, dry-runs, and marks what it adds inferred
    m3.put(p, loop["key"], "found", {"what": "loop", "says": loop["says"]})
    out = im.submit(p, "structure-writer", raw)
    assert out["status"] == "proposed", out
    from ergostat.numbers import proposals as pr
    x = pr.stored(p)[out["id"]]
    diff = x["edit"]["diff"]
    assert diff.count(f"inferred: ergostat.model-change/{out['id']}") >= 3 and "type: external" in diff
    assert x["kind"] == "control" and x["loop"]["fit"] and x["loop"]["valve_types"]


def test_a_loop_is_judged_on_its_decisions_held_out():
    assert lj.verdict({"n": 5, "skill": 0.9, "slope": -1.0}, -1.0)[0] is None            # too few yet
    assert lj.verdict({"n": 20, "skill": 0.6, "slope": -0.9}, -1.0)[0] == "passed"
    assert lj.verdict({"n": 20, "skill": 0.6, "slope": 0.9}, -1.0)[0] is None            # reversed: wait for more
    assert lj.verdict({"n": 60, "skill": 0.6, "slope": 0.9}, -1.0)[0] == "failed"
    assert lj.verdict({"n": 60, "skill": -0.2, "slope": -0.1}, -1.0)[0] == "failed"
    assert lj.verdict({"n": 60, "skill": None}, -1.0)[0] == "inconclusive"


def test_a_loop_held_out_reads_its_stock_and_its_valves_from_the_record(tmp_path):
    """loopjudge on a project's record: the controller's records, its valve's events after each, and the stock its own
    sensor read; a dispatcher filling to 20 passes against the line it followed (clipped at 0 where it is full, so
    not exactly), and one acting at random fails."""
    import time as _t
    p = project(tmp_path, "stocks:\n  pool: {unit: jobs, sensor: {run: echo 0, every: 1m}}\n")
    series = p.model.spec.stocks["pool"].sensors["main"].series
    rng = random.Random(5)
    t0 = _t.time() - 6 * 3600
    for i in range(60):
        t = t0 + i * 300
        level = rng.randint(5, 25)
        p.measurements.add(series, float(level), at=t - 1)
        p.events.add("dispatch.decision", source="farm", at=t, data={"n": i})
        admit = max(0, 20 - level) if i < 30 else rng.randint(0, 15)
        for k in range(admit):
            p.events.add("job.started", source="farm", at=t + 1 + k * 0.05, data={"job": f"j{i}-{k}"})
    loop = {"decides": ["farm", "dispatch.decision"], "sensor": "pool", "lag_s": 0.0, "fit": [20.0, -1.0],
            "valve_types": [[["farm", "job.started"], 1]]}
    good = lj.held_out(p, p.model.spec, loop, t0 - 10, t0 + 29 * 300 + 10)
    assert good["n"] == 30 and good["skill"] > 0.5 and lj.verdict(good, -1.0)[0] == "passed"
    bad = lj.held_out(p, p.model.spec, loop, t0 + 30 * 300 - 10, t0 + 60 * 300)
    assert bad["n"] == 30 and bad["skill"] < 0


def test_a_materialization_whose_states_are_its_last_event_gets_no_stocks(tmp_path):
    """An attribute log (an organisation created, then updated again and again: its "state" the kind of its last
    event) is no lifecycle: its stocks are not drafted, and why is said; ergostat's own materializations are never read."""
    org = JOBS.replace("job", "org").replace("submitted", "created").replace("started", "updated") \
        .replace("finished", "deleted").replace("source == 'farm'", "source == 'crm'")
    p = project(tmp_path, org)
    assert "ergostat.structure" in p.model.spec.items and "ergostat.structure" not in dd.theirs(p.model.spec)
    rng = random.Random(2)
    evs, t = [], 1.7e9
    for i in range(80):
        evs.append({"id": f"c{i}", "time": t + i * 60, "source": "crm", "type": "org.created", "data": {"org": f"o{i}"}})
        for k in range(rng.randint(3, 12)):
            evs.append({"id": f"u{i}-{k}", "time": t + i * 60 + 600 + rng.random() * 1800 + k * 400, "source": "crm",
                        "type": "org.updated", "data": {"org": f"o{i}"}})
    evs.sort(key=lambda e: e["time"])
    m, _ = dd.infer(None, p.model.spec, evs=evs)
    got = [d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks"]
    assert got and all(d["raw"] is None and "attribute log" in d["unexpressed"] for d in got), got
    (tmp_path / "f").mkdir()
    m2_, _ = dd.infer(None, project(tmp_path / "f", JOBS).model.spec, evs=farm())
    assert dd.lifecycle(m2_, "job")[0]                               # a render job's states are its lifecycle


def test_each_waiting_state_of_a_lifecycle_from_its_event_types_is_a_stock(tmp_path):
    """A materialization whose states are the kinds of its events (submitted, started, finished), with work waiting in
    each between them, gets a stock for each state its objects wait in, the flows between them, the finished state a
    cloud."""
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    assert st["raw"] is not None and set(st["stocks"]) == {"job-submitted", "job-started"}, st
    assert set(st["flows"]) == {"job-new-to-submitted", "job-submitted-to-started", "job-started-to-finished"}


def test_a_state_found_later_re_points_the_flow_it_feeds_never_a_second_flow(tmp_path):
    """The owner's farm (2026-12-03): rendering was written first, its arrivals a flow from outside (the backlog not a
    stock yet); once the backlog is found, its stock is added and the flow into rendering re-pointed from it, never a
    second flow into rendering beside the first (each arrival counted twice, the draft failed and the loop, waiting on
    it, never drafted)."""
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    first = JOBS + textwrap.dedent("""\
        stocks:
          job-started: {unit: objects, sensor: {materialization: job, state: started}}
        flows:                              # (as the structure writer writes them)
          job-new-to-started:
            to: job-started
            sensor: {materialization: job, entering: started, over: 1h}
          job-started-to-finished:
            from: job-started
            sensor: {materialization: job, entering: finished, over: 1h}
        """)
    p = project(tmp_path, first)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    got = dd.drafts(m, p.model.spec)
    st = next(d for d in got if d["what"] == "stocks")
    raw = st["raw"]
    adds = [x["name"] for e in raw["edit"] if e.get("add") == "flows" for x in [e, *e.get("more", [])]]
    assert "job-submitted-to-started" not in adds and "job-new-to-submitted" in adds, raw["edit"]
    assert {"part": "flow.job-new-to-started", "set": {"from": "job-submitted", "description": raw["edit"][-1]["set"][
        "description"]}} in raw["edit"]
    assert "job-new-to-started" in st["flows"] and "job-submitted-to-started" not in st["flows"]
    m3.put(p, st["key"], "found", {"what": "stocks", "says": st["says"]})
    out = im.submit(p, "structure-writer", raw)
    assert out["status"] == "proposed", out
    # written: one flow into rendering, from the backlog; the loop's valve is that flow
    from ergostat.numbers import yamledit as ye
    for f, t in ye.apply_together(im.edits(p.model.spec, raw["edit"])).items():
        Path(f).write_text(t)
    p = Project(mdl.load(tmp_path))
    into = [n for n, f in p.model.spec.flows.items() if f.target == "job-started"]
    assert into == ["job-new-to-started"] and p.model.spec.flows["job-new-to-started"].source == "job-submitted"
    loop = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "loop")
    assert loop["valves"] == ["job-new-to-started"] and not loop.get("waits"), loop


def _recorded(p, evs, shift_to_now=True):
    import time as _t
    d = _t.time() - evs[-1]["time"] if shift_to_now else 0.0
    p.events.add_many([{"type": e["type"], "source": e["source"], "data": e["data"], "at": e["time"] + d,
                        "id": e["id"]} for e in evs])


def test_the_structure_finder_drafts_what_the_joint_search_realised(tmp_path):
    """The structure finder runs the joint structure search (``dyninfer.search.improve``) within its budget, and
    drafts its proposals: the stocks and flows of the model it realised; its summary says what the search took."""
    from ergostat.library.run import modelling3 as m3
    p = project(tmp_path, JOBS)
    _recorded(p, farm(days=1.0))
    with m3.own_state():
        got = m3.find(p, 50_000, 1.25, budget=2000)
        drafts, last = m3._read(p)
    assert got["found"] >= 1, got
    sr = last["summary"].get("search") or {}
    assert sr.get("work") is not None and (sr["work"] <= 2000 or sr["stopped"] == "work"), last["summary"]
    assert any(d["what"] == "stocks" and d["state"] == "found" for d in drafts.values()), drafts
    assert m3.declared(p.model.spec) == ["job"]                       # declared: the search never changes it


def test_a_materialization_the_search_re_keys_goes_through_modelling2s_path_and_retires_the_old(tmp_path, monkeypatch):
    """A materialization the search re-keys is drafted as a new version beside the old (modelling2.several, then
    improve.submit, citing the structure it was found as); once its change is written the old one, when inferred, is
    left to modelling2's cleanup (superseded); the owner's declared one never is."""
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import proposals as pr
    from ergostat.numbers.dyninfer.search.changes import materialization_draft
    inferred = JOBS.replace("  job:\n", "  job:\n    # inferred: ergostat.model-change/abc123 (drafted by modelling2's programs)\n", 1)
    p = project(tmp_path, inferred)
    x = materialization_draft({"name": "job", "key": {"farm/job.submitted": "data.job", "farm/job.started": "data.job",
                                                 "farm/job.finished": "data.job"}})
    props = {"materializations": [{**x, "supersedes": "job", "saved": 120.0, "move": "re-key job"}]}
    (d,) = m3.materialization_drafts(props, p.model.spec)
    assert d["materialization"] == "job-v2" and d["supersedes"] == "job" and d["what"] == "materialization"
    with m3.own_state():
        m3.put(p, d["key"], "found", {"what": "materialization", "says": d["says"]})
        m3._keep(p, {d["key"]: {"state": "found", "says": d["says"], "raw": d["raw"], "what": "materialization",
                                "proj": d["proj"]}})
        out = m3.propose(p)
        assert out["proposed"] == 1, out
        drafts, _ = m3._read(p)
        change = drafts[d["key"]]["change"]
        y = pr.stored(p)[change]
        assert "job-v2:" in y["edit"]["diff"] and "# inferred:" in y["edit"]["diff"]
        assert "items.job-v2" in y["subject"]["refs"], y.get("subject")     # held to it: a change elsewhere carries it
        monkeypatch.setattr(pr, "stored", lambda p_: {change: {**y, "state": "accepted"}})
        m3.propose(p, submit=False)
        st = m3._store()
        with st.opened(p) as c:
            sup = st.meta(c, "superseded", {})
    assert sup["job"]["by"] == "job-v2" and sup["job"]["change"] == change

def _held_full(tmp_path: Path, extra: str = "") -> tuple[Project, float, float]:
    """The farm (a pool of 20 kept full: rendering barely moves) recorded for a day, a change made at its middle."""
    import time as _t
    now = _t.time()
    p = project(tmp_path, JOBS + textwrap.dedent(extra))
    evs = farm(days=1.0, t0=now - 86400)
    p.events.add_many([{"type": e["type"], "source": e["source"], "at": e["time"], "data": e["data"]} for e in evs
                       if e["time"] <= now])
    return p, now - 43200, now


def _judged(tmp_path: Path, p: Project, raw: dict, made: float, key: str) -> dict:
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    from ergostat.numbers import judge as jd
    from ergostat.numbers import proposals as pr
    m3.put(p, key, "found", {"what": "stocks", "says": "drafted"})
    got = im.submit(p, "structure-writer", raw, at=made)
    assert got["status"] == "proposed", got
    for h in (0.25, 0.5, 1.0, 2.0):
        jd.run(Project(mdl.load(tmp_path)), "judge", at=made + h * 3600)
        x = pr.stored(Project(mdl.load(tmp_path)))[got["id"]]
        if x["state"] not in ("checked", "testing"):
            break
    return x


def test_a_pool_held_full_is_passed_on_its_flows_conservation_not_held_back_for_not_moving(tmp_path):
    """A stock held at its limit (the farm's 20 rendering) barely moves, so persistence replays it as well as its flows
    do and the record cannot tell them apart; the judge passes the draft on what it claims: its flows conserve its
    stocks on the record held out, and the model passes the extreme-conditions tests. At its first look (the
    hold-out), not after three hold-outs and an inconclusive."""
    p, made, now = _held_full(tmp_path)
    m, _ = dd.infer(None, p.model.spec, evs=[e for e in farm(days=1.0, t0=now - 86400) if e["time"] <= made])
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    x = _judged(tmp_path, p, st["raw"], made, st["key"])
    why = (x.get("verdict") or {}).get("why") or ""
    assert x["state"] in ("accepted", "verified") and "conserve" in why and "extreme-conditions" in why, (x["state"], why)
    assert float((x.get("verdict") or {}).get("held") or 0) <= 0.25 * 3600 + 1


def test_flows_that_count_an_arrival_twice_do_not_conserve_and_are_never_passed_so(tmp_path):
    """The owner's farm before a7c1b8a1b: a second flow into rendering beside the first counts each arrival twice;
    replayed from its flows the stock runs away from its record: no pass on conservation."""
    p, made, _ = _held_full(tmp_path, """\
        stocks:
          job-started:
            unit: objects
            sensor: {materialization: job, state: started}
        flows:
          job-new-to-started:
            to: job-started
            sensor: {materialization: job, entering: started, over: 1h}
          job-started-to-finished:
            from: job-started
            sensor: {materialization: job, entering: finished, over: 1h}
        """)
    key = dd.key_of("stocks", "job", "started", "submitted")
    sensor = lambda st: {"materialization": "job", "entering": st, "over": "1h"}       # noqa: E731
    raw = {"kind": "structure", "parts": ["stock.job-submitted", "stock.job-started"], "confidence": 0.5,
           "title": "job's stocks and flows, inferred by modelling3",
           "edit": [{"add": "stocks", "name": "job-submitted",
                     "set": {"unit": "objects", "sensor": {"materialization": "job", "state": "submitted"}}},
                    {"add": "flows", "name": "job-new-to-submitted", "set": {"to": "job-submitted",
                                                                             "sensor": sensor("submitted")},
                     "more": [{"name": "job-submitted-to-started", "set": {
                         "from": "job-submitted", "to": "job-started", "sensor": sensor("started")}}]}],
           "reasons": [{"says": "drafted", "evidence": f"structure:ergostat.structure/{key}"}],
           "dynamics": {"by": "modelling3", "materialization": "job", "skill": None}}
    x = _judged(tmp_path, p, raw, made, key)
    why = (x.get("verdict") or {}).get("why") or x.get("undecided") or ""
    assert x["state"] not in ("passed", "accepted", "verified") and "conserve" not in why, (x["state"], why)


def test_thresholds_scale_with_the_records_own_clock_so_a_fast_farm_keeps_its_stocks_and_loop(tmp_path):
    """dyninfer's thresholds in seconds (a state held under a minute is no stock, a valve's events within 10 s of its
    controller's record, the sensor's lags) assume work that waits minutes. The same farm run 80 times faster (renders
    of 45 s, a dispatcher every 4 s) keeps its rendering stock and its loop: the thresholds scale with the
    record's slowest median dwell. A farm on its own clock keeps every threshold as it was (scale 1)."""
    t0 = 1.7e9
    slow = farm(days=3.0, t0=t0, rate=0.07)                # (about as many submitted as it renders: no backlog grows)
    fast = [{**e, "time": t0 + (e["time"] - t0) / 80} for e in slow]
    spec = project(tmp_path, JOBS).model.spec
    m_slow, _ = dd.infer(None, spec, evs=slow)
    m_fast, _ = dd.infer(None, spec, evs=fast)
    assert m_slow["record"].scale == 1.0
    assert 0.0 < m_fast["record"].scale < 0.2, m_fast["record"].scale
    for m in (m_slow, m_fast):
        assert {"job:started", "job:submitted"} <= set(m["stocks"]), (m["record"].scale, sorted(m["stocks"]), m["transient"])
        lp = next(iter(m["loops"].values()), None)
        assert lp is not None and lp["sensor"] == "job:started" and lp["sign"] < 0, (m["record"].scale, m["loops"])



def _logs(t0=1.7e9, n=200):
    """An access log (a record each request, no object named twice) and a metric stream (a collector's minute
    readings), as aws-sim's lb-feed and rds-feed send them."""
    evs = []
    for i in range(n):
        evs.append({"id": f"r{i}", "time": t0 + i * 7, "source": "lb-feed", "type": "lb.access",
                    "data": {"client": f"192.0.2.{i % 250}:{40000 + i}", "request": "GET /", "sent_bytes": 100 + i}})
    for i in range(60):
        evs.append({"id": f"m{i}", "time": t0 + i * 60, "source": "rds-feed", "type": "aws.metricstream",
                    "data": {"metric_name": "CPUUtilization", "value": {"max": 40 + i % 7}}})
    evs.sort(key=lambda e: e["time"])
    return evs


def test_records_are_counted_by_a_flow_and_metric_streams_read_as_readings(tmp_path):
    """Events no materialization reads that are not objects: an access log is records (a flow counting them an hour into
    their running total, sensed over ergostat_events_total for the family); a collector's metric stream is readings
    (an exogenous auxiliary for each of its metric series); one with no series is unexpressed, saying why. Both are
    proposed through ergostat's check."""
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    p = project(tmp_path)
    evs = _logs()
    series = {"rds-feed": ["aws_rds_cpuutilization_average", "aws_rds_read_iops_sum"]}
    (one,) = dd.record_drafts(p.model.spec, evs, {("lb-feed", "lb.access"): "records"}, series)   # one change for all
    assert one["families"] == [["lb-feed", "lb.access"], ["rds-feed", "aws.metricstream"]] and one["raw"]["dynamics"]
    assert set(one["flows"]) == {"lb-access", "aws-metricstream-readings"}
    assert set(one["stocks"]) == {"lb-access-recorded", "aws-metricstream-readings-recorded"}   # deliveries counted
    edits = {e["add"]: [e, *e.get("more", [])] for e in one["raw"]["edit"]}
    flow = next(x for x in edits["flows"] if x["name"] == "lb-access")["set"]
    assert flow["to"] == "lb-access-recorded" and 'ergostat_events_total{source="lb-feed",type="lb.access"}' in \
        flow["sensor"]["query"]["promql"]
    aux = edits["auxiliaries"][0]
    assert aux["name"] == "aws-rds-cpuutilization-average-reading"   # (the series' own name is its collector's)
    assert aux["set"]["exogenous"] is True and 'ergostat_sensor="rds-feed"' in aux["set"]["sensor"]["query"]["promql"]
    ebs = [{**e, "id": "x" + e["id"], "source": "ebs-feed"} for e in evs if e["source"] == "rds-feed"]
    (two,) = dd.record_drafts(p.model.spec, evs + ebs, {("lb-feed", "lb.access"): "records"},
                              {**series, "ebs-feed": ["aws_ebs_volume_read_ops_sum"]})   # one type, two sources
    assert set(two["flows"]) == {"lb-access", "aws-metricstream-readings", "rds-feed-aws-metricstream-readings"}
    m3.put(p, two["key"], "found", {"what": two["what"], "says": two["says"]})
    assert im.submit(p, "structure-writer", two["raw"])["status"] == "proposed"
    m3.put(p, one["key"], "found", {"what": one["what"], "says": one["says"]})
    out = im.submit(p, "structure-writer", one["raw"])
    assert out["status"] == "proposed", out
    none = dd.record_drafts(p.model.spec, evs, {("rds-feed", "aws.metricstream"): "readings"}, {})   # no series
    assert next(d for d in none if d["families"] == [["rds-feed", "aws.metricstream"]])["unexpressed"]


def test_what_the_model_reads_as_records_or_readings_is_explained(tmp_path):
    """The coverage measure counts an event no materialization reads explained when the model counts its family (PromQL
    over ergostat_events_total for it: records, or a metric stream's deliveries); reading a collector's metric series
    alone explains none of its events; an integral block's setting.stepped is ergostat's own, never the world's."""
    from ergostat.numbers import unexplained as ux
    p = project(tmp_path, textwrap.dedent("""\
        stocks:
          aws-metricstream-readings-recorded:
            unit: readings
            cumulative: true
            sensor: {query: {source: promql, promql: 'sum(ergostat_events_total{source="rds-feed",type="aws.metricstream"})'}}
          lb-access-recorded:
            unit: records
            cumulative: true
            sensor: {query: {source: promql, promql: 'sum(ergostat_events_total{source="lb-feed",type="lb.access"})'}}
        flows:
          lb-access:
            to: lb-access-recorded
            sensor: {query: {source: promql, promql: 'sum(increase(ergostat_events_total{source="lb-feed",type="lb.access"}[1h]))'}}
          aws-metricstream-readings:
            to: aws-metricstream-readings-recorded
            sensor: {query: {source: promql, promql: 'sum(increase(ergostat_events_total{source="rds-feed",type="aws.metricstream"}[1h]))'}}
        auxiliaries:
          rds-cpu:
            exogenous: true
            sensor: {query: {source: promql, promql: 'avg(aws_rds_cpuutilization_average{ergostat_sensor="rds-feed"})'}}
        """))
    spec = p.model.spec
    evs = _logs()
    assert all(ux.why(spec, e) is None for e in evs)
    assert ux.why(spec, {"source": "rds-feed", "type": "aws.eventbridge", "data": {"detail": "backup"}}) == "unread"
    assert ux.why(spec, {"source": "lb-feed", "type": "lb.target", "data": {"x": 1}}) == "unread"
    assert ux.why(spec, {"source": "rds-feed", "type": "aws.other", "data": {"x": 1}}) == "unread"   # (series alone)
    adapt = next(n for n, b in spec.blocks.items() if b.type == "integral")    # (the template's validate-batch adapt)
    step = {"type": "setting.stepped", "source": adapt, "data": {"value": 7}}
    assert ux.own(step, spec) and not ux.own(step) and not ux.own({**step, "source": "someone"}, spec)


def test_a_counted_family_unread_yet_is_read_from_the_record_for_the_judge(tmp_path):
    """A records draft's stock and flow (PromQL over ergostat_events_total, no reading until written) are read from the
    event record while the judge tries the change: the stock the family's events since the window's start, the flow
    the events as they came; so its replay can beat persistence."""
    import time as _t
    from ergostat.numbers import observe as ob
    p = project(tmp_path, textwrap.dedent("""\
        stocks:
          lb-access-recorded:
            unit: records
            cumulative: true
            sensor: {query: {source: promql, promql: 'sum(ergostat_events_total{source="lb-feed",type="lb.access"})'}}
        flows:
          lb-access:
            to: lb-access-recorded
            sensor: {query: {source: promql, promql: 'sum(increase(ergostat_events_total{source="lb-feed",type="lb.access"}[1h]))'}}
        """))
    now = _t.time()
    evs = [e for e in _logs(t0=now - 1800, n=200) if e["source"] == "lb-feed"]
    p.events.add_many([{"type": e["type"], "source": e["source"], "data": e["data"], "at": e["time"], "id": e["id"]}
                       for e in evs])
    d = ob.measured(p, ob.Grid(now - 1800, now, 30))
    lv = d.values["stock.lb-access-recorded"]
    assert lv[-1] == 200 and lv == sorted(lv) and lv[0] < 20, lv
    assert d.how["flow.lb-access"].startswith("its lb.access events")
    assert d.counted["flow.lb-access"].between(now - 1801, now) == 200


def test_a_materializations_stocks_and_flows_are_held_to_their_own_parts_not_superseded_by_any_change(tmp_path):
    """The owner's farm (2026-12-03): a materialization's stocks-and-flows change, every part it names new, was recorded
    with no subject and superseded by the first unrelated change written (a counted family of records), so the loop
    waiting on it was never judged. Its subject is the parts it adds and the materialization they count: carried over a
    change elsewhere, superseded by one to the materialization it counts."""
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    from ergostat.numbers import proposals as pr
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    m3.put(p, st["key"], "found", {"what": "stocks", "says": st["says"]})
    out = im.submit(p, "structure-writer", st["raw"])
    assert out["status"] == "proposed", out
    sub = pr.stored(p)[out["id"]]["subject"]
    assert "items.job" in sub["refs"] and "stock.job-started" in sub["refs"] and "stock.job-started" in sub["new"]
    y = tmp_path / "ergostat.yaml"
    y.write_text(y.read_text() + "parameters:\n  elsewhere: {value: 3, unit: 1}\n")   # a change elsewhere, written
    p = Project(mdl.load(tmp_path))
    assert pr.supersede(p, p.model.spec) == []
    x = pr.stored(p)[out["id"]]
    assert x["status"] == "pending" and x["version"] == pr.ver.version(p.model.spec), x["state"]
    y.write_text(y.read_text().replace("      finished: {when", "      cancelled: {when: type == 'job.cancelled', "
                                       "job: data.job, state: set('finished')}\n      finished: {when"))
    p = Project(mdl.load(tmp_path))                  # the materialization healed above where its sections were to go:
    assert pr.fails(p, x) is None                    # put at the file's end, never inside the materialization
    assert pr.supersede(p, p.model.spec) == [] and pr.stored(p)[out["id"]]["status"] == "pending"
    y.write_text(y.read_text().replace("elsewhere: {value: 3", "elsewhere: {value: 4"))
    p = Project(mdl.load(tmp_path))                  # and the model moved since: the heal only widened what it counts
    assert pr.supersede(p, p.model.spec) == []       # (a kind of event added, every state kept): carried, its clock kept
    x2 = pr.stored(p)[out["id"]]
    assert x2["status"] == "pending" and x2["version"] == pr.ver.version(p.model.spec) and x2["made"] == x["made"]
    assert x2["widened"] == ["items.job"]
    y.write_text(y.read_text().replace("      started: {when: type == 'job.started', job: data.job, state: set('started')}\n",
                                       "").replace("elsewhere: {value: 4", "elsewhere: {value: 5"))
    p = Project(mdl.load(tmp_path))                  # a kind of event it counts taken away: what it counts changed
    assert pr.supersede(p, p.model.spec) == [out["id"]]
    why = pr.changes(p)[out["id"]][1]["why"]
    assert "items.job" in why and "edited since" in why, why


def test_a_change_carried_over_a_heal_that_widens_what_it_counts_but_not_one_that_narrows_it(tmp_path):
    """The farm live at 10x (2026-12-03): the stocks drafted on job were superseded at 12 minutes, the moment their
    hold-out could have passed, because a heal had added job.failed to the materialization at 8 ("items.job edited since it
    was made"), and the next draft needed its own 10-minute hold-out. A change that only counts a materialization is carried
    over a change that widens it (a new kind of event and a new state; its key and every state and kind it had kept),
    keeping when it was made; one that takes a state of it away lets it go."""
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    from ergostat.numbers import proposals as pr
    p = project(tmp_path, JOBS + "parameters:\n  elsewhere: {value: 3, unit: 1}\n")
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    m3.put(p, st["key"], "found", {"what": "stocks", "says": st["says"]})
    out = im.submit(p, "structure-writer", st["raw"])
    x = pr.stored(p)[out["id"]]
    assert x["subject"]["reads"]["items.job"]["states"] == ["submitted", "started", "finished"]
    y = tmp_path / "ergostat.yaml"
    y.write_text(y.read_text().replace("values: [submitted, started, finished]", "values: [submitted, started, finished, failed]")
                 .replace("      finished: {when", "      failed: {when: type == 'job.failed', job: data.job, "
                          "state: set('failed')}\n      finished: {when")
                 .replace("elsewhere: {value: 3", "elsewhere: {value: 4"))     # (and the model's version moved)
    p = Project(mdl.load(tmp_path))
    assert "failed" in p.model.spec.items["job"].states
    assert pr.supersede(p, p.model.spec) == []
    y2 = pr.stored(p)[out["id"]]
    assert y2["status"] == "pending" and y2["made"] == x["made"] and y2["widened"] == ["items.job"]
    assert "failed" in y2["subject"]["reads"]["items.job"]["states"]   # held to the materialization as it is now
    y.write_text(y.read_text().replace("values: [submitted, started, finished, failed]", "values: [submitted, finished, failed]")
                 .replace("set('started')", "set('submitted')").replace("value: 4", "value: 5"))
    p = Project(mdl.load(tmp_path))
    assert pr.supersede(p, p.model.spec) == [out["id"]]


def test_two_states_the_search_merged_in_the_models_materialization_are_never_drafted_as_one_state(tmp_path, monkeypatch):
    """The owner's farm (2026-12-03): the search merged two states of the model's own materialization (``cancelled+
    submitted``), a merge no materialization draft can say; its stocks were drafted on the merged state, a sensor on a state
    job does not have, refused at the check. A merge the model cannot say is left out of the model drafted from
    (``sayable``), and a stock on a state the materialization lacks is never drafted."""
    from ergostat.numbers.dyninfer import search
    from ergostat.numbers.dyninfer.search import moves as mv
    from ergostat.numbers.dyninfer.search import system as sy
    p = project(tmp_path, JOBS)
    spec, evs = p.model.spec, farm(days=1.0)
    projs = dd.materializations(spec, evs, every=True)
    t0, t1 = evs[0]["time"], evs[-1]["time"]
    cut = t0 + (1 - dd.HOLD_OUT) * (t1 - t0)
    merge = mv.MergeStates(target="job", a="submitted", b="finished")
    assert search.unsaid(merge, projs)
    merged = search.realise(evs, projs, cut, [merge])                 # drafted from a model with the merge in it:
    assert any("+" in n for n in merged["stocks"]), sorted(merged["stocks"])
    st = [d for d in dd.drafts(merged, spec) if d["what"] == "stocks"]
    assert st and all(d["raw"] is None and "not a state of job" in d["unexpressed"] for d in st), st

    def found(*a, **k):                                                # the search took the merge
        ctx = sy.Context(evs, projs, cut)
        return {"changes": [merge], "pinned": mv.PinLoops.of(ctx.system([merge]), ctx.system([])), "context": ctx,
                "start": 1.0, "score": 0.0, "steps": [], "history": []}
    monkeypatch.setattr(search, "search", found)
    m = search.improve(evs, projs, cut, sayable=True)
    assert m["search"]["unsaid"] and not m["search"]["accepted"]
    st = next(d for d in dd.drafts(m, spec) if d["what"] == "stocks")
    assert st["raw"] is not None and set(st["stocks"]) == {"job-submitted", "job-started"}, st


def test_a_loop_is_held_out_only_since_what_it_senses_was_last_measured_anew(tmp_path, monkeypatch):
    """The owner's farm at speed 4 (2026-12-03): the loop was drafted while failed jobs still counted as rendering, and
    the job materialization was healed to take job.failed three minutes later; the decisions before the heal were read
    against a stock 2 to 5 above what the dispatcher saw, and the loop failed held out. Its decisions are judged only
    since the stock it senses, or the materialization its sensor counts, was last changed by a change written."""
    import time as _t
    from ergostat.numbers import proposals as pr
    from ergostat.numbers import trial as tr
    p = project(tmp_path, JOBS + "stocks:\n  job-started: {unit: objects, sensor: {materialization: job, state: started}}\n")
    assert lj.measured_since(p, p.model.spec, "job-started") is None
    healed = _t.time() - 600
    pr.event(p, "heal1", "made", {"title": "materialization job healed", "kind": "structure", "parts": ["items.job"]})
    pr.event(p, "heal1", "accepted", {"decided": healed})
    pr.event(p, "other", "made", {"title": "elsewhere", "kind": "structure", "parts": ["stock.elsewhere"]})
    pr.event(p, "other", "accepted", {"decided": _t.time() - 60})
    assert lj.measured_since(p, p.model.spec, "job-started") == healed
    seen = {}
    monkeypatch.setattr(tr, "edits_of", lambda x: [])
    monkeypatch.setattr(tr, "spec_after", lambda p_, e: p_.model.spec)
    monkeypatch.setattr(lj, "held_out", lambda p_, spec, loop, since, until: seen.setdefault("since", since) and
                        {"n": 0, "skill": None, "why": "none"})
    x = {"made": healed - 600, "loop": {"decides": ["farm", "dispatch.decision"], "sensor": "job-started",
                                        "fit": [20.0, -1.0]}}
    lj.judged(p, x, p.model.spec)
    assert seen["since"] == healed


def test_a_materializations_stocks_under_test_are_not_drafted_again_with_another_set_of_states(tmp_path, monkeypatch):
    """The workqueue at 60x (2026-12-03): the agents' stocks were drafted three times in four minutes as the search
    found (called, rostered), then (called, done, on, rostered, started), then (called, on, rostered, started), each a
    change of its own held out from nothing, each superseded or revised as another landed, so the staffing loop waited
    for its flow all run. While a materialization's stocks are under the judge, another set found for it waits for the
    verdict; a family of records a change under test takes is not drafted into a second change."""
    from ergostat.library.run import modelling3 as m3
    p = project(tmp_path, JOBS)
    spec = p.model.spec
    sets = iter([["called", "rostered"], ["called", "on", "rostered", "started"]])

    def drafts(m, spec_):
        st = next(sets)
        return [{"key": dd.key_of("stocks", "job", *st), "what": "stocks", "materialization": "job", "says": f"job {st}",
                 "raw": {"kind": "structure"}}]
    monkeypatch.setattr(m3, "infer", lambda *a, **k: ({"stocks": {}}, [], None))
    monkeypatch.setattr(dd, "summary", lambda m: {k: 0 for k in ("stocks", "flows", "loops", "cascades", "dormant", "bits")})
    monkeypatch.setattr(dd, "drafts", drafts)
    records = dd.record_drafts
    monkeypatch.setattr(dd, "record_drafts", lambda *a, **k: [])
    assert m3.find(p, 1000, 1.25)["found"] == 1
    drafts_, _ = m3._read(p)
    (k1,) = drafts_
    m3._keep(p, {k1: {**drafts_[k1], "state": "proposed"}})
    out = m3.find(p, 1000, 1.25)
    assert out["found"] == 0 and out["kept"] == 1
    assert list(m3._read(p)[0]) == [k1]
    evs = [{"source": "s", "type": "a.b", "data": {"x": "y"}, "time": 1.7e9 + i} for i in range(40)]
    fams = lambda busy: [f for d in records(spec, evs, {}, {}, busy) for f in d.get("families") or []]  # noqa: E731
    assert fams(()) == [["s", "a.b"]] and fams({("s", "a.b")}) == []


def test_a_stocks_change_carried_over_a_widening_is_redrafted_held_out_since_it_was_made(tmp_path, monkeypatch):
    """The farm at 10x (2026-12-04): its stocks change, carried over the heal that added job.failed, stayed under test
    16 minutes and undecided: its flows, found on the materialization before the heal, no longer conserve (a job now leaves
    started for failed). Found again on the materialization as it is, a stocks draft that fits nothing (flows measured, no
    law) replaces the change, held out since the one it replaces was made; one with a fitted law would start afresh."""
    import copy
    import json
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    from ergostat.numbers import proposals as pr
    p = project(tmp_path, JOBS + "parameters:\n  elsewhere: {value: 3, unit: 1}\n")
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    st = {**st, "fitted": False}
    m3.put(p, st["key"], "found", {"what": "stocks", "says": st["says"]})
    out = im.submit(p, "structure-writer", st["raw"], at=1000.0)
    m3._keep(p, {st["key"]: {"state": "proposed", "says": st["says"], "raw": st["raw"], "what": "stocks",
                             "materialization": "job", "change": pr.item_of(out["id"])}})
    y = tmp_path / "ergostat.yaml"
    y.write_text(y.read_text().replace("values: [submitted, started, finished]", "values: [submitted, started, finished, failed]")
                 .replace("      finished: {when", "      failed: {when: type == 'job.failed', job: data.job, "
                          "state: set('failed')}\n      finished: {when").replace("value: 3", "value: 4"))
    p = Project(mdl.load(tmp_path))
    assert pr.supersede(p, p.model.spec) == [] and pr.stored(p)[out["id"]]["widened"]
    again = copy.deepcopy(st)
    again["raw"]["edit"][0]["set"]["description"] += " (found again)"
    monkeypatch.setattr(m3, "infer", lambda *a, **k: ({"stocks": {}}, [], None))
    monkeypatch.setattr(dd, "summary", lambda m: {k: 0 for k in ("stocks", "flows", "loops", "cascades", "dormant", "bits")})
    monkeypatch.setattr(dd, "drafts", lambda m, spec: [again])
    monkeypatch.setattr(dd, "record_drafts", lambda *a, **k: [])
    assert m3.find(p, 1000, 1.25)["found"] == 1
    got = m3.propose(p)
    assert got["proposed"] == 1, got
    was = pr.changes(p)[out["id"]][1]
    assert pr.changes(p)[out["id"]][0] == "superseded" and "redrafted" in was["why"], was
    new = next(x for x in pr.stored(p).values() if x["id"] != out["id"])
    assert new["made"] == 1000.0 and new["created"] > 1000.0
    assert "found again" in json.dumps(new["edit"])


def test_a_sensor_is_served_by_one_long_lived_process(tmp_path):
    """modelling3's sensors are daemons (SPEC §9.7): ``modelling3 serve COMMAND`` answers each reading asked on its
    standard input by COMMAND in the one process, the project kept loaded while its files are unchanged (a reading a
    process cost a fifth of a second every ten seconds a sensor, and most of a replay's time)."""
    import json
    import os
    import subprocess
    import sys
    project(tmp_path, JOBS)
    asks = [{"op": "read", "sensor": "keys-due.sensor", "request": "a"},
            {"op": "read", "sensor": "keys-due.sensor", "request": "b"}, {"op": "stop"}]
    env = {**os.environ, "ERGOSTAT_HOME": str(tmp_path / "home")}
    env.pop("ERGOSTAT_STATE_DIR", None)
    p = subprocess.run([sys.executable, "-m", "ergostat.library.run", "modelling3", "serve", "keys-due", "--regrow",
                        "1.25"], input="".join(json.dumps(a) + "\n" for a in asks), capture_output=True, text=True,
                       cwd=tmp_path, env=env, timeout=60)
    got = [json.loads(x) for x in p.stdout.splitlines()]
    assert got == [{"reading": 0.0, "request": "a"}, {"reading": 0.0, "request": "b"}], p.stderr
    p = subprocess.run([sys.executable, "-m", "ergostat.library.run", "modelling3", "serve", "no-such"],
                       input=json.dumps(asks[0]) + "\n", capture_output=True, text=True, cwd=tmp_path, env=env, timeout=60)
    (one,) = [json.loads(x) for x in p.stdout.splitlines()]
    assert one["request"] == "a" and "error" in one
    t = (Path(__file__).resolve().parent.parent / "ergostat/library/templates/modelling3/template.yaml").read_text()
    assert "run: ${lib} modelling3 fold" not in t and "serve fold --backfill" in t


def test_a_family_the_models_materializations_read_as_several_kinds_is_told_apart(tmp_path):
    """aws-sim (2026-12-04): Kubernetes' one watch stream holds the pods, the ReplicaSets, the autoscalers and the
    controllers' Events; read as one family, no controller's decisions stood out, and the structure finder found no
    loop at all. dyninfer reads such a family as the model's materializations' kinds of event (``record.kinds_of``), a
    family read as one kind left whole; loopjudge reads a loop's records of a kind by the model's materialization."""
    from ergostat.numbers.dyninfer.record import Record, kinds_of
    evs = [{"id": f"e{i}", "time": 1.7e9 + i, "source": "k8s", "type": "watch", "data": {"kind": k, "name": f"x{i % 3}"}}
           for i, k in enumerate(["Pod", "ReplicaSet", "Pod", "ReplicaSet"] * 5)]
    evs += [{"id": f"j{i}", "time": 1.7e9 + i, "source": "farm", "type": "job.started", "data": {"job": f"j{i}"}}
            for i in range(5)]
    projs = [{"name": "pod", "members": {}, "kinds": {e["id"]: "pod" for e in evs if e["data"].get("kind") == "Pod"}},
             {"name": "rs", "members": {}, "kinds": {e["id"]: "set" for e in evs if e["data"].get("kind") == "ReplicaSet"}},
             {"name": "job", "members": {}, "kinds": {e["id"]: "started" for e in evs if e["source"] == "farm"}}]
    sub = kinds_of(evs, projs)
    assert sub["e0"] == "pod.pod" and sub["e1"] == "rs.set" and "j0" not in sub
    rec = Record(evs, projs)
    assert {("k8s", "watch", "pod.pod"), ("k8s", "watch", "rs.set"), ("farm", "job.started")} == set(rec.by_fam)
    p = project(tmp_path, JOBS + "  other:\n    query: source == 'farm' and type == 'job.other'\n    key: [job]\n    fields: {job: text}\n"
                "    events:\n      one: {when: data.n == 1, job: data.job}\n      two: {when: data.n == 2, job: data.job}\n")
    for i in range(6):
        p.events.add("job.other", source="farm", data={"job": f"j{i}", "n": 1 + i % 2})
    got = lj.records(p, p.model.spec, ["farm", "job.other", "other.two"], 0)
    assert [e["data"]["n"] for e in got] == [2, 2, 2]
    assert len(lj.records(p, p.model.spec, ["farm", "job.other"], 0)) == 6


def test_a_law_reading_a_stock_another_draft_adds_is_measured_not_written(tmp_path, monkeypatch):
    """aws-sim (2026-12-04): a materialization's stocks were drafted with a law reading the level of a stock that only
    another draft (still waiting) adds, and the change was refused: the model it leaves does not compile. Such a law is
    left out, its flow measured and said so."""
    from types import SimpleNamespace
    p = project(tmp_path, JOBS)
    spec = p.model.spec
    m, _ = dd.infer(None, spec, evs=farm())
    names = dd.stock_names(m, spec)
    monkeypatch.setattr(dd, "stock_names", lambda m_, s_: {**names, "other:x": "other-x"})
    laws_, step = dd.laws(m)
    fake = {n: SimpleNamespace(w=[0.1, 0.2], feats=["level:other:x"]) for n in laws_}
    st = next(d for d in dd.stock_drafts(m, spec, fake, step) if d["what"] == "stocks")
    sets = [x["set"] for e in st["raw"]["edit"] for x in [e, *e.get("more", [])]]
    assert st["raw"] is not None and not any("other-x" in str(x.get("equation") or "") for x in sets), sets
    assert "which another draft adds" in str(st["raw"]["edit"])


def test_the_judge_never_reads_modellings_own_stocks(tmp_path, monkeypatch):
    """A change to the model of the world is judged on the world's stocks: modelling's own (its backlogs, a ``once``
    template's parts) are never among the stocks the judge pairs with the record, near what a change touches or in
    the rest of the model."""
    from types import SimpleNamespace

    from ergostat.numbers import fit as ft
    from ergostat.numbers import judge as jd
    p = project(tmp_path, JOBS + """\
stocks:
  waiting-jobs:
    unit: jobs
    description: jobs waiting
    sensor: {materialization: job, state: submitted, every: 1m}
""")
    spec = p.model.spec
    own = [n for n in spec.stocks if n != "waiting-jobs"]
    assert "candidates-folded" in own
    monkeypatch.setattr(ft, "pairs", lambda spec_, data, run, ref: [(i, 1.0, 1.0) for i in range(6)])
    run = SimpleNamespace(how=[f"stock.{n}" for n in spec.stocks])
    assert set(jd.readings(spec, None, run)) == {"stock.waiting-jobs"}


def test_a_fitted_stocks_change_carried_over_a_widening_is_redrafted_afresh(tmp_path, monkeypatch):
    """The farm live at 10x (2026-12-04, again): its stocks change had a fitted law, and the redraft passed it by; the
    change carried over the heal that added job.cancelled and job.failed stayed undecided all run (66%, bound -326% to
    459%), its replay drifting from the record by every job that left started for failed. Found again there with
    another flow, a fitted draft replaces it held out from now (its law was fitted on the record the old change is
    held out on); refitted alone (the same parts), it is left under test."""
    import copy
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers import improve as im
    from ergostat.numbers import proposals as pr
    p = project(tmp_path, JOBS + "parameters:\n  elsewhere: {value: 3, unit: 1}\n")
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    st = {**st, "fitted": True}
    m3.put(p, st["key"], "found", {"what": "stocks", "says": st["says"]})
    out = im.submit(p, "structure-writer", st["raw"], at=1000.0)
    m3._keep(p, {st["key"]: {"state": "proposed", "says": st["says"], "raw": st["raw"], "what": "stocks",
                             "materialization": "job", "change": pr.item_of(out["id"]), "fitted": True}})
    y = tmp_path / "ergostat.yaml"
    y.write_text(y.read_text().replace("values: [submitted, started, finished]", "values: [submitted, started, finished, failed]")
                 .replace("      finished: {when", "      failed: {when: type == 'job.failed', job: data.job, "
                          "state: set('failed')}\n      finished: {when").replace("value: 3", "value: 4"))
    p = Project(mdl.load(tmp_path))
    assert pr.supersede(p, p.model.spec) == [] and pr.stored(p)[out["id"]]["widened"]
    refit = copy.deepcopy(st)
    refit["raw"]["edit"][0]["set"]["description"] += " (refitted)"
    again = copy.deepcopy(st)
    fl = next(e for e in again["raw"]["edit"] if e.get("add") == "flows")
    fl.setdefault("more", []).append({"name": "job-started-to-failed", "set": {
        "from": "job-started", "sensor": {"materialization": "job", "entering": "failed", "over": "1h"}}})
    monkeypatch.setattr(m3, "infer", lambda *a, **k: ({"stocks": {}}, [], None))
    monkeypatch.setattr(dd, "summary", lambda m: {k: 0 for k in ("stocks", "flows", "loops", "cascades", "dormant", "bits")})
    monkeypatch.setattr(dd, "record_drafts", lambda *a, **k: [])
    monkeypatch.setattr(dd, "drafts", lambda m, spec: [refit])
    assert m3.find(p, 1000, 1.25)["found"] == 0                  # refitted alone: the same structure, left under test
    monkeypatch.setattr(dd, "drafts", lambda m, spec: [again])
    assert m3.find(p, 1000, 1.25)["found"] == 1
    assert m3.propose(p)["proposed"] == 1
    was = pr.changes(p)[out["id"]][1]
    assert pr.changes(p)[out["id"]][0] == "superseded" and "from now" in was["why"], was
    new = next(x for x in pr.stored(p).values() if x["id"] != out["id"])
    assert new["made"] > 1000.0


def test_families_turned_away_as_readings_are_never_keyed_by_the_search(tmp_path, monkeypatch):
    """The workqueue replayed (2026-12-04): modelling2 turned the depth gauge and the staffing decisions away as
    readings, but kept no families for it (its candidate had no draft), so nothing knew; four hours in, the joint
    search keyed a materialization by the depth (the gauge's value, and the depth each decision logs beside it), the
    controller's records went into it, and the staffing loop was never found (found offline once that materialization is
    left out). A candidate turned away keeps its families (``verdicts``), and the search never keys them (``apart``)."""
    from ergostat.library.run import modelling2 as m2
    from ergostat.library.run import modelling3 as m3
    from ergostat.numbers.dyninfer import search
    from ergostat.numbers.dyninfer.search import materializations as pj_
    from ergostat.numbers.projinfer import draft as dr
    from ergostat.numbers.projinfer import flat
    from ergostat.numbers.projinfer import infer as inf
    rng = random.Random(2)
    rows, times = [], []
    for k in range(120):
        for g in ("main", "backup", "night"):
            rows.append(flat.flatten({"id": f"e{len(rows)}", "type": "queue.depth", "source": "queue",
                                      "data": {"queue": g, "value": rng.randint(0, 10)}}))
            times.append(900.0 * k + 2 + rng.random())
    res = inf.infer(times, rows)
    pres, allc = dr.presence(rows, inf.cls_of_row), list(res["classes"])
    parts = [{**x, "_group": g} for g, pj in enumerate(res["materializations"]) for x in m2.split(pj, rows)]
    got = [m2.draft_of(pj, n, [{"id": r["id"]} for r in rows], rows, pres, allc, res["vc"])[1]
           for n, pj in enumerate(parts)]
    assert got and all(d["why"].startswith("readings") and d["families"] == [["queue", "queue.depth"]] for d in got)
    p = project(tmp_path, JOBS)
    _recorded(p, farm(days=0.3))
    monkeypatch.setattr(m3, "verdicts", lambda p_: {("queue", "queue.depth"): "readings"})
    seen = {}

    def improve(*a, **k):
        seen.update(k)
        raise RuntimeError("enough")
    monkeypatch.setattr(search, "improve", improve)
    with m3.own_state():
        m3.infer(p, p.model.spec, 50_000)
    assert seen["apart"] == {"queue/queue.depth"}
    from ergostat.numbers.dyninfer.search import proposers, system
    evs = [{"id": f"e{i}", "time": float(i), "source": "queue", "type": "queue.depth", "data": {"v": f"w{i // 2}"}}
           for i in range(40)] + [{"id": f"f{i}", "time": i + 0.5, "source": "queue", "type": "staffing.decision",
                                   "data": {"d": f"w{i // 2}"}} for i in range(40)]
    ctx = system.Context(evs, [], None, apart={"queue/queue.depth"})
    assert "queue/queue.depth" in proposers.records(ctx)
    assert not any("queue/queue.depth" in c.kw["spec"]["key"] for c in proposers.keys(ctx.system([]), ctx, [])
                   if c.kind == "add a materialization")

DESK = """\
materializations:
  item:
    query: source == 'desk' and type.startswith('item.')
    key: [item]
    fields:
      item: text
      state: {values: [arrived, started, done]}
    events:
      arrived: {when: type == 'item.arrived', item: data.item, state: set('arrived')}
      started: {when: type == 'item.started', item: data.item, state: set('started')}
      done: {when: type == 'item.done', item: data.item, state: set('done')}
  agent:
    query: source == 'desk' and (type.startswith('agent.') or type == 'item.started' or type == 'item.done')
    key: [agent]
    fields:
      agent: text
      state: {values: [rostered, called, 'on', started, done]}
    events:
      rostered: {when: type == 'agent.rostered', agent: data.agent, state: set('rostered')}
      called: {when: type == 'agent.called', agent: data.agent, state: set('called')}
      'on': {when: type == 'agent.on', agent: data.agent, state: set('on')}
      started: {when: type == 'item.started', agent: data.agent, state: set('started')}
      done: {when: type == 'item.done', agent: data.agent, state: set('done')}
"""


def desk(hours: float = 30.0, seed: int = 2, t0: float = 1.7e9) -> list[dict]:
    """A help desk: items arrive and wait; agents are called in over the day, come on 10 minutes later, and serve
    the oldest waiting item for 20 minutes at a time. The agent materialization takes the item events that name them (a
    modelling2 draft of the workqueue: an agent's started and done)."""
    rng = random.Random(seed)
    evs, n = [], 0
    agents = [f"a{k}" for k in range(8)]
    for k, a in enumerate(agents):
        evs.append({"id": f"r{a}", "time": t0 + k, "source": "desk", "type": "agent.rostered", "data": {"agent": a}})
    on, busy, waiting = {}, {}, []
    for m in range(int(hours * 60)):
        t = t0 + 60 * m
        if m % 180 == 30 and len(on) < len(agents):
            a = agents[len(on)]
            evs.append({"id": f"c{a}", "time": t, "source": "desk", "type": "agent.called", "data": {"agent": a}})
            on[a] = t + 600
            evs.append({"id": f"o{a}", "time": t + 600, "source": "desk", "type": "agent.on", "data": {"agent": a}})
        if rng.random() < 0.3:
            n += 1
            waiting.append(f"i{n}")
            evs.append({"id": f"a{n}", "time": t, "source": "desk", "type": "item.arrived", "data": {"item": f"i{n}"}})
        for a, ends in list(busy.items()):
            if ends[1] <= t:
                del busy[a]
                evs.append({"id": f"d{ends[0]}", "time": ends[1], "source": "desk", "type": "item.done",
                            "data": {"item": ends[0], "agent": a}})
        for a, since in on.items():
            if since <= t and a not in busy and waiting:
                it = waiting.pop(0)
                busy[a] = (it, t + 1200)
                evs.append({"id": f"s{it}", "time": t + 1, "source": "desk", "type": "item.started",
                            "data": {"item": it, "agent": a}})
    evs.sort(key=lambda e: e["time"])
    return evs


def test_an_agents_states_borrowed_from_its_items_are_one_phase_it_is_on_in(tmp_path):
    """The workqueue (2026-12-04): modelling2's agent materialization takes the item events that name the agent, so an
    agent on shift is on, started or done, and no one of those followed the agents on shift (r < 0.9). The item
    events are steps of the items' lives (each sees one) and the agents' again and again: the states only they set
    are the agent's activity within the phase it came on in. One stock over the three, sensed by its states; the flow
    into it sensed as its agents enter ``on`` from called; the moves between them no flow."""
    p = project(tmp_path, DESK)
    m, _ = dd.infer(None, p.model.spec, evs=desk())
    rp = next(x for x in m["record"].materializations if x["name"] == "agent")
    assert rp.get("phases") == {"on+done+started": ["on", "done", "started"]}, rp.get("phases")
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks" and d["materialization"] == "agent")
    assert st["raw"] is not None, st
    stocks = {s["name"]: s["set"] for e in st["raw"]["edit"] if e.get("add") == "stocks" for s in [e, *e.get("more", [])]}
    flows = {f["name"]: f["set"] for e in st["raw"]["edit"] if e.get("add") == "flows" for f in [e, *e.get("more", [])]}
    assert stocks["agent-on-done-started"]["sensor"] == {"materialization": "agent", "state": ["on", "done", "started"]}
    assert not any(n in stocks for n in ("agent-on", "agent-started", "agent-done"))
    f = flows["agent-called-to-on-done-started"]
    assert f["from"] == "agent-called" and f["to"] == "agent-on-done-started"
    assert f["sensor"] == {"materialization": "agent", "entering": "on", "over": "1h", "from": "called"}
    assert not [n for n in flows if "started-to-done" in n or "done-to-started" in n]
    # (the item's own stocks are untouched: its started is a step of its life)
    rp = next(x for x in m["record"].materializations if x["name"] == "item")
    assert not rp.get("phases")


def test_a_loop_never_waits_for_a_valve_whose_materializations_stocks_cannot_be_said(tmp_path):
    """aws-sim (2026-12-04): the ReplicaSet controller's loop acts through a pod's flow and two of a Deployment's, whose
    materialization's states are only the kinds of its events (no stocks of it, ever): the loop waited for those flows for
    good. A valve of a materialization whose stocks are unexpressed is left out; the loop is drafted on the rest."""
    evs = farm()
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=evs)
    st = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks")
    flows = {f["name"]: f["set"] for e in st["raw"]["edit"] if e["add"] == "flows" for f in [e, *e.get("more", [])]}
    lines = ["stocks:"] + [f"  {s}: {{unit: objects, sensor: {{materialization: job, state: {s[4:]}}}}}"
                           for s in st["stocks"]] + ["flows:"]
    for n, f in flows.items():
        lines.append(f"  {n}: {{" + ", ".join(f"{k}: {v}" for k, v in (("from", f.get("from")), ("to", f.get("to")))
                                                if v) + "}")
    p = project(tmp_path, JOBS + "\n".join(lines) + "\n")
    lp = next(iter(m["loops"].values()))
    m["flows"]["ghost:(new)->a"] = {"kind": "count", "materialization": "ghost", "from": None, "to": "ghost:a",
                                     "times": [], "qty": None, "fams": {}}
    lp["valves"] = list(lp["valves"]) + ["ghost:(new)->a"]
    unsaid = [{"what": "stocks", "materialization": "ghost", "raw": None, "unexpressed": "an attribute log"}]
    loop = next(d for d in dd.loop_drafts(m, p.model.spec, unsaid) if d["what"] == "loop")
    assert loop["raw"] is not None and not loop.get("waits"), loop
    assert loop["valves"] == ["job-submitted-to-started"]
    loop = next(d for d in dd.loop_drafts(m, p.model.spec, []) if d["what"] == "loop")
    assert loop["raw"] is None and "flow.ghost-new-to-a" in loop["waits"]


def test_a_loop_is_judged_on_the_level_its_records_carry_never_on_one_it_read_nor_an_amount(tmp_path):
    """The workqueue's staffing decision carries the agents it wants (``desired``): its calls are few, so its decisions
    are that number. A number its records carry that is the level it senses one for one (the farm's dispatcher logging
    ``rendering``) is what it read, and one equal to what its valves moved (``admitted``) is an amount, capped as they
    are: neither is its decision."""
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    lp = dict(next(iter(m["loops"].values())))
    rec = m["record"]
    for eid in rec.by_fam[("farm", "dispatch.decision")]:
        rec.nums[eid]["wanted"] = rec.nums[eid]["admitted"] + 1.0     # (a number its valves never moved)

    def on(path, r2=0.4, slope=0.1):
        return {**lp, "evidence": {"action": f"field:{path}", "r2": r2, "slope": slope}}
    assert dd.decided_field(m, on("admitted")) is None
    assert dd.decided_field(m, on("wanted")) == "wanted"
    assert dd.decided_field(m, on("wanted", r2=1.0, slope=1.0)) is None
    assert dd.decided_field(m, {**lp, "evidence": {"action": "flow:x"}}) is None


def test_a_loop_the_hazard_found_is_a_reading_by_its_own_lines_slope_never_by_its_stand_in_r2(tmp_path):
    """A loop found by the hazard (``loops.HAZARD``) carries ``r2`` and ``slope`` as stand-ins for its bits and its
    sign: a strong law of a rising sign has both in the band a reading has. Its decision field is a reading only when
    its own line moves one for one with the level and it rarely slips from it."""
    p = project(tmp_path, JOBS)
    m, _ = dd.infer(None, p.model.spec, evs=farm())
    lp = dict(next(iter(m["loops"].values())))
    rec = m["record"]
    for eid in rec.by_fam[("farm", "dispatch.decision")]:
        rec.nums[eid]["wanted"] = rec.nums[eid]["admitted"] + 1.0

    def on(**hz):
        law = {"bits": 120.0, "form": "pia", "sp": 4.0, "eps": 0.005, "k": None, **hz}
        return {**lp, "evidence": {"action": "field:wanted", "r2": 0.97, "slope": 1.0, "hazard": law}}
    assert dd.decided_field(m, on()) == "wanted"                         # (a velocity law: no one-for-one line)
    assert dd.decided_field(m, on(form="lin", k=3.0)) == "wanted"        # (a line, but steeper than a reading)
    assert dd.decided_field(m, on(form="lin", k=1.0, eps=0.4)) == "wanted"   # (one for one, but slipped from often)
    assert dd.decided_field(m, on(form="lin", k=1.0)) is None            # (one for one, always: what it read)


def test_a_written_loops_lag_refitted_on_more_record_is_said_again_as_a_change_of_words(tmp_path):
    """The workqueue's staffing loop, written with the sensor lag fitted at the 759th minute (2400 s: 3669 s in all):
    dyninfer fits it again each pass on more decisions, about alike at every lag, so each pass says another. Its lag
    is refitted on the sensor lag alone, pooled over the passes (their median), the rest of it (half its period, its
    valves' actuation) as said; said again, its block's words, where it moved by a quarter or more; one that barely
    moved, a pass that fits it on nothing (a surrogate), or a block whose words are the owner's, never."""
    p = project(tmp_path, """\
        blocks:
          observed-staffing-decision:
            type: external
            description: "queue/staffing.decision, observed: ergostat never runs or sets it; its decisions follow item-arrived at a lag of 3669s (inferred by modelling3)"
          mine:
            type: external
            description: "the staffing desk: it follows item-arrived at a lag of 3669s"
        """)
    spec = p.model.spec
    d = {"block": "observed-staffing-decision", "sensor": "item-arrived", "decides": "queue/staffing.decision",
         "says": "queue/staffing.decision acts as a controller: ..., lag 1269s, every 900s"}
    raw = dd.refit_lag(spec, d, [2400.0, 0.0, 0.0], 2400.0, "k")
    assert raw["kind"] == "description" and raw["parts"] == ["block.observed-staffing-decision"]
    words = raw["edit"][0]["set"]["description"]
    assert "follow item-arrived at a lag of 1269s (inferred by modelling3)" in words and "3669" not in words
    assert raw["lag_s"] == 1269 and raw["sensor_lag"] == 0.0
    # one pass's lag far off moves nothing: the median of the passes holds
    assert dd.refit_lag(spec, d, [2400.0, 0.0, 3600.0], 2400.0, "k") is None
    assert dd.refit_lag(spec, d, [2400.0, 1800.0, 1800.0], 2400.0, "k") is None          # within a quarter (3069s)
    # the newest pass prefers another sensor: the written one's lag, as the controller's decisions follow it
    lp = {"sensor": "item:started", "decides": "queue/staffing.decision", "lag_s": 2850.0, "sensor_lag": 2400.0}
    m = {"controllers": {"queue/staffing.decision": {"lags": {"item:arrived": {"lag": 0.0, "lag_s": 1269.2, "r2": 0.21, "n": 47}}}}}
    names = {"item:arrived": "item-arrived", "item:started": "item-started"}
    seen = dd.lag_seen(spec, {**d, "sensor": "item-started"}, lp, m, names)
    assert seen["lag"] == 0.0
    # no fit on the written sensor (a surrogate pass): nothing seen
    assert dd.lag_seen(spec, {**d, "sensor": "item-started"}, lp, {"controllers": {}}, names) is None
    # the sensor lag it was said with unknown: the rest of the lag from the newest pass's fit
    assert dd.refit_lag(spec, d, [0.0], None, "k", seen)["lag_s"] == 1269
    assert dd.lag_seen(spec, {**d, "block": "mine"}, lp, m, names) is None
    assert dd.refit_lag(spec, {**d, "block": "mine"}, [0.0], 2400.0, "k") is None


def test_arrivals_into_a_state_others_move_into_too_are_counted_from_outside_alone(tmp_path):
    """A pod's IP and its load balancer target, one object: it enters target from outside and again from pod. The
    flow of arrivals from outside counts only those (``from: outside``): every entry would count the moves from pod
    twice, and its stocks would not conserve."""
    rng = random.Random(3)
    evs, t0 = [], 1.7e9
    for i in range(160):
        t = t0 + i * 400 + rng.random() * 100
        seq = ["p", "t", "p", "t"] if i % 2 else ["t", "p", "t"]
        for k, s in enumerate(seq):
            evs.append({"id": f"e{i}-{k}", "time": t + k * (300 + rng.random() * 600), "source": "lb",
                        "type": f"x.{s}", "data": {"ip": f"10.0.{i // 200}.{i % 200}"}})
        evs.append({"id": f"e{i}-z", "time": t + 4000 + rng.random() * 600, "source": "lb", "type": "x.gone",
                    "data": {"ip": f"10.0.{i // 200}.{i % 200}"}})
    evs.sort(key=lambda e: e["time"])
    p = project(tmp_path, """\
        materializations:
          ip:
            query: source == 'lb'
            key: [ip]
            fields:
              ip: text
              state: {values: [p, t, gone]}
            events:
              p: {when: type == 'x.p', ip: data.ip, state: set('p')}
              t: {when: type == 'x.t', ip: data.ip, state: set('t')}
              gone: {when: type == 'x.gone', ip: data.ip, state: set('gone')}
        """)
    m, _ = dd.infer(None, p.model.spec, evs=evs)
    stocks = next(d for d in dd.drafts(m, p.model.spec) if d["what"] == "stocks" and d.get("raw"))
    flows = {f["name"]: f["set"] for e in stocks["raw"]["edit"] if e.get("add") == "flows" for f in [e, *e.get("more", [])]}
    news = {n: f for n, f in flows.items() if "from" not in f and f.get("to")}
    assert news, flows
    for n, f in news.items():
        moved_in = [g for g in flows.values() if g.get("to") == f["to"] and g.get("from")]
        if moved_in:
            assert f["sensor"].get("from") == "outside", (n, f)


def test_the_writer_is_started_only_for_candidates_it_has_something_to_do_for(monkeypatch):
    """candidates-to-write (the candidate writer's gate): a validated candidate not proposed yet, or one whose change
    the judge has decided; one whose change waits for the judge's verdict is the judge's, and starts no writer."""
    import contextlib

    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers import proposals as pr
    cands = {"a": {"state": "validated"}, "b": {"state": "validated", "change": "c1"},
             "c": {"state": "validated", "change": "c2"}, "d": {"state": "validated", "change": "c3"},
             "e": {"state": "written", "change": "c4"}, "f": {"state": "rejected"}}
    changes = {"c1": {"state": "testing"}, "c2": {"state": "accepted"}, "c3": {"state": "failed"},
               "c4": {"state": "accepted"}}

    class Store:
        @staticmethod
        @contextlib.contextmanager
        def opened(p, path=None):
            yield None

        @staticmethod
        def meta(c, k, default=None):
            return cands if k == "candidates" else default
    monkeypatch.setattr(m2, "_store", lambda: Store)
    monkeypatch.setattr(pr, "stored", lambda p: changes)
    assert m2.to_write(None) == 3                     # a (to propose), c (written), d (turned away); b waits
    changes["c1"]["state"] = "passed"
    assert m2.to_write(None) == 3
    changes["c1"]["state"] = "accepted"
    assert m2.to_write(None) == 4
    for x in cands.values():
        x.pop("change", None)
    assert m2.to_write(None) == 4


def test_a_loop_whose_decisions_are_the_objects_it_makes_is_judged_on_its_error_object_by_object(tmp_path):
    """loopjudge on a controller that makes and ends the objects it owns (a ReplicaSet's pods): each pass of an app's
    pods since, against the replicas its own latest record holds for that app less the app's live pods then (its
    moves since the record began); a controller that makes them at random fails."""
    import time as _t
    p = project(tmp_path, "stocks:\n  live: {unit: pods, sensor: {run: echo 0, every: 1m}}\n")
    rng = random.Random(3)
    t0 = _t.time() - 6 * 3600
    live = {"web": 0, "api": 0}
    n = 0
    for i in range(80):
        a = ("web", "api")[i % 2]
        t = t0 + i * 120
        want = rng.randint(1, 9)
        p.events.add("rs", source="k8s", at=t, data={"app": a, "spec": want})
        d = want - live[a] if i < 40 else rng.randint(-3, 3)
        for k in range(abs(d)):
            n += 1
            p.events.add("pod.added" if d > 0 else "pod.deleted", source="k8s", at=t + 0.5 + k * 0.5,
                         data={"app": a, "name": f"p{n}"})
        live[a] += d
    loop = {"decides": ["k8s", "rs"], "sensor": "live", "lag_s": 0.0, "fit": [0.0, 1.0],
            "owned": {"key": "app", "setpoint": "spec", "early": 5.0, "gap": 10.0,
                      "valves": [[["k8s", "pod.added"], 1, "app"], [["k8s", "pod.deleted"], -1, "app"]]}}
    good = lj.held_out(p, p.model.spec, loop, t0 - 10, t0 + 39 * 120 + 60)
    assert good["n"] >= 30 and good["skill"] > 0.9 and lj.verdict(good, 1.0)[0] == "passed", good
    bad = lj.held_out(p, p.model.spec, loop, t0 + 40 * 120 - 10, t0 + 80 * 120)
    assert bad["skill"] is not None and bad["skill"] < 0.1, bad


def test_the_structure_finder_is_due_on_the_worlds_events_alone_never_on_ergostats_own(tmp_path):
    """dynamics-due counts the world's events since the last pass, never ergostat's own (its block runs, readings,
    changes, a materialization's published events): when a pass runs depends on the world, not on how many blocks ran. The
    events a pass reads are the newest of the world's, however many of ergostat's own lie between them."""
    from ergostat.library.run import modelling3 as m3
    p = project(tmp_path, JOBS)
    evs = farm(days=0.5)
    _recorded(p, evs[:400])
    with m3.own_state():
        assert m3.due(p, 1.25) == 1                                     # never inferred
        m3.find(p, 300, 1.25, budget=0)
        _, last = m3._read(p)
        assert last["read"] == 300 and last["world"] == 400
        for i in range(500):                                          # ergostat's own: many, never the world's
            p.events.add("block.ran", source="ergostat", item=f"ergostat.run/{i}", data={"i": i})
            p.events.add("ergostat.reading", source="ergostat", data={"i": i})
            p.events.add("x.published", source="materialization:job", data={"i": i})
        assert m3.due(p, 1.25) == 0
        assert len(dd.newest(p, 300)) == 300                          # the window: 300 of the world's, as before
        _recorded(p, [{**e, "id": e["id"] + "b"} for e in evs[400:474]])
        assert m3.due(p, 1.25) == 0                                     # 74 of the world's: under a quarter of 300
        _recorded(p, [{**e, "id": e["id"] + "b"} for e in evs[474:475]])
        assert m3.due(p, 1.25) == 1                                     # 75: a quarter
        m3.find(p, 300, 1.25, budget=0)
        _, last = m3._read(p)
        assert last["world"] == 475 and m3.due(p, 1.25) == 0


def test_what_each_materialization_made_of_each_event_is_kept_across_passes_and_folds_the_same(tmp_path):
    """The structure finder asks each materialization about the events newer than it asked last pass (``read_events``, kept
    by the materialization as written and the newest event asked) and folds the objects afresh over the window: as the record
    grows and the window slides, each pass's materializations are the same as folded from nothing."""
    import pickle
    p = project(tmp_path, JOBS)
    evs = farm(days=1.0)
    kept: dict = {}
    asked = []
    kind = dd.every_materialization(p.model.spec)["job"]
    real = kind.reads
    kind.reads = lambda e: (asked.append(e["id"]), real(e))[1]
    for a, b in ((0, 300), (300, 420), (420, 700), (700, 701), (701, 1100)):
        _recorded(p, [{**e, "id": f"{e['id']}-{a}"} for e in evs[a:b]], shift_to_now=False)
        window = dd.newest(p, 400)                         # (a window that slides once the record passes 400)
        asked.clear()
        got = dd.materializations(p.model.spec, window, every=True, kept=kept)
        assert len(asked) == (b - a if a else len(window))    # the new events alone asked
        kept = pickle.loads(pickle.dumps(kept))             # (kept on disk between passes)
        assert got == dd.materializations(p.model.spec, window, every=True)
        assert set(kept["job"]["read"]) <= {e["id"] for e in window}
    wider = dd.newest(p, 900)                                 # (a window grown back: its older events asked now)
    asked.clear()
    assert dd.materializations(p.model.spec, wider, every=True, kept=kept) == dd.materializations(p.model.spec, wider, every=True)
    assert 0 < len(asked) - len(wider) <= len(wider) - 400


def test_an_event_stamped_at_the_very_instant_a_pass_begins_is_read_and_counted_alike_however_it_was_ordered(
        tmp_path, monkeypatch):
    """A replay may write an event stamped at the instant the structure finder starts before it starts or after: the
    pass reads the world's events stamped before it began, and dynamics-due counts what came since by the same rule,
    so both orders give the same window and the same count."""
    from ergostat.library.run import modelling3 as m3
    evs = farm(days=0.5)
    t_pass = evs[399]["time"] + 30.0
    tie = {"id": "tie", "time": t_pass, "source": "farm", "type": "job.submitted", "data": {"job": "jtie"}}
    got = []
    for first in (True, False):
        d = tmp_path / str(first)
        d.mkdir()
        p = project(d, JOBS)
        _recorded(p, evs[:400], shift_to_now=False)
        if first:
            _recorded(p, [tie], shift_to_now=False)
        monkeypatch.setattr(m3.time, "time", lambda: t_pass)
        with m3.own_state():
            m3.find(p, 50_000, 1.25, budget=0)
            if not first:
                _recorded(p, [tie], shift_to_now=False)
            _recorded(p, evs[400:470], shift_to_now=False)
            monkeypatch.setattr(m3.time, "time", lambda: evs[469]["time"] + 1.0)
            _, last = m3._read(p)
            got.append((last["read"], dd.world_since(p, last["seq"], last["until"], evs[469]["time"] + 1.0),
                        m3.due(p, 1.25)))
    assert got[0] == got[1] and got[0][:2] == (400, 71), got


def test_a_slow_worlds_dynamics_are_read_again_ten_minutes_on_once_it_has_grown_at_all(tmp_path, monkeypatch):
    """A world whose events come slowly (a work queue's: a few a minute) grows by a quarter only every few hours of its
    clock; dynamics-due also fires once any of the world's events came and the newest is ``FLOOR_S`` after the last
    pass began: by the world's own stamps, never ergostat's own events, nor the clock the sensor's daemon runs on."""
    from ergostat.library.run import modelling3 as m3
    p = project(tmp_path, JOBS)
    evs = farm(days=0.5)
    _recorded(p, evs[:400], shift_to_now=False)
    t = evs[399]["time"] + 1.0
    monkeypatch.setattr(m3.time, "time", lambda: t)
    with m3.own_state():
        m3.find(p, 50_000, 1.25, budget=0)
        monkeypatch.setattr(m3.time, "time", lambda: t + 86400.0)    # (a daemon on another clock: no matter)
        p.events.add("block.ran", source="ergostat", item="ergostat.run/1", data={}, at=t + m3.FLOOR_S + 5)
        assert m3.due(p, 1.25) == 0                        # ergostat's own alone: not due
        _recorded(p, [{**evs[400], "id": "late1", "time": t + m3.FLOOR_S - 1}], shift_to_now=False)
        assert m3.due(p, 1.25) == 0                        # the world's newest under ten minutes on: not yet
        _recorded(p, [{**evs[401], "id": "late2", "time": t + m3.FLOOR_S}], shift_to_now=False)
        assert m3.due(p, 1.25) == 1


def test_a_reading_a_controllers_records_carry_is_said_as_an_auxiliary_on_its_materialization(tmp_path):
    """What an autoscaler senses is the CPU its own records carry, read on the materialization that takes its records (a
    Deployment materialization's catch-all kind): the draft adds that field to the kind of event and to the fields, and an
    auxiliary that reads it by SQL (the mean over the objects carrying it), so a goal and a loop can be written on it
    (``dyndraft.reading_sensor``)."""
    from ergostat.numbers import improve as im
    from ergostat.numbers import trial as tr
    p = project(tmp_path, """\
        materializations:
          deployment:
            query: source == 'k8s' and type == 'watch'
            key: name
            fields:
              name: null
              replicas: null
            events:
              deployment:
                when: source == 'k8s' and type == 'watch' and data.object.kind == 'Deployment'
                name: data.object.metadata.name
                replicas: data.object.spec.replicas
              other:
                when: source == 'k8s' and type == 'watch' and data.object.kind not in ['Deployment']
                name: data.object.metadata.name
        """)
    spec = p.model.spec
    path = "object.status.currentMetrics[0].resource.current.averageUtilization"
    aux, edits, how = dd.reading_sensor(spec, "k8s/watch/deployment.other-rest", path)
    assert aux == "deployment-average-utilization-read", how
    after = tr.spec_after(p, im.edits(spec, edits))
    kind = next(k for k in after.items["deployment"].kinds if k.name == "other")
    assert kind.fields["average_utilization"].text == f"data.{path}"
    assert "average_utilization" in after.items["deployment"].declared
    assert "-stock" not in str(edits) and next(iter(after.auxiliaries[aux].sensors.values())).description
    sql = after.auxiliaries[aux].sensors
    assert "SELECT AVG(average_utilization) FROM deployment" in str(next(iter(sql.values())).__dict__)
    assert dd.reading_sensor(spec, "k8s/watch", path)[0] is None       # (its records in no materialization: unsaid)
