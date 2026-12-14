"""modelling3's drafting: what ``numbers/dyninfer`` infers from the model's materializations and the event record (stocks,
flows, control loops and cascades, docs/proposals/joint-structure-search.md §14), as changes the model can express,
for ergostat's judge and the change pipeline (SPEC §12e3a). dyninfer's inference and score are called, never changed.

**What it reads.** The record's newest ``MOST`` events (ergostat's own left out), never the whole record, and never
modelling2's sample: the sample keeps whole objects by a hash of their ids, so a stock counted on it is a fraction of
the stock, and a controller's records (no object's id in them) are a reservoir of them, so its decisions no longer line
up with its valves. The model's own materializations (declared or inferred, ergostat's built-ins left out) are folded over
those events (``workbench.fold_all``, as the item index folds) and handed to ``dyninfer.infer``, which learns from the
first ``1 - HOLD_OUT`` of the span and is observed over all of it.

**What it drafts** (``drafts``), each a draft with its key (an object of ``ergostat.structure``), what it says, and
either a change for ``improve.submit`` or why the model cannot say it yet (``unexpressed``):

- **a materialization's stocks and flows** (``stocks:P``): each state its objects leave a stock (sensed ``{materialization,
  state}``), each transition a flow (sensed as the objects entering its state, ``from:`` where its state has several
  sources), a finished state a cloud (the flow into it has no ``to:``); through ``lsqdynamics.proposal`` (its names,
  its ``dynamics`` marker, so the judge replays it against persistence, ``judge.baseline``). An outflow's law is its
  equation when dyninfer's law reads only levels of stocks (``c + k·stock``, any materialization's) and its held-out
  forecast beat persistence; a law that also reads its time of day, its own recent count or a sensor at a lag has no
  equation form in the model (docs/proposals/inferred-dynamics-forms.md): the flow is drafted measured, and its law
  said in its description.
- **a carried quantity** (``quantity:P:FIELD``): a numeric field a materialization's objects carry, its units in the states
  that hold them: a stock sensed by SQL over the materialization's view (the field summed over its objects in those
  states), its flows sensed with ``sum: FIELD``.
- **a quantity read off a gauge** (sums of fields of events no materialization takes): a stock sensed by the gauge's own
  events (``events: {source, type}, value: PATH``, SPEC §6), a flow for each term (``sum: PATH`` of one kind of event),
  its residual said (``gauge_draft``; the owner, 2026-12-06).
- **an observed loop** (``loop:CONTROLLER``): a controller ergostat observes but does not run, as the model's existing
  parts (invariants 2, 3, 4): an ``external`` block on an agent whose rung the record shows (``program`` when it decides
  on a regular period, ``person`` when not), commanded by a goal on the stock it senses at the setpoint it implies,
  acting through its valves' flows (``out:``), with ``identify:`` so ergostat identifies its law from the record, and
  each valve ``driven-by`` the sensed stock with the loop's sign (a balancing loop on the Dynamics view); everything
  marked ``inferred:``. A **cascade**: the outer controller's block sets the inner goal's setpoint (``out:
  goal.INNER``), its own fit the setpoint it hands on against the level it senses (``outer_decisions``). **One
  controller, several loops**: a block and a goal each, one agent. **No setpoint in its records**: the median level it
  kept, ``assumed:`` on the goal, asked of the owner (``median_level``, ``numbers/assumed.py``). The change carries
  ``loop`` (its decisions' fit, before it was made), judged by ``loopjudge``.
  A loop waits (``found``) until its sensed stock and its valves' flows are in the model.

Everything said is marked inferred, with its evidence (invariant 11); a residual stays evidence (invariant 7): a
stock's conservation residual and a gauge's unexplained share are said on the draft. Cost: linear in the events read
(``MOST`` at most), state bounded (dyninfer's own bounds)."""

from __future__ import annotations

import hashlib
import math
import re
import statistics

from .dyninfer import loops as lps

MOST = 50_000            # the newest events of the record read, at most
HOLD_OUT = 0.25          # the newest share of their span held out from what dyninfer learns
HORIZON = 6              # steps ahead the held-out skill is scored at
REGULAR = 0.8            # a controller deciding within a tenth of its period this share of the time: a program
STRUCTURE = "ergostat.structure"


def name_of(*parts) -> str:
    """A model name (``^[a-z][a-z0-9-]*$``) from words."""
    s = re.sub(r"[^a-z0-9-]+", "-", "-".join(str(p) for p in parts if p not in (None, "")).lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s if re.match(r"^[a-z]", s) else f"x-{s}"


def key_of(*parts) -> str:
    """An object's id in ``ergostat.structure``: its words, short, and a hash of them."""
    words = name_of(*parts)[:48]
    return f"{words}-{hashlib.sha1('|'.join(map(str, parts)).encode()).hexdigest()[:6]}"


# ---- reading

def newest(p, most: int = MOST, before: float | None = None) -> list[dict]:
    """The record's newest ``most`` events of the world, oldest first: ergostat's own left out before they are counted,
    so the window is the same whatever ergostat itself wrote (how many blocks ran, and when). ``before``: only those
    stamped before it (a pass's start: an event stamped at that very instant may be written before or after the pass
    starts, so it waits for the next)."""
    from ..spec import trying
    from .unexplained import own
    spec = getattr(getattr(p, "model", None), "spec", None)
    most = max(1, int(most))
    evs: list[dict] = []
    below = None
    while len(evs) < most:
        want = most - len(evs)
        got = p.events.query(n=want, skip=trying.SKIP, before_seq=below) or []
        if not got:
            break
        evs = [e for e in got if not own(e, spec) and (before is None or float(e.get("time") or 0.0) < before)
               ][-want:] + evs
        if len(got) < want:
            break
        below = min(int(e.get("seq") or 0) for e in got)
    evs.sort(key=lambda e: (float(e.get("time") or 0.0), e.get("seq") or 0))
    return evs


def world_since(p, seq: int, until: float, now: float) -> int:
    """How many of the world's events (ergostat's own left out as ``newest`` leaves them out) stamped before ``now``
    came since a pass that began at ``until`` with the record at ``seq``: those written after it (late ones too), and
    those written before it but stamped at or after its start (its window left them out). Events of one instant written
    in either order are counted alike, so the count is the same whatever ergostat wrote between them. A process that
    asks again (a sensor's daemon) counts only what was written since it last counted."""
    from ..spec import trying
    from .unexplained import own
    spec = getattr(getattr(p, "model", None), "spec", None)
    key = (id(p.events), int(seq), float(until))
    was = _WORLD.get(key)
    if was is None:
        early = p.events.query(n=None, since=float(until), before_seq=int(seq) + 1, skip=trying.SKIP) \
            if seq >= 0 else []
        was = (int(seq), 0, [float(e.get("time") or 0.0) for e in early or () if not own(e, spec)])
    c, n, pend = was
    got = p.events.query(n=None, after_seq=c, skip=trying.SKIP) or []
    pend = list(pend)
    for e in got:
        c = max(c, int(e.get("seq") or 0))
        if not own(e, spec):
            pend.append(float(e.get("time") or 0.0))
    still = [t for t in pend if t >= now]                  # (stamped at or after now: counted once now passes them)
    n += len(pend) - len(still)
    _WORLD.clear()
    _WORLD[key] = (c, n, still)
    return n


_WORLD: dict = {}           # (the record, the pass's seq and start) -> (counted to seq, how many, stamps still ahead)


def theirs(spec) -> dict:
    """The model's own materializations of two states or more (declared or inferred; ergostat's built-ins left out)."""
    return {n: k for n, k in every_materialization(spec).items() if len(k.states or []) >= 2}


def every_materialization(spec) -> dict:
    """The model's own materializations, of any number of states (ergostat's built-ins left out): what the joint search is
    handed, so that a key it proposes is never one a one-state materialization already has."""
    return {n: k for n, k in (spec.items or {}).items() if not n.startswith("ergostat.") and not getattr(k, "sealed", False)
            and getattr(k, "where", None) is not None}     # (built in, as the sessions and runs: written nowhere)


def materializations(spec, evs: list[dict], every: bool = False, kept: dict | None = None) -> list[dict]:
    """Each materialization folded over ``evs``: ``{"name", "members": {event id: {object: its state after it}}, "kinds":
    {event id: the kind of event that took it}}`` (those of two states or more; with ``every``, all of the model's own;
    the rest with their kinds alone, so that dyninfer tells a family's kinds apart: ``record.kinds_of``).

    ``kept`` (``read_events``' memory, kept across passes): what each materialization made of each event of the last pass's
    window (whether it reads it, the kind of event that takes it, its objects), by the materialization as written: only the
    events new to the window are asked, so a pass asks in proportion to the new events. The
    objects are folded afresh over ``evs`` each time (each one's states from its first event in them), the same as
    ``workbench.fold_all``'s."""
    from ..spec import workbench as wb
    from ..spec.items import fold
    out = []
    folded = every_materialization(spec) if every else theirs(spec)
    if kept is not None:
        n, asked = int(kept.get(" pass") or 0), set(kept.get(" window") or ())
        if len({e["id"] for e in evs}) < len(evs):
            kept.clear()                                    # (an id twice: nothing kept, everything asked)
            kept = None
    for name, kind in every_materialization(spec).items():
        try:
            if kept is None:
                items, by_key, took, *_ = wb.fold_all(kind, evs, history=False)
            else:
                read = read_events(kind, evs, kept, asked, n)
                by_key, took = {}, {}
                for e in evs:
                    got = read.get(e["id"])
                    if got is None:
                        continue
                    took[e["id"]] = got[0]
                    for k in got[1] or ():
                        by_key.setdefault(k, []).append(e)
                items = {k: fold(k, sorted(es, key=lambda x: (x["time"], x.get("seq") or 0)), kind, history=False)
                         for k, es in by_key.items()}
        except Exception:                                   # noqa: BLE001  (one that cannot fold is left out)
            continue
        if name not in folded:                              # (its kinds of event alone: a family told apart by them)
            out.append({"name": name, "members": {}, "kinds": took})
            continue
        members: dict = {}
        # (an event of a kind that says no state is a change of its object, no step of its life (a watch's MODIFIED):
        #  left out of its states, so that a lifecycle of a making and an end is not read as an attribute log)
        still = {k.name for k in kind.kinds if "state" not in k.fields}
        for k, es in by_key.items():
            it = items.get(k)
            moved = {m.get("event"): m.get("to") for m in (it.moves if it is not None else [])}
            state = None
            for e in es:
                if e["id"] in moved:
                    state = moved[e["id"]]
                members.setdefault(e["id"], {})[str(k)] = None if took.get(e["id"]) in still and \
                    e["id"] not in moved else state
        out.append({"name": name, "members": members, "kinds": took})
    if kept is not None:
        for k in [k for k in kept if k not in every_materialization(spec) and not k.startswith(" ")]:
            kept.pop(k)                                     # (a materialization gone from the model: forgotten)
        kept[" pass"], kept[" window"] = n + 1, [e["id"] for e in evs]
    return out


def read_events(kind, evs: list[dict], kept: dict, asked: set, n: int) -> dict:
    """``{event id: (the kind of event that took it or None, its objects (a tuple; None: the remainder))}`` of the
    events of ``evs`` that ``kind`` reads, as ``workbench.fold_all`` reads them; from ``kept`` (``{materialization: {"as":
    the materialization as written, "pass": the pass it was asked in, "read": {...}}}``) for the events of ``asked`` (the
    last pass's, ``n``) when it was asked about them as written now, the rest asked now. ``kept`` is left holding the
    events of ``evs`` alone, for pass ``n + 1``."""
    from ..spec.changes import form_of
    sig = hashlib.sha1(repr(kind).encode()).hexdigest()
    was = kept.get(kind.name) or {}
    if was.get("as") != sig or was.get("pass") != n:
        asked, was = set(), {}
    old = was.get("read") or {}
    read: dict = {}
    for e in evs:
        i = e["id"]
        if i in asked:
            got = old.get(i)
            if got is not None:
                read[i] = got
            continue
        if not kind.reads(e):
            continue
        own = str(e.get("type") or "").startswith("ergostat.") or form_of(e) != "data"
        ek = None if own else kind.kind_of(e)
        if ek is None and not own:
            read[i] = (None, None)
            continue
        read[i] = (ek.name if ek is not None else None, tuple(kind.keys_of(e)))
    kept[kind.name] = {"as": sig, "pass": n + 1, "read": read}
    return read


def signature(spec) -> str:
    """What the inference stands on in the model: its materializations (their ids, states and events) and the structure."""
    from . import version as ver
    return hashlib.sha1(f"{ver.items(spec)}|{ver.version(spec)}|{ver.control(spec)}".encode()).hexdigest()[:16]


def infer(p, spec, most: int = MOST, evs: list[dict] | None = None) -> tuple[dict | None, list[dict]]:
    """dyninfer's model of the newest events over the model's materializations, learnt from all but the newest
    ``HOLD_OUT`` of their span; None when there is too little to read."""
    from . import dyninfer
    evs = newest(p, most) if evs is None else evs
    if len(evs) < 50:
        return None, evs
    projs = materializations(spec, evs)
    t0, t1 = float(evs[0]["time"]), float(evs[-1]["time"])
    m = dyninfer.infer(evs, projs, t0 + (1 - HOLD_OUT) * (t1 - t0))
    return m, evs


# ---- the laws, as the model can write them

def laws(m: dict) -> tuple[dict, float]:
    """dyninfer's laws at its scoring grid's step, and the step (s)."""
    from .dyninfer import bits, laws as lw
    rec = m["record"]
    step = bits.step_for(rec)
    try:
        pr = lw.Predictor(rec, m, step)
    except Exception:                                       # noqa: BLE001  (too little record: no laws)
        return {}, step
    return pr.laws, step


def law_terms(law, step: float, names: dict) -> tuple[float, dict, list[str]]:
    """A law as ``per hour`` and ``{stock ref: k per hour}``, with what it reads the model cannot write."""
    per = 3600.0 / step
    c, ks, lost = law.w[0] * per if law.w else 0.0, {}, []
    for f, w in zip(law.feats, law.w[1:]):
        if f.startswith("level:") and f[6:] in names:
            ks[f"stock.{names[f[6:]]}"] = ks.get(f"stock.{names[f[6:]]}", 0.0) + w * per
        elif f.startswith("sensor:"):
            lost.append("its loop's sensor at a lag")
        elif f in ("own", "own4"):
            lost.append("its own recent count")
        elif f == "daily":
            lost.append("its time of day")
        else:
            lost.append(f)
    return c, ks, lost


def held_out_skill(m: dict, stocks: list[str], h: int = HORIZON) -> float | None:
    """``1 - SSE/SSE(persistence)`` of dyninfer's forecast ``h`` steps ahead over the held-out span, for these stocks
    (None with too little held out)."""
    from .dyninfer import bits
    rec = m["record"]
    step = bits.step_for(rec)
    t, end = rec.cut, rec.t1 - h * step
    if end <= t or not stocks:
        return None
    sse = sse0 = 0.0
    n = 0
    while t <= end and n < 400:
        got = m["predict"](t, h, step)
        for s in stocks:
            ser = m["stocks"][s]["series"]
            now = ser.at(t)
            real = ser.at(t + h * step)
            sse += (got[s][h - 1] - real) ** 2
            sse0 += (now - real) ** 2
        t += step
        n += 1
    return round(1 - sse / sse0, 4) if sse0 > 0 else None


# ---- the drafts

def _existing(spec) -> dict:
    """``(materialization, state) -> stock name`` of the model's stocks sensed so."""
    out = {}
    for n, st in spec.stocks.items():
        for s in st.sensors.values():
            it = getattr(s, "items", None) or {}
            st_ = it.get("state") or []
            if it.get("kind") and st_ and not it.get("where") and (it.get("measure") or "count") == "count":
                out[(it["kind"], st_[0] if len(st_) == 1 else tuple(st_))] = n
    return out


def gauge_name(reading: str) -> str:
    """The model's name for a gauge read off raw events (``warehouse/stock.level:value``): its family's words, and its
    field's when that says more than ``value``."""
    fam, _, path = str(reading).rpartition(":")
    return name_of(*fam.split("/"), None if path in ("", "value", "level") else path)


def _event_stock(spec, q: dict) -> str | None:
    """The model's stock already reading these raw events' field (``events: {source, type}, value: PATH``)."""
    for n, st in spec.stocks.items():
        for s in st.sensors.values():
            e = getattr(s, "events", None) or {}
            if e and (e.get("source"), e.get("type"), e.get("value")) == (q.get("source"), q.get("type"), q.get("value")):
                return n
    return None


def quantity_names(m: dict, spec) -> dict:
    """dyninfer's quantity stocks by the name each has (or would have) in the model: a materialization's carried quantity
    (``P-FIELD-held``) and a quantity read off a gauge (its own stock, sensed ``events:``)."""
    out = {}
    for n, s in m["stocks"].items():
        of = s.get("of") or {}
        if s.get("kind") != "quantity":
            continue
        if of.get("materialization") and of.get("sum"):
            out[n] = name_of(of["materialization"], of["sum"], "held")
        elif of.get("reading"):
            fam, _, path = str(of["reading"]).rpartition(":")
            src, _, typ = fam.partition("/")
            out[n] = _event_stock(spec, {"source": src or None, "type": typ or src, "value": path}) or \
                gauge_name(of["reading"])
    return out


def stock_names(m: dict, spec) -> dict:
    """dyninfer's count stocks by the name each has (or would have) in the model."""
    from .projflows import stock_id
    have = _existing(spec)
    out = {}
    for n, s in m["stocks"].items():
        of = s.get("of") or {}
        if s.get("kind") == "count" and of.get("materialization") and len(of.get("states") or []) == 1:
            st = of["states"][0]
            out[n] = have.get((of["materialization"], st)) or stock_id(of["materialization"], st)
        elif s.get("kind") == "count" and of.get("materialization") and of.get("states"):
            # (a phase: the states its objects cycle within, one stock: record.phase)
            out[n] = have.get((of["materialization"], tuple(of["states"]))) or stock_id(of["materialization"], _state(n, of["materialization"]))
    return out


def flow_name(proj: str, a: str | None, into: str) -> str:
    from .projflows import stock_id
    return stock_id(proj, f"{a or 'new'}-to-{into}")


def _model_flows(spec, proj: str) -> dict:
    """``state entered -> [(flow name, the stock it leaves or None)]`` of the model's flows sensed as ``proj``'s
    objects entering a state."""
    out: dict = {}
    for n, f in spec.flows.items():
        for s in f.sensors.values():
            it = getattr(s, "items", None) or {}
            if it.get("kind") == proj and it.get("entering"):
                ent = it["entering"]
                for z in (ent if isinstance(ent, list | tuple) else [ent]):
                    out.setdefault(str(z), []).append((n, f.source))
    return out


def model_flow(spec, proj: str, a: str | None, into: str, names: dict, have: dict | None = None) -> tuple[str, bool]:
    """The model's name for dyninfer's flow of ``proj``'s objects from state ``a`` (None: from outside) into ``into``,
    and whether the model's flow of that name is to be re-pointed (``from:`` set) to ``a``'s stock: a flow the model
    has entering ``into`` from the stock of ``a``, or from outside while ``a`` was no stock when it was written (a
    state found to hold work later: its arrivals now come from that stock, never a second flow beside them, which
    would count each arrival twice); else the name a new flow gets."""
    have = _model_flows(spec, proj) if have is None else have
    src = names.get(f"{proj}:{a}") if a is not None else None
    there = have.get(str(into)) or []
    for n, fr in there:
        if fr is not None and fr == src:
            return n, False
    if a is None:
        for n, fr in there:
            if fr is None:
                return n, False
    if src is not None:
        clouds = [n for n, fr in there if fr is None]
        if len(clouds) == 1 and len(there) == 1:
            return clouds[0], True
    return flow_name(proj, a, into), False


def _phases(m: dict, proj: str) -> dict:
    """A materialization's phases (``record.phase``): ``{state: [its own states]}``."""
    p = next((x for x in m["record"].materializations if x["name"] == proj), None)
    return dict((p or {}).get("phases") or {})


def _own(f: dict, a: str | None, z: str | None, ph: dict) -> list[dict]:
    """A flow into or out of a phase as the materialization's own states say it, one sensor each way it moves: ``entering``
    the state of its own its objects enter, ``measured_from`` the one they leave (the phase's own state, or the state
    outside it), and ``via`` the one that tells them apart where it moves several ways (called agents coming ``on``,
    or straight to ``started``)."""
    own = f.get("own") or {}
    out: dict = {}
    for (x, b) in own:
        d = {}
        if z in ph:
            d["entering"] = b
            if a is not None:
                d["measured_from"] = x if x is not None else a
        if a in ph and x is not None:
            d["measured_from"] = x
        out[tuple(sorted(d.items()))] = d
    xs = list(out.values())
    if len(xs) > 1:
        for d in xs:
            d["via"] = d.get("entering") if z in ph else d.get("measured_from")
    return xs


def _state(n: str | None, proj: str) -> str | None:
    return n.split(":", 1)[1] if n and n.startswith(f"{proj}:") else None


def _sink(f: dict, proj: str) -> str | None:
    """Where a flow out of a stock goes when its end is no stock: its sink, or the state its objects enter that holds
    no stock (one they pass through, or end in, with no stock drafted): a cloud either way. Drafted, so the stock it
    leaves conserves and a controller acting through it (a valve) has its flow in the model; never waited for."""
    if _state(f.get("to"), proj) is not None:
        return None
    return f.get("sink") or (f.get("into") if _state(f.get("from"), proj) is not None else None)


LIFECYCLE = lps.LIFECYCLE   # (dyninfer's: a materialization that gets no stocks senses no loop either)
LEAVE = lps.LEAVE


def lifecycle(m: dict, proj: str) -> tuple[bool, str]:
    """Whether a materialization's states are a lifecycle worth stocks (``dyninfer.loops.lifecycle``). ``(ok, why)``."""
    return lps.lifecycle(m["record"], proj)


def stock_drafts(m: dict, spec, laws_: dict, step: float) -> list[dict]:
    from . import lsqdynamics as ld
    names = stock_names(m, spec)
    by_proj: dict[str, list] = {}
    for n, s in m["stocks"].items():
        if n in names:
            by_proj.setdefault(s["of"]["materialization"], []).append(n)
    out = []
    many = theirs(spec)
    for proj, sts in sorted(by_proj.items()):
        if proj in (spec.items or {}) and proj not in many:
            continue                     # (a materialization of one state: the search reads it for its keys, no stocks)
        states = [_state(n, proj) for n in sts]
        ok, why = lifecycle(m, proj)
        kind = (spec.items or {}).get(proj)
        if kind is not None:                 # (a state the model's materialization lacks: two merged by the search, which
            said = set(states) | {x for f in m["flows"].values() if f.get("materialization") == proj     # the model cannot
                                  for x in (_state(f.get("from"), proj), _state(f.get("to"), proj) or _sink(f, proj))}
            ph = _phases(m, proj)
            said = {y for x in said for y in (ph.get(x) or [x])}
            bad = sorted(x for x in said if x and x not in (kind.states or []))
            if bad:
                ok, why = False, (f"{', '.join(bad)} {'is' if len(bad) == 1 else 'are'} not a state of {proj} "
                                  f"({', '.join(kind.states or [])}): no sensor of the model can count it")
        if not ok:
            out.append({"key": key_of("stocks", proj, *sorted(states)), "what": "stocks", "materialization": proj, "raw": None,
                        "says": f"{proj}'s states ({', '.join(states)}) as stocks", "unexpressed": why})
            continue
        fl = [(n, f) for n, f in m["flows"].items() if f.get("materialization") == proj and f.get("kind") == "count"]
        into: dict[str, int] = {}
        for _, f in fl:
            z = _state(f["to"], proj) or _sink(f, proj)
            into[z] = into.get(z, 0) + 1
        skill = held_out_skill(m, sts)
        lawful = isinstance(skill, int | float) and skill > 0
        flows, said_laws, repoint, named = [], [], [], []
        have = _model_flows(spec, proj)
        ph = _phases(m, proj)
        held = {x for st in ph for x in ph[st] if (proj, x) in _existing(spec)}   # (a phase's states the model has
        for n, f in fl:                                                           # as stocks of their own)
            a, z = _state(f["from"], proj), _state(f["to"], proj)
            sink = _sink(f, proj)
            if z is None and sink is None:
                continue
            owns = [{}]
            if a in ph or z in ph:
                owns = _own(f, a, z, ph)
                if not owns:
                    continue             # (no move of the materialization's own states says it: no sensor counts it)
                if held:                 # (its other end's stock already counts this move into the phase's own
                    if a in ph and z is not None and z not in ph:          # states: the phase's flow from or to
                        z, sink = None, z                                  # outside, so nothing drains twice)
                    elif z in ph and a is not None and a not in ph:
                        a = None
            for own in owns:
                via = own.pop("via", None)
                mname, re_point = model_flow(spec, proj, a, (z or sink) if via is None else f"{z or sink}-{via}",
                                             names, have)
                if mname in named:
                    continue             # (two of dyninfer's flows the model would name alike: one flow)
                body = {"from": a, "to": z, "into": sink, "per_hour": 0.0, "k_per_hour": {}, "measured": True}
                if a is not None and into.get(z or sink, 0) > 1:
                    body["measured_from"] = a
                elif a is None and into.get(z or sink, 0) > 1:
                    body["measured_from"] = "outside"     # (its arrivals alone: every entry would count the moves
                    #                                        into it from its other sources twice, and not conserve)
                body.update(own)
                if via is not None:
                    body["via"] = via
                law = laws_.get(n)
                words = []
                if a is not None and law is not None and len(owns) == 1:
                    c, ks, lost = law_terms(law, step, names)
                    mine = {f"stock.{names[n_]}" for n_ in sts} | {f"stock.{x}" for x in spec.stocks}
                    if [r for r in ks if r not in mine]:       # (a level of another draft's stock, not in the model yet)
                        lost = lost + [f"{', '.join(sorted(r for r in ks if r not in mine))}, which another draft adds"]
                    if lawful and not lost and ks:
                        body.update(per_hour=round(c, 4), k_per_hour={k: round(v, 4) for k, v in ks.items()}, measured=False)
                        said_laws.append(n)
                    elif lost:
                        words.append(f"its law reads {', '.join(sorted(set(lost)))}, which the model cannot write yet "
                                      f"(docs/proposals/inferred-dynamics-forms.md): measured")
                dz = m["stocks"].get(f["to"] or "", {})
                valve = (f.get("valve") or {}).get("by")
                what = (f"{proj}'s objects moving from {a} to {z or sink}" if a else
                        f"{proj}'s objects arriving in {z} from outside" +
                        ("" if valve else " (measured, a disturbance: no controller's records lead it)"))
                if held and (a is None and z in ph or z is None and a in ph) and body.get("measured_from"):
                    what = (f"{proj}'s objects moving " + (f"from {body['measured_from']} into {z}" if z in ph else
                                                           f"from {a} to {sink}") +
                            f" (the phase's own states {', '.join(ph.get(z) or ph.get(a))} are stocks of their own"
                            f" too: its other end a cloud, so nothing is counted twice)")
                if valve:
                    what += f"; a valve of {valve} (its events follow its records)"
                if dz.get("dormant"):
                    what += "; dormant (it moves only when something fails): kept"
                body["description"] = what + (f"; {'; '.join(words)}" if words else "") + " (inferred by modelling3)"
                named.append(mname)
                if re_point:                                  # its arrivals now leave a stock: the model's flow re-pointed
                    repoint.append({"part": f"flow.{mname}", "set": {"from": names[f"{proj}:{a}"],
                                                                     "description": body["description"]}})
                elif mname not in spec.flows:
                    flows.append(body)
        dormant = [n for n in sts if m["stocks"][n].get("dormant")]
        dyn = {"states": states, "flows": flows, "held_out": {"skill": skill}, "unit": "objects", "phases": ph}
        says = (f"{proj}'s states its objects leave as stocks ({', '.join(states)}), its transitions as flows that "
                f"conserve them (the finished states clouds)" +
                (f"; {len(said_laws)} outflow law(s) from stock levels, the forecast beating persistence held out "
                 f"(skill {skill:g})" if said_laws else "; flows measured") +
                (f"; dormant, kept: {', '.join(_state(n, proj) for n in dormant)}" if dormant else ""))
        key = key_of("stocks", proj, *sorted(states))     # (a new set of states found later is a draft of its own)
        raw = ld.proposal(proj, dyn, spec, f"{STRUCTURE}/{key}", by="modelling3", gated=False, said=says,
                          evidence=f"structure:{STRUCTURE}/{key}")
        if repoint:
            if raw is None:                               # (no flow to add: the new stocks, and the flows re-pointed)
                new = [{"name": names[n], "set": {
                    "unit": "objects", "description": f"{proj}'s objects in {_state(n, proj)} (inferred by modelling3 "
                                                      f"from the materialization's states over time)",
                    "sensor": {"materialization": proj, "state": _state(n, proj)}}} for n in sts if names[n] not in spec.stocks]
                raw = {"kind": "structure", "parts": [f"stock.{names[n]}" for n in sts],
                       "title": f"{proj}'s stocks and flows, inferred by modelling3",
                       "edit": ([{"add": "stocks", **new[0], **({"more": new[1:]} if new[1:] else {})}] if new else []),
                       "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}], "confidence": 0.5,
                       "dynamics": {"by": "modelling3", "materialization": proj, "skill": skill}}
            raw["edit"] = list(raw["edit"]) + repoint
            raw["parts"] = sorted(set(raw.get("parts") or []) | {r["part"] for r in repoint})
        out.append({"key": key, "what": "stocks", "materialization": proj, "says": says, "skill": skill, "raw": raw,
                    "stocks": [names[n] for n in sts], "flows": named, "fitted": bool(said_laws),
                    "unexpressed": None if raw is not None else "the model has these stocks and flows already"})
    return out


def quantity_drafts(m: dict, spec) -> list[dict]:
    """A carried quantity as a SQL-sensed stock and ``sum:`` flows; a gauged one unexpressed."""
    out = []
    for n, s in m["stocks"].items():
        if s.get("kind") != "quantity":
            continue
        of = s.get("of") or {}
        if of.get("materialization"):
            proj, field, states = of["materialization"], of.get("sum"), list(of.get("states") or [])
            if not field or not re.match(r"^[a-z_][a-z0-9_]*$", str(field)) or not re.match(r"^[a-z][a-z0-9_]*$",
                                                                                              proj.replace("-", "_")):
                continue
            sname = name_of(proj, field, "held")
            key = key_of("quantity", proj, field)
            if sname in spec.stocks:
                out.append({"key": key, "what": "quantity", "says": f"{proj}'s {field} held", "raw": None,
                            "unexpressed": "the model has this stock already"})
                continue
            view = proj.replace("-", "_")
            sql = (f"SELECT COALESCE(SUM({field}), 0) FROM {view} WHERE state IN "
                   f"({', '.join(repr(str(x)) for x in states)})")
            flows = []
            for fn, f in m["flows"].items():
                if f.get("kind") != "quantity" or n not in (f.get("from"), f.get("to")):
                    continue
                into = next((st for st in states), None) if f.get("to") == n else None
                if into is None:
                    continue
                flows.append({"name": name_of(proj, field, "in"), "set": {
                    "to": sname, "description": f"{field} arriving on {proj}'s objects as they enter {into} "
                                                f"(inferred by modelling3)",
                    "sensor": {"materialization": proj, "entering": into, "from": "outside", "sum": field, "over": "1h"}}})
            says = (f"the {field} {proj}'s objects carry while in {', '.join(states)}: a quantity (units, not objects), "
                    f"its arrivals summed")
            edit = [{"add": "stocks", "name": sname, "set": {
                "unit": str(field), "description": f"{says} (inferred by modelling3)",
                "sensor": {"query": {"source": "sql", "sql": sql}, "every": "1m"}}}]
            if flows:
                edit.append({"add": "flows", **flows[0], **({"more": flows[1:]} if flows[1:] else {})})
            raw = {"kind": "structure", "parts": [f"stock.{sname}"], "title": f"{proj}'s {field}, a quantity stock",
                   "edit": edit, "confidence": 0.5,
                   "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}],
                   "dynamics": {"by": "modelling3", "materialization": proj, "quantity": field}}
            out.append({"key": key, "what": "quantity", "says": says, "raw": raw, "unexpressed": None,
                        "stocks": [sname]})
        elif of.get("reading"):
            out.append(gauge_draft(m, spec, n, s))
    return out


def gauge_flows(m: dict, gauge: str) -> list[dict]:
    """A gauge's terms as flows: ``{term, name, into, from}``, each a signed sum of one kind of event's field
    (``+supply/po.received:qty`` into it, ``-shop/order.shipped:qty`` out of it); ``from``, the dyninfer stock a term
    into it moves the units out of (a purchase's qty in transit, received into what is on hand), when one does."""
    of = m["stocks"][gauge].get("of") or {}
    terms = list(of.get("terms") or [])
    direct = set()
    for fn in m["flows"]:
        if fn.startswith(f"{gauge}:") and fn[len(gauge) + 1:][:1] in "+-":
            direct.add(fn[len(gauge) + 2:])                       # "shop/order.shipped:qty"
    feeds = [f for fn, f in m["flows"].items() if f.get("kind") == "quantity" and f.get("to") == gauge
             and f.get("from") and fn.startswith(f"{f['from']}:->:")]
    out = []
    for t in terms:
        fam = [str(x) for x in t.get("fam") or [] if x]
        if len(fam) < 2 or not t.get("path"):
            continue
        said = f"{'/'.join(fam[:2])}:{t['path']}"
        src = None
        if t["sign"] > 0 and said not in direct and len(feeds) == 1:
            src = feeds[0]["from"]
        out.append({"term": t, "source": fam[0], "type": fam[1], "path": str(t["path"]), "into": t["sign"] > 0,
                    "name": name_of(fam[1], t["path"]), "from": src})
    return out


def gauge_draft(m: dict, spec, n: str, s: dict) -> dict:
    """A quantity read off a gauge (units on hand, reported by the warehouse): a stock sensed by the gauge's own events
    (``events: {source, type}, value: PATH``, SPEC §6), and a flow for each of its terms, each the sum of one kind of
    event's field (``events: {source, type}, sum: PATH``): received in, shipped and adjusted out. Its residual (what
    the terms leave unexplained) is said on the draft, kept as evidence (invariant 7)."""
    of = s.get("of") or {}
    ev = s.get("evidence") or {}
    fam, _, path = str(of["reading"]).rpartition(":")
    src, _, typ = fam.partition("/")
    names = {**stock_names(m, spec), **quantity_names(m, spec)}
    sname = names[n]
    terms = gauge_flows(m, n)
    said = ", ".join(f"{'+' if t['into'] else '-'}{t['source']}/{t['type']}:{t['path']}" for t in terms)
    says = (f"the gauge {of['reading']} is a quantity: its change explained ({ev.get('explained')}) by signed sums of "
            f"other events' fields ({said}); its residual {ev.get('residual_share')} of its change, kept")
    key = key_of("gauge", of["reading"])
    if sname in spec.stocks:
        return {"key": key, "what": "quantity", "says": says, "raw": None, "stocks": [sname],
                "unexpressed": "the model has this stock already"}
    waits = [f"stock.{names[t['from']]}" for t in terms if t["from"] and t["from"] in names
             and names[t["from"]] not in spec.stocks and ((m["stocks"].get(t["from"]) or {}).get("of") or {}).get("materialization")]
    if waits:                                   # (its units come out of a quantity drafted beside it: drawn as one pipe)
        return {"key": key, "what": "quantity", "says": says, "raw": None, "stocks": [sname], "unexpressed": None,
                "waits": waits}
    flows = []
    for t in terms:
        fn = t["name"]
        f = {"description": f"{t['path']} of {t['source']}'s {t['type']} events, "
                            f"{'into' if t['into'] else 'out of'} {sname} (a term of its gauge; inferred by modelling3)",
             "sensor": {"events": {"source": t["source"], "type": t["type"]}, "sum": t["path"], "over": "1h"}}
        if t["into"]:
            f["to"] = sname
            if t["from"] and names.get(t["from"]) in spec.stocks:
                f["from"] = names[t["from"]]
        else:
            f["from"] = sname
        flows.append({"name": fn, "set": f})
    edit = [{"add": "stocks", "name": sname, "set": {
        "unit": "units" if path in ("", "value", "level") else str(path), "description": f"{says} (inferred by modelling3)",
        "sensor": {"events": {"source": src, "type": typ}, "value": path}}}]
    if flows:
        edit.append({"add": "flows", **flows[0], **({"more": flows[1:]} if flows[1:] else {})})
    raw = {"kind": "structure", "parts": [f"stock.{sname}"], "title": f"the gauge {of['reading']}, a quantity stock",
           "edit": edit, "confidence": 0.5, "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}],
           "dynamics": {"by": "modelling3", "gauge": of["reading"]}}
    return {"key": key, "what": "quantity", "says": says, "raw": raw, "unexpressed": None, "stocks": [sname],
            "flows": [f["name"] for f in flows]}


# ---- loops

def _window(rec, fam) -> float:
    from .dyninfer.loops import window
    return window(rec, fam)


def regular(rec, fam: tuple, period: float) -> bool:
    """A controller deciding on a schedule (a program's): most gaps between its records within a tenth of a whole
    number of its periods (one that records only when it acts skips periods, never shifts them)."""
    ts = sorted(rec.when[e] for e in rec.by_fam.get(fam, []))
    gaps = [b - a for a, b in zip(ts, ts[1:]) if b > a]
    if len(gaps) < 5 or period <= 0:
        return False
    on = sum(1 for g in gaps if g >= 0.9 * period and abs(g / period - round(g / period)) <= 0.1)
    return on >= REGULAR * len(gaps)


def _fam(decides: str, rec) -> tuple | None:
    return next((f for f in rec.by_fam if "/".join(str(x) for x in f if x) == decides), None)


def valve_signs(m: dict, lp: dict) -> dict:
    """Each valve's effect on what the loop senses: +1 it fills toward it, -1 it takes from it."""
    out = {}
    for v in lp.get("valves") or []:
        f = m["flows"].get(v) or {}
        out[v] = -1 if f.get("from") == lp["sensor"] else 1
    return out


CAPPED_LEAST = 8        # decisions not capped by what their valves' sources held, before the line is fitted on them alone


TRACK_R2, TRACK_SLOPE = 0.9, (0.7, 1.4)    # a number its records carry that follows the sensed level so: a reading
LAG_MOVED = 1.25     # a written loop's lag refitted on more record this many times longer or shorter: said again
AMOUNT = 0.8         # a number its records carry equal to what its valves moved after this share of them: an amount


def decided_field(m: dict, lp: dict) -> str | None:
    """The number its records carry that dyninfer fitted as the loop's decision (``field:PATH``: a staffing level's
    desired count), else None: its decisions are its valves' events. Not when that number is what its valves moved
    (``AMOUNT`` of its records: a dispatcher's ``admitted``, capped by what their sources held as they are), nor the
    level it senses one for one (what it read, logged beside its decision)."""
    from bisect import bisect_left, bisect_right

    from .dyninfer.loops import window
    ev = lp.get("evidence") or {}
    a = str(ev.get("action") or "")
    if not a.startswith("field:"):
        return None
    path = a.split(":", 1)[1]
    lo, hi = TRACK_SLOPE
    hz_ = ev.get("hazard")
    if hz_:
        # (found by the hazard, its ``r2`` and ``slope`` are stand-ins for its bits and sign (every strong law of a
        #  rising sign would read as a reading): one for one is its own line's slope on the level, slipped from as
        #  rarely as a reading is)
        k = hz_.get("k")
        if k is not None and lo <= float(k) <= hi and float(hz_.get("eps") or 0.0) <= 1.0 - TRACK_R2:
            return None
    elif (ev.get("r2") or 0) >= TRACK_R2 and lo <= float(ev.get("slope") or 0) <= hi:
        return None
    rec = m["record"]
    fam = _fam(lp["decides"], rec)
    if fam is None:
        return None
    win = window(rec, fam)
    ts = sorted(t for v in lp.get("valves") or [] for t in (m["flows"].get(v) or {}).get("times") or [])
    pts = rec.field(fam, path)
    if not pts:
        return None
    same = sum(1 for t, v in pts if abs(v - (bisect_right(ts, t + win) - bisect_left(ts, t))) < 1e-9)
    return None if same >= AMOUNT * len(pts) else path


def decisions(m: dict, lp: dict, free: bool = False) -> list[tuple[float, float, float]]:
    """Each decision of the loop's controller: ``(time, its sensed level at its lag before, its signed action)``, the
    action the valve events within ``loops.window`` after it (``WINDOW`` on the record's own clock), each by its
    effect on what is sensed. With ``free``, only those its valves' sources did not cap (it moved less than they held:
    a dispatcher that admits ``min(backlog, 20 - rendering)`` follows the level only while the backlog is not short),
    when there are ``CAPPED_LEAST`` of them."""
    from bisect import bisect_left, bisect_right

    from .dyninfer.loops import TIE, window
    rec = m["record"]
    fam = _fam(lp["decides"], rec)
    if fam is None:
        return []
    win = window(rec, fam)
    signs = valve_signs(m, lp)
    marks = sorted((t, signs[v]) for v in signs for t in m["flows"][v]["times"])
    ts = [t for t, _ in marks]
    ser = m["stocks"][lp["sensor"]]["series"] if lp["sensor"] in m["stocks"] else None
    if ser is None:
        return []
    lag = float(lp.get("sensor_lag") or 0.0)
    srcs = [m["stocks"][m["flows"][v]["from"]]["series"] for v in signs
            if m["flows"][v].get("from") in m["stocks"] and m["flows"][v]["from"] != lp["sensor"]]
    field = decided_field(m, lp)
    out, kept = [], []
    for eid in rec.by_fam[fam]:
        t = rec.when[eid]
        if field is not None:                    # (its decision a number its records carry: a desired count)
            v = rec.nums.get(eid, {}).get(field)
            if v is not None:
                out.append((t, ser.at(t - lag - TIE), float(v)))
                kept.append(out[-1])
            continue
        a, b = bisect_left(ts, t), bisect_right(ts, t + win)
        row = (t, ser.at(t - lag - TIE), float(sum(s for _, s in marks[a:b])))       # (what it read: before its moves)
        out.append(row)
        if srcs and abs(row[2]) < sum(x.at(t - TIE) for x in srcs):
            kept.append(row)
    out.sort()
    kept.sort()
    if free == "only":                              # (the uncapped ones alone, however few; none when no source caps it)
        return kept if srcs else out
    return kept if free and len(kept) >= CAPPED_LEAST else out


def _moved(x: dict) -> dict:
    """What an owned valve moves, for the judge to read by folding its materialization (``loopjudge._folded_moves``): its
    materialization, the state it moves objects from (None: it makes them) and into (None: it ends them; ``sink``: the
    state they end in, when one), and the families its events come from."""
    proj = x.get("materialization")
    st = (lambda n: n.split(":", 1)[1] if n and str(n).startswith(f"{proj}:") else None)
    return {"materialization": proj, "from": st(x.get("from")), "to": st(x.get("to")), "sink": x.get("sink"),
            "families": sorted({tuple(list(k)[:2]) for k in (x.get("fams") or {})})}


def owned_decisions(m: dict, lp: dict) -> list[tuple[float, float, float]]:
    """Each decision of a controller whose decisions are the objects it makes and ends (``loops.owned_passes``: a
    ReplicaSet's pods, a pass of them one decision), ``(time, its error then, its signed action)``: the setpoint the
    object's own records held less the object's live count, object by object (``loops.owned_rows``)."""
    from .dyninfer.loops import owned_rows
    rec = m["record"]
    fam = _fam(lp["decides"], rec)
    ow = lp.get("owned") or {}
    if fam is None or not ow.get("names"):
        return []
    return owned_rows(rec, fam, ow, m["flows"], train_only=False)


def fit_line(pts: list[tuple[float, float, float]]) -> tuple[float, float] | None:
    xs, ys = [p[1] for p in pts], [p[2] for p in pts]
    if len(xs) < 8:
        return None
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my - b * mx, b


def robust_line(pts: list[tuple[float, float, float]]) -> tuple[float, float] | None:
    """The line a controller's passes follow, Theil and Sen's: the median of the slopes between each two of them, and
    the median of what is left: a few passes whose setpoint was recorded after them (a ReplicaSet's pods made before
    its record says the new replicas, read as made at an error of 0) do not pull it, as they pull the least squares
    line (``fit_line``) off its intercept, so that the judge holding it out finds no skill in a line it would pass."""
    xs, ys = [p[1] for p in pts], [p[2] for p in pts]
    if len(xs) < 8 or len(set(xs)) < 2:
        return None
    sl = sorted((ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs))
                if xs[j] != xs[i])
    b = statistics.median(sl)
    return statistics.median(y - b * x for x, y in zip(xs, ys)), b


def setpoint(m: dict, lp: dict) -> tuple[float | None, str]:
    """The setpoint a loop holds, and how it was found: a constant its records carry (the setting it names); the value
    handed to it (a cascade: its median, the outer loop moves it); else implied by its decisions, where its action
    crosses 0 (``a + b·level = 0``), within the levels seen."""
    rec = m["record"]
    ctl = (m.get("controllers") or {}).get(lp["decides"]) or {}
    consts = ctl.get("consts") or {}
    if len(consts) == 1:
        (k, v), = consts.items()
        return float(v), f"the constant its records carry ({k} {v:g})"
    ow = lp.get("owned") or {}
    if ow.get("setpoint"):                  # (its own records' value, object by object: what it was handed)
        from .dyninfer.loops import handed_series
        fam = _fam(lp["decides"], rec)
        vals = [v for _, v in handed_series(rec, fam, ow["setpoint"], ow["key"])] if fam else []
        if vals:
            return float(statistics.median(vals)), (f"held object by object by its own records (each "
                                                    f"{ow['key']}'s {ow['setpoint']}: their sum's median)")
    hand = next((src for dst, src in (m.get("handed") or {}).items() if dst.startswith(f"{lp['decides']}:")), None)
    if hand is not None:
        fam = _fam(hand.rsplit(":", 1)[0], rec)
        path = hand.rsplit(":", 1)[1]
        vals = [v for _, v in rec.field(fam, path)] if fam else []
        if vals:
            return float(statistics.median(vals)), f"handed by {hand.rsplit(':', 1)[0]} (a cascade: its median, moved by it)"
    keyed = next((x for dst, x in (m.get("handed_keyed") or {}).items() if dst.startswith(f"{lp['decides']}:")), None)
    if keyed is not None:
        from .dyninfer.loops import handed_series
        src, (_, key) = keyed["from"], keyed["keys"]
        fam = _fam(src.rsplit(":", 1)[0], rec)
        vals = [v for _, v in handed_series(rec, fam, src.rsplit(":", 1)[1], key)] if fam else []
        if vals:
            return float(statistics.median(vals)), (f"handed by {src.rsplit(':', 1)[0]} object by object (each "
                                                    f"{key}'s {src.rsplit(':', 1)[1]}: their sum's median)")
    lab = lp.get("labelled") or {}
    if lab.get("setpoint") is not None:     # (labelled by AI where the program would assume or read a line: ailabel)
        return float(lab["setpoint"]), (f"labelled: {lab.get('agreed')}, within the levels kept; the program's own: "
                                        f"{lab.get('setpoint_was') or 'none'}")
    hz_ = ((lp.get("evidence") or {}).get("hazard") or {})
    law = None
    if hz_.get("sp") is not None:
        law = (round(float(hz_["sp"]), 3), f"implied by its law ({hz_['form']}: acts past a deadband, moves by the "
                                           f"error; {hz_['bits']} bits over persistence, slips {hz_['eps']})")
    pts = decisions(m, lp, free=True)
    if law is not None and pts:
        lo, hi = min(p[1] for p in pts), max(p[1] for p in pts)
        if not lo <= law[0] <= hi + (hi - lo):
            law = None                      # (its law's setpoint outside the levels it kept: no more said than the line)
    got = fit_line(pts)
    if got is None or abs(got[1]) < 1e-9:
        return law or (None, "none the record shows")
    a, b = got
    sp = -a / b
    lo, hi = min(p[1] for p in pts), max(p[1] for p in pts)
    if not lo <= sp <= hi + (hi - lo):
        return law or (None, f"none within the levels seen (its action crosses 0 at {sp:.3g})")
    return round(sp, 3), f"implied by its decisions (its action crosses 0 at {sp:.3g}: {a:.3g} {b:+.3g}·level)"


def outer_decisions(m: dict, lp: dict) -> tuple[list[tuple[float, float, float]], str | None, int]:
    """An outer loop's decisions (a cascade's: no valves, its action the setpoint it hands on): ``(time, its sensed
    level at its lag before, the value)`` for the number its records carry dyninfer fitted (``field:PATH``), or that
    number's change over ``k`` records (``changeK:PATH``: an integral controller moving its setting by the error), as
    dyninfer's ``loops._actions`` reads it; with the path and ``k`` (0 for the value itself)."""
    from .dyninfer.loops import TIE
    a = str((lp.get("evidence") or {}).get("action") or "")
    kind, _, path = a.partition(":")
    k = int(kind[6:]) if re.fullmatch(r"change\d+", kind) else 0 if kind == "field" else None
    rec = m["record"]
    fam = _fam(lp["decides"], rec)
    if k is None or not path or fam is None or lp.get("sensor") not in m["stocks"]:
        return [], None, 0
    ser = m["stocks"][lp["sensor"]]["series"]
    lag = float(lp.get("sensor_lag") or 0.0)
    pts = sorted(rec.field(fam, path))
    if not k:
        return [(t, ser.at(t - lag - TIE), float(v)) for t, v in pts], path, 0
    return [(pts[i - 1][0], ser.at(pts[i - 1][0] - lag - TIE), (pts[i][1] - pts[i - k][1]) / k)
            for i in range(k, len(pts))], path, k


def median_level(m: dict, lp: dict) -> float | None:
    """The median level of what a loop senses at its controller's records (at its lag before each): the setpoint
    assumed for a loop whose records say none (SPEC §8, *An assumed setpoint*)."""
    from .dyninfer.loops import TIE
    rec = m["record"]
    fam = _fam(lp["decides"], rec)
    st = m["stocks"].get(lp.get("sensor") or "")
    if fam is None or st is None or st.get("series") is None:
        return None
    lag = float(lp.get("sensor_lag") or 0.0)
    xs = [st["series"].at(rec.when[e] - lag - TIE) for e in rec.by_fam.get(fam, []) if rec.when[e] <= rec.cut]
    xs = [x for x in xs if x is not None and math.isfinite(x)]
    return round(float(statistics.median(xs)), 3) if xs else None


def _path_expr(path: str) -> str | None:
    """A dotted path of an event's data (``object.status.currentMetrics[0].resource.current.averageUtilization``) as the
    materialization language reads it, or None where a part is no plain word."""
    parts = path.split(".")
    if not all(re.match(r"^[A-Za-z_][A-Za-z0-9_]*(\[0\])?$", x) for x in parts):
        return None
    return "data." + path


def reading_sensor(spec, decides: str, path: str) -> tuple[str | None, list[dict], str]:
    """A reading a controller's own records carry (``loops.read_loop``: the CPU an autoscaler read) as a sensor the
    model can say: an auxiliary read by SQL over the materialization that takes those records (``decides``'s materialization
    and kind: ``SOURCE/TYPE/MATERIALIZATION.KIND``), the mean of a field holding the reading on its objects. ``(auxiliary,
    edits, how)``: the auxiliary's name and the edits that make it (the field added to that kind of event, and to its
    fields, when the materialization has none holding the path); ``(None, [], why)`` when it cannot be said (its records in
    no materialization of the model's, a path the materialization language cannot read)."""
    from . import yamledit as ye
    from .display import _materialization_line
    bits = decides.split("/")
    if len(bits) < 3 or "." not in bits[2]:
        return None, [], "its records are in no materialization: a reading the model cannot sense yet"
    proj, _, kind = bits[2].partition(".")
    kind = re.sub(r"-rest$", "", kind)       # (its records apart from the objects' events: the same kind of event)
    k = (spec.items or {}).get(proj)
    expr = _path_expr(path)
    if k is None or expr is None or not re.match(r"^[a-z][a-z0-9_-]*$", proj):
        return None, [], f"its reading ({path}) is not one the materialization language reads, or {proj} is not in the model"
    leaf = re.sub(r"\[0\]", "", path.rsplit(".", 1)[-1])
    field = re.sub(r"[^a-z0-9_]+", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", leaf).lower()).strip("_") or "reading"
    aux = name_of(proj, field, "read")
    view = proj.replace("-", "_")
    edits: list[dict] = []
    try:
        f, at = _materialization_line(spec, proj)
    except Exception as e:                            # noqa: BLE001  (written where it cannot be edited: said)
        return None, [], f"materialization {proj} cannot be edited ({e})"
    ls = ye.lines_of(f)
    have = None
    for kn, ek in ((x.name, x) for x in getattr(k, "kinds", []) or []):
        for fn, ex in (getattr(ek, "fields", None) or {}).items():
            if str(getattr(ex, "text", ex)).strip() == expr:
                have = fn
    if have is not None:
        field = have
    else:
        evl = ye.key_line(ls, at, "events")
        fl = ye.key_line(ls, at, "fields")
        kl = ye.key_line(ls, evl, kind) if evl else None
        if kl is None or fl is None:
            return None, [], f"materialization {proj} has no kind of event {kind} to read it on"
        taken = set()
        fend, fch = ye.children(ls, fl)
        for i in range(fl, fend):
            mm = re.match(r"^\s*([A-Za-z0-9_-]+)\s*:", ls[i])
            if mm and ye.indent(ls[i]) == fch:
                taken.add(mm.group(1))
        base, i = field, 2
        while field in taken:
            field, i = f"{base}_{i}", i + 1
        kend, kch = ye.children(ls, kl)
        # (each the first line under its key, the key's line kept as it is, so an edit made on a model whose lines
        #  have moved since is refused, never put in the wrong place; never where another edit appends a section)
        hunks = sorted([(fl, [" " * (fch or ye.indent(ls[fl - 1]) + 2) + f"{field}: null"]),
                        (kl, [" " * (kch or ye.indent(ls[kl - 1]) + 2) + f"{field}: {expr}"])])
        edits.append({"file": str(f), "hunks": [{"line": ln, "old": [ls[ln - 1]], "new": [ls[ln - 1], *new]}
                                                for ln, new in hunks]})
    sql = f"SELECT AVG({field}) FROM {view} WHERE {field} IS NOT NULL"
    edits.append({"add": "auxiliaries", "name": aux, "set": {
        "unit": "reading", "description": f"the {leaf} {decides}'s records read, the mean over its objects (inferred by "
                                          f"modelling3: what its controller senses)",
        "sensor": {"query": {"source": "sql", "sql": sql}, "every": "1m",
                   "description": f"the {field} of {proj}'s objects, averaged"}}})
    return aux, edits, f"{proj}'s {field}, the {leaf} its records read"


def loop_drafts(m: dict, spec, stock_drafts_: list[dict]) -> list[dict]:
    from .structural import PENDING  # noqa: F401  (the mark mark_new writes)
    rec = m["record"]
    names = stock_names(m, spec)
    names = {**names, **quantity_names(m, spec)}           # (a loop may sense a quantity: units on hand, off a gauge)
    flow_names = {}
    for n, f in m["flows"].items():
        proj = f.get("materialization")
        if proj and f.get("kind") == "count":
            a, z = _state(f["from"], proj), _state(f["to"], proj)
            flow_names[n] = model_flow(spec, proj, a, z or _sink(f, proj), names)[0]
        elif f.get("kind") == "quantity" and f.get("from") is None:      # (a carried quantity's arrivals)
            of = (m["stocks"].get(f.get("to") or "") or {}).get("of") or {}
            if of.get("materialization") and of.get("sum"):
                flow_names[n] = name_of(of["materialization"], of["sum"], "in")
    for g, st in m["stocks"].items():                                   # (a gauge's terms, each its own flow)
        if st.get("kind") == "quantity" and (st.get("of") or {}).get("reading"):
            for t in gauge_flows(m, g):
                key = f"{g}:{'+' if t['into'] else '-'}{t['source']}/{t['type']}:{t['path']}"
                if key in m["flows"]:
                    flow_names[key] = t["name"]
                elif t["from"] and f"{t['from']}:->:{g}" in m["flows"]:
                    flow_names[f"{t['from']}:->:{g}"] = t["name"]
    loops = m.get("loops") or {}
    mains = {lp["decides"]: ln for ln, lp in loops.items() if ln == f"loop:{lp['decides']}"}
    agents_drafted: set = set()
    goal_of = {ln: name_of(names.get(lp["sensor"], lp["sensor"]), "held") for ln, lp in loops.items()}
    unsaid = {d["materialization"] for d in stock_drafts_ if d.get("what") == "stocks" and d.get("raw") is None
              and d.get("unexpressed") and d.get("materialization") and "already" not in str(d["unexpressed"])}
    out = []
    for ln, lp in loops.items():
        decides = lp["decides"]
        fam = _fam(decides, rec)
        ctl = (m.get("controllers") or {}).get(decides) or {}
        period = float(lp.get("period_s") or ctl.get("period") or 0.0)
        rung = "program" if fam is not None and regular(rec, fam, period) else "person"
        agent = name_of(decides.split("/")[-1], "controller")
        sensor = names.get(lp["sensor"])
        read_edits: list[dict] = []
        if lp.get("reading"):                       # (what it senses is a reading its own records carry: an auxiliary)
            sensor, read_edits, read_how = reading_sensor(spec, decides, lp["reading"]["reading"])
            if sensor is None:
                out.append({"key": key_of("loop", decides, "reading"), "what": "loop", "decides": decides, "raw": None,
                            "says": f"{decides} acts as a controller on the reading its records carry", 
                            "unexpressed": read_how})
                continue
            if sensor in (spec.auxiliaries or {}):
                read_edits = []
            # (the reading falls as what its inner loops hold rises: an autoscaler's CPU per pod as the pods come; said
            #  as the auxiliary's cause, so the outer loop is seen closed through its inner one)
            held = [names.get(y["sensor"]) for x, y in loops.items()
                    if isinstance(y.get("setpoint"), dict) and y["setpoint"].get("loop") == ln]
            for e_ in read_edits:
                if e_.get("add") == "auxiliaries" and any(held):
                    e_["set"]["driven-by"] = [f"{'-' if lp['sign'] > 0 else '+'}stock.{h}" for h in held if h]
            goal_of[ln] = name_of(sensor, "held")
        # (one controller, several loops: each loop a block of its own, one agent filling them all, invariant 3; the
        #  controller's first loop keeps the plain names, another is named by what it senses)
        second = mains.get(decides) not in (None, ln)
        block = name_of("observed", decides.split("/")[-1], sensor or lp["sensor"]) if second else \
            name_of("observed", decides.split("/")[-1])
        goal = goal_of[ln]
        sp, how = setpoint(m, lp)
        outer_pts, outer_field, outer_k = outer_decisions(m, lp) if not lp.get("valves") else ([], None, 0)
        outer_fit = fit_line([q for q in outer_pts if q[0] <= rec.cut]) if outer_pts else None
        if sp is None and outer_fit is not None and abs(outer_fit[1]) > 1e-9:
            # (an outer loop: where the change it hands on crosses 0, a level its records kept within)
            lo_, hi_ = min(q[1] for q in outer_pts), max(q[1] for q in outer_pts)
            at = -outer_fit[0] / outer_fit[1]
            if lo_ <= at <= hi_ + (hi_ - lo_):
                sp, how = round(at, 3), (f"implied by the setpoint it hands on (its change crosses 0 at {at:.3g}: "
                                         f"{outer_fit[0]:.3g} {outer_fit[1]:+.3g}·level)")
        assumed = None
        if sp is None:
            med = median_level(m, lp)
            if med is not None:                 # (no setpoint in its records: the median level it kept, assumed, asked)
                assumed = (f"the median level it kept, {med:g}: its records say no setpoint ({how}); modelling3 "
                           f"assumed it and asks you")
                sp, how = med, f"assumed: the median level it kept ({how})"
        # (a valve of a materialization whose stocks the model cannot say is never waited for: its flows will not come)
        vs_ok = [v for v in lp.get("valves") or [] if v in flow_names
                 and (m["flows"].get(v) or {}).get("materialization") not in unsaid]
        valves = [flow_names[v] for v in vs_ok]
        outer_of = (lp.get("setpoint") or {}).get("loop") if isinstance(lp.get("setpoint"), dict) else None
        inner = [x for x, y in loops.items() if isinstance(y.get("setpoint"), dict) and y["setpoint"].get("loop") == ln]
        key = (key_of("loop", decides, "reading") if lp.get("reading") else     # (a read loop's its own, apart from
               key_of("loop", decides, sensor or lp["sensor"]) if second else key_of("loop", decides))   # the rest)
        ev = lp.get("evidence") or {}
        hz_ = ev.get("hazard") or {}
        fit_says = (f"its law {hz_['form']}, {hz_['bits']} bits over persistence held out, slips {hz_['eps']}"
                    if hz_ else f"out of sample R² {ev.get('r2')}, the same sign in both halves")
        says = (f"{decides} acts as a controller: its decisions follow {sensor or lp['sensor']} "
                f"(sign {lp['sign']:+d}, {fit_says}), lag "
                f"{lp.get('lag_s', 0):.0f}s, every {period:.0f}s; setpoint {how}; a {rung} by how regularly it decides")
        if lp.get("labelled"):                      # (AI's labels: who agreed, and the program's re-check)
            lb = lp["labelled"]
            says += f"; labelled by AI: {lb.get('agreed')}" + (f"; re-checked: {lb['recheck']}" if lb.get("recheck") else "")
        cl = (m.get("claims") or {}).get(ln)
        if cl is not None:                          # (its tests, said: closure, the timing null, its slips)
            from .dyninfer import claims as claims_
            says += f"; tested: {claims_.says(cl)}"
        d = {"key": key, "what": "loop", "decides": decides, "says": says, "raw": None, "unexpressed": None,
             "block": block, "goal": goal, "agent": agent, "rung": rung, "sensor": sensor, "valves": valves,
             "setpoint": sp, "outer": outer_of, "inner": inner, **({"assumed": True} if assumed else {})}
        if lp.get("held"):
            d["unexpressed"] = f"held, not yet a loop: {lp['held']}"
            out.append(d)
            continue
        if lp.get("relation"):
            d["unexpressed"] = f"a relation, not yet a loop: {cl.get('band') if cl else 'its decisions slip'}"
            out.append(d)
            continue
        waits = [f"stock.{sensor}"] if not lp.get("reading") and (sensor is None or sensor not in spec.stocks) else []
        waits += [f"flow.{v}" for v in valves if v not in spec.flows]
        if inner:
            waits += [f"goal.{goal_of[x]}" for x in inner if goal_of[x] not in spec.goals]
        if not valves and not inner:
            d["unexpressed"] = "it acts through no flow the materializations hold (its valves' objects are in no materialization)"
            out.append(d)
            continue
        if sp is None:                          # (not even a level it kept: nothing to assume)
            d["unexpressed"] = f"no setpoint: {how}"
            out.append(d)
            continue
        if waits:
            d["waits"] = waits
            out.append(d)
            continue
        if block in spec.blocks or goal in spec.goals:
            d["unexpressed"] = "the model has this loop already"
            d["lag_seen"] = lag_seen(spec, d, lp, m, names)
            out.append(d)
            continue
        if agent not in spec.agents and agent in agents_drafted:
            d["waits"] = [f"agent.{agent}"]     # (its controller's other loop, drafted now, adds the agent they share)
            out.append(d)
            continue
        owned = (lp.get("owned") or {}) if not inner else {}
        pts = decisions(m, lp, free=True) if not inner and not owned else []
        if owned:
            fit = robust_line([q for q in owned_decisions(m, lp) if q[0] <= rec.cut])
            if fit is None:
                d["unexpressed"] = "its decisions (the objects it makes and ends) do not move with the level yet"
                out.append(d)
                continue
        elif not inner:
            free = [q for q in decisions(m, lp, free="only") if q[0] <= rec.cut]
            if len(free) < CAPPED_LEAST:
                d["unexpressed"] = (f"{len(free)} of its decisions so far moved less than its valves' sources held "
                                    f"({CAPPED_LEAST} wanted): the rest took all there was, and say nothing of the level; "
                                    f"drafted again as the record grows")
                out.append(d)
                continue
        if not owned:
            fit = fit_line([q for q in pts if q[0] <= rec.cut]) if pts else None
        if inner:
            fit = outer_fit                     # (an outer loop: the setpoint it hands on, against the level it senses)
        # (the way it holds: its signed action, by its valves' effect on what it senses, against the level: more
        #  filling the lower it is, >=; else <=. The fit says it where there is one: dyninfer's sign is of the action it
        #  chose, which may be a number its records carry, such as the level it read)
        hold = ">=" if (fit[1] < 0 if fit and abs(fit[1]) > 1e-9 else lp["sign"] < 0) else "<="
        if owned:                                   # (fitted on the error: more made the more it is short)
            hold = ">=" if fit[1] > 0 else "<="
        if inner and outer_pts:                     # (what it hands on, by its effect on what it senses, dyninfer's
            eff = float((lp.get("orient") or {}).get(f"field:{outer_field}", -1))    # orient (a higher setpoint drains):
            moves = [q[2] * eff for q in outer_pts if q[0] <= rec.cut and q[2]]      # it holds the level down when its
            hold = "<=" if moves and statistics.median(moves) < 0 else ">="          # moves mostly drain it, else up
        tol = max(1.0, round(abs(sp) * 0.1, 3))
        g = {"auxiliary" if lp.get("reading") else "stock": sensor, "hold": f"{hold} {sp:g}", "tolerance": tol,
             "description": f"what {decides} holds {sensor} at ({how}); inferred by modelling3 from its decisions",
             **({"assumed": assumed} if assumed else {})}
        b = {"type": "external", "agent": agent,
             "description": f"{decides}, observed: ergostat never runs or sets it; its decisions follow "
                            f"{sensor} at a lag of {lp.get('lag_s', 0):.0f}s (inferred by modelling3)",
             "in": f"goal.{goal}"}
        if inner:
            b["out"] = f"goal.{goal_of[inner[0]]}" if len(inner) == 1 else [f"goal.{goal_of[x]}" for x in inner]
        else:
            b["out"] = [f"flow.{v}" for v in valves] if len(valves) > 1 else f"flow.{valves[0]}"
            b["identify"] = {"input": f"stock.{sensor}", "output": f"flow.{valves[0]}"}
            ends = {x for v in valves if v in spec.flows for x in (spec.flows[v].source, spec.flows[v].target)}
            if sensor not in ends:
                # (its valves move other stocks: the agents it calls in come on and take the waiting items. The way
                #  that reaches what it senses is the record's, not a flow the model draws: declared, so the loop is
                #  seen closed, never drawn)
                b["affects"] = f"stock.{sensor}"
        a = {"kind": rung, "external": True,
             "description": f"what decides in {decides}'s records: a {rung} (it decides "
                            f"{'on a regular period' if rung == 'program' else 'at irregular times'})"}
        edit = read_edits + [{"add": "goals", "name": goal, "set": g},
                *([{"add": "agents", "name": agent, "set": a}] if agent not in spec.agents else []),
                {"add": "blocks", "name": block, "set": b}]
        agents_drafted.add(agent)
        signs = valve_signs(m, lp)
        for v in vs_ok:
            if not inner:
                link = -signs[v]                          # a balancing loop: less sensed, more filled toward it
                if owned:                                 # (its valves' effect as made and ended: on the error)
                    link = -owned["signs"].get(v, signs[v])
                elif b.get("affects") and fit and abs(fit[1]) > 1e-9:
                    link = 1 if fit[1] > 0 else -1        # (it moves what it senses the record's way, not by this
                    #                                        flow: the valve opens as the decisions follow the level)
                edit.append({"part": f"flow.{flow_names[v]}",
                             "set": {"driven-by": f"{'+' if link > 0 else '-'}stock.{sensor}"}})
        fm = (m.get("controllers") or {}).get(decides) or {}
        raw = {"kind": "control", "parts": [f"{'auxiliary' if lp.get('reading') else 'stock'}.{sensor}",
                                            *(f"flow.{v}" for v in valves)],
               "title": f"{decides}: an observed loop on {sensor}" + (" (the outer loop of a cascade)" if inner else "")
                        + (f", its setpoint assumed ({sp:g}, the median level it kept)" if assumed else ""),
               "edit": edit, "confidence": 0.5,
               "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}],
               "loop": {"by": "modelling3", "decides": list(fam) if fam else decides, "sensor": sensor,
                        "valves": {flow_names[v]: signs[v] for v in vs_ok},
                        "valve_types": [[list(k), signs[v]] for v in vs_ok
                                        for k in (m["flows"][v].get("fams") or {})],
                        "lag_s": float(lp.get("sensor_lag") or 0.0), "sign": lp["sign"], "period_s": period,
                        "window_s": round(_window(rec, fam), 4),      # (its valves' events after a record: its action)
                        "sources": sorted({names[m["flows"][v]["from"]] for v in vs_ok
                                           if m["flows"].get(v, {}).get("from") in names
                                           and m["flows"][v]["from"] != lp["sensor"]}),   # (a decision they capped: not judged)
                        "fit": list(fit) if fit else None, "setpoint": sp, "outer": bool(inner),
                        **({"law": hz_} if hz_ else {}),        # (when it acts and how much; its slips' band)
                        **({"labelled": {k: v for k, v in lp["labelled"].items() if k != "setpoint_was"}}
                           if lp.get("labelled") else {}),
                        **({"owned": {"key": owned["key"], "setpoint": owned["setpoint"], "early": owned["early"], "on": "error",
                                      "gap": owned.get("gap"),
                                      "most": owned["most"],
                                      "valves": [[list(k), owned["signs"].get(v, signs[v]), owned["names"][v],
                                                  _moved(m["flows"][v])] for v in vs_ok
                                                 if v in owned["names"] for k in (m["flows"][v].get("fams") or {})]}}
                           if owned else {}),
                        **({"field": decided_field(m, lp)} if decided_field(m, lp) and not inner else {}),
                        # an outer loop: judged on the setpoint it hands on (its field, or that field's change over
                        # ``change`` records), held out as an inner loop's valves are; without a fit, the owner's
                        **({"field": outer_field, **({"change": outer_k} if outer_k else {})} if inner and fit else {}),
                        **({"owner": True} if inner and not fit and not lp.get("reading") else {}),
                        **({"reading": lp["reading"]} if lp.get("reading") else {}),
                        **({"assumed": True} if assumed else {}),
                        "records": fm.get("records")}}
        d["raw"] = raw
        out.append(d)
    out += refused_claims(m, {d["key"] for d in out})
    return out


def refused_claims(m: dict, keys: set) -> list[dict]:
    """The loops the claims' tests turned away (``dyninfer.claims``), said and never written: evidence kept, not lost
    (a strong loop found open is the question of a link not yet seen, or feedforward)."""
    from .dyninfer import claims as claims_
    out = []
    for ln, c in (m.get("claims") or {}).items():
        if c.get("kept"):
            continue
        key = key_of("loop", c.get("decides") or ln)
        if key in keys:
            key = key_of("loop", c.get("decides") or ln, "refused", str(c.get("sensor")))
        out.append({"key": key, "what": "loop", "decides": c.get("decides"), "raw": None,
                    "says": f"{c.get('decides')}'s decisions follow {c.get('sensor')} (out of sample R² {c.get('r2')})"
                            f"; tested: {claims_.says(c)}",
                    "unexpressed": f"not a loop: {c.get('why')}"})
    return out


def _written_words(spec, d: dict):
    """A written loop's block words modelling3 said (the sensor and the lag in them), None when they are the owner's."""
    b = spec.blocks.get(d["block"])
    words = (b.description or "") if b is not None else ""
    return words, re.search(r"follow (\S+) at a lag of (\d+(?:\.\d+)?)s \(inferred by modelling3\)", words)


def lag_seen(spec, d: dict, lp: dict, m: dict | None = None, names: dict | None = None) -> dict | None:
    """A loop modelling3 wrote: the newest pass's fit of its sensor lag on the sensor it was written with, as the
    controller's decisions follow it (``loops.sensor_lags``: ``{lag, lag_s, r2, n}``), whichever sensor the newest
    pass prefers; never a pass that fits it on nothing better than a surrogate. None for a block whose words are not
    modelling3's (the owner's, or rewritten by them)."""
    _, m_ = _written_words(spec, d)
    if m_ is None:
        return None
    written = m_.group(1)
    dyn = next((k for k, v in (names or {}).items() if v == written), None)
    if dyn is None and (d.get("sensor") or lp["sensor"]) == written:
        dyn = lp["sensor"]
    got = (((m or {}).get("controllers") or {}).get(lp.get("decides")) or {}).get("lags", {}).get(dyn)
    return dict(got) if got else None


def refit_lag(spec, d: dict, seen: list[float], said: float | None, key: str, fit: dict | None = None) -> dict | None:
    """A loop modelling3 wrote, its lag refitted on the sensor lag alone as the record grows: ``seen``, the sensor lags
    the passes since it was written fitted on the sensor it was written with (``lag_seen``), pooled (their median: a
    controller whose decisions follow its level about alike at every lag, a PI staffing level on a 15-minute gauge,
    is fitted at another lag each pass); the rest of the loop's lag (half its period, its valves' actuation) kept as
    said, with ``said`` the sensor lag the words were said with (None: the newest pass's ``fit`` says the rest). A
    change of its block's words saying the new lag where it moved by ``LAG_MOVED`` or more; None otherwise, and for a
    block whose words are not modelling3's."""
    words, m_ = _written_words(spec, d)
    if m_ is None or not seen:
        return None
    pooled = sorted(seen)[(len(seen) - 1) // 2]
    old = float(m_.group(2))
    if said is not None:
        rest = old - float(said)
    elif fit is not None and fit.get("lag_s") is not None:
        rest = float(fit["lag_s"]) - float(fit.get("lag") or 0.0)
    else:
        return None
    new = round(max(0.0, rest) + pooled)
    if old > 0 and new > 0 and abs(math.log(new / old)) < math.log(LAG_MOVED) or old == new:
        return None
    said_ = words[:m_.start(2)] + f"{new}" + words[m_.end(2):]
    why = (f"its lag refitted on its sensor lag as the record grew: {old:.0f}s when said, {new}s now (the sensor "
           f"lag {pooled:.0f}s, the median of {len(seen)} passes' fits" +
           (f", the newest on {fit.get('n')} decisions" if fit and fit.get("n") else "") + ")")
    return {"kind": "description", "parts": [f"block.{d['block']}"],
            "title": f"{d['decides']}: its lag refitted, {old:.0f}s to {new}s",
            "edit": [{"part": f"block.{d['block']}", "set": {"description": said_}}], "confidence": 0.5,
            "reasons": [{"says": why, "evidence": f"structure:{STRUCTURE}/{key}"}], "lag_s": new,
            "sensor_lag": pooled}


def drafts(m: dict, spec) -> list[dict]:
    """Everything dyninfer found, as drafts (see the module's words): stocks first, quantities, then loops."""
    laws_, step = laws(m)
    st = stock_drafts(m, spec, laws_, step)
    return st + quantity_drafts(m, spec) + loop_drafts(m, spec, st)


def summary(m: dict) -> dict:
    """What dyninfer found, as numbers (said on the inference's event): plain data."""
    b = m.get("bits") or {}
    return {"stocks": len(m["stocks"]), "flows": len(m["flows"]), "loops": len(m.get("loops") or {}),
            "cascades": sum(1 for x in (m.get("loops") or {}).values() if isinstance(x.get("setpoint"), dict)),
            "dormant": sum(1 for x in m["stocks"].values() if x.get("dormant")),
            "bits": b.get("total"), "bits_by_layer": b.get("by_layer"),
            "residuals": {n: (s.get("evidence") or {}).get("residual_share") for n, s in m["stocks"].items()
                          if (s.get("evidence") or {}).get("residual_share") is not None}}


def finite(x):
    return x if isinstance(x, int | float) and math.isfinite(x) else None


# ---- records and readings: what no materialization takes because it is not objects

RECORDS_LEAST = 20        # a family's unexplained events read before it is drafted as records or readings
READINGS_MOST = 12        # auxiliaries a collector's readings are drafted as, at most (its series by name)
MEASURED = 0.8            # a family this share of whose events carry a number may be readings


def _promql_str(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def reading_query(series: str, source: str) -> str:
    """PromQL for one of a collector's metric series, summed or averaged over its labels as its name says: a counter
    (``_total``) as its rate an hour, a sum or count (``_sum``, ``_count``) summed, the rest (averages, percentiles,
    gauges) averaged."""
    sel = f'{series}{{ergostat_sensor="{_promql_str(source)}"}}'
    if series.endswith("_total"):
        return f"sum(rate({sel}[10m])) * 3600"
    if series.endswith(("_sum", "_count")):
        return f"sum({sel})"
    return f"avg({sel})"


def record_drafts(spec, evs: list[dict], verdicts: dict, series: dict, busy=()) -> list[dict]:
    """The families of events no materialization reads (``unexplained.why``: unread) as what they are, not objects:

    - **records** (one event an occurrence: an access log's requests, a log's lines): a flow counting them an hour
      into a running total (a cumulative stock), both sensed by PromQL over ``ergostat_events_total`` for the family;
    - **readings** (a metric stream: a collector's measurements, invariant 10): an auxiliary for each of its
      collector's metric series (its free series, SPEC §6 *Metric samples*), ``exogenous`` (measured from outside),
      when the collector writes them; else unexpressed, with why.

    ``verdicts``: ``{(source, type): "records" | "readings"}``, modelling2's (a candidate it turned away as one or the
    other); a family with none is readings when most of its events carry a number and its collector writes metric
    series, else records. ``series``: ``{source: [metric names]}``. Each draft is ``found`` with a change, the
    families it takes said (``families``): the coverage measure counts them explained once it is written. ``busy``:
    the families a change under the judge already takes, left out (drafted again with them, a second change would be
    superseded the moment the first is written, and held out again from nothing)."""
    from . import unexplained as ux
    recs, reads = ux.read_as(spec)
    fams: dict = {}
    for e in evs:
        k = (str(e.get("source") or ""), str(e.get("type") or ""))
        if k in recs or k[0] in reads or k in busy:
            continue
        x = fams.get(k)
        if x is None:
            if ux.why(spec, e) != "unread":
                fams[k] = False                             # (read by a materialization: its remainder is the materialization's)
                continue
            x = fams[k] = {"n": 0, "measured": 0}
        if x is False:
            continue
        x["n"] += 1
        x["measured"] += ux.measurement(e)
    out, by_source, used = [], {}, set()
    for (src, typ), x in sorted(fams.items()):
        if not x or x["n"] < RECORDS_LEAST or not src:
            continue
        kind = verdicts.get((src, typ)) or (
            "readings" if x["measured"] >= MEASURED * x["n"] and series.get(src) else "records")
        if kind == "readings":
            by_source.setdefault(src, []).append((typ, x["n"]))
            continue
        key = key_of("records", src, typ)
        says = (f"{typ} from {src}: records, one event an occurrence ({x['n']} read, none an object's), counted: a "
                f"flow of them an hour into their running total")
        parts = counted(spec, src, typ, "records", used)
        if parts is None:
            out.append({"key": key, "what": "records", "says": says, "raw": None, "families": [[src, typ]],
                        "unexpressed": "the model has these parts already"})
            continue
        stock, flow, (st_, fl_) = parts
        edit = [{"add": "stocks", **st_}, {"add": "flows", **fl_}]
        raw = {"kind": "structure", "parts": [f"stock.{stock}", f"flow.{flow}"],
               "title": f"{typ} from {src}: records, counted", "edit": edit, "confidence": 0.6,
               "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}],
               "dynamics": {"by": "modelling3", "records": [src, typ]}}
        out.append({"key": key, "what": "records", "says": says, "raw": raw, "families": [[src, typ]],
                    "stocks": [stock], "flows": [flow], "unexpressed": None})
    for src, typs in sorted(by_source.items()):
        key = key_of("readings", src, *sorted(t for t, _ in typs))
        names = sorted(series.get(src) or [])
        fam_words = ", ".join(f"{t} ({n} read)" for t, n in typs)
        if not names:
            out.append({"key": key, "what": "readings", "raw": None, "families": [[src, t] for t, _ in typs],
                        "says": f"{fam_words} from {src}: readings, a metric stream, not objects",
                        "unexpressed": f"{src} writes no metric series a sensor can read: with metrics: true on its "
                                       f"block, its samples are series (SPEC §6, Metric samples), drafted as readings"})
            continue
        auxes = []
        for s in names[:READINGS_MOST]:
            a = name_of(s.replace("_", "-"), "reading")     # (never the series' own name: the model's metrics take it)
            if a in spec.auxiliaries or a in spec.stocks or a in spec.flows or a in used:
                continue
            used.add(a)
            auxes.append({"name": a, "set": {
                "unit": "1", "exogenous": True,
                "description": f"{s}, a reading {src} sends (a metric stream: measured, not counted from objects; "
                               f"inferred by modelling3)",
                "sensor": {"query": {"source": "promql", "promql": reading_query(s, src)}, "every": "1m",
                           "description": f"{s} as {src} writes it, over its labels"}}})
        says = (f"{fam_words} from {src}: readings, a metric stream (its events carry measurements, nothing that "
                f"changes state), read as {len(auxes)} of its collector's metric series, its deliveries counted")
        stocks, flows = [], []
        for t, _ in typs:
            got = counted(spec, src, t, "readings", used)
            if got is not None:
                stocks.append(got[2][0])
                flows.append(got[2][1])
        if not auxes and not stocks:
            out.append({"key": key, "what": "readings", "says": says, "raw": None, "families": [[src, t] for t, _ in typs],
                        "unexpressed": "the model reads these series already"})
            continue
        edit = []
        for sec, xs in (("stocks", stocks), ("flows", flows)):
            if xs:
                edit.append({"add": sec, "name": xs[0]["name"], "set": xs[0]["set"],
                             **({"more": xs[1:]} if xs[1:] else {})})
        if auxes:
            edit.append({"add": "auxiliaries", **auxes[0], **({"more": auxes[1:]} if auxes[1:] else {})})
        raw = {"kind": "structure", "parts": [f"stock.{x['name']}" for x in stocks] + [f"flow.{x['name']}" for x in flows]
               + [f"auxiliary.{a['name']}" for a in auxes],
               "title": f"{src}'s metric stream as readings", "confidence": 0.6, "edit": edit,
               "reasons": [{"says": says, "evidence": f"structure:{STRUCTURE}/{key}"}],
               **({"dynamics": {"by": "modelling3", "readings": src}} if stocks else {})}
        out.append({"key": key, "what": "readings", "says": says, "raw": raw, "families": [[src, t] for t, _ in typs],
                    "stocks": [x["name"] for x in stocks], "flows": [x["name"] for x in flows], "unexpressed": None})
    return together(out)


def together(drafts: list[dict]) -> list[dict]:
    """The records and readings drafts with a change, as one change (one edit a section): each written change makes
    every other waiting on the model as it was superseded, to be drafted and held out again, so several small ones
    written one after another take a hold-out each; one takes one. Those with none (unexpressed) as they are."""
    ready = [d for d in drafts if d.get("raw")]
    if len(ready) < 2:
        return drafts
    by: dict = {}
    for d in ready:
        for e in d["raw"]["edit"]:
            for x in [e, *e.get("more", [])]:
                by.setdefault(e["add"], []).append({"name": x["name"], "set": x["set"]})
    edit = [{"add": sec, **xs[0], **({"more": xs[1:]} if xs[1:] else {})} for sec, xs in by.items()]
    fams = [f for d in ready for f in d["families"]]
    key = key_of("records-readings", *sorted("/".join(f) for f in fams))
    says = "; ".join(d["says"] for d in ready)
    raw = {"kind": "structure", "parts": [p for d in ready for p in d["raw"]["parts"]],
           "title": f"{len(fams)} families of records and readings, counted", "edit": edit, "confidence": 0.6,
           "reasons": [{"says": says[:1500], "evidence": f"structure:{STRUCTURE}/{key}"}],
           "dynamics": {"by": "modelling3", "records": fams}}
    one = {"key": key, "what": "records", "says": says, "raw": raw, "families": fams,
           "stocks": [x for d in ready for x in d.get("stocks") or []],
           "flows": [x for d in ready for x in d.get("flows") or []], "unexpressed": None}
    return [one] + [d for d in drafts if not d.get("raw")]


def counted(spec, src: str, typ: str, what: str, used: set | None = None):
    """A family's events counted: a flow of them an hour into their running total (a cumulative stock), both sensed by
    PromQL over ``ergostat_events_total`` for the family (what makes the coverage measure count it explained,
    ``unexplained.read_as``). ``(stock, flow, [stock entry, flow entry])``; None when the model has them."""
    used = set() if used is None else used
    flow = name_of(typ, "readings" if what == "readings" else "")
    if flow in spec.flows or flow in spec.stocks or flow in used:
        flow = name_of(src, typ, "readings" if what == "readings" else "")   # (one type from several sources)
    stock = name_of(flow, "recorded")
    if stock in spec.stocks or flow in spec.flows or flow in used:
        return None
    used |= {flow, stock}
    sel = f'ergostat_events_total{{source="{_promql_str(src)}",type="{_promql_str(typ)}"}}'
    kind = "readings" if what == "readings" else "records"
    return stock, flow, [
        {"name": stock, "set": {
            "unit": kind, "cumulative": True,
            "description": f"the {typ} {kind} {src} has sent, a running total (inferred by modelling3)",
            "sensor": {"query": {"source": "promql", "promql": f"sum({sel})"}, "every": "1m",
                       "description": f"the {typ} events recorded from {src}, counted"}}},
        {"name": flow, "set": {
            "to": stock, "unit": kind,
            "description": f"{typ} {kind} arriving from {src} (" + (
                "each an occurrence, not an object" if kind == "records" else "a metric stream's deliveries")
            + "; inferred by modelling3)",
            "sensor": {"query": {"source": "promql", "promql": f"sum(increase({sel}[1h]))"}, "every": "1m",
                       "description": f"the {typ} events recorded from {src} in the last hour"}}}]
