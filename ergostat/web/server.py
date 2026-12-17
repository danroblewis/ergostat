"""The web page's HTTP server (standard library, bound to 127.0.0.1; read only but for the owner accepting or dismissing a
proposal, or confirming, dismissing or superseding a decision, ``POST``). ``/`` is the page;
``/api/*`` returns what the command line shows, as JSON; ``/static/*`` the page's files (the React app built
into ``static/app``, web/ui); ``/api/file/PATH`` a file
an item names; every other address (``/goals``, ``/ticket/7``, a dashboard's ``/NAME``) is the page. The model is re-read when
``ergostat.toml`` changes, so the page follows the Supervisor's edits."""

from __future__ import annotations

import hashlib
import os
import html
import json
import mimetypes
import re
import secrets
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .. import aihold, graph, history, oldwords, series
from .. import model as mdl
from .. import state as st
from ..eventquery import QueryError
from ..remote.items import RemoteRefused
from ..reports.crash import noted as crash_noted
from ..series import off_stretches
from ..spec.dashboards import RESERVED
from ..spec.item_sets import BadSet

STATIC = Path(__file__).parent / "static"
GONE = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)    # the client went away mid-answer
EVENTS_MOST = 1000                   # the most events one answer carries (``n``); page through with ``after``
ISOLATE = os.environ.get("ERGOSTAT_ISOLATE") == "1"   # COOP/COEP on every answer: the page cross-origin isolated (Z3 in the browser; docs/solver/proposals/solver-backends.md)
FILE_LIMIT = 20 * 1024 * 1024        # a file an item names is shown up to this size
KEPT_MOST = 256                      # the answers kept (Live.keep): the least recently used goes first
SNAP_FRESH = 1.5                     # a live snapshot is made again when it is older than this (Live.moment) ...
SNAP_STALE = 30.0                    # ... and, while one request makes it, the others take the last up to this old
# every path but the server's own (/api, /static, /remote: spec/dashboards.py RESERVED) is the page, whose routes the
# model names: its dashboards, its materializations and their items, then ergostat's own pages (web/ui/src/lib/routes.ts, SPEC §4f)
UNCOUNTED = ("ergostat.unexplained",)   # built-ins whose objects only a stock that lists them makes (modelling's events
#                                     loop, with ai: true): none, the nav bar's count is none, never a 0 read as "all done"
NOT_PAGES = ("/favicon.ico", "/robots.txt")   # what browsers and crawlers ask for by themselves: never the page
APP = "app/index.html"               # the page: the React app (web/ui), built into static/app


_VERSIONS: dict = {}                 # a static file's version, by name: (mtime, size, hash of its content)
_APP_CSS = re.compile(r'<link rel="stylesheet"[^>]* href="(/static/app/[\w./-]+)">')
FOREVER = "public, max-age=31536000, immutable"


def _item_cost(p, m, fields: dict, until: float) -> dict | None:
    """What the runs that took an item cost (its lease's history names every take, a rolled-up one too, SPEC §9.5):
    their totals, how many took it, and ``ai``, whether any of them is an AI block (an ai, narrow-ai or decision rung,
    or a block the model no longer has: the worst case). ``unknown`` counts only those blocks' runs: a program's failed
    run had no session to spend. A run not ended yet is counted in ``taken``, never as $0. None when no run took it."""
    from ..costs import record as costs
    lease = fields.get("lease") if isinstance(fields.get("lease"), dict) else {}
    taken = {h["run"]: (h.get("block"), float(h.get("taken") or 0)) for h in lease.get("history") or []
             if isinstance(h, dict) and h.get("run")}
    if not taken:
        return None
    since = min(t for _, t in taken.values())
    ends = {b: [costs.numbers(e) for e in costs.ended(p, since, until, b) if e.get("causedby") in taken]
            for b in {b for b, _ in taken.values() if b}}
    ai = [b for b in ends if b not in m.agents or m.agents[b].rung in (1, 2, 3)]
    return {**costs.totals([r for rs in ends.values() for r in rs]), "taken": len(taken), "ai": bool(ai),
            "unknown": costs.totals([r for b in ai for r in ends[b]])["unknown"]}


def _agent_place(p, spec, b, at: float) -> dict:
    """An agent's block in the model, for its page: its system and mode, the blocks it commands and those that command
    it, and the items it is working now (their lease held by one of its runs), with the Items page's set of them. A
    count that cannot be read is None, said as not known, never 0."""
    from ..spec.item_sets import ItemSet, taken_by
    to_it = {o.name for o in spec.blocks.values() for rs in o.outputs.values() for r in rs if r.kind == "block" and r.name == b.name}
    out = {"system": b.system, "mode": b.mode, "goal": b.goal,
           "commands": sorted({r.name for rs in b.outputs.values() for r in rs if r.kind == "block"}),
           "commanded_by": sorted(to_it | {r.name for r in b.inputs.values() if r.kind == "block"})}
    if b.takes:
        x = ItemSet(b.takes.kind, taken=b.name)
        try:
            n = len(taken_by(p.events, spec, x, at))
        except Exception:                                # said as not known on the page
            n = None
        out["working"] = {"n": n, "materialization": x.kind, "set": x.params()}
    return out


def asset_version(name: str) -> str | None:
    """A static file's version: a hash of its content, kept until the file changes (its mtime or size). The page
    references every file with it (``/static/NAME?v=VERSION``), so an update changes the address the browser asks
    for, and a file asked for with its current version may be kept by the browser for good."""
    f = STATIC / name
    try:
        st_ = f.stat()
    except OSError:
        return None
    got = _VERSIONS.get(name)
    if got and got[:2] == (st_.st_mtime_ns, st_.st_size):
        return got[2]
    v = hashlib.blake2b(f.read_bytes(), digest_size=6).hexdigest()
    _VERSIONS[name] = (st_.st_mtime_ns, st_.st_size, v)
    return v


def versioned(name: str) -> str:
    """The address of a static file, with its version."""
    v = asset_version(name)
    return f"/static/{name}?v={v}" if v else f"/static/{name}"


def is_page_path(path: str) -> bool:
    """``path`` (as sent, still encoded) is one of the page's own addresses: anything not under the server's own."""
    return path in ("", "/") or (path[:1] == "/" and path.split("/")[1] not in RESERVED and path not in NOT_PAGES)


def went_away(path: str, size: int, e: BaseException) -> None:
    """A client that hung up before its answer was written: one quiet line on stderr (the runner's log)."""
    import sys
    print(f"{time.strftime('%H:%M:%S')} web: the client went away before {path.split('?')[0]} was sent "
          f"({size // 1024} KB, {type(e).__name__})", file=sys.stderr, flush=True)


SLOW_S = 2.0                         # an answer longer than this (queue wait and work) is a line in the runner's log
WAITED_MOST = 60.0                   # a GET queued longer than this is dropped: whoever asked has given up


class WebLog:
    """The page server's slow answers and dropped requests: one line each on stderr (the runner's log), and the
    last ten minutes' counts by path for ``/api/status`` (``web``), kept for the newest 2,000 at most."""

    def __init__(self):
        import collections
        self._seen: collections.deque = collections.deque(maxlen=2000)     # (monotonic time, "slow" or "dropped", path)
        self._lock = threading.Lock()

    def note(self, kind: str, path: str, said: str) -> None:
        import sys
        print(f"{time.strftime('%H:%M:%S')} web: {kind} GET {path.split('?')[0]}: {said}", file=sys.stderr, flush=True)
        with self._lock:
            self._seen.append((time.monotonic(), kind, path.split("?")[0]))

    def recent(self, span: float = 600.0) -> dict | None:
        """``{"slow": {path: n}, "dropped": {path: n}}`` over ``span`` seconds, or None when nothing was slow."""
        cut, out = time.monotonic() - span, {"slow": {}, "dropped": {}}
        with self._lock:
            for at, kind, path in self._seen:
                if at >= cut:
                    out[kind][path] = out[kind].get(path, 0) + 1
        return out if out["slow"] else None


def left(conn) -> bool:
    """The client sent its request and then closed (FIN): a peek that does not wait finds the end, not bytes (a
    pipelined request's bytes are no end; nothing yet is BlockingIOError). Read before the answer is made, so nothing
    is built for nobody. No select(): it refuses sockets numbered 1024 and up. The timeout is 0 for the peek (with one
    set, Python waits for it before any recv, MSG_DONTWAIT or not). A check that cannot run serves the GET."""
    import socket
    try:
        was = conn.gettimeout()
        conn.settimeout(0)
        try:
            return conn.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
        finally:
            conn.settimeout(was)
    except BlockingIOError:
        return False
    except ConnectionError:                           # reset: gone
        return True
    except Exception:                                 # (cannot tell: answer it)
        return False


def md_page(name: str, text: str) -> bytes:
    """A Markdown file opened in the browser, rendered with the page's own styles (the app's stylesheet) and the
    vendored marked and highlight.js: raw HTML in it is shown as text, never run; its relative links stay relative,
    so they open the files beside it."""
    data = json.dumps(text).replace("<", "\\u003c")
    try:
        css = _APP_CSS.findall((STATIC / APP).read_text())
    except OSError:                                   # (the app not built: the text, unstyled)
        css = []
    links = "".join(f'<link rel="stylesheet" href="{html.escape(c)}">' for c in css)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(name)}</title>
{links}</head>
<body class="file-page"><main class="md" id="doc"></main>
<script src="{versioned('marked.min.js')}"></script><script src="{versioned('highlight.min.js')}"></script>
<script>
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({{"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}})[c]);
marked.use({{ renderer: {{ html: (t) => esc(typeof t === "string" ? t : t.text || "") }} }});
const el = document.getElementById("doc");
el.innerHTML = marked.parse({data});
for (const a of el.querySelectorAll('a[href^="#/"]')) a.setAttribute("href", a.getAttribute("href").slice(1));   // an old page address
for (const c of el.querySelectorAll("pre code")) {{ try {{ hljs.highlightElement(c); }} catch (e) {{}} }}
</script></body></html>"""
    return page.encode()


class Live:
    """The project, with its model re-read when the file changes."""

    def __init__(self, project):
        import threading

        from ..reload import Settled
        self.p = project
        self.web = WebLog()
        self.mtime = self._mtime()
        self.watch = Settled(project.model)            # the files followed: taken once they settle (reload.py)
        self.errors: list[str] = []                    # the edited model's errors, while the last good one is shown
        self._loading = threading.Lock()               # one thread reads a changed model; the others answer meanwhile
        self._lock = threading.Lock()
        self._snaps: dict = {}
        self._seq = 0                      # the number of the last snapshot made (moment)
        self._making: dict = {}            # snapshots being made: one at a time for each moment, however many ask
        self._kept: OrderedDict = OrderedDict()   # the answers worked out, the least recently used first
        from .goal_work import GoalWork
        self.work = GoalWork()                    # per-goal work, in the background (goal_work.py)

    def cached(self, key):
        with self._lock:
            got = self._kept.get(key)
            if got is not None:
                self._kept.move_to_end(key)
            return got

    def keep(self, key, value) -> None:
        with self._lock:
            self._kept[key] = value
            self._kept.move_to_end(key)
            while len(self._kept) > KEPT_MOST:
                self._kept.popitem(last=False)

    def reloaded(self) -> None:
        """The model was changed here (a proposal accepted): take it as the one loaded."""
        self.mtime = self._mtime()
        self.watch.took(self.p.model)
        self.errors = []
        self._note()

    def _note(self) -> None:
        """Record the model's change, unless a runner is there to: it says which runs carried over the change, and a
        record made here first (the same fingerprint) would leave it nothing to record."""
        from ..runner import running_pid
        if not running_pid(self.p, wait=False):
            history.note(self.p)

    def _mtime(self):
        return mdl.stamp(self.p.model)

    def snapshot(self, p, window: float, at: float | None):
        """The state, shared by the requests of one moment: the page asks for several parts of it
        every few seconds, and each would otherwise estimate it all again. Kept 1.5s; a past
        moment (``at``) is kept until the model changes. Made once however many ask at once: on a
        long record, requests that each made their own (and kept making it after their clients gave
        up) were what left every later answer waiting. While one request makes the next, the others
        answer from the last (at most SNAP_STALE old) rather than wait: on a long run's record a
        snapshot took longer to make than it was kept, so every panel of a page waited on one in turn
        (2026-12-01: half of the page's request time was spent waiting here). A page's own read (``may_lag``) that
        finds it stale has the next made in a thread of its own and answers from the last at once, so no panel pays
        for making it (1.2 to 2 s a time on a long run, measured) unless there is none yet."""
        return self.moment(p, window, at)[0]

    def moment(self, p, window: float, at: float | None):
        """The snapshot, and its number: each snapshot made is numbered in turn, so two of one window are told apart
        by equality of their number, never by their times (a dashboard's panels and its later polls, dashboard_api)."""
        key = (window, at, self.mtime)
        import threading

        from ..spec.itemindex import lagging
        while True:
            with self._lock:
                got = self._snaps.get(key)
                if got and (at is not None or time.time() - got[0] < SNAP_FRESH):
                    return got[1], got[2]
                busy = self._making.get(key)
                if busy is None:                       # this request makes it; the others asking meanwhile wait for it
                    busy = self._making[key] = threading.Event()
                    if got and lagging() and time.time() - got[0] < SNAP_STALE:   # a page's read: made behind it, the
                        threading.Thread(target=self._make, args=(p, window, at, key, busy), daemon=True,  # last now
                                         name="ergostat-snapshot").start()
                        return got[1], got[2]
                    break
                if got and time.time() - got[0] < SNAP_STALE:   # (or take the last, a few seconds old, meanwhile)
                    return got[1], got[2]
            busy.wait(120)
        return self._make(p, window, at, key, busy)

    def _make(self, p, window: float, at: float | None, key, busy):
        """The snapshot made and kept; whoever waits for it let go."""
        try:
            snap = st.snapshot(p, window, at)
            with self._lock:
                if len(self._snaps) > 32:
                    self._snaps.clear()
                self._seq += 1
                self._snaps[key] = (time.time(), snap, self._seq)
                return snap, self._seq
        finally:
            with self._lock:
                self._making.pop(key, None)
            busy.set()

    def get(self):
        """The project, its model the last good one. A change to the files is read once they have settled, by one
        request while the others answer with the model as it was: every request after an edit reading the model at
        once, each again while the file had errors, was what left the page with no answers (reload.py)."""
        due = self.watch.due()
        if due is not None and self._loading.acquire(blocking=False):
            try:
                due = self.watch.due()
                if due is not None:
                    from ..reload import load_checked
                    fresh, errors = load_checked(self.p.model)
                    if fresh is None:
                        self.watch.refused(due)
                        self.errors = errors
                    else:
                        self.p.model = fresh
                        self.watch.took(fresh, due)
                        self.mtime, self.errors = self._mtime(), []
                        self._note()
            except Exception:                          # keep the last model that loaded
                pass
            finally:
                self._loading.release()
        return self.p


def _compute(p, spec, running: bool) -> dict:
    """Each of the model's pools' status as the running engine's last heartbeat gives it (SPEC §12s.4); None for a
    pool it does not give (no engine running, none written yet, or not connected), never a guess."""
    from ..watcher import beats
    got = next((b["compute"] for b in beats(p.dir) if isinstance(b.get("compute"), dict)), {}) if running else {}
    return {name: got[name] if isinstance(got.get(name), dict) else None for name in spec.compute}


def _edited(live: Live, p, running: bool) -> dict | None:
    """The edited model's errors, while the last good version runs (and is shown): the runner's, when one runs here,
    else the page's own."""
    from ..reload import banner, read_state
    got = read_state(p.dir) if running else None
    if got is None and live.errors:
        got = {"errors": live.errors, "banner": banner(live.errors)}
    if got is None:
        return None
    if not running:
        got = {**got, "banner": got["banner"].replace("still running", "still showing")}
    return {"errors": got["errors"], "banner": got["banner"]}


def _laws(p, spec) -> dict:
    """The external blocks' identified laws already fitted; a miss is fitted in a thread, and drawn on a later poll."""
    from ..numbers import external as ex
    if spec is None or not ex.blocks(spec):
        return {}
    got = ex.cached(p, spec)
    if got is None and p.dir not in _FITTING:
        _FITTING.add(p.dir)

        def fit():
            try:
                ex.laws(p, spec)
            except Exception:
                import logging
                logging.getLogger("ergostat").exception("identifying the external blocks' laws failed")
            finally:
                _FITTING.discard(p.dir)
        threading.Thread(target=fit, daemon=True, name="identify-laws").start()
    return ex.held(p, spec)       # (a law fitted kept while the next window is fitted, or has no fit: no flapping)


_FITTING: set = set()   # the projects whose laws are being fitted

def _window(q) -> float:
    from ..durations import parse_duration
    try:
        return parse_duration(q["since"][0]) if q.get("since") else st.WINDOW
    except ValueError:
        return st.WINDOW


def _set_alone(p, spec, q, one, at: float) -> dict:
    """A set of items and nothing of the page (the side panel's list, a chart's "still waiting"): from the index, as of
    ``at``, without the whole state, whose first estimate on a long record takes many seconds."""
    from ..spec import item_sets
    from ..spec import items as its
    want = item_sets.parse(q, at)
    n, offset = max(1, min(int(one("n") or its.LISTED), its.LISTED)), int(one("offset") or 0)
    got = item_sets.select(p.events, spec, want, until=at, n=n, offset=offset)
    k = spec.items[want.kind]
    return {**_as_listed({**got, "materializations": [{"name": k.name, "show": k.show}]}, None, 0, bool(one("shown"))), "materializations": []}


def _tail(path, n: int) -> list[str]:
    """The last ``n`` lines of a file, read from its end."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            return f.read().decode(errors="replace").splitlines()[-n:]
    except OSError:
        return []


def _lease_of(fields: dict) -> dict:
    """An item's lease, as its row shows it (SPEC §9.5): who holds it, until when, its attempts; not its history."""
    lease = fields.get("lease")
    if not isinstance(lease, dict):
        return {}
    return {"lease": {k: v for k, v in lease.items() if k != "history"}}


def _as_listed(got: dict, needle: str | None, per_kind: int, shown: bool, hide: str | None = None) -> dict:
    """The Items page's list: only the items matching its search (``q``, in the id or any field), the
    newest ``per_materialization`` of each materialization (how many matched is ``matched``), and with ``shown`` each item's
    fields cut to its kind's columns. A kind whose items carry large fields (the model's changes)
    otherwise made every refresh of the list hundreds of KB, most of it never shown. The systems in
    ``hide`` (comma-separated: the page's collapsed groups) send no items, only their kinds' counts."""
    from ..actions.record import ACTION, who
    items = [{**i, "fields": {**i["fields"], **who(i["fields"], i.get("state"))}} if i.get("materialization") == ACTION else i for i in got["items"]]
    if hide:
        gone = set(hide.split(","))
        items = [i for i in items if i.get("system") not in gone]
    if needle:                                       # a kind's name (or plain title) matched keeps all of its items
        low = needle.strip().lower()
        named = {k["name"] for k in got["materializations"] if low in f"{k['name']} {k.get('title') or ''}".lower()}
        text = lambda i: i["id"] + " " + json.dumps(i["fields"], separators=(",", ":"), ensure_ascii=False, default=str)   # noqa: E731
        items = [i for i in items if i.get("materialization") in named or low in text(i).lower()]
    matched: dict[str, int] = {}
    kept = []
    for i in items:
        k = i.get("materialization") or ""
        matched[k] = matched.get(k, 0) + 1
        if not per_kind or matched[k] <= per_kind:
            kept.append(i)
    if shown:                                        # (a waiting inbox item: all of it, its card's words)
        from ..spec.ir import INBOX
        show = {k["name"]: set(k["show"]) for k in got["materializations"]}
        kept = [i if i.get("materialization") == INBOX and i.get("state") == "waiting" else
                {**i, "fields": {**{f: v for f, v in i["fields"].items() if f in show.get(i.get("materialization") or "", ())},
                                 **_lease_of(i["fields"])}} for i in kept]
    return {**got, "items": kept, "matched": matched, "listed": len(got["items"])}


def _with_hidden(kinds: list) -> list:
    """Each kind with its ``hidden``: its count in each state the list leaves out (SPEC §5a, *Finished items*)."""
    from ..spec.items import hidden_states
    return [{**k, "hidden": {s: k["counts"][s] for s in hidden_states(k) if k["counts"].get(s)}} for k in kinds]


def _unfinished(p, spec, got: dict, kind: str | None, until: float, n: int, offset: int, pk: int,
                folded: set = frozenset()) -> dict:
    """The plain list without each kind's finished and dead items (SPEC §5a, *Finished items*): each kind's
    ``hidden`` (its count in each state left out), and its items paged by the index in its other states, never
    cut first and filtered after. The counts stay whole."""
    from ..spec import items as its
    hid = {k["name"]: its.hidden_states(k) for k in got["materializations"]}
    kinds = _with_hidden(got["materializations"])
    got = {**got, "materializations": kinds, "total": got["total"] - sum(sum(k["hidden"].values()) for k in kinds
                                                             if not kind or k["name"] == kind)}
    if not any(k["hidden"] for k in kinds if not kind or k["name"] == kind):
        return got
    vis = lambda k: [s for s in dict.fromkeys([*k["states"], *k["counts"]]) if s not in hid[k["name"]]]   # noqa: E731
    page = lambda name, states, n_, at: its.listing(p.events, spec, kind=name, until=until, n=n_, offset=at,   # noqa: E731
                                                    states=states)["items"]
    if kind:                                          # the chosen kind: its page in its other states
        k = next(k for k in kinds if k["name"] == kind)
        return {**got, "items": page(kind, vis(k), n, offset)}
    if pk:                                            # each kind's newest: those hiding something asked again (not folded)
        again = {k["name"] for k in kinds if k["hidden"] and k.get("system") not in folded}
        items = [i for i in got["items"] if not any(k["hidden"] and k["name"] == i.get("materialization") for k in kinds)]
        return {**got, "items": items + [i for k in kinds if k["name"] in again for i in page(k["name"], vis(k), pk, 0)]}
    each = [i for k in kinds for i in page(k["name"], vis(k) if k["hidden"] else None, offset + n, 0)]
    each += page("", None, offset + n, 0) if got.get("unmaterialized") else []                  # the items of no kind
    return {**got, "items": sorted(each, key=lambda i: -i["last"])[offset:offset + n]}


def inferred_of(spec, kind: str, name: str | None) -> dict | None:
    """Whether a model change added this part (``inferred:``, SPEC §12e), and which: ``{"from": item or None}``, or None
    for a part the YAML declares. What the side panel says, subtly: "added by ergostat, from model change X"."""
    if spec is None or name is None:
        return None
    x = {"stock": spec.stocks, "flow": spec.flows, "auxiliary": spec.auxiliaries,
         "parameter": spec.parameters}.get(kind, {}).get(name)
    if x is None and kind == "stock":                       # an auxiliary is opened as a level, like a stock
        x = spec.auxiliaries.get(name)
    v = getattr(x, "inferred", None)
    if not v:
        return None
    return {"from": v if "/" in v else None}


def _items_of(p, m, kind: str, name: str, snap: dict) -> dict | None:
    """A part's items, for its side panel (``item_sets.of_part``): a stock's now, a flow's in the window. A sensor's
    are its part's."""
    from ..spec import item_sets
    spec = getattr(m, "spec", None)
    if spec is None:
        return None
    if kind == "sensor":
        s = next((x for x in spec.sensors() if f"{x.of.name}.{x.name}" == name), None)
        if s is None:
            return None
        kind, name = s.of.kind, s.of.name
    elif kind == "stock" and name in spec.auxiliaries:
        kind = "auxiliary"
    elif kind == "disturbance":
        kind = "flow"
    got = item_sets.of_part(spec, kind, name, snap["at"] - snap["window"], snap["at"], m)
    got["of"] = {"kind": kind, "name": name}
    if "events" in got:
        got["events"] = {**got["events"], **item_sets.events_items(p.events, got["events"],
                                                                   snap["at"] - snap["window"], snap["at"])}
    return got


def _sizes(p, fields: dict, most: int = 200) -> dict:
    """How big each file the fields name (``file:PATH``) is, found where ``/api/file/`` finds it but never in the state
    folder: the page names a closed file by it without asking for the file. One not found is left out."""
    found: list[str] = []

    def walk(v):
        if isinstance(v, str) and v.startswith("file:") and len(found) < most:
            found.append(v[5:])
        elif isinstance(v, dict | list):
            for x in v.values() if isinstance(v, dict) else v:
                walk(x)
    walk(fields)
    roots = [Path(r).resolve() for r in (p.model.path.parent if p.model.path else None, p.dir) if r]
    state, out = Path(p.dir).resolve(), {}
    for rel in found:
        for root in roots:
            try:                                      # unreadable (no permission, a loop of links): left out, unsized
                f = (root / rel).resolve()
                if (root == f or root in f.parents) and f != state and state not in f.parents and f.is_file():
                    out[rel] = f.stat().st_size
                    break
            except (OSError, RuntimeError, ValueError):
                continue
    return out


def _kind_now(p, spec, kind: str, snap: dict) -> dict | None:
    """A kind's footprint (``footprint.py``, the model's alone) with what is so now: its count per state, how many each
    block has taken now (a lease holder, whatever state the run has moved it to), and each goal's word."""
    from ..leases.fold import held
    from ..spec import items as its
    from ..spec.finished import finish_of
    from ..spec.footprint import kind_footprint
    from .items_overview import GROUPS, state_groups
    fp = kind_footprint(spec, kind)
    if fp is None:
        return None
    page = its.listing(p.events, spec, kind=kind, state="\0", until=snap["at"], n=1)     # counted by the index
    fp["now"] = next((k["counts"] for k in page["materializations"] if k["name"] == kind), {})
    f = its.finishes(p.events, spec, kind)
    states = [s["state"] for s in fp["definition"]["states"]]
    queue = finish_of(spec, kind, set())["queue"]                       # (where it waits: not read from the record)
    fp["group"], fp["groups"] = state_groups(states, {**f, "queue": queue}), list(GROUPS)   # the overview's state groups
    if fp["definition"]["finished_by"] == "inferred":     # as the listing infers it, from the states left by now
        fp["definition"]["finished_by"] = f["finished_from"]
        for s in fp["definition"]["states"]:
            s["finished"] = s["state"] in f["finished"]
    for t in fp["taken_by"]:
        _, _, got = its.in_states(p.events, spec, kind, None, {"lease.block": t["block"]}, until=snap["at"], items=True)
        t["taken"] = sum(1 for i in got if held(i.fields))
    for g in fp["goals"]:
        lp = snap["loops"].get(g["goal"]) or {}
        g["status"], g["word"] = lp.get("status"), lp.get("word")
    return fp


_DETAILS: dict = {}                  # (events, spec, item, at, the record's last seq) → its detail: an item page's
MOST_DETAILS = 64                    #  forty panels each draw its slice, one fold of it, not forty


def _detail_kept(p, spec, item: str, at):
    """``items.detail`` of one item (no history), kept while the record has nothing newer: a page's panels ask it
    once each, at once."""
    from ..spec import items as its
    try:
        seq = p.events.last_seq()
    except Exception:                # (a record that cannot say: folded each time)
        return its.detail(p.events, spec, item, until=at, history=0)
    key = (id(p.events), id(spec), item, at, seq)
    if key not in _DETAILS:
        if len(_DETAILS) >= MOST_DETAILS:
            _DETAILS.pop(next(iter(_DETAILS)))
        _DETAILS[key] = its.detail(p.events, spec, item, until=at, history=0)
    return _DETAILS[key]


def _subset(p, spec, snap: dict, item: str | None, kind: str | None) -> dict:
    """The parts the Dynamics and Blocks views draw alone for ``item=`` (what it passed through, as of the moment) or
    ``materialization=`` (what it touches): ``graph.touched``, with ``about`` for the page's chip; no parts when nothing counts it."""
    from types import SimpleNamespace

    from ..spec import items as its
    from ..spec.footprint import item_path, kind_footprint
    d = None
    if item:
        d = _detail_kept(p, spec, item, snap["at"]) if spec is not None else None
        kind = (d or {}).get("materialization")
        fp = kind_footprint(spec, kind or "")
        steps = item_path(spec, SimpleNamespace(kind=kind, moves=d["moves"], fields=d["fields"])) if d and fp else []
        got = graph.touched(fp or {"counted_in": [], "taken_by": []}, steps)
        says = f"what {item} passed through" if d else f"nothing is recorded about {item}"
    else:
        fp = kind_footprint(spec, kind)
        got = graph.touched(fp or {"counted_in": [], "taken_by": []})
        says = f"what materialization {kind} touches" if fp else f"no materialization {kind} in the model"
    if (d or fp) and not got["parts"]:
        says += ": not counted anywhere in the model"
    return {**got, "about": {"item": item, "materialization": kind, "says": says}}


def drawn(live, p, snap: dict, at: float | None, view: str | None, system: str | None = None, parts: set[str] | None = None,
          sub: dict | None = None, want: set[str] | None = None, hide: set[str] | None = None, whole: bool = True,
          block_parts: set[str] | None = None, process: dict | None = None, only=None) -> dict:
    """One of the three drawings of the model, of the parts chosen: ``GET /api/graph``'s, and a model query's ``as
    dynamics``, ``as control`` and ``as process`` (modelquery/shapes.py), drawn by the same code. ``parts``: the flat
    model's parts drawn (None: every one); ``whole``: the whole system, folded by its systems from ``system`` (its
    focus); ``sub``: what an item passed through or a materialization touches (``_subset``), its marks drawn; ``want``: the
    systems open (None: the default); ``hide``: the systems left out; ``block_parts``: the model's parts
    (``kind.name``) whose goals' loops the Blocks view draws, each whole; ``only``: a model query's narrowed
    selection the Blocks view draws, those parts alone (blockdiagram.only_kept); ``process``: the Process view's
    ``materializations``, ``by`` and ``paths``."""
    m = p.model
    from ..runner import running_pid
    att = st.attention(snap, bool(running_pid(p)) and snap["live"], m)
    if view in ("process", "wiring"):    # the process map (the wiring it replaced still reaches it)
        process = process or {}
        # read again every 5s at most (on a long record it takes a second); a past moment's, kept
        key = ("process", snap["window"], snap["at"] if at is not None else int(time.time() // 5), live.mtime,
               system, process.get("materializations"), process.get("by"), process.get("paths"))
        got = live.cached(key)
        if got is None:
            got = _process(p, m, snap, {k: [v] for k, v in process.items() if v is not None}, system)
            live.keep(key, got)
        return {**got, "attention": att}
    if sub is not None and not sub["parts"]:
        return {"kind": view or "dynamics", "nodes": [], "edges": [], "subset": sub["about"], "attention": att}
    if view == "blocks":                 # the control view: the whole control system as a block diagram
        from ..blockdiagram import diagram
        laws = _laws(p, getattr(m, "spec", None))   # external blocks' identified laws, once fitted (SPEC §12d)
        g = diagram(m, {**snap, "laws": laws or {}}, want, system, block_parts, hide, only)
        if sub and not g["nodes"]:
            sub["about"]["says"] += ": in no control loop"
        return {**g, "attention": att, **({"subset": sub["about"]} if sub else {})}
    from ..dynamics import attention as sd_attention
    from ..dynamics import dynamics, finish
    from ..fold import fold
    sd = view == "dynamics"          # the system dynamics view: drawn from the same graph
    if sd:
        att = sd_attention(att, snap)       # (in its own words)
    tree = getattr(getattr(m, "spec", None), "systems", None)
    if tree and whole:      # systems as parts: boxed, opened, or drilled into (whatever it reaches outside)
        g = graph.control(m, snap, graph.select(m) if parts is None else parts, graph.readings(p, at))
        reads = None
        if getattr(m.spec, "remotes", None):     # when what remotes' boxes show last read (SPEC §4c)
            from ..remote.measures import read_times
            reads = read_times(p, m.spec, snap["at"])
        g = finish(fold(dynamics(g, m), m, want, system, reads, hide)) if sd else fold(g, m, want, system, reads, hide)
        if hide:                                 # a goal of a system left out: not this drawing's
            g["loops"] = {k: lp for k, lp in (g.get("loops") or {}).items()
                          if not (k in m.spec.goals and hide & set(m.spec.chain(m.spec.goals[k].system)))}
        for n in g.get("nodes", []):             # a closed system's sentence when every goal of it holds (state.quiet)
            if n.get("kind") == "system":
                n["quiet"] = st.quiet(p, snap, n["label"])
        from ..shown import shorten  # a part inside its own system's box: its short name (SPEC §2a)
        if sd:                                   # what moved in the window: ink, the rest grey (activity.py)
            from ..activity import dynamics as moved
            moved(g, snap, m.spec)
        return {**shorten(g, m.spec), "attention": att}
    sel = graph.select(m, system) if parts is None else parts
    g = graph.control(m, snap, sel, graph.readings(p, at))
    for n in g["nodes"] if sub else ():          # an item's marks: its steps' numbers on each stock, runs on each valve
        what = n["id"].split(":", 1)[1]
        if n["kind"] in ("stock", "auxiliary") and what in sub["numbers"]:
            n["path"] = sub["numbers"][what]
        elif n["kind"] == "valve" and what in sub["attempts"]:
            n["attempts"] = sub["attempts"][what]
    if sd:                                       # what moved in the window: ink, the rest grey (activity.py)
        from ..activity import dynamics as moved
        g = moved(dynamics(g, m), snap, getattr(m, "spec", None))
    return {**g, "attention": att, **({"subset": sub["about"]} if sub else {})}


def _estimates(p, m, snap: dict, whatif: str | None) -> dict | None:
    """The completion estimates (``eta_api``), of now only: a moment travelled to has none."""
    if abs(time.time() - snap["at"]) >= 5:
        return None
    from .eta_api import estimates
    return estimates(p, m, whatif)


def _process(p, m, snap: dict, q: dict, system: str | None) -> dict:
    """The Process view (``process.py``): the materializations asked for (``materializations``, joined by commas), else the system's;
    ``by`` states or events; ``paths``, the frequency filter, a percentage."""
    from .. import process as pm
    spec = getattr(m, "spec", None)
    if spec is None or not getattr(spec, "items", None):
        return {"kind": "process", "by": "states", "paths": 0, "materializations": [], "nodes": [], "edges": [], "events": 0,
                "since": snap["at"] - snap["window"], "until": snap["at"], "capped": {}, "hidden": {"nodes": 0, "edges": 0},
                "total": {"nodes": 0, "edges": 0}, "offered": [], "default": []}
    one = lambda k: (q.get(k) or [None])[0]       # noqa: E731
    offered = pm.view_kinds(spec, system) if spec.systems else pm.kinds_of(spec, system)   # (the system's view)
    asked = [k for k in (one("materializations") or "").split(",") if k in spec.items]
    try:
        share = max(0.0, min(100.0, float(one("paths") or 0))) / 100
    except ValueError:
        share = 0.0
    got = pm.process(p.events, spec, asked or offered, snap["at"] - snap["window"], snap["at"], one("by"), share)
    if not asked and getattr(spec, "remotes", None):      # each remote's own map beside ours, marked remote (SPEC §4c)
        from ..remote.process import merge
        got = merge(spec, got, system, snap["at"] - snap["window"], one("by"))
    from ..spec.item_systems import kind_systems
    where = kind_systems(spec)
    got["offered"] = [{"name": k, "system": where.get(k, {}).get("system"), "states": bool(spec.items[k].states)}
                      for k in spec.items]
    got["default"] = offered
    if got.get("by") == "states":                  # each state's node: how many are in it now, as Items counts them
        from ..spec.items import listing
        now = {k["name"]: k["counts"] for k in listing(p.events, spec, state="\0", until=snap["at"], n=1)["materializations"]}
        states = {k["name"]: k["states"] for k in got["materializations"] if k.get("by") == "states" and not k.get("remote")}
        for x in got["nodes"]:          # (a state field with no values declared: each state the record has)
            st = states.get(x["materialization"])
            if x["kind"] == "activity" and st is not None and (x["activity"] in st or not st):
                x["now"] = now.get(x["materialization"], {}).get(x["activity"], 0)
    return got


def _own_times(spec, evs: list[dict]) -> list[dict]:
    """Each event a materialization reads by the event's own time (its ``time:``, say ``data.time``) with that time beside
    the recorded one (``own``), when they differ: the Events page's *own time* column. A page of events (at most
    ``EVENTS_MOST``), each tried against the materializations that declare a time."""
    from ..spec.handlers import own_time
    timed = [k for k in (getattr(spec, "items", None) or {}).values() if getattr(k, "own_time", None) is not None]
    if not timed:
        return evs
    out = []
    for e in evs:
        k = next((k for k in timed if k.reads(e) and k.keys_of(e)), None)
        t = own_time(k, e) if k is not None else None
        out.append({**e, "own": t} if t is not None and t != e.get("time") else e)
    return out


def _remote_events(spec, name, n, glob) -> dict:
    """A remote's newest events from its cache, in ``seq`` order, each marked; what failed said, never as none."""
    import fnmatch

    from ..remote import events, items
    items.remote(spec, name)
    kept, why = events.follow(spec, name)
    if kept is None:
        raise items.RemoteRefused(502, why)
    try:
        n = max(1, min(int(n or 100), EVENTS_MOST))
    except ValueError:
        n = 100
    evs = [{**e, "remote": name} for e in kept["events"] if not glob or fnmatch.fnmatchcase(str(e.get("type")), glob)]
    return {"remote": name, "ok": kept["ok"], "why": kept["why"], "read": kept["read"], "age": kept["age"],
            "events": evs[-n:]}


def _scoped(ask: dict, scope: dict) -> dict | None:
    """One question with the page's own ``item``/``machine``/``source`` added; None when the two cannot both hold."""
    for k, v in scope.items():
        o = ask.get(k)
        if o is None or o == v or (k == "machine" and v.startswith(o + "/")):
            ask = {**ask, k: v}
        elif not (k == "machine" and o.startswith(v + "/")):
            return None
    return ask


def _record_rows(p, m, snap, about, match, n, skip, span, scope=None) -> list[dict]:
    """The Record narrowed: the events of a goal (``about``: it, its controller's and valves' agents, its valves) or
    those whose type (a glob), item or source is ``match`` (both: the goal's that match), newest ``n``, in seq order;
    every question also holds to ``scope`` (the address's item, machine, source), so a scoped link stays scoped."""
    lp = snap["loops"].get(about) if about else None
    names = [about] if about else [match]
    if lp:
        valves = [v for v in lp["valves"] if v in m.valves]
        c = m.controllers.get(about)
        names += [*valves, *(x for x in (c and c.agent, *(m.valves[v].agent for v in valves)) if x)]
    names = list(dict.fromkeys(names))
    asks = [{k: v} for v in names for k in ("item", "machine")] + ([] if about else [{"type": match}])
    if about and match:          # the match asked inside each question, so none is capped at n before it is matched
        asks = [{k: v, **w} for v in names for k, o in (("item", "machine"), ("machine", "item"))
                for w in ({"type": match}, {o: match})] + ([{"item": match}, {"machine": match}] if match in names else [])
    asks = [a for a in (_scoped(a, scope or {}) for a in asks) if a is not None]
    got = {e["id"]: e for a in asks for e in p.events.query(n=n, skip=skip, **a, **span)}
    return sorted(got.values(), key=lambda e: e["seq"])[-n:]


def api(live: Live, path: str, q: dict, reader: bool = False):
    """An answer; a graph's with its correspondence (``correspond.py``): which model parts each
    shape is, and which shapes stand for each part, so one selection is lit in every view. ``reader``: asked by
    anyone under a public name (``open: read``), who may not ask a data source (SPEC §4d, §4e)."""
    parts = path.strip("/").split("/")                  # a reader's query answered here: _answer's signature kept
    got = _query(live, live.get(), parts, q, True) if reader and parts[0] == "query" else _answer(live, path, q)
    if path.strip("/") == "graph" and isinstance(got, dict):
        from ..correspond import table
        shown = got.pop("_model", None) or live.get().model       # a proposal drawn: its model's parts
        got["corr"] = table(got, shown)
        from .untrusted import untrusted
        untrusted(got, shown)                         # what an untrusted template made, said on its box (SPEC §2a)
        if q.get("have"):                             # a page polling: only the values, when it holds this structure
            from .graph_poll import answer
            return answer(got, q["have"][0])
    return got


def _answer_with(live: Live, path: str, q: dict, model):
    """The answer drawn from another model (a proposal's), as if it were the project's."""
    import copy
    q2 = {k: v for k, v in q.items() if k not in ("proposal", "have")}
    p = copy.copy(live.get())                       # the project as it is, its model the proposal's: never shared
    p.model = model
    return _answer(live, path, q2, p)


def _held_up(p) -> dict:
    from ..why.held import headline
    return headline(p)


def _stopped_runs(p, snap: dict, ds: list[dict]) -> list[dict]:
    """Of these items, an agent's object whose run is left open (``running_since``) carries ``running_stopped`` when
    ergostat stopped after it began (``runner.stopped_at``): it was running then, and is not now (round 3: "the drafter
    is running" beside "Not running")."""
    if not any(d.get("running_since") is not None for d in ds):
        return ds
    from ..runner import stopped_at
    t = stopped_at(p)
    if t is None:
        return ds
    return [{**d, "running_stopped": t} if d.get("running_since") is not None and d["running_since"] <= t
            <= (snap.get("at") or t) + 1 else d for d in ds]


def _not_running(p) -> dict:
    """What is not running when no engine runs this project, since when and why, from its last start or stop on the
    record (the header's "Not running since 03:40"): stopped then; started then and its process gone (a crash, a
    kill: runs it had begun end nowhere); or never started here (the record written elsewhere). Two events read."""
    last = p.events.query(n=1, type="ergostat.started,ergostat.stopped")
    if not last:
        return {"since": None, "why": "ergostat has not run this project here: no engine runs its blocks or reads its "
                                      "sensors (start it with ergostat run)"}
    e = last[-1]
    if e["type"] == "ergostat.stopped":
        return {"since": e["time"], "why": "ergostat was stopped: no engine runs its blocks or reads its sensors "
                                           "(start it with ergostat run)"}
    return {"since": None, "started": e["time"], "why": "ergostat started then, and its process is gone (stopped without saying so, or "
                                       "killed): no engine runs its blocks or reads its sensors, and a run it had begun "
                                       "has no end (start it with ergostat run)"}


def _query(live: Live, p, parts: list, q: dict, reader: bool = False):
    """Every chart's numbers, read-only, without a snapshot (ergostat/query); a reader is refused a data source."""
    from ..query import answer, fields
    name = unquote(parts[1]) if len(parts) > 1 else None
    if name == "fields":
        return fields(live, p, reader)
    if name == "values":                           # a dashboard variable's values (query/variables.py)
        from ..query.variables import values
        return values(p, (q.get("q") or [None])[0], reader)
    if name == "suggest":
        return _suggest(p, q, reader)
    if name == "check":                            # a model query checked as it is typed (modelquery/complete.py)
        from ..modelquery.analyse import diagnostics
        from ..modelquery.complete import problem
        text = (q.get("text") or [""])[0]
        model = (q.get("source") or ["model"])[0] == "model" and p.model is not None
        got = problem(p.model, text) if model else None
        from ..slicequery import is_new
        if got and is_new(text):                   # (the old grammar refuses what the new language reads: the Query page
            return {}                              #  asks it of the new engine, slicequery, whose notes say the rest)
        # (every finding, each with its severity: error, warning, info; panel=1: as a panel's, which needs as)
        said = diagnostics(p.model, text, panel=(q.get("panel") or [""])[0] == "1") if model and text.strip() else []
        return {**({"error": got["reason"], "error_span": got["at"]} if got else {}),
                **({"diagnostics": said} if said else {})}
    if name == "complete":                         # what may be written at the cursor (modelquery/complete.py suggest)
        from ..modelquery.complete import suggest
        try:
            values = json.loads((q.get("values") or ["{}"])[0])
        except ValueError:
            values = {}
        values = {k: v for k, v in values.items() if isinstance(k, str) and isinstance(v, str)} \
            if isinstance(values, dict) else {}
        return suggest(p.model, (q.get("text") or [""])[0], values) if p.model is not None else \
            {"from": 0, "options": [], "held": None}
    if name == "follows":                          # what may follow a model query's text (modelquery/complete.py)
        from ..modelquery.complete import follows
        try:
            values = json.loads((q.get("values") or ["{}"])[0])
        except ValueError:
            values = {}
        values = {k: v for k, v in values.items() if isinstance(k, str) and isinstance(v, str)} \
            if isinstance(values, dict) else {}
        got = follows(p.model, (q.get("text") or [""])[0], values) if p.model is not None else None
        return {"follows": got}
    return answer(live, p, (q.get("q") or [None])[0], reader) if name is None else None


def _suggest(p, q: dict, reader: bool) -> dict:
    """``GET /api/query/suggest?source=&what=metrics|labels|values&prefix=&metric=&label=``: the names a query editor
    completes, from the data source's own metadata (ergostat/datasources), bounded; a reader is refused, nothing sent."""
    from .. import datasources
    from ..query.engine import READER_REFUSED
    one = lambda k: (q.get(k) or [""])[0]                                   # noqa: E731
    if reader:
        return {"suggestions": [], "error": f"{one('source')}: {READER_REFUSED}", "error_kind": "refused"}
    try:
        return datasources.suggest(one("source"), one("what"), one("prefix"), one("metric"), one("label"),
                                   store=p.measurements, project=p)
    except datasources.SourceError as e:
        return {"suggestions": [], "error": f"{one('source')}: {e}", "error_kind": e.kind}
    except Exception as e:                            # (its type only: the words may hold the source's address)
        return {"suggestions": [], "error": f"{one('source')}: could not be read ({type(e).__name__})"}


REFUSED_SHOWN = 50      # the refused events an item's answer carries whole (its refused panel opens each)


def _item_record(d: dict) -> dict:
    """An item's answer without its record (its history asks a page of its events: ``log=N``): the events its latest
    refused changesets cite, whole, and each move with its event's kind, source and why (the states band says them)."""
    rec = d.get("record") or []
    by = {e.get("id"): e for e in rec}
    cited = {r.get("event") for r in (d.get("refused") or [])[-REFUSED_SHOWN:]}
    moves = []
    for mv in d.get("moves") or []:
        e = by.get(mv.get("event"))
        if e is not None:
            x = e.get("data") if isinstance(e.get("data"), dict) else {}
            why = next((v for v in (x.get("because"), x.get("why"), x.get("note"), x.get("says"))
                        if isinstance(v, str) and v.strip()), None)
            mv = {**mv, **({"kind": e["kind"]} if e.get("kind") else {}), **({"source": e["source"]} if e.get("source") else {}),
                  **({"why": why[:500]} if why else {})}
        moves.append(mv)
    return {**d, "moves": moves, "record": [e for e in rec if e.get("id") in cited]}


START = "start"     # since=start: the window from the record's first moment (the page's "Since start")


def _record_start(p) -> float | None:
    from ..spec.itemindex import record_start
    return record_start(p)


def from_start(p, at=None) -> str:
    """The window from the record's first moment to ``at`` (now when None), as a duration: anchored to the record, so a
    stopped instance's numbers hold still from one reload to the next (a window measured back from now slides with the
    clock). The first moment is the earliest event's, by its own time (``itemindex.record_start``: kept, never a scan),
    a second before it, so the window (from, to] holds that event."""
    end = float(at) if at not in (None, "") and str(at).replace(".", "", 1).isdigit() else time.time()
    from ..spec.itemindex import record_start
    first = record_start(p)
    return f"{max(1.0, end - first + 1.0) if first is not None else 3600.0:.3f}s"


def _answer(live: Live, path: str, q: dict, project=None, pinned=None):
    """``pinned``: the snapshot to answer from (a dashboard's panels, all of one moment), else the moment's own."""
    p = project or live.get()
    if q.get("since") == [START]:                 # "Since start": from the record's first moment, wherever now is
        q = {**q, "since": [from_start(p, (q.get("at") or [None])[0])]}
    m = p.model
    one = lambda k: (q.get(k) or [None])[0]       # noqa: E731
    # a change waiting, drawn as it would leave the model (not written); the process map is the record's, the same
    if path.strip("/") == "graph" and one("proposal") and one("view") not in ("process", "wiring"):
        from .numbers_api import proposed_graph
        return proposed_graph(live, p, q, one("proposal"), lambda m2: _answer_with(live, path, q, m2))
    parts = path.strip("/").split("/")
    head, name = parts[0], unquote(parts[1]) if len(parts) > 1 else None
    if head == "events" and name == "shape" and len(parts) == 2:   # the stream's shape (SPEC §5a, Trying a materialization)
        from .materialization_api import shape
        from ..spec.trying import TryError
        try:
            return shape(p, one)
        except TryError as e:
            raise BadSet(str(e)) from e
    if one("draft") and head in ("items", "materializations", "items-flow") and project is None:   # a draft's items, as tried
        from ..spec.trying import scratch
        dp = scratch(p, one("draft"))
        if dp is None:
            raise BadSet(f"draft {one('draft')}: no longer kept (a try is kept 15 minutes): try it again")
        at0 = float(one("at")) if one("at") and one("at").replace(".", "", 1).isdigit() else None
        return _answer(live, path, {k: v for k, v in q.items() if k != "draft"}, dp,
                       pinned=pinned or live.snapshot(p, _window(q), at0))
    if head == "proposal-draft":                  # a drafted materialization a change proposes, for the workbench (SPEC §12e)
        from ..numbers import proposals as pr
        x = pr.stored(p).get(str(one("id") or "").removeprefix("ergostat.model-change/"))
        drafted = (x or {}).get("drafted") or {}
        name = one("name") or next(iter(drafted), None)
        if x is None or name not in drafted:
            return None
        spec = getattr(m, "spec", None)
        return {"id": x["id"], "name": name, "yaml": drafted[name], "state": x.get("state"), "title": x.get("title"),
                "verdict": (x.get("verdict") or {}).get("why"),
                "exists": bool(spec is not None and name in (spec.items or {}))}
    if head == "trace":                           # what a block did, and why (spec/traces.py): one run's or episode's
        from ..spec import traces                 # trace (?id=), or a block's now and history (?block=&n=)
        spec = getattr(m, "spec", None)
        if one("id"):
            return traces.read(p.events, spec, one("id"))
        if one("block"):
            return traces.of_block(p.events, spec, one("block"), int(one("n") or 20))
        raise BadSet("trace: id=RUN-OR-EPISODE, or block=NAME")
    if head == "query":                           # every chart's numbers, read-only, without a snapshot (ergostat/query)
        return _query(live, p, parts, q)
    if head == "items-query":                     # near, path, about (SPEC §5a, Graph queries), as the record is now
        from ..spec import itemgraph as ig
        asked = [k for k in ("near", "path", "about") if one(k) is not None]
        if one("at") or len(asked) != 1:
            raise BadSet("items-query: one of near=ID, path=A&to=B or about=ID, as the record is now (never at=)")
        ev, s = p.events, getattr(m, "spec", None)
        try:
            return ig.near(ev, s, one("near"), one("depth")) if asked == ["near"] else \
                ig.path(ev, s, one("path"), one("to")) if asked == ["path"] else ig.about(ev, s, one("about"))
        except ig.Unknown:
            return None
        except ig.Bad as e:
            raise BadSet(str(e)) from e
    if head == "stages" and name == "metrics":     # the pipelines' stage histograms, for Prometheus (SPEC §5a, Stages)
        from ..datasources._itemviews import stage_metrics
        return {"text": stage_metrics(p)}
    if head == "routes":                           # what the page's addresses name (SPEC §4f): the model's dashboards,
        from . import dashboard_api                # its materializations with the globs their ids match, in order (the first
        from ..spec.dashboards import BUILTIN, plain   # that matches an id is its materialization), and ergostat's own pages
        from ..spec.item_systems import TITLES      # (a built-in's plain title: the nav bar's ergostat menu)
        spec = getattr(m, "spec", None)
        return {"dashboards": dashboard_api.listing(p), "reserved": list(RESERVED), "builtin": list(BUILTIN),
                "design": getattr(spec, "page_design", "") or "",       # the project's page-design: (none: current)
                "pages": {k: plain(d) for k, d in (getattr(spec, "pages", None) or {}).items()},   # its own pages:,
                #                                         each drawn over the design's (lib/designs designPage)
                "items": {k: {key: plain(d) for key, d in ds.items()}   # one item's own page, by materialization
                          for k, ds in (getattr(spec, "item_pages", None) or {}).items()},   # then key (/P/KEY)
                "kinds": {k: {kind: plain(d) for kind, d in ds.items()}   # every item of a kind's page, by
                          for k, ds in (getattr(spec, "kind_pages", None) or {}).items()},   # materialization then kind
                "materializations": [{"name": k.name, "id": k.id, "declared": getattr(k, "where", None) is not None,
                                 "group": k.group, "system": k.system or "",
                                 **({"title": TITLES[k.name]} if k.name in TITLES else {})}
                          for k in (spec.items.values() if spec else [])]}      # declared: the model's, not ergostat's own
    if head == "materialization-counts":                # the nav bar's: how many objects each of ergostat's own materializations
        from ..spec import items as its            # has now, from the item index (never the record, never a snapshot)
        spec = getattr(m, "spec", None)                    # none (null): nothing in the model makes its objects, so
        made = {(s.items or {}).get("materialization") for s in (spec.stocks.values() if spec else [])}   # 0 would read as
        return {n: (its.in_states(p.events, spec, n)[0]          # "all done" (modelling's drafting off, ai: false)
                    if n not in UNCOUNTED or n in made else None)
                for n in (spec.items if spec else {}) if n.startswith("ergostat.")}
    if head == "route-table":                      # the page's addresses per system (SPEC §4f, Addresses): read by
        from ..spec.routes import kept_table               # web/ui/src/lib/systemRoutes.ts, by the same rules as Python's
        return kept_table(getattr(m, "spec", None))
    if head == "scope":                            # what each system contains, from the graph (SPEC §4a): read-only,
        from ..spec.scope import TOP, scope         # worked out once per version of the model
        spec = getattr(m, "spec", None)
        return {"top": TOP, "systems": scope(spec) if spec is not None else {}}
    if head == "panel-kinds":                       # every kind of panel and its parameters: the panel editor's
        from . import dashboard_api
        return dashboard_api.kinds()
    if head == "presets":                           # the shipped configurations a panel's query may name (presets.yaml)
        from ..query.presets import presets
        return presets()
    if head in ("dashboards", "dashboard"):         # the declared dashboards; one's every panel in one answer (SPEC §4f)
        from . import dashboard_api
        return dashboard_api.listing(p) if head == "dashboards" else dashboard_api.answer(live, p, name, q)
    if head == "why":                             # why an item is not done (SPEC §5a), as the record is now
        if not one("item") or one("at"):
            raise BadSet("why: item=ID, as the record is now (never at=)")
        from ..spec.routes import relinked
        from ..why import answer
        return relinked(getattr(m, "spec", None), answer(p, one("item")))     # its links at their addresses
    if head == "held-up":                         # what holds the work up, ranked (SPEC §5a), as the record is now
        if one("at"):
            raise BadSet("held-up: as the record is now (never at=)")
        from ..spec.routes import relinked
        from ..why import held
        return relinked(getattr(m, "spec", None), held.answer(p))
    at = None
    if one("at"):
        try:
            at = float(one("at"))
        except ValueError:
            at = None
    if head == "items" and name is None and one("alone") and one("materialization") and "search" not in q:
        return _set_alone(p, getattr(m, "spec", None), q, one, time.time() if at is None else at)
    if head == "items-overview":                  # the Items page's overview: from the item index, with no snapshot
        from .items_overview import overview
        return overview(p, at if at is not None else time.time(), _window(q))
    if head == "series" and one("measured"):     # the module boxes' sparklines: the measurement store alone, no snapshot
        refs = [r for r in (one("refs") or "").split(",") if r]
        return series.measured(p, at if at is not None else time.time(), _window(q), refs, int(one("points") or 48))
    snap = pinned if pinned is not None else live.snapshot(p, _window(q), at)
    if head == "items" and one("after"):          # read your writes (spec/readafter.py): once the record holds it, as now
        if one("at"):
            raise BadSet("after: answers as the record is now; leave out at")
        from ..spec import readafter
        try:
            readafter.wait(p.events, one("after"), float(one("wait")) if one("wait") else None)
        except (readafter.NotYet, ValueError) as e:
            raise BadSet(str(e)) from None
        snap = {**snap, "at": max(snap["at"], time.time())}   # (the shared snapshot may be a moment old)
    if head == "status":
        from .. import rates
        from ..faults import rows as fault_rows
        from ..runner import running_pid
        from ..understanding import on as uses_on
        running = bool(running_pid(p))
        edited = _edited(live, p, running)
        spec = getattr(m, "spec", None)              # the diagram's caption: what the model is for, its loops
        said = {"purpose": spec.purpose, "top": len(spec.subsystems(None)),
                "controlled": sorted(g for g in spec.goals if spec.loop(g).controllers)} if spec else {}
        if spec:                                     # the Blocks caption's counts: the one function's, of the controlled goals
            held = {g: lp for g, lp in snap["loops"].items() if g in said["controlled"]}
            said["controlled_off"] = st.goals_off({"loops": held})
        return {"name": m.name, **said, "running": running, "live": snap["live"], "first": p.events.first_time(),
                "start": _record_start(p),                  # where Since start begins: the earliest event, by its own time
                "attention": ([{"level": "bad", "what": "the model", "says": edited["banner"]}] if edited else [])
                + st.attention(snap, running and snap["live"], m), "loops": snap["loops"], "goals_off": st.goals_off(snap),
                "sensors_failing": snap.get("sensors_failing", []),
                "faults": fault_rows(snap.get("faults") or {}),          # the engine's own, open now (faults.py)
                **({"ai_hold": {**h, "says": aihold.words(h)}}            # the provider's usage limit: a hold, not a
                   if at is None and (h := aihold.held(p.dir)) else {}),  # fault (aihold.py)
                "sensors_unmeasurable": snap.get("sensors_unmeasurable", []),
                **({"edited": edited} if edited else {}),
                **({} if running else {"engine": _not_running(p)}),           # what is not running, since when, why
                **({"held_up": _held_up(p)} if at is None and spec is not None else {}),   # the header's first line
                "counts": {"loops": len(m.controllers), "stocks": len(m.stocks), "flows": len(m.flows),
                           "agents": len(m.agents), "events": p.events.count(), "measurements": p.measurements.count()},
                "systems": m.system_names(), "check": [{"level": lv, "message": msg} for lv, msg in mdl.check(m)],
                "at": snap["at"], "window": snap["window"], "recorded": snap.get("recorded"),   # the window's span on record
                "as_of": st.age(snap),                     # the record's seq it read, when it was made, its age
                "rate_units": rates.overrides(getattr(m, "spec", None)),
                "changes": [{"time": e["time"], **{k: e["data"][k] for k in ("added", "removed", "changed")}}
                            for e in history.changes(p, snap["at"] - snap["window"])][-5:],
                **({"web": w} if (w := live.web.recent()) else {}),
                **({"records_use": True} if uses_on(spec) else {}),   # the page records its use (understanding.py)
                **({"compute": _compute(p, spec, running)} if getattr(spec, "compute", None) else {})}
    if head == "export":                             # the model behind the picture, as Markdown (export_api.py)
        from ..blockdiagram import _Diagram, identified, spec_of
        from .export_api import export, file_name
        view = one("view")
        if view not in ("dynamics", "blocks") or (one("format") or "md") not in ("md", "json"):
            raise BadSet("export: view=dynamics or view=blocks, and format=md (or json)")
        g = _answer(live, "graph", {**{k: v for k, v in q.items() if k != "have"}, "view": [view]}, p)
        flat = _Diagram(spec_of(m), {**snap, "laws": _laws(p, getattr(m, "spec", None)) or {}}) \
            if view == "blocks" and spec_of(m) is not None else None
        if flat is not None:
            flat.build()
            identified(flat)
        return {"file": file_name(m.name, view, one("system"), snap["at"]),
                "markdown": export(m, view, one("system"), snap, g, flat)}
    if head == "graph":
        system = one("system") or None
        around = one("around") or None
        hide = None                                  # internal=hide: ergostat's own systems inside it left out (an Overview's)
        if one("internal") == "hide" and getattr(m, "spec", None) is not None:
            from ..fold import internal_below
            hide = internal_below(m.spec, system) or None
        opened = q.get("open")
        want = None if opened is None else {x for x in (opened[0] or "").split(",") if x}
        view = one("view")
        if view in ("process", "wiring"):
            return drawn(live, p, snap, at, "process", system=system,
                         process={k: one(k) for k in ("materializations", "by", "paths")})
        sub = _subset(p, getattr(m, "spec", None), snap, one("item"), one("materialization")) \
            if one("item") or one("materialization") else None   # what an item passed through, or what a materialization touches
        whole = not around and sub is None
        parts = None
        if not whole and view != "blocks":
            touched = sub and {x.split(".", 1)[1] for x in sub["parts"] if x.split(".", 1)[0] in ("stock", "auxiliary", "flow")}
            parts = graph.select(m, system, around, int(one("depth") or 1), touched)
        return drawn(live, p, snap, at, view, system=system, parts=parts, sub=sub, want=want, hide=hide, whole=whole,
                     block_parts=sub and sub["parts"])
    if head == "systems":
        return [{"name": s, "description": m.systems[s].description if s in m.systems else "",
                 "parts": len(m.members(s)), "loops": [n for n in snap["loops"] if n in m.members(s)],
                 "quiet": st.quiet(p, snap, s)} for s in m.system_names()]
    if head == "loops":
        if name:
            lp = snap["loops"].get(name)
            if lp is None:
                return None
            since = snap["at"] - snap["window"]
            stock_pts = st.history(p, lp["stock"], since, snap["at"])
            step = max(1, len(stock_pts) // 300)
            # the whole window, reduced: every opening's time thinned evenly, the off stretches from every crossing
            openings = sorted(({"time": e["time"], "amount": e["data"].get("amount"), "valve": e["item"]}
                               for v in lp["valves"] for e in p.events.query(n=None, type="valve.opened", item=v, since=since,
                                                                               until=snap["at"])), key=lambda o: o["time"])
            n_open = len(openings)
            openings = openings[::max(1, n_open // 300)]
            crossings = st.crossings_of(p, name, since, snap["at"])
            stretches = off_stretches(p, name, since, snap["at"])
            in_window = [e for e in crossings if e["time"] >= since]
            c = m.controllers[name]
            agent = lambda a: ({"name": a, "kind": m.agents[a].kind, "rung": m.agents[a].rung}       # noqa: E731
                               if a in m.agents else None)
            parts = []
            for s_ in lp["sensors"]:
                got = p.measurements.latest(f"sensor/{s_}", snap["at"])
                parts.append({"kind": "sensor", "name": s_, "agent": agent(m.sensors[s_].agent),
                              "last": {"time": got[0], "value": got[1]} if got else None})
            parts.append({"kind": "controller", "name": name, "agent": agent(c.agent), "open_loop": c.open_loop,
                          "last": lp["last_decision"]})
            for v in lp["valves"]:
                parts.append({"kind": "valve", "name": v, "agent": agent(m.valves[v].agent), "mode": m.valves[v].mode,
                              "max": m.valves[v].max, "last": p.events.last_opening(v, snap["at"])})
            # who acts for it, counted as Agents and the Record count them: commanded, ran, and what its valves moved
            from ..runner import log_path
            blocks = getattr(getattr(m, "spec", None), "blocks", {})
            actors = []
            direct = [x.split(".", 1)[1] for x in c.through if x.startswith("block.")] \
                if c.through and c.through[-1] in (f"auxiliary.{c.holds}", f"stock.{c.holds}") else []   # it sets it itself
            for a in dict.fromkeys([m.valves[v].agent for v in c.drives if v in m.valves] + direct + [
                    b.name for b in blocks.values() if b.goal == name and b.machine and not b.implied]):
                if a not in snap["agents"]:
                    continue
                mine = [x for x in m.valves.values() if x.agent == a]
                opened = [e["data"].get("amount") or 0 for x in mine
                          for e in p.events.query(n=None, type="valve.opened", item=x.name, since=since, until=snap["at"])]
                got = [st.moved(p, x.flow, since, snap["at"]) for x in mine]     # else what its flows measured (None: unknown)
                moved = sum(opened) if opened else (sum(got) if got and None not in got else None)
                tail = _tail(log_path(p, a), 20)             # its last run's entry in its log: its last line
                said = [x for x in tail[max((i for i, x in enumerate(tail) if x.startswith("--- ")), default=-1) + 1:] if x.strip()]
                actors.append({"name": a, "ran": snap["agents"][a]["runs"], "moved": moved, "log": said[-1] if said else None,
                               "commanded": len(p.events.query(n=None, type="block.commanded", item=a, since=since,
                                                               until=snap["at"]))})
            from .. import correction                      # its correction at work, for its page (SPEC §8)
            try:
                fixing = correction.of(p, snap, name, lp, stock_pts)
            except Exception as e:                           # never the goal's undoing
                fixing = {"correction_error": f"{type(e).__name__}: {e}"}
            return {**lp, **fixing, "actors": actors, "through": c.through, "points": stock_pts[::step], "openings": openings,
                    "openings_total": n_open,
                    "since": since, "until": snap["at"], "off_stretches": stretches,
                    "crossings": [{**e, "off_by_words": st.off_by_words(e["data"].get("setpoint") or c.setpoint, e["data"].get(
                        "error"), c.tolerance, getattr(m.stocks.get(c.holds), "unit", ""),
                        e["type"] == "loop.off")} for e in in_window[-20:]],
                    "crossings_total": len(in_window),
                    "description": c.description, "parts": parts,
                    "rates": {f: snap["flows"].get(f, {}).get("rate") for f in lp["flows"]},
                    "moves": {m.valves[v].flow: snap["flows"].get(m.valves[v].flow, {}).get("rate")     # its own valves'
                              for v in (lp["valves"] or (c.drives if c.through else [])) if v in m.valves},
                    "decisions": st.decisions(p, name, since, snap["at"]),
                    "hints": [h for h in snap["hints"] if h["controller"] == name], **graph.goal_loops(m, name)}
        # each loop with its stock's trend (the snapshot's), and with perf=1 how it is doing, from the background
        from .control_api import performances
        perf = performances(live, p, snap, list(snap["loops"])) if one("perf") else None
        return {n: {**lp, "points": snap["stocks"].get(lp["stock"], {}).get("points") or [],
                    **({"perf": perf[n]} if perf is not None else {})} for n, lp in snap["loops"].items()}
    if head == "agents":
        if name:
            a = m.agents.get(name)
            if a is None:
                return None
            from . import agent_spec
            if len(parts) > 2:                    # its files' text, each from inside the project only
                return agent_spec.files(p, name) if parts[2] == "files" and len(parts) == 3 else None
            runs = [e for e in p.events.query(n=400, item=name, type="agent.*", until=snap["at"])
                    if e["type"] in ("agent.ran", "agent.failed")]
            from ..runner import log_path
            log = log_path(p, name)
            from ..costs import record as costs
            from ..daemons.supervise import of_daemon
            b = m.spec.blocks.get(name) if getattr(m, "spec", None) else None
            dn = b.params.get("daemon") if b is not None else None
            from ..actions import record as acts
            began = {e.get("causedby") for e in runs[-80:]}   # the gated actions each run asked for, by its start's id
            asked: dict[str, list] = {}
            for x in acts.stored(p, until=snap["at"]).values():
                if x.get("run") in began:
                    asked.setdefault(x["run"], []).append({k: x.get(k) for k in ("id", "action", "state")})
            from ..leases import ENDED  # how each run's lease ended (a nack: it gave its item back), from its start on
            since = min((e["time"] - (e["data"].get("seconds") or 0) for e in runs[-80:]), default=snap["at"]) - 60
            ended = {e["causedby"]: {k: e["data"].get(k) for k in ("how", "why")} for e in p.events.query(
                n=None, type=ENDED, since=since, until=snap["at"]) if e.get("causedby") in began}
            one_ = snap["agents"][name]
            collector = dn and not (one_.get("every") or one_.get("cron") or one_.get("on") or one_.get("leased"))
            return {"agent": {**a.__dict__, "rung": a.rung}, **one_, "recent": runs[-80:], "asked": asked,
                    "ended": ended,
                    **({"daemon": {"name": dn, **of_daemon(snap.get("daemons", {}), dn)}} if dn else {}),
                    **({"collects": {"name": dn, **of_daemon(snap.get("daemons", {}), dn)}} if collector else {}),
                    "log": agent_spec.plain(p, _tail(log, 40)), "log_path": str(log),
                    "place": _agent_place(p, m.spec, b, snap["at"]) if b is not None else None,
                    "loads": [f.name for f in m.flows.values() if f.disturbance and f.agent == name],
                    "spec": agent_spec.spec(p, snap, name),          # what it is: its block as written, law, files
                    "use": costs.of_block(p, name, snap["at"] - snap["window"], snap["at"])}   # what its runs cost (§9.1)
        from ..costs import record as costs
        use = costs.per_block(p, snap["at"] - snap["window"], snap["at"])
        span = min(snap["window"], snap["recorded"])     # the runs its interval asks for over the window's record
        from ..daemons.supervise import of_daemon
        blocks = getattr(getattr(m, "spec", None), "blocks", None) or {}

        def collects(n: str, a: dict) -> dict:
            """A block only its daemon runs (a collector: a daemon and no schedule, trigger or lease) has no runs; its
            daemon's state and last line are what it did."""
            b = blocks.get(n)
            dn = b.params.get("daemon") if b is not None else None
            if not dn or a.get("every") or a.get("cron") or a.get("on") or a.get("leased"):
                return {}
            return {"collects": {"name": dn, **of_daemon(snap.get("daemons", {}), dn)}}
        return {n: {**a, "hints": [h for h in snap["hints"] if h["agent"] == n], **({"use": use[n]} if n in use else {}),
                    "expected": int(span // a["every"]) if a.get("every") else None, "span": span, **collects(n, a)}
                for n, a in snap["agents"].items()}
    if head == "daemons":                         # the long-lived runners (SPEC §9.7), as the engine last saw them
        return snap.get("daemons", {})
    if head == "materializations":                     # what a materialization touches (SPEC §5a, *What a kind touches*); None: 404
        got = _kind_now(p, getattr(m, "spec", None), name, snap) if name and len(parts) == 2 else None
        if got is not None and project is None:          # its body as written: what the page's Definition editor loads
            from ..spec.trying import definition_text
            try:
                got["yaml"] = definition_text(m.spec, name)
            except Exception:                          # (one written on one line, a template's: not editable here)
                got["yaml"] = None
        return got
    if head == "events" and "remote" in q:        # a remote's, from its cache (remote/events.py): never the local record
        if name is not None:
            from ..remote.items import RemoteRefused
            raise RemoteRefused(400, "a remote's events are listed, never opened one by one here")
        return _remote_events(getattr(m, "spec", None), one("remote"), one("n"), one("type") or one("match"))
    if head == "items" and "remote" in q:         # a remote's, asked there within its budget (remote/items.py)
        from ..remote import items as remote_items
        spec = getattr(m, "spec", None)
        remote_items.remote(spec, one("remote"))
        if len(parts) > 2:
            raise remote_items.RemoteRefused(400, "a remote item's id is one path segment")
        if name is not None:
            return remote_items.detail(spec, one("remote"), name)
        return remote_items.listing(spec, one("remote"), one("materialization"), one("state"), one("n") or 100, one("offset") or 0)
    if head == "events":
        if name:                                  # one event, by id
            return p.events.get(name)
        after = one("after")
        typed = one("type") or one("match")
        skip = () if one("runs") or typed else ("agent.started", "agent.ran")   # as `ergostat event`
        if not typed and not one("item"):   # a transcript's lines are on its item's page, asked by type or item
            skip = (*skip, "claude.*")
        before = one("before")
        n = max(1, min(int(one("n") or 100), EVENTS_MOST))
        if one("sessions"):                       # the conversation of an agent's, a run's or a session's AI sessions
            from ..sessionlog import conversation
            return conversation(p.events, one("sessions"), n)
        span = {"since": snap["at"] - snap["window"], "until": snap["at"]} if one("window") else {}
        span |= {k: float(one(w)) for k, w in (("since", "from"), ("until", "to")) if one(w)}
        if one("system"):                         # a system's Events: what is behind what it contains (SPEC §4f)
            from ..spec.routes import events_of
            span["scoped"] = events_of(getattr(m, "spec", None), one("system"))
        if (one("query") or "").strip():               # the Events dashboard's query: the event query, through its index
            from ..eventquery import listed
            from ..query.parse import source_vars
            spec = getattr(m, "spec", None)
            try:                                       # vars=: a dashboard's variables, each $NAME a value of the parse
                given = dict(source_vars(json.loads(one("vars")) if one("vars") else None, "events"))
            except ValueError as e:
                raise BadSet(f"vars: {e}") from None
            got = listed(p.events, one("query"), spec=spec, n=n, since=span.get("since"), until=span.get("until"),
                         scope={**{k: one(k) for k in ("item", "machine", "source", "match") if one(k)},
                                **({"scoped": span["scoped"]} if "scoped" in span else {})},
                         skip=() if one("runs") else ("agent.started", "agent.ran"), given=given,
                         offset=max(0, int(one("offset") or 0)))
            return {**got, "events": _own_times(spec, got.get("events") or [])}
        if one("about") or one("match"):          # the Record's filter box, or a crossing's goal (details.js)
            return _record_rows(p, m, snap, one("about"), one("match"), n, skip, span,
                                {k: one(k) for k in ("item", "machine", "source") if one(k)})
        return _own_times(getattr(m, "spec", None),
                          p.events.query(n=n, type=one("type"), item=one("item"), source=one("source"),
                                         machine=one("machine"), after_seq=int(after) if after else None,
                                         before_seq=int(before) if before else None, skip=skip, **span))
    if head == "items":
        from ..spec import items as its
        spec = getattr(m, "spec", None)
        if name and one("archived"):            # its full history: the events rolled up into its snapshot, a page at a time
            from ..rollup import archived
            return archived(p, name, offset=int(one("offset") or 0), n=min(int(one("n") or 200), EVENTS_MOST))
        if name and one("log"):                 # its history, a page: newest first, from offset; or those after a seq
            after = one("after")
            return its.log(p.events, spec, name, until=snap["at"], n=int(one("log")), offset=int(one("offset") or 0),
                           after=int(after) if after else None, kind=one("materialization"))
        if name:
            hist = one("history")                 # FIELD[,FIELD...], or all, or none at all: the counts always
            last = one("last")                    # (SPEC §5a, History); last=N: each field's latest N changes alone
            d = its.detail(p.events, spec, name, until=snap["at"],
                           history=int(last) if last else None if hist else its.HISTORY_SHOWN,
                           kind=one("materialization"))          # (an id several materializations see: one's item; else the first)
            if d:
                if hist != "all":
                    asked = [f for f in (hist or "").split(",") if f]
                    d = {**d, "history": {f: d["history"].get(f, []) for f in asked}} if asked else \
                        {k: v for k, v in d.items() if k != "history"}
                d["file_sizes"] = _sizes(p, d["fields"])
                if d.get("running_since") is not None:       # an agent's run left open: was ergostat stopped since?
                    d = _stopped_runs(p, snap, [d])[0]
            est = _estimates(p, m, snap, one("whatif"))
            # its estimate, when worked out since its latest event: one from before it moved says where it waited then
            # ("waiting in running" beside "stopped for 31s"), so it waits for the next working out instead
            if d and est and name in est.get("items", {}) and est["at"] >= (d.get("last") or 0):
                d["eta"] = {**est["items"][name], "at": est["at"], "runs": est["runs"]}
            if d and spec is not None:                # its moves as steps through the model (SPEC §5a, *What a kind touches*)
                from types import SimpleNamespace

                from ..spec.footprint import item_path
                d["path"] = item_path(spec, SimpleNamespace(kind=d["materialization"], moves=d["moves"], fields=d["fields"]))
            if d and d.get("materialization_of") and spec and d["materialization_of"]["name"] in spec.items:   # its endings, as the process map counts them
                from ..process import _done
                ends = _done(spec, p.events, spec.items[d["materialization_of"]["name"]])
                d["materialization_of"]["final"] = [s for s in d["materialization_of"]["states"] if s in ends]
            if d and one("record") != "all":          # its events whole are its history's (log=N): only those its
                d = _item_record(d)                       # refused cite, and each move says the event that made it
            if d and len(d["moves"]) > its.MOVES_SHOWN:      # its latest moves (what its band draws), how many it made
                d = {**d, "moves": d["moves"][-its.MOVES_SHOWN:], "moves_total": len(d["moves"])}
            if d and len(d.get("path") or []) > its.PATH_SHOWN:   # its latest steps (the diagrams draw its path whole)
                d = {**d, "path": d["path"][-its.PATH_SHOWN:], "path_total": len(d["path"])}
            return {**d, "cost": _item_cost(p, m, d["fields"], snap["at"])} if d else d
        from ..spec import item_sets
        n, offset = max(1, min(int(one("n") or its.LISTED), its.LISTED)), int(one("offset") or 0)
        if "search" in q:                         # the items whose fields hold every word, as now (SPEC §5a, Search)
            if one("at"):
                raise BadSet("search: answers as of now; leave out at")
            if item_sets.asked(q) or one("alone"):           # never a filter silently dropped
                raise BadSet("search: narrows by materialization and one state only; leave out where, moved, through, followed, "
                             "caused, alone and a list of states")
            got = its.listing(p.events, spec, kind=one("materialization"), state=one("state"), n=n, offset=offset,
                              search=one("search"))
            return _as_listed(got, None, 0, bool(one("shown")))
        want = item_sets.parse(q, snap["at"]) if one("materialization") and (one("state") or one("alone") or item_sets.asked(q)) else None
        if want is not None and item_sets.asked(q):   # a set the listing does not serve (SPEC §5a)
            got = item_sets.select(p.events, spec, want, until=snap["at"], n=n, offset=offset)
            page = its.listing(p.events, spec, kind=want.kind, state="\0", until=snap["at"], n=1)   # its kinds and counts
            return _as_listed({**page, **got}, one("q"), int(one("per_materialization") or 0), bool(one("shown")), one("hide"))
        fin = one("finished") or "hide"
        if fin not in ("hide", "waits", "show"):
            raise BadSet(f"finished={fin}: hide, waits or show")
        hide = fin != "show" and not one("state") and not one("q") and spec is not None   # never a searched or chosen state
        paged = bool(one("materialization")) and one("materialization") in its.kinds_of(spec)   # a materialization's page (SPEC §5a): searched, sorted
        if paged:
            from ..spec.item_systems import kind_systems
            frame = its.listing(p.events, spec, kind=one("materialization"), state="\0", until=snap["at"], n=1)
            vis = None
            if hide:                                  # its page in its other states, paged by the index
                frame = {**frame, "materializations": _with_hidden(frame["materializations"])}
                k = next((k for k in frame["materializations"] if k["name"] == one("materialization")), None)
                if k and k["hidden"]:
                    vis = [s for s in dict.fromkeys([*k["states"], *k["counts"]]) if s not in its.hidden_states(k)]
            page = its.kind_page(p.events, spec, one("materialization"), one("state"), snap["at"], n, max(0, offset),
                                 (one("q") or "").strip() or None, one("sort") or None, states=vis)
            got = {**frame, **page, "items": [its._listed(i, its.kinds_of(spec), kind_systems(spec)) for i in page["items"]]}
        else:
            got = its.listing(p.events, spec, kind=one("materialization"), state=one("state"), until=snap["at"], n=n, offset=offset)
        pk = int(one("per_materialization") or 0)
        if pk and not one("materialization") and not one("state") and spec is not None:   # each kind's newest, however busy the rest
            have = {}
            for i in got["items"]:
                have[i.get("materialization")] = have.get(i.get("materialization"), 0) + 1
            for k in got["materializations"]:
                if have.get(k["name"], 0) < min(pk, sum(k["counts"].values())):
                    more = its.listing(p.events, spec, kind=k["name"], until=snap["at"], n=pk)["items"]
                    got["items"] = [i for i in got["items"] if i.get("materialization") != k["name"]] + more
        if hide and not paged:
            got = _unfinished(p, spec, got, one("materialization"), snap["at"], n, offset, pk, set((one("hide") or "").split(",")))
        if want is not None:
            got["set"] = {"says": want.says(), "params": want.params()}
        out = _as_listed(got, None if paged else one("q"), 0 if paged else int(one("per_materialization") or 0), bool(one("shown")),
                         one("hide"))
        if one("q") and not paged:                    # a finished match is listed, and counted apart (a kind's: its finished)
            hid = {k["name"]: set(its.hidden_states(k)) for k in out["materializations"]}
            out["finished_matched"] = {k: n_ for k in hid if (n_ := sum(i.get("materialization") == k and i.get("state") in hid[k]
                                                                      for i in out["items"]))}
        if getattr(spec, "remotes", None):            # each remote's own section, asked by the page on its own
            out["remotes"] = [{"name": k, "url": r["url"]} for k, r in spec.remotes.items()]
        # eta=0: without the estimates, whose first asking starts their simulation (the dashboard reads the kinds alone)
        est = _estimates(p, m, snap, one("whatif")) if one("eta") != "0" else None
        if est and est.get("items"):                  # each open item's estimate (SPEC §5a, Completion estimates)
            out["items"] = [{**i, "eta": {k: est["items"][i["id"]].get(k) for k in ("p50", "p90", "why", "runs")}}
                            if i["id"] in est["items"] else i for i in out["items"]]
        if spec is not None:                          # an agent's object with a run open: "running for 11m" in its state's place
            out["items"] = _stopped_runs(p, snap, its.with_runs(p.events, spec, out["items"], snap["at"]))
        return out
    if head == "series":                          # behaviour over time: each part's values, bucketed over the window
        refs = [r for r in (one("refs") or "").split(",") if r]
        out = series.series(p, snap, refs, int(one("points") or series.POINTS), bool(one("strip")))
        if one("replay"):                         # and what the model says: its replay, and its projection past now
            from .numbers_api import add_to_series
            add_to_series(live, p, snap, out, one("inputs") or "hold", one("whatif"),
                          "replay" if one("fan") == "replay" else bool(one("fan")), one("loops"))
        return out
    if head == "dominance":                       # which feedback loops drive the behaviour, and when (Loops That Matter)
        from .numbers_api import loop_dominance
        return loop_dominance(live, p, snap, int(one("points") or series.POINTS), one("loop"))
    if head == "whatif-fit":                      # a what-if's fit before anything is stored: per stock, and its payoff
        from .numbers_api import whatif_fit
        return whatif_fit(live, p, snap, one("whatif"))
    if head == "proposal-effect":                 # proposals simulated, alone or all pending together: nothing written
        from .numbers_api import effect
        return effect(live, p, snap, one("ids"))
    if head == "impact":                          # a fix's or a change's impact report (SPEC §12n), on its item's page
        from .numbers_api import impact
        return impact(live, p, snap, one)
    if head == "loop-control":                    # the loop as a control engineer reads it: identified, analysed, monitored
        from .control_api import get as control
        return control(live, p, snap, one("goal") or "")
    if head == "loop-scope":
        return series.scope(p, snap, one("goal") or "", int(one("points") or series.POINTS))
    if head == "resident" and name:               # a resident agent: busy or ready, its queue, its state (SPEC §9.3)
        from ..resident.api import get as resident
        return resident(p, unquote(name))[1]
    if head == "assistant":                       # the Query page's assistant: on or off, a conversation's asks
        from ..query.assistant import get as assistant
        return assistant(p, q)
    if head == "queries":                         # the queries looked at and kept: the nav bar's, and proposals
        from ..savedqueries import listing, one as saved_one
        return saved_one(p, f"ergostat.query/{name}") if name else listing(p)
    if head == "layout" and name == "solve":       # a constraint-model solve's progress (web/layout_solve.py)
        from .layout_solve import get as layout_solved
        return layout_solved(one("job"), one("facts"), one("page"), one("band"), one("layout"))
    if head == "layouts":                         # the last layout a page was seen in, per band (layoutmemory.py)
        from ..layoutmemory import get as layout
        return layout(p, one("page"))
    if head == "messages":                        # the owner's messages, about one item or all (SPEC §12h)
        from .messages_api import listing
        return listing(p, one("item") or None, one("id") or None)
    if head == "report" and name:                 # a report upstream: its text, its link, its scrub log (SPEC §12m)
        from .reports_api import get as report
        return report(p, "/".join(unquote(x) for x in parts[1:]))
    if head == "actions":                         # gated actions sessions asked for, about one item or all (SPEC §12k)
        from .actions_api import listing as actions
        return actions(p, one("item") or None, bool(one("classes")))
    if head == "inbox":                           # everything waiting on a person (SPEC §12o)
        from .actions_api import inbox
        return inbox(p)
    if head == "trust":                           # how far blocks' claims hold, by block, rung and model (SPEC §12g)
        from ..claims import trust
        return trust.table(p, snap["at"] - max(snap["window"], trust.WEEK), snap["at"])
    if head == "verdicts":                        # finished work held to what the owner meant (SPEC §12i)
        from .verdicts_api import table as verdicts
        return verdicts(p, snap)
    if head == "items-graph":                     # the Items page's Graph and Timeline: relations (SPEC §5a)
        from .eta_api import merge
        from .relations_api import graph as items_graph
        est = _estimates(p, m, snap, one("whatif"))   # None while the first is worked out: the legend says so
        return {**merge(items_graph(p, m, snap, q), est), "eta_pending": est is None and abs(time.time() - snap["at"]) < 5}
    if head == "forecast":      # the forecast as last worked out (SPEC §5a, The forecast): a remote's (asked there
        from ..numbers.forecast import served  # within its budget, remote/items.py), or this one's
        from ..numbers.yields import parse as group_ask
        from ..remote import items as remote_items
        from .eta_api import current
        ids, kinds = list(dict.fromkeys(q.get("item") or [])), [k for k in (one("materializations") or "").split(",") if k]
        try:                                          # a group's counts asked (SPEC §5a, Group counts)
            ask = group_ask({k: one(k) for k in ("group", "by", "at_least", "confidence") if k in q})
        except ValueError as e:
            raise BadSet(f"forecast: {e}") from None
        if "remote" in q:
            return remote_items.forecast(getattr(m, "spec", None), one("remote"), ids, kinds, ask)
        if len(ids) > remote_items.FORECAST_IDS:
            raise BadSet(f"at most {remote_items.FORECAST_IDS} items a call (item=)")
        if abs(time.time() - snap["at"]) >= 5:
            raise BadSet("forecast: answers as the record is now (never at=)")
        est = current(p, m)
        return served(est, ids if "item" in q else None, kinds or None, ask=ask) if est is not None else \
            {"schema": "forecast/v1", "pending": True, "items": {}, "none": "the forecast is being worked out; ask again"}
    if head == "items-groups":                    # how far along each group is (SPEC §5a, Progress per group)
        from ..spec.grouptally import progress
        if abs(time.time() - snap["at"]) >= 5:
            raise BadSet("items-groups: answers as the record is now (never at=)")
        return progress(p.events, getattr(m, "spec", None), one("materialization") or "", one("by") or "", snap["at"],
                        snap["at"] - snap["window"], one("points") or 60)
    if head == "items-flow":
        return series.items_flow(p, snap, one("materialization") or "", int(one("points") or series.POINTS))
    if head == "runs":                            # every block's runs (ergostat.run), bounded: a system's Overview
        from ..spec import itemstats
        since, until = series.span(p, snap)
        return itemstats.runs(p, getattr(m, "spec", None), since, until, max(2, min(int(one("points") or 30), 120)))
    if head == "costs":                           # what a system's work consumes: AI spend, CPU, memory (costs/overview.py)
        from ..costs.overview import costs
        since, until = series.span(p, snap)
        if one("span"):                           # the panel's own span, ending at the page's moment
            from ..durations import DurationError, parse_duration
            try:
                since = until - parse_duration(one("span"), "span")
            except DurationError as e:
                raise BadSet(f"costs: {e}") from None
        return costs(p, getattr(m, "spec", None), one("system") or None, since, until, int(one("points") or 24),
                     now=snap["at"])
    if head == "residuals":
        return snap["residuals"]
    if head == "parts":
        rd = graph.readings(p, at)
        agent = lambda n: ({"name": n, "kind": m.agents[n].kind, "rung": m.agents[n].rung} if n in m.agents else None)  # noqa: E731
        return {
            "stock": [{"name": n, "value": snap["stocks"][n]["value"], "unit": x.unit, "points": snap["stocks"][n]["points"][-40:],
                       "sensor": snap["stocks"][n]["sensor"], "inflow": snap["stocks"][n]["inflow"],
                       "outflow": snap["stocks"][n]["outflow"],
                       "systems": x.systems} for n, x in m.stocks.items()],
            "flow": [{"name": n, "from": x.source, "to": x.target, "rate": snap["flows"][n]["rate"], "how": snap["flows"][n]["how"],
                      "valve": snap["flows"][n]["valve"]} for n, x in m.flows.items() if not x.disturbance],
            "disturbance": [{"name": n, "from": x.source, "to": x.target, "rate": snap["flows"][n]["rate"], "how": snap["flows"][n]["how"],
                             "estimated": snap["flows"][n]["estimated"]} for n, x in m.flows.items() if x.disturbance],
            "valve": [{"name": n, "flow": x.flow, "mode": x.mode, "agent": agent(x.agent), "position": rd.get(f"valve/{n}"),
                       "last": (snap["flows"].get(x.flow, {}).get("openings") or {}).get("last"),
                       "rate": snap["flows"].get(x.flow, {}).get("rate")} for n, x in m.valves.items()],
            "sensor": [{"name": n, "measures": x.measures, "agent": agent(x.agent), "reading": rd.get(n),
                        "at": (p.measurements.latest(f"sensor/{n}") or (None,))[0]} for n, x in m.sensors.items()],
            "controller": [{"name": n, "holds": x.holds, "setpoint": x.setpoint, "status": snap["loops"][n]["status"],
                            "agent": agent(x.agent), "open_loop": x.open_loop} for n, x in m.controllers.items()],
            "system": [{"name": s_, "description": m.systems[s_].description if s_ in m.systems else "", "parts": len(m.members(s_)),
                        "loops": [n for n in snap["loops"] if n in m.members(s_)],
                        "off": [n for n in snap["loops"] if n in m.members(s_) and snap["loops"][n]["status"] in ("off", "open")]}
                       for s_ in m.system_names()],
        }
    if head == "part":
        kind = name
        pname = unquote(parts[2]) if len(parts) > 2 else None
        table = m.tables().get("flow" if kind == "disturbance" else kind)
        if table is None or pname not in table:
            return None
        x = table[pname]
        out = {"kind": x.kind if not getattr(x, "disturbance", False) else "disturbance", "model": x.__dict__}
        out["inferred"] = (inferred_of(getattr(m, "spec", None), "flow", getattr(x, "flow", None)) if kind == "valve" else
                           inferred_of(getattr(m, "spec", None), "flow" if kind == "disturbance" else kind, pname))
        if kind == "stock":
            out["now"] = snap["stocks"].get(pname)
            if getattr(m, "spec", None) is not None:           # a materialization's items, or read from outside (SPEC §6)
                from ..sensing import measured_from
                out["measured_from"] = measured_from(m.spec, pname)
            if pname in getattr(getattr(m, "spec", None), "auxiliaries", {}):
                from .numbers_api import part_numbers
                out["numbers"] = part_numbers(live, p, snap, "auxiliary", pname)
        elif kind in ("flow", "disturbance"):
            out["now"] = snap["flows"].get(pname)
            if getattr(m, "spec", None) is not None:
                from ..dynamics import equation
                from ..spec.findings import unit_of
                from ..spec.ir import Ref
                from .numbers_api import part_numbers
                out["equation"] = equation(m.spec, pname)
                out["unit"] = unit_of(m.spec, Ref("flow", pname))       # what moves: its own unit, else its stocks'
                out["numbers"] = part_numbers(live, p, snap, "flow", pname)
        elif kind == "sensor":
            sid, since = f"sensor/{pname}", snap["at"] - snap["window"]
            out["now"] = {"readings": p.measurements.range(sid, since, snap["at"], last=60),
                          "count": p.measurements.count(sid, since, snap["at"])}
        elif kind == "valve":
            out["now"] = {"openings": p.events.query(n=300, type="valve.opened", item=pname),
                          "flow": snap["flows"].get(x.flow)}
        elif kind == "controller":
            out["now"] = {"loop": snap["loops"].get(pname),
                          "decisions": p.events.query(n=20, type="controller.decided", item=pname)}
        if kind in ("stock", "flow", "disturbance", "sensor"):   # what goes through it: its items (SPEC §5a, which items)
            out["items"] = _items_of(p, m, kind, pname, snap)
        spec = getattr(m, "spec", None)
        if kind in ("stock", "flow", "disturbance", "sensor") and spec is not None:   # what it counts, first in its panel
            from ..spec import item_sets
            out["counts"] = item_sets.counted_by(spec, "flow" if kind == "disturbance" else kind, pname)
        if kind in ("flow", "valve") and spec is not None:                   # the items leased to the blocks moving it
            from ..spec import item_sets
            out["leases"] = item_sets.leased_by(p.events, spec, x.flow if kind == "valve" else pname, snap["at"])
        agent = getattr(x, "agent", None)
        if agent and agent in m.agents:
            out["agent"] = {"name": agent, "kind": m.agents[agent].kind, "rung": m.agents[agent].rung}
        if kind in ("stock", "flow", "disturbance"):     # what the record says of it: not exercised, with its span
            from .numbers_api import exercised
            aux = pname in getattr(getattr(m, "spec", None), "auxiliaries", {})
            ref = f"{'auxiliary' if aux else 'stock' if kind == 'stock' else 'flow'}.{pname}"
            out["findings"] = [x for x in exercised(live, p, snap) if x["about"] == ref]
        return out
    return None


PUSH_LIMIT = 4 * 1024 * 1024        # the largest push read (bytes)


def handler(project):
    live = Live(project)
    token = secrets.token_urlsafe(24)                    # this run's: written into the page, asked of every write

    class Handler(BaseHTTPRequestHandler):
        timeout = 10                                   # an idle browser connection gives its thread back
        public, origins = True, frozenset()            # until _gate says who asks
        READER = "anyone (public, read only)"          # who asks under a name declared open: read (SPEC §4d)
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str, tagged: bool = False, cache: str = "no-cache"):
            """An answer; ``tagged`` (a GET's 200): with its ETag, and asked again by the browser with it each
            time (``no-cache``), so an answer that did not change since is a 304 with no body: the page
            refreshes every few seconds, and an item's images and files are drawn again each time. A static
            file asked for with its current version is kept for good instead (``cache``)."""
            self.sent = len(body)
            try:
                tag = f'"{hashlib.blake2b(body, digest_size=12).hexdigest()}"' if tagged and code == 200 else None
                same = tag is not None and tag in (self.headers.get("If-None-Match") or "")
                self.send_response(304 if same else code)
                if tag:
                    self.send_header("ETag", tag)
                if ISOLATE:                          # cross-origin isolated (SharedArrayBuffer: Z3 in the page)
                    self.send_header("Cross-Origin-Opener-Policy", "same-origin")
                    self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
                if not same:
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache if tag else "no-store")
                self.end_headers()
                if not same:
                    self.wfile.write(body)
            except GONE as e:                        # the page stopped waiting: a line in the log, not a traceback
                went_away(self.path, len(body), e)

        def _file(self, rel: str, page: bool = False):
            p = live.get()
            roots = [r.resolve() for r in (p.model.path.parent if p.model.path else None, p.dir) if r]
            state = Path(p.dir).resolve()
            for root in roots:
                f = (root / rel).resolve()
                if self.public and (f == state or state in f.parents):   # under a public name: never the state's (its tokens)
                    continue
                if (root == f or root in f.parents) and f.is_file():
                    if f.stat().st_size > FILE_LIMIT:
                        return self._send(413, b"too big to show", "text/plain")
                    if page and f.suffix.lower() == ".md":     # opened in the browser: shown rendered, its relative links kept
                        return self._send(200, md_page(f.name, f.read_text(errors="replace")), "text/html; charset=utf-8")
                    return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream", True)
            return self._send(404, b"not found", "text/plain")

        def _gate(self) -> str | None:
            """Who asks, or None with the refusal sent. ``owner``: a request addressed to this server by its own name
            (a page on another site whose name was pointed at 127.0.0.1, DNS rebinding, sends its own name as the
            Host, and is refused). Under a public name the model declares, or through Cloudflare whatever the Host
            (a tunnel that rewrites it), only the email a valid Cloudflare Access login names (SPEC §4d)."""
            from .. import webaccess as wa
            port = self.server.server_address[1]
            host = (self.headers.get("Host") or "").lower()
            local = host in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
            web = wa.of(getattr(live.get().model, "spec", None))
            public = web is not None and host in web.names
            self.origins, self.public = {f"http://{host}"}, True
            if not (public or local):
                return self._send(403, b"not this server's name", "text/plain")
            if not public and not any(self.headers.get(h) for h in wa.HEADERS):
                self.public = False
                return "owner"
            if public and web.open:                       # declared public and read only: no login, and no writes
                return self.READER
            try:
                who = wa.verify(web, self.headers.get("Cf-Access-Jwt-Assertion"))
            except wa.Refused as e:
                return self._send(e.code, json.dumps({"error": str(e)}).encode(), "application/json")
            self.origins = {f"https://{n}" for n in web.names}
            return who

        def _local(self) -> bool:
            from ..intake.token import allowed
            return allowed(self.client_address[0], [])

        def _layout_solve_public(self):
            """A page's constraint-model layout asked under a public, read-only name (no page token there): it computes
            the layout and writes nothing, so it is answered like the Z3 endpoint, only from the page itself (its own
            origin, http or https: a tunnel's)."""
            origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")
            host = (self.headers.get("Host") or "").lower()
            mine = origin is None or origin.lower() in self.origins or urlsplit(origin.lower()).netloc == host
            if not mine or (site is not None and site not in ("same-origin", "none")):
                return self._send(403, b'{"error": "only the page may ask"}', "application/json")
            from .layout_solve import BODY_MOST as LAYOUT_MOST
            from .layout_solve import post as layout_solve
            n = int(self.headers.get("Content-Length") or 0)
            if n > LAYOUT_MOST:
                return self._send(413, b'{"error": "layout/solve: a body of at most 32 MB"}', "application/json")
            body = self.rfile.read(n) if n else b""
            code, data = layout_solve(self.live, body)
            return self._send(code, json.dumps(data, default=str).encode(), "application/json")

        def _layout_z3(self):
            """The page's constraint model solved by Z3 on the server (ergostat/layout/z3solve.py; the optional extra
            ``solver``): the page sends the model's SMT-LIB text (lib/layout/z3/smt.ts) and gets the panels' states,
            forms, rows and places, the links on, and each level's cost; or, asked "why not", the rules that forbid each
            panel. It writes nothing, so a public read-only page may ask it too; only from the page itself (its own
            origin), its deadline at most 3 s, two at a time."""
            origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")
            host = (self.headers.get("Host") or "").lower()
            mine = origin is None or origin.lower() in self.origins or urlsplit(origin.lower()).netloc == host   # (http or https: a tunnel's)
            if not mine or (site is not None and site not in ("same-origin", "none")):
                return self._send(403, b'{"error": "only the page may ask"}', "application/json")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 16 << 20:
                return self._send(413, b'{"error": "a model is at most 16 MB"}', "application/json")
            from ..layout import z3solve
            try:
                q = json.loads(self.rfile.read(n) or b"{}")
                from .layout_solve import _z3 as one_solve   # (Z3's work one at a time: a page solve renews its context)
                with one_solve:
                    if q.get("why") is not None:
                        data = {"why": z3solve.why_not(q["hard"], q["objectives"], [int(i) for i in q["why"]], q.get("costs"), int(q.get("deadlineMs") or 2000))}
                    else:
                        data = z3solve.solve(q["hard"], q["objectives"], q.get("start") or [], int(q["panels"]), int(q["links"]), int(q.get("deadlineMs") or 1000))
                code = 200
            except z3solve.Missing as e:
                code, data = 501, {"error": str(e)}
            except (ValueError, KeyError, TypeError) as e:
                code, data = 400, {"error": f"not a model: {e}"}
            return self._send(code, json.dumps(data).encode(), "application/json")

        def do_POST(self):
            """The page's one kind of write: the owner accepting or dismissing a proposal, asking for
            estimates, or sending the work a message. Only from the page itself: addressed to this server by its own name (the Host
            header), from its own origin (Origin, Sec-Fetch-Site), and carrying the token this run of the
            server wrote into the page it served, which no other page can read. Events pushed (``/api/events``,
            ``/api/hooks/NAME``) carry the state directory's token instead (``intake/``)."""
            u = urlsplit(oldwords.url(self.path))
            if u.path == "/api/events" or u.path.startswith("/api/hooks/"):
                from .push_api import post as push
                n = int(self.headers.get("Content-Length") or 0)
                code, data = push(live, u.path, parse_qs(u.query), self.headers, self.client_address[0],
                                  self.rfile.read(n) if 0 < n <= PUSH_LIMIT else None, n)
                return self._send(code, json.dumps(data, default=str).encode(), "application/json")
            if u.path.startswith("/api/remote/"):                # read only, whoever asks (its token admits)
                return self._remote(u)
            if not self._local():                         # another machine may only push, or read /api/remote/
                return self._send(403, b'{"error": "only events may be pushed from another machine"}', "application/json")
            who = self._gate()
            if who is None:
                return None
            if u.path == "/api/layout/z3":                # a page laid out by Z3: a computation, nothing written
                return self._layout_z3()
            if who == self.READER and u.path == "/api/layout/solve":   # a page's layout solve computes, writes nothing
                return self._layout_solve_public()
            if who == self.READER:
                return self._send(403, b'{"error": "this name is public and read only (web: open: read)"}', "application/json")
            origin = self.headers.get("Origin")
            fetch_site = self.headers.get("Sec-Fetch-Site")
            if (not u.path.startswith("/api/") or (origin is not None and origin.lower() not in self.origins)
                    or (fetch_site is not None and fetch_site not in ("same-origin", "none"))
                    or not secrets.compare_digest(self.headers.get("X-Ergostat-Token") or "", token)):
                return self._send(403, b'{"error": "only the page may ask"}', "application/json")
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(min(n, 65536)) if n else b""
            from ..webaccess import acting, done
            from .numbers_api import post
            as_who = acting(who)                           # what this write records says who made it (SPEC §4d)
            try:
                q = parse_qs(u.query)
                if u.path == "/api/message":                # the owner's words to the work in flight (SPEC §12h)
                    from .messages_api import post as message
                    code, data = message(live, q, body)
                elif u.path == "/api/textlink/correct":    # the owner's word on a text link (action set correct)
                    from .textlink_api import post as correct
                    code, data = correct(live, body)
                elif u.path.startswith("/api/control/"):   # a loop's process, tuning or step test: the owner's answer
                    from .control_api import post as control
                    code, data = control(live, u.path.removeprefix("/api/"))
                elif u.path.startswith("/api/report/"):    # the owner marking a report upstream (SPEC §12m)
                    from .reports_api import post as report
                    code, data = report(live, u.path.removeprefix("/api/"), q)
                elif u.path.startswith("/api/action/"):    # the owner's answer to a gated action held (SPEC §12k)
                    from .actions_api import post as action
                    code, data = action(live, u.path.removeprefix("/api/"), q)
                elif u.path.startswith("/api/inbox/"):     # the owner's answer to anything waiting on them (SPEC §12o)
                    from .actions_api import answer
                    code, data = answer(live, u.path.removeprefix("/api/"), q)
                elif u.path.startswith("/api/verdict/"):   # the owner on the intent judge: overrule, reopen (SPEC §12i)
                    from .verdicts_api import post as verdict
                    code, data = verdict(live, u.path.removeprefix("/api/"), q)
                elif u.path.startswith("/api/intent/"):    # a proposed decision or correction: the owner's answer
                    from .intent_api import post as intent
                    code, data = intent(live, u.path.removeprefix("/api/"), q)
                elif u.path == "/api/propose" and q.get("keep") == ["dashboard"]:   # a dashboard kept, for Accept
                    from .numbers_api import keep
                    code, data = keep(live, body)
                elif u.path in ("/api/dashboards/save", "/api/dashboards/reset"):   # edited in place: written now
                    from .numbers_api import save
                    code, data = save(live, body, _window(q), reset=u.path.endswith("/reset"))
                elif u.path in ("/api/goals/draft", "/api/goals/save"):   # a goal made from a query (Query page)
                    from .numbers_api import goal
                    code, data = goal(live, u.path.removeprefix("/api/"), body, _window(q))
                elif u.path == "/api/query/draft":   # a `# ... !!make` line: the query drafter (an AI agent) drafts
                    from ..query.drafter import post as draft
                    code, data = draft(live, body, _window(q))
                elif u.path in ("/api/page/draft", "/api/page/kept", "/api/page/dropped"):   # a question answered with a page
                    from ..query.pagedrafter import post as page_draft
                    code, data = page_draft(live, u.path.removeprefix("/api/"), body, _window(q))
                elif u.path == "/api/assistant/ask":   # the Query page's assistant asked (query/assistant.py)
                    from ..query.assistant import post as assistant_ask
                    code, data = assistant_ask(live, body, _window(q))
                elif u.path.startswith("/api/queries/") or u.path == "/api/remark":   # queries looked at, named, kept; remarks
                    from ..savedqueries import post as saved_queries
                    code, data = saved_queries(live, u.path.removeprefix("/api/"), body)
                elif u.path == "/api/layout/solve":   # a page laid out by the constraint model (layout/z3page.py)
                    from .layout_solve import BODY_MOST as LAYOUT_MOST
                    from .layout_solve import post as layout_solve
                    if n > len(body):                 # (its sections, their answers, each drawing's parts measured)
                        body += self.rfile.read(min(n, LAYOUT_MOST) - len(body))
                    code, data = (413, {"error": "layout/solve: a body of at most 32 MB"}) if n > LAYOUT_MOST else \
                        layout_solve(live, body)
                elif u.path == "/api/layouts/seen":   # a page seen laid out: kept only when it changed
                    from ..layoutmemory import post as layout_seen
                    code, data = layout_seen(live, body)
                elif u.path in ("/api/use/viewed", "/api/use/ran"):   # the owner's use of the page (record-use: true)
                    from ..understanding import post as use
                    code, data = use(live, u.path.removeprefix("/api/"), body)
                elif u.path == "/api/ladder/assist":   # an Inbox entry of a role in assist opened: its candidate asked
                    from ..assist import post as assist
                    code, data = assist(live, body)
                elif u.path in ("/api/materializations/try", "/api/materializations/save", "/api/materializations/review",
                                "/api/materializations/fold", "/api/events/query", "/api/events/kinds"):   # the materialization workbench (SPEC §5a)
                    from .materialization_api import BODY_MOST
                    from .materialization_api import post as materialization
                    if n > len(body):
                        body += self.rfile.read(min(n, BODY_MOST) - len(body))
                    code, data = (413, {"error": "a try's body is at most 8 MB"}) if n > BODY_MOST else \
                        materialization(live, u.path.removeprefix("/api/"), body, _window(q))
                else:
                    code, data = post(live, u.path.removeprefix("/api/"), _window(q), q)
            except Exception as e:                      # a broken request never takes the page down
                crash_noted(live, e, "web")                # a report for the owner (SPEC §12m)
                code, data = 500, {"error": f"{type(e).__name__}: {e}"}
            finally:
                done(as_who)
            return self._send(code, json.dumps(data, default=str).encode(), "application/json")

        def _remote(self, u):
            """The remote API (SPEC §4c, ``remote_api.py``): read only, behind a consumer's bearer token; off (404)
            until a token is made. No Host check: a tunnel or a proxy sends its own name, and the token admits."""
            from ..remote import tokens
            from . import remote_api
            p = live.get()
            if not tokens.load(p.dir):
                return self._send(404, b'{"error": "the remote API is off (ergostat remote token NAME turns it on)"}',
                                  "application/json")
            if self.command != "GET":
                return self._send(405, b'{"error": "the remote API is read only"}', "application/json")
            auth = self.headers.get("Authorization") or ""
            who = tokens.who(p.dir, auth[7:].strip() if auth.lower().startswith("bearer ") else None)
            if who is None:
                return self._send(401, b'{"error": "a token is needed: Authorization: Bearer TOKEN"}', "application/json")
            wait = remote_api.allowed(who)
            if wait is not None:
                try:
                    self.send_response(429)
                    self.send_header("Retry-After", str(max(1, round(wait))))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except GONE:
                    pass
                return None
            try:
                code, data = remote_api.answer(live, u.path.removeprefix("/api/remote/"), parse_qs(u.query))
            except BadSet as e:
                code, data = 400, {"error": str(e)}
            except Exception as e:                      # a broken request never takes the page down
                code, data = 500, {"error": f"{type(e).__name__}: {e}"}
            version = data.get("version") if isinstance(data, dict) and u.path.rstrip("/").endswith("/model") else None
            if version and code == 200 and f'"{version}"' in (self.headers.get("If-None-Match") or ""):
                try:
                    self.send_response(304)
                    self.send_header("ETag", f'"{version}"')
                    self.end_headers()
                except GONE:
                    pass
                return None
            body = json.dumps(data, default=str).encode()
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if version:
                    self.send_header("ETag", f'"{version}"')
                self.end_headers()
                self.wfile.write(body)
            except GONE as e:
                went_away(self.path, len(body), e)
            return None

        def do_GET(self):
            """A GET, read: dropped unanswered when its client has left or it waited past WAITED_MOST in the queue
            (the pooled server's; web/__init__.py), and one line in the log when it took longer than SLOW_S."""
            job = getattr(self.server, "local", None)
            taken = getattr(job, "taken", None) or time.monotonic()
            waited = taken - (getattr(job, "queued", None) or taken)
            if job is not None and (waited > WAITED_MOST or left(self.connection)):
                self.close_connection = True
                return live.web.note("dropped", self.path, f"{'the client left' if waited <= WAITED_MOST else 'too old'}"
                                     f" after {waited:.1f}s in the queue")
            self.sent = 0
            try:
                return self._get()
            finally:
                worked = time.monotonic() - taken
                if waited + worked > SLOW_S:
                    live.web.note("slow", self.path, f"waited {waited:.1f}s in the queue, {worked:.1f}s working, "
                                                     f"{self.sent // 1024} KB")

        def _get(self):
            u = urlsplit(oldwords.url(self.path))
            if u.path.startswith("/api/remote/"):                # read only, behind its token: from any machine (SPEC §4c)
                return self._remote(u)
            if not self._local():                         # another machine may only push (intake: bind:) or read /api/remote/
                return self._send(403, b"only events may be pushed from another machine", "text/plain")
            who = self._gate()
            if who is None:                                # another site's name, or no login under a public one
                return None
            if u.path == "/api/file":                      # a file an item names (file:PATH), from inside the project only
                return self._file((parse_qs(u.query).get("path") or [""])[0])
            if u.path.startswith("/api/file/"):            # the same, as a path: a Markdown file's relative links resolve
                navigating = "text/html" in (self.headers.get("Accept") or "") and "raw" not in parse_qs(u.query)
                return self._file(unquote(u.path.removeprefix("/api/file/")), page=navigating)
            if u.path.startswith("/api/"):
                try:
                    q = parse_qs(u.query)                   # (a blank search kept, to be refused: never "list all")
                    q.update({"search": [""]} if "search" not in q and "search" in parse_qs(u.query, True) else {})
                    from ..spec.itemindex import may_lag
                    with may_lag():                     # (a read: never waits to fold what the engine is folding)
                        data = api(live, u.path.removeprefix("/api/"), q, reader=who == self.READER)
                except BadSet as e:                     # an Items filter that is not one: said, as the asker's
                    return self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")
                except RemoteRefused as e:              # a remote not named, not answering, or asked enough (SPEC §4c)
                    return self._send(e.code, json.dumps({"error": e.why, "ok": False}).encode(), "application/json")
                except QueryError as e:                 # an Events query that is not one: said, as the asker's
                    return self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")
                except Exception as e:                  # a broken request never takes the page down
                    crash_noted(live, e, "web")                # a report for the owner (SPEC §12m)
                    return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}).encode(), "application/json")
                if data is None:
                    return self._send(404, b'{"error": "not found"}', "application/json")
                if u.path == "/api/export" and (q.get("format") or ["md"])[0] == "md":    # the document itself, for curl
                    return self._send(200, data["markdown"].encode(), "text/markdown; charset=utf-8")
                if u.path == "/api/stages/metrics":         # Prometheus's text format, for a scrape
                    return self._send(200, data["text"].encode(), "text/plain; version=0.0.4; charset=utf-8")
                return self._send(200, json.dumps(data, default=str).encode(), "application/json", True)
            if is_page_path(u.path):                       # the page (web/ui, built into static/app)
                name = APP
            elif u.path.startswith("/static/"):
                name = u.path.removeprefix("/static/")
            else:
                return self._send(404, b"not found", "text/plain")
            f = (STATIC / name).resolve()
            if STATIC.resolve() not in f.parents or not f.is_file():
                return self._send(404, b"not found", "text/plain")
            if name == APP:                                # the page carries this run's token for its writes
                # (its files are named by their hash already: a ?v= on its entry would load it twice, once as the
                # page asks and once as its chunks import it)
                body = f.read_text().replace('<meta charset="utf-8">',
                                             f'<meta charset="utf-8">\n<meta name="ergostat-token" content="{token}">', 1)
                if who == self.READER:                     # said on the page: no token, and why its buttons do nothing
                    body = body.replace(f'content="{token}">', 'content="">\n<meta name="ergostat-public" content="read only">', 1)
                return self._send(200, body.encode(), "text/html; charset=utf-8", True)   # never kept stale: no-cache, ETag
            asked = (parse_qs(u.query).get("v") or [""])[0]
            hashed = name.startswith("app/assets/")        # the app's files: named by their content's hash
            cache = FOREVER if hashed or (asked and asked == asset_version(name)) else "no-cache"
            self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream", True, cache)

    Handler.live = live
    return Handler
