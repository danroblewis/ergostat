"""`as`: the only step whose answer is not a slice (design section 6). Each rendering is a total function of the
slice: it draws what the slice holds of the kinds it draws, and says when that is little or nothing.

  as R [of NOUN] [by A, ...] [MEASURE, ...] [sorted by A [desc]] [first N]
  MEASURE = count | min A | max A | mean A | sum A | p50 A | p90 A
"""
from __future__ import annotations

import math
from collections import defaultdict

from . import lang, picture as pic

MEASURES = ("count", "min", "max", "mean", "sum", "p50", "p90", "distinct")
RENDERINGS = ("table", "stat", "bars", "graph", "picture")


def parse(text, g):
    toks = lang.lex(text)
    p = lang.P(toks)
    p.take("as")
    r = p.take() if p.peek() else "picture"
    opt = {"r": r, "of": None, "by": [], "measures": [], "sorted": None, "desc": False, "first": None}
    while p.peek() is not None:
        w = p.take()
        if w == ",":
            continue
        if w == "of":
            k = p.take()
            opt["of"] = lang.nouns(g).get(k, k)
        elif w == "by":
            opt["by"].append(p.take())
            while p.peek() == "," and p.peek(1) not in MEASURES:
                p.take()
                opt["by"].append(p.take())
        elif w in MEASURES:
            opt["measures"].append((w, None if w == "count" else p.take()))
        elif w == "sorted":
            p.take("by")
            opt["sorted"] = p.take()
            if p.peek() == "desc":
                p.take()
                opt["desc"] = True
        elif w == "first":
            opt["first"] = int(p.take())
        else:                                          # drawn without it, and said: a rendering never refuses
            opt.setdefault("unknown", []).append(w)
    return opt


def nums(vals):
    return sorted(v for v in (lang.num(x) for x in vals if not isinstance(x, bool)) if v is not None)


def measure(m, a, members, g):
    if m == "count":
        return len(members)
    if m == "distinct":
        return len({g.get(x, a) for x in members} - {None})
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
    q = 0.5 if m == "p50" else 0.9                    # nearest rank: the smallest value with q of them at or below
    return vs[max(0, math.ceil(q * len(vs)) - 1)]


def key_order(v):
    return (v is None, str(type(v)), v if v is not None else "")


def draw(ans, text):
    g, S = ans.ctx.g, ans.slice.S
    opt = parse(text, g)
    kinds = [opt["of"]] if opt["of"] else sorted({g.kind[x] for x in S})   # no of: every kind held, none chosen
    out = {"rendering": opt["r"], "sections": [], "notes": [], "marks": set()}
    if opt.get("unknown"):
        out["notes"].append(f"{', '.join(opt['unknown'])}: not a word of as (of, by, a measure, sorted by, first); "
                            "drawn without it")
    if opt["r"] == "picture":
        out["picture"] = pic.picture(ans)
        out["marks"] = set(S)
        return out
    if opt["r"] not in RENDERINGS:
        out["notes"].append(f"{opt['r']}: the reference draws {', '.join(RENDERINGS)}; drawn as a table")
    for k in kinds:
        members = [x for x in g.order if x in S and g.kind[x] == k]
        sec = {"of": k, "total": len(members)}
        if not members:
            lost = next((t for (t, a), (_, b) in zip(ans.trail, ans.trail[1:])
                         if any(g.kind[x] == k for x in a.S) and not any(g.kind[x] == k for x in b.S)), None)
            sec["note"] = f"no {lang.noun_of(k)} here" + (f": lost at `{lost}`" if lost else "")
        if opt["by"] or (opt["measures"] and opt["r"] != "table") or opt["r"] in ("stat", "bars"):
            groups = defaultdict(list)
            for x in members:
                groups[tuple(g.get(x, a) for a in opt["by"])].append(x)
            ms = opt["measures"] or [("count", None)]
            rows = [list(key) + [measure(m, a, xs, g) for m, a in ms] for key, xs in groups.items()]
            rows.sort(key=lambda r: [key_order(v) for v in r[:len(opt["by"])]])
            sec["columns"] = opt["by"] + [m if a is None else f"{m} {a}" for m, a in ms]
            out["marks"] |= {(k,) + tuple(r[:len(opt["by"])]) for r in rows}
        else:
            cols = ["id"] + sorted(set().union(*(g.attrs[x] for x in members)) if members else [])
            rows = [[g.get(x, c) for c in cols] for x in members]
            sec["columns"] = cols
            out["marks"] |= set(members)
            if opt["r"] == "graph":
                held = set(members)
                sec["edges"] = [(x, lab, y) for x in members for lab, y in g.out[x] if y in held]
        if opt["sorted"]:
            i = sec["columns"].index(opt["sorted"]) if opt["sorted"] in sec["columns"] else None
            if i is None:
                out["notes"].append(f"sorted by {opt['sorted']}: {lang.noun_of(k)} have no {opt['sorted']}; in id order")
            else:
                rows.sort(key=lambda r: key_order(r[i]), reverse=opt["desc"])
        if opt["first"] is not None and len(rows) > opt["first"]:
            sec["note"] = f"the first {opt['first']} of {len(rows)} rows ({'sorted by ' + opt['sorted'] if opt['sorted'] else 'in id order'})"
            rows = rows[:opt["first"]]
        sec["rows"] = rows
        out["sections"].append(sec)
    if opt["r"] == "graph":
        out["boundary"] = pic.picture(ans)["boundary"]
    return out
