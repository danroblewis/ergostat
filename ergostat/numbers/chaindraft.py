"""A materialization's chain drafted from its record (SPEC §12e, *The chain from a materialization*): the rule tier's answer to
``materialization-not-chained``, a program (invariant 5: the lowest rung that does the job), and the goals it suggests once
the chain is written.

**The chain.** For a materialization with states whose items move: a **stock** per state where items wait or accumulate
(every state the record shows items reach that is not where they leave the system), counting them
(``{materialization: K, state: S}``); a **flow** per move the items actually made (the item index's moves): from stock to
stock, an **inflow** from outside for the arrivals (items whose first state it is), and an **outflow** to outside for
each move into a state where they leave (``final:``, or finished: declared, or inferred because no item has left it):
those are outflows, not stocks (the owner may add a count of them). Each flow is measured by the move it carries, read
from the record: ``entering: S`` when every item entering S comes from that state, ``leaving: P`` when every item
leaving P goes there, else ``entering: S, from: P`` (``from: outside`` for the arrivals); a move a lease's hold
interrupts (``leased``) is measured only when entering or leaving tells it apart, and said otherwise.

**Names**, in the model's words (MODELLING-WELL §4: one family): the stock ``<items>-<state>`` (``instances-running``),
the flow ``<items>-<from>-to-<to>`` (``instances-running-to-stopping``), the arrivals ``<items>-arrived`` (into one
state; ``<items>-arrived-<state>`` for each of several), all in one system named for the items (``instances``), or
the materialization's own system. Units: the materialization's items (``instances``); flows per hour.

**Equations**, where they are mechanical: each flow out of a stock a first-order outflow, ``stock.X / X-time``, with
``X-time`` the mean time items stayed in the state (a first-order delay's mean residence time), and, for a state left
several ways, the shares of its moves (``share * stock.X / X-time``, the last branch ``(1 - the others)``, so they sum
to one). Each value estimated from the record (``estimate: true``, so the fit may refine it; ``inferred:`` by the
change, invariant 11). With fewer than ``MIN_STAYS`` stays the flow is left measured only, and said so. Arrivals keep
no equation: they are the world's, measured.

**Goals**, once the chain is written (``goals``): a few worth holding, each its own change of kind ``control`` with its
setpoint suggested from the record and its evidence: the arrival state's stock (the backlog) at most its observed
p90, the oldest item's time in a state items pass through at most the p90 of its stays (an auxiliary,
``measure: oldest``), and a state that is a loss (``lost:``, or named failed, error, ...) at 0. Never written without
the owner (a goal is control: no policy writes it); no controller or valve is invented (invariant 12)."""

from __future__ import annotations

import re
import statistics
import time
from collections import Counter
from pathlib import Path

from ..spec import craft
from ..spec.ir import Spec
from . import yamledit as ye

MIN_STAYS = 5             # stays in a state before its time (and its shares) are estimated from them
MIN_MOVES = 1             # a move seen fewer times is not drafted as a flow
WINDOW = 7 * 86400.0      # the record the levels are read over (s), at most
MOST_MOVES = 200_000      # the moves read for the levels, at most (the newest)
LEASE_STATES = ("leased", "dead")
LOSS = re.compile(r"(fail|error|dead|lost|reject|abort|crash|broken)")
CODE = "materialization-not-chained"
NOTHING_ACTS = {"missing-feedback", "goal-without-loop"}   # a goal nothing acts on yet: measured, never a fault here
GOALS = "chain-without-goal"


class NoChain(Exception):
    """Nothing to draft for the materialization: why."""


def items_word(kind: str) -> str:
    return craft.plural(kind.split(".")[-1])


def _p(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))]


def _weighted(pairs: list[tuple[float, float]], q: float) -> float | None:
    """The ``q`` quantile of a level held for each span: ``(seconds, level)``."""
    pairs = sorted((v, d) for d, v in pairs if d > 0)
    total = sum(d for _, d in pairs)
    if not total:
        return None
    run = 0.0
    for v, d in pairs:
        run += d
        if run >= q * total:
            return v
    return pairs[-1][0]


def _index(p, spec: Spec):
    from ..spec.itemindex import index_for
    return index_for(p.events, spec, False)


def record_of(p, spec: Spec, kind: str, now: float | None = None) -> dict:
    """What the record says of a materialization's items, from the item index: the moves (raw, as the sensors count them),
    how long items stayed in each state, each state's level over the record, and the items now in each."""
    from ..spec.finished import finish_of
    now = now or time.time()
    ix = _index(p, spec)
    if ix is None:
        raise NoChain("there is no record of its items yet")
    kd = spec.items[kind]
    with ix.lock:
        k = ix.known(kind)
        if k == -1:
            raise NoChain(f"the record has no item of {kind} yet")
        raw: Counter = Counter()
        for f, d, n in ix.db.execute("select frm, dst, count(*) from moves where kind = ? group by frm, dst", (k,)):
            a, b = ix.name(f), ix.name(d)
            if a != b:
                raw[(a, b)] += n
        moves = ix.transitions(kind)                  # a lease's hold taken out: the moves the chain carries
        stays, _, _ = ix.stays(kind)
        left = ix.left(kind)
        now_in = {s: ix.count(kind, [s]) for s in kd.states}
        since = now - WINDOW
        base = {s: ix.count(kind, [s], until=since) for s in kd.states}
        rows = ix.db.execute("select t, frm, dst from moves where kind = ? and t > ? order by t desc limit ?",
                             (k, since, MOST_MOVES)).fetchall()[::-1]
        oldest = ix.db.execute("select min(t) from moves where kind = ?", (k,)).fetchone()[0]
    levels: dict[str, list[tuple[float, float]]] = {s: [] for s in kd.states}
    first = rows[0][0] if rows else now
    if len(rows) == MOST_MOVES:                       # capped: the levels are read from the oldest move kept
        since = first
        base = None
    level = dict(base) if base is not None else {s: 0 for s in kd.states}
    at = since if base is not None and any(base.values()) else first
    for t, f, d in rows:
        for s in kd.states:
            levels[s].append((max(0.0, t - at), level.get(s, 0)))
        at = t
        fn, dn = ix.name(f), ix.name(d)
        if fn is not None:
            level[fn] = level.get(fn, 0) - 1
        level[dn] = level.get(dn, 0) + 1
    for s in kd.states:
        levels[s].append((max(0.0, now - at), level.get(s, 0)))
    fin = finish_of(spec, kind, left)
    return {"raw": raw, "moves": moves, "stays": stays, "left": left, "now": now_in, "levels": levels,
            "finished": fin["finished"], "finished_from": fin["from"],
            "span": now - max(since if base is not None else first, oldest or now), "until": now}


LEVEL_POINTS = 240        # a suggested level's record, at most this many points (the card draws it)


def level_points(pairs: list[tuple[float, float]], until: float, most: int = LEVEL_POINTS) -> list[list[float]]:
    """A level held for each span (``record_of``'s ``(seconds, level)``, oldest first, the last ending at ``until``) as
    ``[time, level]`` points, each the level from that time on: at most ``most``, each bucket's highest kept (so the
    max a setpoint is suggested from is never lost)."""
    total = sum(d for d, _ in pairs)
    t = until - total
    pts: list[list[float]] = []
    for d, v in pairs:
        pts.append([round(t, 3), v])
        t += d
    if pts:
        pts.append([round(until, 3), pts[-1][1]])
    if len(pts) <= most:
        return pts
    span = (until - pts[0][0]) or 1.0
    out: dict[int, list[float]] = {}
    for x in pts:
        b = min(most - 1, int((x[0] - pts[0][0]) / span * most))
        if b not in out or x[1] > out[b][1]:
            out[b] = [x[0], x[1]]
    kept = [out[b] for b in sorted(out)]
    if kept[0][0] > pts[0][0]:                    # (where the span begins)
        kept.insert(0, pts[0])
    if kept[-1][0] < until:
        kept.append([round(until, 3), pts[-1][1]])
    return kept


def _hours(seconds: list[float]) -> dict:
    hs = [x / 3600.0 for x in seconds]
    return {"n": len(hs), "mean_h": round(statistics.fmean(hs), 6) if hs else None,
            "median_h": round(statistics.median(hs), 6) if hs else None, "p90_h": round(_p(hs, 0.9), 6) if hs else None}


def _taken(spec: Spec) -> set[str]:
    return set(spec.stocks) | set(spec.flows) | set(spec.auxiliaries) | set(spec.parameters) | set(spec.goals) | \
        set(spec.blocks) | set(spec.items)


def _free(name: str, taken: set[str]) -> str:
    out, i = name, 2
    while out in taken:
        out, i = f"{name}-{i}", i + 1
    taken.add(out)
    return out


def _file(spec: Spec, kd) -> Path:
    files = [Path(f).resolve() for f in spec.files]
    w = getattr(kd, "where", None)
    f = Path(w.file).resolve() if w is not None and getattr(w, "file", None) else None
    return f if f in files else files[0]


def _quoted(line: str) -> str:
    """A ``description:`` line with its text written so YAML reads it back as that text."""
    m = re.match(r"^(\s*description: )(.*)$", line)
    return m.group(1) + ye.scalar(m.group(2)) if m else line


def _section_edits(path: Path, sections: dict[str, list[list[str]]], quote: bool = True) -> list[ye.Edit]:
    """Entries added to each section of the file; the sections it lacks written together at its end. ``quote``: each
    ``description:`` written so YAML reads it back as its text (not for lines already written so)."""
    ls = ye.lines_of(path)
    if quote:
        sections = {s: [[_quoted(x) for x in e] for e in es] for s, es in sections.items()}
    have = {s for s in sections if any(re.match(rf"^{re.escape(s)}\s*:\s*(#.*)?$", x) for x in ls)}
    at = len(ls) if ls and ls[-1] == "" else len(ls) + 1
    out, last = [], []
    for s, es in sections.items():
        if s in have and es:
            e = ye.add_entries(path, s, es)
            if e.hunks[0].line >= at:                 # the file's last section: its entries go before the new ones
                last += e.hunks[0].new
            else:
                out.append(e)
    new = [x for s, es in sections.items() if s not in have and es for x in ["", f"{s}:", *[y for e in es for y in e]]]
    if new or last:
        new = new if last or any(x.strip() for x in ls) else new[1:]
        out.append(ye.Edit(str(path), [ye.Hunk(at, [], last + new)]))
    return out


def ends_of(spec: Spec, kind: str, rec: dict) -> list[str]:
    """Where the items leave the system: the materialization's ``final:`` states and its finished ones."""
    kd = spec.items[kind]
    return [s for s in kd.states if s in set(kd.final) | set(rec["finished"]) | set(kd.lost)]


def sensor_of(kind: str, a: str | None, b: str, moves: Counter, leased: bool) -> tuple[str | None, str]:
    """The item sensor that counts exactly the move ``a`` → ``b`` (a None: the arrivals), and how it tells it apart;
    None when nothing does (a lease's hold between them, and neither end tells it)."""
    into = {x for (x, y) in moves if y == b}
    out = {y for (x, y) in moves if x == a} if a is not None else set()
    if into == {a}:
        return f"{{materialization: {kind}, entering: {b}}}", f"every item entering {b} comes {'from ' + a if a else 'from outside'}"
    if a is not None and out == {b}:
        return f"{{materialization: {kind}, leaving: {a}}}", f"every item leaving {a} goes to {b}"
    if leased:
        return None, (f"items enter {b} from {', '.join(sorted(x or 'outside' for x in into))} and leave "
                      f"{a or 'outside'} for several states, through a lease's hold: no sensor counts this move alone")
    return f"{{materialization: {kind}, entering: {b}, from: {a or 'outside'}}}", \
        f"items enter {b} from {', '.join(sorted(x or 'outside' for x in into))}: counted from {a or 'outside'} only"


def draft(p, spec: Spec, kind: str, rec: dict | None = None) -> dict:
    """The chain of ``kind`` as a proposal (``improve.submit``'s form, with ``chain``: what it rests on), or
    ``NoChain`` with why. Its names are free in the model; it is written beside the materialization."""
    kd = spec.items.get(kind)
    if kd is None:
        raise NoChain(f"no materialization {kind}")
    states = [s for s in kd.states if s not in LEASE_STATES]
    if len(states) < 2:
        raise NoChain(f"materialization {kind} has {'one state' if states else 'no states'}: its items do not move "
                      f"from state to state, so there is no chain to draw")
    rec = rec or record_of(p, spec, kind)
    leased = any(set(m) & set(LEASE_STATES) for m in rec["raw"])
    moves = Counter({m: n for m, n in (rec["moves"] if leased else rec["raw"]).items()
                     if n >= MIN_MOVES and not set(m) & set(LEASE_STATES)})
    if not moves:
        raise NoChain(f"the record shows no move of {kind}'s items yet")
    ends = ends_of(spec, kind, rec)
    reached = {b for _, b in moves} | {a for a, _ in moves if a}
    waiting = [s for s in states if s in reached and s not in ends]
    if not waiting:
        raise NoChain(f"every state {kind}'s items reach is where they leave ({', '.join(ends)}): nothing waits")
    counted = {x for st in spec.stocks.values() for q in st.sensors.values()
               if q.items and q.items.get("kind") == kind for x in (q.items.get("state") or [])}
    if set(waiting) <= counted:                         # (drafted again under free names, it was a copy: -2, -3, ...)
        raise NoChain(f"every state {kind}'s items wait in ({', '.join(waiting)}) has its stock already")
    word = items_word(kind)
    one = word[:-1] if word.endswith("s") else word
    taken = _taken(spec)
    system = kd.system or _free(word, set(spec.items) | set(getattr(spec, "dashboards", None) or {}))
    # a state a stock of the owner's counts already (the one a goal holds, which asked for this chain): that stock, never
    # a copy of it under a free name (docs/proposals/associations.md section 5: a goal first, then the chain it needs)
    have: dict[str, str] = {}
    for name, st in spec.stocks.items():
        for q in st.sensors.values():
            if q.items and q.items.get("kind") == kind and len(q.items.get("state") or []) == 1:
                have.setdefault(q.items["state"][0], name)
    stock = {s: have.get(s) or _free(f"{word}-{s}", taken) for s in waiting}
    said: list[str] = []
    skipped: list[str] = []
    stocks, flows, params = [], [], []
    for s in waiting:
        if s in have:
            continue
        stocks.append([f"  {stock[s]}:", f"    unit: {word}", f"    system: {system}",
                       f"    description: {word} in {s}, counted from the record",
                       f"    sensor: {{materialization: {kind}, state: {s}}}"])
    flow_of: dict[tuple, str] = {}
    sensors: dict[str, str] = {}
    unmeasured: list[str] = []
    arrivals = sorted({b for a, b in moves if a is None and b in stock}, key=states.index)
    for (a, b), n in sorted(moves.items(), key=lambda x: (states.index(x[0][0]) if x[0][0] in states else -1,
                                                          states.index(x[0][1]) if x[0][1] in states else 99)):
        if a is not None and a in ends:
            skipped.append(f"{n} move{'s' if n != 1 else ''} out of {a}, where items leave: not drawn")
            continue
        if a is None and b in ends:
            skipped.append(f"{n} item{'s' if n != 1 else ''} arrived already in {b}, where items leave: not drawn")
            continue
        if a is not None and a not in stock:
            continue
        if a is None:
            name = _free(f"{word}-arrived" if len(arrivals) == 1 else f"{word}-arrived-{b}", taken)
        else:
            name = _free(f"{word}-{a}-to-{b}", taken)
        flow_of[(a, b)] = name
        sense, how = sensor_of(kind, a, b, moves, leased)
        sensors[name] = how
        lines = [f"  {name}:"] + ([f"    from: {stock[a]}"] if a else []) + ([f"    to: {stock[b]}"] if b in stock else [])
        lines.append(f"    system: {system}")
        lines.append("    description: " + (f"{word} arriving in {b}, from outside the boundary" if a is None else
                                           f"{word} leaving the boundary from {a} into {b}, where they leave"
                                           if b in ends else f"{word} moving from {a} to {b}"))
        if a is not None:
            lines.append(f"    driven-by: +stock.{stock[a]}")
        if sense:
            lines.append(f"    sensor: {sense}")
        else:
            unmeasured.append(f"{name}: {how}")
        flows.append(lines)
    # ---- the equations: a first-order outflow from each stock, its time and shares from the record's stays
    times, eqs, notes = {}, {}, []
    for s in waiting:
        outs = [(b, n) for (a, b), n in moves.items() if a == s and (a, b) in flow_of]
        if not outs:
            continue
        st = rec["stays"].get(s) or []
        h = _hours(st)
        times[s] = h
        if h["n"] < MIN_STAYS:
            notes.append(f"{stock[s]}: {h['n']} stay{'s' if h['n'] != 1 else ''} in {s} in the record "
                         f"(needs {MIN_STAYS}): its outflows are measured only, with no equation yet")
            continue
        t = _free(f"{stock[s]}-time", taken)
        params.append([f"  {t}:", f"    value: {ye.duration(h['mean_h'])}", "    unit: h", "    estimate: true",
                       f"    system: {system}",
                       f"    description: the mean time {'an' if one[:1] in 'aeiou' else 'a'} {one} stays in {s} before "
                       f"it moves on, from {h['n']} stays in the record (median {ye.duration(h['median_h'])})"])
        total = sum(n for _, n in outs)
        outs.sort(key=lambda x: -x[1])
        shares = []
        for i, (b, n) in enumerate(outs):
            f = flow_of[(s, b)]
            if len(outs) == 1:
                eqs[f] = f"stock.{stock[s]} / {t}"
                continue
            if i < len(outs) - 1:
                sh = _free(f"{f}-share", taken)
                shares.append(sh)
                params.append([f"  {sh}:", f"    value: {ye.number(n / total)}", "    unit: share", "    range: [0, 1]",
                               "    estimate: true", f"    system: {system}",
                               f"    description: the share of {word} leaving {s} that go to {b}, from {n} of {total} "
                               f"moves in the record"])
                eqs[f] = f"{sh} * stock.{stock[s]} / {t}"
            else:
                eqs[f] = f"(1 - {' - '.join(shares)}) * stock.{stock[s]} / {t}"
    for lines in flows:
        name = lines[0].strip().rstrip(":")
        if name in eqs:
            at = next(i for i, x in enumerate(lines) if x.startswith("    driven-by:")) + 1
            lines.insert(at, f"    equation: {eqs[name]}")
    sections = {"stocks": stocks, "flows": flows, "parameters": params}
    if system not in (getattr(spec, "systems", None) or {}):
        sections = {"systems": [[f"  {system}:", f"    description: the {word} of materialization {kind}, as stocks and flows: "
                                 f"the states where they wait and the moves between them"]], **sections}
    path = _file(spec, kd)
    edits = _section_edits(path, sections)
    files = [ye.merge(edits).as_dict()]
    ev = {"materialization": kind, "system": system, "unit": word, "states": states, "ends": ends,
          "finished_from": rec["finished_from"], "stocks": stock, "flows": {f: list(m) for m, f in flow_of.items()},
          "moves": [[a, b, n] for (a, b), n in sorted(moves.items(), key=lambda x: -x[1])],
          "stays": times, "now": {s: rec["now"].get(s, 0) for s in waiting},
          "levels": {s: {"p90": _weighted(rec["levels"].get(s) or [], 0.9), "max": max((v for _, v in rec["levels"].get(s) or []),
                                                                                    default=0)} for s in waiting},
          "sensors": sensors, "equations": eqs, "unmeasured": unmeasured, "notes": notes, "skipped": skipped,
          "leased": leased}
    n_moves = sum(moves.values())
    said.append(f"materialization {kind}: {n_moves} moves of its items in the record, between {len(reached)} states, and no "
                f"stock counts them: a stock for each state where they wait ({', '.join(waiting)}), a flow for each move "
                f"they made ({len(flow_of)}), arrivals from outside, and outflows where they leave "
                f"({', '.join(ends) or 'none'})")
    parts = [f"stock.{x}" for s, x in stock.items() if s not in have] + [f"flow.{x}" for x in flow_of.values()]
    return {"kind": "structure", "title": f"The chain of {kind}: {len(stock) - len(have)} stocks, {len(flow_of)} flows, from its moves",
            "parts": parts, "edit": {"files": files}, "confidence": 0.9, "chain": ev,
            "reasons": [{"says": said[0]}]}


# ---- the goals, once the chain is written

def chained_by_modelling(spec: Spec) -> dict[str, list[str]]:
    """The materializations whose states a chain of stocks counts, made by a model change (``inferred:``), with no goal on
    any of its parts: ``{materialization: its stocks}``."""
    from ..spec import chains as ch
    out = {}
    held = {f"{g.of.kind}.{g.of.name}" for g in spec.goals.values()}
    for k, c in ch._kinds(spec).items():
        stocks = sorted(set(c.stock_of.values()))
        if not any(getattr(spec.stocks[s], "inferred", None) for s in stocks):
            continue
        mine = {f"stock.{s}" for s in stocks} | {f"flow.{f.name}" for s in stocks for f in spec.flows_of(s)}
        mine |= {f"auxiliary.{n}" for n, a in spec.auxiliaries.items()
                 if any((x.items or {}).get("kind") == k for x in a.sensors.values())}
        if not mine & held:
            out[k] = stocks
    return out


def goals(p, spec: Spec, kind: str, rec: dict | None = None) -> list[dict]:
    """The goals worth holding on ``kind``'s chain, each a proposal of its own (kind ``control``) with its setpoint
    suggested from the record and what it rests on (``goal``). Empty when the record says nothing yet."""
    from ..spec import chains as ch
    c = ch._kinds(spec).get(kind)
    if c is None:
        raise NoChain(f"no chain of stocks counts {kind}'s states")
    rec = rec or record_of(p, spec, kind)
    kd = spec.items[kind]
    word = items_word(kind)
    one = word[:-1] if word.endswith("s") else word
    taken = _taken(spec)
    path = _file(spec, kd)
    order = [s for s in c.order if s in c.stock_of]
    system = getattr(spec.stocks[c.stock_of[order[0]]], "system", None) if order else None
    out = []

    def goal(name: str, part: str, hold: str, says: str, suggested: dict, more: list[list[str]] | None = None,
             tolerance: str | None = None, aux: dict | None = None, title: str | None = None,
             level: dict | None = None) -> None:
        lines = [f"  {name}:", f"    {part.split('.')[0]}: {part.split('.', 1)[1]}",
                 f'    hold: "{hold}"   # suggested from the record: the owner\'s to set'] + \
            ([f"    tolerance: {tolerance}"] if tolerance is not None else []) + \
            ([f"    system: {system}"] if system else []) + [f"    description: {says}"]
        sections = {**(more and {"auxiliaries": more} or {}), "goals": [lines]}
        edits = _section_edits(path, sections)
        out.append({"kind": "control", "title": f"Goal {name}: {part} {title or hold} (suggested from the record)",
                    "parts": [part], "edit": {"files": [ye.merge(edits).as_dict()]}, "confidence": 0.6,
                    "goal": {"materialization": kind, "name": name, "part": part, "hold": hold, "suggested": suggested,
                             **({"auxiliary": aux} if aux else {}), **({"level": level} if level else {})},
                    "reasons": [{"says": f"a goal worth holding on {kind}'s chain: {says}; the setpoint is the owner's "
                                         f"to set, suggested from the record{_over(suggested)} "
                                         f"({_said({k: v for k, v in suggested.items() if k != 'over_h'})})"}]})

    # the backlog: where the items arrive
    arrive = [b for (a, b), n in rec["moves"].items() if a is None and b in c.stock_of]
    first = max(arrive, key=lambda b: rec["moves"][(None, b)]) if arrive else order[0] if order else None
    if first is not None:
        lv = rec["levels"].get(first) or []
        p90 = _weighted(lv, 0.9)
        most = max((v for _, v in lv), default=0)
        if p90 is not None and (p90 >= 1 or most >= 1):
            s = c.stock_of[first]
            usual = p90 >= 1                          # else it is empty most of the time: at most what it ever held
            goal(_free(f"{s}-held", taken), f"stock.{s}", f"<= {ye.number(p90 if usual else most)}",
                 f"{word} waiting in {first}, where they arrive, at most as many as the record held "
                 + ("90% of the time" if usual else "at its most (it is empty most of the time)"),
                 {"p90": p90, "max": most, "now": rec["now"].get(first, 0),
                  "over_h": round(rec["span"] / 3600.0, 3)}, tolerance="0",
                 level={"state": first, "points": level_points(lv, rec.get("until") or time.time())})
    # the time in a state items pass through (not where they stay longest: that is where they live)
    stays = {s: _hours(rec["stays"].get(s) or []) for s in order}
    timed = [s for s in order if stays[s]["n"] >= MIN_STAYS]
    home = max(timed, key=lambda s: stays[s]["mean_h"]) if timed else None
    passing = sorted((s for s in timed if s != home and stays[s]["p90_h"]), key=lambda s: -(stays[s]["n"]))[:2]
    for s in passing:
        h = stays[s]
        aux = _free(f"oldest-{one}-{s}", taken)
        g = _free(f"{word}-{s}-on-time", taken)
        more = [[f"  {aux}:", "    unit: hours", *( [f"    system: {system}"] if system else []),
                 f"    description: how long the oldest {one} in {s} has been there",
                 f"    driven-by: +stock.{c.stock_of[s]}",
                 f"    sensor: {{materialization: {kind}, state: {s}, measure: oldest}}"]]
        goal(g, f"auxiliary.{aux}", f"<= {ye.duration(h['p90_h'])}",            # a time: a duration, read in hours
             f"no {one} waits in {s} longer than 90% of the record's stays there ({ye.duration(h['p90_h'])})",
             {"p90_h": h["p90_h"], "median_h": h["median_h"], "stays": h["n"]}, more=more,
             aux={"name": aux, "state": s}, title=f"<= {ye.duration(h['p90_h'])}")
    # a loss: items in a state that is a failure, held at none
    for s in kd.states:
        if not (s in kd.lost or LOSS.search(s)):
            continue
        if s in c.stock_of:
            goal(_free(f"no-{word}-{s}", taken), f"stock.{c.stock_of[s]}", "<= 0", f"no {one} left in {s}",
                 {"now": rec["now"].get(s, 0), "p90": _weighted(rec["levels"].get(s) or [], 0.9)}, tolerance="0")
            continue
        into = [f for f in spec.flows.values() if f.target is None and f.source in set(c.stock_of.values())
                and any((x.items or {}).get("kind") == kind and (x.items or {}).get("entering") == s
                        for x in f.sensors.values())]
        n = sum(v for (a, b), v in rec["moves"].items() if b == s)
        for f in into[:1]:
            goal(_free(f"no-{word}-{s}", taken), f"flow.{f.name}", "<= 0", f"no {one} ends {s}",
                 {"moves": n, "per_h": round(n / max(rec["span"] / 3600.0, 1e-9), 6)}, tolerance="0")
    return out


def _over(x: dict) -> str:
    """Where a suggested level comes from: its items' moves over the record's span (longer than a stock's readings,
    which begin with the run: so its max is on no chart of them)."""
    return f" of its items, by their moves over the last {ye.duration(x['over_h'])}" if x.get("over_h") else ""


def _said(x: dict) -> str:
    def v(k, y):
        if isinstance(y, float):
            return ye.duration(y) if k.endswith("_h") else ye.number(y)
        return str(y)
    return ", ".join(f"{k.removesuffix('_h')} {v(k, y)}" for k, y in x.items() if y is not None)


# ---- judged

def _read(p, after: Spec, x: dict, ev: dict):
    """What the part a goal holds reads now: its own new sensor's reading, else the stock's newest."""
    if ev["read"]:
        return next(iter(ev["read"].values()))
    from ..spec.engine import read_sensor
    kind, _, name = str((x.get("goal") or {}).get("part") or "").partition(".")
    part = {"stock": after.stocks, "flow": after.flows, "auxiliary": after.auxiliaries}.get(kind, {}).get(name)
    return None if part is None else next((read_sensor(after, s, p.events)[0] for s in part.sensors.values()), None)


def judged(p, x: dict, spec: Spec) -> tuple[str, str, dict]:
    """A drafted chain or goal judged on what it is (SPEC §12e): the model it leaves compiles, check finds nothing new
    in it, and each new part's sensor reads a value on the record now (a stock its items, a flow the moves it counts).
    The replay is not worse is judged as for any change once its stocks have readings (they have none before it is
    written: the fit counts only what is read). ``(verdict, why, evidence)``."""
    from ..spec.engine import read_sensor
    from . import trial as tr
    after = tr.spec_after(p, tr.edits_of(x))
    new = list((x.get("findings") or {}).get("new") or [])
    acted = [f for f in new if x.get("goal") and f.split("@")[0] in NOTHING_ACTS]
    new = [f for f in new if f not in acted]
    ev: dict = {"read": {}, "new_findings": new, **({"nothing_acts": acted} if acted else {})}
    if new:
        return "failed", f"check finds what it did not before: {', '.join(new[:4])}", ev
    added = [("stock", n, after.stocks[n]) for n in set(after.stocks) - set(spec.stocks)] + \
        [("flow", n, after.flows[n]) for n in set(after.flows) - set(spec.flows)] + \
        [("auxiliary", n, after.auxiliaries[n]) for n in set(after.auxiliaries) - set(spec.auxiliaries)]
    bad = []
    for kind, n, part in sorted(added, key=lambda t: (t[0], t[1])):
        for s in part.sensors.values():
            try:
                v, why = read_sensor(after, s, p.events)
            except Exception as e:                        # a sensor that cannot be read: said
                v, why = None, f"{type(e).__name__}: {e}"
            ev["read"][f"{kind}.{n}"] = v
            if v is None:
                bad.append(f"{kind}.{n}: {why or 'no reading'}")
    if bad:
        return "failed", "its sensors read nothing on the record: " + "; ".join(bad[:4]), ev
    ch = x.get("chain") or {}
    moved = {f: next((n for a, b, n in ch.get("moves") or [] if [a, b] == m), 0) for f, m in (ch.get("flows") or {}).items()}
    ev["moves"] = moved
    what = (f"{len(ch.get('stocks') or {})} stocks reading {sum(1 for k, v in ev['read'].items() if k.startswith('stock.'))} "
            f"values now, {len(moved)} flows each carrying moves the record shows ({sum(moved.values())} in all)"
            if ch else f"what it holds reads {_read(p, after, x, ev)} now")
    if acted:
        what += ("; nothing acts on it yet (no block's output moves what it holds): it is measured, and the Goals page "
                 "says so; no controller or valve is invented for it")
    eq = len(ch.get("equations") or {})
    tail = (f"; {eq} equations estimated from the record, whose replay is measured once the stocks have readings"
            if eq else "")
    return "passed", f"it compiles, check finds nothing new, and {what}{tail}", ev
