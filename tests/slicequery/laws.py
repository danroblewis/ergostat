"""The laws of design section 8 as checks on the engine (ergostat/slicequery), each a function of a generated graph and
a seeded random that returns None, or what broke. tests/slicequery/test_laws.py runs each on many graphs; the mutants
(test_mutants.py) break one definition the way an audit or review finding did and show some check fails."""

from __future__ import annotations

from collections import Counter

from ergostat.slicequery import evaluate as ev
from ergostat.slicequery import picture, reflect, render
from ergostat.slicequery.parse import parse, parse_step
from ergostat.slicequery.slice import Ctx, Slice, context, in_window

from . import gen

NOW = 9


def run_steps(g, steps, start=None):
    ctx = Ctx(g, frozenset(range(g.n)))
    sl = start or Slice(ctx.S0)
    for t in steps:
        sl = ev.apply(ctx, sl, parse_step(t))
    return ctx, sl


def step(g, sl, t):
    return ev.apply(Ctx(g, frozenset(range(g.n))), sl, parse_step(t))


def keys(g, H):
    return {g.key[i] for i in H}


def query(steps):
    return " | ".join(["all"] + steps)


def L1(g, ref, rng):
    _, sl = run_steps(g, gen.pipeline(rng))
    n = rng.choice(gen.NARROW)
    if not step(g, sl, n) <= sl:
        return f"L1: {n} grew the slice"


def L2(g, ref, rng):
    _, big = run_steps(g, gen.pipeline(rng))
    _, small = run_steps(g, [rng.choice(gen.NARROW) for _ in range(rng.randint(1, 3))], big)
    s = rng.choice(gen.ALL)
    if not small <= big:
        return "L2: a narrowing grew"
    if not step(g, small, s) <= step(g, big, s):
        return f"L2: {s} is not monotone"


def L3(g, ref, rng):
    p = gen.pipeline(rng)
    n = rng.choice(gen.NARROW)
    i = rng.randint(0, len(p))
    _, a = run_steps(g, p)
    _, b = run_steps(g, p[:i] + [n] + p[i:])
    if not b <= a:
        return f"L3: inserting {n} at {i} of {p} grew the answer"


def L4(g, ref, rng):
    _, sl = run_steps(g, gen.pipeline(rng))
    n = rng.choice(gen.NARROW)
    once = step(g, sl, n)
    if step(g, once, n) != once:
        return f"L4: {n} twice is not {n} once"


WHERES = [t for t in gen.NARROW if t.startswith(("where", "during", "without")) or t in gen.NOUNS]


def L5(g, ref, rng):
    _, sl = run_steps(g, gen.pipeline(rng))
    a, b = rng.choice(WHERES), rng.choice(WHERES)
    if step(g, step(g, sl, a), b) != step(g, step(g, sl, b), a):
        return f"L5: {a} and {b} do not commute"


def L6(g, ref, rng):
    ctx, sl = run_steps(g, gen.pipeline(rng))
    f = "follow " + rng.choice(gen.PATHS)
    out = step(g, sl, f)
    if not (sl <= out and out.H <= ctx.S0 and out.W == sl.W):
        return f"L6: {f} left the start or narrowed"


def well_formed(g, ctx, sl):
    up = {c for x in sl.H for c in list(g.chain(x))[1:]}
    return sl.H <= ctx.S0 and all(in_window(g, x, sl.W) for x in sl.H) and context(g, sl.H) == up - sl.H


def L7(g, ref, rng):
    p = gen.pipeline(rng)
    a = ev.evaluate(g, query(p), now=NOW)
    for _, sl in a.trail:
        if not (isinstance(sl, Slice) and well_formed(g, a.ctx, sl)):
            return f"L7: a prefix of {p} is not a slice"
    p = gen.pipeline(rng, gen.WINDOWLESS)
    q = gen.pipeline(rng, gen.WINDOWLESS)
    x = ev.evaluate(g, query(p + q), now=NOW)
    y = ev.evaluate(g, " | ".join(["(" + query(p) + ")"] + q), now=NOW)
    if x.slice != y.slice:
        return f"L7: ({query(p)}) | {q} is not {query(p + q)}"


AS = ["as table", "as table of items", "as stat", "as bars of items by b", "as graph of blocks", "as graph",
      "as table of items by b count, mean a, p90 a", "as table of events sorted by time desc first 2",
      "as bars of nothings", "as stat of events by type", "as series", "as series of events by type",
      "as dynamics", "as control", "as process", "as unicorns", "as table of items sorted by nothing"]


def L8(g, ref, rng):
    r = rng.choice(AS)
    a = ev.evaluate(g, query(gen.pipeline(rng) + [r]), now=NOW)
    out = render.draw(a)
    if not isinstance(out, dict) or "shape" not in out:
        return f"L8: {r} drew no shape"
    held = {g.kind[x] for x in a.slice.H}
    if r.startswith("as table of items") and "item" not in held and not any("no items" in n for n in out["notes"]):
        return f"L8: {r} on a slice without items says nothing"


def L9(g, ref, rng):
    r = rng.choice(AS[:8]).replace(" first 2", "")
    p = gen.pipeline(rng)
    n = rng.choice(gen.NARROW)
    a = ev.evaluate(g, query(p + [r]), now=NOW)
    b = ev.evaluate(g, query(p + [n, r]), now=NOW)
    ma, mb = render.draw(a)["marks"], render.draw(b)["marks"]
    if not mb <= ma:
        return f"L9: {n} added marks to {r}"


def L10(g, ref, rng):
    a = ev.evaluate(g, query(gen.pipeline(rng)), now=NOW)
    pic = picture.picture(a, buckets=5)
    S = a.slice.H
    if pic["held"] != dict(Counter(g.kind[x] for x in S)):
        return "L10: held"
    for x in range(g.n):                               # volumes: held members below x, by brute force
        desc = Counter(g.kind[y] for y in S if x in list(g.chain(y))[1:])
        if pic["tree"].get(x, {"volume": {}})["volume"] != dict(desc):
            return f"L10: volume of {g.key[x]}"
    cut = sum(1 for x in S for _, y in g.out[x] if y not in S and y in a.ctx.S0) + \
        sum(1 for x in S for _, y in g.inn[x] if y not in S and y in a.ctx.S0)
    if not sum(b["edges"] for b in pic["boundary"]) == cut == sum(b["edges"] for b in pic["bundles"]):
        return "L10: boundary edges"
    for b in pic["boundary"]:                          # a stub's count is what its click adds (review 6)
        after = ev.apply(a.ctx, a.slice, parse_step(b["step"]))
        if len(after.H - S) != b["adds"] or Counter(g.kind[x] for x in after.H - S) != Counter(b["adds_by_kind"]):
            return f"L10: {b['step']} adds {len(after.H - S)}, the stub says {b['adds']}"
    lo, hi = a.slice.W
    width = (hi - lo) / 5 if hi > lo else 1.0
    want = [0] * 5
    for x in S:
        t = g.time[x]
        if t is not None:
            want[min(4, max(0, int((t - lo) / width)))] += 1
    if pic["time"]["counts"] != want:
        return "L10: time"
    if sum(r["edges"] for r in pic["relations"]) != sum(1 for x in S for _, y in g.out[x] if y in S):
        return "L10: relations inside"
    for (_, prev), (_, cur), d in zip(a.trail, a.trail[1:], pic["steps"]):
        for k in set(Counter(g.kind[x] for x in prev.H)):
            if d["kept"].get(k, 0) + d["cut"].get(k, 0) != sum(1 for x in prev.H if g.kind[x] == k):
                return "L10: trail"
    if pic["distinct_events"] != len({g.get(x, "event") for x in S if g.kind[x] == "event"} - {None}):
        return "L10: distinct events"
    v = picture.view(a, pic, buckets=5)                # the page's data says the same numbers
    if v["held"] != pic["held"] or v["total"] != len(S):
        return "L10: the view"
    for box in v["boxes"]:
        for row in box["rows"]:
            if "dots" in row and sum(1 for d in row["dots"] if d[1] == 0) != row["held"]:
                return f"L10: the dots of {box['name']}"


def L11(g, ref, rng):
    p = gen.pipeline(rng)
    a = ev.evaluate(g, query(p), now=NOW)
    mg = reflect.meta_graph(g, a)
    held = Counter(g.kind[x] for x in a.slice.H)
    for k in g.by_kind:
        if mg.attrs[mg.index[f"kind:{k}"]]["n"] != held[k]:
            return f"L11: kind {k}"
    for v in mg.by_kind.get("value", ()):           # each value's count is what its step keeps of its scope
        at = mg.attrs[v]
        after = ev.apply(a.ctx, a.slice, parse_step(at["step"]))
        kind = mg.name[mg.parent[mg.parent[v]]]
        if at["n"] != sum(1 for x in after.H if g.scope(x) == at["scope"] and g.kind[x] == kind):
            return f"L11: {at['step']} keeps another count than {at['n']}"
    for x in mg.by_kind.get("next", ()):            # each next step keeps (or adds) what it says
        at = mg.attrs[x]
        after = ev.apply(a.ctx, a.slice, parse_step(at["text"]))
        got = len(after.H - a.slice.H) if at["does"] == "widens" else len(after.H)
        if got != at["keeps"]:
            return f"L11: next {at['text']}"
    m = ev.evaluate(g, "meta (" + query(p) + ") | kinds | where n > 0", now=NOW)
    if {m.g.name[x] for x in m.slice.H if m.g.kind[x] == "kind"} != set(held):
        return "L11: meta (Q) | kinds | where n > 0"
    ev.evaluate(g, "meta (meta (" + query(p) + "))", now=NOW)


def L12(g, ref, rng):
    """Each step against its set definition, by brute force on the reference graph (gen's own containment walks,
    path parser and Brzozowski derivatives; simple paths by enumeration)."""
    ctx, sl = run_steps(g, gen.pipeline(rng))
    t = rng.choice(gen.ALL)
    got = keys(g, step(g, sl, t).H)
    H = keys(g, sl.H)
    S0 = set(ref.order)
    s = parse_step(t)
    if s.word == "noun":
        want = H & gen.down(ref, gen.named(ref, *s.args))
    elif s.word in ("unknown", "unreadable"):
        want = H
    elif s.word == "where":
        test = s.args[0]
        declared = {}
        for x in ref.order:
            declared.setdefault(gen.scope(ref, x), set()).update(ref.attrs[x], ("id", "name", "kind"))

        def tests(x):
            return any((c.scope is None or c.scope in (gen.scope(ref, x), ref.kind[x])) and c.attr in declared[gen.scope(ref, x)]
                       for c in test.leaves())

        def value(x, a):
            return ref.attrs[x][a] if a in ref.attrs[x] else {"id": x, "name": ref.name[x], "kind": ref.kind[x]}.get(a)

        class View:                                    # the test read on the reference graph's members
            def get(self, x, a):
                return value(x, a)

        def keep(x):
            for c in gen.chain(ref, x):
                if tests(c):
                    return test.eval(View(), c) is True
            return True
        want = {x for x in H if keep(x)}
    elif s.word == "without":
        want = H - gen.down(ref, gen.named(ref, *s.args))
    elif s.word == "during":
        lo, hi = max(sl.W[0], s.args[0]), min(sl.W[1], s.args[1])
        want = {x for x in H if ref.kind[x] != "event" or lo <= ref.attrs[x]["time"] <= hi}
    elif s.word == "follow":
        want = H | (S0 & gen.down(ref, gen.follow_ends(ref, s.args[0], H, S0)))
    else:
        a, b, along, record = s.args
        want = gen.between_naive(ref, H, a, b, along, record)
    if got != want:
        return f"L12: {t} after {sorted(H)[:3]}...: {sorted(got ^ want)[:4]}"


def L12_paths(g, ref, rng):
    """Every path form, {n,m} included, against the derivative oracle (review 4)."""
    _, sl = run_steps(g, gen.pipeline(rng, gen.NARROW, 2))
    path = rng.choice(gen.PATHS)
    got = keys(g, step(g, sl, "follow " + path).H)
    H, S0 = keys(g, sl.H), set(ref.order)
    if got != H | (S0 & gen.down(ref, gen.follow_ends(ref, path, H, S0))):
        return f"L12: follow {path}"


LAWS = {"L1": L1, "L2": L2, "L3": L3, "L4": L4, "L5": L5, "L6": L6, "L7": L7, "L8": L8, "L9": L9, "L10": L10,
        "L11": L11, "L12": L12, "L12_paths": L12_paths}


def check(law, seed: int, graphs: int, tries: int):
    """The law's first failure over ``graphs`` generated graphs, ``tries`` random cases each; None when it holds."""
    import random
    rng = random.Random(seed * 7919 + 13)
    for g, ref in gen.graphs(seed, graphs):
        for _ in range(tries):
            why = law(g, ref, rng)
            if why:
                return why
    return None


__all__ = ["LAWS", "check", "parse"]
