"""Per-part grades: a drafted model held against a case's truth part by part, one number (0 to 1) each, so an
experiment can see which stage an error starts in. Standard library and PyYAML (ergostat's own dependency) only;
it reads the model's YAML as text, never compiles it, and folds nothing: each event's true objects come from the
truth (``truth.objects_of``), each drafted materialization's reading of an event from its ``events:`` handlers.

**Materializations** (each drafted materialization matched to the true kind whose objects its events, keyed as it keys them,
most often are):

- ``found``: true kinds matched by a materialization (recall), and ``extra`` drafted materializations matching none;
- ``key``: the share of the materialization's events, of the families the true kind's objects move in, whose drafted key is
  the true object's;
- ``states``: Jaccard of the drafted states (each mapped to the true state most of its events set) and the true ones;
- ``ends``: Jaccard of the drafted finished states (``finished:``, mapped) and the true ones (n/a when none are true);
- ``types``: the share of the true fields drafted with the right type class (number, text, values, time, boolean,
  ref); an untyped field (``null``) is wrong;
- ``relations``: the share of the true relations (a field holding another kind's keys) drafted (``relations:``, or a
  field typed so) to the right kind (n/a when none are true);
- ``clean``: 1 - the share of the materialization's events that move no object of its kind with that key (foreign events
  absorbed: an agent materialization keyed by ``data.agent`` taking ``item.started``).

**Stocks** and **flows**: a drafted stock (``sensor: {materialization, state}``) is the true kind and state its materialization
and state map to; a flow is its (kind, from state, to state). Precision, recall, F1 against the truth's object stocks
and flows (quantities and records counts are listed, not graded; a stock on a true sink, a finished state, is neither
right nor wrong, as ``dynscore`` has it).

**Loops**: a drafted loop (an ``external`` block, or one the caller gives) matches a true one by its sensor and a
valve (by behaviour for aws-sim, ``e2escore.match_loops_by_behaviour``). Per matched loop: ``sensor``, ``valves``
(Jaccard), ``sign``, ``lag`` (1 inside a path's range, else 1 - |log2(lag / its nearest end)|, floored at 0), ``setpoint`` (1 - |error| / |true|, floored).
``found`` is the recall, ``P`` the precision (drafted loops matching a true one; ``decoy``: those deciding a decoy
family); each loop column the mean over the true loops (an unfound loop scores 0 on it). A lag is graded against
each of the true loop's paths (``lag_paths``: aws's ReplicaSet acts at once on a setpoint change and at its next pass
on a lost pod), 1 inside any. ``claim_counts`` counts the structure finder's loops before drafting (claim level).

    grade(doc, events, truth, loops=None) -> {"parts": {...one number a part...}, "detail": {...}}
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import datetime

import truth as tr

SRC = re.compile(r"source\s*==\s*'([^']*)'")
TYP = re.compile(r"type\s*==\s*'([^']*)'")
SETS = re.compile(r"^\s*set\(\s*'([^']*)'\s*\)\s*$")
ITEM = "@item"              # a family whose objects are the event's own ``item`` (no data field holds the key)
PARTS = ("proj.found", "proj.key", "proj.states", "proj.ends", "proj.types", "proj.relations", "proj.clean",
         "stocks.P", "stocks.R", "flows.P", "flows.R", "loops.found", "loops.P", "loops.sensor", "loops.valves", "loops.sign",
         "loops.lag", "loops.setpoint", "loops.decides")


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def _jac(a, b):
    a, b = set(a), set(b)
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def _list(v):
    return [] if v is None else [str(x) for x in (v if isinstance(v, list) else [v])]


def _path(data, path):
    cur = {"data": data}
    for p in str(path).split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


# ---- the truth's side: each event's true objects, each kind's states, ends, fields and relations

def true_objects(truth: dict, events: list[dict]) -> list[list[tuple]]:
    """Each event's true objects ``[(KIND, KEY, STATE)]``, in the events' order (a records truth consumed in time
    order, as ``truth.on_record`` does)."""
    left = {k: [list(x) for x in v] for k, v in ((truth.get("objects") or {}).get("records") or {}).items()}
    order = sorted(range(len(events)), key=lambda i: events[i].get("time") or 0.0)
    out: list = [[] for _ in events]
    for i in order:
        out[i] = tr.objects_of(truth, events[i], left)
    return out


def _vtype(vals: list, keys_of: dict, kind: str) -> str:
    vs = [v for v in vals if v is not None]
    if not vs:
        return "any"
    if all(isinstance(v, bool) for v in vs):
        return "boolean"
    if all(isinstance(v, int | float) and not isinstance(v, bool) for v in vs):
        return "number"
    if all(isinstance(v, str) for v in vs):
        for k, ks in keys_of.items():
            if k != kind and sum(1 for v in vs if v in ks) >= 0.9 * len(vs):
                return f"ref:{k}"
        try:
            if all(datetime.fromisoformat(v.replace("Z", "+00:00")) for v in vs[:50]):
                return "time"
        except ValueError:
            pass
        d = len(set(vs))
        return "values" if d <= 20 and len(vs) >= 5 * d else "text"
    if all(isinstance(v, dict) for v in vs):
        return "map"
    if all(isinstance(v, list) for v in vs):
        return "list"
    return "any"


def true_kinds(truth: dict, events: list[dict], objs: list[list[tuple]]) -> dict:
    """``{KIND: {states, ends, families: {(src, type): {key_path, state}}, fields: {name: class}}}`` from the truth and
    the events' true objects (a field's class read off its values: ``_vtype``)."""
    fam_obj: dict = defaultdict(lambda: defaultdict(Counter))      # kind -> fam -> Counter(key path)
    fam_state: dict = defaultdict(lambda: defaultdict(Counter))
    states: dict = defaultdict(set)
    keys_of: dict = defaultdict(set)
    hist: dict = defaultdict(list)                                  # (kind, key) -> its states, in time order
    for i in sorted(range(len(events)), key=lambda i: events[i].get("time") or 0.0):
        for kind, key, st in objs[i]:
            h = hist[(kind, str(key))]
            if not h or h[-1] != st:
                h.append(st)
    pos: dict = defaultdict(list)
    for (kind, _k), h in hist.items():
        for n, st in enumerate(h):
            pos[(kind, st)].append(n / max(1, len(h) - 1) if len(h) > 1 else 0.0)
    vals: dict = defaultdict(lambda: defaultdict(list))
    for e, ob in zip(events, objs):
        fam = (e.get("source"), e.get("type"))
        data = e.get("data") or {}
        for kind, key, st in ob:
            keys_of[kind].add(str(key))
            states[kind].add(st)
            fam_state[kind][fam][st] += 1
            for k, v in data.items():
                if not isinstance(v, dict | list) and str(v) == str(key):
                    fam_obj[kind][fam][k] += 1
            if e.get("item") is not None and str(e["item"]) == str(key):
                fam_obj[kind][fam][ITEM] += 1               # (keyed by the event's own item: work-sim's records)
    for e, ob in zip(events, objs):
        data = e.get("data") or {}
        for kind, key, _st in ob:
            kp = fam_obj[kind][(e.get("source"), e.get("type"))]
            kpath = kp.most_common(1)[0][0] if kp else None
            for k, v in data.items():
                if k != kpath:
                    vals[kind][k].append(v)
    out = {}
    pj = truth.get("materializations") or {}
    sinks = defaultdict(set)
    for x in (truth.get("sinks") or {}).values():
        of = x.get("of") or {}
        if of.get("type"):
            sinks[of["type"]].add(of.get("state"))
    for kind in states:
        ends = set(pj.get(kind, {}).get("finished") or []) | sinks[kind]
        fields = {k: _vtype(v, keys_of, kind) for k, v in vals[kind].items()}
        sts = set(pj.get(kind, {}).get("states") or []) | states[kind]
        # (in lifecycle order: by each state's mean place in its objects' histories, the first state first)
        order = sorted(sts, key=lambda st: (sum(pos[(kind, st)]) / len(pos[(kind, st)]) if pos[(kind, st)] else 1.0, st))
        out[kind] = {"states": order,
                     "ends": sorted(ends),
                     "families": {f: {"key": (c.most_common(1)[0][0] if c else None),
                                      "state": fam_state[kind][f].most_common(1)[0][0]}
                                  for f, c in fam_obj[kind].items()} |
                                 {f: {"key": None, "state": s.most_common(1)[0][0]}
                                  for f, s in fam_state[kind].items() if f not in fam_obj[kind]},
                     "fields": {k: t for k, t in fields.items() if t != "any"},
                     "keys": keys_of[kind]}
    return out


# ---- the model's side: each materialization's handlers

def handlers(doc: dict) -> dict:
    """``{MATERIALIZATION: {"key": [fields], "on": [(src, type, {field: data path}, state)], "fields": {...},
    "finished": [...], "relations": {...}}}`` from the model's ``materializations:`` (``items:``) section."""
    out = {}
    for name, p in ((doc.get("materializations") or doc.get("items") or {})).items():
        if not isinstance(p, dict):
            continue
        key = _list(p.get("key"))
        on = []
        for hname, h in (p.get("events") or {}).items():
            if not isinstance(h, dict):
                continue
            w = str(h.get("when") or "")
            srcs, typs = SRC.findall(w), TYP.findall(w)
            if not typs:
                typs = [str(hname)]
            st = None
            sv = h.get("state")
            if isinstance(sv, str):
                m = SETS.match(sv)
                st = m.group(1) if m else (sv if not sv.startswith("data.") else None)
            # (a data path, or ``key``: the event's own item, as an item-keyed record says its objects: work-sim)
            paths = {k: re.sub(r"^str\((.*)\)$", r"\1", v) for k, v in h.items() if isinstance(v, str)
                     and (re.sub(r"^str\((.*)\)$", r"\1", v).startswith("data.")
                          or re.sub(r"^str\((.*)\)$", r"\1", v) == "key")}
            for t in typs:
                on.append(((srcs[0] if srcs else None), t, paths, st))
        out[name] = {"key": key, "on": on, "fields": p.get("fields") or {}, "finished": _list(p.get("finished")),
                     "relations": p.get("relations") or {}}
    return out


def _dtype(spec) -> str:
    if spec is None:
        return "any"
    if isinstance(spec, dict):
        if spec.get("values"):
            return "values"
        t = str(spec.get("type") or "")
        if not t:
            return "any"
    else:
        t = str(spec)
    t = t.strip()
    if t in ("number", "integer", "duration"):
        return "number"
    if t.startswith("list"):
        return "list"
    return t


def grade_materializations(doc: dict, events: list[dict], truth: dict, objs=None, kinds=None) -> dict:
    objs = objs if objs is not None else true_objects(truth, events)
    kinds = kinds if kinds is not None else true_kinds(truth, events, objs)
    hs = handlers(doc)
    by_fam = defaultdict(list)
    for i, e in enumerate(events):
        by_fam[(e.get("source"), e.get("type"))].append(i)
    per, mapping = {}, {}
    for _pass in (0, 1):                               # (twice: a relation's target mapped before it is graded)
      for name, h in hs.items():
          kf = h["key"][0] if h["key"] else None
          taken = []                                     # (event index, drafted key, drafted state)
          for src, typ, paths, st in h["on"]:
              path = paths.get(kf) if kf else None
              for f, idx in by_fam.items():
                  if f[1] == typ and (src is None or f[0] == src):
                      for i in idx:
                          k = (events[i].get("item") if path == "key" else _path(events[i].get("data") or {}, path)) \
                              if path else None
                          taken.append((i, None if k is None else str(k), st))
          votes = Counter()
          for i, k, _ in taken:
              for kind, key, _s in objs[i]:
                  if str(key) == k:
                      votes[kind] += 1
          if not votes:
              per[name] = {"kind": None, "events": len(taken)}
              continue
          kind = votes.most_common(1)[0][0]
          tk = kinds[kind]
          right = sum(1 for i, k, _ in taken if any(kk == kind and str(key) == k for kk, key, _s in objs[i]))
          in_fams = [(i, k) for i, k, _ in taken if (events[i].get("source"), events[i].get("type")) in tk["families"]]
          key_ok = sum(1 for i, k in in_fams if any(kk == kind and str(key) == k for kk, key, _s in objs[i]))
          smap: dict = defaultdict(Counter)
          for i, k, st in taken:
              for kk, key, s in objs[i]:
                  if kk == kind and str(key) == k and st is not None:
                      smap[st][s] += 1
          smap = {s: c.most_common(1)[0][0] for s, c in smap.items()}
          mapping[name] = {"kind": kind, "states": smap}
          dstates = {smap.get(st) for *_, st in h["on"] if st is not None} - {None}
          dends = {smap.get(s) for s in h["finished"]} - {None}
          rel_fields = {f: str(v.get("materialization") if isinstance(v, dict) else v)
                        for f, v in (h["relations"] or {}).items()}
          hfields = {}                                   # drafted field -> data paths
          for src, typ, paths, st in h["on"]:
              for f, p in paths.items():
                  if p.startswith("data."):
                      hfields.setdefault(p[5:].split(".")[0], f)
          types, rels = [], []
          for f, t in tk["fields"].items():
              dname = hfields.get(f, f)
              if t.startswith("ref:"):
                  target = t[4:]
                  got = rel_fields.get(dname)
                  ok = got is not None and any(m.get("kind") == target for p, m in mapping.items() if p == got) \
                      or (got is not None and got == target)
                  rels.append(1.0 if ok else 0.0)
                  types.append(1.0 if ok or _dtype(h["fields"].get(dname)) == "ref" else 0.0)
              else:
                  types.append(1.0 if _dtype(h["fields"].get(dname)) == t else 0.0)
          per[name] = {"kind": kind, "events": len(taken),
                       "key": round(key_ok / len(in_fams), 3) if in_fams else 0.0,
                       "states": round(_jac(dstates, tk["states"]), 3),
                       "ends": round(_jac(dends, tk["ends"]), 3) if tk["ends"] else None,
                       "types": _mean(types), "relations": _mean(rels),
                       "clean": round(right / len(taken), 3) if taken else None,
                       "drafted_states": sorted(dstates), "true_states": tk["states"], "drafted_ends": sorted(dends),
                       "true_ends": tk["ends"],
                       "foreign": sorted({f"{events[i]['source']}/{events[i]['type']}" for i, k, _ in taken
                                          if not any(kk == kind and str(key) == k for kk, key, _s in objs[i])})}
    best: dict = {}                                    # true kind -> its best materialization (most events of its own)
    for name, x in per.items():
        if x.get("kind") and (x["kind"] not in best or x["events"] > per[best[x["kind"]]]["events"]):
            best[x["kind"]] = name
    cols = {}
    for c in ("key", "states", "ends", "types", "relations", "clean"):
        vals = []
        for kind in kinds:
            p = best.get(kind)
            if p is None:
                vals.append(0.0 if c not in ("ends", "relations") or (kinds[kind]["ends"] if c == "ends" else
                                                                       any(t.startswith("ref:") for t in kinds[kind]["fields"].values())) else None)
            else:
                vals.append(per[p].get(c))
        cols[c] = _mean(vals)
    return {"found": round(len(best) / len(kinds), 3) if kinds else None,
            "extra": sorted(n for n in per if n not in best.values()),
            **cols, "per": per, "best": best, "mapping": mapping, "kinds": {k: {kk: v for kk, v in x.items()
                                                                               if kk not in ("keys", "families")}
                                                                          for k, x in kinds.items()}}


# ---- stocks and flows

def _true_stock_of(truth):
    return {(x["of"]["type"], x["of"]["state"]): s for s, x in (truth.get("stocks") or {}).items()
            if "type" in (x.get("of") or {})}


def true_flows(truth: dict, kinds: dict) -> dict:
    """``{FLOW: (kind, from state | None, to state)}``: a flow's from its ``from`` stock, its to its ``to`` stock or,
    into a cloud, the state its events set."""
    st = {s: (x["of"]["type"], x["of"]["state"]) for s, x in (truth.get("stocks") or {}).items()
          if "type" in (x.get("of") or {})}
    out = {}
    for f, x in (truth.get("flows") or {}).items():
        a, z = st.get(x.get("from")), st.get(x.get("to"))
        kind = (a or z or (None,))[0]
        to = z[1] if z else None
        if to is None:
            for fam in x.get("families") or []:
                src, _, typ = fam.rpartition("/")
                for k, kx in kinds.items():
                    for (s_, t_), v in kx["families"].items():
                        if t_ == typ and (src in ("", "*") or s_ == src) and (kind is None or k == kind):
                            kind, to = k, v["state"]
        if kind is None:
            continue                                   # (a quantity's flow: not graded here)
        out[f] = (kind, a[1] if a else None, to)
    return out


def grade_dynamics(doc: dict, truth: dict, proj: dict) -> dict:
    mapping = proj["mapping"]
    tstock = _true_stock_of(truth)
    stocks, skipped = {}, []
    for n, x in (doc.get("stocks") or {}).items():
        s = (x or {}).get("sensor") if isinstance(x, dict) else None
        if not (isinstance(s, dict) and s.get("materialization") and s.get("state") is not None):
            skipped.append(n)
            continue
        m = mapping.get(s["materialization"]) or {}
        sts = [m.get("states", {}).get(v) for v in _list(s["state"])]
        stocks[n] = (m.get("kind"), sts[0] if len(sts) == 1 else tuple(sorted(x for x in sts if x)))
    smatch = {n: tstock.get(v) for n, v in stocks.items()}
    found = {v for v in smatch.values() if v}
    live = [s for s, x in (truth.get("stocks") or {}).items() if "type" in (x.get("of") or {})]
    flows, fskipped = {}, []
    for n, x in (doc.get("flows") or {}).items():
        s = (x or {}).get("sensor") if isinstance(x, dict) else None
        if not (isinstance(s, dict) and s.get("materialization") and s.get("entering") is not None):
            fskipped.append(n)
            continue
        m = mapping.get(s["materialization"]) or {}
        smap = m.get("states", {})
        frm = s.get("from")
        if frm in (None, "outside") and x.get("from") in stocks:
            frm_t = stocks[x["from"]][1]
        else:
            frm_t = smap.get(frm) if frm not in (None, "outside") else None
        flows[n] = (m.get("kind"), frm_t, smap.get(_list(s["entering"])[0]))
    tflows = true_flows(truth, proj.get("kinds_full") or {})
    inv = defaultdict(list)
    for f, v in tflows.items():
        inv[v].append(f)
    fmatch = {}
    used = set()
    for n, v in flows.items():
        cand = [f for f in inv.get(v, []) if f not in used]
        if cand:
            fmatch[n] = cand[0]
            used.add(cand[0])
    nf = len(tflows)

    def prf(hit, got, true):
        p = hit / got if got else None
        r = hit / true if true else None
        return (round(p, 3) if p is not None else None), (round(r, 3) if r is not None else None)
    sinks = {(x["of"]["type"], x["of"]["state"]) for x in (truth.get("sinks") or {}).values()
             if "type" in (x.get("of") or {})}
    to_sink = sorted(n for n, v in stocks.items() if not smatch[n] and v in sinks)   # (a cloud kept as a stock:
    #                                                                     not wrong, dynscore's rule; neither counted)
    sP, sR = prf(len({n for n, v in smatch.items() if v}), len(stocks) - len(to_sink), len(live))
    sR = round(len(found) / len(live), 3) if live else None
    fP, fR = prf(len(fmatch), len(flows), nf)
    if not nf:                                         # (a truth that says no flow grades no flow's precision)
        fP = None
    if not live:
        sP = None
    return {"stocks.P": sP, "stocks.R": sR, "flows.P": fP, "flows.R": fR,
            "stocks": {n: {"as": list(v) if isinstance(v, tuple) else v, "true": smatch[n]} for n, v in stocks.items()},
            "flows": {n: {"as": list(v), "true": fmatch.get(n)} for n, v in flows.items()},
            "true_flows": {f: list(v) for f, v in tflows.items()}, "not_graded": skipped + fskipped, "to_sink": to_sink,
            "smatch": smatch, "fmatch": fmatch}


# ---- loops

def loops_of(doc: dict, says: dict | None = None) -> dict:
    """The model's loops, as ``e2escore.written`` reads them (an inferred ``external`` block), from the YAML alone:
    ``{BLOCK: {sensor, setpoint, acts_on, sign, lag_s, every_s, decides}}``; ``says`` (``{BLOCK: {decides, sign,
    lag_s, every_s}}``, a structure item's) fills what the YAML does not say."""
    blocks, goals, flows = doc.get("blocks") or {}, doc.get("goals") or {}, doc.get("flows") or {}
    ext = {n: x for n, x in blocks.items() if isinstance(x, dict) and x.get("type") == "external"}
    sets_goal = {o[5:]: n for n, x in ext.items() for o in _list(x.get("out")) if o.startswith("goal.")}
    out = {}
    for n, x in ext.items():
        ins = [i[5:] for i in _list(x.get("in")) if i.startswith("goal.")]
        g = goals.get(ins[0]) if ins else None
        ident = x.get("identify") if isinstance(x.get("identify"), dict) else {}
        sensor = str(ident.get("input") or "")
        sensor = sensor[6:] if sensor.startswith("stock.") else (g or {}).get("stock")
        m = re.search(r"-?\d+(?:\.\d+)?", str((g or {}).get("hold") or ""))
        setpoint = {"loop": sets_goal[ins[0]]} if ins and ins[0] in sets_goal else (float(m.group(0)) if m else None)
        acts = ["flow:" + o[5:] for o in _list(x.get("out")) if o.startswith("flow.")]
        sign = None
        for a in acts:
            db = " ".join(_list((flows.get(a[5:]) or {}).get("driven-by")))
            mm = re.search(r"([+-]?)\s*stock\." + re.escape(str(sensor)) + r"\b", db)
            if mm:
                sign = -1 if mm.group(1) == "-" else +1
        lag = re.search(r"at a lag of (\d+(?:\.\d+)?)s", str(x.get("description") or ""))
        extra = (says or {}).get(n) or {}
        dec = re.match(r"^(\S+), observed:", str(x.get("description") or ""))   # (modelling3's words on the block)
        out[n] = {"sensor": sensor, "setpoint": setpoint, "acts_on": acts,
                  # (the controller's own sign, as modelling3 said it, before a flow's driven-by: that is the valve's
                  #  response to the stock, not the controller's direction; insight wave2-1)
                  "sign": extra.get("sign") if extra.get("sign") is not None else sign,
                  "lag_s": extra.get("lag_s") if extra.get("lag_s") is not None else
                  (float(lag.group(1)) if lag else None),
                  "every_s": extra.get("every_s"),
                  "decides": extra.get("decides") or (dec.group(1) if dec else None)}
    return out


def lag_ranges(y: dict, ts: float = 1.0) -> list[tuple[float, float]]:
    """A true loop's lag as ranges, one a path (``lag_paths``: a setpoint change acted on at once, a disturbance at the
    next pass ...; else ``lag_range``; else ``lag_s`` as a point), in record seconds."""
    rs = [tuple(v) for v in (y.get("lag_paths") or {}).values() if isinstance(v, list | tuple) and len(v) == 2]
    if not rs and y.get("lag_range"):
        rs = [tuple(y["lag_range"])]
    if not rs and y.get("lag_s"):
        rs = [(y["lag_s"], y["lag_s"])]
    return [(float(a) * ts, float(b) * ts) for a, b in rs]


def lag_grade(lag, y: dict, ts: float = 1.0) -> float | None:
    """1 when the drafted lag lies in any of the true loop's paths' ranges (``lag_ranges``), else
    ``1 - |log2(lag / the nearest end)|`` floored at 0; None when either is not said."""
    rs = lag_ranges(y, ts)
    if not lag or lag <= 0 or not rs:
        return None
    best = 0.0
    for a, b in rs:
        if a <= lag <= b:
            return 1.0
        end = a if lag < a else b
        if end > 0:
            best = max(best, 1 - abs(math.log2(lag / end)))
        elif lag < 1.0:                                # (a range starting at 0 and a lag under a second: in it)
            return 1.0
    return max(0.0, best)


def lag_in_range(lag, y: dict, ts: float = 1.0, factor: float = 2.0) -> bool:
    """The drafted lag within any path's range, widened by ``factor`` each way (e2escore's ``lag_ok`` and blocker)."""
    return bool(lag) and any(a / factor <= lag <= b * factor for a, b in lag_ranges(y, ts))


def decoy_families(truth: dict) -> set:
    """The families of the truth's decoys (series that cause nothing, and controllers injected into a decoy stream
    whose decisions reach no stock any true loop senses): a loop deciding one is false by construction."""
    return {str(x.get("family")) for x in (truth.get("decoys") or {}).values() if isinstance(x, dict)
            and x.get("family")}


def _fam_in(dec: str, fams) -> bool:
    return any(dec == f or (f.startswith("*/") and dec.endswith(f[1:])) for f in fams)


def claim_counts(claims: list[dict], truth: dict, ts: float = 1.0) -> dict:
    """Claim-level counts (insight wave2-4): the loops the structure finder holds before any is drafted (``claims``:
    ``[{decides, sign, lag_s, every_s}]``, one a controller family), each read as true (its decisions are a true
    loop's: by the truth's ``decides``, or by behaviour where the truth has none, as aws's), a decoy (it decides a
    decoy family) or other (false). Drafting hides most false claims, so a precision gain is read here too."""
    tl = truth.get("loops") or {}
    dfam = decoy_families(truth)
    out = {"claims": len(claims), "true": 0, "decoy": 0, "other": 0, "true_loops": len(tl), "found": [], "false": []}
    by_dec = any(y.get("decides") for y in tl.values())
    matched = set()
    if not by_dec and tl:
        lp = grade_loops({f"c{i}": {"decides": c.get("decides"), "sign": c.get("sign"), "lag_s": c.get("lag_s"),
                                    "every_s": c.get("every_s")} for i, c in enumerate(claims)},
                         {**truth, "series": False}, None, ts)
        matched = {int(x["block"][1:]) for x in lp.get("per", {}).values()}
        out["found"] = sorted(lp.get("per", {}))
    for i, c in enumerate(claims):
        dec = str(c.get("decides") or "")
        if _fam_in(dec, dfam):
            out["decoy"] += 1
            out["false"].append(dec)
        elif (by_dec and any(_fam_in(dec, [str(y.get("decides") or "")]) for y in tl.values())) or i in matched:
            out["true"] += 1
            if by_dec:
                out["found"] += [l for l, y in tl.items() if _fam_in(dec, [str(y.get("decides") or "")])]
        else:
            out["other"] += 1
            out["false"].append(dec)
    out["found"] = sorted(set(out["found"]))
    out["R"] = round(len(out["found"]) / len(tl), 3) if tl else None
    out["P"] = round(out["true"] / len(claims), 3) if claims else None
    return out


def record_kind(decides: str) -> str:
    """The kind of record a loop decides by, as one word: its materialization's kind (``event-2.replica-set`` ->
    replicaset); empty when the decisions are a family alone (``source/type``)."""
    return re.sub(r"[^a-z0-9]", "", (str(decides).split("/") + ["", ""])[2].rpartition(".")[2].lower())


def behaviour_pairs(loops: dict, truth: dict, ts: float = 1.0, sign: bool = True) -> list[tuple]:
    """Candidate pairs ``(score, block, true loop)`` for a truth without series (aws, the held-out generator), by
    behaviour. A loop whose record kind some true loop acts by (``acts_words``) pairs only with those loops; else its
    decisions' type must be among those that show the true loop. When the kind or the type is shared by more than one
    true loop (aws's k8s.watch shows seven) its period or its lag must agree too: a shared feed alone names no
    controller.
    ``sign``: a direction agreeing breaks ties among pairs that qualify, never makes one (it is graded after)."""
    tl = truth.get("loops") or {}
    known = {w for y in tl.values() for w in (y.get("acts_words") or [])}
    pairs = []
    for n, x in loops.items():
        dec = str(x.get("decides") or "")
        typ = (dec.split("/") + [""])[1]
        kind = record_kind(dec)
        for l, y in tl.items():
            if kind and kind in known:
                if kind not in (y.get("acts_words") or []):
                    continue
                named = sum(1 for z in tl.values() if kind in (z.get("acts_words") or [])) == 1
            elif typ and typ in (y.get("shows") or []):
                named = sum(1 for z in tl.values() if typ in (z.get("shows") or [])) == 1
            else:
                continue
            per = bool(y.get("every_s") and x.get("every_s")
                       and abs(math.log(x["every_s"] / (y["every_s"] * ts))) <= math.log(2))
            lag = bool(lag_ranges(y) and x.get("lag_s") and lag_in_range(x["lag_s"], y, ts))
            if not (named or per or lag):
                continue
            sc = 1.0 + (3.0 if named else 0.0) + per + lag
            if sign and y.get("sign") is not None and x.get("sign") is not None and x["sign"] == y["sign"]:
                sc += 0.5
            pairs.append((sc, n, l))
    return pairs


# ---- loops by evidence: a truth whose controllers leave no decision record (heldout/nodec.py)

def _fam(f) -> str:
    """A family as ``source/type``: a discriminated one (``src/type{kind}``) or one said with its kind
    (``src/type/kind``) is its record's family."""
    f = re.sub(r"\{.*\}$", "", str(f or ""))
    return "/".join(f.split("/")[:2])


def evidence_of(doc: dict, loops: dict, says: dict | None = None) -> dict:
    """Each drafted loop's evidence, in record terms: ``{BLOCK: {"decides": {family, path}, "sensor": {family set,
    path}, "valves": {families}, "setpoint": {"field": path} | None}}``. A finder that says it (``says[BLOCK]
    ["evidence"]``, the shapes) is taken at its word; else it is read off the model: the sensor stock's (or
    auxiliary's) materialization and the field its SQL reads, the valves' materializations' families, the decisions' family."""
    hs = handlers(doc)
    view = {n.replace("-", "_"): n for n in hs}
    blocks = doc.get("blocks") or {}
    sec = {**(doc.get("auxiliaries") or {}), **(doc.get("stocks") or {})}

    def fams_of(pn, state=None):
        return {_fam(f"{a}/{t}") for a, t, _p, st in (hs.get(pn) or {}).get("on", ())
                if a and (state is None or st in _list(state))}

    def read(name):
        x = sec.get(name) if isinstance(sec.get(name), dict) else {}
        s_ = x.get("sensor") if isinstance(x.get("sensor"), dict) else {}
        if s_.get("materialization"):
            return fams_of(s_["materialization"], s_.get("state")), None
        q = s_.get("query") if isinstance(s_.get("query"), dict) else {}
        sql = str(q.get("sql") or "")
        pns = [view[v] for v in re.findall(r"\bFROM\s+([A-Za-z_][A-Za-z0-9_]*)", sql) if v in view]
        col = re.search(r"\b(?:AVG|SUM|MAX|MIN)\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)", sql)
        path = None
        fams = set()
        for pn in pns:
            fams |= fams_of(pn)
            for _a, _t, paths, _st in hs[pn]["on"]:
                if col and col.group(1) in paths:
                    path = paths[col.group(1)]
        return fams, path
    out = {}
    for n, x in loops.items():
        ev = ((says or {}).get(n) or {}).get("evidence")
        if ev:
            out[n] = {"decides": {"family": _fam(ev["decides"].get("family")), "path": ev["decides"].get("path")},
                      "sensor": ({_fam(ev["sensor"].get("family"))}, ev["sensor"].get("path")),
                      "valves": {_fam(v) for v in ev.get("valves") or ()}, "setpoint": ev.get("setpoint")}
            continue
        b = blocks.get(n) or {}
        ident = b.get("identify") if isinstance(b.get("identify"), dict) else {}
        inp = str(ident.get("input") or "").split(".", 1)[-1]
        sensor = read(inp) if inp else (set(), None)
        valves = set()
        dpath = None
        for o in _list(b.get("out")):
            if not str(o).startswith("flow."):
                continue
            f = (doc.get("flows") or {}).get(str(o)[5:]) or {}
            s_ = f.get("sensor") if isinstance(f.get("sensor"), dict) else {}
            if s_.get("materialization"):
                valves |= fams_of(s_["materialization"], s_.get("entering"))
            else:
                for end in (f.get("to"), f.get("from")):
                    if end:
                        fs, pth = read(str(end))
                        valves |= fs
                        dpath = dpath or pth      # (a stock of a field's level its changes count: the field decided)
        out[n] = {"decides": {"family": _fam(x.get("decides")), "path": dpath}, "sensor": sensor, "valves": valves,
                  "setpoint": None}
    return out


def _ev_hit(got: dict, want: dict) -> bool:
    """One piece of evidence (``{family, path}``) against the truth's: the family, and the field when the truth names
    one (a count of a family's objects is not a field of its records)."""
    fams = got["family"] if isinstance(got.get("family"), set) else {got.get("family")}
    return _fam(want["family"]) in fams and (want.get("path") is None or got.get("path") == want["path"])


def grade_by_evidence(loops: dict, truth: dict, doc: dict | None, says: dict | None, ts: float = 1.0) -> dict:
    """``grade_loops`` for a truth matched by evidence (``match: evidence``): a drafted loop is a true one when it
    decides where the true one's decisions show, or reads its sensor and acts through one of its valves. Per matched
    loop: ``decides``, ``sensor``, ``valves`` (Jaccard of the families), ``sign``, ``lag``, ``setpoint`` (a field of
    each object: the same field said). A loop deciding a decoy field (or reading only one) is a decoy."""
    tl = truth.get("loops") or {}
    ev = evidence_of(doc or {}, loops, says)
    dfs = truth.get("decoy_fields") or []
    pairs, decoy = [], []
    for n, e in ev.items():
        dec = e["decides"]
        sen = {"family": e["sensor"][0], "path": e["sensor"][1]}
        if any(_ev_hit(dec, d) and (d.get("path") is not None or dec.get("path") is None) for d in dfs) or \
                (e["sensor"][0] and any(_ev_hit(sen, d) and d.get("path") is not None for d in dfs)):
            decoy.append(n)
            continue
        for l, y in tl.items():
            w = y["evidence"]
            d_ok = _ev_hit(dec, w["decides"]) and (w["decides"].get("path") is None or dec.get("path") is not None)
            s_ok = any(_ev_hit(sen, s) for s in w["sensor"])
            tv = {_fam(v) for v in w["valves"]}
            vj = _jac(e["valves"], tv)
            if d_ok or (s_ok and vj > 0):
                pairs.append((2 * d_ok + 2 * s_ok + vj, n, l, d_ok, s_ok, vj))
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))
    match, used, per = {}, set(), {}
    for sc, n, l, d_ok, s_ok, vj in pairs:
        if n in match or l in used:
            continue
        match[n] = l
        used.add(l)
        x, y = loops[n], tl[l]
        lag_sc = lag_grade(x.get("lag_s"), y, ts)
        spt, spg = y.get("setpoint"), ev[n].get("setpoint")
        sp_sc = None
        if isinstance(spt, dict) and spt.get("field"):
            sp_sc = 1.0 if isinstance(spg, dict) and spg.get("field") == spt["field"] else 0.0
        per[l] = {"block": n, "decides": 1.0 if d_ok else 0.0, "sensor": 1.0 if s_ok else 0.0, "valves": round(vj, 3),
                  "sign": None if y.get("sign") is None else (1.0 if x.get("sign") == y["sign"] else 0.0),
                  "lag": None if lag_sc is None else round(lag_sc, 3), "setpoint": sp_sc, "lag_s": x.get("lag_s"),
                  "lag_true_s": y.get("lag_range"), "setpoint_got": spg, "setpoint_true": spt,
                  "sign_got": x.get("sign"), "sign_true": y.get("sign")}
    out = {"found": round(len(per) / len(tl), 3)}
    for c in ("decides", "sensor", "valves", "sign", "lag", "setpoint"):
        vals = [(per[l][c] if l in per else 0.0) for l in tl
                if not (l in per and per[l][c] is None)
                and not (c == "setpoint" and not (isinstance(tl[l].get("setpoint"), dict)
                                                  and tl[l]["setpoint"].get("field")))]
        out[c] = _mean(vals)
    out["per"] = per
    out["extra"] = sorted(n for n in loops if n not in match)
    out["decoy"] = sorted(decoy)
    out["P"] = round(len(match) / len(loops), 3) if loops else None
    out["evidence"] = {n: {"decides": e["decides"], "sensor": [sorted(e["sensor"][0]), e["sensor"][1]],
                           "valves": sorted(e["valves"])} for n, e in ev.items()}
    return out


def grade_loops(loops: dict, truth: dict, dyn: dict | None, ts: float = 1.0, doc: dict | None = None,
                says: dict | None = None) -> dict:
    tl = truth.get("loops") or {}
    if not tl:
        return {"found": None}
    if truth.get("match") == "evidence":
        return grade_by_evidence(loops, truth, doc, says, ts)
    pairs = []
    dfam = decoy_families(truth)
    # (a loop deciding a decoy family is false by construction: never matched to a true loop, whatever it senses)
    cand = {n: x for n, x in loops.items() if not _fam_in(str(x.get("decides") or ""), dfam)}
    if truth.get("series") and dyn is not None:
        smatch, fmatch = dyn["smatch"], dyn["fmatch"]
        for n, x in cand.items():
            s = smatch.get(x.get("sensor"))
            vs = {fmatch.get(a[5:]) for a in x.get("acts_on") or [] if a.startswith("flow:")} - {None}
            for l, y in tl.items():
                tv = {a[5:] for a in y.get("acts_on") or [] if a.startswith("flow:")}
                score = (2 if s == y.get("sensor") else 0) + (1 if vs & tv else 0)
                if score:
                    pairs.append((score, n, l, s == y.get("sensor"), _jac(vs, tv)))
    else:
        pairs = [(sc, n, l, None, None) for sc, n, l in behaviour_pairs(cand, truth, ts)]
    pairs.sort(key=lambda p: -p[0])
    match, used = {}, set()
    for sc, n, l, sok, vj in pairs:
        if n in match or l in used:
            continue
        match[n] = (l, sok, vj)
        used.add(l)
    per = {}
    for n, (l, sok, vj) in match.items():
        x, y = loops[n], tl[l]
        lag_t = (y.get("lag_s") or 0) * ts
        lag_sc = lag_grade(x.get("lag_s"), y, ts)
        sp, spt = x.get("setpoint"), y.get("setpoint")
        sp_sc = None
        if isinstance(spt, int | float):
            sp_sc = 0.0 if not isinstance(sp, int | float) else max(0.0, 1 - abs(sp - spt) / max(1e-9, abs(spt)))
        elif isinstance(spt, dict):
            sp_sc = 1.0 if isinstance(sp, dict) else 0.0
        per[l] = {"block": n, "sensor": None if sok is None else (1.0 if sok else 0.0), "valves": vj,
                  "sign": None if y.get("sign") is None else (1.0 if x.get("sign") == y["sign"] else 0.0),
                  "lag": None if lag_sc is None else round(lag_sc, 3), "setpoint": None if sp_sc is None else round(sp_sc, 3),
                  "lag_s": x.get("lag_s"), "lag_true_s": lag_t or y.get("lag_range"), "setpoint_got": sp,
                  "setpoint_true": spt, "sign_got": x.get("sign"), "sign_true": y.get("sign")}
    out = {"found": round(len(per) / len(tl), 3)}
    for c in ("sensor", "valves", "sign", "lag", "setpoint"):
        vals = [(per[l][c] if l in per else 0.0) for l in tl
                if not (l in per and per[l][c] is None) and not (c in ("sensor", "valves") and not truth.get("series"))
                and not (c == "setpoint" and not isinstance(tl[l].get("setpoint"), int | float | dict))]
        out[c] = _mean(vals)
    out["per"] = per
    out["extra"] = sorted(n for n in loops if n not in match)
    out["decoy"] = sorted(n for n in loops if n not in match and _fam_in(str(loops[n].get("decides") or ""), dfam))
    # (precision: the drafted loops that are true ones; none drafted: nothing to grade)
    out["P"] = round(sum(1 for n in loops if n in match) / len(loops), 3) if loops else None
    return out


# ---- all of it

def grade(doc: dict, events: list[dict], truth: dict, loops: dict | None = None, says: dict | None = None) -> dict:
    """The per-part grades of a drafted model (``doc``: its YAML, parsed) against ``truth`` (the common form) on the
    record ``events`` (world events, each ``{source, type, time, data}``). ``loops``: the drafted loops as
    ``loops_of`` gives them (read from ``doc`` when None)."""
    ts = float(truth.get("time_scale") or 1.0)
    objs = true_objects(truth, events)
    kinds = true_kinds(truth, events, objs)
    pj = grade_materializations(doc, events, truth, objs, kinds) if kinds else None
    if pj is not None:
        pj["kinds_full"] = kinds
    dyn = grade_dynamics(doc, truth, pj) if pj is not None else None
    lp = grade_loops(loops if loops is not None else loops_of(doc, says), truth, dyn, ts, doc=doc, says=says)
    parts = {p: None for p in PARTS}
    if pj is not None:
        for c in ("found", "key", "states", "ends", "types", "relations", "clean"):
            parts[f"proj.{c}"] = pj.get(c)
    if dyn is not None:
        for c in ("stocks.P", "stocks.R", "flows.P", "flows.R"):
            parts[c] = dyn[c]
    for c in ("found", "P", "sensor", "valves", "sign", "lag", "setpoint", "decides"):
        parts[f"loops.{c}"] = lp.get(c)
    if pj is not None:
        pj = {k: v for k, v in pj.items() if k != "kinds_full"}
    if dyn is not None:
        dyn = {k: v for k, v in dyn.items() if k not in ("smatch", "fmatch")}
    return {"parts": parts, "detail": {"materializations": pj, "dynamics": dyn, "loops": lp}}


SHORT = {"proj.found": "pj", "proj.key": "key", "proj.states": "sts", "proj.ends": "end", "proj.types": "typ",
         "proj.relations": "rel", "proj.clean": "cln", "stocks.P": "stP", "stocks.R": "stR", "flows.P": "flP",
         "flows.R": "flR", "loops.found": "lp", "loops.P": "lpP", "loops.sensor": "lsen", "loops.valves": "lval", "loops.sign": "lsgn",
         "loops.lag": "llag", "loops.setpoint": "lsp", "loops.decides": "ldec"}


def summarise(rows: list[tuple[str, dict]], keys=PARTS) -> list[tuple[str, dict]]:
    """Several runs of one case (seeds, repeats) as two rows: the mean of each part over the runs that grade it and
    its spread (max - min), labelled ``CASE mean(n)`` and ``CASE spread``; a case run once gives none. A one-seed
    difference is read against the spread before it is believed (simulate-2: a no-op passes 9 runs 6% of the time)."""
    by: dict = defaultdict(list)
    for lab, ps in rows:
        by[lab].append(ps)
    out = []
    for lab, pss in by.items():
        if len(pss) < 2:
            continue
        mean, spread = {}, {}
        for k in keys:
            vs = [p.get(k) for p in pss if isinstance(p.get(k), int | float) and not isinstance(p.get(k), bool)]
            mean[k] = round(sum(vs) / len(vs), 3) if vs else None
            spread[k] = round(max(vs) - min(vs), 3) if len(vs) > 1 else None
        out += [(f"{lab} mean({len(pss)})", mean), (f"{lab} spread", spread)]
    return out


def table(rows: list[tuple[str, dict]], extra: tuple = ()) -> str:
    """``rows``: ``(label, parts)`` (``extra``: more columns, each ``(name, key)`` read from the parts dict)."""
    cols = [SHORT[p] for p in PARTS] + [e[0] for e in extra]
    keys = list(PARTS) + [e[1] for e in extra]

    def f(v):
        return "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))
    body = [[lab] + [f(p.get(k)) for k in keys] for lab, p in rows]
    w = [max(len(c), *(len(b[i + 1]) for b in body)) if body else len(c) for i, c in enumerate(cols)]
    lw = max([3] + [len(b[0]) for b in body])
    out = ["case".ljust(lw) + "  " + "  ".join(c.rjust(w[i]) for i, c in enumerate(cols))]
    out += [b[0].ljust(lw) + "  " + "  ".join(b[i + 1].rjust(w[i]) for i in range(len(cols))) for b in body]
    return "\n".join(out)


LEGEND = ("pj: true kinds found; key, sts, end, typ, rel, cln: materializations' key, states, end states, field types, "
          "relations, no foreign events; stP/stR, flP/flR: stocks' and flows' precision and recall; lp: loops found; "
          "lpP: drafted loops that are true ones (precision); "
          "lsen, lval, lsgn, llag, lsp: a true loop's sensor, valves, sign, lag (1 inside any path's range), setpoint "
          "(0 when not found)")
