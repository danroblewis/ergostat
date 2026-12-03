"""The handover experiment (examples/aws-sim, README *The handover experiment*): a pod-loss scenario whose lost pods
the simulator's ReplicaSet replaces; switched off for a Deployment (--external-controller), nothing does; the API
server's commands (commands.jsonl) make one pod per key, as the caller, deterministically in every stream; and the
example model that does the ReplicaSet's work from ergostat checks clean. Standard library, no AI, no sleep."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "examples" / "aws-sim"


def run(*args, cwd):
    got = subprocess.run([sys.executable, str(SIM / args[0]), *args[1:]], cwd=cwd, capture_output=True, text=True,
                         timeout=120)
    assert got.returncode == 0, got.stderr
    return got


def watch(path, app):
    """The k8s.watch objects about app's Deployment, ReplicaSets and pods."""
    out = []
    for raw in Path(path).read_text().splitlines():
        x = json.loads(raw)
        if x.get("event") != "k8s.watch":
            continue
        o = x["data"]["object"]
        name = o["involvedObject"]["name"] if o["kind"] == "Event" else o["metadata"]["name"]
        if name == app or name.startswith(app + "-"):
            out.append((x["data"]["type"], o))
    return out


def sim(name):
    if str(SIM) not in sys.path:
        sys.path.insert(0, str(SIM))
    return importlib.import_module(name)


def test_a_lost_pod_is_replaced_by_its_replicaset_and_stays_lost_when_it_is_handed_over(tmp_path):
    sc = ["--days", "0.5", "--seed", "6", "--scenario", "pod-loss:mailer", "--loss-every", "30m"]
    run("k8s_stream.py", "batch", *sc, "--events", "a.jsonl", cwd=tmp_path)
    run("k8s_stream.py", "batch", *sc, "--events", "a2.jsonl", cwd=tmp_path)
    assert (tmp_path / "a.jsonl").read_bytes() == (tmp_path / "a2.jsonl").read_bytes()      # the same under a seed
    assert "0 faults" in run("check_streams.py", "a.jsonl", cwd=tmp_path).stdout
    a = watch(tmp_path / "a.jsonl", "mailer")
    lost = [o for _, o in a if o["kind"] == "Event" and o["reason"] == "Evicted"]
    made = [o for _, o in a if o["kind"] == "Event" and o["reason"] == "SuccessfulCreate"]
    assert len(lost) >= 5 and "low on resource: memory" in lost[0]["message"]
    assert len(made) == len(lost) and {o["source"]["component"] for o in made} == {"replicaset-controller"}
    assert not [o for _, o in a if o["kind"] == "HorizontalPodAutoscaler"]                  # a worker: no HPA
    run("k8s_stream.py", "batch", *sc, "--external-controller", "replicaset:mailer", "--events", "b.jsonl",
        cwd=tmp_path)
    b = watch(tmp_path / "b.jsonl", "mailer")
    deps = [o for _, o in b if o["kind"] == "Deployment"]
    assert deps[0]["metadata"]["annotations"]["shop.example.com/replicaset-controller"] == "external"
    assert [o["reason"] for _, o in b if o["kind"] == "Event"] == ["Evicted", "Killing"]    # lost once, for good
    assert deps[-1]["status"]["readyReplicas"] == 0 and deps[-1]["spec"]["replicas"] == 1


def test_commands_make_one_pod_a_key_as_the_caller_in_every_stream_alike(tmp_path):
    w_mod, k8s = sim("world"), sim("k8s_stream")
    start = 1_795_161_600.0
    origin = start + w_mod.HISTORY
    cmds = tmp_path / "commands.jsonl"
    create = {"create_pod": {"deployment": "mailer", "key": "mailer@1#0"}, "at": origin + 90, "by": "tester"}
    cmds.write_text("\n".join(json.dumps(c) for c in [
        create, create,                                                                        # the same key twice
        {"set_external": {"replicaset": "resizer", "on": True}, "at": origin + 100}]) + "\n")

    def stream():
        w = w_mod.World(6, ["pod-loss:mailer,resizer@1h"], start, 1.0, origin=origin,
                        external=["replicaset:mailer"])
        st = {"_world": w, "held": [], "started": False, "_commands": str(cmds)}
        view = k8s.K8s(SimpleNamespace(sensors=False, metrics=False, mode="tick"))
        for until in (origin + 60, origin + 600):
            w_mod.advance(st, view, until, origin)
        return w, w_mod.deliver(st, float("inf"), "tick")

    w, got = stream()
    assert stream()[1] == got                                                       # deterministic, read twice
    made_by_key = [p for p in w.pods.values() if p["svc"] == "mailer" and p["created"] == w.sim(origin + 90)]
    assert len(made_by_key) == 1 and list(w.keys) == ["mailer@1#0"]                # one pod for the key
    objs = [(x["data"].get("type"), x["data"]["object"]) for x in got if x.get("event") == "k8s.watch"]
    made = [o for _, o in objs if o["kind"] == "Event" and o["reason"] == "SuccessfulCreate"
            and o["involvedObject"]["name"].startswith("mailer-")]
    assert [(o["involvedObject"]["name"].split("-")[0], o["source"]["component"]) for o in made] == \
        [("mailer", "tester")]
    assert w.external == ["mailer", "resizer"]
    switched = [o for typ, o in objs if typ == "MODIFIED" and o["kind"] == "Deployment"
                and o["metadata"]["name"] == "resizer"]
    assert switched[-1]["metadata"]["annotations"]["shop.example.com/replicaset-controller"] == "external"


def test_the_handover_model_checks_clean_and_its_valve_asks_once_a_key(tmp_path):
    from ergostat.spec import read
    _, problems = read(SIM / "handover" / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems
    log = tmp_path / "asked"
    item = {"item": {"fields": {"name": "mailer", "desired": 2, "live": 0, "version": "41"}}}
    got = subprocess.run([sys.executable, str(SIM / "handover" / "replace_pods.py")], input=json.dumps(item),
                         capture_output=True, text=True, timeout=30,
                         env={**os.environ, "ERGOSTAT_CMD": f"echo >> {log}"}, check=True)
    assert log.read_text().split() == ["act", "create-pod", "--arg", "deployment=mailer", "--arg", "key=mailer@41#0",
                                       "--key", "mailer@41#0", "act", "create-pod", "--arg", "deployment=mailer",
                                       "--arg", "key=mailer@41#1", "--key", "mailer@41#1"]
    out = [json.loads(x) for x in got.stdout.splitlines()]
    assert len(out) == 1 and out[0]["nack"]["count"] is False   # (its actions are its output: no event of its own)
