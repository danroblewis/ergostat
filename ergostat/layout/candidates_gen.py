"""The page's candidates, generated from the model's structure and the model query's own grammar (docs/solver/MODEL.md
§2, "the generator"; invariant 14). It replaces the hand-written lists of modelquery/candidates.py for the constraint
model (z3page.py), which chooses which candidates exist (``included[p]``).

Nothing here says what a kind of part should show. Every choice of what may follow what is read from the language's
own definitions:

- the **selections** of a base query: the base itself; each plural noun (parse.NOUN_KIND) whose kind its parts hold;
  each part, by its singular step (parse.SINGULAR: ``goal X``, ``projection P``) or else ``keep ID``; each scope of
  its scope graph (``| scopes``, asked of the base: ``scope ID``). Two selections that leave the same parts are one.
- the **steps** after each: what ``complete.follows`` says may follow it (the expand steps that take its rows,
  complete.EXPANDS), those that read a kind of part the selection holds (complete.READS), one item's steps only
  after one item (complete.ONE_ITEM), none that needs words no structure gives (complete.NEEDS_WORDS); up to
  ``DEPTH`` expand steps.
- the **shapes** each may be drawn as: what ``follows`` says ``as`` may name there (complete.SHAPE_FOLLOWS), never a
  panel's name (which component draws a shape is the solver's choice: z3page.instance).
- the **readings** shown of a selection of one kind of part: every reading the language has for that kind
  (rows.READINGS, in its order; its numbers also ``as series``), asked once; those no part has a value of are left
  out. Likewise every column the language reads of items (rows.ITEM_COLUMNS, ITEM_MORE: the named-only ones too).
- the **counts** of rows: ``count by time`` where the rows have a time column, and ``count by C`` and ``count by
  time, C`` for each column the answer measured as a dimension (2 or more values, fewer than its rows).

Each candidate is a fixed query, asked once (``probe``) for its characteristics (characteristics.py); an error or an
empty answer is dropped (``none_is_answer`` keeps an empty one), and two whose answers hold the same data are one (the
first kept). Ranking, for the bound, is by measured facts only: the selection's graph distance to the page's subject
(the parts its base names; none named: the whole slice, distance 0), then the steps it adds to the base, then the parts
it covers (more first), then its text. The first ``most`` kept; what is dropped is said, with why.

A candidate's title (``says``) is data: the name of the part, scope or noun it selects (the base's own: its system's
name, or ``all``), never a sentence.

The human choices that remain are named in HUMAN_CHOICES (the report the owner reads)."""

from __future__ import annotations

import hashlib
import json
import time

DEPTH = 2              # expand steps after a selection, at most
MOST = 60              # candidates kept, at most (the solver's instance stays bounded)
MOST_PROBES = 1500     # answers asked, at most, before the rest are dropped unasked
SECONDS = 60.0         # the time the probing may take, at most

HUMAN_CHOICES = (
    "complete.READS / ONE_ITEM / ONE_PROJECTION / GROUP_ONLY / NEEDS_WORDS: which part kinds each expand step reads, written down by hand from "
    "answer._expand's code (a fact of the language, kept beside EXPANDS; a test holds it to the engine)",
    "DEPTH, MOST, MOST_PROBES, SECONDS: the bounds",
    "the tie-break order after distance: steps added, then parts covered (more first), then the query's text",
    "the measures: only `count` (by time, by a dimension, by both); sum/mean/p90 of a measure column are not generated",
    "a dimension: a column the engine marks role=dim, with 2 or more values and fewer than the rows (measured)",
    "readings: shown only for a selection of one kind of part, all of its kind's readings asked, the empty left out",
    "the subject: the parts the base names; none named, every part the graph joins to another (0), a part on no edge 1",
    "none_is_answer: no rule yet; the caller passes a predicate (default: every empty answer is dropped)",
)


# ---- the language's definitions, read

def _lang():
    import importlib
    return importlib.import_module("ergostat.modelquery.complete"), importlib.import_module("ergostat.modelquery.parse")


def _key(answer: dict) -> str:
    """The data an answer holds, whatever shape it is said as: two answers with the same key are one."""
    skip = {"shape", "took_ms", "first_ms", "compiled", "computed", "readings", "panel", "notes", "how", "query"}
    data = {k: v for k, v in answer.items() if k not in skip}
    return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _then(q: str, step: str) -> str:
    return f"{q} | {step}" if q.strip() else step


def _graph(model):
    from ..modelquery.graph import graph_of
    return graph_of(model)


def _distances(g, subject: set[str], parts: set[str]) -> dict:
    """Each part's distance from the subject over the model graph's edges either way (0: the subject's own); with no
    subject named, the subject is every part of the slice the graph joins to another (a part on no edge, a daemon or a
    system's box, is the context: the scope graph's "in no part"), and a part on no edge is one further."""
    if not subject:
        joined = {p for p in parts if g.out.get(p) or g.into.get(p)}
        return {p: 0 if p in joined else 1 for p in parts}
    near = {p: 0 for p in subject}
    frontier = list(subject)
    d = 0
    while frontier:
        d += 1
        nxt = []
        for p in frontier:
            for e in [*g.out.get(p, ()), *g.into.get(p, ())]:
                q = e.target if e.source == p else e.source
                if q not in near:
                    near[q] = d
                    nxt.append(q)
        frontier = nxt
    return near


def _subject(base: str, g, parts: set[str]) -> set[str]:
    """The parts the base query names (``goal X``, ``keep stock.y``, ``projection P``): the page's subject."""
    from ..modelquery.parse import SINGULAR, parse
    got = set()
    try:
        q = parse(base)
    except Exception:
        return got
    for s in q.steps:
        for v in s.args.get("parts") or ():
            if getattr(v, "kind", None) == "word" and v.text in g.nodes:
                got.add(v.text)
        nm = s.args.get("name")
        if s.name in SINGULAR and getattr(nm, "kind", None) == "word" and f"{s.name}.{nm.text}" in g.nodes:
            got.add(f"{s.name}.{nm.text}")
    return got & parts if parts else got


# ---- the selections

def selections(model, base: str, values: dict, probe=None) -> list[dict]:
    """The selections of a base: each ``{text, says, parts, steps}``; one per distinct set of parts."""
    C, P = _lang()
    g = _graph(model)
    parts = C.slice_parts(model, base, values)
    out, seen = [], {}

    def add(text: str, says: str, steps: int, focus: str | None = None):
        ps = C.slice_parts(model, text, values)
        if ps is None and focus is not None:
            ps = {focus}
        if not ps:
            return
        k = frozenset(ps)
        if k in seen:
            return
        seen[k] = text
        out.append({"text": text, "says": says, "parts": set(ps), "steps": steps, "focus": focus})

    whole = base.split("|", 1)[0].strip()
    name = (values.get("system") or "") if whole == "$system" else whole
    named = sorted(_subject(base, g, set(g.nodes)))
    if named:                                       # (a base that names its parts: titled by their names)
        name = ", ".join(g.nodes[x].name for x in named)
    if parts is None:                               # (a base the graph alone cannot read (a projection's submodel):
        parts = _subject(base, g, set(g.nodes))    #  the parts it names stand for it)
        out.append({"text": base, "says": name or "all", "parts": set(parts), "steps": 0, "focus": None})
        seen[frozenset(parts)] = base
    if not out:
        add(base, name or "all", 0)
    kinds = {g.nodes[p].kind for p in parts if p in g.nodes}
    for noun, kind in P.NOUN_KIND.items():
        if kind in kinds:
            add(_then(base, noun), noun, 1)
    for p in sorted(parts):
        n = g.nodes.get(p)
        if n is None:
            continue
        step = f"{n.kind} {n.name}" if n.kind in P.SINGULAR and n.kind not in ("item", "loop", "scope") \
            else f"keep {p}"
        add(_then(base, step), n.name, 1, focus=p)
    if probe is not None:                           # (the scope graph, as the language lists it: | scopes)
        try:
            got = probe(_then(base, "scopes | as table"))
            cols = [c.get("name") if isinstance(c, dict) else c for c in got.get("columns") or []]
            si, ni, ri = cols.index("scope"), cols.index("name"), cols.index("rest")
            for r in got.get("rows") or []:
                if not r[ri]:
                    add(_then(base, f"scope {r[si]}"), str(r[ni]), 1)
        except Exception:                           # (no scope graph here: none)
            pass
    return out


def _applies(step: str, sel: dict, g, rows: str | None, count: int | None, spec=None) -> bool:
    """Whether an expand step may follow here, by the language's own definitions."""
    C, _ = _lang()
    if step in C.NEEDS_WORDS or step in C.GROUP_ONLY:
        return False
    if step in C.ONE_ITEM and count != 1:
        return False
    if rows is not None:
        return True
    need = C.READS.get(step)
    if not need:
        return True
    from ..modelquery.answer import projections_of_parts
    kinds = {g.nodes[p].kind for p in sel["parts"] if p in g.nodes}
    covered = projections_of_parts(g, spec, sel["parts"]) if "projection" in need else []
    if step in C.ONE_PROJECTION and len(covered) != 1:
        return False
    if covered:
        return True
    if "item" in need and " item " in f" {sel['text']} ".replace("|", " "):
        return True
    return bool(kinds & set(need))


def _texts(model, sel: dict, values: dict, g) -> list[dict]:
    """Every (steps, shape) the grammar allows after a selection, up to DEPTH expand steps: each ``{query, rows,
    steps}``."""
    C, P = _lang()
    out = []

    def walk(text: str, depth: int, steps: int):
        f = C.follows(model, text, values)
        if f is None:
            return
        for sh in f["shapes"]:
            if sh.get("panel") or sh["ok"] is False:
                continue
            out.append({"query": _then(text, f"as {sh['name']}"), "rows": f["rows"], "steps": steps, "pre": text})
        if f["rows"] == "items":                    # (items: every column the language reads of them, named-only
            from ..modelquery import rows as R      #  ones too (rows.ITEM_COLUMNS, ITEM_MORE), asked once)
            cs = list(dict.fromkeys([*R.ITEM_COLUMNS, *R.ITEM_MORE]))
            for shape in ("table", *(("document",) if f["count"] == 1 else ())):
                out.append({"query": _then(text, f"show {', '.join(cs)} | as {shape}"), "rows": "items",
                            "steps": steps + 1, "pre": text, "readings": cs, "as": shape})
        if depth >= DEPTH:
            return
        for e in f["steps"]:
            word = C.WORDS_ALL.get(e)
            if e not in P.EXPAND or not (word or _applies(e, sel, g, f["rows"], f["count"], getattr(model, "spec", None))):
                continue
            if word and f["rows"] not in C.EXPANDS[e][0]:
                continue
            same = C.EXPANDS.get(e, (None, None))[1] == f["rows"]   # (a step that keeps the kind of rows: no depth)
            if same and f" {e} " in f" {text} ":
                continue
            walk(_then(text, f"{e} {word}" if word else e), depth + (0 if same else 1), steps + 1)
    walk(sel["text"], 0, sel["steps"])
    # the parts of one kind: every reading the language has for that kind (rows.READINGS, its order), asked once
    from ..modelquery import rows as R
    kinds = {p.split(".", 1)[0] for p in sel["parts"]}
    if len(kinds) == 1 and R.READINGS.get(next(iter(kinds))):
        rs = list(R.READINGS[next(iter(kinds))])
        for shape in ("table", *(("document",) if len(sel["parts"]) == 1 else ())):
            out.append({"query": _then(sel["text"], f"show {', '.join(rs)} | as {shape}"), "rows": None,
                        "steps": sel["steps"] + 1, "pre": sel["text"], "readings": rs, "as": shape})
        nums = [r for r, d in R.READINGS[next(iter(kinds))].items() if d[1] == "number"]
        if nums:                                    # (its numbers over the window: as series)
            out.append({"query": _then(sel["text"], f"show {', '.join(nums)} | as series"), "rows": None,
                        "steps": sel["steps"] + 1, "pre": sel["text"]})
    return out


# ---- the generator

def generate(model, base: str, values: dict | None = None, probe=None, most: int = MOST,
             none_is_answer=None, seconds: float = SECONDS, characteristics=None) -> dict:
    """The candidates of a base query: ``{"kind": "general", "candidates": [...], "dropped": [...], "counts": {...}}``.

    ``probe(query) -> answer`` asks a query once (raising, or an answer with ``error``, when it cannot be answered);
    without it nothing is asked and nothing is dropped as empty. ``none_is_answer(candidate) -> bool``: an empty answer
    kept. Each candidate: ``id``, ``says`` (its title: data), ``query``, ``panel`` (the shape's first component; the
    solver chooses among the others), ``draw`` ({}), ``shape``, ``rows``, ``distance``, ``steps``, ``parts``, and once
    asked ``chars`` and ``empty``."""
    from ..modelquery.analyse import panel_kind
    if characteristics is None:
        from .characteristics import characteristics
    t0 = time.monotonic()
    values = values or {}
    g = _graph(model)
    sels = selections(model, base, values, probe)
    allparts = set().union(*(s["parts"] for s in sels)) if sels else set()
    subject = _subject(base, g, allparts)
    dist = _distances(g, subject, allparts)
    far = max(dist.values(), default=0) + 1
    pending = []
    for s in sels:
        d = min((dist.get(p, far) for p in s["parts"]), default=0)
        for t in _texts(model, s, values, g):
            pending.append({**t, "says": s["says"], "distance": d, "parts": len(s["parts"]), "sel": s})
    import heapq
    rank = lambda c: (c["distance"], c["steps"], -c["parts"], c["query"])  # noqa: E731
    heap = [(rank(c), i, c) for i, c in enumerate(pending)]
    heapq.heapify(heap)
    generated = len(pending)
    kept, dropped, seen_q, seen_data = [], [], set(), {}
    asked = 0
    tick = len(heap)

    def consider(c: dict) -> list[dict]:
        nonlocal asked
        q = " ".join(c["query"].split())
        if q in seen_q:
            return []
        seen_q.add(q)
        if len(kept) >= most:
            dropped.append({"query": c["query"], "why": f"past the first {most}"})
            return []
        if probe is None:
            kept.append(_cand(c, panel_kind(c["query"]), None, None))
            return []
        if asked >= MOST_PROBES or time.monotonic() - t0 > seconds:
            dropped.append({"query": c["query"], "why": "not asked: past the probing bound"})
            return []
        asked += 1
        try:
            a = probe(c["query"])
        except Exception as e:                      # (the engine refuses it here: not a candidate)
            dropped.append({"query": c["query"], "why": f"error: {str(e)[:120]}"})
            return []
        if not isinstance(a, dict) or a.get("error"):
            dropped.append({"query": c["query"], "why": f"error: {str((a or {}).get('error'))[:120]}"})
            return []
        if c.get("readings"):                       # (every reading asked once: those with a value somewhere kept)
            cols = _columns(a)
            have = [x["name"] for i, x in enumerate(cols) if x["name"] in c["readings"] and any(
                _cell(r, i, x["name"]) not in (None, "", [], {}) for r in a.get("rows") or [])]
            if not have:
                dropped.append({"query": c["query"], "why": "no reading has a value"})
                return []
            if len(have) < len(c["readings"]):
                gone = [r for r in c["readings"] if r not in have]
                c = {**c, "query": _then(c["pre"], f"show {', '.join(have)} | as {c.get('as', 'table')}"),
                     "readings": None}
                asked += 1
                try:
                    a = probe(c["query"])
                except Exception as e:
                    dropped.append({"query": c["query"], "why": f"error: {str(e)[:120]}"})
                    return []
                dropped.append({"query": f"{c['pre']} | show (each)", "why": f"readings with no value: {', '.join(gone)}"})
        ch = characteristics(a)
        k = _key(a)
        if k in seen_data:
            dropped.append({"query": c["query"], "why": f"the same answer as {seen_data[k]}"})
            return []
        if ch.get("empty") and not (none_is_answer and none_is_answer(c)):
            dropped.append({"query": c["query"], "why": "empty"})
            return []
        seen_data[k] = c["query"]
        kept.append(_cand(c, panel_kind(c["query"]), a, ch))
        return _from_answer(c, a, ch)

    while heap:
        _, _, c = heapq.heappop(heap)
        for m in consider(c):                       # (what its answer makes possible: ranked with the rest)
            tick += 1
            generated += 1
            heapq.heappush(heap, (rank(m), tick, m))
    counts = {"selections": len(sels), "generated": generated,
              "asked": asked, "kept": len(kept), "dropped": len(dropped),
              "seconds": round(time.monotonic() - t0, 2), "subject": sorted(subject)}
    return {"kind": "general", "candidates": kept, "dropped": dropped, "counts": counts}


def _cand(c: dict, panel: str | None, a: dict | None, ch: dict | None) -> dict:
    q = c["query"]
    shape = q.rsplit("| as ", 1)[-1].strip()
    cid = hashlib.sha1(" ".join(q.split()).encode()).hexdigest()[:10]
    out = {"id": f"g-{cid}", "says": c["says"], "query": q, "panel": panel or "table", "draw": {}, "shape": shape,
           "rows": c.get("rows"), "distance": c["distance"], "steps": c["steps"], "parts": c["parts"]}
    if ch is not None:
        out["chars"] = ch
        out["empty"] = bool(ch.get("empty"))
    return out


def _cell(r, i: int, name: str):
    if isinstance(r, list):
        return r[i] if i < len(r) else None
    return r.get(name) if isinstance(r, dict) else None


def _columns(a: dict) -> list[dict]:
    return [c if isinstance(c, dict) else {"name": c} for c in a.get("columns") or []]


def _from_answer(c: dict, a: dict, ch: dict) -> list[dict]:
    """The candidates an answer's own columns make possible: counts of its rows (by time, by a dimension it measured),
    and, for the parts of one kind, every reading the language has for them."""
    if a.get("shape") != "table" or not c["query"].endswith("| as table"):
        return []
    pre = c["pre"]
    out = []
    cols = _columns(a)
    rows = a.get("rows") or []
    n = len(rows)
    if c.get("rows") is not None and n:                 # (rows, not parts: counted)
        times = [x["name"] for x in cols if x.get("type") == "time"]
        dims = []                                       # (the columns the engine says are dimensions, with 2 or more
        for i, x in enumerate(cols):                    #  values here and fewer than the rows: measured)
            if x.get("role") == "dim":
                vals = {str(v) for r in rows if (v := _cell(r, i, x["name"])) not in (None, "")}
                if 2 <= len(vals) < n:
                    dims.append(x["name"])
        steps = c["steps"] + 1
        if times:
            out.append({**c, "query": _then(pre, "count by time | as series"), "steps": steps})
        for d in dims:
            w = d
            out.append({**c, "query": _then(pre, f"count by {w} | as table"), "steps": steps})
            if times:
                out.append({**c, "query": _then(pre, f"count by time, {w} | as series"), "steps": steps})
    return out
