"""The end-to-end scorer: what a finished run WROTE into its model, held against the case's truth, and how it got
there. One row per run (``score_run``), and the table (``table``). Standard library and ergostat's own compiler (to
fold the record through the model's projections) only.

**What was written** is what the model's file carries marked ``inferred: ergostat.model-change/ID`` (a projection: the
comment modelling2 writes above it), not what was found or proposed:

- a **stock** sensed by a projection's state (``sensor: {projection, state}``): its level over the run is the record
  folded through that projection (ergostat's own fold), the objects in that state; a **flow** with a projection
  sensor (``entering``, ``from``): the objects' moves into that state;
- a **records** part (``cumulative: true``, or PromQL over ``ergostat_events_total``): a family counted, which no truth
  names; counted apart (``records``), never a stock to match;
- a **loop**: an inferred ``external`` block: its sensor (``identify.input``), its goal's setpoint (``hold``; or the
  outer loop whose block sets the goal: a cascade), what it acts on (``out``), its sign (the valve's ``driven-by``:
  ``-stock.S`` is -1), its lag (the structure item's), its rung (its agent's ``kind``).

They are scored as ``dynscore.score`` scores a method's dynamics (names never compared: series on the truth's grid,
laid on the run's own record by ``truth.on_record``), plus each matched loop's setpoint error. aws-sim's truth has no
series: its loops are matched by behaviour (the event types that show the controller, its period and lag).

**Timeline** (minutes from the run's first world event): each projection, stock, flow and loop written (its change's
``accepted``), each loop found, proposed, judged (the judge's first verdict on its change) and written.

**Friction**: the model changes made, and of them refused, failed, superseded, inconclusive, regressed, dismissed
and reverted, with their commonest reasons; and the structure items turned down or left unexpressed.

**Coverage**: the share of the world's events, in each tenth of the run, that no projection written by the time each
arrived reads (and no records part written by then counts): ``unexplained_end`` the last tenth.

**Cost**: the modelling template's block runs (not the model's own blocks: its collectors, its roles), their seconds,
and the engine's CPU (the runner's measure: the engine and what it ran, all of it) per simulated hour.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

import dynscore
import parts as pg
import record as rc
import truth as tr

MC_ID = re.compile(r"ergostat\.model-change/([0-9a-z]+)")
FAMILY = re.compile(r'source="([^"]+)",\s*type="([^"]+)"')
BINS = 100
VERDICTS = ("passed", "failed", "inconclusive")


def _num(v):
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


def _change(x) -> str | None:
    m = MC_ID.search(str((x or {}).get("inferred") or "")) if isinstance(x, dict) else None
    return m.group(1) if m else None


def _sensor(x: dict) -> dict:
    s = x.get("sensor")
    if isinstance(s, dict):
        return s
    ss = x.get("sensors")
    if isinstance(ss, dict) and ss:
        v = next(iter(ss.values()))
        return v if isinstance(v, dict) else {}
    return {}


def _promql(x: dict) -> str:
    q = (_sensor(x).get("query") or {})
    return str(q.get("promql") or "") if isinstance(q, dict) else ""


def _states(v) -> list[str]:
    return [str(s) for s in (v if isinstance(v, list) else [v])] if v is not None else []


def _hold(h) -> float | None:
    m = re.search(r"-?\d+(?:\.\d+)?", str(h or ""))
    return float(m.group(0)) if m else None


# ---- what the run wrote

def written(run: rc.Run) -> dict:
    """The model's inferred parts, as ``dynscore`` reads a method's dynamics, with what each came from."""
    doc = run.doc
    stocks, flows, blocks = run.section("stocks"), run.section("flows"), run.section("blocks")
    goals, agents = run.section("goals"), run.section("agents")
    folded: dict[str, dict] = {}

    def fold(proj: str):
        if proj not in folded:
            try:
                kind = run.spec().items[proj]
            except Exception:                          # noqa: BLE001  (a projection the model cannot compile)
                folded[proj] = {}
                return folded[proj]
            from ergostat.spec import workbench as wb
            evs = [e for e in run.world() if kind.reads(e)]
            items, *_ = wb.fold_all(kind, evs, history=False)
            folded[proj] = items
        return folded[proj]

    got_stocks, records, other, change_of = {}, {}, {}, {}
    for n, x in stocks.items():
        cid = _change(x)
        if not cid:
            continue
        change_of[f"stock.{n}"] = cid
        s = _sensor(x)
        if x.get("cumulative") or "ergostat_events_total" in _promql(x):
            records[f"stock.{n}"] = FAMILY.findall(_promql(x))
            continue
        if s.get("projection") and s.get("state") is not None:
            sts = set(_states(s["state"]))
            pts = []
            for it in fold(s["projection"]).values():
                for m in it.moves:
                    if m.get("to") in sts and m.get("from") not in sts:
                        pts.append((m["time"], 1))
                    elif m.get("from") in sts and m.get("to") not in sts:
                        pts.append((m["time"], -1))
            pts.sort()
            lv, acc = [], 0
            for t, d in pts:
                acc += d
                lv.append([t, acc])
            t0 = run.first_time()
            got_stocks[n] = {"levels": ([[t0, 0]] if t0 is not None else []) + lv, "projection": s["projection"],
                             "state": sorted(sts), "change": cid}
        else:
            other[f"stock.{n}"] = "no series here (a SQL quantity or another sensor)"
    got_flows = {}
    for n, x in flows.items():
        cid = _change(x)
        if not cid:
            continue
        change_of[f"flow.{n}"] = cid
        if "ergostat_events_total" in _promql(x):
            records[f"flow.{n}"] = FAMILY.findall(_promql(x))
            continue
        s = _sensor(x)
        moves = []
        if s.get("projection") and s.get("entering") is not None:
            into = set(_states(s["entering"]))
            frm = s.get("from")
            outside = frm == "outside"
            src = set(_states(frm)) if frm not in (None, "outside") else None
            for it in fold(s["projection"]).values():
                for m in it.moves:
                    if m.get("to") in into and m.get("from") not in into and \
                            (src is None or m.get("from") in src) and (not outside or m.get("from") is None):
                        moves.append([m["time"], 1.0])
        got_flows[n] = {"from": x.get("from"), "to": x.get("to"), "moves": moves, "change": cid,
                        "driven-by": x.get("driven-by")}
    for n, x in run.section("auxiliaries").items():
        cid = _change(x)
        if cid:
            change_of[f"auxiliary.{n}"] = cid
            if "ergostat_events_total" in _promql(x) or FAMILY.findall(_promql(x)):
                records[f"auxiliary.{n}"] = FAMILY.findall(_promql(x))
    structures = run.folds(rc.ST)
    by_block = {}
    for sid, x in structures.items():
        b = x["data"].get("block")
        if x["data"].get("what") == "loop" and b:
            by_block.setdefault(b, []).append(sid)
    ext = {n: x for n, x in blocks.items() if isinstance(x, dict) and x.get("type") == "external" and _change(x)}
    sets_goal = {}
    for n, x in ext.items():
        for o in _states(x.get("out")):
            if o.startswith("goal."):
                sets_goal[o[5:]] = n
    loops = {}
    for n, x in ext.items():
        change_of[f"block.{n}"] = _change(x)
        ins = [i[5:] for i in _states(x.get("in")) if i.startswith("goal.")]
        g = goals.get(ins[0]) if ins else None
        ident = x.get("identify") if isinstance(x.get("identify"), dict) else {}
        sensor = str(ident.get("input") or "")
        sensor = sensor[6:] if sensor.startswith("stock.") else (g or {}).get("stock")
        setpoint = {"loop": sets_goal[ins[0]]} if ins and ins[0] in sets_goal else _hold((g or {}).get("hold"))
        acts = []
        for o in _states(x.get("out")):
            if o.startswith("flow."):
                acts.append("flow:" + o[5:])
            elif o.startswith("goal."):
                inner = [b for b, y in ext.items() if f"goal.{o[5:]}" in _states(y.get("in"))]
                acts += [f"loop:{b}" for b in inner]
            elif o.startswith("stock."):
                acts.append(o[6:])
        sign = None
        for a in acts:
            if a.startswith("flow:"):
                db = " ".join(_states((flows.get(a[5:]) or {}).get("driven-by")))
                m = re.search(r"([+-]?)\s*stock\." + re.escape(str(sensor)) + r"\b", db)
                if m:
                    sign = -1 if m.group(1) == "-" else +1
                    if (flows.get(a[5:]) or {}).get("from") == sensor:
                        sign = -sign            # (a flow out of what it senses, more the more there is: balancing)
                    if (flows.get(a[5:]) or {}).get("to") == sensor:
                        break                   # (a flow into it says the loop's sign as it is)
        says = " ".join(structures[s]["data"].get("says") or "" for s in by_block.get(n, [])[-1:])
        if sign is None:
            m = re.search(r"sign ([+-]1)", says)
            sign = int(m.group(1)) if m else None
        lag = re.search(r"lag (\d+(?:\.\d+)?)s", says)
        every = re.search(r"every (\d+(?:\.\d+)?)s", says)
        loops[n] = {"sensor": sensor, "setpoint": setpoint, "acts_on": acts, "sign": sign,
                    "lag_s": float(lag.group(1)) if lag else None, "every_s": float(every.group(1)) if every else None,
                    "rung": (agents.get(x.get("agent")) or {}).get("kind"), "goal": ins[0] if ins else None,
                    "change": _change(x), "structure": by_block.get(n, []),
                    "decides": next((structures[s]["data"].get("decides") for s in by_block.get(n, [])), None)}
    projections = run.projection_changes()
    return {"stocks": got_stocks, "flows": got_flows, "loops": loops, "records": records, "other": other,
            "projections": projections, "change_of": change_of}


# ---- aws: loops by behaviour

def _kind(decides: str) -> str:
    """The kind of record a loop decides by, as one word: its projection's kind (``event-2.replica-set`` -> replicaset)."""
    return re.sub(r"[^a-z0-9]", "", (decides.split("/") + ["", ""])[2].rpartition(".")[2].lower())


def _behaves(truth: dict, name: str, decides: str) -> bool:
    """Whether a loop deciding by ``decides`` (source/type[/projection.kind]) is about the true loop ``name``: the kind
    of record it decides by named in what that loop acts by; else, when no true loop names that kind, its type among the
    event types that show the true loop (a type seven loops share, k8s.watch, says none of them apart)."""
    y = truth["loops"][name]
    kind = _kind(decides)
    if kind and any(kind in (x.get("acts_words") or []) for x in truth["loops"].values()):
        return kind in (y.get("acts_words") or [])
    return (decides.split("/") + [""])[1] in (y.get("shows") or [])


def match_loops_by_behaviour(truth: dict, got: dict, ts: float) -> dict:
    """aws-sim's loops (no series): a written loop matches a true one when the event types that show the true
    controller include its decisions' type; among those, one whose period and lag agree counts first."""
    pairs = []
    for n, x in got["loops"].items():
        dec = str(x.get("decides") or "")
        typ = (dec.split("/") + [""])[1]               # (source/type, or source/type/projection.kind)
        # (the kind of record it decides by, its projection's kind: event-2.replica-set -> replicaset; a type that seven
        #  true loops share, k8s.watch, tells them apart only by it)
        kind = _kind(dec)
        for l, y in truth["loops"].items():
            if typ and typ in (y.get("shows") or []):
                s = 1.0
                if kind and kind in (y.get("acts_words") or []):
                    s += 3.0
                if y.get("every_s") and x.get("every_s"):
                    s += 1.0 if abs(math.log(x["every_s"] / (y["every_s"] * ts))) <= math.log(2) else 0.0
                if pg.lag_ranges(y) and x.get("lag_s"):
                    s += 1.0 if pg.lag_in_range(x["lag_s"], y, ts) else 0.0
                pairs.append((s, n, l))
    m = dynscore._greedy(pairs)
    return {a: b for a, (b, _) in m.items()}


# ---- timeline, friction, coverage, cost

def _accepted(mc: dict) -> dict[str, float]:
    out = {}
    for cid, x in mc.items():
        for t, st, _d in x["steps"]:
            if st == "accepted":
                out.setdefault(cid, t)
    return out


def projection_times(run: rc.Run, accepted: dict) -> dict[str, float]:
    """When each inferred projection was first written: the earliest pipeline change that wrote it (its
    ``projections.added``), else the change its comment names (a heal or a merge rewrites the comment, never the
    first writing)."""
    first: dict[str, float] = {}
    for x in run.folds(rc.PC).values():
        for t, st, d in x["steps"]:
            if st == "written":
                for n in ((d.get("projections") or {}).get("added") or []):
                    first[n] = min(first.get(n, math.inf), t)
    out = {}
    for n, cid in run.projection_changes().items():
        out[n] = min(first.get(n, math.inf), accepted.get(cid, math.inf))
    return out


def _verdict(mc: dict, cid: str | None) -> tuple:
    x = mc.get(cid or "")
    if not x:
        return None, None, None
    for t, st, d in x["steps"]:
        if st in VERDICTS:
            v = d.get("verdict") or {}
            return t, st, str(v.get("why") or "")[:300]
    return None, None, None


def friction(run: rc.Run, mc: dict) -> dict:
    states = Counter()
    events = Counter()
    reasons: dict[str, Counter] = {}
    for cid, x in mc.items():
        if x["state"]:
            states[x["state"]] += 1
        for _t, st, d in x["steps"]:
            events[st] += 1
            if st in ("refused", "failed", "superseded", "inconclusive", "regressed", "dismissed"):
                why = str((d.get("verdict") or {}).get("why") or d.get("why") or "")
                reasons.setdefault(st, Counter())[_reason(why)] += 1
    pc = run.folds(rc.PC)
    reverted = sum(1 for x in pc.values() for _t, st, _d in x["steps"] if st == "reverted")
    st_items = run.folds(rc.ST)
    turned = Counter()
    for x in st_items.values():
        if x["state"] in ("turned-down", "unexpressed"):
            turned[f"{x['state']}: {_reason(str(x['data'].get('why') or ''))}"] += 1
    return {"made": len(mc), "final": dict(states), "refused": events["refused"], "failed": events["failed"],
            "superseded": events["superseded"], "inconclusive": events["inconclusive"],
            "regressed": events["regressed"], "dismissed": events["dismissed"], "reverted": reverted,
            "accepted": events["accepted"],
            "reasons": {k: v.most_common(4) for k, v in reasons.items()},
            "structures": dict(Counter(x["state"] for x in st_items.values())),
            "structure_reasons": turned.most_common(6)}


def _reason(why: str) -> str:
    w = re.sub(r"ergostat\.[a-z-]+/[0-9a-z]+", "ID", why)
    w = re.sub(r"\d+(?:\.\d+)?", "N", w)
    cut = min([i for i in (w.find(": "), w.find("; ")) if i > 15] or [len(w)])
    return w[:min(cut, 90)].strip()


def coverage(run: rc.Run, accepted: dict, t0: float, t1: float, parts: int = 10) -> dict:
    """The share of the world's events, in each tenth of the run, that no projection written by the time it arrived
    reads and no records part written by then counts (``curve``: [minutes at the tenth's end, share]); and the share
    the final model leaves unexplained over the whole record."""
    world = run.world()
    if not world or t1 <= t0:
        return {"unexplained_end": None, "curve": []}
    spec = run.spec()
    proj_change = run.projection_changes()
    ptimes = projection_times(run, accepted)
    projs = []
    for name in run.section("projections"):
        kind = spec.items.get(name) if hasattr(spec.items, "get") else None
        if kind is None:
            continue
        cid = proj_change.get(name)
        since = ptimes.get(name, math.inf) if cid else -math.inf          # (declared: from the start)
        projs.append((since, kind))
    fams: dict[tuple, float] = {}
    for sec in ("stocks", "flows", "auxiliaries"):
        for _n, x in run.section(sec).items():
            if not isinstance(x, dict):
                continue
            cid = _change(x)
            since = accepted.get(cid, math.inf) if cid else -math.inf
            for f in FAMILY.findall(_promql(x)):
                fams[f] = min(fams.get(f, math.inf), since)
    reads_memo: dict = {}

    def when(e):
        best = fams.get((e.get("source"), e.get("type")), math.inf)
        for since, kind in projs:
            if since >= best:
                continue
            key = (id(kind), e["id"])
            if key not in reads_memo:
                try:
                    reads_memo[key] = bool(kind.reads(e) and kind.kind_of(e) is not None)
                except Exception:                      # noqa: BLE001
                    reads_memo[key] = False
            if reads_memo[key]:
                best = since
        return best
    explained_at = [(e["time"], when(e)) for e in world]
    step = (t1 - t0) / parts
    curve = []
    for k in range(parts):
        a, b = t0 + k * step, t0 + (k + 1) * step
        xs = [(t, w) for t, w in explained_at if a <= t < b or (k == parts - 1 and t == b)]
        if xs:
            curve.append([round((b - t0) / 60, 1), round(sum(1 for t, w in xs if w > t) / len(xs), 4)])
    final = round(sum(1 for _t, w in explained_at if w == math.inf) / len(explained_at), 4)
    return {"unexplained_end": curve[-1][1] if curve else None, "unexplained_final_model": final, "curve": curve}


def cost(run: rc.Run, meta: dict, span_s: float) -> dict:
    sim_h = span_s * float(meta.get("speed") or 1.0) / 3600.0
    mine = set(run.section("blocks"))                 # (the model's own blocks: its collectors, its roles)
    ran = [e for e in run.events if e["type"] == "agent.ran" and e.get("source") == "ergostat"
           and e.get("item") not in mine]
    secs = sum(float((e.get("data") or {}).get("seconds") or 0) for e in ran)
    cpu = _num(meta.get("cpu_s"))
    wall_sim_h = sim_h if meta.get("mode") == "replay" else \
        (float(meta.get("wall_s") or span_s)) * float(meta.get("speed") or 1.0) / 3600.0    # (a replay: its record)
    return {"sim_hours": round(sim_h, 3), "block_runs": len(ran),
            "runs_per_sim_h": round(len(ran) / sim_h, 1) if sim_h > 0 else None,
            "run_s_per_sim_h": round(secs / sim_h, 1) if sim_h > 0 else None,
            "cpu_s": cpu, "cpu_s_per_sim_h": round(cpu / wall_sim_h, 1) if cpu is not None and wall_sim_h > 0 else None}


# ---- the run, scored

def score_run(home: Path, model: Path, meta: dict, label: str | None = None, case=None, truth: dict | None = None,
              bins: int = BINS) -> dict:
    """One finished run scored: the row (see the module's words); ``case`` (a ``cases.Case``) and ``truth`` (the common
    form) given, or taken from ``meta["case"]``."""
    run = rc.Run.open(home, model, meta)
    if case is None:
        import cases as cs
        case = cs.CASES[meta["case"]]
    speed = float(meta.get("speed") or 1.0)
    if truth is None:
        truth = case.truth(speed, int(meta.get("seed") or 1))
    t0 = run.first_time()
    w = run.world()
    t1 = max((e["time"] for e in w), default=t0) if t0 is not None else None
    t1 = max(t1 or 0, run.last_time() or 0) if t0 is not None else None
    if t0 is None:
        return {"label": label or meta.get("label") or Path(meta.get("dir") or home).name, "case": meta["case"],
                "error": "no world events in the record", "pass": False, "blockers": ["the streams wrote nothing"]}
    span = t1 - t0
    got = written(run)
    mc = run.folds(rc.MC)
    acc = _accepted(mc)
    ts = float(truth.get("time_scale") or 1.0)

    def mins(t):
        return None if t is None else round((t - t0) / 60.0, 1)
    if truth.get("series"):
        tg = tr.on_record(truth, w, t0, t1, bins)
        sc = dynscore.score(tg, {"stocks": got["stocks"], "flows": got["flows"], "loops": got["loops"]})
        summ, det = sc["summary"], sc["detail"]
        lmatch = det["loops"]
    else:
        tg = {"loops": {n: {**x, "lag_s": None if x.get("lag_s") is None else x["lag_s"] * ts}
                        for n, x in truth["loops"].items()}}
        lmatch = match_loops_by_behaviour(truth, got, ts)
        sign_ok = [got["loops"][n].get("sign") == truth["loops"][l].get("sign") for n, l in lmatch.items()
                   if truth["loops"][l].get("sign") is not None]
        lag_ok = [pg.lag_in_range(got["loops"][n].get("lag_s"), truth["loops"][l], ts) for n, l in lmatch.items()]
        summ = {"stocks_true": 0, "stocks_inferred": len(got["stocks"]), "stocks_found": 0, "stocks_P": None,
                "stocks_R": None, "flows_true": 0, "flows_inferred": len(got["flows"]), "flows_found": 0,
                "flows_P": None, "flows_R": None, "conserv": None, "loops_true": len(truth["loops"]),
                "loops_inferred": len(got["loops"]), "loops_found": len(lmatch),
                "loops_P": len(lmatch) / len(got["loops"]) if got["loops"] else None,
                "loops_R": len(lmatch) / len(truth["loops"]) if truth["loops"] else None,
                "sign_ok": sum(sign_ok) / len(sign_ok) if sign_ok else None,
                "lag_ok": sum(lag_ok) / len(lag_ok) if lag_ok else None, "cascades_true": 0, "cascades_found": 0,
                "decoy_used": 0}
        det = {"stocks": {}, "flows": {}, "loops": lmatch}
    # the per-part grades (parts.py): each part of what was written against the truth, one number each
    try:
        graded = pg.grade(run.doc, w, truth, loops=got["loops"])
    except Exception as e:                              # noqa: BLE001  (a grade that cannot be made: said in the row)
        graded = {"parts": {}, "detail": {"error": f"{type(e).__name__}: {e}"}}
    # each matched loop: setpoint error, lag ratio
    loop_detail = {}
    for n, l in lmatch.items():
        g, y = got["loops"][n], tg["loops"][l]
        sp_err = abs(g["setpoint"] - y["setpoint"]) if _num(g.get("setpoint")) is not None and \
            _num(y.get("setpoint")) is not None else None
        lag_ratio = round(g["lag_s"] / y["lag_s"], 3) if g.get("lag_s") and y.get("lag_s") else None
        rs = pg.lag_ranges(truth["loops"][l], ts)       # (each path's range, record seconds; a point when one lag)
        loop_detail[l] = {"lag_ranges": [list(r) for r in rs],"block": n, "sign": g.get("sign"), "sign_true": y.get("sign"), "setpoint": g.get("setpoint"),
                          "setpoint_true": y.get("setpoint"), "setpoint_err": sp_err, "lag_s": g.get("lag_s"),
                          "lag_true_s": y.get("lag_s"), "lag_ratio": lag_ratio, "rung": g.get("rung"),
                          "written_min": mins(acc.get(g.get("change")))}
    # ---- timeline
    smatch = det.get("stocks") or {}
    stock_t = {s: mins(acc.get(x["change"])) for s, x in got["stocks"].items()}
    flow_t = {f: mins(acc.get(x["change"])) for f, x in got["flows"].items()}
    proj_t = {p: (mins(t) if t != math.inf else None) for p, t in projection_times(run, acc).items()}
    true_stock_t = {}
    for g, s in smatch.items():
        if stock_t.get(g) is not None:
            true_stock_t[s] = min(true_stock_t.get(s, math.inf), stock_t[g])
    structures = run.folds(rc.ST)
    loop_items = {sid: x for sid, x in structures.items() if x["data"].get("what") == "loop"}

    def loop_story(sids):
        found = proposed = judged = verdict = why = None
        writ = last_cid = None
        for sid in sids:
            x = loop_items[sid]
            found = min(found or math.inf, x["first"])
            for t, st, d in x["steps"]:
                if st == "proposed":
                    proposed = min(proposed or math.inf, t)
                    cid = (MC_ID.search(str(d.get("change") or "")) or [None, None])[1]
                    last_cid = cid or last_cid
                    tj, v, wy = _verdict(mc, cid)
                    if tj is not None and (judged is None or tj < judged):
                        judged, verdict, why = tj, v, wy
                    if cid in acc:
                        writ = min(writ or math.inf, acc[cid])
        last = max((loop_items[s] for s in sids), key=lambda x: x["steps"][-1][0], default=None)
        change = None
        if last_cid in mc:
            cx = mc[last_cid]
            ct, cst, cd = cx["steps"][-1]
            change = {"id": last_cid, "state": cst, "at": mins(ct),
                      "why": str((cd.get("verdict") or {}).get("why") or cd.get("why") or "")[:200]}
        return {"change": change, "found": mins(found), "proposed": mins(proposed), "judged": mins(judged), "verdict": verdict,
                "verdict_why": why, "written": mins(writ),
                "state": last["state"] if last else None,
                "why": str((last or {}).get("data", {}).get("why") or "")[:300] if last else None}
    rev_stock = {}
    for g, s in smatch.items():
        rev_stock.setdefault(s, []).append(g)
    loops_story = {}
    for l, y in truth["loops"].items():
        mine = [b for b, t in lmatch.items() if t == l]
        sids = [s for b in mine for s in got["loops"][b]["structure"]]
        if not sids:                                 # about it: senses a stock that matches its sensor, or decides
            sens = set(rev_stock.get(y.get("sensor"), []))     # through the events that carry its decisions
            dec = str(y.get("decides") or "")
            for sid, x in loop_items.items():
                d = x["data"]
                if d.get("sensor") in sens or (dec and tr.family_match(dec, {
                        "source": str(d.get("decides") or "").split("/", 1)[0],
                        "type": str(d.get("decides") or "").split("/", 1)[-1]})):
                    sids.append(sid)
                elif not y.get("decides") and _behaves(truth, l, str(d.get("decides") or "")):
                    sids.append(sid)
        loops_story[l] = {**loop_story(sids), "structures": len(sids)}
    targets = case.targets
    t_stock_list = [s for s in truth["stocks"] if not truth["stocks"][s].get("dormant")] \
        if targets.get("stocks") == "all" else list(targets.get("stocks") or [])
    t_loop_list = list(truth["loops"]) if targets.get("loops") == "all" else list(targets.get("loops") or [])
    timeline = {
        "first_event": 0.0,
        "projection": min([v for v in proj_t.values() if v is not None], default=None),
        "stock_first": min([v for v in stock_t.values() if v is not None], default=None),
        "stocks_all": (max(true_stock_t[s] for s in t_stock_list) if t_stock_list and
                       all(s in true_stock_t for s in t_stock_list) else None),
        "flow_first": min([v for v in flow_t.values() if v is not None], default=None),
        "loop_found": min([x["found"] for x in loops_story.values() if x["found"] is not None], default=None),
        "loop_proposed": min([x["proposed"] for x in loops_story.values() if x["proposed"] is not None], default=None),
        "loop_judged": min([x["judged"] for x in loops_story.values() if x["judged"] is not None], default=None),
        "loop_written": min([v["written_min"] for v in loop_detail.values() if v["written_min"] is not None],
                            default=None),
        "projections": proj_t, "stocks": stock_t, "flows": flow_t, "true_stocks": true_stock_t, "loops": loops_story}
    # ---- targets
    blockers = []
    for s in t_stock_list:
        if s not in true_stock_t:
            near = _near_stock(truth, s, got, smatch, structures, mc, mins)
            blockers.append(f"stock {s} not written" + (f" ({near})" if near else ""))
    for l in t_loop_list:
        d = loop_detail.get(l)
        st = loops_story.get(l) or {}
        if d is None:
            if st.get("structures"):
                what = f"its loop {st['state']}"
                if st.get("verdict"):
                    what += f", judged {st['verdict']} at {st['judged']} min: {st.get('verdict_why') or ''}"
                elif st.get("change"):
                    c = st["change"]
                    what += (f" at {st['proposed']} min; its change {c['id']} {c['state']} at {c['at']} min, no verdict "
                             f"yet" + (f": {c['why']}" if c["why"] else ""))
                elif st.get("why"):
                    what += f": {st['why']}"
                blockers.append(f"loop {l} not written ({what[:400]})")
            else:
                blockers.append(f"loop {l} not written (never found: no loop structure on its sensor or decisions)")
            continue
        if targets.get("sign") and d["sign_true"] is not None and d["sign"] != d["sign_true"]:
            blockers.append(f"loop {l}: sign {d['sign']}, the truth's {d['sign_true']}")
        tol = targets.get("setpoint_tol")
        if tol is not None and d["setpoint_true"] is not None and (d["setpoint_err"] is None or d["setpoint_err"] > tol):
            blockers.append(f"loop {l}: setpoint {d['setpoint']}, the truth's {d['setpoint_true']} (within {tol:g})")
        lf = targets.get("lag_factor")
        # (the lag against each path's range widened by the factor, as lag_ok reads it: never against one midpoint,
        #  which matched no path of aws's ReplicaSet; recoverable-3)
        rs = d.get("lag_ranges") or ([[d["lag_true_s"], d["lag_true_s"]]] if d["lag_true_s"] else [])
        if lf and rs and not (d["lag_s"] and any(a / lf <= d["lag_s"] <= b * lf for a, b in rs)):
            said = ", ".join(f"{a:g}" if a == b else f"{a:g}-{b:g}" for a, b in rs)
            blockers.append(f"loop {l}: lag {d['lag_s']} s, the truth's {said} s (within x{lf:g})")
    wm = targets.get("within_min")
    if wm is not None:
        for v, what in ((timeline["stocks_all"], "the stocks"), (timeline["loop_written"], "the loops")):
            if v is not None and v > wm:
                blockers.append(f"{what} written at {v} min, after {wm} min")
    fr = friction(run, mc)
    cov = coverage(run, acc, t0, t1)
    co = cost(run, meta, span)
    row = {"label": label or meta.get("label") or Path(meta.get("dir") or str(home)).name, "case": meta["case"],
           "mode": meta.get("mode"), "speed": speed, "seed": meta.get("seed"), "commit": meta.get("commit"),
           "span_min": round(span / 60, 1), "world_events": len(w),
           "written": {"projections": len(got["projections"]), "stocks": len(got["stocks"]),
                       "flows": len(got["flows"]), "loops": len(got["loops"]), "records": len(got["records"]),
                       "other": len(got["other"])},
           "parts": graded["parts"], "dyn": summ, "loops": loop_detail, "timeline": timeline, "friction": fr, "coverage": cov, "cost": co,
           "targets": {"stocks": t_stock_list, "loops": t_loop_list}, "pass": not blockers, "blockers": blockers,
           "detail": {"stocks": det.get("stocks"), "to_sink": det.get("to_sink"), "to_decoy": det.get("to_decoy"),
                      "flows": det.get("flows"), "loops": lmatch,
                      "written_stocks": {n: {k: v for k, v in x.items() if k != "levels"}
                                         for n, x in got["stocks"].items()},
                      "written_flows": {n: {k: v for k, v in x.items() if k != "moves"} | {"moved": len(x["moves"])}
                                        for n, x in got["flows"].items()},
                      "written_loops": got["loops"], "records": got["records"], "other": got["other"],
                      "parts": graded["detail"]}}
    return row


def _near_stock(truth, s, got, smatch, structures, mc=None, mins=None) -> str:
    """Why a true stock is not written, in words: a written stock on its state that does not follow it, or what became
    of the newest stocks draft's change (testing since when, superseded and why...)."""
    of = truth["stocks"][s].get("of") or {}
    for g, x in got["stocks"].items():
        if of.get("state") in x["state"] and g not in smatch:
            return f"{g} is written on that state but does not follow it (r < {dynscore.STOCK_R})"
    st = [x for x in structures.values() if x["data"].get("what") == "stocks"]
    if not st:
        return "no stocks found yet"
    last = max(st, key=lambda x: x["steps"][-1][0])
    proj = last["data"].get("projection")
    out = f"{len(st)} stocks drafts; the newest ({proj}) {last['state']}"
    cid = (MC_ID.search(str(last["data"].get("change") or "")) or [None, None])[1]
    x = (mc or {}).get(cid)
    if x and mins:
        t, step, d = x["steps"][-1]
        first_test = next((tt for tt, ss, _ in x["steps"] if ss == "testing"), None)
        out += f"; its change {cid} made at {mins(x['first'])} min, {step} at {mins(t)} min"
        if step == "testing" and first_test is not None:
            out += f" (held out since {mins(first_test)} min)"
        why = str((d.get("verdict") or {}).get("why") or d.get("why") or "")
        if why:
            out += f": {why[:160]}"
    elif last["data"].get("why"):
        out += f": {str(last['data']['why'])[:200]}"
    gone = sum(1 for y in st if (MC_ID.search(str(y["data"].get("change") or "")) or [None, None])[1] in (mc or {})
               and (mc or {})[(MC_ID.search(str(y["data"].get("change"))))[1]]["state"] == "superseded")
    if gone:
        out += f"; {gone} earlier draft(s) superseded"
    return out


# ---- the table

PART_COLS = ("run", "case", "seed", "min", *(pg.SHORT[p] for p in pg.PARTS), "t loop wr", "made", "cpu s/sim h",
             "pass")
# (the scoreboard: one grade a part, parts.py, then when the loop was written, the changes made, the cost; the
#  columns before 2026-12-06 are LEGACY_COLS, ``table(rows, legacy=True)``)
LEGACY_COLS = ("run", "case", "min", "proj", "stocks R", "flows R", "loops R", "sign", "setp err", "lag x",
        "t proj", "t stock", "t stocks", "t loop prop", "t loop judged", "t loop wr", "made", "acc", "refused",
        "failed", "superseded", "reverted", "unexpl end", "runs/sim h", "cpu s/sim h", "pass")


COLS = PART_COLS


def part_cells(r: dict) -> list:
    if r.get("error"):
        return [r.get("label"), r.get("case")] + ["-"] * (len(PART_COLS) - 3) + ["error"]
    ps = r.get("parts") or {}
    return [r["label"], r["case"], r.get("seed"), r["span_min"], *(ps.get(p) for p in pg.PARTS),
            r["timeline"]["loop_written"],
            r["friction"]["made"], r["cost"].get("cpu_s_per_sim_h"), "PASS" if r["pass"] else "fail"]


def cells(r: dict) -> list:
    if r.get("error"):
        return [r.get("label"), r.get("case")] + ["-"] * (len(LEGACY_COLS) - 3) + ["error"]
    d, tl, fr, cv, co = r["dyn"] or {}, r["timeline"], r["friction"], r["coverage"], r["cost"]
    lp = list((r.get("loops") or {}).values())
    sp = [x["setpoint_err"] for x in lp if x.get("setpoint_err") is not None]
    lr = [x["lag_ratio"] for x in lp if x.get("lag_ratio") is not None]

    def frac(found, true):
        return f"{d.get(found, 0)}/{d.get(true, 0)}" if d.get(true) else "-"
    return [r["label"], r["case"], r["span_min"], r["written"]["projections"],
            frac("stocks_found", "stocks_true"), frac("flows_found", "flows_true"), frac("loops_found", "loops_true"),
            d.get("sign_ok"), max(sp) if sp else None, lr[0] if len(lr) == 1 else (max(lr) if lr else None),
            tl["projection"], tl["stock_first"], tl["stocks_all"], tl["loop_proposed"], tl["loop_judged"],
            tl["loop_written"], fr["made"], fr["accepted"], fr["refused"], fr["failed"], fr["superseded"],
            fr["reverted"], cv.get("unexplained_end"), co.get("runs_per_sim_h"), co.get("cpu_s_per_sim_h"),
            "PASS" if r["pass"] else "fail"]


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3g}" if abs(v) < 1000 else f"{v:.0f}"
    return str(v)


def table(rows: list[dict], markdown: bool = False, legacy: bool = False) -> str:
    """The rows as a table (compare.py's way): the per-part grades (``parts.py``; ``legacy``: the columns before
    them), then each failing run's blockers in words."""
    COLS = LEGACY_COLS if legacy else PART_COLS
    body = [[_fmt(c) for c in (cells(r) if legacy else part_cells(r))] for r in rows]
    if not legacy:
        # (a case run more than once, over seeds or repeats: its mean and spread a part, below its runs)
        for lab, ps in pg.summarise([(r.get("case"), r.get("parts") or {}) for r in rows if not r.get("error")]):
            body.append([_fmt(c) for c in [lab, "", "", "", *(ps.get(p) for p in pg.PARTS), "", "", "", ""]])
    out = []
    if markdown:
        out.append("| " + " | ".join(COLS) + " |")
        out.append("|" + "|".join("---" if i < 2 else "---:" for i in range(len(COLS))) + "|")
        out += ["| " + " | ".join(b) + " |" for b in body]
    else:
        w = [max([len(c)] + [len(b[i]) for b in body]) for i, c in enumerate(COLS)]
        out.append("  ".join(c.ljust(w[i]) for i, c in enumerate(COLS)))
        out += ["  ".join(b[i].ljust(w[i]) for i in range(len(COLS))) for b in body]
    if not legacy:
        out += ["", pg.LEGEND]
    for r in rows:
        if r.get("blockers"):
            out.append("")
            out.append(f"{r['label']} ({r['case']}) does not pass:")
            out += [f"  - {b}" for b in r["blockers"]]
    return "\n".join(out)
