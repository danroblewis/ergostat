"""The real datasets of the benchmark, in its format (``events.jsonl``, ``truth.jsonl``, ``key.json``; see gen.py),
made with the spike's own data makers and answer keys (research/materialization-inference/):

- ``aws``: every examples/aws-sim simulator in batch mode (``make_aws_data.py``: seed, days), the key every object kind
  the simulators emit (``aws_truth`` here: the simulators' own checker, ``check_streams.py``, for the kinds it folds;
  the rest read from the simulators' code: Kubernetes Deployments, ReplicaSets and HorizontalPodAutoscalers, a
  Kubernetes Event as an event about its involvedObject, TerminateInstances, every instance or task a call starts, an
  organization's updates). It has no key paths: key correctness is scored by grouping only.
- ``dev``: an ergostat record (by default the factory project's own, ``~/.ergostat/ergostat-factory-*/``), the key the
  materializations ergostat itself folds it into (``truth_dev.py`` over a compiled model, then ``score.dev_truth``: each
  event's materialization by its ``item``). It is never committed: it is the owner's record.

    python3 real.py aws OUT_DIR [--seed 6] [--days 4]
    python3 real.py dev OUT_DIR --allow-dev [--record EVENTS.jsonl] [--model ergostat.yaml]
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPIKE = HERE.parent
REPO = HERE.parents[2]
sys.path.insert(0, str(SPIKE))


def _spike_score():
    import score       # the spike's scorer (its answer keys), importing its flat and infer: standard library
    return score


def _write(out: Path, truth: list, ids: list, key: dict) -> int:
    with open(out / "truth.jsonl", "w") as fh:
        for eid, t in zip(ids, truth):
            fh.write(json.dumps({"id": eid, "of": [list(x) for x in t]}) + "\n")
    (out / "key.json").write_text(json.dumps(key, indent=1))
    return len(ids)


def _check_streams():
    spec = importlib.util.spec_from_file_location("check_streams", REPO / "examples/aws-sim/check_streams.py")
    cs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cs)
    return cs


# a series' points, and the access log (a line a request, its trace id never seen again: a record, not an object)
READINGS = {"aws.metricstream", "k8s.metrics", "lb.metrics", "app.metrics", "load.minute", "helpdesk.views",
            "lb.access"}
K8S = {"Deployment": "k8s deployment", "ReplicaSet": "k8s replicaset", "HorizontalPodAutoscaler": "k8s hpa",
       "Pod": "k8s pod", "Node": "k8s node"}


def _k8s_state(kind: str, typ: str, o: dict) -> str | None:
    """A Kubernetes object's state after a watch event, from the fields k8s_stream.py writes: a Deployment's rollout
    (its Progressing condition's reason), a ReplicaSet scaled to none or not, an autoscaler at its maximum or not."""
    if typ == "DELETED":
        return "deleted"
    st, sp = o.get("status") or {}, o.get("spec") or {}
    if kind == "Deployment":
        why = {c.get("type"): c.get("reason") for c in st.get("conditions") or []}.get("Progressing")
        return {"ReplicaSetUpdated": "progressing"}.get(why, "available")
    if kind == "ReplicaSet":
        return "active" if sp.get("replicas") else "scaled-down"
    if kind == "HorizontalPodAutoscaler":
        return "at-max" if st.get("currentReplicas", 0) >= sp.get("maxReplicas", 1 << 30) else "active"
    return None


def aws_truth(path: Path):
    """Per event, every object it is about, [(kind, id, its state after the event)]; and each kind's finished states.

    The kinds check_streams.py folds, as it folds them (as ``score.aws_truth`` did); and the objects it does not fold,
    from the simulators' code: a Deployment, ReplicaSet or HorizontalPodAutoscaler (k8s_stream.py; keyed by uid, as a
    pod and a node are); a Kubernetes Event about its involvedObject (in that object's state at the time: the Event
    itself is new on every line, a record); TerminateInstances about its instances; RunInstances and RunTask about
    every instance or task they start, in the state the call returns; organization.updated about its organization (an
    organization in its status). Readings (metric series, the access log's requests) are about no object here."""
    cs = _check_streams()
    now: dict = {}                       # (kind, id) -> its state so far
    truth = []
    with open(path) as fh:
        for raw in fh:
            e = json.loads(raw)
            typ, d = e["type"], e["data"]
            got: list = []
            try:
                if typ in READINGS:
                    pass
                elif typ == "k8s.watch":
                    o, wt = d["object"], d["type"]
                    kind = o["kind"]
                    if kind == "Event":
                        io = o["involvedObject"]
                        k = K8S.get(io.get("kind"))
                        if k:
                            got = [(k, io["uid"], now.get((k, str(io["uid"]))))]
                    elif kind in ("Pod", "Node"):
                        f, _ = cs.world({"_event": typ, **d})
                        got = [f] if f else []
                    elif kind in K8S:
                        got = [(K8S[kind], o["metadata"]["uid"], _k8s_state(kind, wt, o))]
                elif typ in cs.WORLD:
                    f, _ = cs.world({"_event": typ, **d})
                    got = [f] if f else []
                elif d.get("detail-type") == "AWS API Call via CloudTrail" and d["detail"]["eventName"] in (
                        "RunInstances", "TerminateInstances", "RunTask"):
                    name, resp = d["detail"]["eventName"], d["detail"].get("responseElements") or {}
                    if name == "RunInstances":
                        got = [("ec2", i["instanceId"], (i.get("instanceState") or {}).get("name") or "pending")
                               for i in resp["instancesSet"]["items"]]
                    elif name == "TerminateInstances":
                        got = [("ec2", i["instanceId"], (i.get("currentState") or {}).get("name") or "shutting-down")
                               for i in resp["instancesSet"]["items"]]
                    else:
                        got = [("ecs", t["taskArn"], t.get("lastStatus") or "PROVISIONING") for t in resp["tasks"]]
                elif d.get("type") in ("organization.created", "organization.updated"):
                    org = d["organization"]
                    got = [("helpdesk organization", org["id"], org.get("status") or "active")]
                elif d.get("type") == "user.created":
                    got = [("helpdesk person", d["user"]["id"], "created")]
                else:
                    f, _ = cs.observe(d)
                    got = [f] if f else []
            except (KeyError, TypeError, IndexError):
                got = []
            got = [(k, str(i), None if s is None else str(s).lower()) for k, i, s in got if i is not None]
            for k, i, s in got:
                if s is not None:
                    now[(k, i)] = s
            truth.append(got)
    end = {k: {s.lower() for s in v} for k, v in cs.END.items()}
    end["rds"] = {"deleted"}
    return truth, end


def _ids(path: Path) -> list:
    with open(path) as fh:
        return [json.loads(line)["id"] for line in fh]


def make_aws(out: Path, seed: int = 6, days: float = 4) -> int:
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw"
    subprocess.run([sys.executable, str(SPIKE / "make_aws_data.py"), str(raw), "--seed", str(seed), "--days", str(days)],
                   check=True, capture_output=True)
    shutil.move(str(raw / "events.jsonl"), str(out / "events.jsonl"))
    shutil.rmtree(raw, ignore_errors=True)
    return aws_key(out)


def aws_key(out: Path) -> int:
    """The answer key of an aws dataset's events.jsonl (truth.jsonl, key.json), written beside it."""
    truth, end = aws_truth(out / "events.jsonl")
    states: dict = {}
    for t in truth:
        for k, _, st in t:
            states.setdefault(k, set()).add(str(st))
    key = {"types": {k: {"keys": {}, "states": sorted(v), "start": [], "finished": sorted(end.get(k, ())),
                         "attributes": [], "note": "the simulators' own: check_streams.py's fold, and real.aws_truth"}
                     for k, v in sorted(states.items())},
           "non_objects": {"*": "readings (metric streams, the access log's requests)"}}
    return _write(out, truth, _ids(out / "events.jsonl"), key)


def default_record() -> str | None:
    got = [p for p in glob.glob(os.path.expanduser("~/.ergostat/ergostat-factory-*/events/head.jsonl"))
           if os.path.getsize(p) > 0]
    return max(got, key=os.path.getsize) if got else None      # the largest: the spike's (30,209 events)


def make_dev(out: Path, record: str | None = None, model: str | None = None, allow: bool = False) -> int:
    """The dev dataset: the owner's real record. Only with allow=True (the caller asked for it by name and flag)."""
    if not allow:
        raise ValueError("dev is the owner's real record (~/.ergostat): make it only when asked, with allow=True")
    record = record or default_record()
    if not record or not Path(record).exists():
        raise SystemExit("dev: no record (give --record EVENTS.jsonl: an ergostat project's events/head.jsonl)")
    out.mkdir(parents=True, exist_ok=True)
    with open(record) as src, open(out / "events.jsonl", "w") as dst:
        for line in src:
            if line.strip():
                dst.write(line if line.endswith("\n") else line + "\n")
    kinds = out / "kinds.json"
    cmd = [str(SPIKE / "truth_dev.py"), model or str(REPO / "ergostat.yaml"), str(kinds)]
    if importlib.util.find_spec("ergostat") is not None:
        subprocess.run([sys.executable, *cmd], check=True, capture_output=True, cwd=REPO)
    else:
        subprocess.run(["uv", "run", "--project", str(REPO), "python", *cmd], check=True, capture_output=True, cwd=REPO)
    truth, end, fields = _spike_score().dev_truth(str(out / "events.jsonl"), str(kinds))
    kk = json.loads(kinds.read_text())
    seen = {t[0] for t in truth if t}
    key = {"types": {k: {"keys": {}, "states": kk[k]["states"], "start": kk[k]["states"][:1], "finished": sorted(end[k]),
                         "attributes": sorted(fields.get(k, ())), "note": "ergostat's own materialization, by item"}
                     for k in seen},
           "non_objects": {"*": "ergostat's events no materialization of the model folds"}}
    return _write(out, [[(t[0], str(t[1]), str(t[2]).lower())] if t else [] for t in truth],
                  _ids(out / "events.jsonl"), key)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["aws", "dev"])
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--days", type=float, default=4)
    ap.add_argument("--record")
    ap.add_argument("--model")
    ap.add_argument("--allow-dev", action="store_true", help="needed for dev: the owner's real record")
    a = ap.parse_args()
    if a.set == "dev" and not a.allow_dev:
        raise SystemExit("dev is the owner's real record (~/.ergostat): ask for it with --allow-dev")
    n = make_aws(Path(a.out), a.seed, a.days) if a.set == "aws" else make_dev(Path(a.out), a.record, a.model, allow=True)
    print(f"{a.set}: {n} events -> {a.out}")


if __name__ == "__main__":
    main()
