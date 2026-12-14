"""What a reader is meant to take away from a candidate panel: its TAKEAWAYS (docs/solver/TAKEAWAYS.md), generated
from the candidate's model query and the data its answer actually holds, outside the solver (docs/solver/MODEL.md §2:
the generator's layer). The owner (2026-12-06): cognitive load is "what we expect the user to understand ... estimate
what the user should take away from it based on the query and the actual data being rendered".

A takeaway is a proposition about the model, made true by the data:

- ``kind``: one of the generator's answer kinds (generator.KINDS): value, state, trend (a change: rising, falling, a
  step, a peak), comparison (the largest, an outlier), distribution (spread, most common), structure (a loop, a
  chain), sequence (the latest, a burst);
- ``says``: a short statement made from the data, for explain only (never drawn: the page draws the data);
- ``truth``: whether the data makes it true (only true ones are emitted today; the field is kept so a question
  answered "no" can be carried);
- ``rests_on``: the DATA it rests on, as references independent of the rendering (``row:3:state``, ``series:1:line``,
  ``node:<id>``, ``event:0``, ``count``); ``elements_for`` turns them into a rendering's element ids (the ids of
  lib/layout/elements: ``row3/c1``, ``tile0/number``, ``pane0/line1``, ``node:<id>``);
- ``about``: the model parts it is about (``goal.x``, ``stock.y``; a part's kind its ROLE);
- ``importance`` = ``base`` (by kind, and by the role of what it is about: a goal or a loop above a stock or a flow
  above a block or a materialization above raw records) + ``surprise`` (off, warning, a change large against the window's
  own variation, a step, a peak, an outlier, something new, the part the page is about); ``why`` lists each term;
- ``key``: its redundancy key (two panels conveying the same proposition share it);
- ``content``: what it is drawn from (``identifier`` for a list of ids and nothing more: CONTENT AWARENESS, a column of
  ids conveys little on its own, so it is never rated for its cell count).

``conveys(takeaway, rendering, w, h, chars)``: whether a rendering (generator.renderings) drawn at grid span ``w`` and
``h`` px tall shows every element the takeaway rests on, visible in its box and legible, and conveys its kind
(``conv[kind]`` at least CONV_MIN). The elements are PREDICTED in Python from the vocabulary's skeleton (vocabulary.py:
the same boxes lib/layout/elements/predict.ts builds on), with predict.ts's ids, so no browser or node is needed.

Pure, standard library only. The numbers in RULES are a proposal for the owner's review (invariant 14: few general
rules, reviewed like the solver's)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
from functools import lru_cache

from . import catalogue as cat
from . import vocabulary as v
from .characteristics import LEVEL, STATE_COLUMNS, _level_of, characteristics

# ---- the rule set (docs/solver/TAKEAWAYS.md §3): every number here is a proposal

KIND_BASE = {"state": 2.0, "value": 1.5, "trend": 1.5, "structure": 1.5, "comparison": 1.0, "distribution": 1.0,
             "sequence": 0.5}
# the role of what a takeaway is about: a goal (its value against its setpoint) and a loop first; the dynamics' parts;
# the agents and materializations; raw records (items, runs, events) and lists of ids last
ROLE_BASE = {"goal": 4.0, "loop": 4.0, "stock": 2.5, "flow": 2.5, "auxiliary": 2.0, "budget": 2.0, "parameter": 1.0,
             "sensor": 1.5, "controller": 1.5, "valve": 1.5, "block": 1.5, "materialization": 1.5, "system": 1.5,
             "daemon": 1.0, "decision": 2.0, "item": 0.5, "run": 0.5, "event": 0.5, "record": 0.5, "": 1.0}
SURPRISE = {"off": 6.0, "warning": 3.0, "change": 3.0, "step": 2.0, "peak": 1.0, "outlier": 2.0, "new": 1.0}
# relevance to the page's subject is graph distance (the owner, 2026-12-06): a takeaway about the subject itself adds
# RELEVANCE, one a step away half that, two steps a quarter, ... none past RELEVANCE_STEPS
RELEVANCE, RELEVANCE_STEPS = 1.0, 3
CONV_MIN = 0.5            # a rendering conveys a kind when the generator's conv[kind] is at least this
MAX_ROWS_NAMED = 3        # off rows named one by one; the rest only in the count of them
CHANGE_Z = 3.0            # a change is large when it is this many times the window's own step-to-step variation
OUTLIER_Z = 3.5           # an outlier: this many robust deviations (MAD) from its peers' median
NEW_SHARE = 0.1           # new: first seen in the last tenth of the time the answer spans
EXISTENCE = 0.1           # a list's bare size ("7 parts", "40 events"): near zero (the owner's decision, 2026-12-07)

KINDS = ("value", "state", "trend", "comparison", "distribution", "structure", "sequence")
PART_KINDS = ("goal", "stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block",
              "materialization", "budget", "daemon", "system", "loop")
# a query's last noun says what its rows are (the model query's sources, docs/bible/proposals/model-query.md)
NOUNS = {"goals": "goal", "blocks": "block", "stocks": "stock", "flows": "flow", "auxiliaries": "auxiliary",
         "materializations": "materialization", "systems": "system", "budgets": "budget", "feedback": "loop", "loops": "loop",
         "items": "item", "runs": "run", "events": "event", "inbox": "decision", "costs": "record", "parts": "",
         "daemons": "daemon", "parameters": "parameter",
         # (the expand steps whose rows are records, not parts: a block's episodes are episodes, never "48 blocks new")
         "episodes": "episode", "sessions": "session", "moved": "move", "changes": "change", "turns": "turn",
         "compared": "comparison", "happened": "event", "crossings": "crossing", "alarms": "alarm", "steps": "step",
         "made": "item", "queue": "item", "decisions": "decision", "proposals": "decision"}
for _r in ("episode", "session", "move", "change", "turn", "comparison", "crossing", "alarm", "step"):
    ROLE_BASE.setdefault(_r, ROLE_BASE["record"])        # (raw records, as items, runs and events are)
ID_NAMES = {"id", "item", "session", "seq", "uid", "uuid", "key", "arn", "hash", "sha", "run", "lease", "causedby"}
_IDISH = re.compile(r"^[0-9a-f]{8,}$|^[0-9a-f-]{32,}$|^\d+$|^[^\s]*[./:#][^\s]*$", re.I)


# ---- the model graph and the page's subject

def _parts(context: dict) -> dict:
    """The model's parts, id -> kind, from ``context["graph"]`` (a modelquery.graph.ModelGraph, or
    ``{"nodes": {id: kind or {kind}}}``, or a list of ids)."""
    g = (context or {}).get("graph")
    if g is None:
        return {}
    nodes = getattr(g, "nodes", None)
    if nodes is None and isinstance(g, dict):
        nodes = g.get("nodes")
    if isinstance(nodes, list):
        return {str(n): str(n).split(".", 1)[0] for n in nodes}
    out = {}
    for nid, n in (nodes or {}).items():
        k = getattr(n, "kind", None) or (n.get("kind") if isinstance(n, dict) else n)
        out[str(nid)] = str(k or str(nid).split(".", 1)[0])
    return out


def _subject(context: dict) -> set:
    """The parts the page is about: ``context["subject"]``, else the parts the base query names (``goal.x``, or a
    bare name a part has)."""
    s = (context or {}).get("subject")
    if s:
        return {str(x) for x in s}
    base = str((context or {}).get("base") or "")
    parts = _parts(context)
    got = set(re.findall(r"\b(?:%s)\.[\w-]+" % "|".join(PART_KINDS), base))
    head = base.split("|", 1)[0]
    for word in re.findall(r"[\w-]+", head):
        got |= {p for p in parts if p.split(".", 1)[-1] == word and parts[p] != "system"}
    return got


def _edges(context: dict) -> list:
    """The model graph's edges as (source, target): a ModelGraph's, or ``{"edges": [[a, b, ...] or {source,
    target}]}``."""
    g = (context or {}).get("graph")
    es = getattr(g, "edges", None)
    if es is None and isinstance(g, dict):
        es = g.get("edges")
    out = []
    for e in es or []:
        if isinstance(e, (list, tuple)) and len(e) >= 2:
            out.append((str(e[0]), str(e[1])))
        elif isinstance(e, dict):
            out.append((str(e.get("source")), str(e.get("target"))))
        elif hasattr(e, "source"):
            out.append((str(e.source), str(e.target)))
    return out


def distances(context: dict) -> dict:
    """Each model part's distance from the page's subject (``_subject``), over the model graph's edges either way:
    0 for the subject's own parts, None (absent) for parts it does not reach within RELEVANCE_STEPS."""
    subject = _subject(context)
    near = {p: 0 for p in subject}
    adj: dict = {}
    for a, b in _edges(context):
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    frontier = list(subject)
    for d in range(1, RELEVANCE_STEPS + 1):
        nxt = []
        for p in frontier:
            for q in adj.get(p, ()):
                if q not in near:
                    near[q] = d
                    nxt.append(q)
        frontier = nxt
    return near


MEASURED = ("stock", "flow", "auxiliary", "budget", "goal", "materialization")   # what a sensor's reading may be the quantity of


def _part_of(name, role: str, parts: dict) -> tuple[str, str]:
    """A row's or series' part id and role: an id that is already a part's (``goal.x``), the role the query says
    with the name (``goal`` + ``x``), or a part of that name in the graph. A sensor's reading named PART.READING
    (``sensor.routed-tickets.main``) where PART is a part the sensor can measure is that part's quantity: the same
    proposition as the part's value wherever else it is drawn ("routed-tickets is 1,733" from the stock's line and
    from its sensor's), so it is keyed as the part."""
    pid, prole = _part_of_named(name, role, parts)
    if prole == "sensor" and parts:
        name_ = pid.split(".", 1)[1] if pid.startswith("sensor.") else pid
        if "." in name_:
            head = name_.split(".", 1)[0]
            for k in MEASURED:
                if f"{k}.{head}" in parts:
                    return f"{k}.{head}", k
    return pid, prole


def _wire_keys(nodes: list, edges: list, parts: dict) -> set:
    """The wires a drawing draws, each the same in every drawing of it: a wire into or out of a block by that block and
    its signal (a fragment's terminal stands for the far end it cuts), any other by its two ends."""
    have = {str(x.get("id")) for x in nodes}
    out = set()
    for e in edges:
        a_, b_ = str(e.get("source", e.get("from"))), str(e.get("target", e.get("to")))
        if a_ not in have or b_ not in have:
            continue
        sig = e.get("signal") if isinstance(e.get("signal"), dict) else {}
        sym = "_".join(str(sig.get(k)) for k in ("sym", "sub") if sig.get(k) not in (None, ""))
        # (a signal by each end it enters or leaves that the drawing draws whole; a terminal is a cut, standing for
        # the far end, so a wire is keyed by its drawn ends only: a fragment's wires are the whole diagram's)
        ends = [f"in:{_wire_end(b_, parts)}:{sym}" for i in (b_,) if sym and not i.startswith("term:")] + \
            [f"out:{_wire_end(a_, parts)}:{sym}" for i in (a_,) if sym and not i.startswith("term:")]
        out |= set(ends) or {f"{_wire_end(a_, parts)}>{_wire_end(b_, parts)}:{sym}"}
    return out


def _wire_end(i: str, parts: dict) -> str:
    """A wire's end as the same thing in every drawing: a fragment's terminal (term:in:X, term:out:X) is X, a block
    (blk:X) the block, a drawn part (stock:X) the part."""
    for p in ("term:in:", "term:out:"):
        if i.startswith(p):
            i = i[len(p):]
    if i.startswith("blk:"):
        return f"block.{i[4:]}"
    pid, _ = _node_part(i, parts)
    return pid


def _node_part(i: str, parts: dict, kind: str = "") -> tuple[str, str]:
    """A drawn node's part: a drawing names its nodes KIND:NAME (``stock:routed-tickets``; an auxiliary drawn as a
    stock, ``stock:router-spend`` of kind auxiliary), the part ``stock.routed-tickets`` (``auxiliary.router-spend``),
    so a part drawn is the same subject as its row and its line."""
    head, _, name = str(i).partition(":")
    if name and ":" not in name and head in PART_KINDS:
        for k in dict.fromkeys((head, kind) + PART_KINDS):
            if k in PART_KINDS and f"{k}.{name}" in parts:
                return f"{k}.{name}", parts.get(f"{k}.{name}", k)
        k = kind if head == "stock" and kind == "auxiliary" else head
        return f"{k}.{name}", k
    return _part_of(i, "", parts)


def _part_of_named(name, role: str, parts: dict) -> tuple[str, str]:
    s = str(name if name is not None else "")
    if s.startswith("blk:"):                    # (a block as the control view draws it: blockdiagram's own id for it)
        s = f"block.{s[4:]}"
    head = s.split(".", 1)[0]
    if "." in s and (head in PART_KINDS or s in parts):
        return s, parts.get(s, head)
    if role in PART_KINDS:
        return f"{role}.{s}", role
    if parts:
        for k in PART_KINDS:
            if f"{k}.{s}" in parts:
                return f"{k}.{s}", k
        # (a reading of a part, PART.READING (routed-tickets.main): the part's own quantity, so the same key as the
        # part's value wherever else it is drawn: one proposition, not three)
        if "." in s:
            for k in PART_KINDS:
                if f"{k}.{head}" in parts:
                    return f"{k}.{head}", k
    return (f"{role}:{s}" if role else s), role


def _role_of_query(query: str) -> str:
    """What the rows of a query's answer are, from its last step that names a source."""
    steps = [x.strip() for x in str(query or "").split("|")]
    role = ""
    for st in steps:
        w = st.split(" ", 1)[0] if st else ""
        if w in NOUNS:
            role = NOUNS[w]
        elif st.startswith("$") and not role:
            role = ""
    return role


# ---- the takeaway record

def _imp(kind: str, role: str, surprise: dict, content: str = "") -> tuple[float, float, float, list]:
    if content == "existence":
        # (that a list has N rows, that these parts exist: no value, state or change of any of them, so worth next to
        # nothing whatever it is about or how near the subject (the owner, 2026-12-07, deciding option (c): a table of
        # dashes beat the filtered table of the notable rows by the importance of its bare count))
        return EXISTENCE, EXISTENCE, 0.0, [["existence", EXISTENCE]]
    base = KIND_BASE[kind] + ROLE_BASE.get(role, 1.0)
    if content == "upkeep":
        # (ergostat's own upkeep of the model (a node the answer marks upkeep: modelling, its goals and loops) drawn on
        # the system's page: not the system's work, so a raw record's worth, its surprise (a stuck upkeep goal) halved:
        # the page's lead is the system's; the upkeep has its own page)
        base = KIND_BASE[kind] * 0.5 + ROLE_BASE["record"]
        surprise = {k: x / 2 for k, x in surprise.items() if k != "relevance"}
    elif content in ("identifier", "absence"):
        # (a list of ids says what exists, nothing of its value, state or change; an absence, "nothing is off", "it
        # held steady", is worth little (the owner, 2026-12-06): both half their kind's base, a raw record's role)
        base = KIND_BASE[kind] * 0.5 + ROLE_BASE["record"]
    s = sum(surprise.values())
    why = [["kind " + kind, KIND_BASE[kind]], ["role " + (role or "unknown"), round(base - KIND_BASE[kind], 2)]]
    why += [[k, round(x, 2)] for k, x in surprise.items() if x]
    return round(base + s, 2), round(base, 2), round(s, 2), why


class _Out:
    def __init__(self, cid: str, subject: set, near: dict | None = None):
        self.cid, self.subject, self.items = cid, subject, []
        self.near = near if near is not None else {p: 0 for p in subject}

    def add(self, kind: str, says: str, rests_on: list, about: list, role: str, key: str,
            surprise: dict | None = None, content: str = "", truth: bool = True, **more) -> dict:
        sur = {k: x for k, x in (surprise or {}).items() if x}
        ds = [self.near[a] for a in about if a in self.near]
        dist = min(ds) if ds else None
        if dist is not None and dist <= RELEVANCE_STEPS:
            sur["relevance"] = RELEVANCE / 2 ** dist
        imp, base, s, why = _imp(kind, role, sur, content)
        t = {"id": f"{self.cid}/{kind}/{len(self.items)}", "candidate": self.cid, "kind": kind, "says": says,
             "truth": truth, "rests_on": [str(r) for r in rests_on], "about": [str(a) for a in about],
             "role": role, "importance": imp, "base": base, "surprise": s, "why": why, "key": key,
             "content": content or "data", "distance": dist, **more}
        self.items.append(t)
        return t


# ---- small statistics

def _blank(x) -> bool:
    """A cell that holds no value: none, empty, a dash, an empty list or map."""
    return x is None or (isinstance(x, (list, tuple, dict)) and not x) or (
        isinstance(x, str) and x.strip() in ("", "-", "–", "—", "[]", "{}"))


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)) and math.isfinite(x):
        return float(x)
    return None


def _fmt(x) -> str:
    if x is None:
        return "-"
    if isinstance(x, float):
        return f"{x:.3g}" if abs(x) < 1e4 else f"{x:.0f}"
    return str(x)


def _mad(xs: list) -> float:
    if len(xs) < 2:
        return 0.0
    m = statistics.median(xs)
    return statistics.median([abs(x - m) for x in xs]) * 1.4826


def _change(xs: list) -> dict:
    """A series' change over its window, against its own step-to-step variation: its direction (rising, falling,
    steady), the size of the change in units of that variation (z), its largest step and its peak."""
    n = len(xs)
    lo, hi = min(xs), max(xs)
    rng = hi - lo
    if n < 3 or rng == 0:
        return {"dir": "steady", "z": 0.0, "delta": 0.0, "step": None, "peak": None}
    k = max(1, n // 10)
    delta = sum(xs[-k:]) / k - sum(xs[:k]) / k
    diffs = [b - a for a, b in zip(xs, xs[1:])]
    noise = _mad(diffs) or statistics.pstdev(diffs) or rng / n
    z = abs(delta) / (noise * math.sqrt(k) + 1e-12)
    d = "rising" if delta > 0 and abs(delta) >= 0.25 * rng else "falling" if delta < 0 and abs(delta) >= 0.25 * rng \
        else "steady"
    big = max(range(len(diffs)), key=lambda i: abs(diffs[i]))
    step = big + 1 if abs(diffs[big]) >= 0.5 * rng and abs(diffs[big]) >= 5 * (noise or 1e-12) else None
    # (a step holds: the level after it stays apart from the level before; a spike that falls back (0, 4, 0: "ecs-feed
    # stepped" of a feed quiet but for two blips) is a peak, not a step)
    if step is not None and abs(statistics.median(xs[step:]) - statistics.median(xs[:step])) < 0.5 * abs(diffs[big]):
        step = None
    top = max(range(n), key=lambda i: xs[i])
    rest = [x for i, x in enumerate(xs) if i != top]
    peak = top if 0 < top < n - k and xs[top] - statistics.median(rest) >= 3 * (_mad(rest) or noise or 1e-12) \
        and step is None else None
    return {"dir": d, "z": round(z, 2), "delta": delta, "step": step, "peak": peak}


def _outlier(vals: list) -> int | None:
    """The index of the one value far from its peers' median (OUTLIER_Z robust deviations), if exactly one is."""
    xs = [x for x in vals if x is not None]
    if len(xs) < 4:
        return None
    m, d = statistics.median(xs), _mad(xs)
    if d == 0:
        far = [i for i, x in enumerate(vals) if x is not None and x != m]
        return far[0] if len(far) == 1 else None
    far = [i for i, x in enumerate(vals) if x is not None and abs(x - m) / d >= OUTLIER_Z]
    return far[0] if len(far) == 1 else None


# ---- tables: what each column is

def _column_kinds(cols: list, rows: list) -> dict:
    """Each column's part in a proposition: ``id`` (says which, nothing more), ``state``, ``measure``, ``time``,
    ``dim`` (a few distinct words), ``series`` (a sparkline cell), ``text``."""
    out = {}
    n = len(rows)
    for i, c in enumerate(cols):
        name, typ, role = str(c.get("name")), str(c.get("type") or ""), str(c.get("role") or "")
        vals = [r[i] for r in rows if i < len(r) and r[i] not in (None, "")]
        distinct = len({str(x) for x in vals})
        if typ == "series":
            out[name] = "series"
        elif name in STATE_COLUMNS and not (vals and all(_num(x) is not None for x in vals)):
            out[name] = "state"                  # (a word; a column of numbers named level is a stock's quantity)
        elif typ == "time":
            out[name] = "time"
        elif name.lower() in ID_NAMES or role == "link" and name not in ("name",):
            out[name] = "id"
        elif typ in cat.NUMERIC and role != "dim":
            ints = [x for x in (_num(y) for y in vals) if x is not None]
            seq = (len(ints) == n and n >= 3 and distinct == n and all(x == int(x) for x in ints)
                   and all(abs(b - a) == 1 for a, b in zip(ints, ints[1:])))
            out[name] = "id" if seq else "measure"
        elif vals and distinct == len(vals) and len(vals) >= 3 and all(_IDISH.match(str(x)) for x in vals):
            out[name] = "id"
        elif any(isinstance(x, (list, dict)) for x in vals):
            out[name] = "text"                   # (a cell of a list is several words, not one category of a few:
            #  "most goals' blocks is ['route-ticket', 'route-ticket-rule', 'router-gate']" was a takeaway of 5)
        elif role in ("dim", "lane", "category") or (vals and distinct <= max(2, n // 3)):
            out[name] = "dim"
        else:
            out[name] = "text"
    return out


def _key_column(cols: list, kinds: dict, rows: list | None = None) -> str | None:
    """The column that names a row: name, title or label; else the first word column, when its words tell the rows
    apart; else the id (a word every row shares names none of them: the program blocks' table said "most recorded:
    program" of lb-feed, its rung's word, 2026-12-07); else a word column that varies, the first word column."""
    names = [str(c.get("name")) for c in cols]

    def unique(n):                                   # (a name two rows share names neither: general.tsx keyColumns)
        j = names.index(n)
        vals = [str(r[j]) for r in rows or [] if isinstance(r, list) and j < len(r)]
        return len(set(vals)) == len(vals)
    for want in ("name", "title", "label"):
        if want in names and unique(want):
            return want
    words = [n for n in names if kinds.get(n) in ("text", "dim")]
    idc = next((n for n in names if kinds[n] == "id"), None)
    # (a first column of the parts' ids names each row, and it is the column a narrow table keeps first (general.tsx
    #  keyColumns: name or title, else the first): the progress table said "<= 40 is stuck" of its setpoint column)
    if rows and idc and names and idc == names[0] and words and all(
            isinstance(r, list) and r and "." in str(r[0]) for r in rows):
        return idc
    if rows and len(rows) > 1 and words:
        def apart(n):
            j = names.index(n)
            return len({str(r[j]) if isinstance(r, list) and j < len(r) else None for r in rows}) > 1
        if not apart(words[0]):
            return idc or next((n for n in words if apart(n)), words[0])
    return next(iter(words), idc or (names[0] if names else None))


@lru_cache(maxsize=512)
def _selects_unwired(query: str) -> bool:
    """Whether a query keeps only parts wired to nothing (``where unwired``, ``blocks unwired``), its rows still parts:
    no converting step after the word."""
    try:
        from ..modelquery.parse import EXPAND, parse
        steps = parse(query).steps
    except Exception:                                # (a query the language cannot read: says nothing of the sort)
        return False
    held = False
    for st in steps:
        if st.name in EXPAND or st.name == "aggregate":
            held = False
        quals = [*(st.args.get("quals") or ()), *((st.args.get("nouns") or {}).get("quals") or ())]
        if any(q.values == ("unwired",) and not q.neg for q in quals):
            held = True
        if st.name == "where" and _holds_unwired(st.args.get("where")):
            held = True
    return held


def _holds_unwired(c) -> bool:
    """A where condition every row it keeps is unwired by: the test itself, or one side of an ``and`` that is."""
    if c is None:
        return False
    if c.op == "and":
        return any(_holds_unwired(x) for x in c.args)
    return c.op == "test" and c.prop == "unwired"


def _table(o: _Out, a: dict, query: str, parts: dict, span: tuple):
    cols = [c if isinstance(c, dict) else {"name": str(c)} for c in a.get("columns") or []]
    rows = [r for r in a.get("rows") or [] if isinstance(r, (list, tuple))]
    if not rows:
        return
    names = [str(c.get("name")) for c in cols]
    kinds = _column_kinds(cols, rows)
    role = _role_of_query(query)
    key = _key_column(cols, kinds, rows)
    ki = names.index(key) if key in names else 0
    idcol = next((n for n in names if n == "id" or kinds[n] == "id"), None)

    def part(r):
        name = r[names.index(idcol)] if idcol and "." in str(r[names.index(idcol)]) else r[ki]
        return _part_of(name, role, parts)

    def cell(r, c):
        j = names.index(c)
        return r[j] if j < len(r) else None

    row_parts = [part(r) for r in rows]
    # (what the table's propositions are about: these rows, by what they are, never the query that asked them: the
    # same scopes asked by two queries are one table's facts, said once, not "most elements: router-budget" thrice)
    over = "rows:" + hashlib.sha1(json.dumps(sorted(str(r[ki]) for r in rows)).encode()).hexdigest()[:12]
    roles = {rp[1] for rp in row_parts}
    row_role = roles.pop() if len(roles) == 1 else role
    total = a.get("total") if isinstance(a.get("total"), int) else len(rows)
    def varies(n):                   # (a column of one word for every row says nothing a row tells apart)
        return len({str(cell(r, n)) for r in rows}) > 1 or any(_level_of(n, cell(r, n)) for r in rows)

    informative = [n for n in names if kinds[n] in ("measure", "series") or
                   kinds[n] in ("state", "dim") and n != key and varies(n)]
    content = "" if informative else "identifier"
    noun = row_role or "row"
    o.add("value", f"{total} {noun}s" + (f" ({len(rows)} shown)" if total > len(rows) else ""), ["count"],
          [], "record", f"value:{over}:count", content="existence", total=total, shown=len(rows))
    # (a count is about the list, not any one part in it: it takes the list's role, a raw record's)

    # (rows the query selected as wired to nothing (the language's word unwired, select.wired): each row's part says
    # what a drawing of it alone says, the same proposition, so a list of them holds what those drawings hold)
    if _selects_unwired(query):
        for i, (pid, prole) in enumerate(row_parts):
            if (prole or "") in PART_KINDS:
                o.add("state", f"{rows[i][ki]} is wired to nothing in the model", [f"row:{i}:{key}"], [pid], prole,
                      f"state:{pid}:unwired", {"warning": SURPRISE["warning"] / 2}, level="warning", unexplained=True)

    # state: off and warning rows (a part named; raw records counted), else all fine
    for sc in [n for n in names if kinds[n] == "state"]:
        if all(cell(r, sc) in (None, "") for r in rows):
            continue                                 # (a column of no state says none: "all 20 items None" was a takeaway)
        # (what the engine's status says of a row's item (an open fault: off) is that row's level, whatever word its
        # state column says: a fact given by the caller, context ``status``)
        said = (getattr(o, "context", None) or {}).get("status") or {}
        lv = [said.get(str(cell(r, idcol))) if idcol and said.get(str(cell(r, idcol))) else _level_of(sc, cell(r, sc))
              for r in rows]
        offs = [i for i, x in enumerate(lv) if x == "off"]
        warns = [i for i, x in enumerate(lv) if x == "warning"]
        # (rows that are the model's parts, of one kind or several (a goal, three stocks, three flows): each off one
        # named as that part, the count of them saying nothing more when it is one)
        part_rows = ROLE_BASE.get(row_role, 1.0) >= ROLE_BASE["block"] or (
            bool(row_parts) and all((rp or "") in PART_KINDS for _, rp in row_parts))
        for level, idx in (("off", offs), ("warning", warns)):
            # (a row that is a part of the model, by its own id, is named as that part whatever the table's rows are:
            # "goal.unsolved-held is stuck" is the same proposition the loop's drawing says)
            named = idx if part_rows else [i for i in idx if (row_parts[i][1] or "") in PART_KINDS
                                            or (idcol and str(cell(rows[i], idcol)) in said)]
            if named:
                for i in named[:MAX_ROWS_NAMED]:
                    pid = row_parts[i][0]
                    o.add("state", f"{rows[i][ki]} is {cell(rows[i], sc)}", [f"row:{i}:{sc}", f"row:{i}:{key}"],
                          [pid], row_parts[i][1] or row_role, f"state:{pid}:{level}", {level: SURPRISE[level]},
                          level=level)
            if len(idx) >= 2 or (idx and not part_rows and len(named) < len(idx)):
                share = len(idx) / len(rows)
                # (parts' rows are each named above: the count of them adds half; raw records, by their share)
                sur = SURPRISE[level] / 2 if part_rows else SURPRISE[level] * (0.5 + 0.5 * min(1.0, 2 * share))
                o.add("state", f"{len(idx)} of {len(rows)} {noun}s {level}",
                      [f"row:{i}:{sc}" for i in idx], [row_parts[i][0] for i in idx if part_rows], row_role,
                      f"state:{over}:{sc}:{level}", {level: sur}, level=level, count=len(idx))
        if not offs and not warns:
            words = sorted({str(cell(r, sc)) for r in rows})
            says = (f"all {len(rows)} {noun}s {words[0]}" if len(words) == 1 else
                    f"none of {len(rows)} {noun}s off")
            o.add("state", says, [f"row:{i}:{sc}" for i in range(len(rows))],
                  [p for p, _ in row_parts] if part_rows else [], row_role,
                  f"state:{over}:{sc}:fine", level="fine", content="absence")

    # a count whose column says an off word (failed, failing, stuck: characteristics.LEVEL), above 0: that many off
    for mc in [n for n in names if kinds[n] == "measure"]:
        word = next((w for w in re.findall(r"[a-z]+", mc.lower()) if LEVEL.get(w) == "off"), None)
        if not word:
            continue
        for i, r in enumerate(rows):
            x = _num(cell(r, mc))
            if x and x > 0 and i < MAX_ROWS_NAMED:
                # (a value that says a state: the generator's `present` sees no state column here, so it is a value)
                o.add("value", f"{r[ki]}: {_fmt(x)} {mc}", [f"row:{i}:{mc}", f"row:{i}:{key}"], [row_parts[i][0]],
                      row_parts[i][1] or row_role, f"value:{row_parts[i][0]}:{mc}", {"off": SURPRISE["off"] / 2},
                      level="off")

    # a goal's value against what it keeps (its setpoint): its reading's column, `value` (a goal's reading) or `now`
    # (the progress perspective's word for the same value)
    vcol = next((c for c in ("value", "now") if c in names and kinds[c] == "measure"), None) or \
        ("value" if "value" in names else None)
    if row_role == "goal" and vcol:
        ref = next((c for c in ("keeps", "setpoint", "how far") if c in names), None)
        for i, r in enumerate(rows):
            if _num(cell(r, vcol)) is None and vcol != "value":
                continue
            lvl = next((_level_of(sc, cell(r, sc)) for sc in names if kinds[sc] == "state"), None)
            sur = {"off": SURPRISE["off"] / 2} if lvl == "off" else {"warning": SURPRISE["warning"] / 2} \
                if lvl == "warning" else {}
            says = f"{r[ki]} is {_fmt(cell(r, vcol))}" + (f", keeps {cell(r, ref)}" if ref else "")
            o.add("value", says, [f"row:{i}:{vcol}"] + ([f"row:{i}:{ref}"] if ref else []), [row_parts[i][0]],
                  "goal", f"value:{row_parts[i][0]}", sur)

    # a part's quantity in its row (a stock's level, a part's value or latest reading): that part's value, the same
    # proposition its line or its sparkline says ("routed-tickets 1,902" from the forecast's row and from its
    # sensor's sparkline was said twice)
    qcol = next((c for c in ("level", "value", "latest", "now") if c in names and kinds[c] == "measure"), None)
    as_value = set()                                 # (the rows whose quantity is said as their part's value)
    if qcol and row_role != "goal":
        for i, r in enumerate(rows):
            pid, prole = row_parts[i]
            x = _num(cell(r, qcol))
            if x is not None and (prole or "") in ("stock", "flow", "auxiliary", "budget", "materialization"):
                as_value.add(i)
                o.add("value", f"{r[ki]} is {_fmt(x)}", [f"row:{i}:{qcol}", f"row:{i}:{key}"], [pid], prole,
                      f"value:{pid}", content="" if x else "absence")

    # measures: the largest (an outlier when it stands apart), the spread
    for mc in [n for n in names if kinds[n] == "measure" and not (row_role == "goal" and n == vcol)]:
        vals = [_num(cell(r, mc)) for r in rows]
        have = [x for x in vals if x is not None]
        if len(have) >= 2 and len(set(have)) > 1:
            top = max(range(len(vals)), key=lambda i: vals[i] if vals[i] is not None else -math.inf)
            out = _outlier(vals)
            # (a row whose naming cell is empty names nothing: "most events: None (200)" was a takeaway of 3.5 the
            # goal page was held to, c36)
            named = lambda i: rows[i][ki] not in (None, "", "–", [], {})          # noqa: E731
            if named(top):
                o.add("comparison", f"most {mc}: {rows[top][ki]} ({_fmt(vals[top])})",
                      [f"row:{top}:{mc}", f"row:{top}:{key}"], [row_parts[top][0]], row_parts[top][1] or row_role,
                      f"comparison:{over}:{mc}:max", {"outlier": SURPRISE["outlier"] if out == top else 0})
            if out is not None and out != top and named(out):
                o.add("comparison", f"{rows[out][ki]} stands apart in {mc} ({_fmt(vals[out])})",
                      [f"row:{out}:{mc}", f"row:{out}:{key}"], [row_parts[out][0]], row_parts[out][1] or row_role,
                      f"comparison:{over}:{mc}:outlier", {"outlier": SURPRISE["outlier"]})
            if len(have) >= 5:
                o.add("distribution", f"{mc} from {_fmt(min(have))} to {_fmt(max(have))}",
                      [f"row:{i}:{mc}" for i, x in enumerate(vals) if x is not None], [], row_role,
                      f"distribution:{over}:{mc}")
        elif len(have) == 1 or (have and len(set(have)) == 1):
            i = next(i for i, x in enumerate(vals) if x is not None)
            if mc == qcol and i in as_value and len(have) == 1:
                continue                             # (its part's value, said above: "level: 1,993" is the same)
            # (zero in every row: nothing of it happened, an absence: a met goal's "gap: 0", "closed: 0", "then: 0"
            # were each 5.5, a goal's role, on $system)
            o.add("value", f"{mc}: {_fmt(have[0])}" + (" for all" if len(have) > 1 else ""), [f"row:{i}:{mc}"],
                  [row_parts[i][0]], row_parts[i][1] or row_role, f"value:{row_parts[i][0]}:{mc}",
                  content="absence" if have[0] == 0 else "")

    # a few distinct words: the most common (a category's distribution)
    for dc in [n for n in names if kinds[n] == "dim" and n != key]:
        # (a cell with no value, a dash or an empty list, is no word: "most stocks' blocks is []" says nothing)
        vals = [str(cell(r, dc)) for r in rows if not _blank(cell(r, dc))]
        if len(vals) < 3:
            continue
        counts = {}
        for x in vals:
            counts[x] = counts.get(x, 0) + 1
        top, k = max(counts.items(), key=lambda kv: kv[1])
        if len(counts) == 1 or k < 2 or k * len(counts) <= len(vals):
            continue                         # (one word for all, said above when a state; or none more common)
        o.add("distribution", f"most {noun}s' {dc} is {top} ({k} of {len(vals)})",
              [f"row:{i}:{dc}" for i, r in enumerate(rows) if str(cell(r, dc)) == top], [], row_role,
              f"distribution:{over}:{dc}")

    # sparkline cells: each row's change
    for scn in [n for n in names if kinds[n] == "series"]:
        for i, r in enumerate(rows):
            c = cell(r, scn)
            xs = [x for x in (_num(y) for y in (c or {}).get("values") or []) if x is not None] \
                if isinstance(c, dict) else []
            if len(xs) >= 3:
                ch = _change(xs)
                if ch["dir"] != "steady" or ch["step"] is not None:
                    o.add("trend", f"{r[ki]} {ch['dir'] if ch['dir'] != 'steady' else 'stepped'}",
                          [f"row:{i}:{scn}", f"row:{i}:{key}"], [row_parts[i][0]], row_parts[i][1] or row_role,
                          f"trend:{row_parts[i][0]}", {"change": min(SURPRISE["change"], ch["z"] / CHANGE_Z),
                                                       "step": SURPRISE["step"] if ch["step"] is not None else 0})

    # time: the latest, and what is new in the window
    for tc in [n for n in names if kinds[n] == "time"]:
        ts = [_num(cell(r, tc)) for r in rows]
        have = [(x, i) for i, x in enumerate(ts) if x is not None]
        if not have:
            continue
        x, i = max(have)
        o.add("sequence", f"latest {tc}: {rows[i][ki]}", [f"row:{i}:{tc}", f"row:{i}:{key}"], [row_parts[i][0]],
              row_parts[i][1] or row_role, f"sequence:{over}:{tc}", content=content)
        lo, hi = span
        if tc in ("first", "entered", "started", "created", "since") and hi and lo and hi > lo:
            new = [j for t, j in have if t >= hi - NEW_SHARE * (hi - lo)]
            # (a list cut to its first rows of many (total over those shown: "first 20" of 2,977, newest first) is a
            # sample its cut chose: how many of those are new says what the cut took, never what is new among all)
            if new and len(new) < len(rows) and total <= len(rows):
                o.add("sequence", f"{len(new)} {noun}s new in the window's last tenth",
                      [f"row:{j}:{tc}" for j in new], [row_parts[j][0] for j in new], row_role,
                      f"sequence:{over}:{tc}:new", {"new": SURPRISE["new"]}, content=content)


# ---- series

def _bounds(s: dict, ss: list) -> tuple:
    """What a series is held to, when the answer says: its own ``band`` ({lo, hi}) or ``setpoint``, else its
    siblings drawn as bounds (role ``lo`` / ``hi``, or a series whose reading is the setpoint)."""
    b = s.get("band") if isinstance(s.get("band"), dict) else {}
    lo, hi = _num(b.get("lo")), _num(b.get("hi"))
    sp = _num(s.get("setpoint"))
    if sp is not None and lo is None and hi is None:
        lo = hi = sp
    if lo is None and hi is None:
        for x in ss:
            if x is s:
                continue
            last = next((v for v in reversed([_num(y) for y in x.get("values") or []]) if v is not None), None)
            r = str(x.get("role") or x.get("reading") or "")
            if r == "lo":
                lo = last
            elif r == "hi":
                hi = last
            elif r == "setpoint":
                lo = hi = last
    return lo, hi


def _series(o: _Out, a: dict, query: str, parts: dict):
    ss = [s for s in a.get("series") or [] if isinstance(s, dict)]
    role = _role_of_query(query)
    lasts = []
    for k, s in enumerate(ss):
        xs = [x for x in (_num(y) for y in s.get("values") or []) if x is not None]
        name = s.get("name") or s.get("id") or f"series {k}"
        pid, prole = _part_of(s.get("part") or name, role, parts)
        bound = str(s.get("role") or s.get("reading") or "") in ("lo", "hi", "setpoint")
        lasts.append(xs[-1] if xs and not bound else None)
        if not xs or bound:
            continue
        ch = _change(xs)
        notable = ch["dir"] != "steady" or ch["step"] is not None or ch["peak"] is not None
        lo, hi = _bounds(s, ss)
        gap = (xs[-1] - hi) if hi is not None and xs[-1] > hi else (xs[-1] - lo) if lo is not None and xs[-1] < lo \
            else 0.0
        if gap:
            # (far from what it is held to: the gap is the takeaway, against the window's own spread)
            spread = (max(xs) - min(xs)) or abs(hi if hi is not None else lo) or 1.0
            o.add("value", f"{name} is {_fmt(xs[-1])}, {_fmt(abs(gap))} {'over' if gap > 0 else 'under'} what it "
                  f"is held to", [f"series:{k}:latest", f"series:{k}:line"], [pid], prole, f"value:{pid}:gap",
                  {"off": min(SURPRISE["off"] / 2, SURPRISE["off"] / 2 * abs(gap) / spread + 1)}, level="off")
        # (a series with nothing notable, flat in its window and where it is held, says only that: an absence)
        o.add("value", f"{name} is {_fmt(xs[-1])}", [f"series:{k}:latest"], [pid], prole, f"value:{pid}",
              content="" if notable else "absence")
        if ch["dir"] != "steady":
            o.add("trend", f"{name} {ch['dir']}", [f"series:{k}:line"], [pid], prole, f"trend:{pid}",
                  {"change": min(SURPRISE["change"], ch["z"] / CHANGE_Z)}, direction=ch["dir"])
        if ch["step"] is not None:
            o.add("trend", f"{name} stepped", [f"series:{k}:line"], [pid], prole, f"trend:{pid}:step",
                  {"step": SURPRISE["step"]})
        if ch["peak"] is not None:
            o.add("trend", f"{name} peaked at {_fmt(xs[ch['peak']])}", [f"series:{k}:peak"], [pid], prole,
                  f"trend:{pid}:peak", {"peak": SURPRISE["peak"]})
        if not notable and len(xs) >= 3:
            o.add("trend", f"{name} held steady", [f"series:{k}:line"], [pid], prole, f"trend:{pid}",
                  content="absence")
    if len([x for x in lasts if x is not None]) >= 3 and len({x for x in lasts if x is not None}) > 1:
        top = max(range(len(lasts)), key=lambda i: lasts[i] if lasts[i] is not None else -math.inf)
        out = _outlier(lasts)
        name = ss[top].get("name") or f"series {top}"
        pid, prole = _part_of(ss[top].get("part") or name, role, parts)
        over = hashlib.sha1(json.dumps(sorted(str(x.get("name") or x.get("id")) for x in ss)).encode()).hexdigest()[:12]
        o.add("comparison", f"{name} is the largest now", [f"series:{top}:latest"], [pid], prole,
              f"comparison:series:{over}:max", {"outlier": SURPRISE["outlier"] if out == top else 0})


# ---- events

def _log(o: _Out, a: dict, query: str, parts: dict):
    ev = [x for x in a.get("events") or [] if isinstance(x, dict)]
    if not ev:
        return
    total = int(a.get("total") or len(ev))
    o.add("value", f"{total} events", ["count"], [], "event", f"value:{query}:count", content="existence", total=total,
          shown=len(ev))
    times = [(_num(x.get("time")), i) for i, x in enumerate(ev)]
    have = [t for t in times if t[0] is not None]
    if have:
        t, i = max(have)
        o.add("sequence", f"latest: {ev[i].get('type')}", [f"event:{i}"], [], "event", f"sequence:{query}:latest")
    refused = [i for i, x in enumerate(ev) if x.get("refused")]
    if refused:
        o.add("state", f"{len(refused)} events refused", [f"event:{i}" for i in refused], [], "event",
              f"state:{query}:refused", {"off": SURPRISE["off"] * (0.5 + 0.5 * min(1.0, 2 * len(refused) / len(ev)))},
              level="off")
    types: dict = {}
    for i, x in enumerate(ev):
        types.setdefault(str(x.get("type")), []).append(i)
    if len(types) > 1:
        top, idx = max(types.items(), key=lambda kv: len(kv[1]))
        o.add("distribution", f"most events are {top} ({len(idx)} of {len(ev)})", [f"event:{i}" for i in idx], [],
              "event", f"distribution:{query}:type")
    # a burst: one tenth of the span holding far more than its share
    ts = sorted(t for t, _ in have)
    if len(ts) >= 10 and ts[-1] > ts[0]:
        w = (ts[-1] - ts[0]) / 10
        counts = [sum(1 for t in ts if ts[0] + b * w <= t < ts[0] + (b + 1) * w + (1e-9 if b == 9 else 0))
                  for b in range(10)]
        b = max(range(10), key=lambda j: counts[j])
        if counts[b] >= 3 * max(1.0, statistics.median(counts)):
            lo = ts[0] + b * w
            idx = [i for t, i in have if lo <= t < lo + w + 1e-9]
            o.add("sequence", f"a burst of {counts[b]} events", [f"event:{i}" for i in idx], [], "event",
                  f"sequence:{query}:burst", {"change": SURPRISE["change"] * 0.5})


# ---- drawings and graphs

def _nodes_edges(a: dict) -> tuple[list, list]:
    n = a.get("nodes")
    if isinstance(n, dict):                         # (a graph's columns)
        ids = [str(x) for x in n.get("id") or []]
        labels = n.get("label") or ids
        health = n.get("health") or [None] * len(ids)
        nodes = [{"id": i, "label": l, "health": h} for i, l, h in zip(ids, labels, health)]
        e = a.get("edges") or {}
        edges = [{"source": str(s), "target": str(t)} for s, t in zip(e.get("source") or [], e.get("target") or [])]
        return nodes, edges
    nodes = [x for x in n or [] if isinstance(x, dict)]
    edges = [x for x in a.get("edges") or [] if isinstance(x, dict)]
    return nodes, edges


def _cycles(ids: list, edges: list, most: int = 5) -> list:
    """Simple cycles (each once, smallest first), at most ``most``: the drawing's loops when it does not name them."""
    out_: dict = {i: [] for i in ids}
    for e in edges:
        s, t = str(e.get("source")), str(e.get("target"))
        if s in out_ and t in out_ and s != t:
            out_[s].append(t)
    found, seen = [], set()
    for start in ids:
        stack = [(start, [start])]
        while stack and len(found) < 50:
            n, path = stack.pop()
            for t in out_[n]:
                if t == start and len(path) > 1:
                    key = frozenset(path)
                    if key not in seen:
                        seen.add(key)
                        found.append(path)
                elif t not in path and len(path) < 8 and t > start:
                    stack.append((t, path + [t]))
    return sorted(found, key=len)[:most]


def _drawing(o: _Out, a: dict, query: str, parts: dict, shape: str):
    nodes, edges = _nodes_edges(a)
    if not nodes:
        return
    ids = [str(x.get("id")) for x in nodes]
    label = {str(x.get("id")): str(x.get("label") or x.get("id")) for x in nodes}
    pid_of = {str(x.get("id")): _node_part(str(x.get("id")), parts, str(x.get("kind") or "")) for x in nodes}
    loops = a.get("loops")
    # (what ergostat keeps for itself, the model's upkeep: a node the answer marks upkeep and every node it holds)
    upkeep = {str(x.get("id")) for x in nodes if x.get("upkeep")}
    upkeep |= {str(h) for x in nodes if x.get("upkeep") for h in x.get("holds") or []}
    # (and its terminals: a reference or an output wired only to the upkeep, r and y of the modelling subsystem)
    ends: dict = {}
    for e in edges:
        s_, t_ = str(e.get("source", e.get("from"))), str(e.get("target", e.get("to")))
        ends.setdefault(s_, set()).add(t_)
        ends.setdefault(t_, set()).add(s_)
    upkeep |= {str(x.get("id")) for x in nodes if str(x.get("kind") or "") in ("input", "output")
               and ends.get(str(x.get("id"))) and ends[str(x.get("id"))] <= upkeep}
    named = []
    if isinstance(loops, dict):                         # (a drawing's loops: a goal's, by its name)
        for name, lp in loops.items():
            lp = lp if isinstance(lp, dict) else {}
            members = [str(x) for x in (lp.get("nodes") or []) if str(x) in label]
            word = str(lp.get("word") or "").lower()
            level = LEVEL.get(word)
            refs = [f"node:{m}" for m in members] or ["drawing"]
            gid = str(name) if "." in str(name) else f"goal.{name}"
            named.append(name)
            own = "upkeep" if members and set(members) <= upkeep else ""
            o.add("structure", f"the loop holding {name}", refs, [gid], "loop", f"structure:loop:{gid}", content=own)
            if level:
                o.add("state", f"the loop holding {name} is {word}", refs, [gid], "loop", f"state:{gid}:{level}",
                      {level: SURPRISE[level]}, level=level, content=own)
            if _num(lp.get("value")) is not None:
                o.add("value", f"{name} is {_fmt(_num(lp.get('value')))}, holds {lp.get('setpoint')}", refs, [gid],
                      "goal", f"value:{gid}", {level: SURPRISE[level] / 2} if level else {}, content=own)
    if not named and shape in ("dynamics", "control"):   # (a cycle of a process map or of associations is rework or
        for cyc in _cycles(ids, edges)[:3]:              # a relation, not a feedback loop)
            about = [pid_of[x][0] for x in cyc]
            o.add("structure", "a loop: " + " > ".join(label[x] for x in cyc), [f"node:{x}" for x in cyc],
                  about, "loop", "structure:loop:" + ",".join(sorted(about)))
    for x in nodes:                                       # (a node's health: a graph's)
        lv = LEVEL.get(str(x.get("health") or "").lower())
        if lv:
            i = str(x.get("id"))
            o.add("state", f"{label[i]} is {x.get('health')}", [f"node:{i}"], [pid_of[i][0]], pid_of[i][1],
                  f"state:{pid_of[i][0]}:{lv}", {lv: SURPRISE[lv]}, level=lv)
    # its chain: the longest path through it, left to right (what follows what)
    from .characteristics import _layers
    pairs = [(str(e.get("source", e.get("from"))), str(e.get("target", e.get("to")))) for e in edges]
    wired = {x for p in pairs for x in p if x in label}
    # (structure is in the edges among what is drawn, a self-loop too: a drawing of parts wired to nothing conveys no
    # structure, only that those parts are there and unwired. The owner, 2026-12-07, of a control diagram of one block:
    # "a lonely block... the diagram means nothing to me")
    if wired:
        layers, breadth = _layers(ids, pairs)
        kinds = sorted({str(x.get("kind") or "") for x in nodes} - {""})
        # (keyed by what it draws, its parts and wires, never by the query that asked it: two queries drawing the same
        # stock and flow are one figure, said once, not two drawings of routed-tickets on one page)
        drawn = hashlib.sha1(json.dumps([sorted(ids), sorted(p for p in pairs if p[0] in label and p[1] in label)])
                             .encode()).hexdigest()[:12]
        # (a drawing every wire of which another drawing of the page draws too says no structure of its own: a diagram
        # of one block redraws wires of the whole control diagram. Its structure is that drawing's, one proposition, so
        # "said once" keeps one of them; the wires compared as the same thing in every drawing, _wire_keys)
        mine = _wire_keys(nodes, edges, parts)
        others = [w for w in ((getattr(o, "context", None) or {}).get("graph") or {}).get("wires", []) or []
                  if isinstance(w, (set, frozenset, list)) and mine < set(w)] if mine else []
        if mine:                                       # (keyed by its wires, or by the largest drawing that covers them)
            cover = max(others, key=lambda w: (len(w), sorted(w))) if others else mine
            drawn = "w" + hashlib.sha1(json.dumps(sorted(cover)).encode()).hexdigest()[:11]
        o.add("structure", f"{len(ids)} parts in {layers} stages" + (f" ({', '.join(kinds)})" if kinds else ""),
              ["drawing"], [], "materialization" if shape == "process" else "", f"structure:drawing:{drawn}")
    # (a part wired to nothing in the model: what the model does not explain, invariant 7: a program whose effects no
    # stock, flow or loop captures; said as that part's own state, the same proposition wherever it is drawn)
    elsewhere = {x for e in _edges(o.context) for x in e} if getattr(o, "context", None) else set()
    for x in nodes:
        i = str(x.get("id"))
        if i in wired or i in elsewhere or str(x.get("kind") or "") in ("cloud", "input", "output", "term", "sum", "port") \
                or str(x.get("role") or "") in ("collector", "sampler"):
            continue                                  # (blank wired to nothing: a collector says nothing, split.ts blank)
        pid, prole = pid_of[i]
        o.add("state", f"{label[i]} is wired to nothing in the model", [f"node:{i}"], [pid], prole or "block",
              f"state:{pid}:unwired", {"warning": SURPRISE["warning"] / 2}, level="warning", unexplained=True,
              content="upkeep" if i in upkeep else "")
    # (the values it writes on its parts' symbols: a stock's level, an auxiliary's reading, "routed-tickets 1,949
    # tickets": the part's value, the same proposition as its row in a table or its line's latest, said once a page)
    for x in nodes:
        i, v = str(x.get("id")), _num(x.get("value"))
        pid, prole = pid_of[i]
        if v is None or pid.split(".", 1)[0] not in PART_KINDS or "." not in pid \
                or str(x.get("role") or "") in ("desired", "gap") or i in upkeep:
            continue
        unit = str(x.get("unit") or "")
        o.add("value", f"{label[i]} is {_fmt(v)}" + (f" {unit}" if unit and unit != "1" else ""), [f"node:{i}"],
              [pid], prole, f"value:{pid}", content="" if v else "absence")
    # where the work is now (a process map's states) and where it goes back (rework)
    now = [(_num(x.get("now")), str(x.get("id"))) for x in nodes if _num(x.get("now"))]
    if len(now) >= 2:
        tot = sum(x for x, _ in now)
        o.add("distribution", f"{_fmt(tot)} items across {len(now)} states",
              [f"node:{i}" for _, i in now], [pid_of[i][0] for _, i in now], "item", f"distribution:{query}:now")
        k, i = max(now)
        out = _outlier([x for x, _ in now])
        o.add("comparison", f"most items now in {label[i]} ({_fmt(k)})", [f"node:{i}"], [pid_of[i][0]], "item",
              f"comparison:{query}:now", {"outlier": SURPRISE["outlier"] if out is not None and now[out][1] == i else 0})
    # (a process map's work going back, rework, is no takeaway of its own: the owner, 2026-12-06)


def _distribution(o: _Out, a: dict, query: str):
    rows = a.get("rows") or []
    st = a.get("stats") or {}
    n = int(a.get("n") or 0)
    if not n:
        return
    lo, hi, med = _num(st.get("min")), _num(st.get("max")), _num(st.get("median") or st.get("p50"))
    o.add("distribution", f"{a.get('of') or 'values'} from {_fmt(lo)} to {_fmt(hi)}" +
          (f", median {_fmt(med)}" if med is not None else ""), [f"bin:{i}" for i in range(len(rows))], [], "",
          f"distribution:{query}:spread")
    mean = _num(st.get("mean"))
    if mean is not None and med is not None and hi is not None and lo is not None and hi > lo:
        skew = (mean - med) / (hi - lo)
        if abs(skew) >= 0.1:
            o.add("distribution", f"skewed {'high' if skew > 0 else 'low'}", [f"bin:{i}" for i in range(len(rows))],
                  [], "", f"distribution:{query}:skew", {"outlier": SURPRISE["outlier"] / 2})


def _document(o: _Out, a: dict, query: str, parts: dict):
    val = a.get("value") if isinstance(a.get("value"), dict) else {}
    if not val and a.get("rows"):
        cols = [str(c.get("name")) if isinstance(c, dict) else str(c) for c in a.get("columns") or []]
        val = dict(zip(cols, a["rows"][0]))
    role = _role_of_query(query)
    name = val.get("name") or val.get("id")
    pid, prole = _part_of(name, role, parts) if name else ("", role)
    for k, x in val.items():
        lv = _level_of(str(k), x) if str(k) in STATE_COLUMNS else None
        if lv:
            o.add("state", f"{name or 'it'} is {x}", [f"field:{k}"], [pid] if pid else [], prole, f"state:{pid}:{lv}",
                  {lv: SURPRISE[lv]}, level=lv)
    if val:
        # (that a record has N fields is its size, not what any field says: existence, the owner's option (c))
        o.add("value", f"{len(val)} fields", [f"field:{k}" for k in val], [pid] if pid else [], prole,
              f"value:{query}:fields", content="existence")


# ---- the interface

# ---- a caption: a takeaway worth saying under its figure (the owner's textbook page, 2026-12-06)

# the words a column or a series is called when nothing names what it measures: a sentence whose subject is one of
# them ("count stepped", "value: 0") names nothing a reader can find
UNNAMED = {"count", "value", "n", "rows", "total", "sum", "series", "rate", "number"}
_BARE_ROWS = re.compile(r"^\d[\d,]* rows?\b")
_RESTATED = re.compile(r" is -?[\d.,]+(e[+-]?\d+)?($|,)")    # "router-spend is 0", "unsolved-held is 52, holds <= 40":
# the figure's own number, which the figure states live (a caption written at the solve can disagree with it: 52 under
# a drawing that says 55)


def captionable(t: dict) -> bool:
    """Whether a takeaway is worth its figure's caption: not an absence ("held steady", a flat value) nor a list of ids,
    not the drawing's own size ("4 parts in 3 stages") nor a table's bare row count ("7 rows"), not a value the figure
    states already ("approval is 0": its latest number, at its line's end), and not a sentence about a measure nothing
    names (its subject a bare column word). Only for the caption: the model still counts each
    takeaway a panel conveys."""
    says = str(t.get("says") or "").strip()
    if not says or (t.get("content") or "data") in ("absence", "identifier", "existence"):
        return False
    key = str(t.get("key") or "")
    if t.get("kind") == "structure" and key.endswith(":whole"):
        return False
    if _BARE_ROWS.match(says) or (t.get("kind") == "value" and _RESTATED.search(says)):
        return False
    subject = re.split(r"[\s:]", says, maxsplit=1)[0].lower()
    return subject not in UNNAMED


def takeaways_for(candidate: dict, context: dict | None = None) -> list[dict]:
    """The takeaways of one candidate panel: ``candidate`` has its ``id``, its model ``query`` (text), its ``answer``
    (the JSON the model query answered) and optionally its ``chars`` (characteristics.py; computed when absent).
    ``context``: ``base`` (the page's base query), ``graph`` (the model graph: a ModelGraph, or ``{"nodes": {id:
    kind}}``), ``subject`` (the parts the page is about; else read from ``base``). Sorted by importance, highest
    first. An empty or failed answer has none."""
    context = context or {}
    a = candidate.get("answer") or {}
    c = candidate.get("chars") or characteristics(a)
    if c.get("empty") or c.get("shape") in ("error", "unknown", None):
        return []
    cid = str(candidate.get("id") or "p")
    q = candidate.get("query")
    query = (q.get("model") if isinstance(q, dict) else q) or str((a.get("meta") or {}).get("query") or "")
    parts = _parts(context)
    o = _Out(cid, _subject(context), distances(context))
    o.context = context                              # (the page's model graph: its parts and the wires drawn of them)
    t = c.get("time") or {}
    span = (_num(a.get("since")) or t.get("from"), _num(a.get("until")) or t.get("to"))
    shape = c["shape"]
    if shape in ("table", "pivot", "schema"):
        _table(o, a, query, parts, span)
    elif shape == "series":
        _series(o, a, query, parts)
    elif shape == "log":
        _log(o, a, query, parts)
    elif shape in ("graph", "dynamics", "control", "process"):
        _drawing(o, a, query, parts, shape)
    elif shape == "distribution":
        _distribution(o, a, query)
    elif shape == "document":
        _document(o, a, query, parts)
    elif shape == "points":
        o.add("distribution", f"{c.get('points')} points", ["plot"], [], "", f"distribution:{query}:points",
              content="existence")
    return sorted(o.items, key=lambda x: -x["importance"])


# ---- conveyance: a takeaway's elements in a rendering at a size

@lru_cache(maxsize=4096)
def _skeleton(kind: str, form: str, cfg_key: str, st_key: str, px: float, h: float | None) -> dict:
    import json
    sk = v.skeleton(kind, form, json.loads(cfg_key), json.loads(st_key), px, h)
    return {p["id"]: p["box"] for p in sk["parts"]}


def _boxes(rendering: dict, chars: dict, px: float, h: float | None) -> tuple[str, dict, dict, dict]:
    import json
    kind, cfg, st = cat.inputs(rendering["component"], rendering.get("options") or {}, chars)
    if not kind or rendering.get("form") == "empty":
        return kind, cfg, st, {}
    try:
        parts = _skeleton(kind, rendering["form"], json.dumps(cfg, sort_keys=True, default=str),
                          json.dumps(st, sort_keys=True, default=str), float(px), None if h is None else float(h))
    except Exception:                                        # (a form the vocabulary cannot lay out here)
        parts = {}
    return kind, cfg, st, parts


# what a Dynamics drawing keeps when it is drawn reduced (web/ui components/diagram/reduce.ts FLOWS)
REDUCED_DYNAMICS = ("stock", "valve", "disturbance", "cloud", "system", "terminal")


def _ref(r: str) -> list:
    if r.startswith("node:"):
        return ["node", r[5:]]
    a = r.split(":", 2)
    return [a[0], *(int(x) if x.lstrip("-").isdigit() else x for x in a[1:])]


def _col_index(cols: list, name: str):
    return next((j for j, c in enumerate(cols) if c["name"] == name), None)


def _element(ref: str, rendering: dict, chars: dict, kind: str, cfg: dict, st: dict, parts: dict, px: float,
             h: float | None):
    """The element id one data reference is drawn as in this rendering, and whether it is visible in the box
    (``None`` when this rendering does not draw it at all)."""
    r = _ref(ref)
    comp, form = rendering["component"], rendering["form"]
    lim = (h if h is not None else math.inf) + 0.5

    def inside(box):
        return box is not None and box[1] + box[3] <= lim and box[0] < px + 0.5

    if r[0] in ("drawing", "plot"):
        return (r[0], True)
    if comp in ("diagram", "graph"):
        if r[0] == "node" and comp == "diagram" and chars.get("shape") == "dynamics" and px < v.ROOMY \
                and (chars.get("node_kind") or {}).get(str(r[1]), "stock") not in REDUCED_DYNAMICS:
            return None                            # (drawn reduced below ROOMY: its stocks and flows alone, reduce.ts)
        return (f"node:{r[1]}", True) if r[0] == "node" else ("drawing", True) if r[0] == "drawing" else None
    if not kind:                                   # (a chart family, the transcript: drawn whole, fitted to its box)
        if r[0] == "row" and len(r) > 2 and r[2] and chars.get("shape") in ("table", "pivot"):
            # (a table drawn by a chart family is drawn by the pivot rule, lib/pivot.ts: a point a row, X its first
            # column that is not text and Y the next (a distribution: the first's values alone); its other columns,
            # its name among them, are not drawn: a scatter of runs today against spend today never says which block
            # recorded most)
            nums = [str(c.get("name")) for c in chars.get("column") or [] if str(c.get("type") or "text") != "text"]
            return ("plot", True) if str(r[2]) in nums[:1 if comp == "distribution" else 2] else None
        return ("plot", True) if r[0] in ("series", "bin", "row", "event", "count") else None
    if kind == "table":
        if form == "tiny":
            return ("tile0/number", inside(parts.get("value"))) if r[0] == "count" else None
        rows = int(st.get("rows") or 0)
        if r[0] == "count":
            last = parts.get(f"row{rows - 1}")
            return (f"row{rows - 1}", inside(last)) if last and int(chars.get("total") or rows) <= rows else None
        if r[0] == "series":                       # (a series drawn as a table: a row each, its last value)
            j = _col_index(cfg["columns"], "last")
            return (f"row{r[1]}/c{j}", inside(parts.get(f"row{r[1]}"))) if r[2] == "latest" and j is not None else None
        if r[0] != "row":
            return None
        shown = [c["name"] for c in cfg["columns"]] if form == "whole" else [
            c["name"] for c in v._key_cols(v._table_cols(cfg, st))]
        if r[2] not in shown:
            # (a column of one value in every row, left out of every column set: the caption says it once, "every
            # row: kind block" (generator.said_once); a takeaway resting on its cells rests on that line)
            from . import generator as _G
            stated = {n for n, _ in _G.said_once_stated(chars, rendering.get("options") or {}, px)}
            return (f"once:{r[2]}", True) if str(r[2]) in stated else None
        j = shown.index(r[2])
        row, col = parts.get(f"row{r[1]}"), parts.get(f"col:{r[2]}")
        ok = inside(row) and col is not None and col[0] + min(col[2], 40) <= px + 0.5
        return (f"row{r[1]}/c{j}", ok)
    if kind == "stat":
        i = r[1] if r[0] in ("row", "series") else 0
        if r[0] == "count":
            n = int(st.get("tiles") or 1)
            return ("tile0/number", inside(parts.get("num0"))) if n == 1 else None
        if r[0] == "series" and r[2] == "line":
            return (f"tile{i}/spark", inside(parts.get(f"spark{i}"))) if f"spark{i}" in parts else None
        if r[0] == "series" and r[2] == "peak":
            return None
        if r[0] not in ("row", "series"):
            return None
        if r[0] == "row" and r[2] == (_key_of(chars)):
            return (f"tile{i}/label", inside(parts.get(f"label{i}")))
        # (a table's tile draws one number, its row's LAST column or the one its options name (general.tsx
        # tableTiles, pivot statOf): another column's value is not drawn. c34's materialization page: its readings table
        # as tiles, "events taken: 66" counted conveyed, the tiles drawing the last column, 0 and "–")
        if r[0] == "row" and len(r) > 2 and r[2] and chars.get("shape") in ("table", "pivot"):
            opts = rendering.get("options") or {}
            names = [str(c.get("name")) for c in chars.get("column") or []]
            if str(r[2]) != str(opts.get("value") or (names[-1] if names else "")):
                return None
        return (f"tile{i}/number", inside(parts.get(f"num{i}")))
    if kind == "time-chart":
        if r[0] != "series":
            return None
        k = r[1]
        if form == "sparks":
            el = {"line": f"spark{k}/line", "latest": f"spark{k}/w1"}.get(r[2])
            return (el, inside(parts.get(f"spark{k}"))) if el else None
        if form != "whole":
            return None
        p = k if int(st.get("panes") or 1) > 1 else 0
        pane = parts.get(f"pane{p}")
        if r[2] == "latest" and cfg.get("legend") != "end":
            return None                            # (only a dot at the line's end: its value is not said)
        return (f"pane{p}/{r[2]}{k}", inside(pane))
    if kind == "bars":
        i = r[1] if r[0] in ("row", "series", "bin") else None
        if i is None:
            return None
        if r[0] == "row" and r[2] == _key_of(chars):
            return (f"row{i}/label", inside(parts.get(f"row{i}")))
        return (f"row{i}/bar", inside(parts.get(f"row{i}")))
    if kind == "log":
        if r[0] == "event":
            return (f"row{r[1]}/c0", inside(parts.get(f"row{r[1]}")))
        if r[0] == "count":
            n = int(st.get("rows") or 0)
            return (f"row{n - 1}", inside(parts.get(f"row{n - 1}"))) if int(chars.get("total") or n) <= n else None
        return None
    if kind == "decisions":
        return (f"entry{r[1]}/head", inside(parts.get(f"entry{r[1]}"))) if r[0] == "row" else None
    if kind == "spans":
        if r[0] != "row":
            return None
        lanes = [p for p in parts if re.fullmatch(r"lane\d+", p)]
        return ("lane0", inside(parts.get("lane0"))) if lanes else None
    if kind == "document":
        if r[0] == "row" and r[1] != 0:              # (a table drawn as a document: its first row's fields only)
            return None
        if r[0] in ("field", "row"):
            body = [b for k, b in parts.items() if k not in ("title", "note")]
            return (f"field:{r[-1]}", all(inside(b) for b in body)) if body else None
        return None
    return None


def _key_of(chars: dict) -> str | None:
    cols = chars.get("column") or []
    names = [str(c.get("name")) for c in cols]
    for want in ("name", "title", "label"):
        if want in names:
            return want
    return next((str(c.get("name")) for c in cols if c.get("type") == "text"), names[0] if names else None)


def elements_for(takeaway: dict, rendering: dict, w: int, h: float | None, chars: dict,
                 band: str = "wide") -> list | None:
    """The element ids (lib/layout/elements' ids) the takeaway rests on in this rendering at span ``w`` and ``h`` px
    tall, each visible in the box; ``None`` when the rendering does not draw one of them, or draws it out of view."""
    px = cat.grid_px(w, band)
    kind, cfg, st, parts = _boxes(rendering, chars, px, h)
    out = []
    for ref in takeaway["rests_on"]:
        got = _element(ref, rendering, chars, kind, cfg, st, parts, px, h)
        if got is None or not got[1]:
            return None
        out.append(got[0])
    return list(dict.fromkeys(out))


def conveys(takeaway: dict, rendering: dict, w: int, h: float | None, chars: dict, band: str = "wide") -> bool:
    """Whether ``rendering`` drawn at grid span ``w`` (1-12) and ``h`` px tall (None: as tall as it needs) conveys
    ``takeaway``: legible at that span, conveying its kind (conv at least CONV_MIN), and every element it rests on
    drawn and in view. A rule-sized drawing (a chart family, the transcript) is drawn whole in its box, so there it is
    in view when the box is as tall as the drawing."""
    if rendering.get("form") == "empty" or not int((rendering.get("legible") or {}).get(w, 0)):
        return False
    if float((rendering.get("conv") or {}).get(takeaway["kind"], 0)) < CONV_MIN:
        return False
    need = (rendering.get("H") or {}).get(w)
    kind, _, _, _ = _boxes(rendering, chars, cat.grid_px(w, band), None)
    if not kind and h is not None and need is not None and h + 2 < need:
        return False
    return elements_for(takeaway, rendering, w, h, chars, band) is not None


def load(takeaways: list[dict], rendering: dict, w: int, h: float | None, chars: dict, band: str = "wide") -> dict:
    """What a reader must take in from this rendering at this size: the takeaways it conveys and the distinct elements
    they rest on (the first screen's load counts these, docs/solver/TAKEAWAYS.md §5)."""
    conv, els = [], set()
    for t in takeaways:
        if conveys(t, rendering, w, h, chars, band):
            conv.append(t["id"])
            els |= set(elements_for(t, rendering, w, h, chars, band) or [])
    return {"takeaways": conv, "elements": len(els), "load": len(conv) + len(els)}


# ---- redundancy: soft (the owner, 2026-12-06)
# "a little redundancy is okay because it's how people know how to relate two panels... what we need to know is that
# each panel has more normal information than redundant information, that's the real rule." A takeaway of a panel is
# REDUNDANT on a page when another included panel conveys the same proposition (its ``key``), NOVEL otherwise; the
# rule: for every included panel, the importance of its novel takeaways exceeds that of its redundant ones.

def redundancy(by_panel: dict) -> dict:
    """The data the page model needs for the rule, from each candidate's takeaways (``{panel: [takeaway]}``):
    ``keys``: each proposition's key and the panels that can convey it (only keys two or more share);
    ``panels``: each panel's importance by key (the most of its takeaways with that key). A solver writes, for each
    included p: sum over k of imp[p][k] * [no other included panel in keys[k]] > sum of imp[p][k] * [some other is]."""
    panels: dict = {}
    holders: dict = {}
    for p, ts in by_panel.items():
        mine = panels.setdefault(p, {})
        for t in ts:
            mine[t["key"]] = max(mine.get(t["key"], 0.0), float(t["importance"]))
            holders.setdefault(t["key"], [])
            if p not in holders[t["key"]]:
                holders[t["key"]].append(p)
    return {"keys": {k: ps for k, ps in holders.items() if len(ps) > 1}, "panels": panels}


def novelty(panel: str, included, data: dict, conveyed: dict | None = None) -> dict:
    """The rule checked for one included ``panel`` given the ``included`` panels and ``redundancy``'s ``data``:
    its novel and shared importance, and ``ok`` (novel > shared; a panel conveying nothing is not ok).
    ``conveyed`` ({panel: set of keys}, optional): what each panel conveys as drawn (``conveys`` at its rendering and
    size); without it, every key a panel has counts as conveyed."""
    inc = set(included) - {panel}
    mine = data["panels"].get(panel, {})
    if conveyed is not None:
        mine = {k: x for k, x in mine.items() if k in conveyed.get(panel, set())}
    novel = shared = 0.0
    for k, x in mine.items():
        others = {q for q in data["keys"].get(k, []) if q in inc and
                  (conveyed is None or k in conveyed.get(q, set()))}
        if others:
            shared += x
        else:
            novel += x
    return {"novel": round(novel, 2), "shared": round(shared, 2), "ok": novel > shared}
