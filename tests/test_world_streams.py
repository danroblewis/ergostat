"""The world's streams (examples/aws-sim: world.py, k8s_stream.py, lb_stream.py, deploy_stream.py, paging_stream.py,
and the AWS feeds ec2_stream.py, ebs_stream.py, ecs_stream.py, rds_stream.py): one simulated company, each stream
its own view of it. Deterministic under a seed whatever the ticks, checked by check_streams.py; a bad deploy shows its
cause and effect across them (5xx at the load balancer, an alert, a page, an incident, the rollback) and on to the
helpdesk's tickets linked to that incident; a slow database shows in RDS's latency, then the api's and checkout's
p95 and 5xx, a page and tickets; a failed node is an EC2 instance failing its status check before its pods are
rescheduled; and the pools' waiting queries, the one quantity kept hidden, are printed by no stream. Standard
library, no AI, no sleep."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

SIM = Path(__file__).resolve().parents[1] / "examples" / "aws-sim"
STREAMS = ["world.py", "k8s_stream.py", "lb_stream.py", "deploy_stream.py", "paging_stream.py", "ec2_stream.py",
           "ebs_stream.py", "ecs_stream.py", "rds_stream.py"]


def run(*args, cwd):
    got = subprocess.run([sys.executable, str(SIM / args[0]), *args[1:]], cwd=cwd, capture_output=True, text=True,
                         timeout=120)
    assert got.returncode == 0, got.stderr
    return got


def lines(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines()]


def sim(name):
    if str(SIM) not in sys.path:
        sys.path.insert(0, str(SIM))
    return importlib.import_module(name)


def test_each_stream_is_the_same_under_a_seed_and_passes_the_checks(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    sc = ["--scenario", "random", "--scenario", "memory-leak@1h", "--scenario", "node-failure@6h"]
    for d in (a, b):
        for s in STREAMS:
            run(s, "batch", "--days", "0.5", "--seed", "3", "--events", f"ev-{s[:-3]}.jsonl", *sc, cwd=d)
    for s in STREAMS:
        assert (a / f"ev-{s[:-3]}.jsonl").read_bytes() == (b / f"ev-{s[:-3]}.jsonl").read_bytes(), s
    assert (a / "world.jsonl").read_bytes() == (b / "world.jsonl").read_bytes()
    got = run("check_streams.py", *[f"ev-{s[:-3]}.jsonl" for s in STREAMS], cwd=a)
    assert "0 faults" in got.stdout, got.stdout
    for feed in ("k8s pod:", "k8s node:", "lb target:", "ci run:", "rollout:", "alert:", "page:", "ec2:", "ebs:",
                 "ecs:", "cloudwatch alarm:", "metrics:"):
        assert feed in got.stdout, (feed, got.stdout)
    events = {}
    for s in STREAMS:
        for x in lines(a / f"ev-{s[:-3]}.jsonl"):
            events.setdefault(x["event"], []).append(x["data"])
    reasons = {e["object"].get("reason") for e in events["k8s.watch"]}
    assert {"Scheduled", "Started", "Killing", "SuccessfulRescale", "ScalingReplicaSet", "OOMKilled",
            "NodeNotReady", "TaintManagerEviction"} <= reasons
    assert {e["state"] for e in events["lb.target"]} >= {"initial", "healthy", "unhealthy", "draining", "unused"}
    assert len(events["lb.access"]) > 20 * len(events["lb.metrics"]) / 4 / 60        # a sample, every minute
    world = lines(a / "world.jsonl")
    assert {x["service"] for x in world} == {"web", "api", "checkout", "search"}
    assert set(world[0]) == {"t", "time", "sim", "service", "rps", "p95_ms", "error_rate", "incident", "deploy"}
    # one world: the AWS feeds are its machines, and their metrics its numbers
    nodes = {e["object"]["spec"]["providerID"].rsplit("/", 1)[1] for e in events["k8s.watch"]
             if e["object"]["kind"] == "Node"}
    metrics = {(m["namespace"], m["metric_name"]) for m in events["aws.metricstream"]}
    assert {("AWS/RDS", "ReadLatency"), ("AWS/RDS", "DatabaseConnections"), ("AWS/EC2", "CPUUtilization"),
            ("AWS/EBS", "VolumeQueueLength")} <= metrics
    assert {m["dimensions"]["InstanceId"] for m in events["aws.metricstream"] if m["namespace"] == "AWS/EC2"} <= nodes
    assert {m["dimensions"]["DBInstanceIdentifier"] for m in events["aws.metricstream"]
            if m["namespace"] == "AWS/RDS"} == {"orders-db"}
    jobs = {e["detail"]["group"] for e in events["aws.eventbridge"] if e["detail-type"] == "ECS Task State Change"}
    assert "family:orders-export" in jobs                       # (the nightly reports run at 02:00, not in this half day)
    leaked = [e["object"]["metadata"]["name"] for e in events["k8s.metrics"]
              if e["object"]["metadata"]["name"].startswith("search-")]
    assert leaked, "each pod's memory is printed (the leak creeps through it)"


def test_the_pools_waiting_queries_are_kept_hidden_and_drive_what_is_printed(tmp_path):
    """The hidden quantity: each connection pool's queries waiting for a connection, a stock the world keeps
    (world.db.wait) and no stream prints; its neighbours (the pools' connections in use, RDS's latency, the 5xx) are
    printed."""
    w_mod = sim("world")
    start = 1_795_161_600.0
    w = w_mod.World(4, ["dependency-outage@2h", "none"], start - 3600, 1.0, origin=start, default_at=7200)
    st = {"_world": w, "held": [], "started": False}
    view = w_mod.Load(SimpleNamespace(world=str(tmp_path / "w.jsonl"), mode="batch"))
    waiting = []
    while w.m < (3600 + 4 * 3600) // 60:
        w_mod.advance(st, view, w.real((w.m + 1) * 60), start)
        waiting.append(sum(w.db["wait"].values()))
    out = w_mod.deliver(st, float("inf"), "batch")
    assert max(waiting) > 20 and waiting[-1] == 0            # it filled in the outage, and emptied after
    names = {s["name"] for x in out if x["event"] == "app.metrics" for s in x["data"]["samples"]}
    assert names == {"http_server_active_requests", "http_server_queued_requests", "db_client_connections_usage",
                     "db_client_connections_max"}             # never the pools' pending requests
    used = [s["value"] for x in out if x["event"] == "app.metrics" for s in x["data"]["samples"]
            if s["name"] == "db_client_connections_usage" and s["labels"]["state"] == "used"]
    assert max(used) >= 40                                   # its neighbour: the api's pools, full


def test_a_dependency_outage_runs_from_the_database_to_the_tickets_in_that_order(tmp_path):
    sc = ["--scenario", "dependency-outage@2h", "--scenario", "none", "--seed", "4"]
    run("world.py", "batch", "--days", "0.5", "--events", "load.jsonl", "--world", "world.jsonl", *sc, cwd=tmp_path)
    for s in ("rds_stream.py", "lb_stream.py", "paging_stream.py"):
        run(s, "batch", "--days", "0.5", "--events", f"ev-{s[:-3]}.jsonl", *sc, cwd=tmp_path)
    run("helpdesk_stream.py", "batch", "--days", "0.5", "--speed", "1", "--seed", "4", "--world", "world.jsonl",
        "--events", "hd.jsonl", "--expected", "hd.json", cwd=tmp_path)
    sec = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()  # noqa
    rds = sorted((x["data"]["timestamp"] / 1000, x["data"]["value"]["max"]) for x in lines(tmp_path / "ev-rds_stream.jsonl")
                 if x["data"].get("metric_name") == "ReadLatency")
    base = sorted(v for _, v in rds[:60])[30]
    slow = next(t for t, v in rds if v > 3 * base)                           # the database, slow first
    slo = {"api": 0.4, "checkout": 1.0}
    lb = [(sec(m["time"]), s, m) for m in (x["data"] for x in lines(tmp_path / "ev-lb_stream.jsonl")
                                           if x["event"] == "lb.metrics")
          for s in slo if f"-{s}-" in m["targetGroup"]]
    p95 = min(t for t, s, m in lb if (m["TargetResponseTime"]["p95"] or 0) > slo[s])
    e5 = min(t for t, s, m in lb if m["HTTPCode_Target_5XX_Count"] > 0.02 * m["RequestCount"])
    page = min(sec(x["data"]["event"]["occurred_at"]) for x in lines(tmp_path / "ev-paging_stream.jsonl")
               if x["event"] == "paging.webhook" and x["data"]["event"]["event_type"] == "incident.triggered")
    truth = json.loads((tmp_path / "hd.json").read_text())
    about = {k for k, v in truth.items() if v["cause"] != "ordinary" and v["service"] in slo}
    tickets = min(sec(x["data"]["time"]) for x in lines(tmp_path / "hd.jsonl")
                  if x["data"].get("type") == "ticket.created" and str(x["data"]["ticket"]["id"]) in about)
    assert slow < p95 < e5 < page < tickets, (slow, p95, e5, page, tickets)
    conns = [x["data"]["value"]["max"] for x in lines(tmp_path / "ev-rds_stream.jsonl")
             if x["data"].get("metric_name") == "DatabaseConnections"]
    assert max(conns) > min(conns)                          # the reverse: more pods, more connections


def test_a_node_failure_is_an_ec2_status_check_failing_before_its_pods_are_rescheduled(tmp_path):
    sc = ["--scenario", "node-failure@2h", "--scenario", "none", "--seed", "5"]
    for s in ("k8s_stream.py", "ec2_stream.py", "ebs_stream.py"):
        run(s, "batch", "--days", "0.25", "--events", f"ev-{s[:-3]}.jsonl", *sc, cwd=tmp_path)
    sec = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()  # noqa
    ec2 = [x["data"] for x in lines(tmp_path / "ev-ec2_stream.jsonl")]
    failed = [(m["timestamp"] / 1000, m["dimensions"]["InstanceId"]) for m in ec2
              if m.get("metric_name") == "StatusCheckFailed_System" and m["value"]["max"] == 1]
    t_fail, inst = min(failed)
    alarm = min(sec(e["time"]) for e in ec2 if e.get("detail-type") == "CloudWatch Alarm State Change"
                and e["detail"]["state"]["value"] == "ALARM" and inst in e["detail"]["alarmName"])
    k8s = [x["data"] for x in lines(tmp_path / "ev-k8s_stream.jsonl") if x["event"] == "k8s.watch"]
    node = next(e["object"]["metadata"]["name"] for e in k8s if e["object"]["kind"] == "Node"
                and e["object"]["spec"]["providerID"].endswith(inst))
    evicted = min(sec(e["time"]) for e in k8s if e["object"].get("reason") == "TaintManagerEviction")
    rescheduled = min(sec(e["time"]) for e in k8s if e["object"].get("reason") == "Scheduled"
                      and sec(e["time"]) > evicted)
    gone = min(sec(e["time"]) for e in ec2 if e.get("detail-type", "").startswith("EC2 Instance State")
               and e["detail"]["instance-id"] == inst and e["detail"]["state"] == "terminated")
    assert t_fail < alarm < evicted < rescheduled < gone, (t_fail, alarm, evicted, rescheduled, gone)
    detached = [sec(e["time"]) for e in (x["data"] for x in lines(tmp_path / "ev-ebs_stream.jsonl"))
                if e.get("detail-type") == "EBS Volume Notification" and e["detail"]["event"] == "detachVolume"
                and e["resources"][1].endswith(f"instance/{inst}")]
    assert node and detached and detached[0] > evicted       # its volume goes with it


def test_ticks_are_cut_anywhere_and_the_lines_are_the_same(tmp_path):
    w_mod, lb = sim("world"), sim("lb_stream")
    start = 1_795_161_600.0
    args = SimpleNamespace(sensors=False, sample=0.01, mode="tick")

    def stream(cuts):
        w = w_mod.World(9, ["bad-deploy@20m", "none"], start, 1.0, origin=start + 3600)
        st = {"_world": w, "held": [], "started": False}
        view, got = lb.LB(args), []
        for until in cuts:
            w_mod.advance(st, view, until, start + 3600)
            got += w_mod.deliver(st, until, "tick")
            saved = json.loads(json.dumps({**{k: v for k, v in st.items() if k != "_world"},
                                           "world": st["_world"].dump(), "view": view.state}))
            st = {**saved, "_world": w_mod.World.load(saved["world"])}
            view = lb.LB(args)
            view.state = saved["view"]
        return got + w_mod.deliver(st, float("inf"), "tick")

    end = start + 3 * 3600
    whole = stream([end])
    cut = stream([start + 3600 + 53 * k for k in range(1, 130)] + [end])
    assert sorted(map(json.dumps, whole)) == sorted(map(json.dumps, cut))
    assert any(x["event"] == "lb.access" and x["data"]["elb_status_code"] >= 500 for x in whole)


def test_a_bad_deploy_raises_5xx_then_pages_then_an_incident_then_tickets_linked_to_it(tmp_path):
    sc = ["--scenario", "bad-deploy:api@2h", "--scenario", "none", "--seed", "4"]
    run("world.py", "batch", "--days", "0.5", "--events", "load.jsonl", "--world", "world.jsonl", *sc, cwd=tmp_path)
    for s in ("lb_stream.py", "deploy_stream.py", "paging_stream.py"):
        run(s, "batch", "--days", "0.5", "--events", f"ev-{s[:-3]}.jsonl", *sc, cwd=tmp_path)
    t = lambda d: d["time"][:19]                                                    # noqa: E731
    deploys = [x["data"] for x in lines(tmp_path / "ev-deploy_stream.jsonl")]
    bad = next(d for d in deploys if d.get("phase") == "Progressing" and d["service"] == "api")
    metrics = [x["data"] for x in lines(tmp_path / "ev-lb_stream.jsonl") if x["event"] == "lb.metrics"
               and "api" in x["data"]["targetGroup"]]
    hot = [m for m in metrics if m["HTTPCode_Target_5XX_Count"] > 0.05 * m["RequestCount"]]
    assert hot and t(hot[0]) >= t(bad)[:16]                                             # the version's errors, after it
    paging = [x for x in lines(tmp_path / "ev-paging_stream.jsonl")]
    fired = next(x["data"] for x in paging if x["event"] == "alerts.webhook" and x["data"]["status"] == "firing"
                 and x["data"]["commonLabels"].get("service") == "api")
    assert fired["commonLabels"]["alertname"] == "HighErrorRate" and t(fired) > t(hot[0])
    page = next(x["data"]["event"] for x in paging if x["event"] == "paging.webhook")
    assert page["event_type"] == "incident.triggered" and page["occurred_at"] >= t(fired)
    inc = [x["data"] for x in paging if x["event"] == "incident.update"]
    opened = next(i for i in inc if i["action"] == "opened")
    assert opened["services"] == ["api"] and opened["time"] > page["occurred_at"]
    back = next(d for d in deploys if d.get("kind") == "rollback" and d["status"] == "success")
    assert back["reason"] == f"incident {opened['id']}" and back["time"] > opened["time"]
    assert any(i["action"] == "mitigated" for i in inc) and any(i["action"] == "resolved" for i in inc)
    after = [m for m in metrics if t(m) > back["time"][:19]]
    assert after and all(m["HTTPCode_Target_5XX_Count"] < 0.02 * m["RequestCount"] for m in after[5:])
    world = lines(tmp_path / "world.jsonl")
    assert any(x["incident"] == opened["id"] and x["service"] == "api" for x in world)
    # on to the helpdesk: customers notice, write in, and their tickets are linked to the incident
    run("helpdesk_stream.py", "batch", "--days", "0.5", "--speed", "1", "--seed", "4", "--world", "world.jsonl",
        "--events", "hd.jsonl", "--expected", "hd.json", cwd=tmp_path)
    linked = {x["data"]["ticket"]["id"] for x in lines(tmp_path / "hd.jsonl")
              if "ticket" in x["data"] and x["data"]["ticket"].get("incident") == opened["id"]}
    assert linked, "customers wrote in about the bad deploy, linked to its incident"


def test_the_shared_world_is_made_once_and_read_by_every_stream(tmp_path):
    w_mod = sim("world")
    a = SimpleNamespace(seed=2, scenario=["dependency-outage@5m"], speed=1.0, world_def=str(tmp_path / "w.json"))
    first = w_mod.world_def(a, 1_795_161_630.0)
    b = SimpleNamespace(seed=9, scenario=None, speed=1.0, world_def=str(tmp_path / "w.json"))
    assert w_mod.world_def(b, 1_795_162_000.0) == first                        # the second stream takes the first's
    assert first["start"] == 1_795_161_600.0 - w_mod.HISTORY and first["origin"] == 1_795_161_600.0


def test_the_reader_follows_world_jsonl_as_it_grows(tmp_path):
    w_mod = sim("world")
    path = tmp_path / "world.jsonl"
    r = w_mod.WorldReader(str(path))
    assert r.at(100.0, "api") is None                                          # no world yet: a quiet baseline
    with open(path, "w") as fh:
        for m in range(3):
            fh.write(json.dumps({"t": 60.0 * m, "service": "api", "rps": 1, "p95_ms": 50, "error_rate": 0.0,
                                 "incident": "INC-7" if m == 2 else None, "deploy": "v1"}) + "\n")
        fh.write('{"t": 180.0, "service": "api"')                               # half written
    assert r.at(130.0, "api")["incident"] == "INC-7" and r.latest() == 120.0
    with open(path, "a") as fh:
        fh.write(', "rps": 2, "p95_ms": 50, "error_rate": 0.0, "incident": null, "deploy": "v2"}\n')
    assert r.at(181.0, "api")["deploy"] == "v2"
    assert r.incidents(0, 200) == {"INC-7": {"services": ["api"], "from": 120.0, "to": 120.0}}


def test_the_example_is_collectors_only_and_the_reference_answer_is_a_valid_model(tmp_path):
    from ergostat.spec import read
    example, router = (SIM / "ergostat.example.yaml").read_text().split("\n  route-ticket:", 1)
    for key in ("systems:", "stocks:", "flows:", "auxiliaries:", "type: person", "type: ai", "--sensor"):
        assert key not in example, key                          # modelling drafts the model; nothing declares it
    assert "type: person" not in router and router.count("type: ai") == 1   # but the ladder's example, the router
    (tmp_path / "ergostat.yaml").write_text((SIM / "reference.yaml").read_text())
    _, problems = read(tmp_path / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems


def test_metrics_prints_samples_ergostat_takes_and_the_example_wires_them(tmp_path):
    """--metrics: each stream's numbers also as samples in Prometheus's exposition format, every one taken by
    ergostat's parser (SPEC §6, Metric samples), and the example's collectors take them (metrics: true)."""
    from ergostat import freemetrics as fm
    from ergostat.spec import read
    sc = ["--scenario", "dependency-outage@1h", "--scenario", "none", "--seed", "4", "--metrics"]
    names = set()
    for s in ("world.py", "rds_stream.py", "k8s_stream.py", "lb_stream.py", "ec2_stream.py", "ebs_stream.py"):
        run(s, "batch", "--days", "0.1", "--events", f"ev-{s[:-3]}.jsonl", *sc, cwd=tmp_path)
        text = "\n".join(x for x in (tmp_path / f"ev-{s[:-3]}.jsonl").read_text().splitlines() if not x.startswith("{"))
        got, refused, rest = fm.parse(text)
        assert got and refused == [] and rest == [], (s, refused[:3], rest[:3])
        names |= {x.name for x in got}
    assert {"aws_rds_read_latency_average", "http_server_queued_requests", "container_memory_working_set_bytes",
            "aws_ec2_cpuutilization_average", "aws_applicationelb_target_response_time_p95"} <= names
    assert not [n for n in names if "pending" in n]                    # the hidden quantity: never a sample
    got = run("check_streams.py", *[f"ev-{s}.jsonl" for s in ("world", "rds_stream", "k8s_stream")], cwd=tmp_path)
    assert "0 faults" in got.stdout and "sample" in got.stdout
    (tmp_path / "ergostat.yaml").write_text((SIM / "ergostat.example.yaml").read_text())
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems
    feeds = [b for b in spec.blocks.values() if b.params.get("daemon", "").endswith("-feed")]
    assert all(b.params.get("metrics") for b in feeds if b.name not in ("deploy-feed", "paging-feed", "ecs-feed"))
    assert all("--metrics" in spec.daemons[b.params["daemon"]].run for b in feeds if b.params.get("metrics"))
