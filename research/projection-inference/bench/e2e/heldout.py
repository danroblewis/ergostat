"""Held-out cases: records nobody tuned modelling on, graded by the same per-part grades (``parts.py``) and replayed
by the same fast replay (``fast.py``). **Never tune on these.** A change is designed and accepted on the tuning cases
(farm, the dyngen cases, aws); the held-out table is read once, after, to see whether it generalises (insight
JUDGE §3.4: held-out *systems*, not held-out seeds of the generators the rules were written against).

- ``held-gen1``, ``held-gen2``, ``held-gen3`` (``@SEED``: the generator's seed, 1 by default): the three systems of
  ``heldout/gen.py``, a generator written by an agent that had seen neither dyngen nor ergostat's modelling (insight
  wave2-5). Opaque names; a controller that does not log its sensor, a person-like one with slips, an integral law, a
  cascade, a long lag, a decoy reading. Its system order is shuffled by the seed, so ``held-gen1@2`` is not
  ``held-gen1@1``'s system. Truth: its projections (keys, states, ends) and loops (matched by the decisions' family,
  with sign, lag and setpoint; the sensor and valves are not graded: ``series`` false).
- ``held-ocel-cl``, ``held-ocel-om``: the two public OCEL 2.0 logs (Container Logistics, Order Management), each
  event's objects its own E2O links, an object's state its last activity. Graded on pj, key, cln (and typ, rel by
  the values); no loops, no stocks in the truth. ``record`` needs the log: ``--from FILE.json`` (OCEL 2.0 JSON, from
  ocel-standard.org).
- ``held-github``: a GH Archive slice (pull requests and issues of busy repositories; the truth: an issue or pull
  request is (repo, number), a comment on a pull request is the pull request). ``record`` needs the converted events
  (``--from DIR``, insight outside-2's ``conv_gh.py`` output: ``events.jsonl``).

Recorded once into the streams folder (``fast.py record held-gen1 ...``); OCEL and GitHub records are public data,
kept out of the repository. Standard library only (plus the bench's own modules)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
GEN = HERE / "heldout" / "gen.py"
CASES = ("held-gen1", "held-gen2", "held-gen3", "held-ocel-cl", "held-ocel-om", "held-github")


def is_heldout(name: str) -> bool:
    return name.split("@")[0].split("+")[0] in CASES


def _canon(data) -> str:
    import truth as tr
    return tr.canonical(data)


def _dpath(data: dict, path: str):
    cur = data
    for p in path.split("."):
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _write(stream: Path, lines: list[dict], truth: dict) -> dict:
    lines = sorted(lines, key=lambda r: r["at"])
    with open(stream, "w") as fh:
        for r in lines:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    tf = stream.with_name(stream.name[:-len(".jsonl")] + ".truth.json")
    recs = truth.get("objects", {}).get("records")
    if isinstance(recs, dict):
        truth = {**truth, "objects": {**truth["objects"], "records": [[list(k), v] for k, v in recs.items()]}}
    tf.write_text(json.dumps(truth, default=str))
    return {"events": len(lines)}


def _records(lines: list[dict], objs_of) -> dict:
    out: dict = defaultdict(list)
    for r in lines:
        ob = objs_of(r)
        out[(r.get("source"), r.get("event"), _canon(r.get("data") or {}))].append([list(o) for o in ob])
    return dict(out)


# ---- the independent generator

def gen_truth(t: dict, lines: list[dict]) -> dict:
    """The generator's truth (its own form, ``heldout/gen.py``) in the bench's common form (``truth.py``)."""
    fam_of = defaultdict(list)                     # "src/type" -> [(projection, key path, state)]
    projections, stocks, sinks = {}, {}, {}
    for p in t.get("projections") or []:
        key = str(p["key"])[5:] if str(p["key"]).startswith("data.") else str(p["key"])
        for fam, st in (p.get("families") or {}).items():
            fam_of[fam].append((p["name"], key, st))
        states = list(dict.fromkeys((p.get("families") or {}).values()))
        ends = list(p.get("end_states") or [])
        projections[p["name"]] = {"states": states, "finished": ends}
        for st in states:
            if st in ends:
                sinks[f"{p['name']}:{st}"] = {"of": {"type": p["name"], "state": st}}
            else:
                stocks[f"{p['name']}:{st}"] = {"of": {"type": p["name"], "state": st}}

    def objs_of(r):
        out = []
        for name, key, st in fam_of.get(f"{r.get('source')}/{r.get('event')}", []):
            k = _dpath(r.get("data") or {}, key)
            if k is not None and not isinstance(k, dict | list):
                out.append((name, str(k), st))
        return out
    by_name = {x["name"]: x for x in t.get("loops") or []}
    loops = {}
    for x in t.get("loops") or []:
        sp = x.get("sensor_spec") or {}
        outer = next((o["name"] for o in by_name.values() if o.get("controller") == x.get("setpoint_from")), None) \
            if x.get("setpoint_from") else None
        typ = str(x["controller"]).split("/", 1)[-1]
        loops[x["name"]] = {
            "sensor": f"{sp['projection']}:{sp['state']}" if sp.get("projection") else None,
            "setpoint": {"loop": outer} if outer else x.get("setpoint"),
            "acts_on": [], "sign": x.get("sign"), "lag_s": x.get("lag_s"), "every_s": x.get("period_s"),
            "decides": x["controller"], "shows": [typ], "law": x.get("law"), "slip": x.get("slip"),
            "sensor_logged": x.get("sensor_logged")}
    return {"case": "held-gen", "time_scale": 1.0, "system": t.get("system"),
            "objects": {"records": _records(lines, objs_of)}, "projections": projections, "stocks": stocks,
            "sinks": sinks, "flows": {}, "loops": loops, "cascades": [],
            "decoys": {f"decoy-{i}": {"family": f, "field": None} for i, f in enumerate(t.get("decoys") or [])},
            "disturbances": t.get("disturbances") or [], "horizon": 6, "series": False}


def record_gen(slot: int, seed: int, stream: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="heldgen-") as tmp:
        subprocess.run([sys.executable, "-I", str(GEN), tmp, "--seed", str(seed)], check=True, capture_output=True)
        d = Path(tmp) / f"s{slot}"
        lines = [json.loads(x) for x in open(d / "events.jsonl")]
        t = json.loads((d / "truth.json").read_text())
    return _write(stream, lines, gen_truth(t, lines))


# ---- OCEL 2.0 logs

def ocel_lines(log: dict) -> tuple[list[dict], dict]:
    """An OCEL 2.0 JSON log as a record (insight research-pm's ``ocel2rec.py``, natural names: a qualifier the field
    name, several objects a list) and its truth: each event's objects its E2O links, the state its activity."""
    from datetime import datetime
    ty = {o["id"]: o["type"] for o in log["objects"]}
    lines, objs = [], {}
    for e in sorted(log["events"], key=lambda e: e["time"]):
        data: dict = defaultdict(list)
        for r in e.get("relationships") or []:
            data[r["qualifier"].replace(" ", "_")].append(r["objectId"])
        data = {k: (v[0] if len(v) == 1 else v) for k, v in data.items()}
        for a in e.get("attributes") or []:
            data[a["name"].replace(" ", "_")] = a["value"]
        typ = "sys." + e["type"].replace(" ", "-")
        line = {"at": datetime.fromisoformat(e["time"].replace("Z", "+00:00")).timestamp(), "source": "sys",
                "event": typ, "data": data}
        lines.append(line)
        k = ("sys", typ, _canon(data))
        objs.setdefault(k, []).append([[ty.get(r["objectId"], "?"), r["objectId"], typ]
                                       for r in e.get("relationships") or [] if r["objectId"] in ty])
    return lines, objs


def record_ocel(src: Path, stream: Path) -> dict:
    lines, recs = ocel_lines(json.loads(Path(src).read_text()))
    truth = {"case": stream.stem, "time_scale": 1.0, "objects": {"records": recs}, "projections": {}, "stocks": {},
             "sinks": {}, "flows": {}, "loops": {}, "cascades": [], "decoys": {}, "horizon": 6, "series": False}
    return _write(stream, lines, truth)


# ---- GitHub

def github_object(e: dict):
    """An event's true object: an issue or pull request is (repo, number); a comment on a pull request is the pull
    request (insight outside-2's ``grade_gh.py``)."""
    d = e.get("data") or {}
    r = d.get("repo")
    if d.get("pull_request"):
        return ("pull-request", f"{r}#{d['pull_request'].get('number')}")
    if d.get("issue"):
        return ("pull-request" if d["issue"].get("is_pull_request") else "issue", f"{r}#{d['issue'].get('number')}")
    return None


def record_github(src: Path, stream: Path) -> dict:
    src = Path(src)
    f = src / "events.jsonl" if src.is_dir() else src
    lines, recs = [], defaultdict(list)
    for x in open(f):
        e = json.loads(x)
        line = {"at": float(e["time"]), "source": e.get("source") or "github", "event": e["type"],
                "data": e.get("data") or {}}
        lines.append(line)
        ob = github_object(e)
        st = (line["data"].get("action") or line["event"]) if ob else None
        recs[(line["source"], line["event"], _canon(line["data"]))].append([[ob[0], ob[1], st]] if ob else [])
    truth = {"case": "held-github", "time_scale": 1.0, "objects": {"records": dict(recs)}, "projections": {},
             "stocks": {}, "sinks": {}, "flows": {}, "loops": {}, "cascades": [], "decoys": {}, "horizon": 6,
             "series": False}
    return _write(stream, lines, truth)


def record(name: str, seed: int, stream: Path, src: Path | None = None) -> dict:
    base = name.split("@")[0]
    if base.startswith("held-gen"):
        return record_gen(int(base[-1]), seed, stream)
    if src is None:
        raise SystemExit(f"{base}: give the public record it is made from (--from PATH); see heldout.py")
    if base.startswith("held-ocel"):
        return record_ocel(src, stream)
    if base == "held-github":
        return record_github(src, stream)
    raise SystemExit(f"{name}: no such held-out case ({', '.join(CASES)})")
