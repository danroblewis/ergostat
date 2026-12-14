"""Fast replay: modelling run offline over a recorded stream, as fast as the CPU allows (no engine, no clock, no
judge's hold-out wait), then graded part by part (``parts.py``). An experiment's loop in seconds or minutes, not the
hour an engine replay takes; what it skips is said below, so a result here is checked on ``e2e.py run --replay``
before it is believed.

**The stages** (each swappable, each replaceable by the truth's own output: an oracle):

1. ``materializations``: modelling2's programs over the whole record in chunks (``methods.modelling2``'s loop: fold, key
   search, candidates, validation), the validated candidates compiled together into the model. ``oracle``: the true
   kinds written as materializations (key, states, end states, typed fields, relations), declared so the search never
   changes them. ``none``: the model as it is.
2. ``dynamics``: modelling3's structure finder (``library/run/modelling3.infer``): ``dyndraft.materializations``, the joint
   search (``dyninfer.search.improve``, ``--work`` units, seed fixed), its proposals; each found draft's edit written
   into the model (``improve.edits``, as the change pipeline writes a passed change), then the proposals asked again
   on the model so written, up to ``--passes`` times (a loop waiting for its stocks is drafted on the next pass, as
   the engine's next pass drafts it). ``oracle``: the true stocks and flows written first (oracle materializations
   needed), so only the loops are left to find. ``none``: stop after the materializations.

A stage is swapped with ``--materializations MODULE:FUNC`` (``FUNC(events) -> [{"name", "yaml"}]``: candidate materializations)
or ``--dynamics MODULE:FUNC`` (``FUNC(events, model_dir, work, declared) -> {"says": {BLOCK: {...}}}``, writing into
``model_dir/ergostat.yaml``), the module found on the path or beside this file.

**What it skips** (the engine's, not modelling's): the judge's hold-out and the change pipeline's shadow windows
(every draft is written as if it passed), modelling2's healer, drift and cleanup, the records drafts (counts of
families that are no objects), and the search's re-runs as the record grows (it sees the whole record once).

    uv run python fast.py record [--streams DIR]                     # every case's stream and truth, once
    uv run python fast.py run CASE [--materializations infer|oracle|M:F] [--dynamics infer|oracle|none|M:F]
                                   [--work 6000] [--passes 3] [--out DIR] [--streams DIR]
    uv run python fast.py grade CASE MODEL [--says FILE] [--stream FILE] [--json]
    uv run python fast.py table [CASE ...] [--materializations ...] [--dynamics ...] [--jobs N]  # run and grade, a table

CASE: ``farm``, ``aws``, ``dyn-workqueue`` ... (``cases.CASES``)."""

from __future__ import annotations

import argparse
import keyword
import importlib
import json
import os
import re
import subprocess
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

def record(streams: Path = STREAMS, only=None, src: Path | None = None, again: bool = True) -> dict:
    """Each spec's stream and truth (``only``: case specs, ``CASE[@SEED][+DECOY]``; default every case at seed 1),
    made again unless ``again`` is false."""
    out = {}
    for spec in (only or list(cs.CASES)):
        if again:
            for x in (streams / f"{spec}.jsonl", streams / f"{spec}.truth.json"):
                x.unlink(missing_ok=True)
        out[spec] = ensure(spec, streams, src) or {"events": sum(1 for _ in open(streams / f"{spec}.jsonl")),
                                                     "s": 0.0}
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
                    "source": r.get("source"), "item": r.get("item"), "causedby": None, "data": r.get("data") or {}})
    out.sort(key=lambda e: e["time"])
    for i, e in enumerate(out):
        e["seq"] = i + 1
    return out


# ---- a case spec: CASE[@SEED][+DECOY]

def parse(spec: str) -> tuple[str, int, str | None]:
    """``dyn-workqueue@2+sched`` -> (``dyn-workqueue``, 2, ``sched``): the case, the seed its stream is made with (1
    when not said) and the decoy injected into it (``decoys.KINDS``; none when not said)."""
    base, _, dec = spec.partition("+")
    base, _, seed = base.partition("@")
    return base, int(seed or 1), (dec or None)


def spec_of(base: str, seed: int = 1, decoy: str | None = None) -> str:
    return base + (f"@{seed}" if seed != 1 else "") + (f"+{decoy}" if decoy else "")


def ensure(spec: str, streams: Path = STREAMS, src: Path | None = None) -> dict | None:
    """The spec's stream and truth recorded into ``streams`` unless they are there (seed 1 with no decoy is the case's
    own name, as ``record`` writes it); None when they were."""
    import heldout as ho
    import worksimcase as ws
    f, t = streams / f"{spec}.jsonl", streams / f"{spec}.truth.json"
    if f.exists() and t.exists():
        return None
    base, seed, decoy = parse(spec)
    streams.mkdir(parents=True, exist_ok=True)
    tm = time.perf_counter()
    if ws.is_worksim(base):                         # (the work simulator's worlds: worksimcase.py)
        if decoy:
            raise SystemExit(f"{spec}: no decoys on a work-sim case (its world has its own)")
        return {**ws.record(spec, seed, f, src), "s": round(time.perf_counter() - tm, 2)}
    if ho.is_heldout(base):
        if decoy:
            raise SystemExit(f"{spec}: no decoys on a held-out case")
        out = ho.record(spec, seed, f, src)
        return {**out, "s": round(time.perf_counter() - tm, 2)}
    if base not in cs.CASES:
        raise SystemExit(f"{spec}: no such case ({', '.join(cs.CASES)}, {', '.join(ho.CASES)}, {', '.join(ws.CASES)})")
    case = cs.CASES[base]
    if decoy:
        import decoys as dc
        if case.kind == "aws":
            raise SystemExit(f"{spec}: decoys are injected into farm and the dyngen cases only")
        plain = spec_of(base, seed)
        ensure(plain, streams)
        lines = [json.loads(x) for x in open(streams / f"{plain}.jsonl")]
        with open(f, "w") as fh:
            for r in dc.make(lines, case, decoy, seed, load_truth(streams / f"{plain}.truth.json")):
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
        truth = dc.add_to_truth(load_truth(streams / f"{plain}.truth.json"), decoy)
        t.write_text(json.dumps(dump_truth(truth), default=str))
    else:
        if case.kind == "dyn":
            import dyngen
            with open(f, "w") as fh:
                subprocess.run([sys.executable, str(HERE / "dynstream.py"), case.dyn, "--recording", "--seed",
                                str(seed), "--events", str(case.events), "--start", f"{dyngen.T0:.3f}"], stdout=fh,
                               check=True)
        else:
            case.recording(f, FARM_MIN if case.kind == "farm" else AWS_MIN, seed, 0.0)
        t.write_text(json.dumps(dump_truth(case.truth(1.0, seed)), default=str))
    return {"events": sum(1 for _ in open(f)), "s": round(time.perf_counter() - tm, 2)}


def case_inputs(case: str, streams: Path = STREAMS) -> tuple[list[dict], dict]:
    f, t = streams / f"{case}.jsonl", streams / f"{case}.truth.json"
    if not f.exists() or not t.exists():
        if parse(case)[0].startswith(("held-ocel", "held-github", "work-calendar")):
            raise SystemExit(f"{f} not recorded: `fast.py record {case} --from PATH` first (heldout.py)")
        ensure(case, streams)
    return load_events(f), load_truth(t)


# ---- stage 1: materializations

def infer_materializations(events: list[dict], chunk: int = 5000, fitness: float = 0.95) -> list[dict]:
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
    ok = {i: x for i, x in cands.items() if x["state"] in ("validated", "written") and x.get("yaml")}
    if os.environ.get("FAST_RELATIONS", "1") != "0":
        # (each one's links to the others validated with it, as relations: what modelling2 drafts once the other is
        #  written, ``draft.related``; the fast replay writes them all at once)
        from ergostat.numbers.projinfer import draft as dr
        names = {x["name"] for x in ok.values()} | set(ok)
        for x in ok.values():
            ls = [{**l, "to": ok[l["to"]]["name"] if l["to"] in ok else l["to"]} for l in x.get("links") or []
                  if l.get("to") in names]
            if ls:
                try:
                    x["yaml"] = dr.related(x["yaml"], ls)
                except Exception:                           # noqa: BLE001  (a relation that cannot be said: left out)
                    pass
    return [{"name": x["name"], "yaml": x["yaml"]} for x in ok.values()]


def prune_relations(doc: dict) -> list[str]:
    """A relation naming a materialization the model does not have (left out, or superseded) taken out, so one missing
    materialization never breaks the model; what was taken out, in words."""
    pj = doc.get("materializations") or {}
    gone = []
    for n, x in pj.items():
        rel = (x or {}).get("relations") if isinstance(x, dict) else None
        if not isinstance(rel, dict):
            continue
        for f, v in list(rel.items()):
            to = v.get("materialization") if isinstance(v, dict) else v
            if isinstance(to, str) and to not in pj:
                rel.pop(f)
                gone.append(f"{n}.{f} -> {to}")
        if not rel:
            x.pop("relations", None)
    return gone


def pname(kind: str) -> str:
    """A true kind's name as a materialization's (dyngen's ``workqueue:item`` is ``item``)."""
    return re.sub(r"[^a-z0-9-]+", "-", kind.split(":")[-1].lower()).strip("-") or "kind"


def oracle_materializations(events: list[dict], truth: dict) -> dict:
    """The true kinds as materializations (a YAML-ready dict): each family that moves a kind a handler, keyed by the data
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
            h = {"when": f"source == '{src}' and type == '{typ}'",
                 pn: "key" if fx["key"] == pg.ITEM else f"data.{fx['key']}",
                 "state": f"set('{fx['state']}')"}
            for e in events:
                if e["source"] == src and e["type"] == typ:
                    for f in (e.get("data") or {}):
                        if f != fx["key"] and f in k["fields"] and re.match(r"^[a-z][a-z0-9_]*$", f) and f != pn \
                                and f != "state" and not keyword.iskeyword(f):   # (work-pr's request ``from``)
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
    """The true object stocks and flows on the oracle materializations (``{"stocks": {...}, "flows": {...}}``)."""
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
                     "sensor": {"materialization": pname(of["type"]), "state": of["state"]}}
    for f, (kind, a, z) in pg.true_flows(truth, kinds).items():
        x = truth["flows"][f]
        if z is None:
            continue
        n = re.sub(r"[^a-z0-9-]+", "-", f.lower()).strip("-")
        sen = {"materialization": pname(kind), "entering": z, "over": "1h"}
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


def claims_of(m: dict) -> list[dict]:
    """The structure finder's loops before any is drafted (claim level): ``[{decides, sensor, sign, lag_s,
    every_s}]``."""
    return [{"decides": lp.get("decides"), "sensor": lp.get("sensor"), "sign": lp.get("sign"),
             "lag_s": lp.get("lag_s"), "every_s": lp.get("period_s"), "name": lp.get("name")}
            for lp in (m.get("loops") or {}).values() if isinstance(lp, dict)]


def dump_model(m: dict, path: Path) -> None:
    """The structure finder's model (before drafting) pickled for an offline re-judge (``rejudge.py``); what cannot
    be pickled (a function) left out."""
    import pickle
    path.parent.mkdir(parents=True, exist_ok=True)
    keep = {}
    for k, v in m.items():
        try:
            pickle.dumps(v)
            keep[k] = v
        except Exception:                                  # noqa: BLE001  (a predictor, a context: not judged)
            pass
    path.write_bytes(pickle.dumps(keep))


def infer_dynamics(events: list[dict], mdir: Path, work: float = WORK, declared=(), passes: int = 3,
                   seed: int = 0, log=None, most: int = MOST, dump: Path | None = None, hook=None,
                   shapes: bool = True) -> dict:
    """``hook(m, events, spec, info)``: called on the finder's model before anything is drafted (a step between the
    finder and the writer, as ``ailabel_stage`` adds one). ``shapes``: the per-object loop shapes drafted after, as
    modelling3's pass drafts them beside the search's (``shapes_stage.write``)."""
    import yaml

    from ergostat import model as mdl
    from ergostat.numbers import dyndraft as dd
    from ergostat.numbers import improve as imp
    from ergostat.numbers import yamledit as ye
    from ergostat.numbers.dyninfer import search
    say = log or (lambda *a: None)
    spec = mdl.load(mdir).spec
    every = events
    events = events[-int(most):] if most else events     # (the newest, as modelling3's dynamics-events keeps them)
    projs = dd.materializations(spec, events, every=True)
    t0, t1 = float(events[0]["time"]), float(events[-1]["time"])
    cut = t0 + (1 - dd.HOLD_OUT) * (t1 - t0)
    t = time.perf_counter()
    m = search.improve(events, projs, cut, work=work, budget_s=600.0, declared=list(declared), sayable=True,
                       apart=set(), seed=seed)
    sr = m.get("search") or {}
    info = {"search_s": round(time.perf_counter() - t, 2), "saved": sr.get("saved"), "work": sr.get("work"),
            "written": [], "refused": [], "waiting": [], "unexpressed": [], "says": {}, "claims": claims_of(m)}
    if dump is not None:
        dump_model(m, Path(dump))
    if hook is not None:
        hook(m, events, mdl.load(mdir).spec, info)
    done: set = set()
    for _ in range(max(1, passes)):
        spec = mdl.load(mdir).spec
        props = search.proposals(m, spec)
        wrote = 0
        for x in props.get("materializations") or []:
            k = ("materialization", x["name"])
            if k in done:
                continue
            done.add(k)
            doc = yaml.safe_load((mdir / "ergostat.yaml").read_text()) or {}
            pj = doc.setdefault("materializations", {})
            if x.get("supersedes"):
                pj.pop(x["supersedes"], None)
            pj[x["name"]] = yaml.safe_load(x["yaml"])
            prune_relations(doc)
            (mdir / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
            info["written"].append(f"materialization {x['name']}")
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
    if shapes:
        import shapes_stage
        from ergostat.library.run.modelling3 import SHAPES_MOST
        info = shapes_stage.write(every[-SHAPES_MOST:], mdir, info)     # (as modelling3's pass reads them)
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


def run(case: str, materializations: str = "infer", dynamics: str = "infer", work: float = WORK, passes: int = 3,
        out: Path | None = None, streams: Path = STREAMS, seed: int = 0, log=None, dump: Path | None = None) -> dict:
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
    if materializations == "oracle":
        doc["materializations"] = oracle_materializations(events, truth)
        declared = sorted(doc["materializations"])
    elif materializations.startswith("from:"):          # (another run's materializations, as they were: one stage reused)
        src = Path(materializations[5:])
        src = src / "ergostat.yaml" if src.is_dir() else src
        doc["materializations"] = (yaml.safe_load(src.read_text()) or {}).get("materializations") or {}
    elif materializations != "none":
        fn = infer_materializations if materializations == "infer" else _fn(materializations)
        cands = fn(events)
        pj = {}
        for x in cands:
            pj[x["name"]] = yaml.safe_load(x["yaml"])
        doc["materializations"] = pj
    prune_relations(doc)
    timing["materializations_s"] = round(time.perf_counter() - t, 2)
    if dynamics == "oracle":
        doc.update(oracle_dynamics(events, truth))
    (out / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    # (the candidates that break the model left out, one at a time, as methods._compile does)
    for _ in range(len(doc.get("materializations") or {}) + 1):
        errs = problems(out)
        if not errs:
            break
        bad = next((n for n in (doc.get("materializations") or {}) if f"materialization {n}." in str(errs)
                    or f"materialization {n}:" in str(errs) or f"items.{n}" in str(errs)), None)
        if bad is None:
            say(f"the model does not compile: {[str(e) for e in errs[:3]]}")
            break
        doc["materializations"].pop(bad)
        prune_relations(doc)
        say(f"materialization {bad} left out: it breaks the model")
        (out / "ergostat.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
    info: dict = {}
    t = time.perf_counter()
    if dynamics in ("infer", "oracle"):
        info = infer_dynamics(events, out, work=work, declared=declared, passes=passes, seed=seed, log=log,
                              dump=(Path(dump) / f"{case}.pk") if dump else None)
    elif dynamics != "none":
        info = _fn(dynamics)(events, out, work, declared)
    timing["dynamics_s"] = round(time.perf_counter() - t, 2)
    (out / "says.json").write_text(json.dumps(info.get("says") or {}, indent=1))
    t = time.perf_counter()
    g = grade_model(case, out, events=events, truth=truth, says=info.get("says"))
    cl = pg.claim_counts(info.get("claims") or [], truth, float(truth.get("time_scale") or 1.0)) \
        if "claims" in info else None
    timing["grade_s"] = round(time.perf_counter() - t, 2)
    timing["total_s"] = round(time.perf_counter() - t_all, 2)
    res = {"case": case, "model": str(out), "stages": {"materializations": materializations, "dynamics": dynamics},
           "parts": g["parts"], "detail": g["detail"], "info": {k: v for k, v in info.items() if k != "says"},
           "claims": cl, "seconds": timing, "events": len(events)}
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
            truth = load_truth(tf) if tf.exists() else cs.CASES[parse(case)[0]].truth(1.0, parse(case)[1])
    mf = Path(model)
    mf = mf / "ergostat.yaml" if mf.is_dir() else mf
    doc = yaml.safe_load(mf.read_text()) or {}
    if says is None and (mf.parent / "says.json").exists():
        says = json.loads((mf.parent / "says.json").read_text())
    world = [e for e in events if not str(e.get("type") or "").startswith("ergostat.") and e.get("source") != "ergostat"]
    return pg.grade(doc, world, truth, says=says)


# ---- the table's extra columns: claim level, decoys, time

EXTRA = (("dcy", "dcy"), ("cl", "cl"), ("clT", "clT"), ("clD", "clD"), ("clR", "clR"), ("clP", "clP"), ("s", "s"))
EXTRA_LEGEND = ("dcy: drafted loops deciding a decoy; cl: the finder's loops before drafting (claims), clT/clD: of them "
                "true / on a decoy, clR/clP: claim-level recall / precision; s: seconds (replay + grade). A case run "
                "over several seeds: its mean and spread below its runs.")


def row_of(r: dict) -> tuple[str, dict]:
    ps = dict(r.get("parts") or {})
    lp = ((r.get("detail") or {}).get("loops") or {})
    ps["dcy"] = len(lp.get("decoy") or []) if lp.get("found") is not None or lp.get("decoy") else None
    c = r.get("claims") or {}
    ps.update({"cl": c.get("claims"), "clT": c.get("true"), "clD": c.get("decoy"), "clR": c.get("R"),
               "clP": c.get("P"), "s": (r.get("seconds") or {}).get("total_s")})
    return r["case"], ps


def results_table(res: list[dict]) -> str:
    rows = [row_of(r) for r in res if not r.get("error")]
    keys = tuple(pg.PARTS) + tuple(k for _, k in EXTRA)
    summ = pg.summarise([(parse(lab)[0] + (f"+{parse(lab)[2]}" if parse(lab)[2] else ""), ps) for lab, ps in rows],
                        keys=keys)
    return pg.table(rows + summ, extra=EXTRA)


# ---- the CLI

def _one(args):
    case, kw = args
    try:
        return run(case, **kw)
    except Exception as e:                                  # noqa: BLE001  (one case's failure, said in its row)
        import traceback
        return {"case": case, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                "parts": {}, "seconds": {}}


def expand(names: list[str], seeds: list[int], decoys: list[str | None], heldout: bool) -> list[str]:
    """The table's case specs: each case (default: the tuning cases, every case but the held-out ones; ``heldout``:
    the held-out ones only) at each seed, with no decoy and each decoy (aws and held-out cases take none)."""
    import heldout as ho
    if not names:
        names = list(ho.CASES[:3]) + list(ho.NODEC) if heldout else [c for c in cs.CASES if c != "aws-two-spike"]
    out = []
    for n in names:
        if "@" in n or "+" in n:
            out.append(n)
            continue
        import worksimcase as ws
        flat = ho.is_heldout(n) or ws.is_worksim(n) or cs.CASES[n].kind == "aws"
        for sd in seeds:
            for dc in decoys:
                if dc and flat:
                    continue
                out.append(spec_of(n, sd, dc))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("cases", nargs="*")
    r.add_argument("--from", dest="src", type=Path, default=None, help="a held-out case's public record (heldout.py)")
    for p in (r, sub.add_parser("run"), sub.add_parser("grade"), sub.add_parser("table")):
        p.add_argument("--streams", type=Path, default=STREAMS)
    p_run, p_grade, p_tab = sub.choices["run"], sub.choices["grade"], sub.choices["table"]
    p_run.add_argument("case")
    p_tab.add_argument("cases", nargs="*")
    for p in (r, p_tab):
        p.add_argument("--seeds", default="1", help="the seeds each case's stream is made with: 1,2,3")
        p.add_argument("--decoys", default="", help="decoy streams too: sched,ar,ff; held-out kinds stale,burst,mirror (decoys.py)")
        p.add_argument("--heldout", action="store_true", help="the held-out cases (never tune on them: heldout.py)")
    for p in (p_run, p_tab):
        p.add_argument("--materializations", default="infer")
        p.add_argument("--dynamics", default="infer")
        p.add_argument("--work", type=float, default=WORK)
        p.add_argument("--passes", type=int, default=3)
        p.add_argument("--seed", type=int, default=0, help="the search's seed (not the stream's: CASE@SEED)")
        p.add_argument("--out", type=Path, default=None)
        p.add_argument("--dump", type=Path, default=None, help="each finder's model before drafting, for rejudge.py")
        p.add_argument("--json", action="store_true")
    p_tab.add_argument("--jobs", type=int, default=4)
    p_grade.add_argument("case")
    p_grade.add_argument("model", type=Path)
    p_grade.add_argument("--says", type=Path, default=None)
    p_grade.add_argument("--stream", type=Path, default=None)
    p_grade.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd in ("record", "table"):
        seeds = [int(x) for x in str(a.seeds).split(",") if x.strip()]
        decoys = [None] + [x.strip() for x in str(a.decoys).split(",") if x.strip()]
    if a.cmd == "record":
        specs = expand(a.cases, seeds, decoys, a.heldout) if (a.cases or a.heldout or len(seeds) > 1
                                                              or len(decoys) > 1) else None
        print(json.dumps(record(a.streams, specs, a.src), indent=1))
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
    kw = {"materializations": a.materializations, "dynamics": a.dynamics, "work": a.work, "passes": a.passes,
          "streams": a.streams, "seed": a.seed, "dump": a.dump}
    if a.cmd == "run":
        res = run(a.case, out=a.out, log=lambda *x: print(*x, file=sys.stderr), **kw)
        if a.json:
            print(json.dumps(res, indent=1, default=str))
        else:
            print(results_table([res]))
            print(f"model: {res['model']}  (grade.json beside it has the detail)")
        return 0
    names = expand(a.cases, seeds, decoys, a.heldout)
    for c in names:                                         # (recorded once, here, before the runs share them)
        if not parse(c)[0].startswith(("held-ocel", "held-github", "work-calendar")):
            ensure(c, a.streams)
    jobs = []
    for c in names:
        k = dict(kw)
        if a.out:
            k["out"] = a.out / c
        jobs.append((c, k))
    t = time.perf_counter()
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        res = list(ex.map(_one, jobs))
    if a.json:
        print(json.dumps(res, indent=1, default=str))
        return 0
    import heldout as ho
    if any(ho.is_heldout(c) for c in names):
        print("HELD OUT: read once, after a change is accepted on the tuning cases; never tune on these.")
    print(results_table(res))
    print(pg.LEGEND)
    print(EXTRA_LEGEND)
    print(f"wall {time.perf_counter() - t:.0f} s for {len(names)} runs, {a.jobs} at once")
    for r in res:
        if r.get("error"):
            print(f"{r['case']}: {r['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
