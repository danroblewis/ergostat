"""Reading leases into the spec (SPEC §9.5): ``leases:`` (each tier's terms), a materialization's ``lease:``, and a block's
``takes:``, ``pool:`` and ``lease:``, every mistake said with where it was written. Called by the spec compiler with
itself, for its ``named``, ``keys``, ``err`` and ``duration``."""

from __future__ import annotations

import re

from ..compute.compile import size
from ..spec.ir import DEAD, LEASED, TIERS, Frozen, Lanes, LeaseTerms, Ref, Spec, Takes, own_kind
from . import areas, faults, poolnow
from .frozen import MOST
from .lanes import AHEAD_MOST
from .lanes import MOST as LANES_MOST

TERMS_KEYS = {"ttl", "attempts"}
POOL_KEYS = {"now", "most", "exact"}
TAKES_KEYS = {"materialization", "at", "to", "where", "unblocked", "order", "missing", "faults", "frozen", "lanes", "areas",
              "cycle"}
FROZEN_KEYS = {"first", "urgent"}
LANES_KEYS = {"apart", "most", "within", "each", "ahead", "passed"}
CPU_MOST, MEMORY_MOST = 1024, 1 << 50


def terms(c, m, key: str, what: str) -> LeaseTerms:
    """``lease: {ttl: 40m, attempts: 3}`` (either may be left out)."""
    raw = m.get(key)
    if raw is None:
        return LeaseTerms()
    if not isinstance(raw, dict):
        c.err(f"{what}.{key}: a map: ttl: (how long a run may be silent, 40m) and attempts: (before a dead letter, 3)",
              m.at(key), "not-a-map")
        return LeaseTerms()
    return terms_of(c, raw, f"{what}.{key}")


def terms_of(c, raw, what: str) -> LeaseTerms:
    c.keys(raw, TERMS_KEYS, what)
    ttl = c.duration(raw, "ttl", what)
    if ttl is not None and ttl <= 0:
        c.err(f"{what}.ttl: longer than nothing", raw.at("ttl"), "bad-duration")
        ttl = None
    n = raw.get("attempts")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 1):
        c.err(f"{what}.attempts: a whole number, 1 or more", raw.at("attempts"), "bad-number")
        n = None
    return LeaseTerms(ttl, n)


def section(c, spec: Spec) -> None:
    """``leases:``: each tier's terms (``ai: {ttl: 40m}``), over the defaults."""
    for name, m, _ in c.named("leases"):
        if name not in TIERS:
            c.err(f"leases.{name}: a tier of the ladder ({', '.join(TIERS)})" + c.suggest(name, TIERS), m.where, "bad-tier")
            continue
        spec.leases[name] = terms_of(c, m, f"leases.{name}")


def takes(c, m, what: str) -> Takes | None:
    """``takes: {materialization: ticket, at: ready}``, with ``to:`` (the states that count as done) and ``where:``."""
    raw = m.get("takes")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        c.err(f"{what}.takes: a map: materialization: (a materialization) and at: (the state it takes them from)", m.at("takes"),
              "not-a-map")
        return None
    c.keys(raw, TAKES_KEYS, f"{what}.takes")
    kind, at = raw.get("materialization"), raw.get("at")
    if not isinstance(kind, str) or at is None:
        c.err(f"{what}.takes: materialization: and at: (takes: {{materialization: ticket, at: ready}})", m.at("takes"), "missing-key")
        return None
    states = [at] if isinstance(at, str) else at
    to = raw.get("to") or []
    to = [to] if isinstance(to, str) else to
    if not isinstance(states, list) or not all(isinstance(x, str) for x in states) or not states:
        c.err(f"{what}.takes.at: a state, or a list of them", raw.at("at"), "bad-states")
        return None
    if not isinstance(to, list) or not all(isinstance(x, str) for x in to):
        c.err(f"{what}.takes.to: a state, or a list of them (the states that count as done)", raw.at("to"), "bad-states")
        to = []
    where = raw.get("where") or {}
    if not isinstance(where, dict):
        c.err(f"{what}.takes.where: a map of field: value (or a list of values)", raw.at("where"), "not-a-map")
        where = {}
    unblocked = raw.get("unblocked", False)
    if not isinstance(unblocked, bool):
        c.err(f"{what}.takes.unblocked: true or false (true: only items whose precedence relations name only finished "
              f"items, the critical first)", raw.at("unblocked"), "bad-takes")
        unblocked = False
    order = raw.get("order") or []
    order = [order] if isinstance(order, str) else order
    if not isinstance(order, list) or not all(isinstance(f, str) and re.fullmatch(r"-?[^\s-]\S*", f) for f in order):
        c.err(f"{what}.takes.order: a field's name, or a list of them (lowest first; -FIELD: highest first; the items "
              f"without it after those with it)", raw.at("order"), "bad-takes")
        order = []
    missing = raw.get("missing", "last")
    if missing not in ("first", "last") or (missing == "first" and not order):
        c.err(f"{what}.takes.missing: first or last (where the items with no value for the order: fields go; "
              f"last by default), with an order:", raw.at("missing"), "bad-takes")
        missing = "last"
    cycle = raw.get("cycle", False)
    if not isinstance(cycle, bool):
        c.err(f"{what}.takes.cycle: true or false (true: a run may leave its item where it took it, and that is done: "
              f"the item goes to the back of the queue)", raw.at("cycle"), "bad-takes")
        cycle = False
    where = dict(where)
    if where:
        c.where_values(where, raw["where"], f"{what}.takes", what.replace(" ", ".", 1))
    return Takes(kind, list(states), list(to), where, unblocked, order, *faults.compile_faults(c, raw, what),
                 frozen=frozen(c, raw, what), lanes=lanes(c, raw, what), areas=areas.compile_areas(c, raw, what),
                 missing=missing, cycle=cycle)


def lanes(c, raw, what: str) -> Lanes | None:
    """``lanes: {apart: FIELD, most: N, within: {cpu, memory}, each: {cpu, memory}, ahead: K, passed: [S]}`` (SPEC
    §9.5): N from 1 to ``lanes.MOST``, K from 0 to ``lanes.AHEAD_MOST``, a lane's cost within the bound."""
    f, w = raw.get("lanes"), f"{what}.takes.lanes"
    if f is None:
        return None
    bad = lambda say, at=None: c.err(f"{w}{say}", at or raw.at("lanes"), "bad-lanes")    # noqa: E731
    if not isinstance(f, dict):
        return bad(": a map: apart: (a field), most: (lanes at once) and within: {cpu: N, memory: SIZE}")
    c.keys(f, LANES_KEYS, w)
    ap, n, k, ps = f.get("apart"), f.get("most"), f.get("ahead", 0), f.get("passed")
    ps = [] if ps is None else [ps] if isinstance(ps, str) else ps         # (checked for None, never falsiness)
    if not isinstance(ap, str) or not re.fullmatch(r"[^\s-]\S*", ap):
        return bad(".apart: a field's name (the list of what an item touches: items sharing an entry never run apart)")
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= LANES_MOST:
        return bad(f".most: a whole number from 1 to {LANES_MOST} (the lanes at once)", f.at("most"))
    if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k <= AHEAD_MOST:
        return bad(f".ahead: a whole number from 0 to {AHEAD_MOST} (how deep a lane may run on top of others)", f.at("ahead"))
    if not isinstance(ps, list) or not all(isinstance(x, str) and x for x in ps) or (
            "passed" in f and not ps):
        return bad(".passed: a state, or a list of them (where a lane that passed is left)", f.at("passed"))
    if k and not ps:
        return bad(".passed: needed with ahead: above 0 (the states where a lane that passed is left; without them no "
                   "base could be told failed)", f.at("ahead"))
    got = {}
    for key, need in (("within", True), ("each", False)):
        m = f.get(key, {} if not need else None)
        if not isinstance(m, dict) or (need and not {"cpu", "memory"} <= set(m)):
            return bad(f".{key}: a map: cpu: (cores, above 0) and memory: (a size, 4g)", f.at(key))
        c.keys(m, {"cpu", "memory"}, f"{w}.{key}")
        cpu, mem = m.get("cpu"), size(m["memory"]) if "memory" in m else 0       # (each unset: 0, measured only)
        if "cpu" not in m:
            cpu = 0.0
        elif isinstance(cpu, bool) or not isinstance(cpu, (int, float)) or not 0 < cpu <= CPU_MOST:
            return bad(f".{key}.cpu: cores, above 0 and at most {CPU_MOST}", m.at("cpu"))
        if mem is None or mem > MEMORY_MOST:
            return bad(f".{key}.memory: a size above 0 and at most 1p (4g, 512m, or bytes)", m.at("memory"))
        got[key] = (float(cpu), mem)
    if got["each"][0] > got["within"][0] or got["each"][1] > got["within"][1]:
        return bad(".each: a lane's cost is more than within: holds", f.at("each"))
    return Lanes(ap, n, *got["within"], *got["each"], k, tuple(ps))


def frozen(c, raw, what: str) -> Frozen | None:
    """``frozen: {first: N, urgent: FIELD}`` (SPEC §9.5): N from 1 to ``frozen.MOST``; FIELD optional."""
    f = raw.get("frozen")
    if f is None:
        return None
    if not isinstance(f, dict):
        c.err(f"{what}.takes.frozen: a map: first: (how many of its next items keep their order) and urgent: (a field)",
              raw.at("frozen"), "bad-frozen")
        return None
    c.keys(f, FROZEN_KEYS, f"{what}.takes.frozen")
    n, u = f.get("first"), f.get("urgent", "")
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MOST:
        c.err(f"{what}.takes.frozen.first: a whole number from 1 to {MOST} (the next items that keep their order)",
              f.at("first") or raw.at("frozen"), "bad-frozen")
        return None
    if not isinstance(u, str) or (u and not re.fullmatch(r"[^\s-]\S*", u)):
        c.err(f"{what}.takes.frozen.urgent: a field's name (an item whose field says {{by: ..., why: ...}} goes ahead)",
              f.at("urgent") or raw.at("frozen"), "bad-frozen")
        u = ""
    return Frozen(n, u)


def pool(c, m, what: str) -> tuple[int, Ref | None, bool]:
    """``pool: N``, or ``pool: {now: stock.S, most: N, exact: B}`` (read from S at each dispatch, never above N; S may
    be an auxiliary, or a built-in block's output: a controller sets how many runs go at once, F10): the
    most, the stock (None for a number), and whether S is counted again before each lease (``exact``). Whether S exists
    and is measured is ``check``'s, after the stocks."""
    n = m.get("pool", 1)
    now = None
    if isinstance(n, dict):
        raw = n
        c.keys(raw, POOL_KEYS, f"{what}.pool")
        exact = raw.get("exact", False)
        if not isinstance(exact, bool):
            c.err(f"{what}.pool.exact: true or false (count the stock's items again before each lease)",
                  raw.at("exact") or m.at("pool"), "bad-pool-exact")
            exact = False
        if "now" not in raw:
            c.err(f"{what}.pool.now: the stock the pool is read from (now: stock.NAME)", m.at("pool"), "missing-key")
        else:
            now = c.ref(raw["now"], raw.at("now"), f"{what}.pool.now", ("stock", "auxiliary", "block"))
        n = raw.get("most")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            c.err(f"{what}.pool.most: a whole number, 1 or more (the most runs of it at once, whatever the stock says)",
                  raw.at("most") or m.at("pool"), "bad-number")
            return 1, now, exact
        return n, now, exact
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        c.err(f"{what}.pool: a whole number, 1 or more (the most runs of it at once), or {{now: stock.NAME, most: N}}",
              m.at("pool"), "bad-number")
        return 1, None, False
    return n, None, False


def pool_now(c, spec: Spec, b) -> None:
    """A pool read from a stock: the stock exists and something reads its level (else it would never be read)."""
    r, what = b.pool_now, f"block {b.name}.pool.now"
    st = spec.stocks.get(r.name)
    if r.kind == "block":                                # a controller's output: how many runs at once (graded action)
        x = spec.blocks.get(r.name)
        if x is None:
            c.err(f"{what}: {r.name!r} is not a block" + c.suggest(r.name, spec.blocks), b.where, "unknown-ref")
            b.pool_now = None
        elif not x.builtin or x.type == "judge":
            c.err(f"{what}: block {r.name} is a {x.type}: a pool is read from a built-in's output (an expr, a lookup, a "
                  f"proportional, a limit ...)", b.where, "bad-ref")
            b.pool_now = None
        if b.pool_exact:
            c.err(f"{what}: exact: true counts a stock's items again; a block's output is read as it is", b.where,
                  "pool-exact-uncounted")
            b.pool_exact = False
        return
    if r.kind == "auxiliary":
        v = spec.auxiliaries.get(r.name)
        if v is None:
            c.err(f"{what}: {r.name!r} is not an auxiliary" + c.suggest(r.name, spec.auxiliaries), b.where, "unknown-ref")
            b.pool_now = None
        if b.pool_exact:
            c.err(f"{what}: exact: true counts a stock's items again; an auxiliary is read as it is", b.where,
                  "pool-exact-uncounted")
            b.pool_exact = False
        return
    if r.port:
        c.err(f"{what}: the stock's level (stock.{r.name}), not one of its sensors", b.where, "bad-ref")
        b.pool_now = None
    elif st is None:
        c.err(f"{what}: {r.name!r} is not a stock" + c.suggest(r.name, spec.stocks), b.where, "unknown-ref")
        b.pool_now = None
    elif not st.sensors:
        c.err(f"{what}: nothing reads its level: stock {r.name} has no sensor (give it one, or write pool: N)", b.where,
              "pool-unmeasured")
        b.pool_now = None
    elif b.pool_exact and poolnow.counter(spec, b) is None:
        c.err(f"{what}: exact: true counts the stock's items again before each lease, and stock {r.name} has no sensor "
              f"that counts items (materialization:, state:): give it one, or leave exact out (its last reading)", b.where,
              "pool-exact-uncounted")
        b.pool_exact = False


def person_gates(spec: Spec, b) -> list[str]:
    """The person blocks wired to command ``b`` (either end of the wire): a person's --done never sets a command."""
    return [g.name for g in spec.blocks.values() if g.type == "person" and g.name != b.name and (
        any(r.kind == "block" and r.name == g.name for r in b.inputs.values())
        or any(r.kind == "block" and r.name == b.name for rs in g.outputs.values() for r in rs))]


def check(c, spec: Spec) -> None:
    """After the blocks: what each takes is a materialization of the model's own, in its states; a materialization taken gains the states a
    lease moves it through (``leased``, ``dead``) when it does not list them; a block that takes is started by its
    items, so neither every: nor cron: (nor a pool without takes:), nor mode: advise (it asks per command, not per item)."""
    for b in spec.blocks.values():
        what = f"block {b.name}"
        mapped = b.pool_now is not None
        if mapped:
            pool_now(c, spec, b)
        if b.takes is None:
            if b.pool != 1 or mapped:
                c.err(f"{what}.pool: only a block that takes items runs more than once at a time (takes: {{materialization: K, at: S}})",
                      b.where, "pool-without-takes")
            continue
        if b.type not in ("program", "ai", "emit"):
            c.err(f"{what}.takes: only a program, an ai or an emit block takes items (a run of it per item)", b.where,
                  "bad-takes")
            b.takes = None
            continue
        if b.mode == "advise":                           # (before the materialization's checks, which drop b.takes on a mistake)
            c.err(f"{what}.mode: advise asks a person before a command or an event, never before each item it takes; to "
                  f"have a person let its items through, gate it with in: block.X from an expr block reading a "
                  f"sensor: {{manual: true}} (ergostat sensor STOCK --read 1 opens it for all its items at once, "
                  f"--read 0 shuts it; not per item); otherwise leave mode out", b.where, "advise-with-takes")
        for g in person_gates(spec, b):
            c.err(f"{what}: a person block ({g}) never commands, so the items it gates would wait forever; gate it "
                  f"with in: block.X from an expr block reading a sensor: {{manual: true}}", b.where, "person-gate")
        if b.every or b.cron:
            c.err(f"{what}: a block that takes items is started by them (each item that reaches "
                  f"{', '.join(b.takes.at)}), not by every: or cron:", b.where, "takes-with-schedule")
        k = spec.items.get(b.takes.kind)
        if k is None or not own_kind(b.takes.kind):
            own = ", ".join(x for x in spec.items if not x.startswith("ergostat."))
            c.err(f"{what}.takes.materialization: {b.takes.kind!r} is not a materialization of the model's own ({own or 'none'})"
                  + c.suggest(b.takes.kind, spec.items), b.where, "unknown-ref")
            b.takes = None
            continue
        if b.takes.lanes and (no := [s for s in b.takes.lanes.passed if s not in k.states]):
            c.err(f"{what}.takes.lanes.passed: {', '.join(map(repr, no))}: not states of {k.name}", b.where, "bad-lanes")
            b.takes.lanes = None
        bad = [s for s in [*b.takes.at, *b.takes.to] if s not in k.states and s not in (LEASED, DEAD)]
        if bad:
            c.err(f"{what}.takes: {', '.join(map(repr, bad))} {'is not a state' if len(bad) == 1 else 'are not states'} of "
                  f"{k.name} ({', '.join(k.states) or 'it has none'})", b.where, "unknown-state")
            b.takes = None
            continue
        if any(s in (LEASED, DEAD) for s in b.takes.at):
            c.err(f"{what}.takes.at: {LEASED} and {DEAD} are a lease's own states; take items from a state of the work",
                  b.where, "bad-takes")
            b.takes = None
            continue
        if b.takes.unblocked and not any(r.precedence for r in k.relations.values()):
            c.err(f"{what}.takes.unblocked: {k.name} has no precedence relation to be blocked by (relations: "
                  f"{{blocked_by: {k.name}}})", b.where, "bad-takes")
        faults.check(c, spec, b)
        areas.check(c, spec, b)
        if LEASED not in k.states:                       # held by a run: after the first state it is taken from
            k.states.insert(k.states.index(b.takes.at[0]) + 1, LEASED)
        if DEAD not in k.states:
            k.states.append(DEAD)
