"""The page as a stack of BANDS (docs/solver/proposals/bands.md; the owner, 2026-12-07: "a page could be considered a
collection of 'pages' and those pages have layouts, so we have a list of pages stacked top to bottom each with their
own layout"). Behind the page solver's switch ``layout: bands`` (default ``masonry``).

A band is one of a few TYPES (``bands.json``: full, a main column with a side column at 8|4 or 9|3, left or right,
two halves, three thirds), each side a span of the 12-column grid. Every panel stands in one side of one band, a
side's panels stacked; a band is as tall as its taller side, and a side's hole is the band's height less its stack.

Two parts, as the masonry layout has (z3page.py, logic-based Benders):

- ``encode_fits``, in the master (pseudo-Boolean): the first screen's panels fit on it in bands, EXACTLY. Two bands of
  one type can be merged into one, each side's stacks one after the other, and the merged band is no taller than the
  two (max(a + c, b + d) <= max(a, b) + max(c, d)); a full-width panel is a band of its own anywhere. So a first screen
  fits in some stack of bands exactly when it fits with one band of each type, and that is: each panel in one side of
  its type's band (a Boolean per side its span stands in), and for every choice of one side per band, the chosen
  sides' stacks (each panel's height and the row gap) at most the screen's height and a gap. The sides of a band of
  equal sides are interchangeable, so they are taken tallest first (a symmetry cut, no page lost), and the choice is
  only over the bands of unequal sides: four sums on the wide grid. Every first screen the master proposes can be
  placed, so none comes back unplaced (the masonry layout's round cap).
- ``place``, the packer: the master's first-screen set arranged in bands (each panel of a span with more than one
  side, 4 and 6, in the side, among all arrangements, that leaves the least holes: an exact search), the bands in
  order of the most important panel in each, a side's panels by importance from the top, and the side holding the more
  important panel on the left; each first-screen panel grown within its height range into its side's hole (and the
  last band's down to the fold); the holes measured exactly, as the masonry packer measures them. The rest of the
  page under it in bands too, most important first, each band's other sides filled with the most important panels
  of their spans while they are no taller than its tallest side.

Narrow screens: a band type stands only where the grid draws every one of its sides' spans, so at the narrow band (12
only) every band is full, the sidebars collapsed into the stack."""

from __future__ import annotations

import functools
import itertools
import json
from pathlib import Path

COLS = 12
import os
SYMMETRY = os.environ.get("ERGOSTAT_BANDS_SYMMETRY", "1") == "1"   # (equal sides tallest first: a method switch)
IMPLIED = os.environ.get("ERGOSTAT_BANDS_IMPLIED_LP", "0") == "1"   # (the fit's linear relaxation beside it: a method
#   switch, off. Measured 2026-12-07: $system 166 -> 65 s and the goal page 112 -> 70 s, but the first screen's coverage
#   aspirations ran out of work where they had not (unknown: not reached), 85.7 -> 59.0 and 71.3 -> 56.4 of importance)
MOST = 20_000                     # arrangements of a first screen searched for the least holes (then the first found)


@functools.lru_cache(maxsize=1)
def catalogue() -> dict:
    return json.loads((Path(__file__).with_name("bands.json")).read_text())


def types_for(spans) -> list[dict]:
    """The band types the grid can draw here: each side's span one it draws (``SPANS``: 12 only at the narrow band)."""
    sp = {int(w) for w in spans or []}
    return [t for t in catalogue()["bands"] if all(int(w) in sp for w in t["sides"]) and sum(t["sides"]) == COLS]


def _sides(w: int, types: list[dict]) -> list[tuple[str, int]]:
    return [(t["id"], j) for t in types for j, x in enumerate(t["sides"]) if int(x) == int(w)]


def encode_fits(M) -> None:
    """The master's ``fits`` in bands: the first screen's panels fit on it in bands, exactly (the module's account)."""
    if os.environ.get("ERGOSTAT_BANDS_EXACT", "1") != "1":      # (a measurement only: the masonry relaxations alone)
        return
    M.band_sides = _encode(M, [(gid, k, o, tb) for gid, g in M.G.items() for k, (o, tb) in enumerate(g["tb"])],
                           M.F, "fits", "side")


def encode_length(M) -> None:
    """The master's ``page length`` in bands: the whole page in bands at most ``page_screens`` screens long, exactly as
    the first screen's fit is (one band of each type is the shortest stack of bands any set of panels has). Masonry's
    is the area alone, a capacity its packer does not meet (a page of 5.5 screens under a length of 4)."""
    _encode(M, [(gid, k, o, b) for gid, g in M.G.items() for k, (o, b) in enumerate(g["pairs"])],
            int(M.th["page_screens"] * M.F), "page length", "pside")


def _encode(M, choices: list, cap: int, fam: str, tag: str) -> dict:
    """Each choice (a section's option, its literal) in one side of one band of each type, and for every choice of one
    side per band the chosen sides' stacks at most ``cap`` and a gap (pseudo-Boolean sums), under the family ``fam``."""
    z3 = M.z3
    types = types_for(M.inst.get("spans") or [3, 4, 6, 8, 9, 12])
    side: dict = {}
    for gid, k, o, lit in choices:
        where = _sides(o["w"], types)
        if not where:
            M._add(fam, z3.Not(lit))                 # (a span no band draws here)
            continue
        if len(where) == 1:
            side.setdefault(where[0], []).append((lit, o["h"] + M.gap))
            continue
        ys = [z3.Bool(f"{tag}[{gid},{k},{t}:{j}]", lit.ctx) for t, j in where]     # (in the formula's context)
        M.s.add(z3.PbEq([(y, 1) for y in ys] + [(z3.Not(lit), 1)], 1))     # (chosen: in one side)
        for y, w in zip(ys, where):
            side.setdefault(w, []).append((y, o["h"] + M.gap))
    sym = [t for t in types if len(t["sides"]) > 1 and len(set(t["sides"])) == 1]
    for t in sym if SYMMETRY else []:               # (equal sides interchangeable: the tallest first)
        for j in range(len(t["sides"]) - 1):
            a, b = side.get((t["id"], j), []), side.get((t["id"], j + 1), [])
            if b:
                M.s.add(z3.PbGe(a + [(z3.Not(lit), c) for lit, c in b], sum(c for _, c in b)))
    asym = [t for t in types if len(set(t["sides"])) > 1 or (not SYMMETRY and len(t["sides"]) > 1)]
    for pick in itertools.product(*[range(len(t["sides"])) for t in asym]):
        terms = []
        for t in types:
            j = pick[asym.index(t)] if t in asym else 0
            terms += side.get((t["id"], j), [])
        if terms:
            c = z3.PbLe(terms, cap + M.gap)
            if fam == "fits":
                M.packing_bounds.append(c)
            M._add(fam, c)
    if IMPLIED:
        _implied(M, choices, cap, fam, types)
    return side


def _implied(M, choices: list, cap: int, fam: str, types: list[dict]) -> None:
    """The same fit's linear relaxation, with no side chosen (implied by the sums above, so no page is lost: they let
    a check refute a set of panels at once, where the sums above must refute every choice of side). A band's height is
    at least each of its sides' stacks: the full band its 12s, the 9|3 band its 9s or its 3s, the halves half their
    6s; the 4s stand beside the 8s or in thirds, and the least the 8|4 band and the thirds take together, over every
    split of the 4s, is the larger of the 8s and (2 x 8s + 4s) / 3. Each choice of those lower bounds, times 6 for
    integers, at most ``cap`` and a gap."""
    z3 = M.z3
    ids = {t["id"] for t in types}
    by: dict = {}
    for _gid, _k, o, lit in choices:
        by.setdefault(int(o["w"]), []).append((lit, o["h"] + M.gap))
    # (each a list of alternative lower bounds, each a {span: weight x 6})
    parts = [[{12: 6}]]
    if "main-margin" in ids:
        parts.append([{9: 6}, {3: 6}])
    if "halves" in ids:
        parts.append([{6: 3}])
    if "main-side" in ids and "thirds" in ids:
        parts.append([{8: 6}, {8: 4, 4: 2}])
    elif "main-side" in ids:
        parts.append([{8: 6}, {4: 6}])
    elif "thirds" in ids:
        parts.append([{4: 2}])
    for pick in itertools.product(*parts):
        wt: dict = {}
        for d in pick:
            for w, x in d.items():
                wt[w] = wt.get(w, 0) + x
        terms = [(lit, wt[w] * c) for w, xs in by.items() if w in wt for lit, c in xs]
        if terms:
            M._add(fam, z3.PbLe(terms, 6 * (cap + M.gap)))


# ================================================================= the packer

def _key(i: dict) -> tuple:
    return (-i["imp"], -i["h"], str(i["g"]))


def _assignments(tops: list[dict], types: list[dict]):
    """Every arrangement of the first screen's panels in one band of each type (a span with one side has it; 4 and 6
    each side theirs may be in), equal sides taken in turn (an empty one only the first of them: no arrangement twice)."""
    fixed, free = {}, []
    for it in sorted(tops, key=_key):
        where = _sides(it["w"], types)
        if len(where) == 1:
            fixed.setdefault(where[0], []).append(it)
        elif where:
            free.append((it, where))
    eq = {t["id"] for t in types if len(t["sides"]) > 1 and len(set(t["sides"])) == 1}
    out: dict = {k: list(v) for k, v in fixed.items()}

    def go(n):
        if n == len(free):
            yield {k: list(v) for k, v in out.items()}
            return
        it, where = free[n]
        for t, j in where:
            if t in eq and j > 0 and not out.get((t, j - 1)):
                continue                            # (an empty equal side only the first of them)
            out.setdefault((t, j), []).append(it)
            yield from go(n + 1)
            out[(t, j)].pop()
    yield from go(0)


def _bands_of(assign: dict, types: list[dict]) -> list[dict]:
    """An arrangement as bands: each full-width panel a band of its own, one band of each other type that has panels;
    each band's sides with their panels by importance, the side with the more important panel on the left (a mirrored
    type turned, equal sides reordered); the bands by their most important panel."""
    out = []
    for t in types:
        sides = [sorted(assign.get((t["id"], j), []), key=_key) for j in range(len(t["sides"]))]
        if not any(sides):
            continue
        if len(t["sides"]) == 1:
            out += [{"type": t["id"], "sides": [(int(t["sides"][0]), [it])]} for it in sides[0]]
            continue
        pairs = [(int(w), s) for w, s in zip(t["sides"], sides)]
        best = lambda p: max((i["imp"] for i in p[1]), default=-1)       # noqa: E731
        if t.get("mirror") or len(set(t["sides"])) == 1:
            pairs = sorted(pairs, key=lambda p: -best(p))                 # (stable: the main side first on a tie)
        out.append({"type": t["id"], "sides": pairs})
    return sorted(out, key=lambda b: (-max(i["imp"] for _, s in b["sides"] for i in s),
                                      str(min(str(i["g"]) for _, s in b["sides"] for i in s))))


def _lay(bands: list[dict], y0: int, gap: int, pos: dict) -> int:
    """Each band's panels placed from ``y0``: its sides side by side, each side's panels stacked. Returns the bottom of
    the last band plus the gap (where the next starts)."""
    y = y0
    for b in bands:
        x, bottom = 0, y
        b["y"], b["sides_at"] = y, []
        for w, s in b["sides"]:
            yy = y
            for it in s:
                pos[it["g"]] = (x, yy)
                yy += it["h"] + gap
            b["sides_at"].append({"x": x, "w": w, "keys": [it["g"] for it in s]})
            bottom = max(bottom, yy)
            x += w
        b["h"] = max(0, bottom - gap - y)
        y = bottom
    return y


def _rest(rest: list[dict], types: list[dict], gap: int) -> list[dict]:
    """The page under the first screen in bands, most important first: each panel opens a band of a type it stands in
    (a 4 beside an 8 while one is left, else in thirds), whose other sides are filled with the most important panels
    of their spans, the shortest side first, while it is no taller than the band's tallest side."""
    left = sorted(rest, key=_key)
    ids = {t["id"]: t for t in types}
    out = []
    while left:
        it = left.pop(0)
        where = _sides(it["w"], types)
        if not where:
            out.append({"type": "full", "sides": [(int(it["w"]), [it])]})
            continue
        if len(where) > 1 and int(it["w"]) == 4:
            eight = any(int(x["w"]) == 8 for x in left)
            where = sorted(where, key=lambda tj: (ids[tj[0]].get("mirror") is not True) if eight else
                           (ids[tj[0]].get("mirror") is True))
        t = ids[where[0][0]]
        sides = [[] for _ in t["sides"]]
        sides[where[0][1]].append(it)
        stack = lambda s: sum(i["h"] + gap for i in s)                   # noqa: E731
        while len(t["sides"]) > 1:
            done = True
            for j in sorted(range(len(sides)), key=lambda j: (stack(sides[j]), j)):
                c = next((x for x in left if int(x["w"]) == int(t["sides"][j])), None)
                if c is not None and (not sides[j] or stack(sides[j]) + c["h"] + gap <= max(map(stack, sides))):
                    sides[j].append(c)
                    left.remove(c)
                    done = False
                    break
            if done:
                break
        out += _bands_of({(t["id"], j): s for j, s in enumerate(sides)}, [t]) if len(t["sides"]) > 1 else \
            [{"type": t["id"], "sides": [(int(t["sides"][0]), [it])]}]
    # (a band with a side left empty, its panels moved into an earlier band's side of their span where they stand
    # within that band's height: its holes filled, no band made taller; a band left with nothing goes)
    stack = lambda s: sum(i["h"] + gap for i in s)                       # noqa: E731
    for n, b in enumerate(out):
        if len(b["sides"]) < 2 or all(s for _, s in b["sides"]):
            continue
        for w, s in b["sides"]:
            for it in list(s):
                for e in out[:n]:
                    if not any(s2 for _, s2 in e["sides"]):
                        continue
                    H = max(stack(s2) for _, s2 in e["sides"])
                    dest = next((s2 for w2, s2 in sorted(e["sides"], key=lambda p: stack(p[1]))
                                 if w2 == w and s2 is not s and stack(s2) + it["h"] + gap <= H), None)
                    if dest is not None:
                        dest.append(it)
                        s.remove(it)
                        break
    return [b for b in out if any(s for _, s in b["sides"])]


def _merged(rest: list[dict], types: list[dict], gap: int) -> list[dict]:
    """The rest as the shortest stack of bands: one band of each type (the master's ``page length``), each 4 and 6 put,
    the tallest first, in the side that lengthens the stack least."""
    assign: dict = {}
    stack = lambda k: sum(i["h"] + gap for i in assign.get(k, []))      # noqa: E731

    def total():
        return sum(max(stack((t["id"], j)) for j in range(len(t["sides"]))) for t in types)
    free = []
    for it in sorted(rest, key=lambda i: (-i["h"], str(i["g"]))):
        where = _sides(it["w"], types) or [("full", 0)]
        if len(where) == 1:
            assign.setdefault(where[0], []).append(it)
        else:
            free.append((it, where))
    for it, where in free:
        best = None
        for k in where:
            assign.setdefault(k, []).append(it)
            v = total()
            assign[k].pop()
            if best is None or v < best[0]:
                best = (v, k)
        assign[best[1]].append(it)
    return _bands_of(assign, types)


def place(items: list[dict], F: int, gap: int, spans, length: int | None = None) -> dict | None:
    """The packer in bands: ``{pos, grown, holes, share, H1, bands}``, or None when the first-screen set fits in no
    arrangement (the master's ``fits`` says it does, so only with ``fits`` given up). Its holes are measured as the
    masonry packer measures them (z3page._measured), of the arrangement with the least."""
    from .z3page import _measured
    types = types_for(spans)
    tops = [i for i in items if i["top"]]
    rest = [i for i in items if not i["top"]]
    best = None
    for n, assign in enumerate(_assignments(tops, types)):
        if n >= MOST and best is not None:
            break
        bands = _bands_of(assign, types)
        pos: dict = {}
        bottom = _lay(bands, 0, gap, pos)
        if tops and bottom - gap > F:
            continue
        # (a side's last panel grows into its side's hole, no lower than its band's bottom: the band is drawn as one
        # row of the page; the last band's down to the fold)
        cap = {sa[-1]["g"]: b["y"] + b["h"] for b in bands[:-1] for _, sa in b["sides"] if sa}
        got = _measured(tops, pos, F, gap, _key, H1=F if rest else None, cap=cap)
        if best is None or got["share"] < best[0]["share"]:
            best = (got, bands)
    if best is None:
        if tops:
            return None
        best = ({"pos": {}, "grown": {}, "holes": 0, "share": 0.0, "H1": 0}, [])
    got, bands = best
    pos = dict(got["pos"])
    # (the first screen's bands as grown: each band as tall as its tallest side grown, the next under it)
    y0 = 0
    for b in bands:
        b["h"] = max([got["grown"][g] + pos[g][1] - b["y"] for sa in b["sides_at"] for g in sa["keys"]] or [0])
        y0 = max(y0, b["y"] + b["h"] + gap)
    more = _rest(rest, types, gap)
    if length is not None and _lay(more, y0, gap, {}) - gap > length:
        # (longer than the page's length in reading order: the shortest stack, one band of each type, which the master's
        # page length holds of the whole page)
        short = _merged(rest, types, gap)
        if _lay(short, y0, gap, {}) < _lay(more, y0, gap, {}):
            more = short
    _lay(more, y0, gap, pos)
    out = [{"type": b["type"], "top": i < len(bands), "y": b["y"], "h": b["h"], "sides": b["sides_at"]}
           for i, b in enumerate(bands + more)]
    return {**got, "pos": pos, "bands": out}
