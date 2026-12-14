"""The proposers of the joint structure search (docs/proposals/joint-structure-search.md section 7.1): each turns the
current system into candidate changes, cheapest evidence first. None judges: every candidate is judged by the joint
score's delta on held-out time (``schedule``).

- ``keys`` (the prototype proposer, the knn / nearest-centroid / lvq family's role): every field of every kind of event
  profiled on its values (``materializations.Profiles``), told key from not-key by the nearest of two prototypes learnt from
  the materializations already there and moved after each judged move (learning vector quantisation), grouped into kinds of
  object by their values' overlap; each kind not yet a materialization proposed as one (on the families no materialization
  takes, or all of them; its state by kind of event, or by a field whose values come once an object), each
  materialization re-keyed by a kind that covers its families (re-root), one keyed by part of a kind joined to the kind's
  other families (a join: the key's values contained in the kind's), split where its families' objects never meet,
  merged with one whose objects are its own, aggregated when its states are each one object's (per object), two
  states merged where they lead to the same places.
- ``parts``: each stock, flow and driver removable (never the owner's, never a dormant one or one the held-out record
  never moves), a sum stock its objects carry, a law's gate (``laws.gates``: the least-squares surrogate screens it
  on the training record), an input's time scale.
- ``loops``: each loop removed or re-lagged (never flipped bare: a sign is what the decisions say, and a flip that only
  turns a loop regulating would buy ``b_loop`` with no evidence); for each controller its decisions (its valves' net counts each
  bin) against each stock at each lag on the training record (the surrogate: a correlation), the best few proposed as
  a loop where it has none, as a replacement ("B supersedes A") where it has one; a cascade nested where one
  controller's records carry a value another set (``model["handed"]``), un-nested where it is.

Each returns ``[Change]``; ``all_moves`` all of them. Bounded: a proposer reads the model's grid once."""

from __future__ import annotations

from collections import Counter

from .. import laws
from .. import loops as lps
from .. import stats
from .. import structure
from ..record import binned
from . import moves as mv
from . import materializations as pj

TOP_SENSORS = 6          # sensors the surrogate keeps a controller (each at its best lag)
LAG_STEPS = (0.5, 2.0)   # a loop's lag moved by these factors
WINDOWS = (1, 16)        # an input's time scale tried beside its own


def keys(m: dict, ctx, projs: list[dict]) -> list:
    ev, prof, proto = ctx.ev, ctx.prof, ctx.proto
    out = []
    taken: dict = {}                       # family -> materializations holding it
    keyed = set()
    for p in projs:
        for f, path in pj.key_paths(p, ev).items():
            taken.setdefault(f, []).append(p["name"])
            keyed.add((f, path))
    names = {p["name"] for p in projs}
    off = records(ctx)
    for g in pj.groups(prof, proto):
        key = {f: path for f, path in g["key"].items() if f not in off}
        if not key:
            continue
        if set(key.items()) <= keyed:
            continue
        fams = sorted(key)
        free = [f for f in fams if f not in taken]
        variants = []
        if free and len(free) < len(fams):
            variants.append(("free", free))
        variants.append(("all", fams))
        stem = _stem(key)
        for tag, fs in variants:
            k = {f: key[f] for f in fs}
            if set(k.items()) & keyed:
                continue
            for rule in pj.state_rules(prof, fs, k):
                name = _fresh(f"{stem}" + ("" if tag == "all" else "~free") + _rule_tag(rule), names)
                spec = {"name": name, "key": k, "inferred": True, "states": {}, **rule,
                        "evidence": {"objects": g["objects"], "families": len(fs)}}
                out.append(mv.AddMaterialization(spec=spec, _keys=list(k.items())))
        for p in projs:
            if p.get("declared"):
                continue
            kp = pj.key_paths(p, ev)
            pf = set(kp)
            if not pf:
                continue
            if set(kp.items()) <= set(key.items()) and set(fams) - pf:
                # (a join: a materialization keyed by part of this kind of object, extended to its other families: the
                # ones no materialization takes, or all of them)
                for fs2 in ({*pf, *free}, set(fams)):
                    if fs2 == pf:
                        continue
                    rk = {f: key[f] for f in sorted(fs2)}
                    for r2 in pj.state_rules(prof, sorted(fs2), rk):
                        spec2 = {"name": _fresh(f"{stem}{_rule_tag(r2)}", names), "key": rk, "inferred": True,
                                 "states": {}, **r2, "from": p["name"], "evidence": {"objects": g["objects"]}}
                        out.append(mv.Rekey(target=p["name"], spec=spec2, _keys=list(rk.items()), _join=True))
            elif pf <= set(fams) and set(kp.items()) != {(f, key[f]) for f in pf}:
                # (re-root: a materialization whose families this kind covers, keyed by it instead)
                rk = {f: key[f] for f in sorted(pf)}
                for r2 in pj.state_rules(prof, sorted(pf), rk):
                    spec2 = {"name": _fresh(f"{stem}{_rule_tag(r2)}", names), "key": rk, "inferred": True,
                             "states": {}, **r2, "from": p["name"], "evidence": {"objects": g["objects"]}}
                    out.append(mv.Rekey(target=p["name"], spec=spec2, _keys=list(rk.items())))
    out += _splits_merges(m, ctx, projs)
    return _dedupe(out)


def records(ctx) -> set:
    """The families no materialization may take: a controller's records (a family its valves follow) and the readings of a
    stock (a gauge), as stage 1 reads them on the search's start. They are decisions and readings, not objects (rule 3
    of section 3: a loop's decisions must stay a valve's controller's), and a materialization of them would take the loops
    they carry with it. And the families modelling2 turned away as readings or records (``Context.apart``)."""
    got = getattr(ctx, "_records", None)
    if got is None:
        m = ctx.system([])
        got = {c for c, x in (m.get("controllers") or {}).items() if x.get("valves")} | set(getattr(ctx, "apart", ()))
        for r in (m.get("readings") or {}).values():
            if r.get("stock") or r.get("aux") or r.get("sum"):
                got.add("/".join(str(p) for p in r["fam"] if p))
        ctx._records = got
    return got


def _stem(key: dict) -> str:
    paths = Counter(key.values())
    return paths.most_common(1)[0][0].split(".")[-1]


def _rule_tag(rule: dict) -> str:
    return "" if rule.get("rule") == "type" else f"@{rule['field'].split('.')[-1]}"


def _fresh(name: str, names: set) -> str:
    n, i = name, 2
    while n in names:
        n, i = f"{name}-{i}", i + 1
    return n


def _splits_merges(m: dict, ctx, projs: list[dict]) -> list:
    """Splits and merges by key evidence, per-object aggregation, merged states."""
    ev = ctx.ev
    out = []
    objs: dict = {}
    for p in projs:
        mem = pj.members(p, ev)
        by_fam: dict = {}
        for eid, of in mem.items():
            f = ev.fams[ev.ix[eid]]
            by_fam.setdefault(f, set()).update(str(o) for o in of)
        objs[p["name"]] = set().union(*by_fam.values()) if by_fam else set()
        if p.get("declared"):
            continue
        # split: families whose objects never meet (no overlap): one materialization each group
        fams = sorted(by_fam)
        if len(fams) >= 2:
            up = {f: f for f in fams}

            def find(x):
                while up[x] != x:
                    x = up[x]
                return x
            for i, a in enumerate(fams):
                for b in fams[i + 1:]:
                    A, B = by_fam[a], by_fam[b]
                    if A and B and len(A & B) / min(len(A), len(B)) >= pj.OVERLAP:
                        up[find(a)] = find(b)
            comp: dict = {}
            for f in fams:
                comp.setdefault(find(f), []).append(f)
            if len(comp) >= 2:
                out.append(mv.SplitMaterialization(target=p["name"], parts=sorted(comp.values())))
        # per object: each live state held by one object
        rp = next((q for q in m["record"].materializations if q["name"] == p["name"]), None)
        if rp is not None and len(rp["states"]) >= 4:
            holders: dict = {}
            for o, xs in rp["objects"].items():
                for _, s, _ in xs:
                    holders.setdefault(s, set()).add(o)
            if sum(1 for s in rp["states"] if len(holders.get(s, ())) <= 1) >= 0.8 * len(rp["states"]):
                out.append(mv.Aggregate(target=p["name"]))
        # merged states: two live states whose objects leave them for the same places
        if rp is not None:
            exits: dict = {}
            for xs in rp["objects"].values():
                for (_, a, _), (_, b, _) in zip(xs, xs[1:]):
                    if a != b:
                        exits.setdefault(a, Counter())[b] += 1
            live = [s for s in rp.get("live") or () if f"{p['name']}:{s}" in m["stocks"]
                    and not m["stocks"][f"{p['name']}:{s}"].get("dormant")]
            for i, a in enumerate(live):
                for b in live[i + 1:]:
                    ea, eb = set(exits.get(a) or ()), set(exits.get(b) or ())
                    if (ea and ea == eb) or b in ea or a in eb:
                        out.append(mv.MergeStates(target=p["name"], a=a, b=b))
    names = [p["name"] for p in projs if not p.get("declared")]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            A, B = objs.get(a) or set(), objs.get(b) or set()
            if A and B and len(A & B) / min(len(A), len(B)) >= pj.OVERLAP:
                out.append(mv.MergeMaterializations(a=a, b=b))
    return out


def parts(m: dict, ctx) -> list:
    out = []
    for s in m["stocks"]:
        if not mv.exempt_stock(m, s, ctx):
            out.append(mv.RemoveStock(target=s))
    for f, x in m["flows"].items():
        if mv.exempt_flow(m, f, ctx):
            continue
        out.append(mv.RemoveFlow(target=f))
        for d in x.get("drivers") or ():
            out.append(mv.Driver(flow=f, stock=d, add=False))
        if x.get("gate"):
            out.append(mv.Gate(flow=f, gate=None))
        if x["from"] is None and x.get("kind") == "count":
            for w in WINDOWS:
                out.append(mv.Window(flow=f, window=w))
    rec = m["record"]
    summed = {(x["of"].get("materialization"), x["of"].get("sum")) for x in m["stocks"].values() if x["kind"] == "quantity"}
    for p in rec.materializations:
        if p["name"] in ctx.declared or not p.get("live"):
            continue
        for path in structure.attributes(rec, p):
            if (p["name"], path) not in summed:
                out.append(mv.AddSumStock(materialization=p["name"], path=path))
    tmp = {**m, "flows": {f: dict(x) for f, x in m["flows"].items()}}
    for x in tmp["flows"].values():
        x.pop("gate", None)
    try:
        got = laws.gates(rec, tmp, ctx.step)
    except Exception:                            # noqa: BLE001  (too little record: no form)
        got = {}
    for f, gt in got.items():
        if (m["flows"].get(f) or {}).get("gate") != gt and not mv.exempt_flow(m, f, ctx):
            out.append(mv.Gate(flow=f, gate={k: v for k, v in gt.items() if k in ("stock", "when", "unit")}))
    return out


FIXED = True           # the loops read off a controller's own records object by object are the search's to keep


def loops(m: dict, ctx) -> list:
    out = []
    span = max(1.0, m["record"].cut - m["record"].t0)
    lags = [L for L in lps.LAGS if 0 <= L <= span / 10]
    by_ctrl: dict = {}
    # (a loop stage 1 reads off a controller's own records object by object, the objects it makes and ends or the
    #  reading it records, is what those records say: never removed, re-lagged or replaced by a surrogate's screen,
    #  nor its cascade unnested; ``FIXED``)
    fixed = {lp["decides"] for lp in m["loops"].values() if FIXED and (lp.get("owned") or lp.get("reading"))}
    outers = {n for n, lp in m["loops"].items() if lp.get("reading")}
    for n, lp in m["loops"].items():
        if lp["decides"] in fixed:
            continue
        if lp.get("dormant") or (isinstance(lp["sensor"], str)
                                 and (m["stocks"].get(lp["sensor"]) or {}).get("dormant")):
            continue
        by_ctrl.setdefault(lp["decides"], []).append(n)
        out.append(mv.RemoveLoop(target=n, _decides=lp["decides"]))
        # (no bare flip: a flip changes no evidence and may only buy the survivorship prior; a loop's sign is what
        # its decisions say, and a replacement carries the sign the training record fits)
        L = float(lp.get("sensor_lag") or 0.0)
        for k in LAG_STEPS:
            near = min(lags, key=lambda x: abs(x - L * k), default=None)
            if near is not None and near != L:
                out.append(mv.LagLoop(target=n, lag=near))
        if isinstance(lp.get("setpoint"), dict) and lp["setpoint"].get("loop") not in outers:
            out.append(mv.Unnest(target=n))
    for fam, c in (m.get("controllers") or {}).items():
        valves = [v for v in c.get("valves") or [] if v in m["flows"]]
        if not valves or fam in fixed:
            continue
        said = sorted(((s_, x) for s_, x in (c.get("lags") or {}).items() if s_ in m["stocks"]),
                      key=lambda p: -float(p[1].get("r2") or 0.0))[:TOP_SENSORS]
        # (the rest of a loop's lag beyond its sensor's: half its period and its valves' actuation, as the loop layer
        #  said it for that sensor, else for any it fitted; half the period only when it fitted none)
        rests = {s_: float(x["lag_s"]) - float(x.get("lag") or 0.0) for s_, x in (c.get("lags") or {}).items()
                 if x.get("lag_s") is not None}
        anyrest = sorted(rests.values())[len(rests) // 2] if rests else float(c.get("period") or 0.0) / 2
        for sensor, lag, sign, r in screen(m, ctx, valves, lags, said=[(s_, float(x["lag"])) for s_, x in said]):
            lp = {"name": f"loop:{fam}", "decides": fam, "sensor": sensor, "sensor_lag": float(lag), "sign": sign,
                  "setpoint": None, "valves": valves, "period_s": c.get("period"), "inferred": True,
                  "lag_s": rests.get(sensor, anyrest) + float(lag),
                  "evidence": {"surrogate_r": round(r, 3)}}
            mine = [n for n in by_ctrl.get(fam, [])]
            if not mine:
                out.append(mv.AddLoop(loop=lp))
            else:
                old = m["loops"][mine[0]]
                if (old["sensor"], float(old.get("sensor_lag") or 0.0), old.get("sign")) != (sensor, float(lag), sign):
                    out.append(mv.ReplaceLoop(target=mine[0], loop=dict(lp, name=f"{lp['name']}:{sensor}@{int(lag)}")))
    # cascades: a value one controller's records carry that another set
    for inner_k, outer_k in (m.get("handed") or {}).items():
        ifam, ipath = inner_k.rsplit(":", 1)
        ofam, opath = outer_k.rsplit(":", 1)
        inner = [lp for lp in m["loops"].values() if lp["decides"] == ifam and not isinstance(lp.get("setpoint"), dict)]
        r = m["readings"].get(outer_k)
        if not inner or r is None:
            continue
        acted = set(lps.downstream(m, [v for lp in inner for v in lp.get("valves") or []]))
        acted |= {lp["sensor"] for lp in inner if isinstance(lp["sensor"], str)}
        for sensor, lag, sign, rr in screen_series(m, ctx, r["held"], lags, avoid=acted):
            outer = {"name": f"loop:{ofam}", "decides": ofam, "sensor": sensor, "sensor_lag": float(lag), "sign": sign,
                     "setpoint": None, "inferred": True, "lag_s": float(lag) + float(inner[0].get("lag_s") or 0.0),
                     "evidence": {"surrogate_r": round(rr, 3)}}
            out.append(mv.Nest(inner=inner[0]["name"], outer=outer,
                               setpoint_from={"family": ofam, "path": opath, "handed_as": ipath}))
    return out


def screen(m: dict, ctx, valves: list[str], lags: list[float], said: list[tuple] = ()) -> list[tuple]:
    """The surrogate's best sensors for a controller: its valves' net counts each bin (``loops.directions``) against
    each stock's level at each lag before, on the training bins: ``[(stock, lag, sign, r)]``, the strongest
    ``TOP_SENSORS`` (each stock at its best lag). ``said``: the sensors (and lags) the loop layer fitted the
    controller's decisions on best (``loops.sensor_lags``: when it acts and how much, ``loops.HAZARD``), proposed first
    at their own lag, the surrogate giving only their sign: a correlation of counts is no judge of which sensor a
    controller reads (wave2-3-3: on the farm it took the backlog)."""
    sc = ctx.scorer
    n = sc.ntrain
    flows = m["flows"]
    counts = {v: binned(flows[v]["times"], flows[v].get("qty"), sc.t0, sc.step, sc.n) for v in valves}
    firsts = set()
    for p in m["record"].materializations:
        if p.get("first"):
            firsts.add(f"{p['name']}:{max(p['first'], key=p['first'].get)}")
    d, _ = lps.directions(counts, flows, firsts)
    act = [sum(d.get(v, 1) * counts[v][j] for v in valves) for j in range(sc.n)]
    fills = lps.downstream(m, valves)                       # what its valves fill, and the work of what they fill
    fills |= lps.taken(m["record"], flows, fills)            # (the items the agents it calls in take) echo it
    best: dict = {}
    for s, x in m["stocks"].items():
        if x.get("dormant") or s in fills:
            continue
        lv, _ = sc._levels(x["series"])
        for L in lags:
            k = int(round(L / sc.step)) + 1
            ys = [act[j] for j in range(max(sc.lo, k), n)]
            xs = [lv[j - k] for j in range(max(sc.lo, k), n)]
            if len(ys) < 12:
                continue
            r = stats.corr(xs, ys)
            if abs(r) > abs(best.get(s, (0, 0, 0.0))[2]):
                best[s] = (L, 1 if r > 0 else -1, r)
    got = sorted(((s, L, sg, r) for s, (L, sg, r) in best.items()), key=lambda t: -abs(t[3]))
    first = []
    for s, L in said:
        x = m["stocks"].get(s)
        if x is None or x.get("dormant") or s in fills:
            continue
        lv, _ = sc._levels(x["series"])
        k = int(round(max(0.0, L) / sc.step)) + 1
        ys = [act[j] for j in range(max(sc.lo, k), n)]
        xs = [lv[j - k] for j in range(max(sc.lo, k), n)]
        if len(ys) < 12:
            continue
        r = stats.corr(xs, ys)
        if r == r and r:
            first.append((s, max(0.0, L), 1 if r > 0 else -1, r))
    keep = {(s, L) for s, L, _, _ in first}
    return (first + [g for g in got if (g[0], g[1]) not in keep])[:TOP_SENSORS]


def screen_series(m: dict, ctx, held, lags: list[float], avoid: set) -> list[tuple]:
    """The surrogate's best sensors for a decision value (an outer controller's): its value each bin against each
    stock it does not move, at each lag."""
    sc = ctx.scorer
    n = sc.ntrain
    val = [held.at(sc.end(j)) for j in range(sc.n)]
    best: dict = {}
    for s, x in m["stocks"].items():
        if x.get("dormant") or s in avoid:
            continue
        lv, _ = sc._levels(x["series"])
        for L in lags:
            k = int(round(L / sc.step)) + 1
            pts = [(lv[j - k], val[j]) for j in range(max(sc.lo, k), n) if val[j] is not None]
            if len(pts) < 12:
                continue
            r = stats.corr([a for a, _ in pts], [b for _, b in pts])
            if abs(r) > abs(best.get(s, (0, 0, 0.0))[2]):
                best[s] = (L, 1 if r > 0 else -1, r)
    got = sorted(((s, L, sg, r) for s, (L, sg, r) in best.items()), key=lambda t: -abs(t[3]))
    return got[:TOP_SENSORS]


def all_moves(m: dict, ctx, projs: list[dict]) -> list:
    return keys(m, ctx, projs) + parts(m, ctx) + loops(m, ctx)


def _dedupe(xs: list) -> list:
    seen, out = set(), []
    for x in xs:
        k = repr(sorted(x.to_dict().items(), key=lambda kv: kv[0]))
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out
