"""The end-to-end modelling bench (research/materialization-inference/bench/e2e): the scorer on a small finished run made
here (a home with a render farm's record, the model changes and structure items modelling3 records, and a model that
wrote the farm's stocks, flows and dispatcher loop), and each truth adapter (the farm's truth.json, a dyngen case's
dynamics.json laid on its own events, aws-sim's loops.yaml)."""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parent.parent / "research" / "materialization-inference" / "bench" / "e2e"
sys.path.insert(0, str(E2E))
sys.path.insert(0, str(E2E.parent))

import cases  # noqa: E402
import dynstream  # noqa: E402
import e2escore  # noqa: E402
import record  # noqa: E402
import truth  # noqa: E402

T0 = 1_800_000_000.0
MIN = 60.0

MODEL = """name: render-farm
uses:
  modelling: {use: modelling3, with: {accept: all}}
daemons:
  farm-feed: {run: python3 farm_stream.py}
blocks:
  farm-feed: {type: program, daemon: farm-feed}
  observed-dispatch-decision:
    inferred: ergostat.model-change/c0000003
    type: external
    agent: dispatch-decision-controller
    in: goal.job-started-held
    out: flow.job-submitted-to-started
    identify: {input: stock.job-started, output: flow.job-submitted-to-started}
materializations:
  job:
    # inferred: ergostat.model-change/c0000001 (drafted by modelling2's programs for events no materialization took)
    query: (source == 'farm-feed' and type == 'job.submitted') or (source == 'farm-feed' and type == 'job.started') or (source == 'farm-feed' and type == 'job.rendered')
    key: job
    fields:
      job: null
      state: {values: [submitted, started, rendered]}
    events:
      submitted: {when: "source == 'farm-feed' and type == 'job.submitted'", job: data.job, state: "set('submitted')"}
      started: {when: "source == 'farm-feed' and type == 'job.started'", job: data.job, state: "set('started')"}
      rendered: {when: "source == 'farm-feed' and type == 'job.rendered'", job: data.job, state: "set('rendered')"}
stocks:
  job-submitted: {inferred: ergostat.model-change/c0000002, unit: objects, sensor: {materialization: job, state: submitted}}
  job-started: {inferred: ergostat.model-change/c0000002, unit: objects, sensor: {materialization: job, state: started}}
  dispatch-decision-recorded:
    inferred: ergostat.model-change/c0000004
    cumulative: true
    sensor: {query: {source: promql, promql: 'sum(ergostat_events_total{source="farm-feed",type="dispatch.decision"})'}}
flows:
  job-new-to-submitted:
    inferred: ergostat.model-change/c0000002
    to: job-submitted
    sensor: {materialization: job, entering: submitted, from: outside, over: 1h}
  job-submitted-to-started:
    inferred: ergostat.model-change/c0000002
    from: job-submitted
    to: job-started
    driven-by: -stock.job-started
    sensor: {materialization: job, entering: started, from: submitted, over: 1h}
  job-started-to-rendered:
    inferred: ergostat.model-change/c0000002
    from: job-started
    sensor: {materialization: job, entering: rendered, from: started, over: 1h}
goals:
  job-started-held: {inferred: ergostat.model-change/c0000003, stock: job-started, hold: ">= 20", tolerance: 2}
agents:
  dispatch-decision-controller: {inferred: ergostat.model-change/c0000003, kind: program, external: true}
"""


def farm_events(minutes: int = 60, seed: int = 3) -> list[dict]:
    """A render farm's world, as farm_stream.py prints it (no fails nor cancels: a small one), at speed 1."""
    rng = random.Random(seed)
    out, backlog, rendering, n = [], [], {}, 0

    def say(t, typ, **data):
        out.append({"time": T0 + t, "type": typ, "source": "farm-feed", "item": None, "data": data})
    for s in range(minutes * 60):
        t = float(s)
        if rng.random() < 4 / 60 * (1 + 0.6 * math.cos(2 * math.pi * t / 2400)):
            n += 1
            backlog.append(f"job-{n:05d}")
            say(t, "job.submitted", job=backlog[-1])
        for j, end in list(rendering.items()):
            if end <= t:
                del rendering[j]
                say(t, "job.rendered", job=j)
        if s % 60 == 0:                                 # (the first event at T0)
            admit = max(0, min(len(backlog), 20 - len(rendering)))
            say(t, "dispatch.decision", limit=20, rendering=len(rendering), admitted=admit)
            for _ in range(admit):
                j = backlog.pop(0)
                rendering[j] = t + 1 + rng.expovariate(1 / 360)
                say(t + 0.5, "job.started", job=j)
    return out


def own(t_min, typ, item, **data) -> dict:
    return {"time": T0 + t_min * MIN, "type": typ, "source": "ergostat", "item": item, "data": data}


def change(cid, made, verdict_at, verdict="passed", accepted=True, why="") -> list[dict]:
    it = f"ergostat.model-change/{cid}"
    evs = [own(made, "ergostat.model-change.made", it, title=cid), own(made, "ergostat.model-change.checked", it),
           own(made + 0.1, "ergostat.model-change.testing", it),
           own(verdict_at, f"ergostat.model-change.{verdict}", it, verdict={"verdict": verdict, "why": why})]
    if accepted:
        evs.append(own(verdict_at + 0.01, "ergostat.model-change.accepted", it))
    return evs


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """A finished run: a home (its project's record) and its model folder."""
    d = tmp_path_factory.mktemp("e2e")
    world = farm_events()
    loop_says = ("farm-feed/dispatch.decision acts as a controller: its decisions follow job-started (sign -1, out "
                 "of sample R2 0.97, the same sign in both halves), lag 30s, every 60s; setpoint implied by its "
                 "decisions; a program by how regularly it decides")
    st_stocks, st_loop = "ergostat.structure/stocks-job-1", "ergostat.structure/loop-dispatch-1"
    mine = (change("c0000001", 4, 5) + change("c0000002", 6, 15) + change("c0000003", 16, 30) +
            change("c0000004", 7, 8) + change("c0000005", 9, 9.5, "failed", False, "of 30 events it targets: worse") +
            [own(3, "ergostat.model-change.refused", "ergostat.model-change/c0000006",
                 why="the same change is waiting already: ergostat.model-change/c0000001"),
             own(5.5, "ergostat.structure.found", st_stocks, what="stocks", materialization="job"),
             own(6, "ergostat.structure.proposed", st_stocks, change="ergostat.model-change/c0000002"),
             own(15.1, "ergostat.structure.written", st_stocks, change="ergostat.model-change/c0000002"),
             own(10, "ergostat.structure.waiting", st_loop, what="loop", says=loop_says, block="observed-dispatch-decision",
                 sensor="job-started", decides="farm-feed/dispatch.decision", why="it waits for stock.job-started"),
             own(16, "ergostat.structure.proposed", st_loop, change="ergostat.model-change/c0000003"),
             own(30.1, "ergostat.structure.written", st_loop, change="ergostat.model-change/c0000003")] +
            [own(m, "agent.ran", "judge", seconds=0.5) for m in range(0, 60, 2)])
    evs = sorted(world + mine, key=lambda e: e["time"])
    proj = d / "home" / "render-farm-0000"
    (proj / "events").mkdir(parents=True)
    with open(proj / "events" / "head.jsonl", "w") as f:
        for k, e in enumerate(evs, 1):
            f.write(json.dumps({"id": f"e{k:06d}", "seq": k, "causedby": None, **e}) + "\n")
    (d / "model").mkdir()
    (d / "model" / "ergostat.yaml").write_text(MODEL)
    return d


def score(d: Path, model_text: str | None = None) -> dict:
    if model_text is not None:
        (d / "model2").mkdir(exist_ok=True)
        (d / "model2" / "ergostat.yaml").write_text(model_text)
    m = d / ("model2" if model_text is not None else "model")
    return e2escore.score_run(d / "home", m, {"case": "farm", "speed": 1.0, "mode": "live", "cpu_s": 36.0,
                                              "wall_s": 3600.0}, label="fixture")


def test_the_record_is_read_as_files(finished):
    run = record.Run.open(finished / "home", finished / "model")
    assert run.pdir.name == "render-farm-0000"
    assert run.sources() == {"farm-feed"}
    assert all(e["source"] == "farm-feed" for e in run.world())
    assert run.materialization_changes() == {"job": "c0000001"}
    mc = run.folds(record.MC)
    assert mc["c0000003"]["state"] == "accepted" and mc["c0000005"]["state"] == "failed"
    assert not (finished / "home" / "render-farm-0000" / "repo.json").exists()     # (nothing written there)


def test_what_was_written_is_matched_to_the_truth_by_series(finished):
    r = score(finished)
    d = r["dyn"]
    assert (d["stocks_found"], d["stocks_true"], d["stocks_P"]) == (2, 2, 1.0)
    assert set(r["detail"]["stocks"].items()) == {("job-submitted", "backlog"), ("job-started", "rendering")}
    assert d["flows_found"] == 3 and d["flows_P"] == 1.0            # submit, admit, render (no fails or cancels here)
    assert d["conserv"] < 0.01                                      # (events on a bin's edge)
    assert r["written"] == {"materializations": 1, "stocks": 2, "flows": 3, "loops": 1, "records": 1, "other": 0}
    lp = r["loops"]["dispatcher"]
    assert (lp["sign"], lp["setpoint"], lp["setpoint_err"], lp["lag_ratio"], lp["rung"]) == (-1, 20.0, 0.0, 1.0,
                                                                                               "program")
    assert r["pass"] and not r["blockers"]


def test_timeline_friction_coverage_and_cost(finished):
    r = score(finished)
    tl = r["timeline"]
    assert (tl["materialization"], tl["stock_first"], tl["stocks_all"], tl["flow_first"]) == (5.0, 15.0, 15.0, 15.0)
    lo = tl["loops"]["dispatcher"]
    assert (lo["found"], lo["proposed"], lo["judged"], lo["verdict"], lo["written"]) == (10.0, 16.0, 30.0, "passed",
                                                                                        30.0)
    assert tl["loop_written"] == 30.0
    fr = r["friction"]
    assert (fr["made"], fr["accepted"], fr["refused"], fr["failed"]) == (6, 4, 1, 1)
    assert fr["reasons"]["refused"][0][0] == "the same change is waiting already"
    cv = r["coverage"]
    assert cv["unexplained_end"] == 0.0 and cv["curve"][0][1] > 0.8     # nothing read before the materialization was
    co = r["cost"]
    assert co["block_runs"] == 30 and 29 <= co["runs_per_sim_h"] <= 31 and co["cpu_s_per_sim_h"] == 36.0


def test_a_loop_not_written_says_where_it_is_stuck(finished):
    text = MODEL.split("goals:")[0].replace(
        "  observed-dispatch-decision:\n    inferred: ergostat.model-change/c0000003\n    type: external\n"
        "    agent: dispatch-decision-controller\n    in: goal.job-started-held\n    out: flow.job-submitted-to-started\n"
        "    identify: {input: stock.job-started, output: flow.job-submitted-to-started}\n", "")
    r = score(finished, text)
    assert not r["pass"] and r["dyn"]["loops_found"] == 0
    assert any(b.startswith("loop dispatcher not written (its loop written") for b in r["blockers"])
    assert "fail" in e2escore.table([r]) and "dispatcher" in e2escore.table([r])


def test_a_wrong_sign_and_setpoint_fail_the_targets(finished):
    r = score(finished, MODEL.replace("driven-by: -stock.job-started", "driven-by: +stock.job-started")
              .replace('hold: ">= 20"', 'hold: ">= 25"'))
    assert not r["pass"]
    assert any("sign 1" in b for b in r["blockers"]) and any("setpoint 25.0" in b for b in r["blockers"])


def test_the_table_has_a_row_and_a_markdown_form(finished):
    r = score(finished)
    t = e2escore.table([r], markdown=True).splitlines()
    assert t[0].startswith("| run | case |") and t[2].startswith("| fixture | farm |") and t[2].endswith("PASS |")


# ---- the truth adapters

def test_farm_truth():
    t = truth.farm(speed=10)
    assert set(t["stocks"]) == {"backlog", "rendering"} and len(t["flows"]) == 5
    assert t["flows"]["admit"] == {"from": "backlog", "to": "rendering", "kind": "valve", "families": ["*/job.started"]}
    lp = t["loops"]["dispatcher"]
    assert (lp["sensor"], lp["sign"], lp["setpoint"], lp["acts_on"]) == ("rendering", -1, 20, ["flow:admit"])
    assert t["time_scale"] == 0.1
    world = farm_events(30)
    g = truth.on_record(t, world, T0, T0 + 1800, 30)
    assert g["loops"]["dispatcher"]["lag_s"] == 3.0                 # 30 s of the farm's, at speed 10
    sub = sum(1 for e in world if e["type"] == "job.submitted")
    st = sum(1 for e in world if e["type"] == "job.started")
    rd = sum(1 for e in world if e["type"] == "job.rendered")
    assert g["stocks"]["backlog"]["levels"][-1] == sub - st and g["stocks"]["rendering"]["levels"][-1] == st - rd
    assert g["sinks"]["rendered"]["levels"][-1] == rd and sum(g["flows"]["admit"]["counts"]) == st
    assert all(v is None or 0.1 < v < 0.3 for v in g["decoys"]["electricity"]["levels"])


def test_dyn_truth_laid_on_its_own_events_is_its_dynamics():
    """A dyngen case streamed (its events at their own times, the types a collector may not print renamed) and the
    truth laid on that record is the case's dynamics.json: the same levels and counts on the same grid."""
    import dyngen
    recs, _key, d = dyngen.make("workqueue", 7, 1500)
    t = truth.from_dynamics("workqueue", d, recs)
    assert set(t["stocks"]) == set(d["stocks"]) and set(t["loops"]) == {"staffing"}
    assert t["flows"]["call"]["families"] == ["staff/staff.agent.called"]   # (agent.* is ergostat's own)
    world = [{"time": dyngen.T0 + x, "source": s, "type": truth.live_type(s, ty), "data": data}
             for x, s, ty, data, _of in recs]
    g = truth.on_record(t, world, dyngen.T0, dyngen.T0 + d["bins"] * d["step"], d["bins"])
    for s, x in d["stocks"].items():
        assert g["stocks"][s]["levels"] == x["levels"], s
    for f, x in d["flows"].items():
        assert g["flows"][f]["counts"] == x["counts"], f
    import dynscore
    assert dynscore.score(g, dynscore.oracle(g))["summary"]["stocks_R"] == 1.0


def test_aws_truth_is_its_nine_controllers():
    t = truth.aws_loops()
    assert len(t["loops"]) == 9 and not t["series"] and not t["stocks"]
    rs, hpa = t["loops"]["replicaset"], t["loops"]["hpa"]
    assert "k8s.watch" in rs["shows"] and rs["lag_range"] == [0.0, 60.0] and rs["every_s"] == 60.0 and rs["sign"] == -1
    assert hpa["sign"] == 1 and "aws.eventbridge" in t["loops"]["cluster-autoscaler"]["shows"]
    assert t["loops"]["kubelet-restart"]["every_s"] is None


def test_aws_loops_match_by_behaviour():
    t = truth.aws_loops()
    got = {"loops": {"observed-scaler": {"decides": "k8s-feed/k8s.watch", "every_s": 60.0, "lag_s": 30.0},
                     "observed-nothing": {"decides": "x-feed/x.thing", "every_s": 60.0, "lag_s": 30.0}}}
    m = e2escore.match_loops_by_behaviour(t, got, 1.0)
    assert set(m) == {"observed-scaler"} and m["observed-scaler"] in {"replicaset", "rolling-update", "hpa"}
    # (the kind of record it decides by, its materialization's kind, says which of the loops k8s.watch shows it is, at any
    #  lag: round 10B's ReplicaSet loop at a 30 s lag was scored hpa)
    for lag in (3.0, 30.0, 90.0):
        got = {"loops": {"rs": {"decides": "k8s-feed/k8s.watch/event-2.replica-set", "every_s": 55.0, "lag_s": lag}}}
        assert e2escore.match_loops_by_behaviour(t, got, 1.0) == {"rs": "replicaset"}
    assert e2escore._behaves(t, "replicaset", "k8s-feed/k8s.watch/event-2.replica-set")
    assert not e2escore._behaves(t, "hpa", "k8s-feed/k8s.watch/event-2.replica-set")
    assert e2escore._behaves(t, "hpa", "k8s-feed/k8s.watch")


def test_the_cases_and_the_dyn_stream(tmp_path, capsys):
    assert {"farm", "aws", "dyn-workqueue", "dyn-lagged"} <= set(cases.CASES)
    assert cases.CASES["farm"].targets["loops"] == ["dispatcher"]
    cases.CASES["farm"].setup(tmp_path / "farm", 10.0, 2, 0.0)
    assert "run: python3 farm_stream.py --seed 2 --speed 10" in (tmp_path / "farm" / "ergostat.yaml").read_text()
    cases.CASES["dyn-workqueue"].setup(tmp_path / "wq", 60.0, 1, 123.0)
    y = (tmp_path / "wq" / "ergostat.yaml").read_text()
    assert "use: modelling3" in y and "--source staff" in y and "--start 123.000" in y
    dynstream.main(["workqueue", "--recording", "--events", "800", "--start", "0"])
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert lines and all(not x["event"].startswith("agent.") for x in lines)
    assert any(x["event"] == "staff.agent.rostered" and x["source"] == "staff" for x in lines)


def test_a_runs_victoria_keeps_a_replays_past_readings(tmp_path, monkeypatch):
    """A replay's readings are stamped on its recording's clock, months back for the farm's and dyngen's: the run's
    own VictoriaMetrics keeps them (a 7-day retention dropped every one, and a loop's judge read no decision)."""
    import e2e
    got = {}

    class P:
        pid = 0

        def kill(self):
            pass

    def popen(argv, **_kw):
        got["argv"] = argv
        return P()

    monkeypatch.setattr(e2e.subprocess, "Popen", popen)
    monkeypatch.setattr(e2e.urllib.request, "urlopen", lambda *a, **k: type("R", (), {"read": lambda s: b""})())
    e2e.start_vm(tmp_path / "vm")
    ret = next(a.split("=", 1)[1] for a in got["argv"] if a.startswith("-retentionPeriod="))
    assert ret.endswith("y") and int(ret[:-1]) >= 10


def test_aws_recording_from_its_streams_batch_mode(tmp_path):
    """aws-sim's world for a replay made at once from its streams' batch mode (awsrec.py): each event at its own time
    plus a delivery lag, from the collector the example names, in the order it arrives; the case's --replay makes it."""
    import awsrec
    assert awsrec.when({"time": "2026-11-20T08:00:00Z"}) == 1795161600.0
    assert awsrec.when({"timestamp": 1795161600000}) == 1795161600.0 and awsrec.when({}) is None
    recs = awsrec.make(20)
    assert recs and [r["at"] for r in recs] == sorted(r["at"] for r in recs)
    assert {"k8s-feed", "world-feed", "lb-feed"} <= {r["source"] for r in recs}
    assert all(r["at"] >= awsrec.when(r["data"]) for r in recs)
    out = cases.CASES["aws"].recording(tmp_path / "r.jsonl", 20, 1, 0.0)
    assert len(out.read_text().splitlines()) == len(recs)


def test_aws_pods_split_by_app_are_drafted_as_one_lifecycle(tmp_path):
    """aws-sim's pod watch (the loops-act recording's first minutes): the search splits the pods' watch events by what
    tells their shapes apart, their service account (each app's) and the watch's own verb (ADDED, MODIFIED); an app is
    an attribute of a pod and a verb no state, so the pods are drafted as one lifecycle, made by the watch's ADDED into
    the state their kind says (pending, running: never an app's name nor a verb) and ended by its DELETED, and the live
    pods are counted as they come and go."""
    import textwrap

    import awsrec
    import yaml

    from ergostat import model as mdl
    from ergostat.numbers.projinfer import draft as dr
    from ergostat.numbers.projinfer import flat
    from ergostat.numbers.projinfer import infer as inf
    from ergostat.spec import workbench as wb
    recs = awsrec.make(4)
    evs = [{"id": f"e{i}", "time": r["at"], "type": r["event"], "source": r["source"], "data": r["data"]}
           for i, r in enumerate(recs) if r["source"] == "k8s-feed"]
    rows = [flat.flatten(e) for e in evs]
    res = inf.infer([e["time"] for e in evs], rows)
    pj = max(res["materializations"], key=lambda p: sum("[kind=Pod]" in c and v["key"][0] == "data.object.metadata.name"
                                                    for c, v in p["classes"].items()))
    pods = [c for c in pj["classes"] if "[kind=Pod]" in c]
    assert any("serviceAccountName=" in c for c in pods), pods       # (split by app: the case this is about)
    d = dr.candidate(pj, rows, dr.presence(rows, inf.cls_of_row), list(res["classes"]))
    assert d["watch"] and d["ended"]
    body = yaml.safe_load(d["yaml"])
    apps = {"api", "web", "checkout", "search"}
    states = body["fields"]["state"]["values"]
    assert not apps & set(states) and not {"added", "modified", "ADDED", "MODIFIED"} & set(states), states
    assert states[-1] == "deleted", states
    for k, ev in body["events"].items():
        assert "serviceAccountName" not in ev["when"], (k, ev)
        assert ev.get("state") != "data.type", (k, ev)
    (tmp_path / "ergostat.yaml").write_text("name: t\nmaterializations:\n  pod:\n" + textwrap.indent(d["yaml"], "    "))
    kind = mdl.load(tmp_path).spec.items["pod"]
    watch = [e for e in evs if e["type"] == "k8s.watch" and e["data"]["object"].get("kind") == "Pod"]
    items, *_ = wb.fold_all(kind, evs)
    live = {e["data"]["object"]["metadata"]["name"] for e in watch} - \
        {e["data"]["object"]["metadata"]["name"] for e in watch if e["data"]["type"] == "DELETED"}
    names = {e["data"]["object"]["metadata"]["name"] for e in watch}
    got = {str(k) for k, it in items.items() if it.state not in (None, "deleted") and str(k) in names}
    assert got == live


# ---- the per-part grades (parts.py) and the fast replay (fast.py)

def test_the_row_has_a_grade_a_part(finished):
    import parts
    r = score(finished)
    ps = r["parts"]
    assert set(ps) == set(parts.PARTS)
    assert (ps["proj.found"], ps["proj.key"], ps["proj.clean"]) == (1.0, 1.0, 1.0)
    assert ps["proj.types"] is None                     # (the fixture's jobs carry no field but their key)
    assert (ps["stocks.P"], ps["stocks.R"], ps["flows.P"]) == (1.0, 1.0, 1.0)
    assert (ps["loops.found"], ps["loops.sensor"], ps["loops.valves"], ps["loops.sign"], ps["loops.lag"],
            ps["loops.setpoint"]) == (1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
    t = e2escore.table([r]).splitlines()
    assert t[0].split()[:5] == ["run", "case", "seed", "min", "pj"] and "PASS" in t[1]
    assert e2escore.table([r], legacy=True).splitlines()[0].split()[:4] == ["run", "case", "min", "proj"]


def test_a_wrong_sign_and_setpoint_are_graded(finished):
    r = score(finished, MODEL.replace("driven-by: -stock.job-started", "driven-by: +stock.job-started")
              .replace('hold: ">= 20"', 'hold: ">= 25"'))
    assert r["parts"]["loops.sign"] == 0.0 and r["parts"]["loops.setpoint"] == 0.75


def test_foreign_events_absorbed_and_types_are_graded():
    import parts
    t = {"objects": {"kinds": {"job": {"job.submitted": {"key": "data.job", "state": "submitted"},
                                       "job.done": {"key": "data.job", "state": "done"}},
                               "agent": {"agent.on": {"key": "data.agent", "state": "on"}}}},
         "materializations": {"job": {"states": ["submitted", "done"], "finished": ["done"]}}, "stocks": {}, "flows": {},
         "loops": {}, "sinks": {}}
    evs = []
    for i in range(20):
        evs += [{"source": "s", "type": "job.submitted", "time": i, "data": {"job": f"j{i}", "frames": i}},
                {"source": "s", "type": "job.done", "time": i + .5, "data": {"job": f"j{i}", "agent": f"a{i % 2}"}},
                {"source": "s", "type": "agent.on", "time": i + .1, "data": {"agent": f"a{i % 2}"}}]
    doc = {"materializations": {
        "job": {"key": "job", "finished": ["done"], "fields": {"frames": {"type": "number"}},
                "relations": {"agent": "agent"},
                "events": {"s": {"when": "source == 's' and type == 'job.submitted'", "job": "data.job",
                                 "frames": "data.frames", "state": "set('submitted')"},
                           "d": {"when": "source == 's' and type == 'job.done'", "job": "data.job",
                                 "agent": "data.agent", "state": "set('done')"}}},
        "agent": {"key": "agent", "events": {
            "on": {"when": "source == 's' and type == 'agent.on'", "agent": "data.agent", "state": "set('on')"},
            "d": {"when": "source == 's' and type == 'job.done'", "agent": "data.agent", "state": "set('busy')"}}}}}
    g = parts.grade(doc, evs, t)
    p = g["detail"]["materializations"]["per"]
    assert p["job"]["clean"] == 1.0 and p["job"]["ends"] == 1.0 and p["job"]["types"] == 1.0
    assert p["job"]["relations"] == 1.0
    assert p["agent"]["clean"] == 0.5 and p["agent"]["foreign"] == ["s/job.done"]


def test_fast_replay_of_the_farm(tmp_path):
    import fast
    fast.record(tmp_path, only=["farm"])
    r = fast.run("farm", out=tmp_path / "m", streams=tmp_path)
    assert r["parts"]["proj.found"] == 1.0 and r["parts"]["stocks.R"] == 1.0 and r["parts"]["loops.found"] == 1.0
    o = fast.run("farm", materializations="oracle", dynamics="oracle", out=tmp_path / "o", streams=tmp_path)
    assert o["parts"]["proj.states"] == 1.0 and o["parts"]["proj.ends"] == 1.0 and o["parts"]["proj.types"] == 1.0
    assert o["parts"]["stocks.R"] == 1.0 and o["parts"]["flows.R"] == 1.0


# ---- the instrument: lag paths, precision, claims, decoys, seeds, held-out cases

def test_a_lag_is_graded_against_each_path():
    """aws's ReplicaSet acts at once on a setpoint change and at its next pass on a lost pod: a lag in either path's
    range is right, and e2escore's blocker reads the same ranges (never one midpoint)."""
    import parts
    import truth as tr
    rs = tr.aws_loops()["loops"]["replicaset"]
    assert rs["lag_paths"] == {"setpoint": [0.0, 15.0], "disturbance": [0.0, 60.0]}
    assert parts.lag_grade(1.0, rs) == 1.0 and parts.lag_grade(36.0, rs) == 1.0
    assert parts.lag_grade(120.0, rs) == 0.0 and 0 < parts.lag_grade(90.0, rs) < 1
    assert parts.lag_in_range(1.0, rs) and parts.lag_in_range(110.0, rs) and not parts.lag_in_range(130.0, rs)
    assert parts.lag_grade(1350.0, {"lag_s": 1350.0}) == 1.0 and parts.lag_grade(2700.0, {"lag_s": 1350.0}) == 0.0


def test_the_held_out_decoy_kinds_are_open_loop_and_the_mirror_follows_a_controller():
    """The three decoy kinds no judge test was designed on (``decoys.HELD``): each an open-loop controller on its own
    family, deterministic by its seed; the mirror's decisions follow the case's first controller's numbers."""
    import decoys as dc
    t0 = 1.7e9
    lines = [{"at": t0 + 30 * i, "event": "job.submitted", "source": "farm-feed", "data": {"job": f"j{i}"}}
             for i in range(2000)]
    lines += [{"at": t0 + 60 * i + 5, "event": "dispatch.decision", "source": "d",
               "data": {"want": (i // 20) % 4, "cap": 9}} for i in range(1000)]
    lines.sort(key=lambda r: r["at"])
    truth = {"loops": {"x": {"decides": "*/dispatch.decision"}}}
    assert dc.controller_records(lines, truth)[:2] == [(t0 + 5, 0.0), (t0 + 65, 0.0)]   # (want, not the constant cap)
    for kind in dc.HELD:
        a = dc.inject(lines, kind, 1, [r["at"] for r in lines if r["event"] == "job.submitted"], 60.0, 86400.0,
                      dc.controller_records(lines, truth))
        assert a == dc.inject(lines, kind, 1, [r["at"] for r in lines if r["event"] == "job.submitted"], 60.0,
                              86400.0, dc.controller_records(lines, truth))
        ds = [r for r in a if r["event"] == "plan.decision" and r["source"] == "ops"]
        assert len(ds) > 100 and len({r["data"]["opened"] for r in ds}) > 1, kind
    a = dc.inject(lines, "mirror", 1, [], 60.0, 86400.0, dc.controller_records(lines, truth))
    lv = {round(r["at"] - t0): r["data"]["level"] for r in a if r["event"] == "plan.decision"}
    assert lv[120 + 60 * 90] == 0 and lv[120 + 60 * 30] > 0    # (its records 88-90 want 0; 28-30 want 1)
    assert dc.add_to_truth(truth, "mirror")["decoys"]["injected-mirror"]["family"] == dc.FAMILY


def test_precision_decoys_and_claims_are_counted():
    import parts
    t = {"loops": {"staffing": {"decides": "queue/staffing.decision", "sign": 1}},
         "decoys": {"injected-sched": {"family": "ops/plan.decision"}}}
    lp = parts.grade_loops({"a": {"decides": "ops/plan.decision"}}, {**t, "series": False}, None)
    assert lp["P"] == 0.0 and lp["decoy"] == ["a"]
    c = parts.claim_counts([{"decides": "queue/staffing.decision"}, {"decides": "ops/plan.decision"},
                            {"decides": "queue/item.started"}], t)
    assert (c["true"], c["decoy"], c["other"], c["R"], c["P"]) == (1, 1, 1, 1.0, 0.333)
    s = parts.summarise([("x", {"loops.found": 1.0}), ("x", {"loops.found": 0.5}), ("y", {"loops.found": 1.0})],
                        keys=("loops.found",))
    assert s == [("x mean(2)", {"loops.found": 0.75}), ("x spread", {"loops.found": 0.5})]


def test_a_loop_is_matched_on_evidence_not_a_shared_feed_or_a_decoy():
    """A loop deciding a decoy family is never a true loop, whatever it senses; on aws a loop deciding by a feed seven
    controllers share (k8s.watch), with its period and lag agreeing with none, is no controller's (it was hpa's, by
    its sign alone: lp 0.11, lpP 1.0); claim level reads the same."""
    import parts
    import truth as tr
    t = {"series": True, "loops": {"L": {"sensor": "S", "acts_on": ["flow:F"], "sign": -1, "decides": "ctl/decision"}},
         "decoys": {"d": {"family": "sched/plan.decision"}}}
    dyn = {"smatch": {"s": "S"}, "fmatch": {"f": "F"}}
    lp = parts.grade_loops({"b": {"sensor": "s", "acts_on": ["flow:f"], "sign": -1, "decides": "sched/plan.decision"}},
                           t, dyn)
    assert (lp["found"], lp["P"], lp["decoy"]) == (0.0, 0.0, ["b"])
    aws = tr.aws_loops()
    junk = {"decides": "k8s-feed/k8s.watch/event-9.node", "every_s": 7200.0, "lag_s": 9000.0, "sign": 1}
    lp = parts.grade_loops({"x": junk}, aws, None)
    assert lp["found"] == 0.0 and lp["P"] == 0.0
    assert parts.claim_counts([junk], aws)["true"] == 0
    # (a shared feed with its period and lag agreeing still counts; the record kind names the ReplicaSet at any lag)
    ok = parts.grade_loops({"y": {"decides": "k8s-feed/k8s.watch", "every_s": 60.0, "lag_s": 30.0}}, aws, None)
    assert ok["found"] > 0 and ok["P"] == 1.0
    rs = parts.grade_loops({"rs": {"decides": "k8s-feed/k8s.watch/event-2.replica-set", "lag_s": 300.0}}, aws, None)
    assert set(rs["per"]) == {"replicaset"}


def test_case_specs_record_seeds_decoys_and_heldout(tmp_path):
    import fast
    assert fast.parse("dyn-workqueue@2+sched") == ("dyn-workqueue", 2, "sched") and fast.parse("farm") == ("farm", 1, None)
    assert fast.expand(["farm", "aws"], [1, 2], [None, "ff"], False) == ["farm", "farm+ff", "farm@2", "farm@2+ff",
                                                                         "aws", "aws@2"]
    fast.ensure("farm+sched", tmp_path)
    ev, t = fast.case_inputs("farm+sched", tmp_path)
    plain, _ = fast.case_inputs("farm", tmp_path)
    assert {e["type"] for e in ev} - {e["type"] for e in plain} == {"plan.decision", "batch.opened", "batch.closed"}
    assert t["decoys"]["injected-sched"]["family"] == "ops/plan.decision"
    ev, t = fast.case_inputs("held-gen1", tmp_path)
    assert len(ev) > 1000 and t["loops"] and t["materializations"] and not t["series"]
    assert all(x["decides"] and x["shows"] for x in t["loops"].values())
    import parts
    objs = parts.true_objects(t, ev)
    assert sum(1 for o in objs if o) > 0.3 * len(ev)


def test_a_work_sim_world_is_a_case_graded_part_by_part(tmp_path):
    """The work simulator's package world (examples/work-sim, the rules arm, about a second) recorded as a case
    (worksimcase.py): its events keyed by their own item, its truth.json in the common form, and the true materializations
    and stocks (fast.py's oracle stages) graded whole: the adapter and the grader agree on what the world is."""
    import fast
    import parts
    import worksimcase as worksim
    got = fast.ensure("work-package", tmp_path)
    assert got and got["events"] > 400
    events, t = fast.case_inputs("work-package", tmp_path)
    assert any(e["item"] and e["item"].startswith("comment/") for e in events)
    assert {"comment", "section"} <= set(t["materializations"]) and t["stocks"]["untriaged"]["of"] == \
        {"type": "comment", "state": "received"}
    assert t["loops"]["responder"]["decides"] == "workspace/comment.answered"
    objs = parts.true_objects(t, events)
    kinds = parts.true_kinds(t, events, objs)
    assert kinds["comment"]["families"][("workspace", "comment.received")]["key"] == parts.ITEM
    doc = {"materializations": fast.oracle_materializations(events, t), **fast.oracle_dynamics(events, t)}
    g = parts.grade(doc, [e for e in events if e["source"] != "score"], t)["parts"]
    assert g["proj.key"] >= 0.66 and g["proj.clean"] >= 0.66 and g["stocks.R"] == 1.0, g
    assert worksim.is_worksim("work-pr@3") and not worksim.is_worksim("farm")


def test_a_system_without_decision_records_is_graded_by_evidence(tmp_path):
    """heldout/nodec.py's systems leave no decision record: their truth names where the decisions show (a field, or the
    objects made), the sensor's family and field and the valves' families, and parts.py grades a drafted loop on them
    (``match: evidence``); a loop deciding a decoy field of the same family is a decoy, never a true one."""
    import fast
    import parts
    ev, t = fast.case_inputs("held-nodec1", tmp_path)
    assert len(ev) > 1000 and t["match"] == "evidence" and t["decoy_fields"]
    (name, y), = t["loops"].items()
    w = y["evidence"]
    fam, dpath, spath = w["decides"]["family"], w["decides"]["path"], w["sensor"][0]["path"]
    good = {"b": {"sign": y["sign"], "lag_s": 30.0}}
    says = {"b": {"evidence": {"decides": {"family": fam, "path": dpath}, "sensor": {"family": fam, "path": spath},
                               "valves": [fam], "setpoint": y["setpoint"]}}}
    lp = parts.grade_loops(good, t, None, doc={}, says=says)
    assert lp["found"] == 1.0 and lp["decides"] == lp["sensor"] == lp["sign"] == lp["setpoint"] == 1.0, lp
    bad = {"evidence": {"decides": {"family": fam, "path": t["decoy_fields"][0]["path"]},
                        "sensor": {"family": fam, "path": spath}, "valves": [fam]}}
    lp = parts.grade_loops(good, t, None, doc={}, says={"b": bad})
    assert lp["found"] == 0.0 and lp["decoy"] == ["b"], lp
    for k in (2, 3):
        _ev, t = fast.case_inputs(f"held-nodec{k}", tmp_path)
        assert all(x["evidence"]["valves"] and x["per_object"] for x in t["loops"].values())
