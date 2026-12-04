"""The loop design's page (docs/bible/proposals/loop-design.md): a model query bound to a design at a step, the query
steps that ask its test, and the action set its buttons answer through.

- **The binding** ``design: NAME`` and ``version: N | latest`` beside ``model:`` (as ``draft:`` is): the query is asked of
  a scratch project holding the design at that step (its spec; a record of its own, empty), so ``$slice | as control``
  draws the design's loop. ``bound`` holds the binding while the query is answered.
- **The steps** (modelquery: ``simulate``, ``simulate before``, then ``scores`` or ``marks``; ``candidates [PART]``):
  only with a binding; without one each answers empty, saying so.
- **The action set** ``loop-design``: ``POST /api/loop-design/NAME/VERB`` with ``{id, input}``; verbs ``make`` (a
  candidate's id), ``step`` (a move typed in the CLI's words), ``back`` (a step's n), ``expand``."""

from __future__ import annotations

import atexit
import contextvars
import copy
import shutil
import tempfile
import threading
from pathlib import Path

from .file import DesignError, compile_design, load_text

bound: contextvars.ContextVar = contextvars.ContextVar("loop_design_bound", default=None)
VERBS = ("make", "step", "back", "expand")
NEEDS = "needs a loop design: give the query design: NAME (and version: N)"
KEPT = 8

_LOCK = threading.Lock()
_SCRATCH: dict[tuple, object] = {}
_DIRS: list[str] = []


@atexit.register
def _clean() -> None:
    for d in _DIRS:
        shutil.rmtree(d, ignore_errors=True)


class Binding:
    """A design bound to a query: its name, the step asked (None: the newest), the real project (its record), the
    design at that step and that step's data."""

    def __init__(self, p, name: str, version, move: str | None = None):
        from .record import design_at
        self.p, self.name = p, name
        self.version = None if version in (None, "", "latest", "*") else int(version)
        self.design, self.step, self.steps = design_at(p, name, self.version)
        # a move typed (or a number tuned) and not made: the page drawn as the design would be after it, a preview,
        # recorded only by Make; only from the newest step (moves are made from it)
        self.typed = (move or "").strip() or None
        self.line = (move or "").lstrip()                    # (as typed, its last space kept: what completion reads)
        self.now = self.design
        self.preview = None
        self.refused: str | None = None
        if self.typed and self.newest:
            from .moves import MoveError, apply, parse
            try:
                op, args = parse(self.typed)
                if op in ("edit",):
                    raise MoveError("edit is not made on the page: edit the file, then `ergostat loop-design step NAME edit`")
                self.preview = apply(self.design, op, args)
                self.design = self.preview.design
            except (MoveError, DesignError, ValueError) as e:
                self.refused = str(e)

    @property
    def newest(self) -> bool:
        return self.step["n"] == self.steps[-1]["n"]

    @property
    def n(self) -> int:
        return self.step["n"]

    def before(self) -> dict | None:
        """The step before in the same epoch (its data), None at step 0 or after a new epoch; with a preview, the step
        shown (now), whatever the move changes."""
        if self.preview is not None:
            return self.step
        prev = [s for s in self.steps if s["n"] < self.n]
        if not prev or prev[-1].get("epoch") != self.step.get("epoch"):
            return None
        return prev[-1]


def resolve(value, values: dict):
    """A binding's value as written (``$design``, ``$version``, ``tonight``, 3), its ``$WORD`` read from the query's
    words; None when the word has no value (all, none, unset)."""
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return int(value)
    v = str(value)
    if v.startswith("$"):
        v = values.get(v[1:])
        if v is None or not isinstance(v, str) or v in ("", "*", "__all__") or v.startswith("$"):
            return None
    return v


def scratch(p, b: Binding):
    """(the project as a query asked of the design reads it: the design's spec, an empty record of its own; its own
    ``Live``, so no snapshot of the real model is shared with it)."""
    from ..store import Events
    from .file import dump
    key = (str(getattr(p.model, "path", "")), b.name, b.n, hash(dump(b.design)))      # (a preview: its own)
    with _LOCK:
        got = _SCRATCH.get(key)
        if got is not None:
            return got
    spec, errors, _ = compile_design(b.design)
    if spec is None:
        raise DesignError("step does not compile: " + "; ".join(errors[:2]))
    folder = Path(tempfile.mkdtemp(prefix="ergostat-loop-design-page-"))
    sp = copy.copy(p)
    from ..spec.legacy import to_model
    m = to_model(spec, [])                                    # (the design's own parts, as the drawings read a model)
    m.path = p.model.path
    sp.model, sp.events = m, Events(folder)
    from ..web.server import Live
    lv = Live(sp)
    lv.watch = _Still()                                       # (never the model's files re-read in the design's place)
    sp = (sp, lv)
    with _LOCK:
        _DIRS.append(str(folder))
        if len(_SCRATCH) >= KEPT:
            _SCRATCH.pop(next(iter(_SCRATCH)))
        _SCRATCH[key] = sp
    return sp


class _Still:
    """A scratch project's watch on its files: none ever due (its spec is the design's, never the file's)."""

    def due(self):
        return None

    def took(self, *_a):
        pass

    def refused(self, *_a):
        pass


def binding_of(p, design, version, values: dict, move=None) -> tuple[Binding | None, str | None]:
    """(the binding, None) or (None, why not)."""
    name = resolve(design, values)
    if not name:
        return None, "no loop design chosen"
    from ..spec.ir import LOOP_DESIGN
    name = str(name).removeprefix(f"{LOOP_DESIGN}/")          # (an item's id, as an item page binds $item)
    ver = resolve(version, values)
    typed = resolve(move, values)
    try:
        return Binding(p, str(name), ver, None if typed is None else str(typed)), None
    except (DesignError, ValueError) as e:
        return None, str(e)


# ---- the query steps' rows

SERIES = ("r", "y", "e", "u", "v", "d")
WORDS = {"r": "r", "y": "y", "e": "e", "u": "u", "v": "the valve's flow", "d": "the load"}


def simulate_rows(before: bool = False):
    """The test's run of the bound design (``before``: of the step before): a row per point, ``time`` the elapsed
    seconds, then r, y, e, u, v, d and each stock's level; the series answer kept in ``doc``."""
    from ..modelquery.rows import COMPUTED, Rows, col
    from .record import tried
    b = bound.get()
    cols = [col("time", "number", cls=COMPUTED, unit="s")] + [col(s, "number", cls=COMPUTED) for s in SERIES]
    if not isinstance(b, Binding):
        return Rows("simulate", cols, [], doc={"empty": f"simulate {NEEDS}" if b in (None, NEEDS) else str(b)})
    if before:
        prev = b.before()
        if prev is None:
            return Rows("simulate", cols, [], doc={"empty": "no step before in this epoch" if b.n else "step 0 has no step before"})
        d, label = load_text(prev["yaml"]), (f"step {prev['n']}" if b.preview is None else f"now (step {prev['n']})")
    else:
        d, label = b.design, (f"step {b.n}" if b.preview is None else f"after {b.typed} (a preview)")
    res, _, notes = tried(d)
    if res is None:
        return Rows("simulate", cols, [], doc={"empty": "; ".join(notes[:2]) or "it does not run"})
    stocks = sorted(res.levels)
    cols += [col(s, "number", cls=COMPUTED) for s in stocks if s not in SERIES]
    rows = []
    for i, t in enumerate(res.times):
        r = {"time": t}
        for s in SERIES:
            v = res.series[s][i] if i < len(res.series[s]) else None
            r[s] = None if v is None else round(float(v), 6)
        for s in stocks:
            if s not in SERIES:
                v = res.levels[s][i] if i < len(res.levels[s]) else None
                r[s] = None if v is None else round(float(v), 6)
        rows.append(r)
    units = {s: str(x["unit"]) for s, x in (d.get("stocks") or {}).items() if isinstance(x, dict) and x.get("unit")}
    return Rows("simulate", cols, rows, doc={"label": label, "result": res, "before": before, "unit": res.plan.stock,
                                             "units": units})


STEPS_MOST = 24


def steps_rows():
    """``simulate steps``: every step's y on the test (the newest 24), oldest first, a column a step named by its words
    (``step 2: added integral action ...``), so a chart a step shows the behaviour change as the design grew (the
    Every-step view: small multiples, ``split: series`` with ``y: {same: true}``). Only the steps whose test watches
    what the shown step's does (an outer loop's wait is not the queue: not on one scale)."""
    from ..modelquery.rows import COMPUTED, Rows, col
    from .record import tried
    b = bound.get()
    cols = [col("time", "number", cls=COMPUTED, unit="s")]
    if not isinstance(b, Binding):
        return Rows("simulate", cols, [], doc={"empty": f"simulate steps {NEEDS}" if b in (None, NEEDS) else str(b)})
    shown = [s for s in b.steps if s["n"] <= b.n][-STEPS_MOST:]
    runs, names = [], []
    last, _, _ = tried(load_text(shown[-1]["yaml"])) if shown else (None, None, None)
    for s in shown:
        res, _, _ = tried(load_text(s["yaml"]))
        if res is None:
            continue
        if last is not None and res.plan.ref != last.plan.ref:
            continue                                        # (a step whose test watches another part: not on one scale)
        v = s.get("verdict") or ""
        names.append(f"step {s['n']}: {s.get('said') or ''}" + (f" ({v})" if v and s["n"] else "")
                     + (f", by {s.get('by')}" if s.get("rung") not in (None, "person") else ""))
        runs.append(res)
    if b.preview is not None:                              # (a move typed, not made: its pane last, said so)
        res, _, _ = tried(b.design)
        if res is not None and (last is None or res.plan.ref == last.plan.ref):
            names.append(f"preview: {b.preview.said} (not recorded until Make)")
            runs.append(res)
    if not runs:
        return Rows("simulate", cols, [], doc={"empty": "no step runs on its test"})
    cols += [col(n, "number", cls=COMPUTED) for n in names]
    times = runs[-1].times
    rows = []
    for i, t in enumerate(times):
        r = {"time": t}
        for n, res in zip(names, runs, strict=True):
            ys = res.series["y"]
            r[n] = None if i >= len(ys) or ys[i] is None else round(float(ys[i]), 6)
        rows.append(r)
    return Rows("simulate", cols, rows, doc={"label": "every step", "steps": names, "result": runs[-1],
                                            "unit": _unit_of(load_text(shown[-1]["yaml"]), runs[-1])})


def _unit_of(d: dict, res) -> str:
    """The unit of what the test watches (y): its stock's or auxiliary's, as the design writes it."""
    name = res.plan.stock
    for k in ("stocks", "auxiliaries"):
        x = (d.get(k) or {}).get(name)
        if isinstance(x, dict) and x.get("unit"):
            return str(x["unit"])
    return "items"


def as_series(rows, shown: list[str] | None) -> dict:
    """``simulate | show r, y, e, u | as series``: elapsed seconds on the x axis, each series with its role."""
    doc = rows.doc or {}
    if not rows.rows:
        return {"shape": "series", "times": [], "step": 0, "series": [], "unit": "", "empty": doc.get("empty") or "no run"}
    if doc.get("steps"):                                     # (simulate steps: a level series a step, its words its name)
        times = [r["time"] for r in rows.rows]
        unit = doc.get("unit") or "items"
        out = [{"name": n, "values": [r[n] for r in rows.rows], "kind": "level", "reading": "y", "unit": unit}
               for n in doc["steps"]]
        res = doc.get("result")                              # (the setpoint r of the newest step's test, in every pane)
        if res is not None:
            out.append({"name": "r", "values": [None if v is None else round(float(v), 6) for v in res.series["r"]][
                :len(times)], "role": "r", "kind": "level", "reading": "r", "unit": unit})
        return {"shape": "series", "times": times, "step": times[1] - times[0] if len(times) > 1 else 0, "series": out,
                "unit": "", "x": "elapsed"}
    times = [r["time"] for r in rows.rows]
    names = shown or ["r", "y", "e", "u"]
    res = doc.get("result")
    unit = res.plan.stock if res is not None else ""
    stock_unit = res.plan.unit if res is not None else "items"      # (y's own: a wait's hours, a queue's items)
    out = []
    label = doc.get("label") or ""
    for n in names:
        if n not in rows.rows[0]:
            continue
        role = n if n in ("r", "y", "e", "u") else ("rate" if n in ("v", "d") else "level")
        name = (WORDS.get(n, n) if not doc.get("before") else f"{WORDS.get(n, n)}, {label}")
        out.append({"name": name, "values": [r[n] for r in rows.rows], "role": role, "kind": "level" if role in (
            "r", "y", "e", "level") else "rate", "reading": n, **({"unit": stock_unit} if role in ("r", "y") else
                             {"unit": (doc.get("units") or {}).get(n) or "items"} if role == "level" else {})})
    step = times[1] - times[0] if len(times) > 1 else 0
    del unit
    return {"shape": "series", "times": times, "step": step, "series": out, "unit": "", "x": "elapsed"}


def definition_rows():
    """``definition`` with a design bound: the design's YAML at its step, as its file holds it."""
    from ..modelquery.rows import LITERAL, Rows, col
    from ..modelquery.rows import COMPUTED
    from .record import tried
    b = bound.get()
    text = b.step["yaml"]
    st, newest = b.step, b.steps[-1]
    if b.preview is not None:
        from .file import dump
        text = dump(b.design)
    row = {"text": text, "id": b.name, "name": b.name, "goal": b.steps[0].get("goal"), "step": st["n"],
           "of": newest["n"], "said": st.get("said"), "by": st.get("by"), "rung": st.get("rung"),
           "epoch": st.get("epoch"), "verdict": st.get("verdict") or "", "verdict_said": st.get("verdict_said") or "",
           "shown": (f"step {st['n']}, the newest" if st["n"] == newest["n"] else
                     f"step {st['n']} of {newest['n']}: an earlier step, as it was then (5 The steps: Back makes it "
                     f"the newest; a click on step {newest['n']} shows the newest again)")}
    if b.preview is not None:
        from .record import tried_move
        from .moves import parse
        op, args = parse(b.typed)
        res, now, _ = tried(b.now)
        r = tried_move(b.now, res, now, op, args)
        row.update(shown=f"a preview of {b.typed} on step {st['n']}: not recorded until Make (4 What you could do next)",
                   said=b.preview.said, verdict=r.get("verdict") or "", verdict_said=r.get("verdict_said") or "")
    elif b.refused:
        row.update(shown=f"step {st['n']}, the newest; {b.typed} cannot be made: {b.refused}")
    cols = [col("text", cls=LITERAL), col("id", cls=LITERAL)]
    cols += [col(c, "number" if c in ("step", "of", "epoch") else "text", cls=COMPUTED)
             for c in ("name", "goal", "step", "of", "said", "by", "rung", "epoch", "verdict", "verdict_said", "shown")]
    return Rows("definition", cols, [row], doc={"format": "yaml", "text": text})


def scores_rows(prev):
    from ..modelquery.rows import COMPUTED, Rows, col
    from . import scores as sc
    from .record import tried
    cols = [col(c, "number" if c in ("now", "before_value") else "text", cls=COMPUTED)
            for c in ("score", "now", "said", "before", "before_value", "better")]
    b = bound.get()
    if not isinstance(b, Binding) or prev is None or not prev.rows:
        return Rows("scores", cols, [], doc={"empty": (prev.doc or {}).get("empty") if prev is not None else NEEDS})
    res = prev.doc["result"]
    _, now, _ = tried(b.design) if not prev.doc.get("before") else (None, sc.scores(res), None)
    pb = b.before()
    before = tried(load_text(pb["yaml"]))[1] if pb else None
    rows = sc.table(now, before)
    th = sc.thresholds(res)
    for r in rows:
        k = next((k for k, w in sc.WORDS.items() if w == r["score"]), None)
        c = sc._cmp(k, r["now"], r["before_value"], th.get(k) or 0.0) if before and (k in sc.JUDGED or k == "windup") else 0
        r["better"] = "better" if c > 0 else "worse" if c < 0 else ""
        r["before"] = r["before"] or ("—" if not before else "")
    return Rows("scores", cols, rows)


def marks_rows(prev):
    from ..modelquery.rows import COMPUTED, Rows, col
    cols = [col("time", "number", cls=COMPUTED, unit="s"), col("said", "text", cls=COMPUTED), col("kind", "text", cls=COMPUTED)]
    if prev is None or not prev.rows:
        return Rows("marks", cols, [])
    res = prev.doc["result"]
    return Rows("marks", cols, [{"time": m["at"], "said": m["said"], "kind": m["kind"]} for m in res.plan.marks])


def candidates_rows(part: str | None):
    from ..modelquery.rows import COMPUTED, Rows, col
    from . import scores as sc
    from .record import next_moves
    cols = [col(c, "text", cls=COMPUTED) for c in ("id", "move", "said", "kind", "part", "verdict", "verdict_said")]
    cols += [col(k, "number", cls=COMPUTED) for k in ("missed", "offset", "swings", "rebound")]
    cols += [col(f"{k} said", "text", cls=COMPUTED) for k in ("missed", "offset", "swings", "rebound")]
    cols += [col("verbs", "list", cls=COMPUTED)]
    b = bound.get()
    if not isinstance(b, Binding):
        return Rows("candidates", cols, [], doc={"empty": f"candidates {NEEDS}" if b in (None, NEEDS) else str(b)})
    if b.version is not None and b.version != b.steps[-1]["n"]:
        return Rows("candidates", cols, [], doc={"empty": f"Step {b.version} is an earlier step: the next moves are made "
                                                          f"from the newest ({b.steps[-1]['n']}). Back to step "
                                                          f"{b.version} in 5 The steps makes it the newest."})
    got = next_moves(b.p, b.name, part or None, b.version)
    rows = []
    typed = []
    if b.typed:                                          # (the move typed, first: tried, with Make, or why not)
        from .moves import MoveError, parse
        from .record import tried, tried_move
        try:
            op, args = parse(b.typed)
            res, now, _ = tried(b.now)
            r = tried_move(b.now, res, now, op, args) if op not in ("back-to", "expand", "edit") else {
                "id": b.typed, "said": b.typed, "kind": "design", "verdict": "", "verbs": ["make"],
                "verdict_said": "made from the steps (Make records it)"}
            if op == "edit":
                r = {"id": b.typed, "said": b.typed, "verdict": "refused", "verbs": [], "verdict_said": b.refused or ""}
        except MoveError as e:
            r = {"id": b.typed, "said": b.typed, "verdict": "refused", "verbs": [], "verdict_said": str(e)}
        r = {**r, "typed": True}
        typed = [r]
    for r in typed + [r for r in got["rows"] if not typed or r["id"] != typed[0]["id"]]:
        x = {k: r.get(k) for k in ("id", "said", "kind", "part", "verdict", "verdict_said")}
        x["id"] = f"{b.name}|{r['id']}"                    # (the action set's id: the design, then the move's words)
        x["move"] = r["id"]
        x.update({k: r.get(k) for k in ("missed", "offset", "swings", "rebound")})
        x.update({f"{k} said": r.get(f"{k}_said") for k in ("missed", "offset", "swings", "rebound")})
        x["verbs"] = ["make"]
        if r.get("verdict") == "refused":
            x["verbs"] = []
        if r.get("typed"):
            x["move"] = f"{r['id']} (typed)"
        rows.append(x)
    del sc
    from .moves import complete
    done = complete(b.now, b.line, len(b.steps)) if b.typed else []
    return Rows("candidates", cols, rows, doc={"complete": [{"text": t, "said": w} for t, w in done]})


def tunables_rows(part: str | None):
    """``tunables [PART]``: the numbers of the clicked block (every block's with none) a person may tune, each with the
    move that sets it; a number changed on the page is that move typed (a preview, until Make)."""
    from ..modelquery.rows import COMPUTED, Rows, col
    from .moves import tunables
    cols = [col(c, "number" if c == "value" else "text", cls=COMPUTED) for c in ("part", "key", "value", "type", "move", "said")]
    b = bound.get()
    if not isinstance(b, Binding):
        return Rows("tunables", cols, [], doc={"empty": f"tunables {NEEDS}" if b in (None, NEEDS) else str(b)})
    if not b.newest:
        return Rows("tunables", cols, [], doc={"empty": "an earlier step: its numbers are tuned from the newest"})
    rows = tunables(b.now, part)
    return Rows("tunables", cols, rows, doc={"empty": f"{part} has no number to tune" if part else "no block has a number to tune"})


# ---- the action set: POST /api/loop-design/NAME/VERB

def act(p, name: str, verb: str, body: dict, who: str | None) -> dict:
    """A button's answer (``make``, ``step``, ``back``, ``expand``), by the person signed in (a public reader is refused
    before this is called, as every write)."""
    from . import record as R
    from .moves import parse
    maker = R.maker_page(who)
    if verb not in VERBS:
        raise DesignError(f"no verb {verb}: {', '.join(VERBS)}")
    if verb == "make":
        words = str(body.get("id") or "")
        if "|" in words:
            words = words.split("|", 1)[1]
        if words.strip() == "expand":
            return R.expand(p, name, maker, str(body.get("why") or "made on the page"))
        if words.strip().startswith("back-to "):
            return R.back(p, name, int(words.split()[1]), maker)
        op, args = parse(words)
        return R.step(p, name, op, args, maker, str(body.get("why") or "made on the page"))
    if verb == "step":
        words = str(body.get("input") or body.get("id") or "").strip()
        if words.startswith("back-to "):
            return R.back(p, name, int(words.split()[1]), maker)
        if words == "expand":
            return R.expand(p, name, maker)
        op, args = parse(words)
        if op == "edit":
            raise DesignError("edit is not made on the page: edit the file, then `ergostat loop-design step NAME edit`")
        return R.step(p, name, op, args, maker, str(body.get("why") or "typed on the page"))
    if verb == "back":
        return R.back(p, name, int(body.get("id") if body.get("id") is not None else body.get("input")), maker)
    return R.expand(p, name, maker)
