"""The world's server streams (examples/aws-sim: world.py, k8s_stream.py, lb_stream.py, deploy_stream.py,
paging_stream.py): one simulated company, each stream its own view of it. Deterministic under a seed whatever the
ticks, checked by check_streams.py; a bad deploy shows its cause and effect across them (5xx at the load balancer, an
alert, a page, an incident, the rollback) and on to the helpdesk's tickets linked to that incident. Standard library,
no AI, no sleep."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

SIM = Path(__file__).resolve().parents[1] / "examples" / "aws-sim"
STREAMS = ["world.py", "k8s_stream.py", "lb_stream.py", "deploy_stream.py", "paging_stream.py"]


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
    for feed in ("k8s pod:", "k8s node:", "lb target:", "ci run:", "rollout:", "alert:", "page:"):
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
    example = (SIM / "ergostat.example.yaml").read_text()
    for key in ("systems:", "stocks:", "flows:", "auxiliaries:", "type: person", "type: ai", "--sensor"):
        assert key not in example, key                          # modelling drafts the model; nothing declares it
    (tmp_path / "ergostat.yaml").write_text((SIM / "reference.yaml").read_text())
    _, problems = read(tmp_path / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems
