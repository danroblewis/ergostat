"""The laws of docs/proposals/model-algebra.md 8.1, as checks on one world. Each check asks the engine through the
adapter and returns ``Finding``s: one per (law, family) instance, ``ok``, ``violated`` (with the two queries and what
differed) or ``unsupported`` (the engine has no form for a query the law needs).

The oracle compares only what the law names: part ids, row ids, drawn nodes (a box exempts the node check, 8.1
*Drawings*), the loops a control drawing draws and its rows, events' ids and the totals an answer states. Never the
readings' values."""

from __future__ import annotations

import random
from dataclasses import dataclass

from . import gen_query as Q
from .adapter import Refused, Unsupported, World, drawn, ids, loops_drawn, run

CAP = 500                     # today's bound on items' rows: past it a set is compared by its total only


@dataclass
class Finding:
    law: str
    family: str
    status: str                # ok, violated, unsupported
    detail: str = ""


class _Memo:
    """One world's answers, each asked once."""

    def __init__(self, w: World):
        self.w, self.got = w, {}

    def __call__(self, text: str):
        if text not in self.got:
            try:
                self.got[text] = run(text, self.w)
            except Refused as e:
                self.got[text] = Refused(e.reason)
            except Unsupported as e:
                self.got[text] = e
            except Exception as e:              # (the engine broke: a finding, not a stop)
                self.got[text] = Refused(f"crashed: {type(e).__name__}: {e}")
        return self.got[text]


def _boxes(a: dict) -> tuple[dict[str, str], bool]:
    """Each node a box of ``a`` holds, mapped to the box (8.1 *Drawings*); and whether every box says what it holds."""
    held: dict[str, str] = {}
    told = True
    for n in a.get("nodes") or []:
        if isinstance(n, dict) and (n.get("kind") == "system" or n.get("role") == "subsystem"):
            inside = n.get("holds")
            if isinstance(inside, list):
                held.update({str(x): n["id"] for x in inside})
            else:
                told = False
    return held, told


def _drawn_parts(a: dict) -> set[str]:
    """The nodes drawn, without a cut edge's stub (a drop draws one where a kept part's neighbour went: 9.6)."""
    return {x for x in drawn(a) if not x.startswith("stub:")}


def subset(after: dict, before: dict, holds: set[str] | None = None) -> str | None:
    """Why ``after`` is not within ``before`` (L1), or None. ``holds``: the parts the input slice holds (its ``as
    table``), as drawn node ids: a part the input holds but drew at its edge (a cloud where a flow leaves the view)
    may be drawn whole once a narrowing leaves it inside, and that is not growth."""
    shape = before.get("shape")
    if after.get("shape") != shape:
        return f"shape {after.get('shape')} against {shape}"
    if shape == "control":
        if not set(loops_drawn(after)) <= set(loops_drawn(before)):
            return f"loops grew: {sorted(set(loops_drawn(after)) - set(loops_drawn(before)))}"
        ga = {r.get("goal") for r in after.get("rows") or []}
        gb = {r.get("goal") for r in before.get("rows") or []}
        if not ga <= gb:
            return f"rows grew: {sorted(ga - gb)}"
    if shape in ("control", "dynamics", "process"):
        held, told = _boxes(before)
        if not told:                          # (a box that does not say what it holds: only the loops compared)
            return None
        grew = {held.get(x, x) for x in _drawn_parts(after)} - _drawn_parts(before) - (holds or set())
        if grew:
            return f"nodes grew: {sorted(grew)[:8]}"
        return None
    ta, tb = after.get("total"), before.get("total")
    if isinstance(ta, (int, float)) and isinstance(tb, (int, float)) and ta > tb:
        return f"total grew: {ta} > {tb}"
    if len(after.get("rows") or after.get("events") or []) >= CAP or len(before.get("rows") or []) >= CAP:
        return None
    if shape == "log":
        if isinstance(ta, (int, float)) and isinstance(tb, (int, float)):
            return None                    # (a log's page: the totals say it; the pages may hold other events)
    extra = ids(after) - ids(before)
    if extra:
        return f"ids grew: {sorted(map(str, extra))[:6]}"
    return None


def same(a: dict, b: dict) -> str | None:
    """Why two answers differ in what the laws compare, or None."""
    if a.get("shape") != b.get("shape"):
        return f"shape {a.get('shape')} against {b.get('shape')}"
    if a.get("shape") == "control" and loops_drawn(a) != loops_drawn(b):
        return f"loops {loops_drawn(a)} against {loops_drawn(b)}"
    if a.get("total") != b.get("total"):
        return f"total {a.get('total')} against {b.get('total')}"
    if a.get("shape") != "log" and ids(a) != ids(b):
        d = sorted(map(str, ids(a) ^ ids(b)))
        return f"ids differ: {d[:6]}"
    return None


def _status(a, b, cmp) -> tuple[str, str]:
    """Compare two outcomes: either unsupported; an error on one side only; both errors; or ``cmp`` of the answers."""
    if isinstance(a, Unsupported) or isinstance(b, Unsupported):
        return "unsupported", str(a if isinstance(a, Unsupported) else b)
    if isinstance(a, Refused) and isinstance(b, Refused):
        return "ok", ""
    if isinstance(a, Refused) or isinstance(b, Refused):
        e = a if isinstance(a, Refused) else b
        return "violated", f"error on one side only: {e.reason[:120]}"
    why = cmp(a, b)
    return ("violated", why) if why else ("ok", "")


CONVERSION_ON_EMPTY = "an emptied slice errors"


def _find(out, law, fam, a_text, b_text, a, b, cmp):
    st, why = _status(a, b, cmp)
    if st == "violated" and why.startswith("error on one side only") and (" follows " in why
                                                                          or "none of these parts" in why):
        fam = CONVERSION_ON_EMPTY        # (items, runs, events, series after a narrowing left none of what they read)
    out.append(Finding(law, fam, st, f"{a_text}  ⟂  {b_text}: {why}" if why else ""))


def check_world(w: World, seed: int, laws: set[str], bases: int = 3) -> list[Finding]:
    """The laws named in ``laws`` (L1 to L10), on ``bases`` random queries of ``w``."""
    r = random.Random(seed)
    ask = _Memo(w)
    d = w.facts
    out: list[Finding] = []
    for _ in range(bases):
        cands = Q.steps(d, r)
        plain = [s for s in cands if s.fixed and not s.legacy and s.family in
                 ("noun", "quality", "drop-quality", "drop-noun", "keep", "where", "goal", "materialization")]
        start = r.choice(Q.starts(d))
        chain = r.sample(plain, r.randint(0, 2))
        probe = r.choice(Q.PROBES)
        base = Q.query(start, chain, probe)
        b = ask(base)
        holds: set[str] = set()
        if probe in ("as control", "as dynamics") and "L1" in laws:
            t = ask(Q.query(start, chain, "as table"))
            holds = {x.replace(".", ":", 1) for x in ids(t)} if isinstance(t, dict) else set()
        twice = set(r.sample(cands, min(8, len(cands)))) | {s for s in cands if s.legacy} if "L2" in laws else set()
        for n in cands if "L1" in laws else sorted(twice, key=lambda s: s.text):
            one = Q.query(start, [*chain, n], probe)
            if "L1" in laws:
                _find(out, "L1", n.family, one, base, ask(one), b, lambda x, y: subset(x, y, holds))
            if "L2" in laws and n in twice:
                two = Q.query(start, [*chain, n, n], probe)
                _find(out, "L2", n.family, two, one, ask(two), ask(one), same)
        if "L3" in laws:
            fixed = [s for s in cands if s.fixed and not s.legacy]
            for n in r.sample(fixed, min(6, len(fixed))):
                m = r.choice(fixed)
                nm, mn = Q.query(start, [*chain, n, m], probe), Q.query(start, [*chain, m, n], probe)
                fam = " · ".join(sorted({n.family, m.family}))      # (a pair: either may be the one at fault)
                _find(out, "L3", fam, nm, mn, ask(nm), ask(mn), same)
        if "L4" in laws:
            for v in Q.lenses(d, r):
                for pr in ("as table", r.choice(("items | as table", "runs | as table", "events | as log"))):
                    a_, b_ = Q.query(start, [*chain, Q.Step(v, "lens")], pr), Q.query(start, chain, pr)
                    _find(out, "L4", v.split()[0] + (" edges" if "edges" in v else ""), a_, b_, ask(a_), ask(b_),
                          same)
        if laws & {"L5", "L6", "L7", "L9", "L10"}:
            other = Q.slice_text(r.choice(Q.starts(d)), r.sample(plain, r.randint(0, 2)))
            this = Q.slice_text(start, chain)
            out += _set_laws(ask, laws, this, other, [s for s in cands if s.fixed and not s.legacy], r)
    return out


def _union_ok(u: dict, parts: list[dict]) -> str | None:
    want = set().union(*(ids(p) for p in parts))
    got = ids(u)
    if got != want:
        return f"union {len(got)} parts, members' union {len(want)}: {sorted(map(str, got ^ want))[:6]}"
    return None


def _set_laws(ask, laws, A: str, B: str, fixed, r) -> list[Finding]:
    out: list[Finding] = []
    T = "as table"

    def q(s):
        return f"{s} | {T}"
    if "L5" in laws:
        ab, ba, aa = f"({A}; {B})", f"({B}; {A})", f"({A}; {A})"
        st, why = _status(ask(q(ab)), ask(q(A)), lambda u, a: _union_ok(u, [a, ask(q(B))])
                          if not isinstance(ask(q(B)), (Refused, Unsupported)) else None)
        out.append(Finding("L5", "union", st, f"{q(ab)}: {why}" if why else ""))
        _find(out, "L5", "commutative", q(ab), q(ba), ask(q(ab)), ask(q(ba)), same)
        _find(out, "L5", "idempotent", q(aa), q(A), ask(q(aa)), ask(q(A)), same)
    if "L6" in laws:
        inter, diff = f"{A} | in ({B})", f"{A} | drop ({B})"
        a, b = ask(q(A)), ask(q(B))

        def is_inter(x, _):
            want = ids(a) & ids(b)
            return None if ids(x) == want else f"{len(ids(x))} parts, A ∩ B {len(want)}"

        def is_diff(x, _):
            want = ids(a) - ids(b)
            return None if ids(x) == want else f"{len(ids(x))} parts, A ∖ B {len(want)}"
        ok_ab = not isinstance(b, (Refused, Unsupported))
        st, why = _status(ask(q(inter)), a, is_inter if ok_ab else (lambda *_: None))
        out.append(Finding("L6", "in (…)", st, f"{q(inter)}: {why}" if why else ""))
        st, why = _status(ask(q(diff)), a, is_diff if ok_ab else (lambda *_: None))
        out.append(Finding("L6", "drop (…)", st, f"{q(diff)}: {why}" if why else ""))
        back = f"({diff}; {inter})"
        _find(out, "L6", "partition", q(back), q(A), ask(q(back)), a, same)
    if "L7" in laws:
        for n in r.sample(fixed, min(4, len(fixed))):
            left, right = f"({A}; {B}) | {n.text}", f"({A} | {n.text}; {B} | {n.text})"
            _find(out, "L7", n.family, q(left), q(right), ask(q(left)), ask(q(right)), same)
    if "L9" in laws:
        pair = r.sample(fixed, 2)
        a_, b_ = pair[0].text, pair[1].text
        into, apart = f"{A} | ({a_}; {b_})", f"({A} | {a_}; {A} | {b_})"
        _find(out, "L9", "distributes", q(into), q(apart), ask(q(into)), ask(q(apart)), same)
        _find(out, "L9", "narrows", q(into), q(A), ask(q(into)), ask(q(A)), subset)
        m = r.choice(fixed).text
        x1, x2 = f"{A} | ({a_}; {b_}) | {m}", f"{A} | {m} | ({a_}; {b_})"
        _find(out, "L9", "commutes", q(x1), q(x2), ask(q(x1)), ask(q(x2)), same)
    if "L10" in laws:
        members = ["control", "table", "items | table", "events | first 20 | log"]
        chosen = r.sample(members, 2)
        fork = f"{A} | as ({'; '.join(chosen)})"
        got = ask(fork)
        for i, m in enumerate(chosen):
            *conv, shape = m.split(" | ")
            alone = " | ".join([A, *conv, f"as {shape}"])
            one = got if isinstance(got, (Refused, Unsupported)) else \
                (got.get("members") or [None] * len(chosen))[i] or Refused("no member")
            _find(out, "L10", "fork member", fork, alone, one, ask(alone), same)
    return out


# ---- the conversions read only the slice's cover (5.2, 5.4 item 4): checked on Story 1, where costs has rows
COVER_BASES = ("all | goal tasks-running-held", "all | goal tasks-provisioning-held", "all | system tasks",
               "all | drop internal", "all | blocks ai", "modelling")


def cover_findings(w: World) -> list[Finding]:
    out: list[Finding] = []
    for base in COVER_BASES:
        try:
            parts = ids(run(f"{base} | as table", w))
        except (Refused, Unsupported) as e:
            out.append(Finding("C1", "costs", "unsupported" if isinstance(e, Unsupported) else "violated", str(e)))
            continue
        blocks = {p[6:] for p in parts if p.startswith("block.")}
        for conv, col in (("costs", 0), ("runs", 1)):
            try:
                got = run(f"{base} | {conv} | as table", w)
            except (Refused, Unsupported) as e:
                why = getattr(e, "reason", str(e))
                out.append(Finding("C1", CONVERSION_ON_EMPTY if " follows " in why else conv,
                                   "unsupported" if isinstance(e, Unsupported) else "violated", f"{base} | {conv}: {why}"))
                continue
            names = {r[col] for r in got.get("rows") or [] if isinstance(r, list) and (conv != "costs"
                                                                                      or r[1] == "block")}
            extra = names - blocks
            out.append(Finding("C1", conv, "violated" if extra else "ok",
                               f"{base} | {conv}: blocks outside the slice {sorted(extra)}" if extra else ""))
    return out
