"""``as``: the only operator whose answer is not a slice (design section 6). Each rendering is a total function of the
slice: it draws what the slice holds of the kinds it draws, in a Design Bible shape an existing component takes, and
says when that is little or nothing, naming the step where a kind was lost (L8). It never refuses.

    as R [of NOUN] [by A, ...] [MEASURE, ...] [sorted by A [desc]] [first N]
    MEASURE = count | min A | max A | mean A | sum A | p50 A | p90 A | distinct A

``S_k`` is the held members of kind k; without ``of``, every kind held is drawn, one section each, in the
metamodel's order (no kind is chosen for the reader). ``by`` draws the groups of the relational grouping
``gamma_{a...; m...}(S_k)``: min, max, sum, mean over the known values, p50 and p90 by nearest rank, count the
members, distinct the distinct values. ``sorted by`` orders the rows (by id when not given), ``first N`` draws the
first N and says "the first N of M": neither changes a number.

    table     S2 table                (rows of S_k, or its groups; grouped by kind without of)
    stat      S2 table, profile stat  (each kind's count, or the measures)
    bars      S2 table                (the groups: a category and its measures)
    graph     S5 graph                (S_k, the relations among them; the boundary's stubs as far nodes)
    series    S1 series               (the held timed members by bucket of the window, a series a kind or a group)
    dynamics  S6, drawn by the Dynamics diagram   (the held stocks, flows, auxiliaries, parameters and their relations)
    control   S7, drawn by the Blocks diagram     (the held roles and parts and the signal relations)
    process   S8, drawn by the Process map        (the held materializations' states, the held items on them, the moves)
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from . import meta
from .parse import RENDERINGS
from .picture import BUCKETS, _noun_step, _value_step, bucket_of, picture

ROWS = 500                  # a table's rows drawn when the query writes no `first` (a drawing bound: said, never a number)
NODES = 400                 # a graph drawn member by member up to this many nodes; past it, its tops (said)


def nums(vals):
    out = []
    for x in vals:
        if isinstance(x, bool) or x is None:
            continue
        try:
            out.append(float(x))
        except (TypeError, ValueError):
            pass
    return sorted(out)


def measure(m: str, a, members, g):
    if m == "count":
        return len(members)
    if m == "distinct":
        return len({_hashable(g.get(x, a)) for x in members} - {None})
    vs = nums(g.get(x, a) for x in members)
    if not vs:
        return None
    if m == "min":
        return vs[0]
    if m == "max":
        return vs[-1]
    if m == "sum":
        return sum(vs)
    if m == "mean":
        return sum(vs) / len(vs)
    q = 0.5 if m == "p50" else 0.9                     # nearest rank: the smallest value with q of them at or below
    return vs[max(0, math.ceil(q * len(vs)) - 1)]


def _hashable(v):
    return v if isinstance(v, (str, int, float, bool)) or v is None else str(v)


def key_order(v):
    return (v is None, str(type(v)), v if v is not None else "")


def lost_at(ans, k: str) -> str | None:
    """The step where kind k was lost: the first after which the slice held none of it, having held some."""
    g = ans.g
    for (_, a), (t, b) in zip(ans.trail, ans.trail[1:]):
        if any(g.kind[x] == k for x in a.H) and not any(g.kind[x] == k for x in b.H):
            return t
    return None


def _empty(ans, k: str) -> str:
    lost = lost_at(ans, k)
    return f"no {meta.noun_of(k)} here" + (f": lost at `{lost}`" if lost else "")


def kinds_drawn(ans, r) -> list[str]:
    g = ans.g
    if r.of:
        return [r.of]
    return sorted({g.kind[x] for x in ans.slice.H}, key=meta.order_of)


def members_of(ans, k: str) -> list[int]:
    g, H = ans.g, ans.slice.H
    return sorted((x for x in g.by_kind.get(k, ()) if x in H), key=lambda x: g.key[x])


def draw(ans, r=None, live=None, p=None, snap=None) -> dict:
    """The drawing of ``as R ...`` (``r``: the query's rendering), one answer in a Bible shape, with ``marks`` (the
    member ids or group keys drawn: L9) and ``notes``."""
    r = r or ans.query.rendering
    notes = list(ans.ctx.notes)
    if r.r not in RENDERINGS:
        notes.append(f"as {r.r or '(nothing)'}: a rendering is one of {', '.join(RENDERINGS)}; drawn as a table")
        name = "table"
    else:
        name = r.r
    if r.of and r.of not in meta.KINDS and r.of not in ans.g.by_kind:
        notes.append(f"of {r.of}: not a kind of this model; it draws nothing")
    if name in ("dynamics", "control", "process"):
        from .diagrams import submodel
        out = submodel(ans, name, notes, live, p, snap)
    else:
        out = {"table": table, "stat": stat, "bars": bars, "graph": graph, "series": series}[name](ans, r, notes, name)
    out.setdefault("notes", notes)
    out["engine"] = "slice"
    out["query"] = ans.query.text
    return out


def _sections(ans, r):
    """Each kind drawn, its members (or its groups), its note when empty or bounded."""
    g = ans.g
    out = []
    for k in kinds_drawn(ans, r):
        ms = members_of(ans, k)
        sec = {"of": k, "total": len(ms), "members": ms}
        if not ms:
            sec["note"] = _empty(ans, k)
        out.append(sec)
    return out, g


def _groups(g, ms, r):
    groups = defaultdict(list)
    for x in ms:
        groups[tuple(_hashable(g.get(x, a)) for a in r.by)].append(x)
    mss = r.measures or [("count", None)]
    rows = [list(key) + [measure(m, a, xs, g) for m, a in mss] for key, xs in groups.items()]
    rows.sort(key=lambda row: [key_order(v) for v in row[:len(r.by)]])
    cols = list(r.by) + [m if a is None else f"{m} {a}" for m, a in mss]
    return cols, rows


def _ordered(rows, cols, r, notes, k, ids=None):
    if r.sorted:
        if r.sorted in cols:
            i = cols.index(r.sorted)
            idx = sorted(range(len(rows)), key=lambda j: key_order(rows[j][i]), reverse=r.desc)
            rows = [rows[j] for j in idx]
            ids = [ids[j] for j in idx] if ids is not None else None
        else:
            notes.append(f"sorted by {r.sorted}: {meta.noun_of(k)} have no {r.sorted}; in id order")
    return rows, ids


def _typed(cols, rows):
    out = []
    for i, c in enumerate(cols):
        vals = [row[i] for row in rows if row[i] is not None]
        t = "number" if vals and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals) else \
            "bool" if vals and all(isinstance(v, bool) for v in vals) else "text"
        out.append({"name": c, "type": t})
    return out


def table(ans, r, notes, name="table") -> dict:
    secs, g = _sections(ans, r)
    columns: list[str] = []
    rows: list[list] = []
    steps: list[str] = []
    multi = len(secs) > 1 and not r.by
    bound = r.first if r.first is not None else ROWS
    marks = set()
    for sec in secs:
        k, ms = sec["of"], sec["members"]
        if r.by or r.measures:
            cols, rs = _groups(g, ms, r)
            marks |= {(k,) + tuple(row[:len(r.by)]) for row in rs}
            ids = None
            st = [" | ".join(_value_step(_scope(g, ms), a, v) for a, v in zip(r.by, row[:len(r.by)]))
                  if r.by else "" for row in rs]
        else:
            attrs = sorted(set().union(*(g.attrs[x] for x in ms)) if ms else set())
            cols = ["id", "name"] + [a for a in attrs if a not in ("id", "name")]
            rs = [[g.get(x, c) for c in cols] for x in ms]
            ids = ms
            marks |= set(ms)
            st = None
        rs, ids = _ordered(rs, cols, r, notes, k, ids)
        if st is None:
            st = [_noun_step(g, x) for x in (ids or [])]
        if len(rs) > bound:
            notes.append(f"{meta.noun_of(k)}: the first {bound} of {len(rs)} rows "
                         f"({'sorted by ' + r.sorted if r.sorted else 'in id order'})"
                         + ("" if r.first is not None else f"; | as table first N draws more"))
            rs, st = rs[:bound], st[:bound]
        if sec.get("note"):
            notes.append(sec["note"])
        if multi:
            cols = ["kind"] + cols
            rs = [[meta.noun_of(k)] + row for row in rs]
        for c in cols:
            if c not in columns:
                columns.append(c)
        idx = [cols.index(c) if c in cols else None for c in columns]
        rows.extend([[row[i] if i is not None else None for i in idx] for row in rs])
        steps.extend(st)
    for row in rows:                                    # columns added later: the earlier rows padded
        row.extend([None] * (len(columns) - len(row)))
    rows = [[_cell(v) for v in row] for row in rows]
    out = {"shape": "table", "columns": _typed(columns, rows), "rows": rows, "total": sum(s["total"] for s in secs),
           "steps": steps, "marks": marks}
    if multi:
        out["draw"] = {"group": ["kind"]}
    if name == "table":
        out["panel"] = "table"
    return out


def _cell(v):
    if isinstance(v, (dict, list)):
        return str(v)
    return v


def _scope(g, ms) -> str:
    scopes = {g.scope(x) for x in ms}
    return scopes.pop() if len(scopes) == 1 else (g.kind[ms[0]] if ms else "item")


def stat(ans, r, notes, name="stat") -> dict:
    secs, g = _sections(ans, r)
    rows, marks, steps = [], set(), []
    for sec in secs:
        k, ms = sec["of"], sec["members"]
        if r.by:
            cols, rs = _groups(g, ms, r)
            for row in rs:
                label = ", ".join(str(v) for v in row[:len(r.by)])
                for c, v in zip(cols[len(r.by):], row[len(r.by):]):
                    rows.append([f"{label}" + (f" · {c}" if c != "count" or len(cols) - len(r.by) > 1 else ""), v,
                                 meta.noun_of(k)])
                    steps.append(" | ".join(_value_step(_scope(g, ms), a, v2) for a, v2 in zip(r.by, row[:len(r.by)])))
                marks.add((k,) + tuple(row[:len(r.by)]))
        elif r.measures:
            for m, a in r.measures:
                rows.append([f"{m}" + (f" {a}" if a else "") + f" of {meta.noun_of(k)}", measure(m, a, ms, g),
                             meta.noun_of(k)])
                steps.append(meta.noun_of(k))
            marks.add((k,))
        else:
            rows.append([meta.noun_of(k), len(ms), sec.get("note") or ""])
            steps.append(meta.noun_of(k))
            marks.add((k,))
        if sec.get("note") and (r.by or r.measures):
            notes.append(sec["note"])
    return {"shape": "table", "columns": [{"name": "label", "type": "text"}, {"name": "value", "type": "number"},
                                          {"name": "of", "type": "text"}],
            "rows": rows, "total": len(rows), "panel": "stat", "steps": steps, "marks": marks,
            "draw": {"label": "label", "value": "value", "of": "{of}"}}


def bars(ans, r, notes, name="bars") -> dict:
    secs, g = _sections(ans, r)
    rows, marks, steps = [], set(), []
    multi = len(secs) > 1
    for sec in secs:
        k, ms = sec["of"], sec["members"]
        if r.by:
            cols, rs = _groups(g, ms, r)
            rs, _ = _ordered(rs, cols, r, notes, k)
            for row in rs:
                label = ", ".join("–" if v is None else str(v) for v in row[:len(r.by)])
                rows.append([(f"{meta.noun_of(k)}: " if multi else "") + label, *row[len(r.by):]])
                steps.append(" | ".join(_value_step(_scope(g, ms), a, v) for a, v in zip(r.by, row[:len(r.by)])))
                marks.add((k,) + tuple(row[:len(r.by)]))
            mcols = cols[len(r.by):]
        else:
            mcols = [m if a is None else f"{m} {a}" for m, a in (r.measures or [("count", None)])]
            rows.append([meta.noun_of(k), *[measure(m, a, ms, g) for m, a in (r.measures or [("count", None)])]])
            steps.append(meta.noun_of(k))
            marks.add((k,))
        if sec.get("note"):
            notes.append(sec["note"])
    if r.first is not None and len(rows) > r.first:
        notes.append(f"the first {r.first} of {len(rows)} bars")
        rows, steps = rows[:r.first], steps[:r.first]
    cols = ["category", *(mcols if secs else ["count"])]
    return {"shape": "table", "columns": _typed(cols, rows), "rows": rows, "total": len(rows), "panel": "bars",
            "steps": steps, "marks": marks}


def series(ans, r, notes, name="series") -> dict:
    g, H = ans.g, ans.slice.H
    lo, hi = ans.slice.W
    b = BUCKETS
    width = (hi - lo) / b if hi > lo else 1.0
    times = [lo + width * (i + 1) for i in range(b)]
    groups: dict[str, list] = {}
    marks = set()
    timed = [x for x in H if g.time[x] is not None and (not r.of or g.kind[x] == r.of)]
    for x in timed:
        key = ", ".join(str(g.get(x, a)) for a in r.by) if r.by else meta.noun_of(g.kind[x])
        groups.setdefault(key, [0] * b)[bucket_of(g.time[x], lo, hi, b)] += 1
        marks.add(key)
    if not timed:
        ks = [r.of] if r.of else sorted(meta.TIMED)
        notes.append("no timed members here (" + "; ".join(_empty(ans, k) for k in ks) + "): drawn empty")
    return {"shape": "series", "times": times, "step": width, "unit": "",
            "series": [{"name": k, "values": v, "kind": "count"} for k, v in sorted(groups.items())],
            "panel": "time-chart", "marks": marks}


def graph(ans, r, notes, name="graph") -> dict:
    g, H, S0 = ans.g, ans.slice.H, ans.ctx.S0
    ms = [x for k in kinds_drawn(ans, r) for x in members_of(ans, k)]
    if len(ms) <= NODES:
        nodes = ms
        node_of = {x: x for x in ms}
        label = lambda x: g.name[x]                           # noqa: E731
        typ = lambda x: g.kind[x]                             # noqa: E731
        ident = lambda x: g.key[x]                            # noqa: E731
    else:
        tops = sorted({g.top(x) for x in ms}, key=lambda t: g.key[t])
        notes.append(f"{len(ms)} members: drawn by their tops ({len(tops)}), each with its count; "
                     f"| as graph of a kind, or a narrower slice, draws them one by one")
        node_of = {x: g.top(x) for x in ms}
        nodes = tops
        cnt = Counter(node_of.values())
        label = lambda t: f"{g.name[t]} ({cnt[t]})"           # noqa: E731
        typ = lambda t: g.kind[t]                             # noqa: E731
        ident = lambda t: g.key[t]                            # noqa: E731
    drawn = set(ms)
    edges = Counter()
    for x in ms:
        for lab, y in g.out[x]:
            if y in drawn and node_of[x] != node_of[y] or (y in drawn and x == y):
                edges[(ident(node_of[x]), ident(node_of[y]), lab)] += 1
    stubs = Counter()
    for x in ms:
        for inverse, es in ((False, g.out[x]), (True, g.inn[x])):
            for lab, y in es:
                if y in S0 and y not in H:
                    stubs[(ident(node_of[x]), lab, inverse)] += 1
    ids = [ident(t) for t in nodes]
    labels = [label(t) for t in nodes]
    types = [typ(t) for t in nodes]
    steps = [_noun_step(g, t) for t in nodes]
    for (src, lab, inverse), n in sorted(stubs.items()):
        far = f"cut:{lab}:{'in' if inverse else 'out'}"
        if far not in ids:
            ids.append(far)
            labels.append(f"{'^' if inverse else ''}{lab} (not held)")
            types.append("boundary")
            steps.append(f"follow ^{lab}" if inverse else f"follow {lab}")
        edges[(far, src, lab) if inverse else (src, far, lab)] += n
    es = sorted(edges.items())
    if not ms:
        notes.extend(_empty(ans, k) for k in ([r.of] if r.of else meta.KINDS[:1]))
    return {"shape": "graph", "kind": "slice", "panel": "graph",
            "nodes": {"id": ids, "label": labels, "type": types, "fields": [{"name": "step", "values": steps}]},
            "edges": {"id": [f"e{i}" for i in range(len(es))], "source": [k[0] for k, _ in es],
                      "target": [k[1] for k, _ in es], "relation": [k[2] for k, _ in es], "n": [n for _, n in es]},
            "marks": set(ms)}


def section_counts(ans) -> dict:
    """Each kind held and its count: what a frame says when a rendering's kinds are not held."""
    return picture(ans)["held"]
