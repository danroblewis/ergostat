"""A drafted observed loop judged on held-out time (SPEC §12e3a; docs/proposals/joint-structure-search.md §14, item 5):
the judge's replay cannot judge a loop (a controller ergostat does not run has no law in the replay), so its own claim
is tested instead, on the record after the change was made: that the controller's decisions follow the stock it senses
as its fit said.

The change carries ``loop`` (``dyndraft.loop_drafts``): the controller's family (its records), its valves' kinds of
event and each one's effect on what it senses, the sensed stock, its lag, and the line its decisions followed before
the change was made, ``action = a + b·level``. On each of its records since (at most ``MOST``): the level the stock's
own sensor read at the lag before it, and its action, the valve events within its ``window`` after it, signed (or the
number its records carry that dyninfer fitted as its decision, ``field``: a staffing level's desired count); a
decision its valves' sources capped (it moved all they held: ``sources``) says nothing of the level and is left out. The fit is
then **held out**: its skill ``1 - SSE/SST`` against the held-out actions' own mean (a controller that ignores the
level). It passes with ``LEAST`` decisions or more and a skill of ``PASS`` or more, the slope the same sign; it fails
with ``GIVE_UP`` decisions and a skill of 0 or less (or the slope reversed); else it waits. An outer loop (a cascade's,
its action the setpoint it hands on) is judged the same way on that setpoint (``field``, or its change over
``change`` records: an integral controller moving its setting by the error) against the level it senses, held out
(the owner, 2026-12-06: a cascade's outer loop drafted and written); one on a reading its records carry
(``loop.reading``: an HPA's CPU) is held out on that reading object by object (``_held_out_read``); one drafted with no
fit of its own passes once its records go on and is the owner's to write (``loop.owner``). A loop the shapes found
(``loop.shape``: a convergence, a scaler law, a reaction; ``shapedraft``) is found again by the shapes finder on its
families' record held out, or fails once as much record as it was found on does not show it (``_held_out_shape``).

The change pipeline verifies a written loop the same way on the record since it was written (``verify``), so a loop
whose decisions stopped following its stock regresses and is reverted by policy (``changepipe.verify``)."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

WINDOW = 10.0          # a valve's event follows its controller's record within this many seconds (dyninfer's)
LEAST = 12             # held-out decisions before a verdict
GIVE_UP = 48           # ... and before a failure
PASS = 0.1             # the held-out skill a loop passes at
MOST = 2000            # records read at most
READ_BEFORE = 600.0    # (s) a read loop's records read from this long before the hold-out (each object's one before)
TIE = 1e-3             # (s) the level a record read: just before the record's own instant (dyninfer's loops.TIE)


def window(loop: dict) -> float:
    """How long after a record its valves' events are its action: the window the fit was made with (``window_s``,
    dyninfer's on the record's own clock), else ``WINDOW`` and at most a tenth of its period (a dispatcher deciding
    every 6 s: the next decision's starts are not this one's)."""
    if loop.get("window_s"):
        return float(loop["window_s"])
    p = float(loop.get("period_s") or 0.0)
    return min(WINDOW, p / 10) if p > 0 else WINDOW


def _series(spec, stock: str) -> str | None:
    st = spec.stocks.get(stock)
    if st is None or not st.sensors:
        return None
    return next(iter(st.sensors.values())).series


def records(p, spec, fam, since: float, until: float | None = None, n: int = MOST) -> list[dict]:
    """The controller's records: its family's events (``[source, type]``), or those of them the model's materialization
    reads as its kind (``[source, type, "materialization.kind"]``: a family dyninfer told apart by the model's kinds,
    ``record.kinds_of``)."""
    got = p.events.query(n=n if len(fam) == 2 else n * 20, source=fam[0], type=fam[1], since=since, until=until) or []
    if len(fam) == 2:
        return got
    proj, _, kind = str(fam[2]).partition(".")
    if kind.endswith("-rest"):                       # (dyninfer's records of that kind no object's life is made of:
        kind = kind[:-5]                             #  ``record.REST``; read as the kind, the objects' events with them)
    k = (spec.items or {}).get(proj)
    if k is None:
        return []
    out = []
    for e in got:
        try:
            ek = k.kind_of(e) if k.reads(e) else None
        except Exception:                            # noqa: BLE001  (an event its fold cannot read: not its kind)
            ek = None
        if ek is not None and ek.name == kind:
            out.append(e)
    return out[:n]


def held_out(p, spec, loop: dict, since: float, until: float) -> dict:
    """The loop's decisions on ``[since, until]``, its fit's held-out skill on them: ``{n, skill, slope, why}``."""
    fam = loop.get("decides")
    fit = loop.get("fit")
    if not isinstance(fam, list) or len(fam) not in (2, 3) or not fit:
        return {"n": 0, "skill": None, "why": "its fit was not kept (an outer loop, or too few decisions before)"}
    a, b = float(fit[0]), float(fit[1])
    ser = _series(spec, str(loop.get("sensor")))
    if ser is None:
        return {"n": 0, "skill": None, "why": f"stock {loop.get('sensor')} has no sensor in the model"}
    lag = float(loop.get("lag_s") or 0.0)
    win = window(loop)
    recs = records(p, spec, fam, since, until)
    marks = []
    for (f, sign) in loop.get("valve_types") or []:
        for e in records(p, spec, list(f), since, until + win, n=MOST * 4):
            marks.append((float(e["time"]), float(sign)))
    marks.sort()
    ts = [t for t, _ in marks]
    pts = p.measurements.range(ser, since - lag - 3600.0, until) or []
    pts = sorted(pts)
    pt = [t for t, _ in pts]
    srcs = []                                        # (its valves' sources: a decision they capped is not judged)
    for s_ in loop.get("sources") or []:
        sr = _series(spec, str(s_))
        got_ = sorted(p.measurements.range(sr, since - 3600.0, until) or []) if sr else []
        if got_:
            srcs.append(([t for t, _ in got_], [v for _, v in got_]))
    if loop.get("owned"):
        return _held_out_owned(p, spec, loop, fam, since, until, (a, b))
    xs, ys, capped = [], [], 0
    field = loop.get("field")
    k = int(loop.get("change") or 0)
    if field and k:                                  # (an outer loop moving its setting by the error: the change over
        vals = sorted((float(e["time"]), v) for e in recs   # k records, at the record before it, as dyninfer reads it)
                      for v in [_path(e.get("data"), str(field))] if v is not None)
        for j in range(k, len(vals)):
            t = vals[j - 1][0]
            i = bisect_right(pt, t - lag - TIE)
            if i:
                xs.append(pts[i - 1][1])
                ys.append((vals[j][1] - vals[j - k][1]) / k)
        recs = []
    for e in recs:
        t = float(e["time"])
        i = bisect_right(pt, t - lag - TIE)          # (what it read: before the moves stamped with its record)
        if not i:
            continue
        if field:                                    # (its decision a number its records carry: never capped)
            v = _path(e.get("data"), str(field))
            if v is not None:
                xs.append(pts[i - 1][1])
                ys.append(v)
            continue
        lo, hi = bisect_left(ts, t), bisect_right(ts, t + win)
        act = sum(s for _, s in marks[lo:hi])
        if srcs:
            held = sum(vs[k - 1] for tt, vs in srcs for k in [bisect_right(tt, t - TIE)] if k)
            if abs(act) >= held:
                capped += 1
                continue
        xs.append(pts[i - 1][1])
        ys.append(act)
    n = len(xs)
    if n < 2:
        return {"n": n, "skill": None, "why": f"{n} decisions held out"}
    my = sum(ys) / n
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    mx = sum(xs) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
    skill = 1 - sse / sst if sst > 0 else None
    return {"n": n, "skill": None if skill is None else round(skill, 4), "slope": round(slope, 4),
            "fitted_slope": round(b, 4), "capped": capped, "why": None}


def _text(data, path: str) -> str | None:
    for k in path.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(k)
    return data if isinstance(data, str) else None


def _held_out_owned(p, spec, loop: dict, fam: list, since: float, until: float, fit: tuple) -> dict:
    """A loop whose decisions are the objects its controller makes and ends (dyninfer's ``loops.owned_passes``: a
    ReplicaSet's pods), held out object by object: the moves of its valves (``owned.valves``: the kinds of event, their
    sign, the word naming the object each moves) of each object its records name (``owned.key``), grouped into passes
    (``owned.gap`` apart at most), each pass since one decision, its action their sum, against ``a + b·error``: the
    setpoint the object's own latest record held (``owned.setpoint``, up to ``early`` after the pass's last move,
    as dyninfer reads it: ``loops.OWNED_END``) less the object's
    live count before the pass (its moves since the record began)."""
    from .dyninfer.loops import OWNED_END
    ow = loop["owned"]
    a, b = fit[0], fit[1]
    early, gap = float(ow.get("early") or 0.0), float(ow.get("gap") or 10.0)
    held: dict = {}
    for e in records(p, spec, fam, 0.0, until + early):
        nm, v = _text(e.get("data"), str(ow["key"])), _path(e.get("data"), str(ow["setpoint"]))
        if nm is not None and v is not None:
            held.setdefault(nm, []).append((float(e["time"]), v))
    for v in held.values():
        v.sort()
    moves: dict = {}
    done: set = set()
    for f, sign, kb, *rest in ow.get("valves") or []:
        flow = rest[0] if rest and isinstance(rest[0], dict) else None
        got = _folded_moves(p, spec, flow, until, str(kb)) if flow else None
        if got is not None:                          # (its moves as its materialization folds them: each object's own)
            k_ = (str(flow), str(kb))
            if k_ in done:
                continue                             # (one flow of several kinds of event: read once)
            done.add(k_)
            for t, data in got:
                nm = data["_named"] if "_named" in data else _text(data, str(kb))
                if nm in held:
                    moves.setdefault(nm, []).append((t, float(sign)))
            continue
        for e in records(p, spec, list(f), 0.0, until, n=MOST * 4):
            nm = _text(e.get("data"), str(kb))
            if nm in held:
                moves.setdefault(nm, []).append((float(e["time"]), float(sign)))
    xs, ys = [], []
    for nm, ms in moves.items():
        ms.sort()
        hs = held[nm]
        ht = [t for t, _ in hs]
        lv, cur = 0.0, None
        passes = []
        for t, sg in ms:
            if cur is not None and t - cur[3] <= gap:
                cur[1] += sg
                cur[3] = t
            else:
                if cur is not None:
                    passes.append(cur)
                cur = [t, sg, lv, t]
            lv += sg
        if cur is not None:
            passes.append(cur)
        for t, y, lv0, end in passes:
            if t < since:
                continue
            j = bisect_right(ht, (end if OWNED_END else t) + early)
            if not j:
                continue
            xs.append(hs[j - 1][1] - lv0)
            ys.append(y)
    n = len(xs)
    if n < 2:
        return {"n": n, "skill": None, "why": f"{n} decisions held out"}
    my = sum(ys) / n
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    mx = sum(xs) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
    skill = 1 - sse / sst if sst > 0 else None
    return {"n": n, "skill": None if skill is None else round(skill, 4), "slope": round(slope, 4),
            "fitted_slope": round(b, 4), "capped": 0, "why": None, "on": "error, object by object"}


def _folded_moves(p, spec, flow: dict, until: float, word: str | None = None) -> list[tuple[float, dict]] | None:
    """An owned valve's moves read by folding its materialization over its families' events up to ``until``: ``[(time,
    the data of the event that moved the object)]``, the moves out of ``from`` (None: an object made) into ``to``
    (None: an end, ``sink`` when said); None when the materialization is not in the model (its kinds of event are read
    instead). A move is its object's own, whatever kind of event made it: a pod made by the change that overtook its
    ADDED in the record is still one pod made. ``word``: the path naming the object's owner (its ``app``); a move made
    by an event that does not say it (a pod first seen in a kubelet Event about it, before its own ADDED) is named by
    what the object's other events say, as dyninfer names an object by all its events (``loops.lives``)."""
    from ..spec import workbench as wb
    kind = (spec.items or {}).get(str(flow.get("materialization")))
    if kind is None:
        return None
    evs = []
    for fam in flow.get("families") or []:
        evs += p.events.query(n=MOST * 20, source=fam[0], type=fam[1], since=0.0, until=until) or []
    evs.sort(key=lambda e: (float(e["time"]), e.get("seq") or 0))
    try:
        items, *_ = wb.fold_all(kind, evs, history=False)
    except Exception:                                # noqa: BLE001  (a materialization that cannot fold: its kinds read)
        return None
    data = {e["id"]: e.get("data") for e in evs}
    named: dict = {}                                 # (each object's word, from any of its events that says it)
    if word:
        for e in evs:
            w = _text(e.get("data"), word)
            if w is None:
                continue
            try:
                k = kind.key_of(e)
            except Exception:                        # noqa: BLE001  (an event its fold cannot key: none)
                k = None
            if k is not None:
                named.setdefault(str(k), w)
    a, b, sink = flow.get("from"), flow.get("to"), flow.get("sink")
    out = []
    for key, it in items.items():
        for m in it.moves:
            fr, to = m.get("from"), m.get("to")
            if fr != a or fr == to:
                continue
            if (b is not None and to != b) or (b is None and (to is None or (sink and to != sink))):
                continue
            d = data.get(m.get("event")) or {}
            if word and _text(d, word) is None and str(key) in named:
                d = {"_named": named[str(key)]}
            out.append((float(m.get("time") or 0.0), d))
    return out


def _path(data, path: str) -> float | None:
    """A number at a dotted path of an event's data (dyninfer's ``record.numbers``: ``x[0]`` a list of one's map)."""
    for k in path.split("."):
        one = k.endswith("[0]")
        if one:
            k = k[:-3]
        if not isinstance(data, dict):
            return None
        data = data.get(k)
        if one:
            data = data[0] if isinstance(data, list) and len(data) == 1 else None
    return float(data) if isinstance(data, int | float) and not isinstance(data, bool) else None


def _held_out_read(p, spec, loop: dict, fam: list, since: float, until: float) -> dict:
    """A loop whose controller's records carry what it read beside the level it hands on (dyninfer's
    ``loops.read_loop``: an autoscaler's CPU and replicas), held out object by object: each record since of each
    object (``reading.key``) its level's change from the object's record before (``reading.form``: in its units, or
    as a share of the level), against ``a + b·reading`` of the same record or the one before (``reading.lag``), a
    record at one of its bounds (``reading.bounds``) left out, as it was fitted."""
    rd = loop["reading"]
    a, b = rd["fit"]
    per: dict = {}
    for e in records(p, spec, fam, since - READ_BEFORE, until):     # (each object's record before the first held out)
        nm = _text(e.get("data"), str(rd["key"]))
        d, r = _path(e.get("data"), str(rd["decision"])), _path(e.get("data"), str(rd["reading"]))
        if nm is None or d is None or r is None:
            continue
        per.setdefault(nm, []).append((float(e["time"]), d, r, [_path(e.get("data"), str(x)) for x in rd["bounds"]]))
    xs, ys = [], []
    k = int(rd.get("lag") or 0)
    for rows in per.values():
        rows.sort(key=lambda x: x[0])
        for i in range(max(1, k), len(rows)):
            t, d, _r, bs = rows[i]
            dp, r = rows[i - 1][1], rows[i - k][2]
            if t < since or any(x is not None and d == x for x in bs):
                continue
            if rd.get("form") == "ratio":
                if dp <= 0:
                    continue
                y = d / dp - 1.0
            else:
                y = d - dp
            xs.append(r)
            ys.append(y)
    n = len(xs)
    if n < 2 or not any(ys):
        return {"n": n, "skill": None, "why": f"{n} decisions held out, none moved its level"}
    my = sum(ys) / n
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    mx = sum(xs) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
    skill = 1 - sse / sst if sst > 0 else None
    return {"n": n, "skill": None if skill is None else round(skill, 4), "slope": round(slope, 4),
            "fitted_slope": round(b, 4), "capped": 0, "why": None, "on": "its reading, object by object"}


SHAPE_EVENTS = 50_000   # a shape's families' events read at most, each, to find it again on the record held out
SHAPE_AGAIN = 0.1       # ... found again only once the record held out grew by this share of the span it was found on
_SHAPES_SEEN: dict = {}  # (its key, since) -> (until, what it found): the last search, kept while the record grows little


def _held_out_shape(p, spec, loop: dict, since: float, until: float) -> dict:
    """A loop the shapes found (``dyninfer.shapes``: a convergence, a scaler law, a reaction; ``loop.shape``) found
    again on the record held out: the shapes finder over its families' events since, the same shape strong enough to
    draft (its key) or not. ``{n, span_s, again, seen}``."""
    import re as _re
    from . import shapedraft as sd
    from .dyninfer import shapes as sh
    key = str(loop.get("key") or "")
    wall = max(0.0, float(until) - float(since))
    kept = _SHAPES_SEEN.get((key, since))
    if kept and wall - kept[0] < SHAPE_AGAIN * float(loop.get("span_s") or wall or 1.0):
        return kept[1]
    pairs = []
    for f in loop.get("families") or []:
        mt = _re.match(r"^([^/]*)/([^{]*)", str(f))
        if mt and mt.groups() not in pairs:
            pairs.append(mt.groups())
    evs: list[dict] = []
    start = float(since)
    for src, typ in pairs:
        got_f = p.events.query(n=SHAPE_EVENTS, source=src, type=typ, since=since, until=until) or []
        if len(got_f) >= SHAPE_EVENTS:               # (the newest SHAPE_EVENTS only: the record read starts later)
            start = max(start, min(float(e["time"]) for e in got_f))
        evs += got_f
    if start > float(since):                         # (each family read over the same span, so none looks missing)
        evs = [e for e in evs if float(e["time"]) >= start]
    # the span it fails on is the record read, not the wall clock since: past the cap, a family's older events are
    # not read, and a shape found on hours of record is not failed on the last minutes of it
    span = max(0.0, float(until) - start)
    got = {"n": len(evs), "span_s": round(span, 1), "again": False, "seen": False}
    if evs:
        try:
            ds = sd.drafts(sh.find(evs))["dynamics"]
        except Exception as e:                       # noqa: BLE001  (said: not found again this time)
            got["why"] = f"the shapes finder failed ({type(e).__name__}: {e})"
            ds = []
        mine = [d for d in ds if d["key"] == key]
        got["seen"] = bool(mine)
        got["again"] = any(d.get("raw") for d in mine)
    _SHAPES_SEEN[(key, since)] = (wall, got)
    return got


def shape_verdict(got: dict, loop: dict) -> tuple[str | None, str]:
    """Passed when the shape is found again, strong, on the record held out; failed when a record held out as long as
    the one it was found on does not show it; else it waits."""
    shape, need = loop.get("shape") or "shape", float(loop.get("span_s") or 0.0)
    if got.get("again"):
        return "passed", (f"the {shape} was found again on the record held out ({got['n']} of its families' events "
                          f"over {got['span_s']:.0f}s), as strong as it was drafted on")
    if need and got.get("span_s", 0.0) >= need:
        return "failed", (f"the {shape} was not found again on {got['span_s']:.0f}s of record held out, as long as "
                          f"it was found on" + (" (seen, too weak to draft)" if got.get("seen") else ""))
    return None, (f"the {shape} not found again yet on {got.get('span_s', 0):.0f}s held out; it needs "
                  f"{need:.0f}s of record to fail")


def verdict(got: dict, fit_slope: float | None) -> tuple[str | None, str]:
    n, sk = got.get("n") or 0, got.get("skill")
    if sk is None:
        return (None, got.get("why") or "no variation held out yet") if n < GIVE_UP else \
            ("inconclusive", f"{n} decisions held out, and the level it senses did not vary: nothing to judge by")
    same = fit_slope is None or got.get("slope", 0.0) * fit_slope > 0
    said = (f"its decisions on the record held out ({n}) follow the level it senses with skill {sk:g} against a "
            f"controller that ignores it (the slope {got.get('slope')} held out, {fit_slope} before)")
    if n >= LEAST and sk >= PASS and same:
        return "passed", said
    if n >= GIVE_UP and (sk <= 0 or not same):
        return "failed", said
    return None, said + f"; it needs {LEAST if n < LEAST else GIVE_UP} decisions"


def judged(p, x: dict, spec) -> tuple[str | None, str, dict]:
    """A drafted loop judged on the record since it was made: ``(verdict or None to wait, why, evidence)``."""
    import time
    from . import trial as tr
    loop = x.get("loop") or {}
    new = [f for f in (x.get("findings") or {}).get("new") or [] if not f.startswith(("size-unknown", "external-"))]
    if new:
        return "failed", f"check finds what it did not before: {', '.join(new[:4])}", {"new_findings": new}
    try:
        tr.spec_after(p, tr.edits_of(x))
    except tr.TrialError as e:
        return "failed", f"its edit no longer applies ({e})", {}
    since = float(x.get("made") or x.get("created") or time.time())
    if loop.get("shape"):                      # (a shape's loop: found again on the record held out, or not)
        got = _held_out_shape(p, spec, loop, since, time.time())
        v, why = shape_verdict(got, loop)
        return v, why, got
    if loop.get("outer") and (loop.get("reading") or {}).get("fit") and isinstance(loop.get("decides"), list):
        # (an outer loop on a reading its records carry: its decisions held out on it, as any loop's)
        got = _held_out_read(p, spec, loop, loop["decides"], since, time.time())
        v, why = verdict(got, float(loop["reading"]["fit"][1]))
        return v, f"an outer loop on the reading its records carry: {why}", got
    if loop.get("outer") and not (loop.get("fit") and loop.get("field")):   # (an outer loop drafted with no fit of
        fam = loop.get("decides")              # its own: passes once its records go on, and is the owner's; one with a
        #                                        fit is judged on the setpoint it hands on, held out, below)
        n = len(records(p, spec, fam, since, n=LEAST)) if isinstance(fam, list) else 0
        if n < LEAST:
            return None, f"an outer loop: {n} of its records since it was made, {LEAST} wanted", {"n": n}
        return "passed", (f"an outer loop: its records go on ({n} since it was made), and the inner goal it sets is in "
                          f"the model; whether it is the loop you run is yours to say (its inner loop is judged by its "
                          f"decisions held out)"), {"n": n}
    moved = measured_since(p, spec, str(loop.get("sensor")))
    if moved and moved > since:                # what it senses was measured otherwise before: judged from then on
        since = moved
    got = held_out(p, spec, loop, since, time.time())
    v, why = verdict(got, (loop.get("fit") or [None, None])[1])
    if moved and moved >= since:
        why += f" (held out since {loop.get('sensor')} was last measured anew, {time.time() - moved:.0f}s ago)"
        got["since"] = since
    return v, why, got


def measured_since(p, spec, stock: str) -> float | None:
    """When what ``stock`` reads last changed: the latest change written that touches the stock or the materialization its
    sensor counts (``items.NAME``; a materialization healed to take a kind of event it missed, so that failed jobs stop
    counting as rendering). Its readings before then measured something else, and judge nothing of a loop on it."""
    st = spec.stocks.get(stock)
    refs = {f"stock.{stock}"} | {f"items.{(s.items or {}).get('kind')}" for s in (st.sensors.values() if st else ())
                                 if (s.items or {}).get("kind")}
    from . import proposals as pr
    at = None
    for y in pr.stored(p).values():
        if y["state"] not in pr.WRITTEN or not y.get("decided"):
            continue
        said = {*(y.get("parts") or []), *((y.get("subject") or {}).get("refs") or []), *str(y.get("target") or "").split(", ")}
        if said & refs:
            at = max(at or 0.0, float(y["decided"]))
    return at


def verify(p, spec, x: dict, since: float, until: float) -> tuple[str | None, str]:
    """A written loop on the record since it was written (the change pipeline's verify): verified, regressed or None."""
    loop = x.get("loop") or {}
    if loop.get("shape"):
        v, why = shape_verdict(_held_out_shape(p, spec, loop, since, until), loop)
    elif loop.get("outer") and (loop.get("reading") or {}).get("fit") and isinstance(loop.get("decides"), list):
        got = _held_out_read(p, spec, loop, loop["decides"], since, until)
        v, why = verdict(got, float(loop["reading"]["fit"][1]))
    else:
        got = held_out(p, spec, loop, since, until)
        v, why = verdict(got, (loop.get("fit") or [None, None])[1])
    return {"passed": "verified", "failed": "regressed"}.get(v or "", None), why
