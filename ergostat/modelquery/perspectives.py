"""The perspectives a person takes on a running system (the owner, 2026-12-05: "what progress has been made; a
timeline of what happened since I last looked; predictions of the system's future state; what is important"), each a
step of the model query, asked on the Query page or in any panel (docs/stories/16 to 19; their four default
dashboards were removed by the owner on 2026-12-06: "i was asking to use these as guidance in developing the Query
system"):

- ``focus on (Q)`` (a select step, narrowing): the parts Q names, and what matters around them: the loops through
  them, the flows feeding and draining their stocks and the stocks at those flows' other ends, and the goals on those
  stocks with their loops. Ranked (``via`` says why each is kept), never more than the input.
- ``happened`` (from a slice): what happened to its parts in the window, a row a happening, grouped by part and in
  time: goals that went off or came back, alarms, items that arrived, moved and finished, decisions asked, runs that
  failed. With ``since 15m`` (or ``since $looked``) before it, *since I last looked*.
- ``forecast`` (from a slice): each stock (and auxiliary) projected ahead from its level over the window: a straight
  line fitted to the window's levels (its slope is the net flow), its band two standard errors of that slope, and
  when, at that rate, it reaches its goal's bound, or empty. The method is said in each row.
- ``progress`` (from a slice): each goal, how far it is from its setpoint now and at the window's start, how fast the
  gap is closing, when it would close at that speed, and how many items of what its stock counts finished.

Every number here is computed (ergostat's own: the class ``computed``) from readings the model query already reads:
the level series ``show level over the window`` asks, the moment's snapshot, the item index's ``transitions``."""

from __future__ import annotations

import math

from . import rows as R
from .parse import QueryError, Step

KIND_ORDER = {"goal": 0, "stock": 1, "auxiliary": 2, "flow": 3, "controller": 4, "sensor": 5, "valve": 6, "block": 7,
              "materialization": 8, "parameter": 9}
WHY = ("named", "on its loops", "feeds or drains it", "a goal on it")


# ---- focus on
def focus_on(st, s: Step) -> None:
    """``focus on (Q)`` / ``focus on A, B``: the input narrowed to Q's parts and what matters around them, ranked (the
    parts' order, and ``via``: why each is kept)."""
    from . import algebra as A
    from .select import goal_loop, loops_through, part_of
    if st.rows is not None:
        raise QueryError("focus on selects parts: it comes before the rows are expanded", s.at)
    g, model, sel = st.g, st.a.model, st.sel
    if "sub" in s.args:
        named, _items, _rows = A.sub_ids(st, s.args["sub"], s.at)
    else:
        named = {part_of(g, st.b, v) for v in s.args["parts"]}
    rank: dict[str, int] = {p: 0 for p in named if p in g.nodes}
    for p in loops_through(g, model, set(rank), set(g.nodes)):
        rank.setdefault(p, 1)
    near: set[str] = set()
    for p in [x for x in rank if g.nodes[x].kind == "stock"]:
        for f, _e in g.neighbours(p, ("flow",), "in"):            # (an inflow, and the stock it drains)
            near |= {f, *(x for x, _ in g.neighbours(f, ("flow",), "in"))}
        for f, _e in g.neighbours(p, ("flow",), "out"):           # (an outflow, and the stock it fills)
            near |= {f, *(x for x, _ in g.neighbours(f, ("flow",), "out"))}
    for p in near:
        rank.setdefault(p, 2)
    held = {g.nodes[x].name for x in rank if g.nodes[x].kind in ("stock", "auxiliary")}
    for name, c in model.controllers.items():
        if c.holds in held and f"goal.{name}" in g.nodes:
            for p in goal_loop(g, model, name):
                rank.setdefault(p, 3)
    kept = set(rank) & sel.parts
    if not named:
        sel.notes.append("focus on: what it was given is empty (no goal off, say), so there is nothing to focus on")
    loops = (st.a.snap.get("loops") or {}) if any(p.startswith("goal.") for p in kept) else {}

    def off(p: str) -> int:              # (a goal off first among its rank: what matters most)
        n = g.nodes[p]
        return 0 if n.kind == "goal" and (loops.get(n.name) or {}).get("status") == "off" else 1
    order = sorted(kept, key=lambda p: (rank[p], off(p), KIND_ORDER.get(g.nodes[p].kind, 10), p))
    sel.parts = kept
    sel.via = {p: [WHY[rank[p]]] for p in kept}
    sel.narrowed = sel.cut = True
    st.order = order
    st.named = [p for p in order if rank[p] == 0]
    counts = [sum(1 for p in kept if rank[p] == i) for i in range(4)]
    if kept:
        sel.notes.append("focus on: " + ", ".join(f"{n} {w}" for n, w in zip(counts, WHY, strict=True) if n))


# ---- a level over the window, and a straight line through it
def _levels(st, ids: list[str]) -> dict[str, dict | None]:
    """Each stock's (``level``) or auxiliary's (``value``) series over the window, as ``show level over the window``
    asks it: ``{step, since, values}``."""
    from .answer import _series_column
    out: dict[str, dict | None] = {}
    for kind, reading in (("stock", "level"), ("auxiliary", "value")):
        mine = [i for i in ids if st.g.nodes[i].kind == kind]
        if not mine:
            continue
        rows = R.Rows("parts", [], [{"id": i} for i in mine])
        c = f"{reading} over the window"
        _series_column(st, rows, c)
        out.update({r["id"]: r.get(c) for r in rows.rows})
    return out


def _points(cell: dict | None) -> list[tuple[float, float]]:
    if not cell:
        return []
    t0, step = float(cell.get("since") or 0.0), float(cell.get("step") or 0.0)
    return [(t0 + i * step, float(v)) for i, v in enumerate(cell.get("values") or ()) if v is not None]


def line(pts: list[tuple[float, float]]) -> tuple[float, float, float] | None:
    """Least squares through the points: (slope a second, its standard error, the line's value at the last point's
    time); None with fewer than three points or no spread in time."""
    n = len(pts)
    if n < 3:
        return None
    mt = sum(t for t, _ in pts) / n
    my = sum(y for _, y in pts) / n
    sxx = sum((t - mt) ** 2 for t, _ in pts)
    if sxx <= 0:
        return None
    b = sum((t - mt) * (y - my) for t, y in pts) / sxx
    res = sum((y - (my + b * (t - mt))) ** 2 for t, y in pts)
    se = math.sqrt(res / (n - 2) / sxx) if n > 2 else 0.0
    return b, se, my + b * (pts[-1][0] - mt)


def _human(seconds: float | None) -> str | None:
    from ..durations import human
    return None if seconds is None else human(max(0.0, seconds))


def _num(x: float | None) -> str:
    if x is None:
        return "–"
    return f"{x:.0f}" if abs(x) >= 100 or float(x).is_integer() else f"{x:.2f}".rstrip("0").rstrip(".")


def _until(gap: float, rate: float) -> float | None:
    """How long a gap takes to close at a rate (the same units a second): None when the rate does not close it."""
    if gap <= 0:
        return 0.0
    if rate <= 0:
        return None
    return gap / rate


def _bound(c) -> tuple[str, float] | None:
    try:
        return c.target()
    except (AssertionError, ValueError, AttributeError):
        return None


# ---- forecast
def forecast(st, s: Step) -> R.Rows:
    """``forecast``: a row for each stock and auxiliary of the slice (or held by a goal of it), projected ahead."""
    if st.rows is not None:
        raise QueryError("forecast follows parts (stocks, goals, a system), not rows", s.at)
    a, g, sel, model = st.a, st.g, st.sel, st.a.model
    ids = sorted(p for p in sel.parts if g.nodes[p].kind in ("stock", "auxiliary"))
    for p in sorted(sel.parts):                     # (a goal kept alone: its stock)
        n = g.nodes[p]
        if n.kind == "goal" and n.name in model.controllers:
            h = model.controllers[n.name].holds
            x = f"stock.{h}" if f"stock.{h}" in g.nodes else f"auxiliary.{h}"
            if x in g.nodes and x not in ids:
                ids.append(x)
    goals: dict[str, list[str]] = {}
    for name, c in model.controllers.items():
        if f"goal.{name}" in g.nodes:
            goals.setdefault(c.holds, []).append(name)
    series = _levels(st, ids)
    span = max(1.0, a.until - a.since)
    window = _human(span)
    out = []
    for i in ids:
        n = g.nodes[i]
        unit = getattr(model.stocks.get(n.name), "unit", "") or ""
        pts = _points(series.get(i))
        fit = line(pts)
        level = pts[-1][1] if pts else None
        a.computed_reading(i, "forecast")
        row = {"id": i, "kind": n.kind, "name": n.name, "level": level, "unit": unit, "rate": None, "band": None,
               "ahead": None, "ahead lo": None, "ahead hi": None, "goal": None, "to goal": None, "to empty": None,
               "says": None, "method": None, "points": len(pts), "system": n.system}
        if fit is None:
            row["says"] = "not measurable yet: fewer than three readings of its level in the window"
            row["method"] = f"a straight line through the last {window}'s levels (needs three)"
            out.append(row)
            continue
        b, se, _now = fit
        rate, band = b * 3600.0, 2 * se * 3600.0
        row.update({"rate": round(rate, 6), "band": round(band, 6),
                    "ahead": round(level + b * span, 6), "ahead lo": round(level + (b - 2 * se) * span, 6),
                    "ahead hi": round(level + (b + 2 * se) * span, 6),
                    "method": f"a straight line through the last {window}'s levels (least squares: its "
                              f"slope the net flow), its band two standard errors of the slope, carried {window} ahead"})
        words = []
        steady = abs(rate) <= band or rate == 0
        words.append(f"steady at {_num(level)}{(' ' + unit) if unit and unit != '1' else ''}" if steady else
                     f"{'rising' if rate > 0 else 'falling'} {_num(abs(rate))}{(' ' + unit) if unit and unit != '1' else ''}"
                     f" an hour (± {_num(band)})")
        if b < 0 and level > 0 and not steady:
            row["to empty"] = level / -b
            words.append(f"empty in {_human(level / -b)}")
        for name in goals.get(n.name, ()):
            c = model.controllers[name]
            tb = _bound(c)
            if tb is None:
                continue
            op, x = tb
            row["goal"] = name
            off = c.violated(level, float(c.tolerance or 0.0))
            x = x - c.tolerance if op in (">=", ">") else x + c.tolerance if op in ("<=", "<") else x
            if op in ("<=", "<"):
                toward = -b if off else b       # (off: how fast it comes down to x; met: how fast it climbs to x)
            elif op in (">=", ">"):
                toward = b if off else -b
            else:
                toward = (x - level) * b / abs(x - level) if level != x else 0.0
            t = _until(abs(level - x), toward) if not steady else None
            row["to goal"] = t if off else None
            if off:
                words.append(f"{name}: back within {c.setpoint} in {_human(t)}" if t is not None else
                             f"{name}: not back within {c.setpoint} at this rate")
            elif t is not None:
                words.append(f"{name}: off ({c.setpoint}) in {_human(t)}")
            else:
                words.append(f"{name}: holds {c.setpoint} at this rate")
        row["says"] = "; ".join(words)
        out.append(row)
    cols = [R.col("id", role="link", cls=R.LITERAL), R.col("level", "number", "measure", R.COMPUTED),
            R.col("unit", cls=R.LITERAL), R.col("rate", "number", "measure", R.COMPUTED, "/h"),
            R.col("band", "number", "measure", R.COMPUTED, "/h"), R.col("ahead", "number", "measure", R.COMPUTED),
            R.col("ahead lo", "number", "measure", R.COMPUTED), R.col("ahead hi", "number", "measure", R.COMPUTED),
            R.col("goal", role="dim", cls=R.LITERAL), R.col("to goal", "duration", "measure", R.COMPUTED, "s"),
            R.col("to empty", "duration", "measure", R.COMPUTED, "s"), R.col("says", cls=R.COMPUTED),
            R.col("method", cls=R.COMPUTED), R.col("points", "number", cls=R.COMPUTED),
            R.col("kind", role="dim", cls=R.LITERAL), R.col("name", cls=R.LITERAL),
            R.col("system", role="dim", cls=R.LITERAL)]
    return R.Rows("forecast", cols, out)


# ---- progress
def _finished(a, ks: list[str]) -> dict[str, tuple[int, float | None]]:
    """Each materialization's items that finished in the window: how many, and when the last did (the transitions index)."""
    out: dict[str, tuple[int, float | None]] = {}
    for k in ks:
        done = sorted(R.finished_of(a, k))
        if not done:
            continue
        p = {"k": k, "s0": a.since, "s1": a.until, **{f"f{j}": x for j, x in enumerate(done)}}
        got = a.sql("select count(*), max(at) from transitions where materialization = :k and at >= :s0 and at <= :s1 and "
                    f"to_state in ({', '.join(f':f{j}' for j in range(len(done)))})", p)
        if got and got[1]:
            out[k] = (int(got[1][0][0] or 0), got[1][0][1])
    return out


def progress(st, s: Step) -> R.Rows:
    """``progress``: a row for each goal of the slice: its gap now and at the window's start, how fast it closes,
    when it would close, and the items of what its stock counts that finished in the window."""
    if st.rows is not None:
        raise QueryError("progress follows parts (goals, a system), not rows", s.at)
    from .select import prop_of
    a, g, sel, model = st.a, st.g, st.sel, st.a.model
    names = sorted(g.nodes[p].name for p in sel.parts if g.nodes[p].kind == "goal")
    names = [x for x in names if x in model.controllers]
    held = {}
    for name in names:
        h = model.controllers[name].holds
        x = f"stock.{h}" if f"stock.{h}" in g.nodes else f"auxiliary.{h}"
        if x in g.nodes:
            held[name] = x
    series = _levels(st, sorted(set(held.values())))
    loops = st.a.snap.get("loops") or {}
    counts = {}
    for name, x in held.items():
        counts[name] = sorted(g.nodes[k].name for k, _e in g.neighbours(x, ("counts",), "in"))
    done = _finished(a, sorted({k for ks in counts.values() for k in ks}))
    span = max(1.0, a.until - a.since)
    hours = span / 3600.0
    window = _human(span)
    out = []
    for name in names:
        c = model.controllers[name]
        lp = loops.get(name) or {}
        x = held.get(name)
        unit = getattr(model.stocks.get(c.holds), "unit", "") or ""
        u = f" {unit}" if unit and unit != "1" else ""
        pts = _points(series.get(x)) if x else []
        now = lp.get("value") if lp.get("value") is not None else (pts[-1][1] if pts else None)
        then = pts[0][1] if pts else None
        a.computed_reading(f"goal.{name}", "progress")
        tol = float(c.tolerance or 0.0)                 # (within its tolerance is met: no gap)
        gap = (lambda v: None if v is None else max(0.0, abs(c.error(v)) - tol))
        g_now, g_then = gap(now), gap(then)
        fit = line([(t, gap(v)) for t, v in pts])
        speed = None if fit is None else -fit[0] * 3600.0          # (the gap closing an hour: + closes, − opens)
        row = {"id": f"goal.{name}", "goal": name, "state": None, "setpoint": c.setpoint, "now": now, "then": then,
               "gap": g_now, "gap then": g_then, "closed": None, "share": None, "speed": None, "in reach": None,
               "toward": None, "finished": None, "finished an hour": None, "counts": ", ".join(counts.get(name, ())),
               "says": None}
        row["state"] = prop_of(g, a.spec, loops, f"goal.{name}", "state", s.at)
        if g_now is not None and g_then is not None:
            row["closed"] = round(g_then - g_now, 6)
            row["share"] = round((g_then - g_now) / g_then, 4) if g_then > 0 else None
        if speed is not None and not (g_now == 0 and g_then == 0):    # (met all the window: no speed to tell)
            row["speed"] = round(speed, 6) + 0.0
            if g_now and speed > 0:
                row["in reach"] = g_now / (speed / 3600.0)
        fin = [done[k] for k in counts.get(name, ()) if k in done]
        if fin:
            n = sum(f[0] for f in fin)
            row["finished"] = n
            row["finished an hour"] = round(n / hours, 3)
        words = []
        if g_now is None:
            words.append("not measurable yet: its value is not read")
        elif g_then is None:
            words.append("met now" if g_now == 0 else f"off by {_num(g_now)}{u} now; no reading at the window's start")
        elif g_now == 0 and g_then == 0:
            words.append(f"met all {window}")
        elif g_now == 0:
            words.append(f"met now: off by {_num(g_then)}{u} {window} ago")
        elif g_then == 0:
            words.append(f"went off: met {window} ago, off by {_num(g_now)}{u} now")
        elif g_now < g_then:
            words.append(f"closer by {_num(g_then - g_now)}{u} (of {_num(g_then)})")
        elif g_now > g_then:
            words.append(f"further by {_num(g_now - g_then)}{u}, off by {_num(g_now)}")
        else:
            words.append(f"no nearer: off by {_num(g_now)}{u}")
        if g_now and speed is not None:
            words.append(f"at this speed met in {_human(row['in reach'])}" if row["in reach"] is not None else
                         "not closing at this speed")
        if row["finished"] is not None:
            words.append(f"{row['finished']} finished in {window}")
        row["toward"] = words[0]
        row["says"] = "; ".join(words)
        out.append(row)
    cols = [R.col("id", role="link", cls=R.LITERAL), R.col("state", role="dim", cls=R.COMPUTED),
            R.col("setpoint", cls=R.LITERAL), R.col("now", "number", "measure", R.COMPUTED),
            R.col("then", "number", "measure", R.COMPUTED), R.col("gap", "number", "measure", R.COMPUTED),
            R.col("gap then", "number", "measure", R.COMPUTED), R.col("closed", "number", "measure", R.COMPUTED),
            R.col("share", "number", "measure", R.COMPUTED), R.col("speed", "number", "measure", R.COMPUTED, "/h"),
            R.col("in reach", "duration", "measure", R.COMPUTED, "s"), R.col("toward", cls=R.COMPUTED),
            R.col("finished", "number", "measure", R.COMPUTED),
            R.col("finished an hour", "number", "measure", R.COMPUTED), R.col("counts", cls=R.LITERAL),
            R.col("says", cls=R.COMPUTED), R.col("goal", cls=R.LITERAL)]
    return R.Rows("progress", cols, out)


# ---- happened
def _obj(v) -> dict:
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        import json
        try:
            got = json.loads(v)
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}
    return {}


def _materializations_of(st) -> list[str]:
    from . import algebra as A
    from .answer import own_materialization
    ks = A.materializations_covered(st.g, A.covered(st))
    return [k for k in ks if own_materialization(st.a.spec, k)]


def happened(st, s: Step) -> R.Rows:
    """``happened``: what happened to the slice's parts in the window, a row a happening (or a count of alike ones),
    grouped by part, each group in time."""
    if st.rows is not None:
        raise QueryError("happened follows parts (a system, goals, a materialization), not rows", s.at)
    from urllib.parse import quote as q
    a, g, sel = st.a, st.g, st.sel
    from .slices import start_for
    out: list[dict] = []

    def add(part: str, t, kind: str, what: str, n: int = 1, link: str | None = None, bad: bool = False) -> None:
        out.append({"part": part, "time": t, "kind": kind, "what": what, "count": n, "link": link, "bad": bad})
    goals = sorted(g.nodes[p].name for p in sel.parts if g.nodes[p].kind == "goal")
    for r in R.crossings(a, goals).rows:
        missed = r["crossing"] == "missed"
        add(f"goal.{r['goal']}", r["time"], "goal",
            (f"went off at {_num(r.get('value'))}" + (f", {r['how far']}" if r.get("how far") else "")) if missed
            else f"met again at {_num(r.get('value'))}", link=r.get("link"), bad=missed)
    for r in R.alarms(a, goals).rows:
        add(f"goal.{r['goal']}", r["time"], "alarm", r["alarm"], link=r.get("link"), bad=True)
    # items: arrived, moved, finished, a row each kind and materialization (the transitions index, grouped)
    for k in _materializations_of(st):
        done = R.finished_of(a, k)
        got = a.sql("select to_state, from_state is null, count(*), min(at), max(at) from transitions where materialization "
                    "= :k and at >= :s0 and at <= :s1 group by 1, 2", {"k": k, "s0": a.since, "s1": a.until})
        arrived, moved, finished = [0, None], {}, {}
        for to, new, n, _t0, t1 in (got[1] if got else []):
            if new:
                arrived = [arrived[0] + n, max(arrived[1] or 0, t1)]
            elif to in done:
                finished[to] = (n, t1)
            else:
                moved[to] = (n, t1)
        part = f"materialization.{k}"
        link = f"/query?source=model&q={q(f'{start_for(a.spec, "materialization." + k)} | materialization {k} | moved | as table', safe='')}"
        if arrived[0]:
            add(part, arrived[1], "arrived", f"{arrived[0]} arrived", arrived[0], link)
        if moved:
            n = sum(x[0] for x in moved.values())
            add(part, max(x[1] for x in moved.values()), "moved",
                f"{n} moves: " + ", ".join(f"{m[0]} to {s_}" for s_, m in sorted(moved.items(), key=lambda kv: -kv[1][0])),
                n, link)
        for s_, (n, t1) in sorted(finished.items()):
            add(part, t1, "finished", f"{n} finished as {s_}", n, link)
    # decisions asked in the window, about a part kept
    if any(True for _ in sel.parts):
        inbox = R.inbox(a, None)
        inbox.rows = [r for r in inbox.rows if r.get("asked") is not None and a.since <= float(r["asked"]) <= a.until]
        if inbox.rows:
            from .answer import _inbox_within, _named
            _inbox_within(st, inbox)
            fields = {str(r["id"]): _obj(r.get("fields")) for r in inbox.rows}
            for r in inbox.rows:
                named = [x for x in _named(g, fields.get(str(r["id"])) or {}) if x in sel.parts]
                add(named[0] if named else "inbox", r["asked"], "decision",
                    f"asked{' (' + str(r['state']) + ')' if r.get('state') != 'waiting' else ''}: "
                    f"{r.get('subject') or r.get('title') or r['id']}", link="/" + q(str(r["id"]), safe="/"))
    # runs that failed, a row a block
    blocks = sorted(g.nodes[p].name for p in sel.parts if g.nodes[p].kind == "block")
    if blocks:
        p = {"k": R.RUN, "s0": a.since, "s1": a.until, **{f"b{j}": f"{R.RUN}/{x}/%" for j, x in enumerate(blocks)}}
        got = a.sql("select id, last from item_list where materialization = :k and state = 'failed' and last >= :s0 and "
                    "last <= :s1 and (" + " or ".join(f"id like :b{j}" for j in range(len(blocks))) + ")", p)
        by: dict[str, list] = {}
        for i, t in (got[1] if got else []):
            b = str(i)[len(R.RUN) + 1:].split("/", 1)[0]
            by.setdefault(b, []).append(t)
        for b, ts in sorted(by.items()):
            add(f"block.{b}", max(ts), "fault", f"{len(ts)} run{'s' if len(ts) != 1 else ''} failed", len(ts),
                f"/query?source=model&q={q(f'{start_for(a.spec, "block." + b)} | keep block.{b} | runs | as table', safe='')}", True)
    from ..spec.routes import href, kept_table
    t = kept_table(a.spec) if a.spec is not None else None
    kinds = {"goal": "goal", "block": "agent", "materialization": "materialization"}
    for r in out:                                   # (its words, and its page: a goal's, an agent's, a materialization's list)
        kind, _, name = r["part"].partition(".")
        r["about"] = f"{kind} {name}" if name else "the Inbox"
        r["page"] = (href(t, {"kind": kinds[kind], "name": name}) if t is not None and kind in kinds else
                     "/inbox" if r["part"] == "inbox" else None)
    first: dict[str, float] = {}
    for r in out:
        first[r["part"]] = min(first.get(r["part"], r["time"] or 0), r["time"] or 0)
    out.sort(key=lambda r: (first[r["part"]], r["part"], r["time"] or 0))
    for r in out:
        a.computed_reading(r["part"], "happened") if r["part"] in g.nodes else None
    cols = [R.col("part", role="link", cls=R.LITERAL), R.col("about", role="dim", cls=R.LITERAL),
            R.col("page", cls=R.LITERAL), R.col("time", "time", "time", R.COMPUTED),
            R.col("kind", role="dim", cls=R.COMPUTED), R.col("what", cls=R.COMPUTED),
            R.col("count", "number", "measure", R.COMPUTED), R.col("link", cls=R.COMPUTED),
            R.col("bad", "bool", cls=R.COMPUTED)]
    return R.Rows("happened", cols, out)
