"""Fast replay: modelling run offline over a recorded stream, as fast as the CPU allows (no engine, no clock, no
judge's hold-out wait), then graded part by part (``parts.py``). An experiment's loop in seconds or minutes, not the
hour an engine replay takes; what it skips is said below, so a result here is checked on ``e2e.py run --replay``
before it is believed.

**The stages** (each swappable, each replaceable by the truth's own output: an oracle):

1. ``projections``: modelling2's programs over the whole record in chunks (``methods.modelling2``'s loop: fold, key
   search, candidates, validation), the validated candidates compiled together into the model. ``oracle``: the true
   kinds written as projections (key, states, end states, typed fields, relations), declared so the search never
   changes them. ``none``: the model as it is.
2. ``dynamics``: modelling3's structure finder (``library/run/modelling3.infer``): ``dyndraft.projections``, the joint
   search (``dyninfer.search.improve``, ``--work`` units, seed fixed), its proposals; each found draft's edit written
   into the model (``improve.edits``, as the change pipeline writes a passed change), then the proposals asked again
   on the model so written, up to ``--passes`` times (a loop waiting for its stocks is drafted on the next pass, as
   the engine's next pass drafts it). ``oracle``: the true stocks and flows written first (oracle projections
   needed), so only the loops are left to find. ``none``: stop after the projections.

A stage is swapped with ``--projections MODULE:FUNC`` (``FUNC(events) -> [{"name", "yaml"}]``: candidate projections)
or ``--dynamics MODULE:FUNC`` (``FUNC(events, model_dir, work, declared) -> {"says": {BLOCK: {...}}}``, writing into
``model_dir/ergostat.yaml``), the module found on the path or beside this file.

**What it skips** (the engine's, not modelling's): the judge's hold-out and the change pipeline's shadow windows
(every draft is written as if it passed), modelling2's healer, drift and cleanup, the records drafts (counts of
families that are no objects), and the search's re-runs as the record grows (it sees the whole record once).

    uv run python fast.py record [--streams DIR]                     # every case's stream and truth, once
    uv run python fast.py run CASE [--projections infer|oracle|M:F] [--dynamics infer|oracle|none|M:F]
                                   [--work 6000] [--passes 3] [--out DIR] [--streams DIR]
    uv run python fast.py grade CASE MODEL [--says FILE] [--stream FILE] [--json]
    uv run python fast.py table [CASE ...] [--projections ...] [--dynamics ...] [--jobs N]  # run and grade, a table

CASE: ``farm``, ``aws``, ``dyn-workqueue`` ... (``cases.CASES``)."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
REPO = HERE.parents[3]
for _d in (str(REPO), str(BENCH), str(HERE)):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import cases as cs  # noqa: E402
import parts as pg  # noqa: E402
import truth as tr  # noqa: E402

STREAMS = Path(os.environ.get("FAST_STREAMS") or HERE / "runs" / "streams")
FARM_MIN, AWS_MIN = 60.0, 240.0
WORK = 6_000.0              # modelling3's SEARCH_WORK
MOST = 50_000               # modelling3's dynamics-events: the newest events the structure finder reads


# ---- recording: each case's stream and truth, once

def record(streams: Path = STREAMS, only=None) -> dict:
    import subprocess
    streams.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, case in cs.CASES.items():
        if only and name not in only:
            continue
        f = streams / f"{name}.jsonl"
        t = time.perf_counter()
        if case.kind == "dyn":
            import dyngen
            with open(f, "w") as fh:
                subprocess.run([sys.executable, str(HERE / "dynstream.py"), case.dyn, "--recording", "--seed", "1",
                                "--events", str(case.events), "--start", f"{dyngen.T0:.3f}"], stdout=fh, check=True)
        else:
            case.recording(f, FARM_MIN if case.kind == "farm" else AWS_MIN, 1, 0.0)
        truth = case.truth(1.0, 1)
        (streams / f"{name}.truth.json").write_text(json.dumps(dump_truth(truth), default=str))
        out[name] = {"events": sum(1 for _ in open(f)), "s": round(time.perf_counter() - t, 2)}
    return out


def dump_truth(t: dict) -> dict:
    ob = dict(t.get("objects") or {})
    if "records" in ob:
        ob["records"] = [[list(k), v] for k, v in ob["records"].items()]
    return {**t, "objects": ob}


def load_truth(path: Path) -> dict:
    t = json.loads(Path(path).read_text())
    ob = t.get("objects") or {}
    if isinstance(ob.get("records"), list):
        ob["records"] = {tuple(k): v for k, v in ob["records"]}
    return t


def load_events(path: Path) -> list[dict]:
    """A recording's lines (``{at, event, source, data}``) as the record's events, on the recording's clock."""
    out = []
    for i, line in enumerate(open(path)):
        r = json.loads(line)
        out.append({"id": f"e{i + 1}", "seq": i + 1, "time": float(r["at"]), "type": r["event"],
                    "source": r.get("source"), "item": None, "causedby": None, "data": r.get("data") or {}})
    out.sort(key=lambda e: e["time"])
    for i, e in enumerate(out):
        e["seq"] = i + 1
    return out


def case_inputs(case: str, streams: Path = STREAMS) -> tuple[list[dict], dict]:
    f, t = streams / f"{case}.jsonl", streams / f"{case}.truth.json"
    if not f.exists() or not t.exists():
        raise SystemExit(f"{f} not recorded: run `fast.py record --streams {streams}` first")
    return load_events(f), load_truth(t)


# ---- stage 1: projections

def infer_projections(events: list[dict], chunk: int = 5000, fitness: float = 0.95) -> list[dict]:
    """modelling2's validated candidates (``methods.modelling2``'s loop), ``[{"name", "yaml"}]``."""
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.store import Project
    with tempfile.TemporaryDirectory(prefix="fastproj-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: fastproj\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")
        db = out / "infer.db"
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                m2.search(None, db)
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
    return [{"name": x["name"], "yaml": x["yaml"]} for x in cands.values()
            if x["state"] in ("validated", "written") and x.get("yaml")]


def pname(kind: str) -> str:
    """A true kind's name as a projection's (dyngen's ``workqueue:item`` is ``item``)."""
    return re.sub(r"[^a-z0-9-]+", "-", kind.split(":")[-1].lower()).strip("-") or "kind"


def oracle_projections(events: list[dict], truth: dict) -> dict:
    """The true kinds as projections (a YAML-ready dict): each family that moves a kind a handler, keyed by the data
    field that holds the object's key, setting the state most of its events set; its fields typed by the truth's
    classes, its relations, its finished states."""
    objs = pg.true_objects(truth, events)
    kinds = pg.true_kinds(truth, events, objs)
    vals = defaultdict(lambda: defaultdict(set))
    for e, ob in zip(events, objs):
        for kind, _k, _s in ob:
            for f, v in (e.get("data") or {}).items():
                if isinstance(v, str):
                    vals[kind][f].add(v)
    out = {}
    for kind, k in kinds.items():
        pn = pname(kind)
        handlers, fields, rels = {}, {pn: None, "state": {"values": list(k["states"])}}, {}
        used = set()
        for (src, typ), fx in sorted(k["families"].items(), key=lambda x: str(x[0])):
            if fx["key"] is None:
                continue
            h = {"when": f"source == '{src}' and type == '{typ}'", pn: f"data.{fx['key']}",
                 "state": f"set('{fx['state']}')"}
            for e in events:
                if e["source"] == src and e["type"] == typ:
                    for f in (e.get("data") or {}):
                        if f != fx["key"] and f in k["fields"] and re.match(r"^[a-z][a-z0-9_]*$", f) and f != pn \
                                and f != "state":
                            h[f] = f"data.{f}"
                            used.add(f)
                    break
            hn = re.sub(r"[^a-z0-9-]+", "-", typ.lower()).strip("-") or "e"
            while hn in handlers:
                hn += "-x"
            handlers[hn] = h
        if not handlers:
            continue
        for f in sorted(used):
            t = k["fields"][f]
            if t.startswith("ref:"):
                rels[f] = pname(t[4:])
            elif t == "values":
                fields[f] = {"values": sorted(vals[kind][f])}
            elif t in ("number", "text", "time", "boolean", "map"):
                fields[f] = {"type": t}
            else:
                fields[f] = None
        q = " or ".join(f"({h['when']})" for h in handlers.values())
        out[pn] = {"description": f"the truth's {kind} (fast.py oracle)", "query": q, "key": pn, "fields": fields,
                     **({"relations": rels} if rels else {}), **({"finished": k["ends"]} if k["ends"] else {}),
                     "events": handlers}
    return out


def oracle_dynamics(events: list[dict], truth: dict) -> dict:
    """The true object stocks and flows on the oracle projections (``{"stocks": {...}, "flows": {...}}``)."""
    objs = pg.true_objects(truth, events)
    kinds = pg.true_kinds(truth, events, objs)
    stocks, flows = {}, {}
    sname = {}
    for s, x in (truth.get("stocks") or {}).items():
        of = x.get("of") or {}
        if "type" not in of or of["type"] not in kinds:
            continue
        n = re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")
        sname[s] = n
        stocks[n] = {"unit": "objects", "description": f"the truth's {s}",
                     "sensor": {"projection": pname(of["type"]), "state": of["state"]}}
    for f, (kind, a, z) in pg.true_flows(truth, kinds).items():
        x = truth["flows"][f]
        if z is None:
            continue
        n = re.sub(r"[^a-z0-9-]+", "-", f.lower()).strip("-")
        sen = {"projection": pname(kind), "entering": z, "over": "1h"}
        if a is not None:
            sen["from"] = a
        flows[n] = {"description": f"the truth's {f}", "sensor": sen,
                    **({"from": sname[x["from"]]} if x.get("from") in sname else {}),
                    **({"to": sname[x["to"]]} if x.get("to") in sname else {})}
    return {"stocks": stocks, "flows": flows}


# ---- stage 2: the dynamics (modelling3's structure finder, its drafts written)

def _says(d: dict) -> dict:
    s = str(d.get("says") or "")
    sg = re.search(r"sign ([+-]\d)", s)
    lag = re.search(r"lag (\d+(?:\.\d+)?)s", s)
    ev = re.search(r"every (\d+(?:\.\d+)?)s", s)
    return {"decides": d.get("decides"), "sign": int(sg.group(1)) if sg else None,
            "lag_s": float(lag.group(1)) if lag else None, "every_s": float(ev.group(1)) if ev else None}


def infer_dynamics(events: list[dict], mdir: Path, work: float = WORK, declared=(), passes: int = 3,
                   seed: int = 0, log=None, most: int = MOST) -> dict:
    import yaml

    from ergostat import model as mdl
    from ergostat.numbers import dyndraft as dd
    from ergostat.numbers import improve as imp
    from ergostat.numbers import yamledit as ye
    from ergostat.numbers.dyninfer import search
    say = log or (lambda *a: None)
    spec = mdl.load(mdir).spec
    events = events[-int(most):] if most else events     # (the newest, as modelling3's dynamics-events keeps them)
    projs = dd.projections(spec, events, every=True)
    t0, t1 = float(events[0]["time"]), float(events[-1]["time"])
    cut = t0 + (1 - dd.HOLD_OUT) * (t1 - t0)
    t = time.perf_counter()
    m = search.improve(events, projs, cut, work=work, budget_s=600.0, declared=list(declared), sayable=True,
                       apart=set(), seed=seed)
    sr = m.get("search") or {}
    info = {"search_s": round(time.perf_counter() - t, 2), "saved": sr.get("saved"), "work": sr.get("work"),
            "written": [], "refused": [], "waiting": [], "unexpressed": [], "says": {}}
    done: set = set()
    for _ in range(max(1, passes)):
        spec = mdl.load(mdir).spec
        props = search.proposals(m, spec)
        wrote = 0
        for x in props.get("projections") or []:
            k = ("projection", x["name"])
            if k in done:
                continue
            done.add(k)
            doc = yaml.safe_load((mdir / "ergostat.yaml").read_text()) or {}
            pj = doc.setdefault("projections", {})
            if x.get("supersedes"):
                pj.pop(x["supersedes"], None)
            pj[x["name"]] = yaml.safe_load(x["yaml"])
            (mdir / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
            info["written"].append(f"projection {x['name']}")
            wrote += 1
        for d in props.get("dynamics") or []:
            if d["key"] in done:
                continue
            if d.get("raw") is None:
                if d.get("waits"):
                    info["waiting"].append(f"{d['what']} {d.get('key')}: waits for {', '.join(d['waits'])}")
                elif d.get("unexpressed"):
                    info["unexpressed"].append(f"{d['what']} {d.get('key')}: {d['unexpressed']}")
                continue
            spec = mdl.load(mdir).spec
            try:
                es = imp.edits(spec, d["raw"]["edit"])
                new = ye.apply_together(es)
                old = {f: Path(f).read_text() for f in new}
                for f, text in new.items():
                    Path(f).write_text(text if text.endswith("\n") else text + "\n")
                errs = problems(mdir)
                if errs:
                    for f, text in old.items():
                        Path(f).write_text(text)
                    raise ValueError("; ".join(errs[:2]))
            except Exception as e:                          # noqa: BLE001  (a draft that cannot be written: said)
                info["refused"].append(f"{d['what']} {d['key']}: {type(e).__name__}: {str(e)[:200]}")
                done.add(d["key"])
                continue
            done.add(d["key"])
            info["written"].append(f"{d['what']} {d['key']}")
            if d["what"] == "loop" and d.get("block"):
                info["says"][d["block"]] = _says(d)
            wrote += 1
        if not wrote:
            break
        info["waiting"], info["unexpressed"] = [], []
    say(f"dynamics: search {info['search_s']} s, {len(info['written'])} written, {len(info['refused'])} refused")
    return info


# ---- a run

def problems(mdir: Path) -> list[str]:
    """The model's errors, in words (none: it compiles)."""
    from ergostat import model as mdl
    try:
        return [str(e) for e in mdl.load(mdir).problems if e.level == "error"]
    except mdl.ModelError as e:
        return [x.strip() for x in str(e).splitlines()[1:]] or [str(e)]


def _fn(spec: str):
    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def run(case: str, projections: str = "infer", dynamics: str = "infer", work: float = WORK, passes: int = 3,
        out: Path | None = None, streams: Path = STREAMS, seed: int = 0, log=None) -> dict:
    """One case replayed through the stages, its model written to ``out`` (a temporary folder when None), graded.
    ``{"case", "model", "parts", "detail", "info", "seconds"}``."""
    import yaml

    from ergostat import model as mdl
    say = log or (lambda *a: None)
    t_all = time.perf_counter()
    events, truth = case_inputs(case, streams)
    out = Path(out) if out else Path(tempfile.mkdtemp(prefix=f"fast-{case}-"))
    out.mkdir(parents=True, exist_ok=True)
    doc: dict = {"name": f"fast-{case}"}
    declared: list = []
    timing = {}
    t = time.perf_counter()
    if projections == "oracle":
        doc["projections"] = oracle_projections(events, truth)
        declared = sorted(doc["projections"])
    elif projections != "none":
        fn = infer_projections if projections == "infer" else _fn(projections)
        cands = fn(events)
        pj = {}
        for x in cands:
            pj[x["name"]] = yaml.safe_load(x["yaml"])
        doc["projections"] = pj
    timing["projections_s"] = round(time.perf_counter() - t, 2)
    if dynamics == "oracle":
        doc.update(oracle_dynamics(events, truth))
    (out / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    # (the candidates that break the model left out, one at a time, as methods._compile does)
    for _ in range(len(doc.get("projections") or {}) + 1):
        errs = problems(out)
        if not errs:
            break
        bad = next((n for n in (doc.get("projections") or {}) if f"projection {n}." in str(errs)
                    or f"projection {n}:" in str(errs) or f"items.{n}" in str(errs)), None)
        if bad is None:
            say(f"the model does not compile: {[str(e) for e in errs[:3]]}")
            break
        doc["projections"].pop(bad)
        say(f"projection {bad} left out: it breaks the model")
        (out / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    info: dict = {}
    t = time.perf_counter()
    if dynamics in ("infer", "oracle"):
        info = infer_dynamics(events, out, work=work, declared=declared, passes=passes, seed=seed, log=log)
    elif dynamics != "none":
        info = _fn(dynamics)(events, out, work, declared)
    timing["dynamics_s"] = round(time.perf_counter() - t, 2)
    (out / "says.json").write_text(json.dumps(info.get("says") or {}, indent=1))
    t = time.perf_counter()
    g = grade_model(case, out, events=events, truth=truth, says=info.get("says"))
    timing["grade_s"] = round(time.perf_counter() - t, 2)
    timing["total_s"] = round(time.perf_counter() - t_all, 2)
    res = {"case": case, "model": str(out), "stages": {"projections": projections, "dynamics": dynamics},
           "parts": g["parts"], "detail": g["detail"], "info": {k: v for k, v in info.items() if k != "says"},
           "seconds": timing, "events": len(events)}
    (out / "grade.json").write_text(json.dumps(res, indent=1, default=str))
    return res


def grade_model(case: str, model, events=None, truth=None, says=None, streams: Path = STREAMS,
                stream: Path | None = None) -> dict:
    import yaml
    if events is None or truth is None:
        ev, truth_ = case_inputs(case, streams) if stream is None else (load_events(stream), None)
        events = ev if events is None else events
        if truth is None:
            tf = streams / f"{case}.truth.json"
            truth = load_truth(tf) if tf.exists() else cs.CASES[case].truth(1.0, 1)
    mf = Path(model)
    mf = mf / "ergostat.yaml" if mf.is_dir() else mf
    doc = yaml.safe_load(mf.read_text()) or {}
    if says is None and (mf.parent / "says.json").exists():
        says = json.loads((mf.parent / "says.json").read_text())
    world = [e for e in events if not str(e.get("type") or "").startswith("ergostat.") and e.get("source") != "ergostat"]
    return pg.grade(doc, world, truth, says=says)


# ---- the CLI

def _one(args):
    case, kw = args
    try:
        return run(case, **kw)
    except Exception as e:                                  # noqa: BLE001  (one case's failure, said in its row)
        import traceback
        return {"case": case, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                "parts": {}, "seconds": {}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("cases", nargs="*")
    for p in (r, sub.add_parser("run"), sub.add_parser("grade"), sub.add_parser("table")):
        p.add_argument("--streams", type=Path, default=STREAMS)
    p_run, p_grade, p_tab = sub.choices["run"], sub.choices["grade"], sub.choices["table"]
    p_run.add_argument("case")
    p_tab.add_argument("cases", nargs="*")
    for p in (p_run, p_tab):
        p.add_argument("--projections", default="infer")
        p.add_argument("--dynamics", default="infer")
        p.add_argument("--work", type=float, default=WORK)
        p.add_argument("--passes", type=int, default=3)
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--out", type=Path, default=None)
        p.add_argument("--json", action="store_true")
    p_tab.add_argument("--jobs", type=int, default=4)
    p_grade.add_argument("case")
    p_grade.add_argument("model", type=Path)
    p_grade.add_argument("--says", type=Path, default=None)
    p_grade.add_argument("--stream", type=Path, default=None)
    p_grade.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "record":
        print(json.dumps(record(a.streams, a.cases or None), indent=1))
        return 0
    if a.cmd == "grade":
        says = json.loads(a.says.read_text()) if a.says else None
        g = grade_model(a.case, a.model, says=says, streams=a.streams, stream=a.stream)
        if a.json:
            print(json.dumps(g, indent=1, default=str))
        else:
            print(pg.table([(a.case, g["parts"])]))
            print(pg.LEGEND)
        return 0
    kw = {"projections": a.projections, "dynamics": a.dynamics, "work": a.work, "passes": a.passes,
          "streams": a.streams, "seed": a.seed}
    if a.cmd == "run":
        res = run(a.case, out=a.out, log=lambda *x: print(*x, file=sys.stderr), **kw)
        if a.json:
            print(json.dumps(res, indent=1, default=str))
        else:
            print(pg.table([(a.case, {**res["parts"], "s": res["seconds"]["total_s"]})], extra=(("s", "s"),)))
            print(f"model: {res['model']}  (grade.json beside it has the detail)")
        return 0
    names = a.cases or [c for c in cs.CASES]
    jobs = []
    for c in names:
        k = dict(kw)
        if a.out:
            k["out"] = a.out / c
        jobs.append((c, k))
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        res = list(ex.map(_one, jobs))
    if a.json:
        print(json.dumps(res, indent=1, default=str))
        return 0
    print(pg.table([(r["case"], {**r["parts"], "s": (r.get("seconds") or {}).get("total_s")}) for r in res],
                   extra=(("s", "s"),)))
    print(pg.LEGEND)
    for r in res:
        if r.get("error"):
            print(f"{r['case']}: {r['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
