"""``GET /api/dashboards`` and ``GET /api/dashboard/NAME`` (SPEC §4f): a dashboard's every panel in one answer, each
built by the very function its own endpoint calls (``server._answer`` on the same path and parameters), all on one
snapshot, so a panel says exactly what its endpoint would at that moment.

Each panel has its own time limit. One past it answers ``{"pending": true, "moment": N}`` and keeps being worked
out on the dashboard's pool, so a poll naming ``moment=N`` gets it (with the other panels of that moment). The pool
is bounded by hard maxima here (never read from config): ``THREADS`` threads, ``WAITING`` jobs waiting; past that a
panel answers ``{"pending": true, "busy": true}`` and nothing is queued. Python threads cannot be killed: what is
promised is that a job waiting unasked for ``DROP`` seconds is dropped before it starts, and that no more than
``THREADS`` are ever running."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import threading
import time
from collections import OrderedDict
from urllib.parse import quote

from ..spec.dashboards import COMPONENTS, MOST, PAGES, bound, plain, plain_panel, query, sent
from ..spec.ir import Dashboard, Panel

LIMIT = 0.3           # s: one panel's own running time before it answers pending
BATCH = 0.4           # s: the whole batch's panels, after the snapshot: the rest answer pending
THREADS = 2           # the pool's threads, at most (a hard maximum: lesson 4)
WAITING = 2 * MOST    # jobs waiting, at most: a request's own panels (MOST at most) always fit on a pool
                      # holding one other dashboard's worth or less (an idle one among them): busy is overload
KEPT = 30.0           # s: a finished panel, and its moment's snapshot, kept for a poll naming that moment
DROP = 6.0            # s: a waiting job no poll has asked for in this long is dropped before it starts
MOMENTS = 8           # moments kept at once
JOBS_KEPT = 256       # finished panels kept at once (the oldest go first)
PATHS = {"chart": "series", "states": "items-flow", "cycle-time": "items-flow"}
# each group's kinds of panel → the endpoint that answers them (the path after /api/; a group's own block)
PATHS.update({"ladder": "agents", "agents": "agents", **{k: "agents/{agent}" for k in (
    "agent-what", "agent-definition", "agent-place", "agent-runs", "agent-log")}})   # agents
PATHS.update({"projections": "items-overview", "items-by-projection": "items", "projection-now": "items-flow",
              "projection-model": "projections/{projection}",
              "projection-summary": "items",
              "item-list": "items", "item-why": "why", "item-summary": "items/{item}",
              "item-relations": "items/{item}", "item-fields": "items/{item}", "item-refused": "items/{item}",
              "item-state-timeline": "items/{item}", "item-field-chart": "items/{item}",
              "item-events-histogram": "items/{item}",
              **{k: k for k in ("projection-fields", "item-compare")}})   # items
PATHS.update({"events": "events", "goal-crossings": "loops/{goal}", "goal-decisions": "loops/{goal}"})   # record
PATHS.update({"diagram-projections": "graph",
              "goal-runbook": "loops/{goal}", "goal-parts": "loops/{goal}", "goal-control": "loop-control",
              "goal-error": "loops/{goal}", "goal-acting": "loops/{goal}",
              "goal-measure": "loops/{goal}"})   # attention
PATHS.update({"runs": "runs", "costs": "costs"})   # overview
# a kind whose endpoint is asked with words of its own, besides its parameters (KIND → query)
# a kind whose system: is worked out here (its endpoint takes none): its rows those the system contains
SCOPED_HERE = ("agents", "ladder", "chart", "projections", "runs")
FIXED = {"diagram-projections": {"view": ["process"]},
         "item-field-chart": {"history": ["all"], "last": ["200"]},   # (its fields' latest changes: what it charts)
         "item-events-histogram": {"buckets": ["30"]},  # (its events counted per bucket, never its events whole)
         **{k: {"n": ["1"], "shown": ["1"]} for k in ("projection-summary",)}}   # (its frame alone)


def default(spec) -> Dashboard:
    """The model's own dashboard: each top system's ``show:`` measures (else its goals' measures) and its goals."""
    d = Dashboard("default", "The model's dashboard", "each top system's measures and its goals, as the model declares them")
    if spec is None:
        return d
    for s in spec.subsystems(None):
        goals = sorted(g for g, x in spec.goals.items() if s in spec.chain(x.system))
        refs = [str(r) for r in spec.show.get(s, [])] or list(dict.fromkeys(str(spec.goals[g].of) for g in goals))[:5]
        if refs:
            d.panels.append(Panel("chart", f"{s}: its measures", "m", params={"refs": refs}))
        if goals:
            d.panels.append(Panel("table", f"{s}: its goals", "m", params=goals_table(s)))
    d.panels = d.panels[:MOST]
    return d


GOALS = ("show name, open loop, state, why, keeps, value, how far, y over window, allowed lo, allowed hi, urgency "
         "| sort urgency, name | as table")


def goals_table(system: str) -> dict:
    """A system's goals as a table of the model query's readings (the goals kind it replaced: deleted)."""
    return {"query": {"model": f"{system} | where kind = goal | {GOALS}"},
            "draw": {"columns": [{"name": "name", "title": "goal", "format": "link", "to": "goal"},
                                 {"name": "open loop", "title": "", "none": ""}, {"name": "state", "title": "status"},
                                 {"name": "why", "none": ""}, {"name": "keeps"},
                                 {"name": "value", "title": "now", "format": "number"}, {"name": "how far", "none": ""},
                                 {"name": "y over window", "title": "over the window", "format": "sparkline",
                                  "range": ["allowed lo", "allowed hi"]}], "flex": "why"}}


def find(p, name: str | None) -> Dashboard | None:
    spec = getattr(p.model, "spec", None)
    if name == "default":
        return default(spec)
    return (getattr(spec, "dashboards", None) or {}).get(name or "")


def listing(p) -> list[dict]:
    spec = getattr(p.model, "spec", None)
    ds = [default(spec), *(getattr(spec, "dashboards", None) or {}).values()]
    return [{"name": d.name, "title": d.title, "description": d.description, "panels": len(d.panels),
             "window": d.window, "declared": d.name != "default", "nav": d.nav, "page": d.page,
             "projection": d.projection, "role": d.role, "system": d.system} for d in ds]


def words_of(p, d: Dashboard, one) -> dict:
    """The address's words a dashboard's ``$WORD`` panels take: its page's (``agent=NAME``, as asked); a projection's
    own, or one named as a projection, that projection; a projection's show dashboard, the item asked for; and the
    system it is drawn in (``system=``, as asked; else the system it is written in, "" the top level)."""
    spec = getattr(p.model, "spec", None)
    out = {"system": one("system") if one("system") is not None else (d.system or "")}
    local = d.name.split(".", 1)[1] if d.system and d.name.startswith(d.system + ".") else d.name
    if d.projection:
        out["projection"] = d.projection
    elif d.page is None and spec is not None and local in spec.items:
        out["projection"] = local
    for word in {*PAGES.get(d.page or "", ()), "item" if d.role == "show" else None, "projection"} - {None}:
        if word not in out and one(word):
            out[word] = one(word)
    return out


def kinds() -> dict:
    """``GET /api/panel-kinds``: every kind of panel and the parameters it takes (spec/dashboards.py KINDS), each with
    what it is (``text``, ``number``, ``flag``, ``list``, or ``choice`` with its words) and the one it cannot do
    without: what the page's panel editor offers for a panel's settings."""
    from ..spec import dashboards as sd
    return {**_kinds(), "row": {"about": sd.ROW_ABOUT, "row": True,     # (a row of the panels: not a kind of panel)
                                "params": {k: {"type": t, "about": a} for k, (t, a) in sd.ROW_OPTIONS.items()}}}


def _kinds() -> dict:
    from ..spec import dashboards as sd
    return {kind: {"about": sd.ABOUT[kind], "needs": sd.NEEDS.get(kind), "instead": sd.INSTEAD.get(kind),
                   "params": {k: option(kind, k) for k in sorted(params)},
                   **({"draw": {k: draw_option(kind, k) for k in sd.DRAW[kind]}} if kind in sd.DRAW else {}),
                   "shared": {k: option(kind, k) for k in ("title", "note", "size", "fit", "quiet", "views", *behaviours(kind))}}
            for kind, params in sd.KINDS.items()}


def draw_option(kind: str, k: str) -> dict:
    """One of a component's ``draw:`` options, as the editor's "How it is drawn" form draws it: its type and what it
    does; the words it may be (``many``: a list of them); ``column``, when it names a column of the answer; and, on a
    diagram, the views it is drawn in (``views``), with a layout's words by view (``by_view``)."""
    from ..spec import dashboards as sd
    ty, about = sd.DRAW[kind][k]
    words = sd.DRAW_WORDS.get(kind, {}).get(k) or sd.DRAW_OFFERS.get(kind, {}).get(k)
    out = {"type": ty, "about": about, **({"words": list(words), "many": ty == "list"} if words else {}),
           **({"column": True} if k in sd.DRAW_COLUMNS.get(kind, ()) else {})}
    if kind == "diagram":
        out["views"] = [v for v, ks in sd.DRAW_VIEWS.items() if k in ks]
        if k == "layout":
            out["by_view"] = {v: list(ws) for v, ws in sd.LAYOUTS.items()}
    return out


def behaviours(kind: str) -> tuple:
    """The behaviours a kind takes (spec/dashboards.py ON_EVENTS): what its editor offers beside its words."""
    from ..spec import dashboards as sd
    return (*(("on",) if kind in sd.CLICKED | sd.DRAGGED | sd.HOVERED else ()),
            *(("axis",) if kind in sd.SHARED_AXIS else ()), "repeat", *(("live",) if kind in sd.LIVE else ()))


def option(kind: str, k: str) -> dict:
    """One option of a kind, as the editor's form draws it: its type (spec/dashboards.py OPTIONS), what it does, and
    for a choice its words (one, or many when it is a list)."""
    from ..spec import dashboards as sd
    ty, about = sd.option_of(kind, k)
    words = sd.CHOICES.get(k) or getattr(sd.CHECKS.get(kind, {}).get(k), "words", None) or sd.WORDS.get(k) or \
        (tuple(sd.KINDS) if k == "panel" else None)
    if ty == "choice" and not words:
        raise KeyError(f"{kind}.{k}: a choice with no words")
    return {"type": ty, "about": about, **({"words": list(words), "many": k in sd.LISTS} if ty == "choice" else {})}


class _Job:
    def __init__(self, run):
        self.run, self.asked, self.started, self.ended = run, time.monotonic(), None, None
        self.done = threading.Event()
        self.answer = self.error = None


class Board:
    """One server's moments and jobs, under one lock: every read-decide-write of them holds it throughout."""

    def __init__(self):
        self.lock = threading.Lock()
        self.moments: OrderedDict = OrderedDict()     # seq → (kept at, snapshot, window, at, model mtime)
        self.jobs: dict = {}                          # (seq, dashboard, index, declaration) → _Job
        self.waiting: list = []                       # keys, in turn
        self.threads = 0

    def moment(self, live, p, window: float, at: float | None, asked: int | None):
        """The snapshot of the moment asked for, while it is kept and the model is the same; else the moment's own."""
        now = time.monotonic()
        with self.lock:
            for k in [k for k, v in self.moments.items() if now - v[0] > KEPT]:
                del self.moments[k]
            ended = sorted((j.ended, k) for k, j in self.jobs.items() if j.ended is not None)
            for _, k in ended[:max(0, len(ended) - JOBS_KEPT)] + [x for x in ended[-JOBS_KEPT:] if now - x[0] > KEPT]:
                self.jobs.pop(k, None)
            got = self.moments.get(asked) if asked is not None else None
            if got is not None and got[2:] == (window, at, live.mtime):
                return got[1], asked
        snap, seq = live.moment(p, window, at)
        with self.lock:
            self.moments[seq] = (now, snap, window, at, live.mtime)
            self.moments.move_to_end(seq)
            while len(self.moments) > MOMENTS:
                self.moments.popitem(last=False)
        return snap, seq

    def submit(self, key, run) -> _Job | None:
        """The job for this key: the one already there (asked again), else a new one; None when the pool is full."""
        with self.lock:
            job = self.jobs.get(key)
            if job is not None:
                job.asked = time.monotonic()
                return job
            if len(self.waiting) >= WAITING:
                return None
            job = self.jobs[key] = _Job(run)
            self.waiting.append(key)
            if self.threads < THREADS:
                self.threads += 1
                threading.Thread(target=self._work, name="dashboard-panel", daemon=True).start()
            return job

    def _work(self) -> None:
        while True:
            with self.lock:
                while self.waiting:
                    key = self.waiting.pop(0)
                    job = self.jobs.get(key)
                    if job is None:
                        continue
                    if time.monotonic() - job.asked > DROP:          # no one asks for it any more: never started
                        del self.jobs[key]
                        job.error, job.ended = "dropped", time.monotonic()
                        job.done.set()
                        continue
                    job.started = time.monotonic()
                    break
                else:
                    self.threads -= 1
                    return
            try:
                job.answer = job.run()
            except Exception as e:                    # one panel that cannot be answered leaves the others
                job.error = f"{type(e).__name__}: {e}"
            finally:
                job.run, job.ended = None, time.monotonic()      # its snapshot let go: only the answer is kept
                job.done.set()


_BOARD_LOCK = threading.Lock()


def _board(live) -> Board:
    with _BOARD_LOCK:
        b = getattr(live, "_dashboards", None)
        if b is None:
            b = live._dashboards = Board()
        return b


def stamp(answer) -> str:
    return hashlib.blake2b(json.dumps(answer, sort_keys=True, default=str).encode(), digest_size=8).hexdigest()


def _run(live, p, panel: Panel, q: dict, snap):
    from .server import _answer
    if panel.panel == "note":
        return {"text": panel.params.get("text", "")}
    if panel.panel == "diagram":                   # its model query (modelquery/), asked as the page asks it
        x = panel.params["query"]
        words = {k: v for k, v in x.items() if k not in ("model", "id", "params")}
        system = panel.params.get("system")
        if isinstance(system, str) and not system.startswith("$"):
            words.setdefault("system", system)
        words = {k: v for k, v in {**words, **(x.get("params") or {})}.items()
                 if not (isinstance(v, str) and v.startswith("$"))}
        asked = {"queries": [{"id": "diagram", "source": "model", "text": x["model"], "params": words}],
                 "since": float((q.get("since") or [86400])[0])}
        return _answer(live, "query", {"q": [base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()]}, p, snap)
    if panel.panel == "log":                       # the record's events, as the event query finds them (D3)
        x = panel.params["query"]
        asked = {"query": x["events"], "n": x.get("n", 80), **{k: x[k] for k in ("item", "system", "match") if x.get(k)}}
        return _answer(live, "events", {**q, **query(asked)}, p, snap)
    if panel.panel in COMPONENTS:                  # a component's query (a preset's written out), as the page asks it
        from ..query.presets import expand
        flat = [{k: v for k, v in q.items() if k != "id"} | {"id": q["id"]} for q in expand(panel.params["query"])]
        asked = {"queries": flat, "since": float((q.get("since") or [86400])[0])}
        return _answer(live, "query", {"q": [base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()]}, p, snap)
    if panel.panel == "query":                     # a kept draft's panel: its queries, as the page asks them
        from ..query.presets import charted
        flat, wanted = sent(charted(panel.params["queries"]))
        asked = {"queries": flat, "since": float((q.get("since") or [86400])[0])}
        got = _answer(live, "query", {"q": [base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()]}, p, snap)
        if isinstance(got, dict) and isinstance(got.get("results"), list):   # each written query's answer, by its id
            by = {r.get("id"): r for r in got["results"] if isinstance(r, dict)}
            got = {**got, "results": [{**by[went], "id": mine} for mine, went in wanted if went in by]}
        return got
    if panel.panel not in PATHS:                   # drawn by the page from its parameters alone (a legend)
        return {k: v for k, v in panel.params.items() if k not in ("fit", "quiet")}
    system = panel.params.get("system")
    contains = _contains(p, system) if isinstance(system, str) and system and not system.startswith("$") else None
    if panel.panel == "chart" and not panel.params.get("refs"):     # a system's: its stocks and flows
        parts = panel.params.get("parts")             # stocks or flows alone: each its own chart
        refs = [f"{k}.{r['name']}" for k, plural in (("stock", "stocks"), ("flow", "flows")) if parts in (None, plural)
                for r in (contains or _contains(p, "") or {}).get(plural, [])][:8]
        panel = dataclasses.replace(panel, params={**panel.params, "refs": refs})
    path, asked = PATHS[panel.panel], {k: v for k, v in panel.params.items()
                                       if k not in ("fit", "quiet", "counts", "views", "filter", "controls", "parts",
                                                    "compact")
                                       and not (k == "system" and panel.panel in SCOPED_HERE)}
    for k in [k for k in asked if "{" + k + "}" in path]:   # a path naming one thing (agents/{agent}): it, not a query
        path = path.replace("{" + k + "}", quote(str(asked.pop(k)), safe=""))
    got = _answer(live, path, {**q, **FIXED.get(panel.panel, {}), **query(asked)}, p, snap)
    if panel.panel in ("agents", "ladder") and isinstance(got, dict) and contains is not None:
        mine = {r["name"] for k in ("agents", "blocks") for r in contains.get(k, [])}   # an agent: its block's name too
        got = {g: v for g, v in got.items() if g in mine}
    return got


def _contains(p, system: str | None) -> dict | None:
    """What a system contains (spec/scope.py), by plural: None when the model has no such system."""
    from ..spec.scope import scope
    spec = getattr(p.model, "spec", None)
    if spec is None or system is None:
        return None
    got = scope(spec).get(system)
    return got["contains"] if got else None


def answer(live, p, name: str | None, q: dict, wait: bool = False) -> dict | None:
    """The dashboard and each panel's answer, of one moment. ``wait``: every panel worked out here, however long
    (a caller that cannot poll)."""
    from .server import _window
    d = find(p, name)
    if d is None:
        return None
    one = lambda k: (q.get(k) or [None])[0]       # noqa: E731
    words = words_of(p, d, one)                    # in place of a page that takes a name: the address's, as agent=NAME
    if words:
        d = dataclasses.replace(d, panels=[bound(x, words) for x in d.panels])
    if one("plain") == "1":                        # its declaration alone: a page whose panels ask for themselves
        return plain(d) if d.name != "default" else {**plain(d), "declared": False}
    window = _window(q) if one("since") else (d.window or _window({}))
    at = asked = None
    try:
        at = float(one("at")) if one("at") else None
    except ValueError:                             # as every answer reads it: not a time, now
        pass
    try:
        asked = int(one("moment")) if one("moment") else None
    except ValueError:                             # not a moment's number: a new moment
        pass
    board = _board(live)
    snap, seq = board.moment(live, p, window, at, asked)
    base = {"since": [str(window)], **({"at": [str(at)]} if at is not None else {})}
    have = (one("have") or "").split(",")
    began = time.monotonic()
    jobs: list = []
    for i, panel in enumerate(d.panels):
        run = lambda panel=panel: _run(live, p, panel, base, snap)   # noqa: E731
        key = (seq, d.name, i, json.dumps(plain_panel(panel), sort_keys=True, default=str))   # moments are shared
        jobs.append(run if wait else board.submit(key, run))
    out = []
    for i, (panel, job) in enumerate(zip(d.panels, jobs, strict=True)):
        decl = plain_panel(panel)
        if wait:
            try:
                got, err = job(), None
            except Exception as e:
                got, err = None, f"{type(e).__name__}: {e}"
        elif job is None:
            out.append({"panel": decl, "pending": True, "busy": True, "moment": seq})
            continue
        else:
            while not job.done.is_set():
                now = time.monotonic()
                left = min(began + BATCH - now, LIMIT - (now - job.started) if job.started else LIMIT)
                if left <= 0:
                    break
                job.done.wait(min(left, 0.02))
            if not job.done.is_set():
                out.append({"panel": decl, "pending": True, "moment": seq})
                continue
            got, err = job.answer, job.error
        if err is not None:
            out.append({"panel": decl, "error": err})
            continue
        s = stamp(got)
        out.append({"panel": decl, "stamp": s, **({"same": True} if i < len(have) and have[i] == s else {"answer": got})})
    head = plain(d) if d.name != "default" else {**plain(d), "declared": False}
    return {**{k: v for k, v in head.items() if k != "panels"}, "moment": seq, "at": snap.get("at"),
            "window": window, "panels": out}
