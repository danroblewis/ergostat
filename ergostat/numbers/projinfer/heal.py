"""Self-healing of written materializations (modelling2 step 9; docs/proposals/modelling2-inference.md §6): a control loop
on each written materialization.

- **Sensor** (``health``): the materialization re-scored on the newest window of events: its *fitness* (the share of the
  events it reads that it takes with a key), each declared field's *coverage* (the share of the objects born in the
  window that have it, against the share it had when written), its *orphans* (events naming one of its objects, by
  value in any field, that it does not take: a kind of event it does not know), and its *mid-life births* (objects
  first seen in the window in a state no object was born in when it was written: one object cut in two, a broken key,
  conservation broken). One number, ``score``, their product: 1 for a materialization that holds.
- **Detection** (``Watch``): a one-sided CUSUM on that score against its level when written (Page's: the sum of the
  drops beyond a slack, ``SLACK``, reset at zero), an alarm past ``ALARM``. Hysteresis: a materialization drifting is
  healthy again only after ``SETTLE`` windows back at its level; one repaired is not repaired again for ``COOLDOWN``
  windows; a repair is never undone (no flip-flop).
- **Repair** (``repairs``), the cheapest compatible first, each additive (old items stay valid):
  1. *a new kind of event*: orphans of one family (source and type) the materialization does not read, nine in ten
     naming its objects under one field: the family added to its ``query:`` and a kind of event for it, keyed by
     that field;
  2. *a renamed field*: a field the materialization reads, gone from its kind's events, and a new field in its place whose
     values are the old one's (containment of the values, the shape of the values): read as ``(old or new)``;
  3. *a new state*: a state field's new values added to its states.
  Only when none restores the score: a re-inference in shadow and a *breaking* change, proposed as a new version
  beside the old (the old retired later): ``breaking`` (here, a key whose format changed, read through a
  normalisation found by its values: the objects cut in two by the new format meet again).
- **A rare kind of its objects' events** (``kin_see``, ``kin_found``, ``rare_kind``): not a drift. A kind of event
  one object in fifty ends with (a render that fails) never moves the score past the slack, and never comes five to a
  window, so neither the CUSUM nor the repair above ever sees it; and the re-inference never redrafts a materialization
  written. Its evidence is kept across windows instead, from the materialization's reference sample on: each family the
  materialization does not take, each of its fields' values, which of them are its objects' keys, and which of those
  objects were *live* when the event came (their last kind of event one objects go on after: not a kind no object
  ever acted after), and in which kind of event's state. Key evidence, as joins.py has it: the field's values
  contained in its objects' keys (nine in ten, ``ORPHAN_FIELD``), and beyond chance: the objects it names were live,
  or in one state (every failed render was rendering, which few jobs are at a time), more often than objects drawn
  at random from its objects were then (``joins.tail``, the hypergeometric tail, the likeliest of these corrected for
  how many were tried, at ``joins.Q``; most of those named, ``joins.FLOOR``). A field colliding with its keys by
  chance names objects at any point of their lives, in the states objects are in, so it never passes, however much it
  collides; one whose values are mostly not its keys fails the containment. A family that passes is added as a kind of event keyed by that field, with its own state: a
  finished one (last) when no object it named acted again, else after the state its objects were in when it came.
  Proposed by modelling2's healer through the judge, as the repairs above are, with no drift needed; the health
  sensor counts each such family as a violation (goal no-drift), so the healer runs.

Names never decide: a field is found by its values, as everywhere in projinfer. Standard library only; the materialization
language is read through a compiled kind (``compile(text) -> kind or None``) and ``spec.workbench.fold_all``."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

import yaml

from . import flat
from . import infer as inf

SLACK = 0.05          # a drop of the score a window under this is noise (CUSUM's k)
ALARM = 0.15          # the CUSUM past this: a change (CUSUM's h)
SETTLE = 2            # windows back at the level before a drifting materialization is healthy again
COOLDOWN = 3          # windows after a repair before the same materialization is repaired again
BASELINE = 2          # windows before the level is set
LEAST = 5             # events of a window a decision needs
STATE_REFUSED = re.compile(r"""["']([^"']+)["'] is not (?:one of )?its states|state '([^']+)'""")   # (the fold's
                      # refusal of a state value the materialization does not have, its value quoted either way: the fold
                      # writes it as JSON, "shutting-down"; the value read by its first group or its second)
KEEP = 20_000         # its objects' keys kept (the newest)
VALUES = 2_000        # values kept of each field it reads, when written
ORPHAN_FIELD = 0.9    # orphans of a family naming its objects under one field, at least
CONTAIN = 0.3         # a new field's values found among the old field's (or its objects' keys), at least
KIN_FAMILIES = 200    # families it does not take whose evidence is kept (the most events kept, past this)
KIN_VALUES = 500      # values of each of their fields kept, at most
KIN_GROW = 1.25       # a rare kind turned away proposed again only once the objects it names grew by a quarter
PATH = re.compile(r"\bdata(?:\.[A-Za-z_][A-Za-z0-9_]*|\[(?:'[^']*'|\"[^\"]*\")\])+")


# ---------------------------------------------------------------------------------------------------------------
# The materialization's text


def body_of(text: str) -> dict:
    b = yaml.safe_load(text) or {}
    return b if isinstance(b, dict) else {}


def dump(body: dict) -> str:
    return yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True)


def key_fields(body: dict) -> list[str]:
    k = body.get("key")
    return [str(x) for x in k] if isinstance(k, list) else [str(k)] if k else []


def paths_in(expr) -> list[str]:
    """The flattened paths (``data.a.b``) an expression reads."""
    out = []
    for m in PATH.finditer(str(expr or "")):
        s = re.sub(r"\[(?:'([^']*)'|\"([^\"]*)\")\]", lambda x: "." + (x.group(1) or x.group(2) or ""), m.group(0))
        out.append(s)
    return out


def reads(body: dict) -> dict:
    """``{kind of event: {field: [path, ...]}}``: the paths each of its kinds of event reads for each field."""
    out = {}
    for kn, ev in (body.get("events") or {}).items():
        if isinstance(ev, dict):
            out[kn] = {f: paths_in(e) for f, e in ev.items() if f != "when" and isinstance(e, str)}
    return out


# ---------------------------------------------------------------------------------------------------------------
# The sensor


def _flat(e: dict, memo: dict) -> dict:
    i = e.get("id")
    if i not in memo:
        memo[i] = {p: v for p, v in flat.flatten(e).items() if p.startswith("data.")}
    return memo[i]


def _scalars(v):
    if isinstance(v, tuple):
        return [x for x in v if isinstance(x, (str, int)) and not isinstance(x, bool)]
    return [v] if isinstance(v, (str, int)) and not isinstance(v, bool) else []


def fold(kind, evs: list[dict]):
    from ...spec import workbench as wb
    return wb.fold_all(kind, evs)


def carried(body: dict, evs: list[dict], took: dict, memo: dict) -> dict:
    """``{kind: {field: share}}``: the share of each kind of event's events carrying a path its field is read from."""
    rd = reads(body)
    n, have = Counter(), defaultdict(Counter)
    for e in evs:
        kn = took.get(e["id"])
        if not kn or kn not in rd:
            continue
        row = _flat(e, memo)
        n[kn] += 1
        for f, ps in rd[kn].items():
            if ps and any(row.get(p) is not None for p in ps):
                have[kn][f] += 1
    return {kn: {"n": n[kn], **{f: round(have[kn][f] / n[kn], 4) for f, ps in rd[kn].items() if ps}} for kn in n}


def names(keys: set) -> set:
    """Its objects' keys that can name them anywhere: an id (three characters or more, not a small number), of a
    materialization of ``LEAST`` objects or more. A materialization of a few objects keyed by a host or a constant (``h1``,
    ``3``) names nothing found by value elsewhere: none."""
    if len(keys) < LEAST:
        return set()
    return {k for k in keys if len(k) >= 3 and not (k.isdigit() and len(k) < 4)}


def firsts(by_key: dict, took: dict) -> dict:
    """Each object's first kind of event (the one it was born by)."""
    return {k: took.get(min(es, key=lambda e: (e.get("time") or 0.0, e.get("seq") or 0))["id"]) for k, es in by_key.items()
            if es}


def profile(body: dict, kind, evs: list[dict], memo: dict | None = None) -> dict:
    """What the materialization is like when written (its level's reference): each declared field's coverage of the objects
    born, the states its objects are born in, each kind of event's fields (the paths most of its events carry), and
    the values of each path it reads (``VALUES`` at most)."""
    memo = {} if memo is None else memo
    items, by_key, took, _, _ = fold(kind, evs)
    cov = carried(body, evs, took, memo)
    starts = sorted({str(firsts(by_key, took).get(k)) for k in items})
    shape: dict = defaultdict(Counter)
    n = Counter()
    vals: dict = defaultdict(set)
    want = {p for f in reads(body).values() for ps in f.values() for p in ps}
    for e in evs:
        kn = took.get(e["id"])
        if not kn:
            continue
        row = _flat(e, memo)
        n[kn] += 1
        shape[kn].update(row.keys())
        for p in want:
            for x in _scalars(row.get(p)):
                if len(vals[p]) < VALUES:
                    vals[p].add(str(x))
    mine = names({str(k) for k in items})
    keyed = {e["id"] for es in by_key.values() for e in es}
    naming = set()
    for e in evs:
        if e["id"] in keyed or (e.get("source"), e.get("type")) in naming:
            continue
        row = _flat(e, memo)
        if any(str(x) in mine for v in row.values() for x in _scalars(v)):
            naming.add((e.get("source"), e.get("type")))
    return {"coverage": cov, "starts": starts, "naming": sorted([list(x) for x in naming], key=str),
            "shape": {kn: sorted(p for p, k in c.items() if k >= 0.5 * n[kn]) for kn, c in shape.items()},
            "values": {p: sorted(v) for p, v in vals.items()},
            "keys": sorted(str(k) for k in items)[-KEEP:]}


def health(body: dict, kind, evs: list[dict], ref: dict, known: set, memo: dict | None = None) -> dict:
    """The materialization on one window of events (``evs``: every event of the window, of any kind): ``score`` and its
    parts, and what they rest on (the orphans by family, the kinds of event missing a field)."""
    memo = {} if memo is None else memo
    items, by_key, took, remainder, unkeyed = fold(kind, evs)
    readn = len(took)
    keyed = {e["id"] for es in by_key.values() for e in es}
    fitness = len(keyed) / readn if readn else None
    new = [it for k, it in items.items() if str(k) not in known]
    now = carried(body, evs, took, memo)
    cov = {}
    for kn, fs in (ref.get("coverage") or {}).items():
        x = now.get(kn) or {}
        if (x.get("n") or 0) < LEAST:
            continue
        for f, was in fs.items():
            if f != "n" and was >= 0.9:
                cov[(kn, f)] = min(1.0, (x.get(f) or 0.0) / was)
    starts = set(ref.get("starts") or [])
    first = firsts(by_key, took)
    mid = [it for k, it in items.items() if str(k) not in known and starts and str(first.get(k)) not in starts]
    midlife = len(mid) / len(new) if len(new) >= LEAST and starts else None
    mine = names(known | {str(k) for k in items})
    orphans: dict = defaultdict(lambda: Counter())
    on = Counter()
    naming = {tuple(x) for x in ref.get("naming") or []}
    for e in evs:
        if e["id"] in keyed or not mine or (e.get("source"), e.get("type")) in naming:
            continue                                  # (a family that named its objects when written: a link to them)
        row = _flat(e, memo)
        hit = [p for p, v in row.items() for x in _scalars(v) if str(x) in mine]
        if hit:
            fam = (e.get("source"), e.get("type"))
            on[fam] += 1
            for p in set(hit):
                orphans[fam][p] += 1
    nor = sum(on.values())
    orphan = nor / (nor + len(keyed)) if nor + len(keyed) >= LEAST else None
    unsaid = moved = 0                                # (a state its objects now reach that it does not have)
    for it in items.values():
        moved += len(it.moves)
        unsaid += sum(1 for r in it.refused if STATE_REFUSED.search(str(r.get("why") or "")))
    states = unsaid / (unsaid + moved) if unsaid + moved >= LEAST else None
    parts = {"fitness": fitness, "coverage": min(cov.values()) if cov else None, "orphans": orphan,
             "midlife": midlife, "states": states}
    score = 1.0
    if fitness is not None and readn >= LEAST:
        score *= fitness
    if parts["coverage"] is not None:
        score *= parts["coverage"]
    if orphan is not None:
        score *= 1 - orphan
    if midlife is not None:
        score *= 1 - midlife
    if states is not None:
        score *= 1 - states
    return {"score": round(score, 4), "parts": {k: (None if v is None else round(v, 4)) for k, v in parts.items()},
            "read": readn, "keyed": len(keyed), "objects": len(items), "new": len(new),
            "orphans_by": {f"{s}\x1f{t}": {"n": on[(s, t)], "fields": dict(c)} for (s, t), c in orphans.items()},
            "_items": items, "_took": took, "_mid": [str(it.id) for it in mid]}


# ---------------------------------------------------------------------------------------------------------------
# Detection


class Watch:
    """The CUSUM of one materialization's score, with its hysteresis, kept as a plain dict (``state``)."""

    def __init__(self, state: dict | None = None):
        self.s = state or {"n": 0, "level": None, "first": [], "cusum": 0.0, "mode": "healthy", "since": None,
                           "good": 0, "repaired": None, "repairs": [], "series": []}

    def see(self, t: int, score: float) -> str | None:
        """One window's score: ``"drift"`` on a change found, ``"healed"`` once back at the level for ``SETTLE``
        windows, else None."""
        s = self.s
        s["n"] += 1
        s["series"] = (s["series"] + [round(score, 4)])[-200:]
        if s["level"] is None:
            s["first"].append(score)
            if len(s["first"]) >= BASELINE:
                s["level"] = sum(s["first"]) / len(s["first"])
            return None
        s["cusum"] = max(0.0, s["cusum"] + (s["level"] - score) - SLACK)
        ok = score >= s["level"] - SLACK
        if s["mode"] == "healthy":
            if s["cusum"] > ALARM:
                s.update(mode="drifting", since=t, good=0)
                return "drift"
            if ok:                                   # the level follows a materialization that holds, slowly
                s["level"] = 0.9 * s["level"] + 0.1 * score
            return None
        s["good"] = s["good"] + 1 if ok else 0
        if s["good"] >= SETTLE:
            s.update(mode="healthy", cusum=0.0, since=None, good=0)
            return "healed"
        return None

    def may_repair(self, t: int) -> bool:
        s = self.s
        return s["mode"] == "drifting" and (s["repaired"] is None or t - s["repaired"] >= COOLDOWN)

    def repaired(self, t: int, what: dict) -> None:
        self.s["repaired"] = t
        self.s["repairs"].append({"at": t, **{k: what[k] for k in ("what", "change", "why") if k in what}})


# ---------------------------------------------------------------------------------------------------------------
# Repairs


def _expr(path: str) -> str | None:
    from . import draft as dr
    return dr.expr_of(path)


def _lit(v) -> str:
    from . import draft as dr
    return dr.lit(v)


def _or_chain(q: str) -> bool:
    """Whether query ``q`` is ``(A) or (B) or ...`` (as a draft's is): one more term is put on its end as it is."""
    depth, top, quote = 0, [], None
    for ch in q:
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
            continue
        elif ch == ")":
            depth -= 1
            continue
        if depth == 0:
            top.append(ch)
        elif depth < 0:
            return False
    rest = "".join(top).replace(" or ", "")
    return bool(q) and q.startswith("(") and q.endswith(")") and depth == 0 and rest.strip() == ""


def _with_kind(body: dict, src, typ, e: str, state: tuple | None = None) -> tuple[dict, str] | None:
    """The materialization with family ``(src, typ)`` read and a kind of event for it keyed by expression ``e``, its state
    ``state`` (``(expression, the states' values)``) when given: ``(body, the kind's name)``; None when it reads the
    family already."""
    keys = key_fields(body)
    cond = f"source == {_lit(src)} and type == {_lit(typ)}"
    b = body_of(dump(body))
    q = str(b.get("query") or "").strip()
    if cond in q:
        return None                                   # read already (taken by no kind: not this repair's)
    b["query"] = f"{q} or ({cond})" if _or_chain(q) else f"({q}) or ({cond})" if q else f"({cond})"
    evs = b.setdefault("events", {})
    word = re.sub(r"[^a-z0-9]+", "-", str(typ or "event").rsplit(".", 1)[-1].lower()).strip("-") or "event"
    kn, i = word, 2
    while kn in evs:
        kn, i = f"{word}-{i}", i + 1
    from . import draft as dr
    evs[kn] = {"when": cond, keys[0]: dr.texted(e) if any("str(" in str(v.get(keys[0], "")) for v in evs.values()
                                                       if isinstance(v, dict)) else e}
    if state is not None:
        expr, values = state
        evs[kn]["state"] = expr.format(kind=_lit(kn))
        b["fields"]["state"]["values"] = [v if v != "{kind}" else kn for v in values]
    return b, kn


def readings_of(evs: list[dict], src, typ, path: str, memo: dict | None = None) -> bool:
    """Whether a family's events in the window are readings of the objects they name under ``path`` (each object's
    events at a steady interval: ``infer.is_reading``), a metric series about them, never a kind of event of their
    lives: a pod's metrics a minute naming its Deployment by its app label, a service's load a minute by its name."""
    memo = {} if memo is None else memo
    rows, times, per = [], [], defaultdict(list)
    for e in evs:
        if (e.get("source"), e.get("type")) != (src, typ):
            continue
        row = _flat(e, memo)
        for x in _scalars(row.get(path)):
            per[str(x)].append(len(rows))
        rows.append(row)
        times.append(float(e.get("time") or 0.0))
    return bool(per) and inf.is_reading(rows, times, per)


def owned_by(evs: list[dict], src, typ, known: set, memo: dict | None = None) -> bool:
    """Whether the window's objects (``objects.extract``: identifiers by where they are born and who names them) make
    the family ``src``/``typ`` a kind of event of the materialization's own objects (``known``: their keys): the kind
    holding most of those keys owns it. A family that only names them (a k8s Event naming a Pod, an alert naming a
    service) is a relation to them, never membership. Unknown (no kind holds the keys): True, as before."""
    from . import objects as ob
    memo = {} if memo is None else memo
    oc = memo.get("_objects")
    if oc is None:
        oc = memo["_objects"] = ob.extract(evs)
    best, hit = None, 0
    ks = {str(k) for k in known}
    for t, x in {**oc["types"], **oc["entities"]}.items():
        # (a composite's parts joined as an item's key is, ``container/number``: SEP inside objects.py only)
        vs = {str(v).replace(ob.SEP, "/") for fm in x["owned"]
              for v in oc["vals"].get((fm, oc["path_of"].get((t, fm))), {})}
        n = len(vs & ks)
        if n > hit:
            best, hit = t, n
    if best is None:
        return True
    fam = f"{src}/{typ}"
    owners = {o for f, o in oc["owner"].items() if f == fam or f.startswith(fam + "{")}
    if owners:
        return best in owners
    refers = any(r["at"] == fam or str(r["at"]).startswith(fam + "{") for r in oc["relations"]) or \
        any(k[0] == fam or k[0].startswith(fam + "{") for k in oc["poly"])
    return not refers


def new_kind(body: dict, h: dict, known: set, kin: dict | None = None, evs: list[dict] | None = None,
             memo: dict | None = None) -> dict | None:
    """A family the materialization does not read whose events name its objects under one field: added (with its state as
    the lifecycle shows, ``kin_state``, when its evidence across windows, ``kin``, says it). Never a family of
    readings of its objects (``readings_of``, on the window's events ``evs``): their metric series is no kind of event
    of their lives, and as a state it would cut every life into the minutes it was read in (aws-sim's Deployments were
    healed with their pods' metrics, the Deployment's state then the kind of its last event)."""
    keys = key_fields(body)
    if len(keys) != 1:
        return None
    best = None
    for fam, x in (h.get("orphans_by") or {}).items():
        src, typ = fam.split("\x1f", 1)
        if x["n"] < LEAST:
            continue
        p, k = max(x["fields"].items(), key=lambda kv: (kv[1], kv[0]))
        if k < ORPHAN_FIELD * x["n"]:
            continue
        e = _expr(p)
        if e is None or "each(" in e:
            continue
        if evs is not None and readings_of(evs, None if src == "None" else src, None if typ == "None" else typ, p,
                                           memo):
            continue
        if best is None or x["n"] > best[3]:
            best = (src if src != "None" else None, typ if typ != "None" else None, e, x["n"], p)
    if best is None:
        return None
    src, typ, e, n, p = best
    if evs is not None and not owned_by(evs, src, typ, known, memo):
        return None                                   # (it names them, as a relation does: never their lifecycle)
    f = ((kin or {}).get("fams") or {}).get(f"{src}\x1f{typ}")
    got = _with_kind(body, src, typ, e, kin_state(body, f) if f else None)
    if got is None:
        return None
    b, kn = got
    return {"what": "new-kind", "kind": "additive", "text": dump(b), "families": [[src, typ]],
            "why": f"{n} events of {src} {typ} name its objects under {p} and it does not read them: a kind of event "
                   f"its objects now have, added as {kn}"}


# ---------------------------------------------------------------------------------------------------------------
# A rare kind of its objects' events: evidence kept across windows (module docstring), no drift needed


def _kin(mem: dict) -> dict:
    return mem.setdefault("kin", {"life": {}, "ends": {}, "fams": {}, "hit": {}})


def terminal(kin: dict, kn: str) -> bool:
    """Whether no object ever acted after an event of kind ``kn`` (seen ending ``LEAST`` objects or more)."""
    n, after = (kin.get("ends") or {}).get(kn) or [0, 0]
    return n >= LEAST and after == 0


def kin_see(mem: dict, kind, evs: list[dict]) -> None:
    """One window of events (or the reference sample) read for the families the materialization does not take: in time
    order, each of its objects' last kind of event (``life``), how often each kind is followed by another event of its
    object (``ends``), and, for each family not taken, each field's values, those naming its objects (``hits``), and
    those naming objects live then (``live``: their last kind one objects go on after), with the chance of a named
    object being live then (``share``), the kinds the named objects were in (``before``) and how many acted again
    (``again``). Kept in ``mem["kin"]``."""
    from .infer import keyable
    k_ = _kin(mem)
    life, ends, fams, hit = k_["life"], k_["ends"], k_["fams"], k_["hit"]
    items, by_key, took, _, _ = fold(kind, evs)
    key_of: dict = defaultdict(list)
    for k, es in by_key.items():
        for e in es:
            key_of[e["id"]].append(str(k))
    known = names(set(life) | set(str(k) for k in items) | set(str(k) for k in mem.get("keys") or []))
    live_n = sum(1 for k in life if not terminal(k_, life[k]))
    share = live_n / len(life) if life else 1.0
    in_kind = Counter(life.values())                    # (the share of its objects each kind of event left them in)
    shares = {kn: c / len(life) for kn, c in in_kind.items()} if life else {}
    memo: dict = {}
    for e in sorted(evs, key=lambda x: (x.get("time") or 0.0, x.get("seq") or 0)):
        ks = key_of.get(e["id"])
        if ks:
            kn = took.get(e["id"])
            for k in ks:
                prev = life.pop(k, None)
                if prev is not None:
                    ends.setdefault(prev, [0, 0])[1] += 1
                f = hit.pop(k, None)
                if f in fams:
                    fams[f]["again"] += 1
                ends.setdefault(kn, [0, 0])[0] += 1
                life[k] = kn
            continue
        if e["id"] in took or str(e.get("type") or "").startswith("ergostat."):
            continue                                   # (read and taken by a kind with no key: not a family it lacks)
        fam = f"{e.get('source')}\x1f{e.get('type')}"
        x = fams.get(fam)
        if x is None:
            x = fams[fam] = {"n": 0, "paths": {}, "before": {}, "again": 0, "named": 0}
        x["n"] += 1
        named = set()
        for p, v in _flat(e, memo).items():
            for val in _scalars(v):
                s = str(val)
                if not keyable(val):
                    continue
                y = x["paths"].setdefault(p, {"vals": [], "hits": [], "live": [], "share": 0.0, "k": 0, "in": {},
                                              "shares": {}})
                if s not in y["vals"] and len(y["vals"]) < KIN_VALUES:
                    y["vals"].append(s)
                if s not in known or s not in y["vals"]:
                    continue
                if s not in y["hits"]:
                    y["hits"].append(s)
                    y["share"] += share
                    y["k"] += 1
                    if s in life and not terminal(k_, life[s]):
                        y["live"].append(s)
                    if s in life:
                        y.setdefault("in", {})[life[s]] = y.get("in", {}).get(life[s], 0) + 1
                    sh = y.setdefault("shares", {})
                    for kn_, v_ in shares.items():
                        sh[kn_] = sh.get(kn_, 0.0) + v_
                named.add(s)
        for s in named:
            if s in life:
                x["before"][life[s]] = x["before"].get(life[s], 0) + 1
            if s not in hit:
                x["named"] += 1
            hit[s] = fam
    for d in (life, hit):                              # (the newest kept: a dict keeps the order things came in)
        for k in list(d)[:max(0, len(d) - KEEP)]:
            del d[k]
    if len(fams) > KIN_FAMILIES:
        for f in sorted(fams, key=lambda f: fams[f]["n"])[:len(fams) - KIN_FAMILIES]:
            del fams[f]


def kin_found(mem: dict, body: dict) -> list[dict]:
    """The families the materialization does not read whose events name its objects beyond chance (the module docstring):
    each ``{family, path, values, named, live, p, terminal, before, again}``, the most named first."""
    from . import joins as jn
    k_ = mem.get("kin") or {}
    q = str(body.get("query") or "")
    if len(key_fields(body)) != 1:
        return []
    K = len(k_.get("life") or {})
    out = []
    for fam, x in (k_.get("fams") or {}).items():
        src, typ = fam.split("\x1f", 1)
        if f"source == {_lit(src if src != 'None' else None)} and type == {_lit(typ if typ != 'None' else None)}" in q:
            continue
        best = None
        for p, y in x["paths"].items():
            n, hits, live = len(y["vals"]), len(y["hits"]), len(y["live"])
            if hits < 2 or hits < ORPHAN_FIELD * n:
                continue
            e = _expr(p)
            if e is None or "each(" in e:
                continue
            # what its objects were when it came, against what objects drawn at random from its objects were then:
            # live (their last kind one objects go on after), or in one kind of event's state; the likeliest of
            # these by chance, corrected for how many were tried (Bonferroni)
            U = max(K, hits)
            tests = [(live, y["share"] / max(1, y["k"]), "live")]
            tests += [(c, (y.get("shares") or {}).get(kn, 0.0) / max(1, y["k"]), kn)
                      for kn, c in (y.get("in") or {}).items()]
            tests = [t for t in tests if t[0] >= 2 and t[0] >= jn.FLOOR * hits]
            if not tests:
                continue
            got = min((jn.tail(c, U, max(1, round(sh * U)), hits), -c, w, sh) for c, sh, w in tests)
            pv, chance, on = min(1.0, got[0] * (1 + len(y.get("in") or {}))), got[3], got[2]
            if pv > jn.Q:
                continue
            if best is None or (hits, -pv, p) > (best["named"], -best["p"], best["path"]):
                best = {"family": [None if src == "None" else src, None if typ == "None" else typ], "path": p,
                        "values": n, "named": hits, "live": live, "p": pv, "chance": round(chance, 4), "on": on,
                        "terminal": x["again"] == 0, "before": dict(x["before"]), "again": x["again"],
                        "objects": x["named"]}
        if best is not None:
            out.append(best)
    return sorted(out, key=lambda f: (-f["named"], str(f["family"])))


def kin_state(body: dict, f: dict) -> tuple | None:
    """The state a rare kind gives its objects, as the materialization says its others' (``state: set('KIND')``): a
    finished one, last of its states, when no object it named acted again; else after the state its objects were in
    when it came (the commonest). None when its kinds say no state so (a state field, or none)."""
    evs = {kn: ev for kn, ev in (body.get("events") or {}).items() if isinstance(ev, dict)}
    st = (body.get("fields") or {}).get("state")
    if not evs or not isinstance(st, dict) or not isinstance(st.get("values"), list):
        return None
    sets = {}
    for kn, ev in evs.items():
        m = re.fullmatch(r"set\((['\"])(.*)\1\)", str(ev.get("state") or "").strip())
        if not m:
            return None
        sets[kn] = m.group(2)
    values = list(st["values"])
    if f.get("terminal") or not f.get("before"):
        return "set({kind})", values + ["{kind}"]
    prev = max(f["before"].items(), key=lambda kv: (kv[1], kv[0]))[0]
    at = values.index(sets[prev]) + 1 if sets.get(prev) in values else len(values)
    return "set({kind})", values[:at] + ["{kind}"] + values[at:]


def rare_kind(body: dict, mem: dict, tried: dict | None = None) -> dict | None:
    """The families ``kin_found`` finds, each not proposed before (``tried``: family -> the objects it named then,
    ``kin_tried``) unless it names a quarter more now, as one additive repair: each read, a kind of event keyed by its
    field, its state as ``kin_state`` says. None with none."""
    tried = tried or {}
    b, fams, says, ev = body, [], [], []
    for f in kin_found(mem, body):
        fam = f"{f['family'][0]}\x1f{f['family'][1]}"
        if fam in tried and f["named"] < KIN_GROW * tried[fam]:
            continue
        got = _with_kind(b, f["family"][0], f["family"][1], _expr(f["path"]), kin_state(b, f))
        if got is None:
            continue
        b, kn = got
        how = ("a finished state: no object it named acted again" if f["terminal"] else
               f"its objects act again after it ({f['again']} of {f['objects']})")
        fams.append(f["family"])
        ev.append(f)
        says.append(f"{f['named']} of the {f['values']} values of {f['path']} in {f['family'][0]} {f['family'][1]} "
                    f"are its objects' keys, " + (f"{f['live']} of them objects under way" if f["on"] == "live" else
                                                  f"{f['before'].get(f['on'], 0)} of them objects {f['on']}")
                    + f" when it came (by chance {f['chance']:.0%} would be: p {f['p']:.2g}): added as {kn} ({how})")
    if not fams:
        return None
    return {"what": "new-kind", "kind": "additive", "text": dump(b), "families": fams, "evidence": ev,
            "why": "kinds of event of its objects it did not read, however rare: " + "; ".join(says)}


def kin_tried(tried: dict, repair: dict) -> dict:
    """A rare kind proposed, said in ``tried`` (kept by the caller): not proposed again until the objects it names
    grow by ``KIN_GROW``."""
    for f in repair.get("evidence") or []:
        tried[f"{f['family'][0]}\x1f{f['family'][1]}"] = f["named"]
    return tried


def renamed(body: dict, h: dict, evs: list[dict], ref: dict, known: set, memo: dict) -> dict | None:
    """A path a kind of event reads, gone from its events, and a new path in its place whose values are the old one's:
    read as ``(old or new)``."""
    took = h.get("_took") or {}
    by: dict = defaultdict(list)
    for e in evs:
        if took.get(e["id"]):
            by[took[e["id"]]].append(_flat(e, memo))
    shape = ref.get("shape") or {}
    vals = ref.get("values") or {}
    # each path read, over the events of every kind of event reading it (a materialization's kinds may be many and small)
    readers: dict = defaultdict(set)
    keyish: set = set()
    for kn, fields in reads(body).items():
        for f, ps in fields.items():
            for p in ps:
                readers[p].add(kn)
                if f in key_fields(body):
                    keyish.add(p)
    found = {}
    for p, kns in sorted(readers.items()):
        rows = [r for kn in sorted(kns) for r in by.get(kn) or []]
        had = set().union(*(set(shape.get(kn) or []) for kn in kns))
        if len(rows) < LEAST or p not in had:
            continue
        now = Counter(q for r in rows for q in r)
        if now[p] >= 0.5 * len(rows):
            continue
        old = set(vals.get(p) or [])
        if p in keyish:
            old |= known
        best = None
        for q in [q for q, k in now.items() if k >= 0.5 * len(rows) and q not in had]:
            xs = [str(x) for r in rows for x in _scalars(r.get(q))]
            if not xs:
                continue
            inside = sum(1 for x in xs if x in old) / len(xs)
            same = Counter(inf.value_shape(x) for x in xs).most_common(1)[0][0] == \
                Counter(inf.value_shape(x) for x in sorted(old)[:500]).most_common(1)[0][0] if old else False
            # (a key's new objects carry new values: its shape is the evidence, and the repair is kept only if it
            # restores the score)
            if inside >= CONTAIN or (same and (inside > 0 or p in keyish)):
                if best is None or (inside, q) > (best[0], best[1]):
                    best = (inside, q)
        if best is not None and _expr(best[1]):
            found[p] = best
    if not found:
        return None
    b = body_of(dump(body))
    said = []
    for p, (inside, q) in sorted(found.items()):
        eo, en = _expr(p), _expr(q)
        if eo is None or en is None:
            continue
        for ev in (b.get("events") or {}).values():
            if not isinstance(ev, dict):
                continue
            for f, x in list(ev.items()):
                if f == "when" or not isinstance(x, str) or eo not in x or en in x:
                    continue
                ev[f] = re.sub(r"(?<![\w.\]])" + re.escape(eo) + r"(?![\w.\[])", f"({eo} or {en})", x)
        said.append(f"{p} -> {q} ({inside:.0%} of its values the old field's)")
    if not said:
        return None
    return {"what": "renamed-field", "kind": "additive", "text": dump(b),
            "why": "a field it reads renamed upstream, found by its values: " + "; ".join(said)}


def new_states(body: dict, kind, h: dict) -> dict | None:
    """A state field's values the materialization does not declare, seen in the window: added to its states."""
    st = (body.get("fields") or {}).get("state")
    if not isinstance(st, dict) or not isinstance(st.get("values"), list):
        return None
    have = {str(v) for v in st["values"]}
    seen = Counter()
    for it in (h.get("_items") or {}).values():
        for r in it.refused:
            m = STATE_REFUSED.search(str(r.get("why") or ""))
            if m:
                seen[m.group(1) or m.group(2)] += 1
        for m_ in it.moves:
            if str(m_.get("to")) not in have and m_.get("to") is not None:
                seen[str(m_["to"])] += 1
    add = [v for v, k in seen.most_common() if k >= 3 and v not in have]
    if not add:
        return None
    b = body_of(dump(body))
    b["fields"]["state"]["values"] = list(st["values"]) + add
    return {"what": "new-state", "kind": "additive", "text": dump(b),
            "why": f"its objects now reach {', '.join(add)}, a state it did not have: added"}


NORMS = [("lower", "str({e}).lower()"),
         ("lower, no separators", "str({e}).lower().replace('-', '').replace(':', '').replace('_', '')")]


def _norm(name: str, x: str) -> str:
    x = str(x).lower()
    if name == "lower":
        return x
    return x.replace("-", "").replace(":", "").replace("_", "")      # ('/' kept: it joins a key's fields)


def key_format(body: dict, h: dict, known: set) -> dict | None:
    """Objects born mid-life under keys of another format, each one of its objects already known once written the
    same way (lower case, its separators dropped): the key read through that normalisation. Breaking (its items'
    ids change): a new version beside the old."""
    keys = key_fields(body)
    mid = h.get("_mid") or []
    if not keys or len(mid) < LEAST:
        return None
    for name, form in NORMS:
        norm_known = {_norm(name, k) for k in known}
        hit = sum(1 for k in mid if _norm(name, k) in norm_known)
        if hit >= 0.8 * len(mid):
            b = body_of(dump(body))
            for ev in (b.get("events") or {}).values():         # (every field of a key of several: one form)
                for kf in keys:
                    if isinstance(ev, dict) and isinstance(ev.get(kf), str) and "each(" not in ev[kf]:
                        e = ev[kf]
                        e = e[4:-1] if e.startswith("str(") and e.endswith(")") else e
                        ev[kf] = form.format(e=e)
            return {"what": "key-format", "kind": "breaking", "text": dump(b), "norm": name,
                    "why": f"{hit} of {len(mid)} objects born mid-life are objects it had, their key written in "
                           f"another format ({name} makes them one): its key read so, a new version (items' ids change)"}
    return None


def repairs(body: dict, kind, h: dict, evs: list[dict], ref: dict, known: set, memo: dict,
            kin: dict | None = None) -> list[dict]:
    """The repairs to try, the cheapest first: the additive ones, then the breaking."""
    out = []
    for fn in (lambda: new_kind(body, h, known, kin, evs, memo), lambda: renamed(body, h, evs, ref, known, memo),
               lambda: new_states(body, kind, h)):
        r = fn()
        if r is not None:
            out.append(r)
    r = key_format(body, h, known)
    if r is not None:
        out.append(r)
    return out


def combined(body: dict, rs: list[dict]) -> dict | None:
    """The additive repairs found together, applied one over the other (each from the text the one before left)."""
    adds = [r for r in rs if r["kind"] == "additive"]
    if len(adds) < 2:
        return None
    text = dump(body)
    whys, whats = [], []
    for r in adds:
        text = dump(_merge(body_of(text), body_of(r["text"]), body))
        whys.append(r["why"])
        whats.append(r["what"])
    return {"what": "+".join(whats), "kind": "additive", "text": text, "why": "; ".join(whys)}


def _merge(cur: dict, new: dict, base: dict) -> dict:
    """``new`` (a repair of ``base``) over ``cur`` (another repair of it): what new changed from base, put on cur."""
    out = body_of(dump(cur))
    if new.get("query") != base.get("query"):
        q_cur, q_base = str(out.get("query") or ""), str(base.get("query") or "")
        add = str(new.get("query") or "")[len(f"({q_base}) or "):] if str(new.get("query") or "").startswith(f"({q_base}) or ") else ""
        out["query"] = f"({q_cur}) or {add}" if add else new.get("query")
    for kn, ev in (new.get("events") or {}).items():
        b = (base.get("events") or {}).get(kn)
        if b is None:
            out.setdefault("events", {})[kn] = ev
            continue
        for f, x in (ev or {}).items():
            if (b or {}).get(f) != x:
                out["events"].setdefault(kn, {})[f] = x
    nf, bf = new.get("fields") or {}, base.get("fields") or {}
    if nf != bf:
        for f, x in nf.items():
            if bf.get(f) != x:
                out.setdefault("fields", {})[f] = x
    return out


# ---------------------------------------------------------------------------------------------------------------
# One window of the loop


def begin(mem: dict, text: str, kind, evs: list[dict]) -> None:
    """The materialization's reference, from the events it was written on (its level's: what it reads, the kinds its
    objects are born by, its objects' keys)."""
    memo: dict = {}
    mem["ref"] = profile(body_of(text), kind, evs, memo)
    mem["keys"] = list(mem["ref"]["keys"])
    # its level: its score on those events (fitness as written; what it reads, it carried), not the first windows'
    # (which may already be after a change)
    h = health(body_of(text), kind, evs, mem["ref"], set(), memo)
    w = Watch(mem.get("watch"))
    w.s["level"] = h["score"]
    mem["watch"] = w.s
    mem.pop("kin", None)
    kin_see(mem, kind, evs)                         # (a rare kind's evidence from the sample it was written on)


def step(mem: dict, text: str, compile_, evs: list[dict], t: int, try_breaking: bool = True) -> dict:
    """One window of one written materialization: re-scored, watched, and when drifting the cheapest repair that restores
    its score on this window (each tried on it, compiled; additive first, then breaking). ``mem``: its memory (a
    plain dict, kept between windows: its reference profile, the keys of its objects, its watch). Returns
    ``{"health", "event": drift|healed|None, "repair": None | {what, kind, text, why, before, after}}``; the caller
    writes a repair (through the judge) and calls ``adopt`` with it once written."""
    kind = compile_(text)
    body = body_of(text)
    memo: dict = {}
    if kind is None:
        return {"health": None, "event": None, "repair": None}
    fresh = "ref" not in mem
    if fresh:
        begin(mem, text, kind, evs)
    known = set(mem.get("keys") or [])
    h = health(body, kind, evs, mem["ref"], known, memo)
    if not fresh:
        kin_see(mem, kind, evs)
    w = Watch(mem.get("watch"))
    ev = w.see(t, h["score"])
    out = {"health": {k: v for k, v in h.items() if not k.startswith("_")}, "event": ev, "repair": None}
    if w.may_repair(t) and h["score"] < (w.s["level"] or 1.0) - SLACK:
        out["repair"] = search(body, kind, h, evs, mem["ref"], known, memo, compile_, w.s["level"] or 1.0,
                               try_breaking, out, mem.get("kin"))
    mem["watch"] = w.s
    mem["keys"] = (list(known) + [str(k) for k in h["_items"] if str(k) not in known])[-KEEP:]
    return out


def search(body: dict, kind, h: dict, evs: list[dict], ref: dict, known: set, memo: dict, compile_, level: float,
           try_breaking: bool = True, out: dict | None = None, kin: dict | None = None) -> dict | None:
    """The cheapest repair that restores a materialization's score on one window (``h``: its health there): each candidate
    repair compiled and re-scored, additive first (several together as one), then breaking; the best one that raises
    the score by the slack or more, or None. What was tried is said in ``out["tried"]``."""
    out = {} if out is None else out
    rs = repairs(body, kind, h, evs, ref, known, memo, kin)
    both = combined(body, rs)
    best = None
    for group in (([both] if both else []) + [r for r in rs if r["kind"] == "additive"],
                  [r for r in rs if r["kind"] == "breaking"] if try_breaking else []):
        if best is not None and best["after"] >= level - SLACK:
            break                                  # an additive one restores it: nothing breaking
        for r in group:
            k2 = compile_(r["text"])
            out.setdefault("tried", []).append({"what": r["what"], "kind": r["kind"], "compiles": k2 is not None})
            if k2 is None:
                continue
            kn2 = {_norm(r["norm"], k) for k in known} if r.get("norm") else known
            h2 = health(body_of(r["text"]), k2, evs, ref, kn2, {})
            out["tried"][-1]["after"] = h2["score"]
            if h2["score"] >= h["score"] + SLACK and (best is None or h2["score"] > best["after"] + SLACK):
                best = {**r, "before": h["score"], "after": h2["score"]}
    return best


# ---------------------------------------------------------------------------------------------------------------
# The same loop with its detection in the model (modelling2's template): the sensor scores, a drift: goal decides


def scored(mem: dict, text: str, compile_, evs: list[dict], t: int) -> dict | None:
    """One window of one written materialization scored, with no detection of its own (the sensor of modelling2's
    materialization-shortfall: the goal materializations-hold's ``drift:`` CUSUM decides when it has drifted). Its level (its
    score when written) follows it slowly while it is not drifting (``mem["watch"]["mode"]``, set by the healer); its
    windows at the level in a row counted (``good``: back after ``SETTLE``). Kept in ``mem``: ``last`` (``t``, score,
    level, shortfall, parts), ``win_new`` (the keys first seen in this window, so the healer scores it as the sensor
    did). Returns its health on the window, or None when its text does not compile."""
    kind = compile_(text)
    if kind is None:
        return None
    fresh = "ref" not in mem
    if fresh:
        begin(mem, text, kind, evs)
    keys = [str(k) for k in mem.get("keys") or []]
    known = set(keys)
    h = health(body_of(text), kind, evs, mem["ref"], known, {})
    if not fresh:
        kin_see(mem, kind, evs)
    w = Watch(mem.get("watch")).s
    if w["level"] is None:
        w["level"] = h["score"]
    level = w["level"]
    ok = h["score"] >= level - SLACK
    w["n"] += 1
    w["series"] = (w["series"] + [round(h["score"], 4)])[-200:]
    w["good"] = w["good"] + 1 if ok else 0
    if ok and w["mode"] != "drifting":            # the level follows a materialization that holds, slowly
        w["level"] = 0.9 * level + 0.1 * h["score"]
    new = [str(k) for k in h["_items"] if str(k) not in known]
    mem["watch"] = w
    mem["keys"] = (keys + new)[-KEEP:]
    mem["win_new"] = new
    mem["last"] = {"t": t, "score": h["score"], "level": round(level, 4), "shortfall": round(level - h["score"], 4),
                   "parts": h["parts"]}
    return h


def repair_of(mem: dict, text: str, compile_, evs: list[dict], t: int, try_breaking: bool = True) -> dict:
    """The healer's look at one drifting materialization's newest window (``evs``, as the sensor scored it): its health
    there and, unless it was repaired within ``COOLDOWN`` windows, the cheapest repair that restores it (``search``).
    Returns ``{"health", "repair", "tried"}``."""
    kind = compile_(text)
    if kind is None or "ref" not in mem:
        return {"health": None, "repair": None}
    known = set(str(k) for k in mem.get("keys") or []) - set(mem.get("win_new") or [])
    memo: dict = {}
    body = body_of(text)
    h = health(body, kind, evs, mem["ref"], known, memo)
    w = Watch(mem.get("watch"))
    out = {"health": {k: v for k, v in h.items() if not k.startswith("_")}, "repair": None}
    level = w.s["level"] or 1.0
    if (w.s["repaired"] is None or t - w.s["repaired"] >= COOLDOWN) and h["score"] < level - SLACK:
        out["repair"] = search(body, kind, h, evs, mem["ref"], known, memo, compile_, level, try_breaking, out,
                               mem.get("kin"))
    return out


def adopt(mem: dict, t: int, repair: dict, text: str, compile_, evs: list[dict]) -> None:
    """A repair written: the watch told (its cooldown starts), and, for a breaking one (its items' ids changed), the
    reference profile and the objects' keys made again from the window under the new version."""
    w = Watch(mem.get("watch"))
    w.repaired(t, repair)
    mem["watch"] = w.s
    for fam in repair.get("families") or []:        # (a family it reads now: no longer one it lacks)
        if mem.get("kin"):
            mem["kin"]["fams"].pop(f"{fam[0]}\x1f{fam[1]}", None)
    if repair.get("kind") == "breaking":
        kind = compile_(text)
        old = {_norm(repair["norm"], k) for k in mem.get("keys") or []} if repair.get("norm") else set()
        if kind is not None:
            ref = profile(body_of(text), kind, evs, {})
            mem["keys"] = sorted(old | set(ref["keys"]))[-KEEP:]
            mem["ref"]["keys"] = []
