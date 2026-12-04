"""``against``: a slice compared with itself at another time (docs/proposals/model-algebra.md 9.9, D11;
docs/research/kusto-and-the-model-query.md's sketch). ``Q | against 1d ago | as X`` is asked twice through the same
engine: ``Q | as X`` over the page's window, and again over the window a day earlier, read as it was then (``past``:
today's model over the data as it was, as ``as of`` reads it). Its shape follows the ``as``:

- ``as table``: one row an id (or a name), each column now and then (``C``, ``C then``), and ``change``: ``added``,
  ``removed``, ``changed: C, …``, or empty for the same;
- ``as series``: each series now, and beside it the earlier window's, time-shifted onto the current one (``NAME (1d
  ago)``, its ``against`` ``then``);
- ``as dynamics``, ``as control``, ``as process``: today's drawing, each node marked ``against: {change: added}`` or
  ``{change: changed, then: {its readings then}}``, and the parts drawn then but not now listed under
  ``against.removed``.

``against (Q)``, two slices at one time, waits for ``overlap``'s count table (9.9): the analyser refuses it."""

from __future__ import annotations

import time

from .parse import Query, QueryError, Step
from .select import number_of

DRAWINGS = ("dynamics", "control", "process")
# a drawing's node readings compared (dynamics: a stock's level, a flow's rate; control: whether a block acts)
READINGS = ("value", "valueText", "rate", "rateText", "active", "state", "measured")


def without(text: str, s: Step) -> str:
    """``text`` with the ``against`` step and its pipe taken out: the query compared."""
    head = text[:s.at[0]].rstrip()
    if head.endswith("|"):
        head = head[:-1].rstrip()
    return head + text[s.at[1]:]


def compare(ask, text: str, q: Query, s: Step, values: dict, since: float, until: float) -> dict:
    """The comparison: ``ask(text, since, until, past)`` answers one query (answer.py ``answer``)."""
    t0 = time.monotonic()
    last = q.steps[-1] if q.steps else None
    if last is None or last.name != "as" or last.args.get("fork"):
        raise QueryError("against draws one rendering: end with as table, as series, or a drawing (as dynamics, "
                         "as control, as process)", s.at)
    shape, named = last.args.get("shape"), last.args.get("panel")
    if named or shape not in ("table", "series", *DRAWINGS):
        raise QueryError(f"against is drawn as table, as series, or a drawing (as dynamics, as control, as process); "
                         f"not as {named or shape}", last.at)
    v = s.args["span"]
    said = str(values.get(v.text) if v.kind == "var" else v.text)
    if v.kind == "var" and not values.get(v.text):
        raise QueryError(f"${v.text} has no value here: against needs a duration", v.at)
    d = number_of(said, v.at)
    if d <= 0:
        raise QueryError("against: a duration ago, more than none (against 1d ago)", v.at)
    asked = without(text, s)
    now = ask(asked, since, until, False)
    then = ask(asked, since - d, until - d, True)
    ago = f"{said} ago"
    more = ["against: items are listed as they are now (the item index keeps no past); their counts over each "
            "window are compared"] if now.get("of") == "items" else []
    if shape == "table":
        got = _table(now, then)
    elif shape == "series":
        got = _series(now, then, d, ago)
    else:
        got = _drawing(now, then)
    notes = list(dict.fromkeys([*(now.get("notes") or []), *(then.get("notes") or []),
                                f"against {ago}: the earlier window read as it was then (today's model over the data "
                                "as it was)", *more]))
    return {**got, "against": {**(got.get("against") or {}), "ago": said, "seconds": d}, "notes": notes,
            "took_ms": round((time.monotonic() - t0) * 1000, 1)}


def _key(columns: list) -> int:
    names = [c.get("name") for c in columns]
    for k in ("id", "name"):
        if k in names:
            return names.index(k)
    return 0


def _table(now: dict, then: dict) -> dict:
    cols = now.get("columns") or []
    k = _key(cols)
    tcols = then.get("columns") or []
    tk = _key(tcols) if tcols else k
    tnames = [c.get("name") for c in tcols]
    then_rows = {r[tk]: r for r in then.get("rows") or []}
    others = [i for i in range(len(cols)) if i != k]

    def old(r, i):
        name = cols[i].get("name")
        return r[tnames.index(name)] if r is not None and name in tnames else None
    out_cols = [cols[k]] + [c for i in others for c in (cols[i], {**cols[i], "name": f"{cols[i]['name']} then",
                                                                  "role": "then"})] + \
        [{"name": "change", "type": "text", "class": "computed"}]
    rows, seen = [], set()
    for r in now.get("rows") or []:
        was = then_rows.get(r[k])
        seen.add(r[k])
        changed = [cols[i]["name"] for i in others if was is not None and old(was, i) != r[i]]
        word = "added" if was is None else f"changed: {', '.join(changed)}" if changed else ""
        rows.append([r[k], *(x for i in others for x in (r[i], old(was, i))), word])
    for key, was in then_rows.items():
        if key not in seen:
            rows.append([key, *(x for i in others for x in (None, old(was, i))), "removed"])
    counts = {w: sum(1 for r in rows if str(r[-1]).split(":")[0] == w) for w in ("added", "removed", "changed")}
    return {**{x: now[x] for x in now if x not in ("rows", "columns", "total", "notes", "took_ms")},
            "shape": "table", "columns": out_cols, "rows": rows, "total": len(rows), "against": counts}


def _series(now: dict, then: dict, d: float, ago: str) -> dict:
    times = now.get("times") or []
    tt = [t + d for t in then.get("times") or []]
    step = now.get("step") or 0

    def aligned(values: list) -> list:
        if len(values) == len(times) and len(tt) == len(times):
            return list(values)
        out = []
        for t in times:                              # (the nearest earlier point within half a step)
            j = min(range(len(tt)), key=lambda i: abs(tt[i] - t), default=None)
            out.append(values[j] if j is not None and abs(tt[j] - t) <= max(step / 2, 1) else None)
        return out
    earlier = {(s.get("part"), s.get("reading"), s.get("name")): s for s in then.get("series") or []}
    series = []
    for x in now.get("series") or []:
        series.append({**x, "against": "now"})
        was = earlier.get((x.get("part"), x.get("reading"), x.get("name")))
        if was is not None:
            series.append({**was, "name": f"{x.get('name')} ({ago})", "values": aligned(was.get("values") or []),
                           "against": "then", "shifted": d})
    return {**{k: now[k] for k in now if k not in ("series", "notes", "took_ms")}, "series": series}


def _readings(n: dict) -> dict:
    return {k: n[k] for k in READINGS if k in n}


def _drawing(now: dict, then: dict) -> dict:
    was = {n["id"]: n for n in then.get("nodes") or [] if isinstance(n, dict) and "id" in n}
    ids = set()
    nodes, added, changed = [], [], []
    for n in now.get("nodes") or []:
        if not isinstance(n, dict) or "id" not in n:
            nodes.append(n)
            continue
        ids.add(n["id"])
        w = was.get(n["id"])
        if w is None:
            nodes.append({**n, "against": {"change": "added"}})
            added.append(n["id"])
        elif _readings(w) != _readings(n):
            nodes.append({**n, "against": {"change": "changed", "then": _readings(w)}})
            changed.append(n["id"])
        else:
            nodes.append(n)
    removed = [{"id": i, "label": w.get("label"), "kind": w.get("kind")} for i, w in was.items() if i not in ids]
    # (a control drawing's loops: each goal's word and its readings r, y, e, u, then and now)
    loops_then = {r.get("goal"): r for r in then.get("rows") or [] if isinstance(r, dict) and r.get("goal")}
    loops = []
    for r in now.get("rows") or []:
        w = loops_then.get(r.get("goal")) if isinstance(r, dict) else None
        if w is None:
            continue
        now_, then_ = _loop(r), _loop(w)
        if now_ != then_:
            loops.append({"goal": r["goal"], "now": now_, "then": then_})
    return {**{k: now[k] for k in now if k not in ("nodes", "notes", "took_ms")}, "nodes": nodes,
            "against": {"added": added, "removed": removed, "changed": changed,
                        **({"loops": loops} if now.get("rows") is not None else {})}}


def _loop(r: dict) -> dict:
    return {"word": r.get("word"), **{k: (r.get(k) or {}).get("value") for k in ("y", "e", "u")
                                      if isinstance(r.get(k), dict)}}
