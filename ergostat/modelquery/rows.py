"""The rows a model query makes (docs/bible/proposals/model-query.md 5.6 and section 12): its parts with their
readings, or what an expand step follows a link the model holds to (a materialization's states, fields, items and moves;
items' stays; blocks' runs and sessions; the events of blocks, items and sessions; a part's definition as written; the
Inbox's entries). Each reading and each column says its class: **compiled** (a PromQL, SQL or event query this query
wrote, in ``compiled``), **literal** (from the model) or **computed** (ergostat's own number: no query text)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, unquote

from .ask import Asker, label, regex, selector, text
from .graph import ModelGraph, Node
from .parse import QueryError

COMPILED, LITERAL, COMPUTED = "compiled", "literal", "computed"
RUN = "ergostat.run"
INBOX = "ergostat.inbox"
MOST_ROWS = 500
ITEMS_MOST = 5000       # a materialization's items read at most (as `first` takes): past it, the read is said, of the count
MOST_IDS = 50
DAY = 86400.0


@dataclass
class Rows:
    """Rows of one kind (``parts``, or the expand step that made them): typed columns, each with its role and
    class, and the rows as maps; a log's events, a document's text."""
    kind: str
    columns: list[dict]
    rows: list[dict]
    materialization: str | None = None
    log: list[dict] | None = None
    doc: dict | None = None
    of: list[str] = field(default_factory=list)

    def names(self) -> list[str]:
        return [c["name"] for c in self.columns]


# each kind of rows whose step's word is not the noun of what a row is: what a count of them is named by ("compared |
# count by time" draws a line of comparisons, not one called "compared"); a kind not here is named by its own word
NOUNS = {"compared": "comparisons", "moved": "moves", "refused": "refusals"}


def col(name: str, type_: str = "text", role: str | None = None, cls: str = COMPILED, unit: str = "") -> dict:
    return {"name": name, "type": type_, **({"role": role} if role else {}), "class": cls, **({"unit": unit} if unit else {})}


def _window(a: Asker) -> str:
    """The page's window in a range selector: a variable, written in when asked (so a copy of it follows the page)."""
    return "$window"


# ---- the readings of each kind of part (5.6): column → (class, type, how it is read)
def _loop(a: Asker, n: Node) -> dict:
    return (a.snap.get("loops") or {}).get(n.name) or {}


def _acting(a: Asker, n: Node) -> str:
    from ..stuck import actors
    return ", ".join(actors(a.spec, a.model, n.name, _loop(a, n)) or [])


def _stuck(a: Asker, n: Node) -> str | None:
    """Where a stuck or correcting goal's loop is (stuck.py); none for a goal met or unmeasured: nothing stops it."""
    lp = _loop(a, n)
    if lp.get("word") not in ("stuck", "correcting"):
        return None
    if (lp.get("stuck") or {}).get("says"):          # (the snapshot's own, as the goal's page says it)
        return lp["stuck"]["says"]
    from ..stuck import of
    try:
        got = of(a.p, a.snap, n.name)
    except Exception as e:                          # (never the answer's undoing)
        return f"cannot say ({type(e).__name__})"
    if got is None:                                 # (an open loop: nothing acts for it, which is where it is stuck)
        return "nothing acts for it" if lp.get("word") == "stuck" else None
    return got.get("says")


def _keeps(a: Asker, n: Node) -> str | None:
    """What a goal keeps, in its words (``unanswered-requests at 0``, ``model-error ≤ 0.05``), its setpoint in its
    unit's words (a time: ``oldest-running ≤ 21m``, never ``≤ 0.35`` hours), never a part's id."""
    from ..state import goal_keeps
    of = str(n.props.get("of") or "")
    stock = of.split(".", 1)[1] if "." in of else of
    if not stock:
        return None
    gl = (a.spec.goals or {}).get(n.name) if a.spec is not None else None
    return goal_keeps(a.spec, gl, stock, str(n.props.get("hold") or "")).removeprefix("keeps ")


def _held(a: Asker, n: Node) -> str | None:
    """What a goal holds, by name, with its kind when it is not a stock (an auxiliary is no level: never called one)."""
    name = _goal(a, n, "stock")
    gl = (a.spec.goals or {}).get(n.name) if a.spec is not None else None
    kind = gl.of.kind if gl is not None else "stock"
    return f"{name}, an {kind}" if name and kind == "auxiliary" else f"{name}, a {kind}" if name and kind != "stock" else name


def _root(a: Asker, n: Node) -> dict | None:
    """The root a goal off is held by (``ergostat held-up``'s fold, why/held.py: the root holding most of the items its
    stock counts), kept 30 s or until the record moves (``held.kept``: the item index and the model, never a scan);
    none at a past moment, for a goal not off, or when no unfinished item traces it."""
    if a.past:
        return None
    key = ("root", n.name)
    if key not in a.memo:
        from ..why import held
        a.computed_reading(n.id, "root")
        try:
            a.memo[key] = held.of_goal(held.kept(a.p), n.name)
        except Exception as e:                       # (never the answer's undoing)
            a.note(f"root: cannot say ({type(e).__name__})")
            a.memo[key] = None
    return a.memo[key]


def _root_words(a: Asker, n: Node) -> str | None:
    from ..why.held import KIND_WORDS
    r = _root(a, n)
    return f"{KIND_WORDS.get(r['kind'], r['kind'])}: {r['says']}" if r else None


def _who_acts(a: Asker, n: Node) -> str | None:
    r = _root(a, n)
    if not r:
        return None
    who = "you" if r.get("owner") in ("the owner", "owner") else r.get("owner") or "the owner"
    return f"{who}: {r['action']}" if r.get("action") else who


def _root_holds(a: Asker, n: Node) -> str | None:
    from ..durations import human
    r = _root(a, n)
    if not r or not r.get("holds"):
        return None
    by = ", ".join(f"{c} {w}" for w, c in list((r.get("by") or {}).items())[:3])
    return (f"{r['holds']} item{'s' if r['holds'] != 1 else ''}{f' ({by})' if by else ''}, waiting "
            f"{human(float(r.get('hours') or 0) * 3600)} in all")


def _root_evidence(a: Asker, n: Node) -> list[dict] | None:
    r = _root(a, n)
    if not r:
        return None
    return [{"text": str(x.get("says") or ""), "to": x.get("link")} for x in r.get("evidence") or []] or None


def _unit(a: Asker, n: Node) -> str | None:
    """The unit a goal's value is in (its stock's, flow's or auxiliary's): ``h`` for a time written as one (a setpoint
    like ``<= 55s``, read in hours); None when it has none."""
    gl = (a.spec.goals or {}).get(n.name) if a.spec is not None else None
    if gl is None:
        return None
    part = {"stock": a.spec.stocks, "flow": a.spec.flows, "auxiliary": a.spec.auxiliaries}.get(gl.of.kind, {}).get(gl.of.name)
    unit = (getattr(part, "unit", "") or "").strip()
    return unit or ("h" if getattr(gl, "timed", False) else None)


def _setpoint(a: Asker, n: Node) -> str | None:
    """A goal's setpoint as the textbooks write it (≤ 0, ≥ 2), from the model."""
    gl = (a.spec.goals or {}).get(n.name) if a.spec is not None else None
    if gl is None:
        return n.props.get("hold")
    from ..blockdiagram import _hold
    return _hold(gl)


def _openings(a: Asker, valves) -> int | None:
    vs = list(valves)
    if not vs:
        return 0
    got = a.events("type == 'valve.opened' and (" + " or ".join(f"key == {text(v)}" for v in vs) + ")", 0)
    return None if got is None else int(got.get("total") or 0)


def _runs_today(a: Asker, n: Node) -> int | None:
    got = a.sql("select count(*) as runs from item_list where materialization = :materialization and id >= :lo and id < :hi "
                f"and first >= :until - {DAY:g}", {"materialization": RUN, **_range(n.name)})   # (the day to the window's end)
    return got[1][0][0] if got and got[1] else None


from ..resident.api import TYPES as _RESIDENT
from . import load as _load


def _resident(a: Asker, n: Node, what: str):
    from ..resident.api import reading
    return reading(a.p, a.spec, n.name, what)


def queue(a: Asker, names) -> Rows:
    """``queue``: what waits for the next turn of the resident blocks selected (resident/batch.py), the owner's words
    first: ``arrived``, ``kind`` (message, answer, event, item), ``type``, ``item``, ``text``, ``from``, ``id``,
    ``priority``, ``block``. Worked out from the record now (computed: no query text)."""
    from ..resident.api import QUEUE_COLUMNS, queue_rows
    cols = [col(c, t, cls=COMPUTED) for c, t in QUEUE_COLUMNS] + [col("block", "text", cls=COMPUTED)]
    return Rows("queue", cols, queue_rows(a.p, a.spec, names))


def _running_since(a: Asker, n: Node) -> float | None:
    """When the block's newest run begun and not ended began (its ``ergostat.run`` object in ``running``: an id range of
    the index), none when no run of it is open."""
    return _open_since(a, n.name)


def _open_since(a: Asker, block: str) -> float | None:
    got = a.sql("select max(first) as since from item_list where materialization = :materialization and id >= :lo and id < :hi "
                "and state = 'running'", {"materialization": RUN, **_range(block)})
    return got[1][0][0] if got and got[1] else None


def _running_said(a: Asker, block: str) -> str | None:
    """"running for 11m (since 14:03)" while a run of the block is open (its open run in ``ergostat.run``), else none."""
    import time as _t

    from ..durations import human
    since = _open_since(a, block)
    if since is None:
        return None
    stop = ((a.snap.get("agents") or {}).get(block) or {}).get("running_stopped")
    if stop is not None and stop >= since:        # left open when ergostat stopped: it was running then, not now
        return f"was running when ergostat stopped ({_t.strftime('%H:%M', _t.localtime(stop))})"
    d = max(0.0, a.until - since)                    # (in whole minutes under the hour, as the page says a duration)
    return f"running for {f'{round(d / 60)}m' if 60 <= d < 3600 else human(d)} (since {_t.strftime('%H:%M', _t.localtime(since))})"


def _agent_state(a: Asker, n: Node) -> str | None:
    """Its state word: "running for 11m (since 14:03)" while a run of it is open, else its object's state
    (``ergostat.agent``: idle, failing, retired), as an agent's page and lists say it."""
    said = _running_said(a, n.name)
    if said is not None:
        return said
    got = a.sql("select state from item_list where materialization = :materialization and id = :id",
                {"materialization": AGENT, "id": f"{AGENT}/{n.name}"})
    return got[1][0][0] if got and got[1] else None


AGENT = "ergostat.agent"


def _agents_running(a: Asker, rows: list[dict]) -> None:
    """``ergostat.agent``'s items as a list says them: an agent's object with a run of it open says "running for 11m
    (since 14:03)" in its state's place (its open run in ``ergostat.run``: one id range of the index an agent, for the
    rows read alone, never the record), as the block's ``state`` reading does; its object's own state is untouched."""
    for r in rows[:MOST_ROWS]:
        i = str(r.get("id") or "")
        if i.startswith(AGENT + "/"):
            said = _running_said(a, i[len(AGENT) + 1:])
            if said is not None:
                r["state"] = said


def _range(block: str, i: int | str = "") -> dict:
    """A block's runs as the id range they are (``ergostat.run/<block>/...``): ``:lo`` and ``:hi`` bound."""
    lo = f"{RUN}/{block}/"
    return {f"lo{i}": lo, f"hi{i}": lo[:-1] + "0"}          # ('0' follows '/')


def _spend(blocks) -> str:
    bs = sorted(blocks)
    sel = f"ergostat_run_cost_usd{{block={label(bs[0])}}}" if len(bs) == 1 else f"ergostat_run_cost_usd{{block=~{regex(bs)}}}"
    return f"sum(sum_over_time({sel}[1d])) or vector(0)"          # (no run today: 0 spent, not unknown)


def finished_of(a: Asker, k: str) -> set[str]:
    """A materialization's finished states: those it declares, else the states its items reach and never leave, as the
    index tells it now (``finished.finish_of``: the ``model_states`` view's ``finished``), so an Overview's "open" and a
    materialization's "unfinished" count alike."""
    got = a.sql("select state from model_states where materialization = :materialization and finished = 1", {"materialization": k})
    if got is not None:
        return {r[0] for r in got[1]}
    return set(getattr((getattr(a.spec, "items", None) or {}).get(k), "finished", None) or ())


def _counted(a: Asker, n: Node) -> int | None:
    got = a.sql("select state, count(*) as n from item_list where materialization = :materialization group by state",
                {"materialization": n.name})
    if got is None:
        return None
    done = finished_of(a, n.name)
    return sum(c for s, c in got[1] if s not in done)


def _by_state(a: Asker, n: Node) -> list[dict] | None:
    """Its objects in each state now, in its states' order (a state none is in left out), each ``{state, n,
    finished}``: what a stat's ``segments`` draws as one thin bar."""
    got = a.sql("select state, count(*) as n from item_list where materialization = :materialization group by state",
                {"materialization": n.name})
    if got is None:
        return None
    k = (a.spec.items or {}).get(n.name)
    order = list(getattr(k, "states", None) or ())
    done = finished_of(a, n.name)
    now = {s: c for s, c in got[1] if c}
    return [{"state": s, "n": now[s], "finished": s in done}
            for s in sorted(now, key=lambda s: (order.index(s) if s in order else len(order), s))]


def _recorded(a: Asker, n: Node, last: float | None = None) -> int | None:
    """The events a block (as a source) recorded in the window, or in its last ``last`` seconds."""
    got = a.counted([n.name], a.until - last if last else a.since)
    return None if got is None else got[n.name]["total"]


def _defined(a: Asker, n: Node, what: str) -> str | None:
    """A materialization's reading of events as the model defines it: its ``query`` as written (none: its id pattern
    reads), its ``key`` (its key fields, or each event's own item), its ``id pattern`` (when its ids tell its items)."""
    k = (a.spec.items or {}).get(n.name) if a.spec is not None else None
    if k is None:
        return None
    if what == "query":
        return k.query.text.strip() if k.query is not None and isinstance(k.query.text, str) else None
    if what == "key":
        return ", ".join(str(x) for x in k.key) if k.key else "each event's own item"
    return k.id or None          # (as routes write its items' ids, declared or made from its key: 21.8)


def _kind(a: Asker, n: Node):
    return (a.spec.items or {}).get(n.name) if a.spec is not None else None


def _one_number(a: Asker, sql: str, params: dict) -> float | None:
    got = a.sql(sql, params)
    return got[1][0][0] if got and got[1] else None


ARRIVALS_SQL = ("select count(*) from transitions where materialization = :materialization and from_state is null "
                "and at > :since and at <= :until")


FINISHED_SQL = (
    # (its items that first reached a finished state in the window, and how long each took from its arrival: the
    #  spans entered in the window only, each item's own earlier spans looked up by its id, never every item's)
    'with fs as (select state from model_states where materialization = :materialization and finished = 1), '
    'f as (select id, min(entered) as at from item_spans where materialization = :materialization and state in (select state '
    'from fs) and entered > :since and entered <= :until group by id) '
    'select count(*), median(f.at - (select min(s.entered) from item_spans s where s.materialization = :materialization and '
    's.id = f.id)) from f where not exists (select 1 from item_spans e where e.materialization = :materialization and e.id = '
    'f.id and e.state in (select state from fs) and e.entered <= :since)')


def _on_map(a: Asker, n: Node) -> dict | None:
    """Its entry in the process map of the system the query starts from (None: the map does not draw it)."""
    return next((k for k in a.process_map().get("materializations") or [] if k.get("name") == n.name and not k.get("remote")),
                None)


def _finished(a: Asker, n: Node) -> tuple[int, float | None] | None:
    """How many of its items finished in the window (first reached one of its finished states in it), and the median
    of how long they took from arriving (none finished: None)."""
    got = a.sql(FINISHED_SQL, {"materialization": n.name})
    if not got or not got[1]:
        return None
    k, med = got[1][0]
    return int(k or 0), (float(med) if k and med is not None else None)


def _arrivals(a: Asker, n: Node) -> float | None:
    """Its objects arriving an hour over the window (their first move: from no state)."""
    got = _one_number(a, ARRIVALS_SQL, {"materialization": n.name})
    return None if got is None else HOUR * float(got) / max(1.0, a.until - a.since)


def arrivals_series(a: Asker, k: str, gr) -> list[float] | None:
    """Its objects arriving in each bucket of the grid ``gr`` (counted in SQL by the bucket, never read one by one)."""
    got = a.sql("select cast((at - :start) / :width as integer) as b, count(*) as n from transitions "
                "where materialization = :materialization and from_state is null and at > :since and at <= :until group by b",
                {"materialization": k, "start": gr.start, "width": gr.step})
    if got is None:
        return None
    vals = [0.0] * gr.n
    for b, c in got[1]:
        if b is not None:
            vals[min(gr.n - 1, max(0, int(b)))] += float(c or 0)
    return vals


def _kinds_of_event(a: Asker, n: Node) -> int | None:
    """The kinds of event it defines (``events:``; ergostat's own: the types it moves on)."""
    k = _kind(a, n)
    if k is None:
        return None
    return len(k.kinds) if k.handlers is not None else len(k.on or {})


def _title(name: str) -> str | None:
    from ..spec.item_systems import TITLES
    return TITLES.get(name)


def _fields_of(a: Asker, n: Node) -> int | None:
    """The fields the model gives its objects: those it declares (or shows, and keys by), and its state."""
    k = _kind(a, n)
    if k is None:
        return None
    return len(item_fields(a.spec, n.name)[0]) + (1 if k.states else 0)


# ---- the readings only the engine's snapshot holds (computed by ergostat: no query text): a goal's time off and back
#      in, a sensor's health, a block's failing run, open fault and raised alarm, a daemon's state, a system's quiet
def _goal(a: Asker, n: Node, key: str):
    return _loop(a, n).get(key)


def _sensor_health(a: Asker, n: Node) -> dict:
    """A sensor's reads as the snapshot holds them: ``failing`` (its newest read failed: why, how many in a row, when it
    last read), ``unmeasurable`` (nothing to measure yet: why), else ``reads``; ``never read`` when it has no reading."""
    for x in a.snap.get("sensors_failing") or ():
        if x.get("sensor") == n.name:
            return {"health": "failing", "why": x.get("why") or "", "in a row": x.get("in_a_row"),
                    "last read": x.get("last_read")}
    for x in a.snap.get("sensors_unmeasurable") or ():
        if x.get("sensor") == n.name:
            return {"health": "unmeasurable", "why": x.get("why") or "", "last read": None}
    store = getattr(a.p, "measurements", None)
    got = store.latest(f"sensor/{n.name}", a.until) if store is not None else None
    return {"health": "reads" if got else "never read", "why": None, "last read": got[0] if got else None}


def _agent(a: Asker, n: Node) -> dict:
    return (a.snap.get("agents") or {}).get(n.name) or {}


def _failing(a: Asker, n: Node) -> str | None:
    """Why a block's last run failed (its note), while it is failing; none when its last run did not fail."""
    x = _agent(a, n)
    if not x.get("failing"):
        return None
    return ((x.get("last") or {}).get("data") or {}).get("note") or "failed"


def _ladder(a: Asker, n: Node) -> dict:
    """The block's role on the ladder (the ladder package's readings): its move, phase and readings, folded from its
    own ``ladder.*`` events; empty for a block that never moved."""
    key = ("ladder", n.name)
    if key not in a.memo:
        got: dict = {}
        spec = a.spec
        b = spec.blocks.get(n.name) if spec is not None else None
        if b is not None:
            from ..ladder import readings as lrd
            try:
                r = lrd.readings(a.p, spec, n.name, a.until)
            except Exception:                                    # (a record that cannot be read: nothing said)
                r = None
            if r and (b.moving is not None or r["moves"]):
                got = r
        a.memo[key] = got
    return a.memo[key]


def _ladder_next(a: Asker, n: Node) -> dict:
    """Its next step down the ladder and when (ladder/moves.py ``next_step``); empty for a block the ladder has nothing
    to say of."""
    key = ("ladder next", n.name)
    if key not in a.memo:
        got: dict = {}
        if a.spec is not None and n.name in a.spec.blocks:
            from ..ladder import moves as lmv
            try:
                got = lmv.next_step(a.p, a.spec, n.name, a.until) or {}
            except Exception:                                    # (a record that cannot be read: nothing said)
                got = {}
        a.memo[key] = got
    return a.memo[key]


def _ladder_said(a: Asker, n: Node) -> str | None:
    """The role's place on the ladder in a line: "moving to narrow-ai (triage-narrow): shadow, matched 47 of the 50
    sampled"."""
    r = _ladder(a, n)
    if not r:
        return None
    if r["phase"] == "alone":
        last = r["moves"][-1] if r["moves"] else None
        return f"alone since its last move: {last.get('why') or 'accepted'}" if last else None
    if r["candidate"] == "retired":
        return f"retired check: nothing runs; {r['outcomes']['said']}"
    sample = f", 1 in {round(1 / r['sample']):g}" if r["sample"] and r["sample"] < 1 else ""
    return f"moving to {r['candidate_rung']} ({r['candidate']}): {r['phase']}{sample}, {r['agreement']['said']}"


RUNG_WORDS = ("person", "ai", "narrow-ai", "decision", "program", "rule")
RUNG_HINTS = ("the most general agent", "a universal AI agent", "an AI agent with one job",
              "a short model call with fixed answers", "deterministic code", "a threshold or a table",
              "the work designed out")


def _rung_n(a: Asker, n: Node) -> int:
    """Its rung as a place on the ladder, most general first (0 a person ... 5 a rule; 6 retired)."""
    r = str(n.props.get("rung") or "")
    return RUNG_WORDS.index(r) if r in RUNG_WORDS else 6


def _sched(x: dict) -> str:
    from ..durations import human
    return x.get("schedule") or (f"every {human(x['every'])}" if x.get("every") else "")


def _ago(a: Asker, t) -> str:
    from ..durations import human
    return f"{human(max(0.0, a.until - float(t)))} ago" if isinstance(t, (int, float)) else ""


def _collects(a: Asker, n: Node) -> dict | None:
    """A block only its daemon runs (a collector: a daemon and no schedule, trigger or lease): its daemon, as the
    engine last saw it."""
    x = _agent(a, n)
    b = (a.spec.blocks or {}).get(n.name) if a.spec is not None else None
    dn = (b.params or {}).get("daemon") if b is not None else None
    if not dn or x.get("every") or x.get("cron") or x.get("on") or x.get("leased"):
        return None
    from ..daemons.supervise import of_daemon
    return {"name": dn, **of_daemon(a.snap.get("daemons", {}), dn)}


def _not_run(a: Asker, n: Node) -> tuple[str, str] | None:
    """A block with no run on the record that is not failing, and why (it acted, as its changes say; or ergostat is
    not running here): its words and why, as the Agents list said them (agentParts.quiet)."""
    x = _agent(a, n)
    if x.get("last") or x.get("running_since") or _collects(a, n) or not (x.get("runs_itself") or x.get("every")
                                                                           or x.get("cron")):
        return None
    acted = (x.get("acted") or {}).get("says")
    if acted:
        return "no run here", f"it {acted} over the last day; no run of it is on this record"
    from ..runner import running_pid
    if not running_pid(a.p):
        return "not run yet", f"ergostat is not running here, so nothing runs it ({_sched(x) or 'it runs itself'})"
    return None


def _stands_out(a: Asker, n: Node) -> tuple[str, str] | None:
    """What makes a block stand out, and why: its daemon stopped, its last run failed, it never ran on its schedule, or
    it ran under half the runs its interval asks for over the window's record (agentParts.exception)."""
    from ..durations import human
    if _not_run(a, n):
        return None
    x = _agent(a, n)
    d = _collects(a, n)
    if d is not None:
        st = str(d.get("state") or "")
        if not st or st.startswith("running"):
            return None
        return f"daemon {st}", f"its daemon {d['name']} is {st}" + (f": {d['why']}" if d.get("why") else "") \
            + ", so its events stop"
    last = x.get("last") or {}
    if x.get("failing"):
        note = (last.get("data") or {}).get("note")
        return "last run failed", f"its last run, {_ago(a, last.get('time'))}, failed" + (f": {note}" if note else "")
    if not last and (x.get("runs_itself") or x.get("every") or x.get("cron")):
        return "never ran", f"{_sched(x) or 'it runs itself'}, but no run of it is in the record" + (
            "" if x.get("runs_itself") else " (it is not run here: whatever runs it records nothing)")
    span = min(float(a.snap.get("window") or 0), float(a.snap.get("recorded") or 0))
    expected = int(span // x["every"]) if x.get("every") else None
    runs = x.get("runs") or 0
    if expected is not None and expected >= 4 and runs < expected / 2:
        return f"behind: {runs} of ~{expected}", (f"{_sched(x)} over the {human(span)} of record in the window asks "
                                                  f"for about {expected} runs; {runs} are recorded")
    return None


def _last_run(a: Asker, n: Node) -> str | None:
    """When it last ran, or why that is not asked (agentParts.lastText)."""
    from ..durations import human
    x = _agent(a, n)
    d = _collects(a, n)
    if d is not None:
        return f"last event line {_ago(a, d['last_line'])}" if d.get("last_line") else \
            f"daemon {d.get('state') or 'not started'}, no line yet"
    acted = (x.get("acted") or {}).get("says")
    if not x.get("last") and not x.get("running_since") and acted:
        return f"no run here; {acted}"
    if x.get("runs_itself"):
        if x.get("running_stopped"):
            return "was running when ergostat stopped"
        if x.get("running_since"):
            return f"running for {human(max(0.0, a.until - x['running_since']))}"
        return _ago(a, (x.get("last") or {}).get("time")) or "never ran"
    return "a person" if x.get("kind") == "person" else "not run here"


def _history(a: Asker, n: Node) -> str:
    """What a unit of its history is (spec/traces.py): ``runs`` for an episodic block (a program, a rule's run, an
    ad-hoc AI), ``episodes`` for a continuous one (a built-in controller, a daemon or a block only its daemon runs),
    ``turns`` for a resident (an AI session that goes on: its turns are runs)."""
    if n.kind == "daemon":
        return "episodes"
    b = (a.spec.blocks or {}).get(n.name) if a.spec is not None else None
    if b is None:
        return "runs"
    if (b.params or {}).get("resident") or b.type == "resident":
        return "turns"
    if not b.machine or _collects(a, n):
        return "episodes"
    return "runs"


def _newest(a: Asker, k: str, block: str, kinds: tuple[str, ...] | None = None) -> dict | None:
    """The block's newest run or episode in the item index (its id range, one row) with its fields."""
    lo = f"{k}/{block}/"
    got = a.sql("select id, state, first, last from item_list where materialization = :k and id >= :lo and id < :hi "
                + ("and state in (" + ", ".join(f"'{s}'" for s in kinds) + ") " if kinds else "")
                + "order by first desc limit 1", {"k": k, "lo": lo, "hi": lo[:-1] + "0"})
    if not got or not got[1]:
        return None
    i, state, first, last = got[1][0]
    fs = a.sql("select field, value from item_fields where materialization = :k and id = :id", {"k": k, "id": i})
    return {"id": i, "state": state, "first": first, "last": last, "fields": dict(fs[1]) if fs else {}}


def _now(a: Asker, n: Node) -> tuple[str | None, float | None]:
    """What it is doing now, in a sentence, and since when: a run under way (running for N); a continuous block's
    episode it is in (switched on since 14:02: why); a daemon's state, its last line; else idle since its last run."""
    import time as _t

    from ..spec import traces
    hhmm = lambda t: _t.strftime("%H:%M", _t.localtime(t))          # noqa: E731
    kind = _history(a, n)
    name = n.name
    if kind == "episodes":
        from ..spec.episodeitems import EPISODE
        d = _daemon(a, n) if n.kind == "daemon" else (_collects(a, n) or {})
        e = _newest(a, EPISODE, d.get("name") or name) or _newest(a, EPISODE, name)
        if d:
            since = (e or {}).get("first")
            last = d.get("last_line")
            words = (f"{d.get('state') or 'not started'}" + (f" since {hhmm(since)}" if since else "")
                     + (f", last line {_ago(a, last)}" if last else "")
                     + (f"; {d['restarts']} restarts" if d.get("restarts") else "")
                     + (f" ({d['why']})" if d.get("why") else ""))
            return words, since
        if e is None:
            return "no decision yet", None
        f = e["fields"]
        did = traces.did_words(f.get("did"))
        return (f"{f.get('kind') or e['state']} since {hhmm(e['first'])} ({_ago(a, e['first'])})"
                + (f": {f['why']}" if f.get("why") else "") + (f"; {did}" if did and not f.get("why") else "")), e["first"]
    said = _running_said(a, name)
    if said is not None:
        r = _newest(a, RUN, name, ("running",))
        woke = traces.woke_words((r or {}).get("fields", {}).get("woke"))
        return said + (f", woken by {woke}" if woke else ""), _open_since(a, name)
    r = _newest(a, RUN, name)
    if r is None:
        return ("never ran" if kind == "runs" else "no turn yet"), None
    f = r["fields"]
    out = f.get("outcome") or r["state"]
    cost = f.get("cost_usd")
    return (f"idle since its last {'turn' if kind == 'turns' else 'run'} {_ago(a, r['last'])} ({out}"
            + (f", ${float(cost):.3g}" if cost not in (None, "") else "") + ")"), r["last"]


def _runs_when(a: Asker, n: Node) -> str:
    """How it is set going, in words: continuously (its daemon), its schedule, per item by its lease, on demand, by a
    person, or not run here."""
    x = _agent(a, n)
    if _collects(a, n):
        return "continuously (a daemon)"
    return _sched(x) or ("on demand, per item (leased)" if x.get("leased") else "on demand" if x.get("runs_itself")
                         else "by a person" if x.get("kind") == "person" else "not run here")


def _use(a: Asker, n: Node) -> dict:
    """What its runs ended in the window cost (costs.per_block: dollars, tokens, CPU, its largest peak memory), read
    once a query for every block, as the Agents page read it."""
    got = getattr(a, "_per_block", None)
    if got is None:
        from ..costs import record as costs
        a.computed_reading("blocks", "use")
        got = a._per_block = costs.per_block(a.p, a.since, a.until)
    return got.get(n.name) or {}


def _cost(a: Asker, n: Node) -> float | None:
    u, x = _use(a, n), _agent(a, n)
    if u.get("cost_usd"):                            # (what its runs cost, a resident's turns among them: pilot B,
        return u["cost_usd"]                         #  2026-12-06, a resident's $0.27 turn was a blank beside "$0")
    if _collects(a, n):                              # (a collector has no runs: its daemon is what it does)
        return None
    return 0.0 if x.get("runs_itself") or x.get("every") or x.get("cron") else None


def _roles(a: Asker, n: Node) -> list[str]:
    """Its roles, each valve with the goal it serves: ``valve work → goal kept-short`` (agentParts.rolesText)."""
    rs = _agent(a, n).get("roles") or []
    return [f"{r.get('kind')} {r.get('name')}" + (f" → goal {r['goal']}" if r.get("goal") else "") for r in rs]


def _hints(a: Asker, n: Node) -> list[str]:
    """The ladder's hints about it: a cheaper rung could fill it, or its loop's remedy."""
    out = []
    for h in a.snap.get("hints") or ():
        if h.get("agent") != n.name:
            continue
        if h.get("about") == "loop":
            out.append(str(h.get("says") or "").replace("<=", "≤").replace(">=", "≥"))
        else:
            out.append(f"{h.get('controller')}: “{h.get('decision')}” {round((h.get('share') or 0) * 100)}% of "
                       f"{h.get('count')}; a cheaper rung could fill it")
    return out


def _fault(a: Asker, n: Node) -> str | None:
    """The engine's own faults open now on a block's steps (its costs, claims, workspace's release: faults.py), each
    "WHAT failing since HH:MM: WHY"; none open: none."""
    import time as _t
    out = []
    for part, x in sorted((a.snap.get("faults") or {}).items()):
        if part.startswith(f"block/{n.name}/"):
            since = _t.strftime("%H:%M", _t.localtime(float(x.get("since") or a.until)))
            out.append(f"{x.get('what') or part} failing since {since}: {x.get('why')}")
    return "; ".join(out) or None


def _alarm(a: Asker, n: Node) -> str | None:
    """An alarm block raised now: since when, what it watches and its bound (state.alarms); none when it is not."""
    import time as _t
    x = (a.snap.get("alarms") or {}).get(n.name)
    if not x:
        return None
    return f"raised since {_t.strftime('%H:%M', _t.localtime(float(x['since'])))}: {x.get('watches')} {x.get('bound')}"


LOG_LINES = 40            # a block's log: its last lines read (as its agent page reads them), never the file whole


def _prompt(a: Asker, n: Node) -> str | None:
    """A block's prompt or program as written (an agent's page's "what it is"): its prompt file's text, else the prompt
    written in its block, else a person's ask, else its program's first file, else the command it runs. A file is
    read only from inside the project, never under the state directory (its tokens) and under ``GET /api/file``'s size
    limit, as the agent's page reads it (web/agent_spec.files); every text with the absolute paths taken out
    (agent_spec.plain). None: none written, or not read (outside the project, too big); a rule has none (its law is
    its ``definition``)."""
    from ..web import agent_spec
    b = (a.spec.blocks or {}).get(n.name) if a.spec is not None else None
    if b is None:
        return None
    files = (agent_spec.files(a.p, n.name) or {}).get("files") or []
    said = next((f for f in files if f.get("role") == "prompt"), None)
    if said is not None:                              # (its prompt is a file: its text, or none when not read)
        return agent_spec.plain(a.p, said["text"]) if said.get("text") is not None else None
    for k in ("prompt", "ask"):
        v = b.params.get(k)
        if isinstance(v, str) and v.strip():
            return agent_spec.plain(a.p, v)
    prog = next((f for f in files if f.get("role") == "program" and f.get("text") is not None), None)
    if prog is not None:
        return agent_spec.plain(a.p, prog["text"])
    run = b.params.get("run")                         # (a program written in its block: the command it runs)
    return agent_spec.plain(a.p, run) if isinstance(run, str) and run.strip() else None


def _kept(a: Asker, what: str, name: str, how):
    """``how()`` once a query for a part (its block's spec, its place): kept on the asker."""
    got = a.__dict__.setdefault("_kept_parts", {})
    if (what, name) not in got:
        try:
            got[(what, name)] = how()
        except Exception as e:                        # (never the answer's undoing)
            a.note(f"{what}: {name} could not be read ({type(e).__name__}: {e})")
            got[(what, name)] = None
    return got[(what, name)]


def _spec_of(a: Asker, n: Node) -> dict:
    """What a block is as its agent page reads it (web/agent_spec.spec: its block as written, where, its machine, its
    law, its means and its rung's spans over the model's versions), the paths taken out; once a query."""
    from ..web import agent_spec
    return _kept(a, "spec", n.name, lambda: agent_spec.spec(a.p, a.snap, n.name)) or {}


def _place_of(a: Asker, n: Node) -> dict:
    """A block's place (web/server._agent_place: its system and mode, whom it commands and who commands it, the items
    its runs hold a lease on now: the item index's), once a query."""
    b = (a.spec.blocks or {}).get(n.name) if a.spec is not None else None
    if b is None:
        return {}
    from ..web.server import _agent_place
    return _kept(a, "place", n.name, lambda: _agent_place(a.p, a.spec, b, a.until)) or {}


SPEC_REF = re.compile(r"[ \t]*(?:(?:see|ergostat's)[ \t]+)?SPEC §\d+[a-z]*(?:\.\d+[a-z]*)*"
                      r"(?:[ \t]*(?:,|and)[ \t]*§\d+[a-z]*(?:\.\d+[a-z]*)*)*")


def no_spec(t) -> str:
    """A text with its references to ergostat's own SPEC taken out (as an agent's page reads it: AgentSections noSpec)."""
    s = SPEC_REF.sub("\0", str(t or ""))
    s = re.sub(r"[ \t]*\([ \t]*\0[ \t]*\)", "", s)
    s = re.sub(r"\([ \t]*\0[ \t]*[,:;]?[ \t]*", "(", s)
    s = re.sub(r"[ \t]*[,:;]?[ \t]*\0[ \t]*\)", ")", s)
    return s.replace("\0", "")


def _machine(a: Asker, n: Node) -> str | None:
    m = _spec_of(a, n).get("machine") or {}
    return (f"{m['name']}, {m['model']}" if m.get("model") else str(m["name"])) if m.get("name") else None


def _serves(a: Asker, n: Node) -> list[str]:
    """The goals it serves: its block's goal, each role's goal (a controller its own), what it decides for."""
    loops = a.snap.get("loops") or {}
    sp, pl = _spec_of(a, n), _place_of(a, n)
    gs = [pl.get("goal"), *((r.get("goal") or (r.get("name") if r.get("kind") == "controller" else None))
                            for r in _agent(a, n).get("roles") or []),
          *((sp.get("decisions") or {}).get("controllers") or [])]
    out = [g for g in dict.fromkeys(gs) if g and g in loops]
    from ..resident.api import block_of, sessions_of
    rb = block_of(a.spec, n.name)                    # (a resident whose items are goals: it serves the goals it holds,
    if rb is not None and rb.resident.materialization == "ergostat.goal" and a.p is not None:   # working on their loops)
        held = []
        for x in sessions_of(a.p, n.name):
            held += [str(i) for i in [*(x.get("holds") or []), x.get("key")] if i]
        held = [g.split("/", 1)[1] if g.startswith("ergostat.goal/") else g for g in held]
        out += [f"{g} (it holds the goal as its item)" for g in dict.fromkeys(held) if g in loops and g not in out]
    return out


def _engaged(a: Asker, n: Node) -> str:
    """How it is set going, as its page says it (agentParts.engagedText)."""
    x = _agent(a, n)
    d = _collects(a, n)
    if d is not None:
        return f"continuously: its daemon {d['name']} prints its events"
    return x.get("schedule") or ("started per item by its lease, not on a schedule" if x.get("leased")
                                 else "on demand, not on a schedule" if x.get("runs_itself") else "not run by ergostat")


def _defined_at(a: Asker, n: Node) -> str | None:
    """Where its block is written (FILE:LINE, the model folder's relative path), or that ergostat put it in."""
    sp = _spec_of(a, n)
    if sp.get("implied"):
        by = sp.get("implied_by")
        return f"not written: ergostat put it in front of {by}" if by else "not written: ergostat put it in"
    w = sp.get("where") or {}
    return f"{w['file']}:{w['line']}" if w.get("file") else None


def _rung_over_versions(a: Asker, n: Node) -> str | None:
    """Its rung over the model's versions (its means' spans, agent_means: v1 to v3 ai, v4 program), when it changed;
    none while it has had one rung (or the versions are not kept)."""
    s = (_spec_of(a, n).get("means") or {}).get("spans") or []
    if len(s) < 2:
        return None

    def name(x):
        return "the model now" if x.get("first") is None else f"v{x['first']}" if x.get("first") == x.get("last") \
            else f"v{x['first']} to v{x['last']}"
    return ", ".join(f"{x.get('rung') or 'not in the model'}: {name(x)}" for x in s)


def _working(a: Asker, n: Node) -> str | None:
    w = _place_of(a, n).get("working")
    if not w:
        return None
    return "not known" if w.get("n") is None else f"working {w['n']} {w['materialization']}{'' if w['n'] == 1 else 's'}"


def _on_blocks(a: Asker, n: Node) -> str:
    from urllib.parse import urlencode

    from ..spec import routes
    return routes.link(a.spec, "/diagram?" + urlencode({"view": "blocks", "around": f"block/{n.name}"}))


def _took(a: Asker, n: Node) -> list[float]:
    """How long each of its runs begun in the window took (its runs' ``seconds``, as the item index keeps them: each
    block's newest ``KEPT``), once a query."""
    def read():
        got = a.sql("select cast(f.value as real) from item_list l join item_fields f on f.materialization = l.materialization "
                    "and f.id = l.id and f.field = 'seconds' where l.materialization = :materialization and l.id >= :lo and "
                    "l.id < :hi and l.first > :since and l.first <= :until", {"materialization": RUN, **_range(n.name)})
        return sorted(float(r[0]) for r in (got[1] if got else []) if r[0] is not None)
    return _kept(a, "took", n.name, read) or []


def _quantile(xs: list[float], q: float) -> float | None:
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def _durations(a: Asker, n: Node) -> dict | None:
    """Its runs' durations in the window as a spread (S4's buckets: ten from the least to the most, each [lo, hi,
    count]), for a table's histogram cell."""
    xs = _took(a, n)
    if not xs:
        return None
    lo, hi = xs[0], xs[-1]
    w = (hi - lo) / 10 or 1.0
    counts = [0] * 10
    for x in xs:
        counts[min(9, int((x - lo) / w))] += 1
    return {"kind": "buckets", "lo": lo, "hi": lo + 10 * w,
            "rows": [[round(lo + i * w, 3), round(lo + (i + 1) * w, 3), c] for i, c in enumerate(counts)]}


def _value_text(v) -> str:
    return json.dumps(v) if isinstance(v, (dict, list)) else str(v)


def _what(a: Asker, n: Node) -> str | None:
    """What it is, by its rung, as Markdown (an agent's page's "what it is"): a person's ask and whether they are asked
    now; an AI agent's prompt, its keys (model, tools, actions, read, workspace, emits, takes, lease) and its wrapper; a
    narrow AI's prompt and specification; a decision's prompt or program and what it said in the window; a program's
    command, its daemon, ergostat's own module and its files; a rule's law with its rows. Its files read as its page
    reads them (inside the project only), the paths and SPEC's references taken out."""
    from ..web import agent_spec
    sp = _spec_of(a, n)
    if not sp:
        return None
    r = _rung_n(a, n)
    P = {**({"model": (sp.get("machine") or {}).get("model")} if (sp.get("machine") or {}).get("model") else {}),
         **(sp.get("params") or {})}
    files = (agent_spec.files(a.p, n.name) or {}).get("files") or []
    out: list[str] = []
    fence = "```"

    def prompt() -> bool:
        f = next((x for x in files if x.get("role") == "prompt"), None)
        if f is not None:
            out.append(f"*{f['name']}*")
            out.append(no_spec(agent_spec.plain(a.p, f["text"])) if f.get("text") is not None else
                       f"_{f.get('why') or 'not read'}_")
            return True
        t = sp.get("prompt_text") or (P.get("prompt") if isinstance(P.get("prompt"), str) else None)
        if t:
            out.append(no_spec(t))
        return bool(t)

    def program() -> None:
        if P.get("run"):
            out.append(f"Runs `{P['run']}`")
        if P.get("daemon"):
            out.append(f"Handed to the daemon {P['daemon']}.")
        own = sp.get("own")
        if own:
            out.append(f"**ergostat's own: {own.get('module')}**" + (f"\n\n{no_spec(own['doc'])}" if own.get("doc") else ""))
        for f in [x for x in files if x.get("role") == "program"]:
            out.append(f"*{f['name']}*")
            out.append(f"{fence}\n{agent_spec.plain(a.p, f['text'])}\n{fence}" if f.get("text") is not None
                       else f"_{f.get('why') or 'not read'}_")

    if r == 0:
        ask = P.get("ask") or P.get("prompt")
        out.append(no_spec(ask) if ask else "_No ask written._")
        since = _agent(a, n).get("running_since")
        out.append(f"Asked now: since {_ago(a, since)}, not answered yet." if since else "Nothing is asked of them now.")
    elif r == 1:
        if not prompt():
            out.append("_No prompt written._")
        keys = [(k, P.get(k)) for k in ("model", "tools", "actions", "read", "workspace", "emits", "takes", "lease")]
        out.append("\n".join(f"- **{k}**: {_value_text(v)}" for k, v in keys if v not in (None, "", [], {})))
        wrap = [x for x in files if x.get("role") == "wrapper"]
        if wrap or P.get("run"):
            out.append("**Its wrapper**" + (f": runs `{P['run']}`" if P.get("run") else ""))
            for f in wrap:
                out.append(f"*{f['name']}*\n\n{fence}\n{agent_spec.plain(a.p, f['text'])}\n{fence}"
                           if f.get("text") is not None else f"*{f['name']}*: _{f.get('why') or 'not read'}_")
    elif r == 2:
        if not prompt() and not (sp.get("means") or {}).get("spec"):
            out.append("_No prompt written._")
        for shown, kv in (sp.get("means") or {}).get("spec") or []:
            out.append(f"**{shown}**\n\n" + "\n".join(f"- **{k}**: {_value_text(v) if isinstance(v, (dict, list)) else no_spec(v)}"
                                                      for k, v in kv))
    elif r == 3:
        if not prompt():
            program()
        spans = (sp.get("means") or {}).get("spans") or []
        c = (spans[-1] if spans else {}).get("counts") or {}
        said = c.get("said") or []
        out.append("**What it said in the window**\n\n" + ("\n".join(f"1. {w.replace('#', 'N')} ({k})" for w, k in said)
                                                          if said else "_no decisions in the window_"))
    elif r == 4:
        program()
        if not P.get("run") and not P.get("daemon") and sp.get("rung_why"):
            out.append(f"_{sp['rung_why']}_")
    else:
        law = sp.get("law") or {}
        if law.get("error"):
            out.append(f"_Its law could not be worked out: {law['error']}_")
        else:
            if law.get("says"):
                out.append(str(law["says"]).replace("<=", "≤").replace(">=", "≥"))
            rows = [(k, v) for k, v in law.get("rows") or [] if v not in (None, "")]
            if rows:
                out.append("\n".join(f"- **{k}**: {_value_text(v)}" for k, v in rows))
            for k in ("table", "points", "schedule"):
                if isinstance(P.get(k), (dict, list)):
                    out.append(f"**{k}**\n\n{fence}json\n{json.dumps(P[k], indent=2)}\n{fence}")
        if sp.get("implied_by"):
            out.append(f"implied by {sp['implied_by']}'s goal")
    return "\n\n".join(x for x in out if x) or None


def _log(a: Asker, n: Node) -> str | None:
    """The end of a block's log (its last ``LOG_LINES`` lines, read from the file's end as its agent page reads them),
    with the absolute paths taken out (agent_spec.plain); None while it has none."""
    from ..runner import log_path
    from ..web import agent_spec
    from ..web.server import _tail
    if a.spec is not None and n.name not in (a.spec.blocks or {}):
        return None
    lines = _tail(log_path(a.p, n.name), LOG_LINES)
    return "\n".join(agent_spec.plain(a.p, lines)) if lines else None


def _daemon(a: Asker, n: Node) -> dict:
    """A daemon as the engine last saw it (daemons.json): a warm one's processes together (supervise.of_daemon), their
    runs in flight, restarts, CPU and memory summed."""
    from ..daemons.supervise import of_daemon
    d = dict(of_daemon(a.snap.get("daemons") or {}, n.name))
    subs = d.get("processes") or {}
    for k in ("in_flight", "cpu", "memory", "restarts_total"):
        if k not in d and subs:
            vals = [v.get(k) for v in subs.values() if isinstance(v.get(k), int | float)]
            d[k] = sum(vals) if vals else None
    if subs and "users" not in d:
        d["users"] = sorted({u for v in subs.values() for u in v.get("users") or ()})
    return d


def _daemon_alarm(a: Asker, n: Node) -> str | None:
    """Its latest alarm (given up, or restarting too often), within the last hour (as the status says it)."""
    al = _daemon(a, n).get("alarm") or {}
    return al.get("why") if al and a.until - float(al.get("at") or 0) < 3600 else None


def _mb(v):
    return None if not isinstance(v, int | float) else round(v / 1e6, 1)


def _quiet(a: Asker, n: Node) -> str | None:
    """A quiet system's sentence (state.quiet: every goal of it and of the systems within it met, and what its blocks
    work on now); none when one is not, or it holds none."""
    from ..state import quiet
    return quiet(a.p, a.snap, n.name)


def _goals_of(a: Asker, n: Node) -> int:
    """The goals it holds, and those of the systems within it."""
    spec = a.spec
    inside = (lambda s: n.name in spec.chain(s)) if spec is not None else (lambda s: s == n.name)
    return sum(1 for lp in (a.snap.get("loops") or {}).values() if lp.get("system") and inside(lp["system"]))


def _states_inside(a: Asker, name: str) -> dict[str, list[str]]:
    """The goals of a system and of every system within it, by their state (stuck, correcting, unmeasured, met)."""
    spec = a.spec
    out: dict[str, list[str]] = {}
    for g, lp in sorted((a.snap.get("loops") or {}).items()):
        s = lp.get("system") or ((spec.goals[g].system if spec is not None and g in spec.goals else None))
        if s and (name in spec.chain(s) if spec is not None else s == name):
            out.setdefault(lp.get("word") or "unmeasured", []).append(g)
    return out


def system_state(a: Asker, name: str) -> str | None:
    """The worst state of the goals inside it (fold.WORST); none when it holds no goal. The child's own news: what its
    parent depends on is the parent's own goals and those an edge brings in (the owner's decision of 2026-12-01)."""
    from ..fold import WORST
    got = _states_inside(a, name)
    return next((w for w in WORST if got.get(w)), None)


def goals_inside(a: Asker, n: Node) -> str | None:
    """Its goals' state in its own words, quietly ("1 goal stuck inside: x"; "3 goals met"): what its box and row in its
    parent say, never the parent's state (docs/proposals/hierarchical-views.md 3.2)."""
    from ..fold import inside_words
    return inside_words(_states_inside(a, n.name))


def _inside(a: Asker, n: Node) -> str | None:
    """What its box hides, as Sterman's boundary chart says it: the stocks, flows, goals and systems inside it."""
    spec = a.spec
    if spec is None:
        return None
    within = lambda s: bool(s) and n.name in spec.chain(s)                       # noqa: E731
    counts = [("stock", sum(within(x.system) for x in spec.stocks.values())),
              ("flow", sum(within(x.system) for x in spec.flows.values())),
              ("goal", sum(within(x.system) for x in spec.goals.values())),
              ("subsystem", sum(within(s) and s != n.name for s in spec.systems))]
    said = [f"{k} {w}{'s' if k != 1 else ''}" for w, k in counts if k]
    return "inside: " + ", ".join(said) if said else None


def elsewhere(spec, start: str | None, top: bool, system: str | None) -> str | None:
    """The system a part of a system's view is defined in, when that is not the view's own (nor a child it is seen
    through to): a goal the view depends on, by an edge or its ``needs:``, marked with where it is. None from ``all``."""
    if spec is None or (start is None and not top):
        return None
    from ..spec.scope import seen_through, where
    here = start or ""
    if (system or "") in (here, *seen_through(spec, here or None)):
        return None
    return where(system or "")


def _shows(a: Asker, n: Node) -> list[str]:
    """What it says represents it: its ``show:`` parts, else the parts its own goals hold (as its box shows them)."""
    spec = a.spec
    if spec is None:
        return []
    named = [f"{r.kind}.{r.name}" for r in (spec.show.get(n.name) or [])]
    if named:
        return named
    mine = sorted((len(spec.chain(g.system)), k) for k, g in spec.goals.items()
                  if g.system and n.name in spec.chain(g.system))
    return list(dict.fromkeys(str(spec.goals[k].of) for _, k in mine))[:5]


# ---- a goal's behaviour: the loop analysis the background works out (web/control_api.performances, goal_work.py),
#      never in the request; said as the Goals page said it (lib/goals.ts performanceWord), held steady a while
FLAP_AT = 20              # gone off this many times in the window: flapping (lib/format.ts FLAP_AT)
HOLD_SHARE = 0.05         # a new behaviour is said once it has held this share of the window (a minute at least)
URGENCY = {"stuck": 0, "correcting": 1, "unmeasured": 2, "met": 3}   # those that need someone first (lib/goals.ts goalRank)


def _perf(a: Asker, n: Node) -> dict | None:
    """The goal's analysis summary from the background (``{"working": True}`` until worked out), None when not
    asked of a page (no background) or the goal is not the model's."""
    if getattr(a.live, "work", None) is None:
        return None
    from ..web.control_api import performances
    return performances(a.live, a.p, a.snap, [n.name]).get(n.name)


def _secs(x) -> str:
    from ..durations import human
    from ..state import fmt
    return "–" if x is None else f"{fmt(x)} s" if x < 600 else human(x)


def performance_word(d: dict) -> str:
    """One word or two for how the loop is doing (lib/goals.ts performanceWord)."""
    from ..state import fmt
    if d.get("why"):
        return "no one process"
    pf = d.get("performance") or {}
    osc, harris = pf.get("oscillation") or {}, pf.get("harris") or {}
    if osc.get("oscillating"):
        return f"oscillates, {_secs(osc.get('period'))}"
    if pf.get("saturation") is not None and pf["saturation"] > 0.2:
        return "saturated"
    if pf.get("constraint"):
        return "past its bound" if pf["constraint"].get("share") else "within its bound"
    if harris.get("index") is not None:
        return f"Harris {fmt(harris['index'])}"
    if harris.get("short"):
        return "too little record"
    if harris.get("needs_theta"):
        return "needs θ"
    return ""


def _steady(a: Asker, name: str, word: str) -> str:
    """The behaviour held steady (the Goals page's steadyWord, kept on the server now): its class (the words without
    their numbers) changes only once the new class has held for HOLD_SHARE of the window, a minute at least; a past
    moment says its own word and keeps nothing. Kept per goal and window: a few entries, never grown by the record."""
    import time as _t
    if a.past or not word:
        return word
    win = max(0.0, a.until - a.since)
    held = a.live.__dict__.setdefault("behaviour_held", {})
    key, now, hold = (name, round(win)), _t.time(), max(60.0, HOLD_SHARE * win)
    cls = lambda w: re.sub(r"[\d(−-].*$", "", w).rstrip(", ")          # noqa: E731
    k = held.get(key)
    if not k or now - k["seen"] > hold + 600:
        k = {"word": word, "at": now}
    elif cls(k["word"]) != cls(word):
        if k.get("next") != cls(word):
            k.update(next=cls(word), since=now)
        if now - k["since"] >= hold:
            k = {"word": word, "at": now}
    else:
        k.pop("next", None)
        if now - k["at"] >= hold:
            k = {"word": word, "at": now}
    k["seen"] = now
    held[key] = k
    return k["word"]


def _behaviour(a: Asker, n: Node) -> str | None:
    """How the loop is doing: flapping (gone off FLAP_AT times or more in the window), oscillating, saturated, past or
    within its bound, or its Harris index; "being worked out" until the background has it."""
    from ..durations import human
    s = _perf(a, n)
    if s is None or s.get("not_analysed"):
        return None
    lp = _loop(a, n)
    if (lp.get("times_off") or 0) >= FLAP_AT:
        return _steady(a, n.name, f"flapping ({lp['times_off']} crossings in {human(a.until - a.since)})")
    if s.get("working"):
        return "being worked out"
    if s.get("failed"):
        return "could not be worked out"
    return _steady(a, n.name, performance_word(s)) or None


def _law(a: Asker, n: Node) -> str | None:
    """Its controller's law in words, with its tuning (I: its gain a step; PI: K_c and τ_I)."""
    from ..state import fmt
    s = _perf(a, n) or {}
    c = s.get("controller") or {}
    if not c:
        return None
    law = c.get("law") or {}
    tuned = (f", gain {fmt(law.get('g'))} a step" if law.get("form") == "I"
             else f", K_c {fmt(law.get('Kc'))}, τ_I {_secs(law.get('Ti'))}" if law.get("form") == "PI" else "")
    return f"{c.get('says') or 'not known'}{tuned}"


def _performance(a: Asker, n: Node, key: str):
    pf = (_perf(a, n) or {}).get("performance") or {}
    if key == "settling":
        ex = pf.get("excursions") or {}
        return ex.get("settling") if ex.get("count") else None
    return pf.get(key)


def _allowed(a: Asker, n: Node, side: str):
    return (_loop(a, n).get("allowed") or {}).get(side)


def _num(x) -> str:
    from ..state import fmt
    return fmt(float(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else str(x)


TREND = {"closing": "closing", "widening": "widening", "flat": "not moving", "met": "within it"}


def _trend(a: Asker, n: Node) -> str | None:
    """Whether a goal's distance outside its allowed region is closing over the window's last part (correction.trend:
    a least-squares line over its last quarter, at least four readings), in words: ``closing by 3 an hour over its
    last 40m``; none while it has too few readings. Read from its stock's series (the metrics store), never the
    record."""
    lp = _loop(a, n)
    if not lp.get("stock"):
        return None
    from ..correction import trend
    from ..durations import human
    from ..state import history
    t = trend(history(a.p, lp["stock"], a.since, a.until), lp.get("allowed"))
    if t is None:
        return None
    word = t["word"]
    by = f" by {_num(abs(t['per_hour']))} an hour" if word in ("closing", "widening") else ""
    over = f" over its last {human(t['over'])}" if t.get("over") and word != "met" else ""
    return f"{TREND.get(word, word)}{by}{over}"


def _measured(a: Asker, n: Node) -> dict:
    lp = _loop(a, n)
    if a.spec is None or not lp.get("stock"):
        return {}
    from ..sensing import measured_from
    return measured_from(a.spec, lp["stock"]) or {}


HOW = {"promql": "PromQL", "query": "a query", "builtin": "a measure ergostat has", "manual": "a person",
       "journal": "a journal", "daemon": "a daemon", "program": "a program"}


def _measured_words(m: dict) -> str | None:
    """What a goal's stock is measured from, in words (as lib/stocks.ts measuredWords says it)."""
    if not m:
        return None
    if m.get("from") == "materialization":
        st = f" in {', '.join(m['state'])}" if m.get("state") else ""
        where = ", ".join(f"{k} = {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in (m.get("where") or {}).items())
        what = {"oldest": "the hours the oldest has been there, of", "age": "the age of the oldest of"}.get(
            m.get("measure") or "", "counts")
        return f"{what} the {m.get('materialization')} items{st}{', ' + where if where else ''}: materialization-backed, the materialization its unit"
    if m.get("from") == "outside":
        return f"measured from outside the model, by {HOW.get(m.get('how') or '', m.get('how'))}: unmodelled"
    return m.get("says") or "no sensor measures it"


def _measured_by(a: Asker, n: Node) -> str | None:
    """The query or command a goal's stock is measured by: a materialization's SQL count, or the PromQL, program or command
    its sensor reads, the absolute paths taken out (agent_spec.plain, as an agent's page says its command)."""
    m = _measured(a, n)
    got = m.get("sql") if m.get("from") == "materialization" else m.get("text")
    if not got:
        return None
    from ..web.agent_spec import plain
    return plain(a.p, str(got))


def _remedy(a: Asker, n: Node) -> str | None:
    """The remedy the ladder's hints say for a goal's loop (state.ladder_hints, about its loop), its operators as the
    textbooks write them; none when it has none."""
    says = [str(h.get("says") or "") for h in a.snap.get("hints") or ()
            if h.get("about") == "loop" and h.get("controller") == n.name]
    said = "; ".join(s for s in says if s)
    for x, y in (("<=", "≤"), (">=", "≥"), ("!=", "≠"), ("==", "=")):
        said = said.replace(x, y)
    return said or None


def _control_loop(a: Asker, n: Node) -> list[dict] | None:
    """A goal's control loop as a link to it drawn alone on Blocks, on its own system's Diagrams (``view=blocks&around=
    loop/NAME``), said by its controllers; its feedback loops are ``goal G | loops``. From the model alone
    (graph.goal_loops), never the record; none when it has no control loop."""
    from urllib.parse import urlencode

    from ..graph import goal_loops
    from ..spec import routes
    spec = a.spec
    cl = goal_loops(a.model, n.name)["control_loop"] if spec is not None else None
    if cl is None:
        return None
    at = ((routes.kept_table(spec).get("goals") or {}).get(n.name) or {}).get("defined_in") or ""
    to = routes.link(spec, "/diagram?" + urlencode({**({"system": at} if at else {}), "view": "blocks",
                                                     "around": f"loop/{n.name}"}))
    return [{"text": f"{', '.join(cl['controllers']) or n.name} (Blocks)", "to": to}]


READINGS: dict[str, dict[str, tuple]] = {
    "stock": {"level": (COMPUTED, "number", lambda a, n: (a.snap["stocks"].get(n.name) or {}).get("value")),
              "unit": (LITERAL, "text", lambda a, n: n.props.get("unit") or "")},
    "auxiliary": {"value": (COMPUTED, "number", lambda a, n: (a.snap["stocks"].get(n.name) or {}).get("value"))},
    "flow": {"rate": (COMPUTED, "number", lambda a, n: (a.snap["flows"].get(n.name) or {}).get("rate")),
             "how": (COMPUTED, "text", lambda a, n: (a.snap["flows"].get(n.name) or {}).get("how")),
             "disturbance": (LITERAL, "bool", lambda a, n: bool(n.props.get("disturbance")))},
    "parameter": {"value": (LITERAL, "number", lambda a, n: n.props.get("value"))},
    "sensor": {"latest": (COMPILED, "number", lambda a, n: a.now(
        f"last_over_time({selector(a.spec, 'sensor/' + n.name)}[{_window(a)}])")),
               "measures": (LITERAL, "text", lambda a, n: n.props.get("measures")),
               "health": (COMPUTED, "text", lambda a, n: _sensor_health(a, n)["health"]),
               "failing": (COMPUTED, "text", lambda a, n: _sensor_health(a, n)["why"]),
               "failed in a row": (COMPUTED, "number", lambda a, n: _sensor_health(a, n).get("in a row")),
               "last read": (COMPUTED, "time", lambda a, n: _sensor_health(a, n)["last read"])},
    "valve": {"position": (COMPILED, "number", lambda a, n: a.now(
        f"last_over_time(ergostat_valve_position{{valve={label(n.name)}}}[{_window(a)}])")),
              "openings": (COMPILED, "number", lambda a, n: _openings(a, [n.name])),
              "flow": (LITERAL, "text", lambda a, n: n.props.get("flow"))},
    "controller": {"decisions": (COMPILED, "number", lambda a, n: _openings(
        a, (a.model.controllers[n.name].drives if n.name in a.model.controllers else ()))),
                   "holds": (LITERAL, "text", lambda a, n: n.props.get("holds"))},
    "goal": {"state": (COMPUTED, "text", lambda a, n: _loop(a, n).get("word") or "unmeasured"),
             "from": (LITERAL, "text", lambda a, n: elsewhere(a.spec, a.start, getattr(a, "top", False), n.system)),
             "keeps": (LITERAL, "text", lambda a, n: _keeps(a, n)),
             "unit": (LITERAL, "text", _unit),
             "value": (COMPUTED, "number", lambda a, n: _loop(a, n).get("value")),
             "r": (LITERAL, "text", lambda a, n: _setpoint(a, n)),
             "y": (COMPUTED, "number", lambda a, n: _loop(a, n).get("value")),
             "e": (COMPUTED, "number", lambda a, n: _loop(a, n).get("error")),
             "acting": (COMPUTED, "text", _acting),
             "stuck at": (COMPUTED, "text", _stuck),
             "root": (COMPUTED, "text", _root_words),
             "who acts": (COMPUTED, "text", _who_acts),
             "how": (COMPUTED, "text", lambda a, n: (_root(a, n) or {}).get("command")),
             "holds": (COMPUTED, "text", _root_holds),
             "root evidence": (COMPUTED, "list", _root_evidence),
             "why": (COMPUTED, "text", lambda a, n: _goal(a, n, "why")),
             "how far": (COMPUTED, "text", lambda a, n: _goal(a, n, "off_by_words")),
             "time off": (COMPUTED, "share", lambda a, n: _goal(a, n, "off_share")),
             "off since": (COMPUTED, "time", lambda a, n: _goal(a, n, "off_since")),
             "back in": (COMPUTED, "duration", lambda a, n: _goal(a, n, "back_in")),
             "slowest back": (COMPUTED, "duration", lambda a, n: _goal(a, n, "back_in_slowest")),
             "times off": (COMPUTED, "number", lambda a, n: _goal(a, n, "times_off")),
             "answers in": (COMPUTED, "duration", lambda a, n: _goal(a, n, "answers_in")),
             "acted": (COMPUTED, "bool", lambda a, n: bool(_goal(a, n, "observed") or (_loop(a, n).get("stuck") or {}).get("acted"))),
             "open loop": (COMPUTED, "text", lambda a, n: "acts on its schedule, reads nothing"
                           if _goal(a, n, "open_loop") else None),
             "urgency": (COMPUTED, "number", lambda a, n: URGENCY.get(_loop(a, n).get("word") or "unmeasured", 2)),
             "allowed lo": (COMPUTED, "number", lambda a, n: _allowed(a, n, "lo")),
             "allowed hi": (COMPUTED, "number", lambda a, n: _allowed(a, n, "hi")),
             "behaviour": (COMPUTED, "text", _behaviour),
             "law": (COMPUTED, "text", _law),
             "settling": (COMPUTED, "duration", lambda a, n: _performance(a, n, "settling")),
             "saturation": (COMPUTED, "share", lambda a, n: _performance(a, n, "saturation")),
             "trend": (COMPUTED, "text", _trend),
             "stock": (LITERAL, "text", _held),
             "sensors": (LITERAL, "text", lambda a, n: ", ".join(_goal(a, n, "sensors") or []) or None),
             "last read": (COMPUTED, "time", lambda a, n: _goal(a, n, "last_read")),
             "measured from": (LITERAL, "text", lambda a, n: _measured_words(_measured(a, n))),
             "measured by": (LITERAL, "text", _measured_by),
             "remedy": (COMPUTED, "text", _remedy),
             "control loop": (LITERAL, "list", _control_loop),
             "control says": (COMPUTED, "text", lambda a, n: _control_says(a, n)),
             "process": (COMPUTED, "text", lambda a, n: _process_text(a, n)),
             "fit": (COMPUTED, "text", lambda a, n: _fit_text(a, n)),
             "not proposed": (COMPUTED, "text", lambda a, n: _not_proposed(a, n)),
             "description": (LITERAL, "text", lambda a, n: getattr(a.model.controllers.get(n.name), "description", None)
                             or None)},
    "block": {"rung": (LITERAL, "text", lambda a, n: n.props.get("rung")),
              "type": (LITERAL, "text", lambda a, n: n.props.get("type")),
              "model": (LITERAL, "text", lambda a, n: n.props.get("model")),
              "runs today": (COMPILED, "number", _runs_today),
              "spend today": (COMPILED, "number", lambda a, n: a.now(_spend([n.name]))),
              "recorded": (COMPILED, "number", _recorded),
              "a minute": (COMPILED, "number", lambda a, n: _recorded(a, n, 60.0)),
              "failing": (COMPUTED, "text", _failing),
              "fault": (COMPUTED, "text", _fault),
              "alarm": (COMPUTED, "text", _alarm),
              "running since": (COMPILED, "time", _running_since),
              "history": (LITERAL, "text", _history),                   # runs, episodes or turns (spec/traces.py)
              "now": (COMPUTED, "text", lambda a, n: _now(a, n)[0]),
              "now since": (COMPUTED, "time", lambda a, n: _now(a, n)[1]),
              "running for": (COMPUTED, "duration", lambda a, n: (lambda t: None if t is None else max(0.0, a.until - t))(
                  None if _agent(a, n).get("running_stopped") else _running_since(a, n))),   # (none once ergostat stopped)
              "state": (COMPUTED, "text", _agent_state),
              "rung n": (LITERAL, "number", _rung_n),
              "ladder": (COMPUTED, "text", _ladder_said),
              # a move down the ladder (moving:), folded from the role's own ladder.* events (ladder/readings.py)
              "moving to": (LITERAL, "text", lambda a, n: getattr(getattr(a.spec.blocks.get(n.name), "moving", None), "to",
                                                                  None) if a.spec is not None else None),
              "moving to rung": (LITERAL, "text", lambda a, n: _ladder(a, n).get("candidate_rung")),
              "ladder phase": (LITERAL, "text", lambda a, n: _ladder(a, n).get("phase")),
              "agreement share": (COMPUTED, "number", lambda a, n: (_ladder(a, n).get("agreement") or {}).get("share")),
              "agreement said": (COMPUTED, "text", lambda a, n: (_ladder(a, n).get("agreement") or {}).get("said")),
              "sampled": (COMPUTED, "number", lambda a, n: (_ladder(a, n).get("agreement") or {}).get("n")),
              "skipped": (COMPUTED, "number", lambda a, n: sum((_ladder(a, n).get("skipped") or {}).values())
                          if _ladder(a, n) else None),
              "held": (COMPUTED, "number", lambda a, n: len(_ladder(a, n)["held"]) if _ladder(a, n) else None),
              "ladder outcomes": (COMPUTED, "text", lambda a, n: (_ladder(a, n).get("outcomes") or {}).get("said")),
              "decision cost": (COMPUTED, "number", lambda a, n: (_ladder(a, n).get("cost") or {}).get("candidate")),
              "ladder next": (COMPUTED, "text", lambda a, n: _ladder_next(a, n).get("step")),
              "ladder when": (COMPUTED, "text", lambda a, n: _ladder_next(a, n).get("when")),
              "moves": (COMPUTED, "number", lambda a, n: len(_ladder(a, n)["moves"]) if _ladder(a, n) else None),
              "ran": (COMPUTED, "bool", lambda a, n: bool(_agent(a, n).get("runs")) and not _collects(a, n)),
              "failed in window": (COMPUTED, "number", lambda a, n: None if _collects(a, n) else _agent(a, n).get("failed")),
              "durations": (COMPILED, "json", _durations),
              "took p50": (COMPILED, "duration", lambda a, n: _quantile(_took(a, n), 0.5)),
              "took p90": (COMPILED, "duration", lambda a, n: _quantile(_took(a, n), 0.9)),
              "machine": (LITERAL, "text", _machine),
              "serves": (COMPUTED, "list", _serves),
              "engaged": (COMPUTED, "text", _engaged),
              "mode": (LITERAL, "text", lambda a, n: _place_of(a, n).get("mode")),
              "defined at": (LITERAL, "text", _defined_at),
              "definition": (LITERAL, "text", lambda a, n: (lambda s: no_spec(s) if s else None)(
                  _spec_of(a, n).get("source"))),
              "about": (LITERAL, "text", lambda a, n: (lambda d: no_spec(d) if d else None)(
                  getattr(a.model.agents.get(n.name), "description", None))),
              "commanded by": (LITERAL, "list", lambda a, n: list(_place_of(a, n).get("commanded_by") or [])),
              "commands": (LITERAL, "list", lambda a, n: list(_place_of(a, n).get("commands") or [])),
              "working now": (COMPUTED, "text", _working),
              "rung over versions": (COMPUTED, "text", _rung_over_versions),
              "on blocks": (LITERAL, "text", _on_blocks),
              "what": (LITERAL, "text", _what),
              "what heading": (LITERAL, "text", lambda a, n: ("What they are asked", "Its prompt", "Its specification",
                                                              "How it decides", "Its program", "Its law",
                                                              "Its law")[_rung_n(a, n)]),
              "rung hint": (LITERAL, "text", lambda a, n: RUNG_HINTS[_rung_n(a, n)]),
              "roles": (COMPUTED, "list", _roles),
              "hints": (COMPUTED, "list", _hints),
              "exception": (COMPUTED, "text", lambda a, n: (_stands_out(a, n) or (None, None))[0]),
              "exception why": (COMPUTED, "text", lambda a, n: (_stands_out(a, n) or (None, None))[1]),
              "not run": (COMPUTED, "text", lambda a, n: (_not_run(a, n) or (None, None))[0]),
              "not run why": (COMPUTED, "text", lambda a, n: (_not_run(a, n) or (None, None))[1]),
              "last run": (COMPUTED, "text", _last_run),
              "runs when": (COMPUTED, "text", _runs_when),
              "runs in window": (COMPUTED, "number", lambda a, n: None if _collects(a, n) else _agent(a, n).get("runs")),
              "cost in window": (COMPUTED, "number", _cost),
              "cost known": (COMPUTED, "text", lambda a, n: "est." if _use(a, n).get("cost") not in (None, "", "reported")
                             else None),
              "tokens in window": (COMPUTED, "number", lambda a, n: _use(a, n).get("tokens") if _use(a, n).get("ai_runs")
                                   else None),
              "cpu in window": (COMPUTED, "duration", lambda a, n: _use(a, n).get("cpu")),
              "peak memory": (COMPUTED, "number", lambda a, n: _mb(_use(a, n).get("memory_peak"))),
              "prompt": (LITERAL, "text", _prompt),
              "log": (COMPUTED, "text", _log),
              # where it is placed (load.py, docs/MODELLING-WELL.md Placing agents): its agent, the blocks that agent
              # fills, its load over the window, and whether it is the bottleneck
              **{w: (COMPUTED, t, (lambda w: lambda a, n: _load.reading(a, n, w))(w)) for w, t in _load.TYPES.items()},
              # a resident agent's (resident/api.py): one session filling the block, busy or ready, what waits
              **{w: (LITERAL if w in ("resident", "state item") else COMPUTED, t,
                     (lambda w: lambda a, n: _resident(a, n, w))(w)) for w, t in _RESIDENT.items()}},
    "budget": {"cap": (LITERAL, "number", lambda a, n: n.props.get("cap")),
               "spent": (COMPILED, "number", lambda a, n: a.now(_spend(n.props.get("covers") or ["-"]))),
               "covers": (LITERAL, "list", lambda a, n: list(n.props.get("covers") or []))},
    "daemon": {"state": (COMPUTED, "text", lambda a, n: _daemon(a, n).get("state") or "not started"),
               "why": (COMPUTED, "text", lambda a, n: _daemon(a, n).get("why") or None),
               "serves": (COMPUTED, "list", lambda a, n: list(_daemon(a, n).get("users") or n.props.get("blocks") or [])),
               "restarts": (COMPUTED, "number", lambda a, n: _daemon(a, n).get("restarts")),
               "restarts in all": (COMPUTED, "number", lambda a, n: _daemon(a, n).get("restarts_total")),
               "last line": (COMPUTED, "time", lambda a, n: _daemon(a, n).get("last_line")),
               "in flight": (COMPUTED, "number", lambda a, n: _daemon(a, n).get("in_flight")),
               "concurrency": (COMPUTED, "number", lambda a, n: _daemon(a, n).get("concurrency") or n.props.get("concurrency")),
               "cpu": (COMPUTED, "duration", lambda a, n: _daemon(a, n).get("cpu")),
               "memory": (COMPUTED, "number", lambda a, n: _mb(_daemon(a, n).get("memory"))),
               "alarm": (COMPUTED, "text", _daemon_alarm),
               "object": (LITERAL, "text", lambda a, n: f"ergostat.daemon/{n.name}"),
               "history": (LITERAL, "text", _history),
               "now": (COMPUTED, "text", lambda a, n: _now(a, n)[0]),
               "now since": (COMPUTED, "time", lambda a, n: _now(a, n)[1]),
               "run": (LITERAL, "text", lambda a, n: n.props.get("run"))},
    "system": {"quiet": (COMPUTED, "text", _quiet),
               "goals": (COMPUTED, "number", _goals_of),
               "state": (COMPUTED, "text", lambda a, n: system_state(a, n.name)),
               "stuck": (COMPUTED, "list", lambda a, n: _states_inside(a, n.name).get("stuck") or []),
               "goals inside": (COMPUTED, "text", goals_inside),
               "inside": (LITERAL, "text", _inside),
               "shows": (LITERAL, "list", _shows),
               "needs": (LITERAL, "list", lambda a, n: [f"goal.{x}" for x in
                                                        (getattr(a.spec, "needs", None) or {}).get(n.name, [])]),
               "description": (LITERAL, "text", lambda a, n: n.props.get("description") or "")},
    "materialization": {"items now": (COMPILED, "number", _counted),
                   # (what it holds, approved 2026-11-29: its objects, those not finished, the events it took in the
                   #  window, its kinds of event and fields as the model defines them, and its arrivals an hour)
                   "objects": (COMPILED, "number", lambda a, n: _one_number(
                       a, "select count(*) from item_list where materialization = :materialization", {"materialization": n.name})),
                   "open": (COMPILED, "number", _counted),
                   # (those not finished, said only of a materialization with finished states: one that lives on, none)
                   "not finished": (COMPILED, "number", lambda a, n: _counted(a, n) if finished_of(a, n.name) else None),
                   # (a built-in's plain title, Goals for ergostat.goal; and the description its definition gives)
                   "title": (LITERAL, "text", lambda a, n: _title(n.name)),
                   "description": (LITERAL, "text", lambda a, n: getattr(_kind(a, n), "description", None) or None),
                   "by state": (COMPILED, "json", _by_state),
                   "arrived": (COMPILED, "number", lambda a, n: _one_number(a, ARRIVALS_SQL, {"materialization": n.name})),
                   "events taken": (COMPILED, "number", lambda a, n: _one_number(
                       a, "select coalesce(sum(n), 0) from materialization_events where materialization = :materialization "
                          "and kind is not null and at > :since - 60 and at <= :until", {"materialization": n.name})),
                   "kinds of event": (LITERAL, "number", _kinds_of_event),
                   "fields": (LITERAL, "number", _fields_of),
                   "arrivals": (COMPILED, "number", _arrivals),
                   # (round 6: its items finished an hour over the window, as the Overview's card said "out"; and
                   #  whether it took no event in the window: a quiet one, named in a line, not drawn)
                   "finished an hour": (COMPILED, "number", lambda a, n: (lambda f: None if f is None else
                                        HOUR * float(f[0] or 0) / max(1.0, a.until - a.since))(_finished(a, n))),
                   "quiet": (COMPILED, "bool", lambda a, n: (lambda t: None if t is None else not t)(_one_number(
                       a, "select coalesce(sum(n), 0) from materialization_events where materialization = :materialization "
                          "and kind is not null and at > :since - 60 and at <= :until", {"materialization": n.name}))),
                   # (its items finished in the window and the median time they took: the old Now chart's line)
                   "finished": (COMPILED, "number", lambda a, n: (lambda f: None if f is None else f[0])(_finished(a, n))),
                   # (its finished states, in its states' order, as words: none when it has none, declared or
                   #  inferred, so a line says "none reached terminated", never "none finished" of one that cannot finish)
                   "finished states": (COMPILED, "text", lambda a, n: (lambda f: ", ".join(
                       s for s in (getattr(_kind(a, n), "states", None) or sorted(f)) if s in f) or None)(
                       finished_of(a, n.name))),
                   "median took": (COMPILED, "duration", lambda a, n: (lambda f: None if f is None else f[1])(
                       _finished(a, n))),
                   # (the address of its process map: the Diagrams page narrowed to it, a link a panel's says writes)
                   "process map": (LITERAL, "text", lambda a, n: f"/diagrams?view=process&materializations={quote(n.name)}"),
                   # (round 6: what the process map of the system the query starts from makes of it, as the Diagrams
                   #  page's Process view draws it: how it is drawn, by states, events or runs, none when the map does
                   #  not draw it; the time the map reads the record from; and what the map left out past the most it
                   #  reads, in words, none when nothing: a.process_map, the diagram's own answer, never a second read)
                   "drawn": (COMPUTED, "text", lambda a, n: (_on_map(a, n) or {}).get("by")),
                   "read since": (COMPUTED, "time", lambda a, n: a.process_map().get("since") if _on_map(a, n) else None),
                   "capped": (COMPUTED, "text", lambda a, n: ", ".join(sorted(a.process_map().get("capped") or {})) or None
                              if _on_map(a, n) else None),
                   "query": (LITERAL, "text", lambda a, n: _defined(a, n, "query")),
                   "key": (LITERAL, "text", lambda a, n: _defined(a, n, "key")),
                   # (its key's fields as a list, none when each event's own item is its key: a caption's key, 21.8)
                   "key fields": (LITERAL, "list", lambda a, n: list(getattr(_kind(a, n), "key", None) or ()) or None),
                   "id pattern": (LITERAL, "text", lambda a, n: _defined(a, n, "id pattern")),
                   "states": (LITERAL, "number", lambda a, n: len(getattr((a.spec.items or {}).get(n.name), "states", ()) or ()))},
}
SERIES_OF = {"stock": "level", "flow": "rate", "auxiliary": "value", "sensor": "latest", "valve": "position",
             "block": "spend today", "budget": "spent", "materialization": "arrivals"}
ALIASES = {"items": "items now", "spend": "spend today", "setpoint": "r", "error": "e"}
READING_UNITS = {"arrivals": "per hour"}         # (a reading's unit, said beside its value: a materialization's arrivals)


def part_rows(a: Asker, g: ModelGraph, ids: list[str], shown: list[str] | None, at: dict) -> Rows:
    """The parts as rows: ``id``, ``kind``, ``name`` and ``system`` and, given ``shown``, those readings (a column a
    part's kind does not hold is null for it; one no kind holds is an error at ``at[column]``; with no parts selected,
    none is: no rows, each column as named, so a panel says its empty words, never an error for a part not there yet)."""
    kinds = {g.nodes[i].kind for i in ids}
    if shown is None:
        shown = []
    names = []
    for c in shown:
        c2 = ALIASES.get(c, c)
        if ids and c2 not in ("id", "kind", "name", "system") and not any(c2 in READINGS.get(k, {}) for k in kinds) \
                and not any(c2 in g.nodes[i].props for i in ids):
            held = sorted({x for k in kinds for x in READINGS.get(k, {})})
            raise QueryError(f"{c} is not a reading of these parts ({', '.join(held) or 'none'})", at.get(c))
        names.append(c2)
    cols = [col("id", cls=LITERAL, role="link")]
    if not shown:                                   # (shown: its id and those; else what each part is)
        cols += [col("kind", cls=LITERAL, role="dim"), col("name", cls=LITERAL), col("system", cls=LITERAL)]
    for c in names:
        if c == "id":
            continue
        if c in ("kind", "name", "system"):
            cols.append(col(c, cls=LITERAL))
            continue
        cls, ty = next(((r[0], r[1]) for k in kinds if (r := READINGS.get(k, {}).get(c))), (LITERAL, "text"))
        cols.append(col(c, ty, "measure" if ty == "number" else None, cls, unit=READING_UNITS.get(c, "")))
    rows = []
    for i in ids:
        n = g.nodes[i]
        r = {"id": n.id, "kind": n.kind, "name": n.name, "system": n.system or ""}
        for c in names:
            if c in r:
                continue
            how = READINGS.get(n.kind, {}).get(c)
            if how and how[0] == COMPUTED:
                a.computed_reading(n.id, c)
            r[c] = a.reading(n.id, c, how[2], a, n) if how else n.props.get(c)
        rows.append(r)
    # a goal's value, y, e and allowed ends are in its part's unit: said in it (a time kept in hours as a duration,
    # 38m beside ≤ 45m) when every row is in the same one, as a single goal's page is
    if kinds == {"goal"} and rows:
        us = {_unit(a, g.nodes[i]) or "" for i in ids}
        if len(us) == 1 and (u := us.pop()):
            for c in cols:
                if c["name"] in GOAL_VALUED:
                    c["unit"] = u
    return Rows("parts", cols, rows, of=list(ids))


GOAL_VALUED = ("value", "y", "e", "allowed lo", "allowed hi")     # a goal's readings in its part's unit


# ---- the expand steps (section 12): each follows a link the model holds, and writes its own query
def _materializations(g: ModelGraph, rows: Rows | None, parts: set[str], step: str, at) -> list[str]:
    """The materializations selected; none selected, those counting a selected stock (else a selected flow): a goal's loop,
    the materialization its stock counts."""
    ks = sorted(g.nodes[i].name for i in parts if g.nodes[i].kind == "materialization")
    for kind in ("stock", "flow"):
        if not ks:
            ks = sorted({g.nodes[x].name for i in parts if g.nodes[i].kind == kind
                         for x, _e in g.neighbours(i, ("counts",), "in")})
    if not ks and at is not None:                    # (at None: a goal's loop, which may hold none: no rows)
        raise QueryError(f"{step} follows a materialization: select one first (materialization NAME)", at)
    return ks


SPANS = ("state", "start", "end", "by", "source", "why", "moved", "event", "item", "via", "bad")
ALARMS_COLUMNS = ("time", "alarm", "by", "cleared", "link", "bad")


RELATIONS = ("relation", "rule", "way", "other", "name", "title", "materialization", "state", "done", "waiting",
             "waiting on", "waits on")


NO_ROWS = {"states": ("state", "step", "stage", "items now", "median stay", "p90 stay", "arrivals", "wip", "stay", "finished"),
           "steps": ("step", "says", "stuck", "first", "stops", "link", "word"), "funnel": ("step", "says", "changes", "stopped by", "link"),
           "parts": ("n", "kind", "name", "mode", "agent", "rung", "filled", "last", "reading"),
           "decisions": ("decision", "count", "link"), "spans": SPANS, "relations": RELATIONS, "crossings": ("time", "crossing", "value", "how far", "link"), "alarms": ALARMS_COLUMNS,
           "proposals": ("id", "kind", "title", "reason", "diff", "actions"),
           "counted": ("id", "kind", "name", "why", "system", "state", "link", "stuck at"),
           "costs": ("name", "kind", "line", "spend", "cpu", "memory", "link"),
           "fields": ("field", "type", "key", "distinct", "empty"), "items": ("id", "state", "first", "last"),
           "moves": ("from", "to", "count", "median time"),
           "kinds": ("kind", "when", "moves to", "writes", "events"),
           "moved": ("time", "item", "from", "to", "event", "materialization", "arrived", "finished", "title")}
LOOPS = ("loop", "name", "polarity", "closes", "drawn", "parts", "goals", "systems")


def no_rows(step: str, after) -> Rows:
    """A materialization's expand step when no part is selected: no rows, its columns (and those its ``show`` names) as
    they would be, so a ``show`` and an ``as`` read them as they would any rows."""
    names = list(NO_ROWS.get(step, ()))
    for x in after:
        if x.name in ("show", "sort"):
            names += [c[0] for c in x.args["columns"] if c[0] not in names]
        elif x.name not in ("where", "first"):
            break
    return Rows(step, [col(n, cls=COMPILED) for n in names], [])


def _goals(g: ModelGraph, parts: set[str], step: str, at) -> list[str]:
    gs = sorted(g.nodes[i].name for i in parts if g.nodes[i].kind == "goal")
    if not gs:
        raise QueryError(f"{step} follows a goal: select one first (goal NAME)", at)
    return gs


MISSING = ("stuck", "correcting")


def steps(a: Asker, goals: list[str]) -> Rows:
    """Each goal's loop step by step while it misses its setpoint (stuck or correcting): its blocks' runs, the changes
    they made by what became of them, the stock (stuck.py, kept in the snapshot with its loop), each with ``stuck`` (it
    stops there), ``first`` (the step its loop stops at, or is at: what the goal says) and ``link`` (the page of what
    it is about); a goal met or unmeasured has none. Computed by ergostat: no query text."""
    rows = []
    for name in goals:
        lp = (a.snap.get("loops") or {}).get(name) or {}
        word = lp.get("word")
        if word not in MISSING:
            continue
        a.computed_reading(f"goal.{name}", "steps")
        st = lp.get("stuck") or {}
        got = list(st.get("steps") or [])
        if not got:                                  # (nothing acts for it, or its loop cannot be followed: said)
            got = [{"step": "loop", "says": st.get("says") or lp.get("why") or "nothing acts for it", "stuck": True,
                    "link": st.get("link")}]
        stop = st.get("says")
        for x in got:
            rows.append({"goal": name, "word": word, "step": x.get("step"), "says": x.get("says"),
                         "stuck": bool(x.get("stuck")), "first": bool(stop) and x.get("says") == stop,
                         "stops": ("it stops here" if word == "stuck" else "it is here") if bool(stop) and x.get("says") == stop
                         else "stuck" if x.get("stuck") else None, "link": x.get("link")})
    cols = [col("step", role="dim", cls=COMPUTED), col("says", cls=COMPUTED), col("stuck", "bool", cls=COMPUTED),
            col("first", "bool", cls=COMPUTED), col("stops", cls=COMPUTED), col("link", cls=COMPUTED),
            col("word", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("steps", cols, rows)


ITEM_STEPS = ("n", "step", "status", "first", "last", "by", "state")


def item_steps(a: Asker, k: str, ids: list[str]) -> Rows:
    """Each chosen item's steps, as the model declares its materialization's (spec/steps.py: ``steps:``, or a ``processes:``
    entry), in order, a checklist of where it is: ``status`` done (it has been through the step's states and is not
    there now), now (in one of them), waiting (in its queue), not yet (no step after it reached either), or not taken
    (a later step was reached without it); ``first`` when it first entered the step (its queue or its states), ``last``
    when it last left it (null while there); ``by`` who fills it (a block, or owner); ``state`` the state it is in there
    now. Read from its stays (item_spans); a materialization that declares no steps has none."""
    kind = (getattr(a.spec, "items", None) or {}).get(k) if a.spec is not None else None
    declared = list(getattr(kind, "steps", None) or ())
    ids = ids[:MOST_IDS]
    cols = [col("n", "number", "dim", cls=LITERAL), col("step", role="dim", cls=LITERAL), col("status"),
            col("first", "time"), col("last", "time"), col("by", cls=LITERAL), col("state")]
    if len(ids) > 1:
        cols.insert(0, col("id", role="link"))
    if not declared or not ids:
        return Rows("steps", cols, [], materialization=k)
    got = stays(a, k, ids).rows
    rows: list[dict] = []
    for i in ids:
        mine = [s for s in got if s.get("id") == i]
        now = next((s["lane"] for s in reversed(mine) if s.get("end") is None), None)
        ended = now in finished_of(a, k)          # (in a finished state: that step is done)
        out = []
        for n, st in enumerate(declared, 1):
            inside = [s for s in mine if s["lane"] in st.states]
            waited = [s for s in mine if s["lane"] in st.queue]
            both = inside + waited
            # (left its queue for a later step: worked while it waited, as drafting is while unexplained)
            status = ("done" if now in st.states and ended else "now" if now in st.states
                      else "waiting" if now in st.queue else "done" if both else None)
            first = min((s["start"] for s in both if s.get("start") is not None), default=None)
            ends = [s.get("end") for s in both]
            last = None if (not both or None in ends) else max(e for e in ends if e is not None)
            out.append({"id": i, "n": n, "step": st.name, "status": status, "first": first, "last": last,
                        "by": st.by, "state": now if now in st.states or now in st.queue else None})
        reached = max((j for j, r in enumerate(out) if r["status"]), default=-1)
        for j, r in enumerate(out):
            if r["status"] is None:
                r["status"] = "not taken" if j < reached else "not yet"
        rows += out
    return Rows("steps", cols, rows, materialization=k)


REFUSED = ("time", "type", "form", "why", "event", "link")


def refused(a: Asker, ids: list[str], at) -> Rows:
    """One item's refused changes, newest first: each event recorded about it whose changeset its materialization could not
    apply, so none of it did (``time``, its ``type``, the ``form`` of its change: patch, set, read, lease, from,
    final, sealed, operating; ``why``; the ``event``'s id, and ``link`` the Events page at that event). Read from the
    item's fold as its history keeps it (spec/items.refused): one item's events, never the record's."""
    cols = [col("time", "time"), col("type", role="dim"), col("form", role="dim"), col("why"), col("event"),
            col("link", cls=COMPUTED)]
    if len(ids) > 1:
        raise QueryError(f"refused follows one item (its fold): item I | items | refused; these are {len(ids)}", at)
    if not ids:
        return Rows("refused", cols, [])
    a.computed_reading(f"item.{ids[0]}", "refused")
    got = a.refused(ids[0]) or []
    rows = [{"time": r.get("time"), "type": r.get("type"), "form": r.get("form"), "why": r.get("why"),
             "event": r.get("event"),
             "link": (f"/query?source=events&match={quote(str(r.get('type') or ''), safe='')}&from={r['time']}&to={r['time']}"
                      if r.get("time") is not None else None)} for r in got[:MOST_ROWS]]
    return Rows("refused", cols, rows)


SPAN_LANES = 24        # the items ``spans`` reads at most, a lane each (as many as a repeat draws)


def item_spans(a: Asker, ids: list[str], at, via: dict[str, str] | None = None) -> Rows:
    """Items' states over time, oldest first, an item at a time: each ``state`` it entered, from ``start`` to ``end``
    (the next one's start; the last open, drawn to now, unless it is a finished state: then its latest event's time),
    what moved it there (``by`` its materialization's kind of event, else the event's type; its ``source``; ``why`` its data
    says; ``moved`` those in words: by approve (from alice): looks good) and the ``event``. From its moves, else its
    ``state`` field's changes (a materialization that declares no states). ``item`` the item each is of (a Spans lane each:
    ``item I | items | with relations | spans``, the item and its related items), ``via`` how it was reached (``with``'s:
    itself, or the relation), and ``bad`` (docs/stories/05, G3) true while it is in one of its materialization's ``lost:``
    states (declared: a loss, unrecoverable), an alarm raised (``ergostat.alarm``), or a goal missed past its on-delay
    (``ergostat.goal``: its span split at its ``goal.delayed``). Read from each item's fold (spec/items.spans): its own
    events, never the record's; at most ``SPAN_LANES`` items, the rest said in notes."""
    cols = [col("state", role="lane" if len(ids) <= 1 else "dim"), col("start", "time", "start"),
            col("end", "time", "end"), col("by", role="dim"), col("source", role="dim"), col("why"),
            col("moved", cls=COMPUTED), col("event"), col("item", role="lane" if len(ids) > 1 else "dim"),
            col("via", role="dim", cls=COMPUTED), col("bad", "bool", cls=COMPUTED)]
    if not ids:
        return Rows("spans", cols, [])
    if len(ids) > SPAN_LANES:
        a.note(f"spans: the first {SPAN_LANES} of {len(ids)} items, a lane each")
    rows, ks = [], set()
    for item in ids[:SPAN_LANES]:
        a.computed_reading(f"item.{item}", "spans")
        got = a.item_part("spans", item) or {}
        steps = got.get("steps") or []
        k = got.get("materialization")
        ks.add(k)
        done = finished_of(a, k) if k and steps else set()
        lost = _lost_of(a, k)
        own = []
        for i, x in enumerate(steps):
            end = steps[i + 1]["time"] if i + 1 < len(steps) else (max(x["time"], got.get("last") or x["time"])
                                                                     if x["to"] in done else None)
            t = str(x.get("type") or "")
            by = x.get("kind") or (t[len(k) + 1:] if k and t.startswith(k + ".") else t) or None
            words = " ".join(w for w in (f"by {by}" if by else "", f"(from {x['source']})" if x.get("source") else "")
                             if w)
            own.append({"state": x["to"], "start": x["time"], "end": end, "by": by, "source": x.get("source"),
                        "why": x.get("why"), "moved": ": ".join(w for w in (words, x.get("why") or "") if w) or None,
                        "event": x.get("event"), "item": item, "via": (via or {}).get(item) or "itself",
                        "bad": x["to"] in lost})
        rows += _delayed_split(a, item, own) if k == "ergostat.goal" else own
    return Rows("spans", cols, rows, materialization=next(iter(ks)) if len(ks) == 1 else None)


def _lost_of(a: Asker, k: str | None) -> set[str]:
    """The states a span in is bad: a materialization's ``lost:`` (its finished states that are a loss), and an alarm's
    ``raised`` (an alarm block's raising, open until cleared)."""
    if not k:
        return set()
    if k == "ergostat.alarm":
        return {"raised"}
    return set(getattr((getattr(a.spec, "items", None) or {}).get(k), "lost", None) or ())


def _delayed_split(a: Asker, item: str, spans: list[dict]) -> list[dict]:
    """A goal's object's spans (``ergostat.goal/NAME``), each missed one (correcting or stuck) split where the goal
    went past its on-delay (``goal.delayed``, state.record_delays) and bad from there until it is met again: read by
    the goal and the type (the record's index), never the record through."""
    if a.p is None or not spans:
        return spans
    from ..state import DELAYED
    name = item.split("/", 1)[1]
    late = sorted(float(e["time"]) for e in a.p.events.query(n=200, item=name, type=DELAYED,
                                                             since=float(spans[0]["start"]) - 1e-6))
    if not late:
        return spans
    out, on, spell = [], False, None                 # (on: past its on-delay in this spell, which began at spell)
    for s in spans:
        if s["state"] not in ("correcting", "stuck"):
            on, spell = False, None
            out.append(s)
            continue
        spell = s["start"] if spell is None else spell
        on = on or any(spell <= t <= s["start"] + 1.0 for t in late)    # (within a second of its start: all of it)
        end = s["end"] if s["end"] is not None else float("inf")   # (open: to now)
        cut = None if on else next((t for t in late if s["start"] < t < end), None)
        if cut is not None:
            out += [{**s, "end": cut}, {**s, "start": cut, "by": "on-delay", "source": "ergostat", "event": None,
                                        "moved": "missed past its on-delay (goal.delayed)", "bad": True}]
            on = True
        else:
            out.append({**s, "bad": s["bad"] or on})
    return out


def relations(a: Asker, ids: list[str], at) -> Rows:
    """One item's relations both ways, a row a related item: its ``relation`` (named as its materialization names it, or
    the inverse's name for one that names it), the relation's ``rule`` (precedence: it waits on it; parent: it is
    its group's; derived: the other names it), ``way`` (it names, names it), the ``other`` item's id, ``name``,
    ``title``, ``materialization`` and ``state``, whether it is ``done``, and whether this one is ``waiting`` on it (it
    waits on it by precedence and it is not done). Every row also says ``waiting on`` (the names of those it waits on
    that are not done; none when none) and ``waits on`` (those it waits on by precedence at all), a panel's words
    ("Waiting on X: not finished yet"). Read as its page reads them (spec/items.relations: its fold, and the item
    index's links for what names it), never the record."""
    cols = [col("relation", role="dim"), col("rule", role="dim", cls=COMPUTED), col("way", role="dim", cls=COMPUTED),
            col("other", role="link"), col("name", cls=COMPUTED), col("title"), col("materialization", role="dim"),
            col("state", role="dim"), col("done", "bool", cls=COMPUTED), col("waiting", "bool", cls=COMPUTED),
            col("waiting on", cls=COMPUTED), col("waits on", cls=COMPUTED)]
    if len(ids) > 1:
        raise QueryError(f"relations follows one item: item I | items | relations; these are {len(ids)}", at)
    if not ids:
        return Rows("relations", cols, [])
    a.computed_reading(f"item.{ids[0]}", "relations")
    r = a.item_part("relations", ids[0]) or {}
    items, rels, waiting = r.get("items") or {}, r.get("relations") or {}, r.get("waiting") or []
    said = lambda i: (items.get(i) or {}).get("name") or i                       # noqa: E731
    prec = [i for n, x in rels.items() if x.get("precedence") for i in (r.get("out") or {}).get(n, [])]
    rows = []
    for way, part in (("it names", r.get("out") or {}), ("names it", r.get("in") or {})):
        for n, others in part.items():
            rel = rels.get(n) if way == "it names" else None
            rule = ("precedence" if rel.get("precedence") else "parent" if rel.get("group") else None) if rel else "derived"
            for i in others:
                x = items.get(i) or {}
                rows.append({"relation": n.replace("_", " "), "rule": rule, "way": way, "other": i, "name": x.get("name"),
                             "title": x.get("title") or None, "materialization": x.get("materialization"),
                             "state": x.get("state") if x else "not recorded", "done": bool(x.get("done")),
                             "waiting": way == "it names" and i in waiting})
    on = ", ".join(said(i) for i in dict.fromkeys(waiting)) or None
    every = ", ".join(said(i) for i in dict.fromkeys(prec)) or None
    for x in rows:
        x["waiting on"], x["waits on"] = on, every
    return Rows("relations", cols, rows[:MOST_ROWS])


COMPARE = ("state", "took", "now", "visits", "p50", "p90", "stays", "past")
PLACED = ("field", "value", "as", "placed")


def _compared(a: Asker, k: str | None, ids: list[str], step: str, at) -> dict | None:
    """One item against its materialization's other items (spec/itemstats.compare, as its page read it: the index's folded
    objects, the newest 2,000, and its stays, kept until the index folds something new; never the record whole)."""
    if len(ids) > 1:
        raise QueryError(f"{step} follows one item: item I | items | {step}; these are {len(ids)}", at)
    if not ids or a.p is None or a.spec is None:
        return None
    from ..spec import itemstats
    a.computed_reading(f"item.{ids[0]}", step)
    got = itemstats.compare(a.p, a.spec, ids[0], k, now=a.until)
    if got and got.get("objects"):
        a.note(f"with the {got['materialization']} items: the newest {min(got['sampled'], got['objects']):,} of "
               f"{got['objects']:,}")
    return got


def compare(a: Asker, k: str | None, ids: list[str], at) -> Rows:
    """One item's time in each state it has been in that is not finished (the one it is in so far, ``now``), beside
    its materialization's median (``p50``) and 90th percentile (``p90``) there over ``stays`` stays; ``past`` when it took
    longer than 9 in 10 of them. Computed (``_compared``)."""
    cols = [col("state", role="dim", cls=COMPUTED), col("took", "duration", "measure", COMPUTED),
            col("now", cls=COMPUTED), col("visits", "number", "measure", COMPUTED),
            col("p50", "duration", "measure", COMPUTED), col("p90", "duration", "measure", COMPUTED),
            col("stays", "number", "measure", COMPUTED), col("past", "bool", cls=COMPUTED)]
    got = _compared(a, k, ids, "compare", at) or {}
    rows = [{"state": r["state"], "took": r["took"], "now": "now" if r.get("now") else None, "visits": r.get("visits"),
             "p50": r.get("p50"), "p90": r.get("p90"), "stays": r.get("count"),
             "past": r.get("p90") is not None and r["took"] > r["p90"]} for r in got.get("states") or ()]
    return Rows("compare", cols, rows, materialization=got.get("materialization") or k)


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _ord(k: int) -> str:
    return "" if k == 1 else f"{k}{'nd' if k % 10 == 2 and k % 100 != 12 else 'rd' if k % 10 == 3 and k % 100 != 13 else 'th'} "


def placed_words(x: dict) -> str:
    """Where a value stands among its peers', in words: ``4.2: above 92% of them (the median 3.1, from 1 to 9)``, or
    a text's ``web: as 33% of them, the 2nd commonest of 3 values``."""
    def n(v):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if x["as"] == "number":
        above = x["above_share"]
        where = (f"above {_pct(above)} of them" if above >= 0.5
                 else f"below {_pct((x['peers'] - x['below'] - x['same']) / x['peers'])} of them")
        return f"{n(x['value'])}: {where} (the median {n(x['median'])}, from {n(x['min'])} to {n(x['max'])})"
    v = str(x["value"]).lower() if x["as"] == "boolean" else str(x["value"])
    v = v if len(v) <= 40 else v[:39] + "…"
    return f"{v}: as {_pct(x['share'])} of them, the {_ord(x['rank'])}commonest of {x['distinct']:,} values"


def placed(a: Asker, k: str | None, ids: list[str], at) -> Rows:
    """One item's fields whose place among its peers' says something (never a key, a map or a list, a value of its
    own, or one every peer has alike): its ``value``, ``as`` (number, text or boolean) and where it is ``placed``, in
    words (``placed_words``). Computed (``_compared``)."""
    cols = [col("field", role="dim", cls=COMPUTED), col("value", cls=COMPUTED), col("as", cls=COMPUTED),
            col("placed", cls=COMPUTED)]
    got = _compared(a, k, ids, "placed", at) or {}
    rows = [{"field": x["field"], "value": x["value"], "as": x["as"], "placed": placed_words(x)}
            for x in got.get("fields") or ()]
    return Rows("placed", cols, rows, materialization=got.get("materialization") or k)


def _iso_words(v) -> str:
    return str(v).replace("T", " ").removesuffix("Z").removesuffix("+00:00")[:16]


def holds_words(f: dict) -> str | None:
    """What a field's folded objects hold, in words (itemstats.fields' row): a number's min, median and max, a time's
    earliest and latest, true and false counted, a map's commonest keys, a list's lengths."""
    out = []
    if f.get("histogram") and isinstance(f.get("min"), str):
        out.append(f"earliest {_iso_words(f['min'])}, latest {_iso_words(f['max'])}")
    elif f.get("histogram"):
        med = f" · median {f['median']:g}" if isinstance(f.get("median"), int | float) else ""
        out.append(f"min {f['min']:g}{med} · max {f['max']:g}")
    if f.get("booleans"):
        out.append(f"true {f['booleans']['true']:,} · false {f['booleans']['false']:,}")
    if f.get("keys"):
        out.append("commonest keys: " + ", ".join(f"{x} ({c:,})" for x, c in f["keys"]))
    if f.get("lengths"):
        out.append("lengths: " + ", ".join(f"{x} ({c:,})" for x, c in f["lengths"]))
    return "; ".join(out) or None


def field_holds(a: Asker, k: str) -> dict[str, tuple[str | None, int | None]]:
    """Each field's ``holds`` (``holds_words``) and how many objects hold a value ``not its type``, over the newest
    2,000 folded objects (spec/itemstats.fields: kept until the index folds something new; never the record whole)."""
    if a.p is None or a.spec is None or a.dry:
        return {}
    from ..spec import itemstats
    got = itemstats.fields(a.p, a.spec, k) or {}
    a.computed_reading(f"materialization.{k}", "holds")
    return {f["field"]: (holds_words(f), f.get("not_its_type")) for f in got.get("fields") or ()}


NUMBERS_MOST = 200      # an item's numeric field: its latest changes read (as its page charted them)
BUCKETS_MOST = 30       # an item's events over its life: at most this many round buckets


def numbers(a: Asker, k: str, ids: list[str], at, field: str | None = None) -> Rows:
    """One item's numeric fields over its own life: each change (``time``, ``field``, ``value``) of each field that
    took a number at least twice, its latest ``NUMBERS_MOST``, with the field's ``unit`` (its materialization's declared
    one, else what its name says: spec/itemnumbers.unit_of). Read from the item index's ``item_numbers`` (kept as the
    index folds), never the record. ``as series``: a series a field, over its own times. ``field``: that one field's
    every reading, once or more (``numbers | where field = count``: a field named is drawn from its first reading)."""
    from ..spec.itemnumbers import unit_of
    cols = [col("time", "time"), col("field", role="dim"), col("value", "number", "measure"), col("unit")]
    if len(ids) > 1:
        raise QueryError(f"numbers follows one item: item I | items | numbers; these are {len(ids)}", at)
    if not ids:
        return Rows("numbers", cols, [], materialization=k)
    got = a.sql(
        "with c as (select field, at, value, row_number() over (partition by field order by at desc) as k "
        "from item_numbers where materialization = :materialization and id = :id and value is not null), "
        "twice as (select field from c group by field having count(*) >= :least) "
        "select c.at, c.field, c.value, (select m.unit from model_fields m where m.materialization = :materialization "
        "and m.field = c.field) from c join twice using (field) where c.k <= :most"
        + (" and c.field = :field" if field is not None else "") + " order by c.field, c.at",
        {"materialization": k, "id": ids[0], "most": NUMBERS_MOST, "least": 1 if field is not None else 2,
         **({"field": field} if field is not None else {})})
    rows = [{"time": t, "field": f, "value": v, "unit": u or unit_of(str(f))} for t, f, v, u in (got[1] if got else [])]
    return Rows("numbers", cols, rows, materialization=k)


def buckets(a: Asker, k: str, ids: list[str], at) -> Rows:
    """One item's own events per round time bucket over its whole life (not the window), by kind (the materialization's
    kind of event that took each, else its type), at most ``BUCKETS_MOST`` buckets: ``time`` (the bucket's start),
    ``kind``, ``events``, and each row its bucket's ``size`` (seconds) and the item's ``total``. Read from that item's
    fold (spec/itemstats.item_events), never the record. ``as series``: a count series a kind, the buckets' times."""
    cols = [col("time", "time"), col("kind", role="dim"), col("events", "number", "measure"),
            col("size", "duration", cls=COMPUTED), col("total", "number", cls=COMPUTED)]
    if len(ids) > 1:
        raise QueryError(f"buckets follows one item: item I | items | buckets; these are {len(ids)}", at)
    if not ids:
        return Rows("buckets", cols, [], materialization=k)
    a.computed_reading(f"item.{ids[0]}", "buckets")
    got = a.buckets(ids[0], k, BUCKETS_MOST) or {}
    rows: list[dict] = []
    start, size, total = got.get("start"), got.get("size"), got.get("total")
    for name, counts in zip(got.get("kinds") or (), got.get("counts") or (), strict=False):
        pre = f"{k}."
        kind = name[len(pre):] if k and str(name).startswith(pre) else name      # (as an item's page names it)
        rows += [{"time": start + i * size, "kind": kind, "events": n, "size": size, "total": total}
                 for i, n in enumerate(counts)]
    return Rows("buckets", cols, rows, materialization=k)


def funnel(a: Asker, goals: list[str]) -> Rows:
    """A goal's maker of changes' steps as a funnel, while it misses: drafted (every change it made over the last day),
    then how many reached each step forward (judged, passed the judge, waiting for you or after, written), and those
    that stopped on the way, by what stopped them (correction.funnel, from stuck.py's counts). Computed by ergostat."""
    from ..correction import funnel as of
    rows = []
    for name in goals:
        lp = (a.snap.get("loops") or {}).get(name) or {}
        if lp.get("word") not in MISSING:
            continue
        a.computed_reading(f"goal.{name}", "funnel")
        for x in of(lp.get("stuck")) or ():
            rows.append({"goal": name, "step": x["step"], "says": x["says"], "changes": x["n"],
                         "stopped by": [f"{p['n']} {p['says']}" for p in x.get("parts") or ()], "link": x.get("link")})
    cols = [col("step", role="dim", cls=COMPUTED), col("says", cls=COMPUTED), col("changes", "number", "measure", COMPUTED),
            col("stopped by", "list", cls=COMPUTED), col("link", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("funnel", cols, rows)


LOOP_PARTS = ("n", "kind", "name", "mode", "agent", "rung", "filled", "last", "reading")


def loop_parts(a: Asker, goals: list[str]) -> Rows:
    """Each goal's loop part by part, in its order (its sensors, its controller, its valves), a row each: ``n``, its
    ``kind`` and ``name``, a valve's ``mode`` (and its most a run), the ``agent`` filling it and that agent's ``rung``
    (none: ``filled`` says unfilled when it has not acted either), its ``last`` reading's time and what it was
    (``reading``: a sensor's value, a controller's decision, a valve's opening and amount). As /api/loops/NAME's parts
    are read: a sensor's latest from the metrics, a controller's last decision from the snapshot, a valve's last
    opening by its key (the record's index), never a scan."""
    m = a.model
    rows: list[dict] = []
    at = a.snap.get("at", a.until)

    def agent(x) -> tuple[str | None, str | None]:
        ag = m.agents.get(x) if x else None
        return (x, ag.kind) if ag is not None else (None, None)

    for name in goals:
        lp = (a.snap.get("loops") or {}).get(name)
        c = m.controllers.get(name)
        if lp is None or c is None:
            continue
        a.computed_reading(f"goal.{name}", "parts")
        out: list[dict] = []
        for s in lp.get("sensors") or []:
            got = a.p.measurements.latest(f"sensor/{s}", at)
            who, rung = agent(getattr(m.sensors.get(s), "agent", None))
            out.append({"kind": "sensor", "name": s, "agent": who, "rung": rung, "last": got[0] if got else None,
                        "reading": f"read {_num(got[1])}" if got else "no reading yet"})
        who, rung = agent(c.agent)
        dec = lp.get("last_decision") or None
        out.append({"kind": "controller", "name": name, "agent": who, "rung": rung,
                    "last": dec.get("time") if dec else None,
                    "reading": f"decided {(dec.get('data') or {}).get('decision')}" if dec
                    else "acts on its schedule, reads nothing" if c.open_loop else "no decision yet"})
        for v in lp.get("valves") or []:
            x = m.valves.get(v)
            if x is None:
                continue
            who, rung = agent(x.agent)
            got = a.p.events.last_opening(v, at)
            n = (got or {}).get("count") or 0
            out.append({"kind": "valve", "name": v, "mode": f"{x.mode}{f', ≤ {_num(x.max)} a run' if x.max else ''}",
                        "agent": who, "rung": rung, "last": got.get("time") if got else None,
                        "reading": (f"opened {_num(got.get('amount'))}{f' in {n} openings' if n > 1 else ''}"
                                    if got else "never opened")})
        stop = _stop_of(a, name)
        for i, r in enumerate(out, 1):
            here = stop is not None and stop["part"] is not None and (
                r["agent"] == stop["part"] or r["kind"] == stop["part"])
            rows.append({"goal": name, "n": i, "mode": None, **r,
                         "filled": None if r["agent"] or r["last"] is not None else "unfilled",
                         "stops": bool(here), "stop": stop["word"] if here and stop else None,
                         **({"reading": f"{stop['word']}: {stop['line']}"} if here and stop else {})})
            if here:
                stop = None                            # (one row only: the first it names)
    cols = [col("n", "number", "dim", COMPUTED), col("kind", role="dim", cls=LITERAL), col("name", cls=LITERAL),
            col("mode", cls=LITERAL), col("agent", cls=LITERAL), col("rung", cls=LITERAL), col("filled", cls=LITERAL),
            col("last", "time", cls=COMPUTED), col("reading", cls=COMPUTED), col("stops", "bool", cls=COMPUTED),
            col("stop", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("parts", cols, rows)


def _stop_of(a: Asker, name: str) -> dict | None:
    """Where goal ``name``'s loop stops, as its Blocks row marks it (control.py ``loop_row``'s step: a block's name, or
    valve, sensor, process; the word for what stopped and its line), from its steps as the snapshot keeps them
    (stuck.py, worked out with its loop); None unless it is stuck."""
    from .control import loop_row
    from .graph import graph_of
    lp = (a.snap.get("loops") or {}).get(name) or {}
    if lp.get("word") != "stuck" or a.spec is None or name not in a.spec.goals:
        return None
    st = loop_row(a, graph_of(a.model), name).get("step")
    if not st or not st.get("stuck"):
        return None
    return {"part": st["part"], "word": st["word"], "line": st["line"]}


def decisions(a: Asker, goals: list[str]) -> Rows:
    """Each goal's controller's decisions in the window, alike when only their numbers differ (state.decision_kind:
    the numbers a ``#``), commonest first: ``decision``, ``count``, and ``link`` the Events page at them. Counted by
    the record's index by its key and type (``controller.decided``), as /api/loops/NAME counts them."""
    from urllib.parse import quote as q

    from ..state import decisions as of
    rows: list[dict] = []
    for name in goals:
        if name not in a.model.controllers:
            continue
        a.computed_reading(f"goal.{name}", "decisions")
        got = of(a.p, name, a.since, a.until)
        link = (f"/query?source=events&item={q(name, safe='')}&match=controller.decided&from={a.since}&to={a.until}")
        for words, n in got.get("kinds") or ():
            rows.append({"goal": name, "decision": str(words).replace("#", "N"), "count": n, "link": link})
    cols = [col("decision", role="dim", cls=COMPUTED), col("count", "number", "measure", COMPUTED),
            col("link", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("decisions", cols, rows)




COSTS_MOST = 50         # the consumers a system's costs answers, its most costly first


def costs(a: Asker, system: str | None) -> Rows:
    """What a system's work consumed over the window, a row a consumer (a block, or a daemon serving blocks: its own
    CPU and memory, a run it served counted there once): ``spend`` (its runs' AI dollars), ``cpu`` (the cores it used
    on average), ``memory`` (its largest peak resident MB), ``line`` (ergostat's own subsystem it is in, else none) and
    ``link`` its agent's page; costs/overview.py, as the costs panel read it: the window's run ends (the record's index
    by type) and the daemons' own measurements. The answer's series (``show cpu | as series``) are its lines'."""
    from urllib.parse import quote as q

    from ..costs.overview import costs as read
    if a.p is None:
        return Rows("costs", [], [])
    a.computed_reading(f"system.{system or ''}", "costs")
    got = read(a.p, a.spec, system or None, a.since, a.until, n=min(120, max(2, int(a.points or 24))), now=a.until,
               most=COSTS_MOST)
    by: dict[str, dict] = {}
    for res, col_ in (("usd", "spend"), ("cpu", "cpu"), ("memory", "memory")):
        for r in (got.get(res) or {}).get("top") or []:
            who = r["who"]
            daemon = who.startswith("daemon ")
            x = by.setdefault(who, {"name": who[len("daemon "):] if daemon else who, "kind": "daemon" if daemon else "block",
                                    "line": r.get("line") or None, "spend": None, "cpu": None, "memory": None,
                                    "link": None if daemon else f"/agents/{q(who, safe='')}"})
            x[col_] = r["value"]
    rows = sorted(by.values(), key=lambda r: (-(r["spend"] or 0), -(r["cpu"] or 0), -(r["memory"] or 0), r["name"]))
    cols = [col("name", role="dim", cls=COMPUTED), col("kind", role="dim", cls=COMPUTED), col("line", cls=COMPUTED),
            col("spend", "number", "measure", COMPUTED, "$"), col("cpu", "number", "measure", COMPUTED, "cores"),
            col("memory", "number", "measure", COMPUTED, "MB"), col("link", cls=COMPUTED)]
    return Rows("costs", cols, rows, doc=got)


POLARITY = {"B": "balancing", "R": "reinforcing"}


def counted(a: Asker, graph, materializations: list[str]) -> Rows:
    """What in the model counts each materialization, each with why it is there (spec/footprint.kind_footprint, from the
    model alone, as its page's "In the model" read it): the stocks, auxiliaries and flows its sensors count it in (which
    states, or the moves into or out of one), the blocks that take it, the goals on those or served by those blocks
    (with the goal's state now), the feedback loops through them, and its states nothing counts. ``link`` is where it
    is drawn (a part in the Dynamics diagram around it, a goal its page)."""
    from urllib.parse import quote as q

    from ..spec.footprint import kind_footprint
    rows: list[dict] = []
    loops = a.snap.get("loops") or {}          # (each goal's state now, as a goal's reading says it)
    for k in materializations:
        fp = kind_footprint(a.spec, k)
        if fp is None:
            continue
        a.computed_reading(f"materialization.{k}", "counted")
        for c in fp["counted_in"]:
            m = c.get("measure")
            what = f"the {m} of its items" if m and m != "count" else "its items"
            if c["kind"] == "flow":
                why = (f"counts {what} entering {c['entering']}" if c.get("entering")
                       else f"counts {what} leaving {c.get('leaving')}")
            else:
                why = f"counts {what} in {', '.join(c['states']) or 'every state'}"
            if c.get("sensor") and c["sensor"] != "main":
                why += f" (its sensor {c['sensor']})"
            if c.get("where"):
                why += " whose " + ", ".join(f"{f} is {v}" for f, v in c["where"].items())
            rows.append({"materialization": k, "kind": c["kind"], "name": c["name"], "why": why, "system": c.get("system"),
                         "state": None, "link": f"/diagrams?around={q(c['kind'] + '/' + c['name'], safe='/')}"})
        for t in fp["taken_by"]:
            rows.append({"materialization": k, "kind": "block", "name": t["block"], "why": t["says"], "system": t.get("system"),
                         "state": None, "link": f"/diagrams?view=blocks&around={q('block/' + t['block'], safe='/')}"})
        for g in sorted(fp["goals"], key=lambda g: URGENCY.get((loops.get(g["goal"]) or {}).get("word") or "unmeasured", 2)):
            # (the stuck first: an item page repeats a chart a goal, the one that brought the owner there first)
            now = loops.get(g["goal"]) or {}
            node = graph.nodes.get(f"goal.{g['goal']}")
            keeps = (_keeps(a, node) if node is not None else None) or f"{g['of'].split('.', 1)[-1]} {g['hold']}"
            rows.append({"materialization": k, "kind": "goal", "name": g["goal"],
                         "why": f"keeps {keeps}, {g['why']}", "system": g.get("system"),
                         "state": now.get("word") or "unmeasured", "link": f"/goals/{q(g['goal'], safe='')}",
                         "stuck at": _stuck(a, node) if node is not None else None})
        for lp in fp["loops"]:
            rows.append({"materialization": k, "kind": "loop", "name": lp["name"],
                         "why": f"a {POLARITY.get(lp['polarity'], lp['polarity'])} feedback loop through "
                                f"{', '.join(x.split('.', 1)[-1] for x in lp['through'])}",
                         "system": None, "state": None, "link": None})
        for s in fp["uncounted"]:
            rows.append({"materialization": k, "kind": "state", "name": s, "why": "nothing in the model counts its items here",
                         "system": None, "state": None, "link": None})
    for r in rows:                                   # (its part's id first: a repeat's $row, goal $row)
        r["id"] = f"{r['kind']}.{r['name']}"
    cols = [col("id", role="link", cls=LITERAL), col("kind", role="dim", cls=LITERAL),
            col("name", role="dim", cls=LITERAL), col("why", cls=LITERAL),
            col("system", role="dim", cls=LITERAL), col("state", cls=COMPUTED), col("link", cls=LITERAL),
            col("stuck at", cls=COMPUTED)]
    if len(materializations) > 1:
        cols.insert(0, col("materialization", role="dim", cls=LITERAL))
    return Rows("counted", cols, rows)


CROSSINGS_MOST = 20     # the crossings a goal's step answers, its newest (as its page drew them)


def crossings(a: Asker, goals: list[str]) -> Rows:
    """Each goal's crossings in the window, newest first (the last 20): ``time``, ``crossing`` (missed, or met), its
    ``value`` then, ``how far`` it was off when it missed (in its unit's words, from the crossing's own data: its
    setpoint and error then) and ``link`` the Events page about the goal from it to the next. Read as /api/loops/NAME
    reads them (state.crossings_of: the record's index by its key and type, the window's and the one before it)."""
    from urllib.parse import quote as q

    from ..state import crossings_of, off_by_words
    rows: list[dict] = []
    for name in goals:
        c = a.model.controllers.get(name)
        if c is None or a.p is None:
            continue
        a.computed_reading(f"goal.{name}", "crossings")
        unit = getattr(a.model.stocks.get(c.holds), "unit", "") or ""
        got = [e for e in crossings_of(a.p, name, a.since, a.until) if e["time"] >= a.since]
        got = got[-CROSSINGS_MOST:]
        for i, e in enumerate(got):
            d = e.get("data") or {}
            to = got[i + 1]["time"] if i + 1 < len(got) else a.until
            off = e["type"] == "loop.off"
            rows.append({"goal": name, "time": e["time"], "crossing": "missed" if off else "met", "value": d.get("value"),
                         "how far": off_by_words(d.get("setpoint") or c.setpoint, d.get("error"), c.tolerance, unit, True)
                         if off else None,
                         "link": f"/query?source=events&about={q(name, safe='')}&from={e['time']}&to={to}"})
    rows.sort(key=lambda r: -r["time"])
    cols = [col("time", "time", cls=COMPUTED), col("crossing", role="dim", cls=COMPUTED),
            col("value", "number", "measure", COMPUTED), col("how far", cls=COMPUTED), col("link", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("crossings", cols, rows)


def alarms(a: Asker, goals: list[str]) -> Rows:
    """What was alarm-worthy about each goal in the window, newest first (the last 20 of each kind), the bad events an
    item's timeline marks (docs/stories/05, the owner: "things you'd make an alert for"): each time it stayed missed
    past its on-delay (``goal.delayed``, state.record_delays: ``by`` on-delay) and each raising of an alarm block that
    watches its part or its goal (``alarm.raised``: ``by`` the block; ``cleared`` when it was, from its object).
    ``alarm`` says it in words; ``link`` the Events page at it (an alarm's, its object's page); ``bad`` true (a Time
    chart's ``marks: {emphasis: bad}``). Read by the goal and type, and by the alarm blocks' objects (the record's
    index by item), never the record through."""
    from urllib.parse import quote as q

    from ..alarms import ALARM
    from ..state import DELAYED
    rows: list[dict] = []
    spec = a.spec
    until = a.until if a.past else None              # (now: what was recorded since the window's last step too)
    for name in goals:
        g = (getattr(spec, "goals", None) or {}).get(name)
        if g is None or a.p is None:
            continue
        a.computed_reading(f"goal.{name}", "alarms")
        for e in a.p.events.query(n=CROSSINGS_MOST, item=name, type=DELAYED, since=a.since, until=until):
            d = e.get("data") or {}
            rows.append({"goal": name, "time": e["time"], "alarm": d.get("says") or "missed past its on-delay",
                         "by": "on-delay", "cleared": None, "bad": True,
                         "link": f"/query?source=events&about={q(name, safe='')}&from={d.get('off_since') or e['time']}"
                                 f"&to={e['time']}"})
        watching = sorted(n for n, b in (getattr(spec, "blocks", None) or {}).items() if b.type == "alarm"
                          and any(str(r) in (str(g.of), f"goal.{name}") for r in b.reads()))
        if watching:
            raised = a.p.events.query(n=CROSSINGS_MOST * len(watching), type="alarm.raised", since=a.since,
                                      until=until, scoped=([f"{ALARM}/{b}/*" for b in watching], ()))
            ends = {e.get("item"): e for e in a.p.events.query(
                n=None, type="alarm.cleared", since=a.since, scoped=([f"{ALARM}/{b}/*" for b in watching], ()))}
            for e in raised:
                d = e.get("data") or {}
                c = ends.get(e.get("item"))
                rows.append({"goal": name, "time": e["time"], "alarm": f"alarm {d.get('block')}: {d.get('why') or 'raised'}",
                             "by": d.get("block"), "cleared": c["time"] if c else None, "bad": True,
                             "link": "/" + q(str(e.get("item") or ""), safe="/")})    # (its object's page)
    rows.sort(key=lambda r: -r["time"])
    cols = [col("time", "time", cls=COMPUTED), col("alarm", cls=COMPUTED), col("by", role="dim", cls=COMPUTED),
            col("cleared", "time", cls=COMPUTED), col("link", cls=COMPUTED), col("bad", "bool", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("alarms", cols, rows)


def _control(a: Asker, name: str) -> dict | None:
    """A goal's loop as a control engineer reads it (web/control_api.get: its process identified, its controller, its
    performance, the proposals; cached as /api/loop-control is, never worked out twice a moment), once a query."""
    from ..web.control_api import get
    return _kept(a, "control", name, lambda: get(a.live, a.p, a.snap, name))


def _control_of(a: Asker, n: Node) -> dict:
    return _control(a, n.name) or {}


def _process_text(a: Asker, n: Node) -> str | None:
    """Its process as identified (K, τ or an integrator, θ, each ± its standard error), or as the model declares it;
    "not identified: needs a step of u" while neither."""
    from ..state import fmt
    d = _control_of(a, n)
    if not d or d.get("why"):
        return None
    r = d.get("identified") or {}
    p = r if r.get("found") else d.get("process")
    if not p:
        return "not identified: needs a step of u"
    se = (r.get("se") or {}) if r.get("found") else {}
    pm = lambda k: f"{fmt(p.get(k))} ± {fmt(se[k])}" if se.get(k) is not None else fmt(p.get(k))   # noqa: E731
    lag = "an integrator" if p.get("form") == "integrating" else f"τ {pm('tau')} s"
    body = f"K {pm('K')}, {lag}, θ {pm('theta')} s"
    dec = d.get("declared")
    return body + ((f" (in the model, identified {dec['identified']})" if dec.get("identified") else " (in the model, declared)")
                   if dec else "")


def _fit_text(a: Asker, n: Node) -> str | None:
    d = _control_of(a, n)
    r = d.get("identified") or {}
    if not d or d.get("why"):
        return None
    pc = lambda x: "–" if x is None else f"{round(x)}%"          # noqa: E731
    return f"estimation {pc(r.get('fit_est'))}, validation {pc(r.get('fit_val'))} (NRMSE fit, 100% is perfect)"


def _control_says(a: Asker, n: Node) -> str | None:
    """What its control loop says first: why it is not one process (its why), else what is known of it, and its u and
    y (what its valve moves, or the setting its controller steps; what it measures)."""
    d = _control_of(a, n)
    if not d:
        return None
    if d.get("why"):
        return f"The control loop of goal {n.name}: {d['why']}."
    u = ".".join(str(d.get("u") or "").split(".")[1:]) or "?"
    y = ".".join(str(d.get("y") or "").split(".")[1:]) or "?"
    how = "what its valve moves, a rate" if d.get("how") == "valve" else "the setting its controller steps"
    return f"u: {u} ({how}); y: {y}." + (f" {d['known']}." if d.get("known") else "")


def _not_proposed(a: Asker, n: Node) -> str | None:
    r = _control_of(a, n).get("identified") or {}
    return f"Not proposed: {'; '.join(r.get('why') or [])}." if r.get("found") and not r.get("proposable") else None


PROPOSAL_WORDS = {"process": "Proposed process", "tuning": "Proposed tuning", "step-test": "Proposed step test"}


def proposals(a: Asker, goals: list[str]) -> Rows:
    """Each goal's loop's proposals now (control/proposals.offered, as /api/loop-control offers them): ``id``, ``kind``
    in words, ``title``, ``reason``, ``diff`` (the edit an Accept applies, a line each) and ``actions`` (accept or, for
    a step test, approve; dismiss), answered through the action set ``control`` (POST /api/control/ID/VERB)."""
    rows = []
    for name in goals:
        d = _control(a, name) or {}
        a.computed_reading(f"goal.{name}", "proposals")
        for x in d.get("proposals") or []:
            test = x.get("kind") == "step-test"
            rows.append({"goal": name, "id": x.get("id"), "kind": PROPOSAL_WORDS.get(x.get("kind"), "Proposed"),
                         "title": x.get("title"), "reason": x.get("reason"),
                         "diff": [ln for ln in str((x.get("edit") or {}).get("diff") or "").splitlines()] or None,
                         "actions": "approve, dismiss" if test else "accept, dismiss"})
    cols = [col("id", cls=COMPUTED), col("kind", role="dim", cls=COMPUTED), col("title", cls=COMPUTED),
            col("reason", cls=COMPUTED), col("diff", "list", cls=COMPUTED), col("actions", cls=COMPUTED)]
    if len(goals) > 1:
        cols.insert(0, col("goal", role="dim", cls=LITERAL))
    return Rows("proposals", cols, rows)


def _feedback(spec, model) -> list[dict]:
    """The model's feedback loops as the Dynamics diagram tags them (R1, B1: the minor ones last), each with the goal it
    is the goal-seeking loop of; worked out once per model (kept in its lookups, as graph.causal_loops is)."""
    kept = spec.lookups().kept
    if "modelquery.loops" not in kept:
        from ..dynamics import _decisions, _loop_nodes, _routes, labels, seeking
        from ..graph import causal_loops
        from ..spec.causal import links
        routes, decide = _routes(spec), _decisions(spec, links(spec))
        causal = [{**c, "nodes": _loop_nodes(c, decide, routes)} for c in causal_loops(model)]
        seeks = seeking(spec, causal)
        for c in causal:
            c["minor"] = not (c["name"] in spec.named_loops or c["name"] in seeks)
            c["seeks"] = seeks.get(c["name"])
        tags = labels(causal)
        kept["modelquery.loops"] = sorted(
            ({"loop": tags[c["name"]], "name": c["name"], "polarity": c.get("polarity") or "?",
              "closes": c["seeks"] or c.get("goal"), "drawn": "minor" if c["minor"] else "named",
              "parts": list(c.get("parts") or ()), "goals": list(c.get("goals") or ())} for c in causal),
            key=lambda r: (r["drawn"] == "minor", r["loop"][:1], int(r["loop"][1:]) if r["loop"][1:].isdigit() else 0))
    return kept["modelquery.loops"]


def loops(a: Asker, g: ModelGraph, parts: set[str]) -> Rows:
    """The feedback loops (the Dynamics diagram's R1, B1) through the parts selected, a row each: its tag, its name,
    its polarity (R reinforcing, B balancing, ? not known), the goal it closes, whether the diagram names it or counts
    it minor, its parts, the goals it passes through and the systems its parts are in. From the model alone (its
    causal links): computed by ergostat once per model, never the record. ``link``: the loop drawn alone (Diagrams,
    ``around=feedback/TAG``)."""
    from urllib.parse import urlencode

    from ..spec import routes
    spec = a.spec
    rows = []
    if spec is not None:
        for r in _feedback(spec, a.model):
            mine = [p for p in r["parts"] if p in parts or (p.startswith("goal.") and f"controller.{p[5:]}" in parts)]
            if mine:
                systems = sorted({x for p in r["parts"] for x in (g.chains.get(p) or ())})
                # the loop drawn alone on the Diagrams of the system it is in (the deepest all its parts share)
                at = next((s for s in sorted(systems, key=len, reverse=True)
                           if all(s in (g.chains.get(p) or ()) for p in r["parts"] if g.chains.get(p))), "")
                link = routes.link(spec, "/diagram?" + urlencode({**({"system": at} if at else {}),
                                                                  "around": f"feedback/{r['loop']}"}))
                rows.append({**r, "systems": systems, "link": link})
    cols = [col("loop", role="dim", cls=COMPUTED), col("name", cls=COMPUTED), col("polarity", cls=COMPUTED),
            col("closes", cls=COMPUTED), col("drawn", cls=COMPUTED), col("parts", "list", cls=COMPUTED),
            col("goals", "list", cls=COMPUTED), col("systems", "list", cls=COMPUTED), col("link", cls=COMPUTED)]
    return Rows("loops", cols, rows)


def _blocks(g: ModelGraph, parts: set[str], step: str, at) -> list[str]:
    bs = sorted(g.nodes[i].name for i in parts if g.nodes[i].kind == "block")
    if not bs:
        raise QueryError(f"{step} follows blocks: select them first (keep block.NAME)", at)
    return bs


def _sql_rows(a: Asker, kind: str, sql: str, params: dict, cols: list[dict], materialization=None) -> Rows:
    got = a.sql(sql, params)
    names = [c["name"] for c in cols]
    rows = [dict(zip(names, r, strict=False)) for r in (got[1] if got else [])]
    return Rows(kind, cols, rows, materialization=materialization)


HOUR = 3600.0
STATES_SQL = (
    # (one read of the materialization's spans; each state's stays, and Little's law's three readings over the window: L the
    #  time-weighted mean in it, λ its arrivals an hour, W = L ÷ λ)
    'with sp as (select state, entered, "left" from item_spans where materialization = :materialization '
    'and ("left" is null or "left" >= :since)), '
    'g as (select state, median(coalesce("left", :until) - entered) as med, '
    'percentile(coalesce("left", :until) - entered, 90) as p90, '
    f'{HOUR:g} * sum(case when entered > :since and entered <= :until then 1 else 0 end) / (:until - :since) as arrivals, '
    'sum(max(0, min(coalesce("left", :until), :until) - max(entered, :since))) / (:until - :since) as wip '
    'from sp group by state) '
    'select st.state as state, '
    '(select count(*) from item_list l where l.materialization = :materialization and l.state = st.state) as "items now", '
    'g.med as "median stay", g.p90 as "p90 stay", coalesce(g.arrivals, 0) as arrivals, coalesce(g.wip, 0) as wip, '
    f'{HOUR:g} * g.wip / nullif(g.arrivals, 0) as stay '
    'from model_states st left join g on g.state = st.state where st.materialization = :materialization order by st.ord')


def states(a: Asker, ks: list[str]) -> Rows:
    """A materialization's states, in order: the items in each now, the median and p90 stay over the window (a stay still
    open counts to now), and Little's law's readings over the window: ``arrivals`` (an hour), ``wip`` (the
    time-weighted mean number in it: L) and ``stay`` (W = L ÷ λ, the mean stay Little's law says, against the
    median and p90 of the stays themselves). Compiled SQL over ``item_spans`` and ``item_list``, ``:materialization``
    bound; the window's ends are the request's."""
    out = None
    for k in ks:
        cols = [col("state", role="category"), col("items now", "number", "measure"),
                col("median stay", "duration", "lo", unit="s"), col("p90 stay", "duration", "hi", unit="s"),
                col("arrivals", "number", "measure", unit="per hour"), col("wip", "number", "measure", unit="items"),
                col("stay", "duration", "measure", unit="s")]
        got = _sql_rows(a, "states", STATES_SQL, {"materialization": k}, cols, k)
        done = finished_of(a, k)
        for r in got.rows:
            r["finished"] = r["state"] in done
            if len(ks) > 1:
                r["materialization"] = k
        got.columns.append(col("finished", "bool", cls=LITERAL))
        stepped = step_names(a.spec, k)              # (each state's step, as the model names its steps; none: null)
        staged = stage_of(a, k, [r["state"] for r in got.rows], done)
        for r in got.rows:
            r["step"] = stepped.get(r["state"])
            r["stage"] = staged.get(r["state"])
        got.columns.insert(1, col("step", role="dim", cls=LITERAL))
        got.columns.insert(2, col("stage", role="dim", cls=LITERAL))
        if out is None:
            out = got
        else:
            out.rows += got.rows
    if len(ks) > 1:
        out.columns.insert(0, col("materialization", role="dim", cls=LITERAL))
    return out


STAGES = ("waiting", "working", "stopped", "done")   # a materialization's states summed by their stage, in this order


def stage_of(a: Asker, k: str, states: list[str], done: set[str]) -> dict[str, str]:
    """Each of a materialization's states in its group (as web/items_overview.state_groups, the Overview's): **done** its
    finished states (as the index tells them: ``finished_of``), **stopped** the paused and the dead letters,
    **waiting** where its items wait to be taken (its first state, those a block takes from), **working** the rest.
    From the model alone, never the record."""
    from ..spec.finished import finish_of
    from ..spec.ir import DEAD
    f = finish_of(a.spec, k, set())
    return {s: "done" if s in done else "stopped" if s in f["paused"] or s == DEAD
            else "waiting" if s in f["queue"] else "working" for s in states}


def step_names(spec, k: str) -> dict[str, str]:
    """Each of a materialization's states' step, as the model names its steps (spec/steps.py: a step's states its name, its
    queue's ``before NAME``); none when it names none."""
    from ..spec.steps import step_of
    return step_of((getattr(spec, "items", None) or {}).get(k))


def relation_of(spec, k: str | None, name: str, at) -> tuple[str, str] | None:
    """The materialization a materialization's relation ``name`` names, and the relation, when ``k`` declares it of one local
    materialization (``follow`` reads its links as they are held); None when it reaches it otherwise: by its inverse (a
    task's ``sessions``, another materialization's ``task`` from the other side) or naming several materializations (any, for a
    run's ``item``), read by related.follow. Neither way: an error, saying its relations both ways."""
    from .related import refused, ways
    kind = (getattr(spec, "items", None) or {}).get(k) if k else None
    r = (getattr(kind, "relations", None) or {}).get(name)
    if r is not None and not r.remote and len(r.kinds) == 1:
        return r.kinds[0], name
    if not ways(spec, k, name):
        raise refused(spec, k, name, at)
    return None


WITH = ("id", "materialization", "via", "from", "state", "first", "last")


def with_related(a: Asker, prev: Rows, names: list[str], at) -> Rows:
    """``with REL, ...`` (docs/stories/04-item-work-log.md gap 2): the rows kept (``via`` itself), and the items each
    relation names from each row before it, either way (related.follow: by the relation, or by its inverse), one hop
    each, a relation at a time, so ``with runs, sessions`` reads an item's runs and then the sessions of the item and
    of those runs. A row whose materialization has no relation of that name either way is left as it is (an item with no
    relations: itself alone); a relation no materialization of the model has either way is an error. Each item once, at
    most ``related.MOST`` in all (past that cut, and said in ``notes``); each added row its ``materialization``, ``via`` (the
    relation it came by), ``from`` (the row it came from), and its state and times from the item index (a run past the
    cap on its block's runs has none: its events are read by its id). Read through the links the item index keeps,
    never the record."""
    from .related import MOST, follow, names_of, refused
    base = prev.materialization
    known = {n for k in (getattr(a.spec, "items", None) or {}) for n in names_of(a.spec, k)}
    rows = [{**r, "materialization": r.get("materialization") or base, "via": r.get("via") or "itself"} for r in prev.rows]
    seen = {str(r["id"]) for r in rows}
    if "relations" in names and "relations" not in known:   # (with relations: every relation of the rows, either way)
        every = [n for k in dict.fromkeys(r["materialization"] for r in rows) for n in names_of(a.spec, k)]
        names = list(dict.fromkeys(x for n in names for x in (every if n == "relations" else [n])))
    for name in names:
        if name not in known:
            raise refused(a.spec, base if len({r["materialization"] for r in rows}) == 1 else None, name, at)
        got, cut = follow(a, [(str(r["id"]), r["materialization"]) for r in rows], name, MOST - len(rows) + len(prev.rows))
        new = [(src, i, k) for src, i, k in got if i not in seen]
        if cut or len(seen) + len(new) > MOST:
            new = new[:max(0, MOST - len(seen))]
            a.note(f"with {name}: cut at {MOST} items in all")
        seen |= {i for _, i, _ in new}
        listed = _listed_rows(a, [i for _, i, _ in new])
        rows += [{"id": i, "materialization": k or (listed.get(i) or {}).get("materialization"), "via": name, "from": src,
                  **{c: (listed.get(i) or {}).get(c) for c in ("state", "first", "last")}} for src, i, k in new]
    cols = [c for c in prev.columns if c["name"] not in WITH]
    head = [col("id", role="link"), col("materialization", role="dim"), col("via", role="dim"), col("from"),
            col("state", role="dim"), col("first", "time"), col("last", "time")]
    return Rows("items", head + cols, rows, materialization=base if all(r["materialization"] == base for r in rows) else None)


def _listed_rows(a: Asker, ids: list[str]) -> dict[str, dict]:
    """Each of ``ids``' row of ``item_list`` (its materialization, state, first and last)."""
    out: dict[str, dict] = {}
    for j in range(0, len(ids), MOST_ROWS):
        part = ids[j:j + MOST_ROWS]
        params = {f"lid{i}": x for i, x in enumerate(part)}
        got = a.sql("select id, materialization, state, first, last from item_list where id in ("
                    + ", ".join(f":lid{i}" for i in range(len(part))) + ")", params)
        for i, k, st, f, la in (got[1] if got else []):
            out.setdefault(i, {"materialization": k, "state": st, "first": f, "last": la})
    return out


PATH_PART = re.compile(r"\.([A-Za-z0-9_\-]+)|\[(\d+)\]")


def _json_path(rest: str, at) -> str:
    """``.findings[0].says`` as SQLite's JSON path, each key quoted: ``$."findings"[0]."says"``."""
    out, i = "$", 0
    while i < len(rest):
        m = PATH_PART.match(rest, i)
        if m is None:
            raise QueryError(f"{rest[i:]!r} is not a part of a field: .KEY or [N] (review.findings, edit.diff)", at)
        out += f'."{m.group(1)}"' if m.group(1) is not None else f"[{m.group(2)}]"
        i = m.end()
    return out


def field_rows(a: Asker, k: str, ids: list[str], path: str, at) -> Rows:
    """One list or map field of items as rows (approved 2026-11-29): ``review.findings`` the field ``review``'s
    ``findings``, a row an element (a map's keys its columns; anything else its ``value``); a map, one row of its keys;
    an item with none, no row. Compiled SQL over ``item_fields``, the field, its path and the items' ids bound; the
    columns typed by their values; ``item`` the item each row came from, when they are of more than one."""
    m = re.match(r"[^.\[]+", path or "")
    if m is None:
        raise QueryError("field names a field of the items (field review.findings)", at)
    name, jp = m.group(0), _json_path(path[m.end():], at)
    types, open_ = item_fields(a.spec, k)
    if not open_ and name not in types:
        raise QueryError(f"{name} is not a field of {k}'s items ({', '.join(types) or 'none'})", at)
    if types.get(name) not in (None, "list", "json"):
        raise QueryError(f"{name} is a {types[name]} field of {k}'s items: field turns a list or a map into rows", at)
    ids = ids[:MOST_ROWS]
    params = {"materialization": k, "field": name, "path": jp, **{f"id{i}": x for i, x in enumerate(ids)}}
    inside = ", ".join(f":id{i}" for i in range(len(ids))) or "null"
    got = a.sql("select f.id as id, json_type(f.value, :path) as type, json_extract(f.value, :path) as value "
                "from item_fields f where f.materialization = :materialization and f.field = :field "
                f"and f.id in ({inside}) and json_valid(f.value) order by f.id", params)
    rows: list[dict] = []
    for item, ty, v in (got[1] if got else []):
        if ty is None or ty == "null":
            continue
        if ty in ("array", "object"):
            try:
                v = json.loads(v)
            except (TypeError, ValueError):
                continue
        for x in (v if ty == "array" else [v]):
            r = dict(x) if isinstance(x, dict) else {"value": x}
            rows.append({"item": item, **{str(c): y for c, y in r.items() if c != "item"}})
            if len(rows) >= MOST_ROWS:
                break
    names: list[str] = []
    for r in rows:
        names += [c for c in r if c not in names and c != "item"]
    cols = [col("item", role="link")] if len({r["item"] for r in rows}) > 1 else []
    for c in names:
        vals = [r.get(c) for r in rows if r.get(c) is not None]
        ty = ("bool" if vals and all(isinstance(v, bool) for v in vals) else
              "number" if vals and all(isinstance(v, int | float) and not isinstance(v, bool) for v in vals) else
              "list" if vals and all(isinstance(v, list) for v in vals) else
              "json" if any(isinstance(v, list | dict) for v in vals) else "text")
        cols.append(col(c, ty, "measure" if ty == "number" else None))
    return Rows("field", cols, rows, materialization=k)


def states_series(a: Asker, k: str, wanted: list[str], times: list[float]) -> dict[str, list[float]] | None:
    """How many of a materialization's items were in each of ``wanted`` states at each of ``times``: from its spans, the
    level at the window's start (counted in SQL) and each entry and exit in the window (the window's moves, never
    every item's), each summed in SQL by the first of ``times`` it counts at (a grid's: ``times[0]`` the window's
    start, the rest a step apart; so a row a state and a step, never a row a move, however long the window), swept in
    time. The last point is the level at the window's end, ``until`` (a move after the last of ``times`` counted in it),
    so the chart's last value, its legend's, is now, as the materialization's own count of its items in a state is.
    None when it cannot be asked."""
    if not wanted:
        return {}
    n = len(times)
    step = times[-1] - times[-2] if n > 1 else 1.0
    params: dict = {"materialization": k, "start": times[-1] - (n - 1) * step, "width": step or 1.0,
                    **{f"s{i}": s for i, s in enumerate(wanted)}}
    inside = ", ".join(f":s{i}" for i in range(len(wanted)))
    at = "((m.at - :start) / :width)"           # (a move counts from the first time at or after it: its step, rounded up)
    sql = ('with sp as (select state, entered, "left" from item_spans where materialization = :materialization '
           f'and state in ({inside}) and entered <= :until and ("left" is null or "left" > :since)), '
           'm as (select state, entered as at, 1 as d from sp where entered > :since '
           'union all select state, "left", -1 from sp where "left" is not null and "left" <= :until) '
           'select state, null as i, count(*) as d from sp where entered <= :since group by state '
           f'union all select state, cast({at} as integer) + ({at} > cast({at} as integer)), sum(d) from m '
           'group by 1, 2')
    got = a.sql(sql, params)
    if got is None:
        return None
    level = dict.fromkeys(wanted, 0)
    moves: dict[int, list[tuple[str, int]]] = {}
    for s, i, d in got[1]:
        if i is None:
            level[s] = level.get(s, 0) + int(d or 0)
        else:
            moves.setdefault(min(n - 1, max(1, int(i))), []).append((s, int(d or 0)))   # (past the last: in it)
    out: dict[str, list[float]] = {s: [] for s in wanted}
    for j in range(n):
        for s, d in moves.get(j, ()):
            level[s] = level.get(s, 0) + d
        for s in wanted:
            out[s].append(float(level[s]))
    return out


TOKENS_MOST = 10        # the items named in a state of the process map (its `node: {tokens}`: at most 10 asked)
LADDER_MOST = 3         # the items a materialization's lead-time ladder is drawn for


def process_states(a: Asker, k: str) -> list[dict]:
    """A materialization's readings for its process map (5.6): each declared state, in order, with the items in it now
    (``now``, and the first ``TOKENS_MOST`` of them, the longest there first: ``ids``), the median and 90th percentile
    stay over the window (``median``, ``p90``; a stay still open counts to now), how long the longest there now has
    waited (``oldest``), how many times any item ever entered it (``entered``: none, not reached) and whether it is
    finished. Compiled SQL over ``item_list`` and ``item_spans``, ``:materialization`` bound."""
    folded = None if a.dry else _folded_stays(a, k)
    if folded is not None:
        return _named_fields(a, k, folded)
    span = ('from item_spans sp where sp.materialization = :materialization and sp.state = st.state '
            'and (sp."left" is null or sp."left" >= :since)')
    sql = ('select st.state as state, '
           '(select count(*) from item_list l where l.materialization = :materialization and l.state = st.state) as now, '
           '(select json_group_array(x.id) from (select l.id as id from item_list l where l.materialization = :materialization '
           f'and l.state = st.state order by l.entered, l.id limit {TOKENS_MOST}) x) as ids, '
           f'(select median(coalesce(sp."left", :until) - sp.entered) {span}) as median, '
           f'(select percentile(coalesce(sp."left", :until) - sp.entered, 90) {span}) as p90, '
           '(select :until - min(l.entered) from item_list l where l.materialization = :materialization and l.state = st.state) '
           'as oldest, '
           '(select count(*) from item_spans sp where sp.materialization = :materialization and sp.state = st.state) as entered '
           'from model_states st where st.materialization = :materialization order by st.ord')
    got = a.sql(sql, {"materialization": k})
    done = finished_of(a, k)
    out = []
    for r in (got[1] if got else []):
        s, now, ids, med, p90, oldest, entered = r
        try:
            ids = [str(x) for x in json.loads(ids or "[]")]
        except ValueError:
            ids = []
        out.append({"state": s, "now": int(now or 0), "ids": ids, "median": med, "p90": p90,
                    "oldest": None if s in done or not now else oldest, "entered": int(entered or 0),
                    "finished": s in done})
    return _named_fields(a, k, out)


STAYS_EXACT_MOST = 5_000    # closed stays a window over the whole record reads exactly; past them, the folded buckets


def _folded_stays(a: Asker, k: str) -> list[dict] | None:
    """``process_states`` from the stays the item index folds as moves come (``itemindex.stay_stats``: each state's
    entries and its closed stays in buckets within 5%), when the window holds the whole record ("Since start") and the
    stays are past ``STAYS_EXACT_MOST``: what a poll reads is each state's buckets and the items in it now, never every
    stay the record has made (which grew with the record and slowed a long run's pages). None: the exact reading."""
    from ..spec import itemindex as ii
    from ..spec.materializations import index_of
    if a.p is None or (start := ii.record_start(a.p)) is None or a.since > start:
        return None
    ix = index_of(a.p)
    if ix is None:
        return None
    stats = ix.stay_stats(k)
    if sum(n for x in stats.values() for n in x["buckets"].values()) < STAYS_EXACT_MOST:
        return None
    got = a.sql("select st.state, l.id, :until - l.entered from model_states st left join item_list l on "
                "l.materialization = :materialization and l.state = st.state where st.materialization = :materialization "
                "order by st.ord, l.entered, l.id", {"materialization": k})
    if got is None:
        return None
    done = finished_of(a, k)
    states: dict[str, list] = {}
    for st, i, open_for in got[1]:
        x = states.setdefault(st, [])
        if i is not None:
            x.append((str(i), open_for))
    out = []
    for st, its in states.items():
        f = stats.get(st, {"entries": 0, "buckets": {}})
        stays = [d for _, d in its if d is not None]
        out.append({"state": st, "now": len(its), "ids": [i for i, _ in its[:TOKENS_MOST]],
                    "median": ii.quantile(f["buckets"], stays, 0.5), "p90": ii.quantile(f["buckets"], stays, 0.9),
                    "oldest": None if st in done or not its else max(stays, default=None), "entered": f["entries"],
                    "finished": st in done})
    return out


def _named_fields(a: Asker, k: str, out: list[dict]) -> list[dict]:
    # (the named items' short text fields, for a token's words: node.tokens "{source} · {type}")
    named = sorted({i for x in out for i in x["ids"]})
    if named:
        params = {"materialization": k, **{f"id{i}": x for i, x in enumerate(named)}}
        inside = ", ".join(f":id{i}" for i in range(len(named)))
        fs = a.sql(f"select f.id, f.field, f.value from item_fields f where f.materialization = :materialization "
                   f"and f.id in ({inside})", params)
        said: dict[str, dict] = {}
        for i, f, v in (fs[1] if fs else []):
            if isinstance(v, (str, int, float)) and len(str(v)) <= 80:
                said.setdefault(str(i), {})[str(f)] = v
        for x in out:
            x["fields"] = {i: said.get(i, {}) for i in x["ids"]}
    return out


def ladder_ids(a: Asker, k: str) -> list[str]:
    """The items a materialization's lead-time ladder is drawn for when none is asked: the one that finished last, and the
    one open longest (its first event the oldest)."""
    done = sorted(finished_of(a, k))
    params: dict = {"materialization": k, **{f"f{i}": s for i, s in enumerate(done)}}
    inside = ", ".join(f":f{i}" for i in range(len(done)))
    ended = f"l.state in ({inside})" if done else "0"
    still = f"(l.state is null or l.state not in ({inside}))" if done else "1"
    sql = (f"select (select l.id from item_list l where l.materialization = :materialization and {ended} "
           f"order by l.last desc limit 1) as done, (select l.id from item_list l where l.materialization = :materialization "
           f"and {still} order by l.first, l.id limit 1) as open")
    got = a.sql(sql, params)
    row = got[1][0] if got and got[1] else ()
    return [str(x) for x in row if x]


def ladder(a: Asker, k: str, ids: list[str]) -> list[dict]:
    """Each chosen item's stays in its materialization's states, in order (``left`` null: there now): the lead-time ladder's
    rungs, drawn under the steps they were spent in."""
    ids = list(dict.fromkeys(ids))[:LADDER_MOST]
    if not ids:
        return []
    params = {"materialization": k, **{f"id{i}": x for i, x in enumerate(ids)}}
    inside = ", ".join(f":id{i}" for i in range(len(ids)))
    sql = (f'select sp.id as id, sp.state as state, sp.entered as entered, sp."left" as "left" from item_spans sp '
           f"where sp.materialization = :materialization and sp.id in ({inside}) order by sp.id, sp.entered")
    got = a.sql(sql, params)
    # (each item's text fields, for its rung's words: a value stream's ladder: {type} from {source})
    fs = a.sql(f"select f.id, f.field, f.value from item_fields f where f.materialization = :materialization and f.id in ({inside})",
               params)
    said: dict[str, dict] = {}
    for i, f, v in (fs[1] if fs else []):
        if isinstance(v, (str, int, float)) and len(str(v)) <= 80:
            said.setdefault(str(i), {})[str(f)] = v
    return [{"materialization": k, "id": r[0], "state": r[1], "entered": r[2], "left": r[3], "fields": said.get(str(r[0]), {})}
            for r in (got[1] if got else [])]


def fields(a: Asker, k: str) -> Rows:
    sql = ('select f.field as field, f.type as type, f.is_key as "key", '
           '(select count(distinct v.value) from item_fields v where v.materialization = :materialization and v.field = f.field) '
           'as "distinct", (select count(*) from item_list l where l.materialization = :materialization) - '
           '(select count(*) from item_fields v where v.materialization = :materialization and v.field = f.field) as empty '
           'from model_fields f where f.materialization = :materialization order by f.field')
    return _sql_rows(a, "fields", sql, {"materialization": k},
                     [col("field", role="dim"), col("type"), col("key", "bool"), col("distinct", "number", "measure"),
                      col("empty", "number", "measure")], k)


KINDS_SQL = ("select kind, sum(n) as events from materialization_events where materialization = :materialization "
             "and at > :since - 60 and at <= :until group by kind")      # (the index's per-minute counts, the window's)
REMAINDER = "(the remainder)"


def _said(v) -> str:
    """A handler's value as written: its text, or a constant as YAML writes it (1, true, null)."""
    if isinstance(v.text, str):
        return v.text.strip()
    return json.dumps(v.text, default=str)


def _writes(ev) -> list[str]:
    """Each field a kind of event writes, with how (``priority ← data.priority``, ``restarts ← add(1)``; a spread:
    ``each field of data``), its state left to *moves to*."""
    from ..spec.handlers import SPREAD
    out = []
    for f, v in ev.fields.items():
        if f == "state":
            continue
        out.append(f"each field of {_said(v)}" if f == SPREAD else f"{f} ← {_said(v)}")
    return out


def _moves_to(ev) -> str | None:
    from ..spec.handlers import one_literal
    v = ev.fields.get("state")
    if v is None:
        return None
    lit = one_literal(v)
    return lit if lit is not None else _said(v)


def kinds(a: Asker, name: str) -> Rows:
    """A materialization's kinds of event, in the order they are tried (the first whose when holds takes an event), each
    with its when as written, the state it moves to, what it writes and how many it took in the window, an event once for
    each object it is about (an each(...) key: several; from
    the index's per-kind counts: never the record); the types its objects folded that no kind names (ergostat's own,
    a built-in materialization's); and last its remainder, the events its query matches that no kind takes."""
    k = (a.spec.items or {}).get(name) if a.spec is not None else None
    got = a.sql(KINDS_SQL, {"materialization": name})
    counts = {r[0]: int(r[1] or 0) for r in got[1]} if got else None
    n = (lambda x: None if counts is None else counts.get(x, 0))
    rows: list[dict] = []
    if k is not None and k.handlers is not None:
        for ev in k.kinds:
            rows.append({"kind": ev.name, "when": _said(ev.when), "moves to": _moves_to(ev), "writes": _writes(ev),
                         "events": n(ev.name)})
        spread = []
    elif k is not None:                               # ergostat's own: each type it moves on, its data spread in
        spread = ["each field of data"] + [f"{f} ← {r}" for f, r in (k.fold or {}).items() if r != "replace"]
        for t, to in k.on.items():
            rows.append({"kind": t, "when": f"type == '{t}'", "moves to": to, "writes": list(spread), "events": n(t)})
    else:
        spread = []
    named = {r["kind"] for r in rows}
    for t in sorted(x for x in (counts or {}) if x is not None and x not in named):
        rows.append({"kind": t, "when": f"type == '{t}'", "moves to": None, "writes": list(spread), "events": n(t)})
    rows.append({"kind": REMAINDER, "when": None, "moves to": None, "writes": [], "events": n(None)})
    return Rows("kinds", [col("kind", role="dim", cls=LITERAL), col("when", cls=LITERAL), col("moves to", cls=LITERAL),
                          col("writes", "list", cls=LITERAL), col("events", "number", "measure")], rows, materialization=name)


ITEM_COLUMNS = {"id": ("l.id", col("id", role="link")), "state": ("l.state", col("state", role="dim")),
                "first": ("l.first", col("first", "time")), "last": ("l.last", col("last", "time"))}
ITEM_MORE = {"entered": ("l.entered", col("entered", "time")),          # (only when named: when it entered its state,
             "events": ("l.events", col("events", "number", "measure")),  #  how many events it has taken, and its
             "latest": ("l.latest", col("latest"))}                       #  latest event's type, as the index keeps it)
OWN_OR_FIELD = ("latest", "name", "materialization", "cost")   # (a materialization's field of that name, declared or shown,
#                                                                     is the field instead)
# (computed by ergostat for each row read, only when named: why it is not done, as `ergostat why` says it, of the record
#  as it is now; its completion estimate, the forecast's, of now only)
ITEM_COMPUTED = {"name": col("name", cls=COMPUTED),       # (its materialization's name: over its fields, of the rows read)
                 "waiting": col("waiting", cls=COMPUTED), "next": col("next", cls=COMPUTED),
                 "why": col("why", cls=COMPUTED), "evidence": col("evidence", "list", cls=COMPUTED),
                 "expected done": col("expected done", "time", cls=COMPUTED),
                 "expected by": col("expected by", "time", cls=COMPUTED),
                 "expected why": col("expected why", cls=COMPUTED),
                 # (what is said beside it: its materialization, the notes on it, what a built-in's belongs to, its path on
                 #  the diagrams; each from its row, its fields and the model, never the record: _item_notes)
                 "materialization": col("materialization", cls=COMPUTED), "notes": col("notes", "list", cls=COMPUTED),
                 "belongs to": col("belongs to", "list", cls=COMPUTED),
                 "on the diagrams": col("on the diagrams", "list", cls=COMPUTED),
                 "examples": col("examples", "list", cls=COMPUTED),
                 # (its work, read through its relations: how many sessions and runs, and what they cost: _work)
                 "sessions n": col("sessions n", "number", "measure", COMPUTED),
                 "runs n": col("runs n", "number", "measure", COMPUTED),
                 "cost": col("cost", "number", "measure", COMPUTED, unit="usd"),
                 # (what one of its kind is for: its materialization's description, the model's words: story 7's 1c)
                 "purpose": col("purpose", cls=LITERAL)}
WORK = ("sessions n", "runs n", "cost")
NOTED = ("materialization", "notes", "belongs to", "on the diagrams", "examples")
MOST_EXAMPLES = 5       # a group of unexplained events' newest events, read whole (each by its id)
MOST_WHYS = 20          # the items asked why at most (each a walk of what holds it): a table's first rows
FIELD_TYPES = {"number": "number", "integer": "number", "duration": "duration", "time": "time", "boolean": "bool",
               "map": "json", "text": "text", "values": "text", "list": "list"}


def item_fields(spec, k: str) -> tuple[dict[str, str | None], bool]:
    """The fields a materialization's items carry, each with its column type (None: untyped, read from its values): those
    it declares (``fields:``, typed as declared), shows (``show:``) and keys by. ``open``: it declares none (ergostat's
    own materializations, and one that folds its events' data whole), so any field may be named."""
    kind = (getattr(spec, "items", None) or {}).get(k)
    if kind is None:
        return {}, True
    declared = getattr(kind, "declared", None) or {}
    out: dict[str, str | None] = {}
    for f, d in declared.items():
        out[f] = FIELD_TYPES.get(getattr(d.type, "base", None) or "")
    for f in [*(kind.show or ()), *(kind.key or ())]:
        out.setdefault(str(f), None)
    made = made_from_events(spec, k)
    for f in (getattr(kind, "relations", None) or {}):   # (a relation: the ids its field holds; one its events
        out.setdefault(f, "number" if f in made else None)   #  make, each item's links counted)
    out.pop("state", None)
    return out, not declared


def made_from_events(spec, k: str) -> list[str]:
    """A materialization's relations made from events (``from:``): no field holds them; an item's column of one is how
    many links it has (docs/stories/09, G3: a line's click, the list with each item's links counted)."""
    kind = (getattr(spec, "items", None) or {}).get(k)
    return [n for n, r in (getattr(kind, "relations", None) or {}).items() if getattr(r, "source", "")]


def field_sql(name_param: str) -> str:
    """One field of each item (``l``) as SQL: its value now in ``item_fields``, the field's name bound."""
    return f"(select f.value from item_fields f where f.materialization = :materialization and f.id = l.id and f.field = :{name_param})"


def _stored(v):
    """A value as item_fields keeps it: a map or a list is its JSON."""
    if isinstance(v, str) and v[:1] in ("{", "[") and v[-1:] in ("}", "]"):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


class _LateReader:
    """The item index as itemrefs.fill reads it, over the item_list and item_fields SQL the query reads (a field that
    reads another item is never stored: SPEC section 5a; the rows read, one query each, never the record)."""

    def __init__(self, a: Asker):
        self.a, self.spec = a, a.spec
        self.kinds = dict(getattr(a.spec, "items", None) or {})

    def items(self, ids=(), moves=False, refs=False, **_):
        from types import SimpleNamespace
        ids = [i for i in ids if isinstance(i, str)][:MOST_ROWS]
        if not ids:
            return []
        ps = {f"i{j}": x for j, x in enumerate(ids)}
        inside = ", ".join(f":i{j}" for j in range(len(ids)))
        got = self.a.sql(f"select materialization, id, state from item_list where id in ({inside})", ps)
        out = {}
        for k, i, st in (got[1] if got else []):
            out[(k, i)] = SimpleNamespace(kind=k, id=i, state=st, fields={})
        got = self.a.sql(f"select materialization, id, field, value from item_fields where id in ({inside})", ps)
        for k, i, f, v in (got[1] if got else []):
            if (k, i) in out:
                out[(k, i)].fields[f] = _stored(v)
        return list(out.values())

    def linked(self, kind: str, id: str, rel: str) -> list[str]:
        got = self.a.sql("select target from item_links where materialization = :k and id = :i and relation = :r",
                         {"k": kind, "i": id, "r": rel})
        return [str(r[0]) for r in (got[1] if got else [])]


def _late_fields(a: Asker, k: str, kind, rows: list[dict], late: list[str]) -> None:
    """Each row's computed fields that read another item (``item(question).ach``, ``model.w0``), worked out over the
    item index now (itemrefs.fill), as the item's own page works them out; a row it cannot work out keeps none."""
    from ..spec.itemrefs import fill
    ix = _LateReader(a)
    try:
        got = {it.id: it for it in ix.items(ids=[r["id"] for r in rows]) if it.kind == k}
        fill(ix, list(got.values()), {k: kind})
    except Exception:                                # (what it reads cannot be read now: no value, never an error)
        return
    for r in rows:
        it = got.get(r["id"])
        for n in late:
            r[n] = it.fields.get(n) if it is not None else None


def items(a: Asker, k: str, fields: dict[str, str], shown: list[str], where: str | None = None, params: dict | None = None,
          order: str | None = None, types: dict[str, str | None] | None = None, named: list[str] | None = None,
          cut: tuple[int, int] | None = None, linked: list[str] | None = None, most: int = ITEMS_MOST) -> Rows:
    """A materialization's items: ``id``, ``state``, ``first`` and ``last``, and the ``fields`` named after it (its fields,
    ``entered``, ``events``: each its SQL), each a column when it is ``shown``; ``where`` and ``order`` the SQL the
    steps after it were compiled to (``params`` their words, and the fields' names, bound), so the source answers them
    before the rows are cut to ``most`` (``ITEMS_MOST``). Compiled SQL over ``item_list`` and ``item_fields``; the computed
    columns ``named`` (why it is not done, its estimate: ``ITEM_COMPUTED``) added to the rows read. ``cut``: a table's
    page of them (rows, offset: B8's :n and :offset), asked of the source. ``linked``: the fields (its representative
    ones) whose value naming another object of the model is a link pair to it (story 6's G2), as an item's own fields
    are."""
    params = {"materialization": k, **(params or {})}
    types = types or {}
    sel = [f"{expr} as {_quoted(n)}" for n, (expr, _) in ITEM_COLUMNS.items()]
    cols = [c for _, c in ITEM_COLUMNS.values()]
    extra = [n for n in fields if n not in ITEM_COLUMNS]
    sel += [f"{fields[n]} as {_quoted(n)}" for n in extra]
    w = f" and ({where})" if where else ""
    sql = (f"select {', '.join(sel)} from item_list l where l.materialization = :materialization{w} "
           f"order by {order + ', ' if order else ''}l.last desc limit "
           + (f"{min(cut[0], MOST_ROWS)} offset {cut[1]}" if cut else f"{max(1, min(most, ITEMS_MOST))}"))
    got = a.sql(sql, params)
    names = [*ITEM_COLUMNS, *extra]
    rows = [dict(zip(names, r, strict=False)) for r in (got[1] if got else [])]
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    related = set(getattr(kind, "relations", None) or {}) - set(made_from_events(a.spec, k))
    for n in extra:
        if n in ITEM_MORE and fields[n] == ITEM_MORE[n][0]:      # (its own, not a field of that name)
            if n in shown:
                cols.append(ITEM_MORE[n][1])
            continue
        ty = types.get(n)
        for r in rows:
            r[n] = _typed(r.get(n), ty)
            if n in related:                        # (a relation's ids, folded as a set: one is its id, a link)
                r[n] = _ids_of(r[n])
        if ty is None:                              # (untyped: ergostat's own time or duration, by its name and values;
            vals = [r[n] for r in rows if r.get(n) is not None]     # else a number when every value it holds is one)
            from ..spec.ir import own_type
            ty = own_type(k, n, vals) or ("number" if vals and all(isinstance(v, int | float) and not isinstance(v, bool)
                                                                   for v in vals) else "text")
        if n in shown:
            cols.append(col(n, ty, "measure" if ty in ("number", "duration") else None,
                            unit="s" if n == "took" and n not in item_fields(a.spec, k)[0] else ""))
    late = [n for n in extra if n in {f for f, _ in (getattr(kind, "computed_late", None) or ())}]
    if late and rows:                                # (a computed field that reads another item: worked out now)
        _late_fields(a, k, kind, rows, late)
    if linked and rows:                              # (a value naming another object: a link pair to it)
        known = known_ids(a, [r.get(n) for n in linked for r in rows])
        targets = relation_targets(a.spec, k)
        for n in linked:
            for r in rows:
                if n in r and r["id"] != r[n]:
                    r[n] = _linked(r[n], known, to=targets.get(n))
    if k == AGENT and "state" in shown:              # (an agent with a run open: "running for 11m" in its state's place)
        _agents_running(a, rows)
    if k == RUN and "log" in shown:                  # (a run's log: its file's end, while kept; else what it said)
        _run_logs(a, rows)
    computed = [n for n in (named or ()) if n in ITEM_COMPUTED]
    if computed:
        _item_computed(a, k, rows, computed)
        cols += [ITEM_COMPUTED[n] for n in computed if n in shown]
    return Rows("items", cols, rows, materialization=k)


def _ids_of(v):
    """A relation's field as stored (its set of ids, as JSON text): the one id it holds, or the list of them; anything
    else as it is."""
    if isinstance(v, str) and v.startswith("["):
        try:
            got = json.loads(v)
        except ValueError:
            return v
        if isinstance(got, list) and all(isinstance(x, str) for x in got):
            return got[0] if len(got) == 1 else got
    return v


def _why_of(a: Asker, item: str, out: dict | None = None) -> dict | None:
    """``why.answer`` of one item, as the record is now; none at a past moment, for ergostat's own bookkeeping (its to
    move), or for an item done or with nothing known holding it. ``out["said"]``: why there is none, in a sentence
    (the item's ``why`` then: it is done, it lives on, it is ergostat's own, the page is at a past moment)."""
    out = {} if out is None else out
    if str(item).startswith("ergostat."):
        out["said"] = "It is ergostat's own bookkeeping: ergostat moves it."
        return None
    if a.past:
        out["said"] = "Asked of the record as it is now; this page is at a past moment."
        return None
    from ..why import answer
    try:
        w = answer(a.p, item)
    except Exception as e:                            # (never the answer's undoing)
        a.note(f"why: cannot say ({type(e).__name__})")
        return None
    r = (w or {}).get("root") or {}
    if not w or not w.get("known") or w.get("done") or not r or r.get("kind") == "unknown":
        out["said"] = ("It is done." if w and w.get("done") else
                       "Never: its materialization has no finished state (it lives on)." if w and w.get("lives_on") else
                       "Nothing known holds it up." if w and w.get("known") else None)
        return None
    return w


def _evidence(x: dict, item: str) -> dict:
    """A piece of why's evidence as a link pair: what it shows, linked to what it is about (never to the item's own
    page, which the page is: a link back says nothing)."""
    link = x.get("link")
    at = str(link or "").split("?")[0]
    return {"text": str(x.get("says") or ""), "to": link if link and not at.endswith(f"/{item}") else None}


def names_by(spec, k: str) -> bool:
    """Whether a materialization's items have a name of their own: its ``name:`` (SPEC §5a, *An object's name*), and no field
    it declares or shows is called ``name``."""
    kind = (getattr(spec, "items", None) or {}).get(k)
    return kind is not None and getattr(kind, "display", None) is not None and "name" not in item_fields(spec, k)[0]


def _names(a: Asker, k: str, rows: list[dict]) -> None:
    """Each row's ``name``: its materialization's ``name:`` over its fields now, read from ``item_fields`` for the rows read
    alone (never the materialization's every item); none when it writes none for the item (its id is said instead)."""
    from ..spec.items import display_name
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    fields = _fields_of(a, k, rows) if kind is not None else {}
    for r in rows:
        r["name"] = (display_name(kind, SimpleNamespace(id=str(r.get("id")), fields=fields.get(str(r.get("id")), {})))
                     if kind is not None else None)
    a.computed_reading(f"materialization.{k}", "name")


def _fields_of(a: Asker, k: str | None, rows: list[dict]) -> dict[str, dict]:
    """The rows' fields now, by id (the first MOST_ROWS rows; a list or a map read from its JSON), from ``item_fields``
    for the rows read alone, never the materialization's every item."""
    ids = [str(r["id"]) for r in rows if r.get("id") is not None][:MOST_ROWS]
    got = a.sql("select id, field, value from item_fields where materialization = :materialization and id in ("
                + ", ".join(f":id{i}" for i in range(len(ids))) + ")",
                {"materialization": k, **{f"id{i}": x for i, x in enumerate(ids)}}) if ids and k is not None else None
    fields: dict[str, dict] = {}
    for i, f, v in (got[1] if got else []):
        fields.setdefault(str(i), {})[f] = _json(v)
    return fields


def _json(v):
    """A field's value as ``item_fields`` gives it: a list or a map from its JSON."""
    if isinstance(v, str) and v[:1] in ("[", "{"):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


UNEXPLAINED, FINDING, REQUEST = "ergostat.unexplained", "ergostat.finding", "ergostat.modelling-request"


def _lit(v) -> str:
    """A literal of the event query: quoted as written, or as JSON when it holds a quote."""
    t = "" if v is None else str(v)
    return json.dumps(t) if "'" in t or "\\" in t else f"'{t}'"


def group_query(f: dict) -> str:
    """The event query of a group of unexplained events: its source and type."""
    return f"source == {_lit(f.get('source'))} and type == {_lit(f.get('type'))}"


def _events_at(q: str) -> str:
    return "/query?source=events&q=" + quote(q, safe="")


def item_at(i: str, materialization: str | None = None) -> str:
    """An item's address as ergostat's own answers write it (the page leads it to its materialization's)."""
    return f"/item/{i}" + (f"?materialization={quote(materialization, safe='')}" if materialization else "")


LINKS_PLACED_MOST = 2000                      # the item links one answer's materializations are looked up for


def item_links_placed(a, out) -> None:
    """Each link pair in an answer to an item (``/item/ID``) that does not say its materialization given it, when one
    materialization holds the id: by the materializations' id patterns, else the item index (one query for the ids in
    the answer, at most ``LINKS_PLACED_MOST``). The page then opens it at ``/MATERIALIZATION/ID``, its own address; an id
    two materializations hold, or none, is left as it is (the page asks which)."""
    from ..spec.items import materializations_of
    pairs: list[dict] = []

    def walk(x, depth=0):
        if depth > 8 or len(pairs) >= LINKS_PLACED_MOST:
            return
        if isinstance(x, dict):
            to = x.get("to")
            if isinstance(to, str) and to.startswith("/item/") and "?" not in to and "text" in x:
                pairs.append(x)
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(x, list):
            for v in x:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    for key in ("rows", "value", "events", "nodes", "sections"):
        if key in out:
            walk(out[key])
    if not pairs:
        return
    ids = list(dict.fromkeys(unquote(p["to"][len("/item/"):]) for p in pairs))
    where: dict[str, set[str]] = {}
    if not getattr(a, "dry", False):                  # (the materializations that hold it, as the item index says)
        got = a.sql("select id, materialization from item_list where id in ("
                    + ", ".join(f":pl{j}" for j in range(len(ids))) + ")", {f"pl{j}": x for j, x in enumerate(ids)})
        for i, k in (got[1] if got else []):
            where.setdefault(str(i), set()).add(str(k))
    for i in ids:                                     # (none holds it yet: the one whose id pattern tells it, if one)
        if i not in where and len(ks := materializations_of(a.spec, i)) == 1:
            where[i] = {ks[0].name}
    for p in pairs:
        ks = where.get(unquote(p["to"][len("/item/"):])) or set()
        if len(ks) == 1:
            p["to"] = p["to"] + "?materialization=" + quote(next(iter(ks)), safe="")


def part_at(about: str) -> str | None:
    """Where a part of the model is drawn (a finding's ``about``: goal.x, block.y, stock.z, materializations.k): its goal
    page, its materialization's list, or the diagram around it (Blocks for a block). None: the model as a whole."""
    kind, _, name = about.partition(".")
    if not name:
        return None
    if kind == "goal":
        return f"/goals/{quote(name, safe='')}"
    if kind in ("materializations", "materialization"):
        return f"/materializations/{quote(name, safe='')}"
    if kind == "block":
        return f"/diagrams?view=blocks&around={quote('block/' + name, safe='')}"
    if kind in ("stock", "flow", "auxiliary"):
        return f"/diagrams?around={quote(kind + '/' + name, safe='')}"
    return None


def _notes(a: Asker, k: str | None, r: dict, f: dict) -> list[list[dict]]:
    """What is said beside an item, each note a list of link pairs (its words first): not in the model (no
    materialization matches its id), seen by several materializations, a model change that drafts materializations, a group of
    unexplained events, a finding. From its id, its state, its fields and the model alone."""
    from ..spec.ir import MODEL_CHANGE_FINISHED
    from ..spec.items import materializations_of
    i, state, out = str(r.get("id")), r.get("state"), []
    if k is None and "/" in i:
        prefix = i.split("/", 1)[0]
        name = re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9-]+", "-", prefix.lower())) or "thing"
        own = [x for x in (getattr(a.spec, "items", None) or {}).values() if not x.name.startswith("ergostat.")]
        out.append([{"text": f"Not in the model: no materialization matches {i}"
                     + (f" (the model's: {', '.join(f'{x.name} matches {x.id}' for x in own)})" if own else "")
                     + f". Its events are on the record. To model it, add a materialization: {name}: "
                     + f"{{query: \"key.startswith('{prefix}/')\"}}"}])
    seen = [x.name for x in materializations_of(a.spec, i)] if a.spec is not None else []
    if len(seen) > 1:
        out.append([{"text": f"{len(seen)} materializations see {i}, each folding its events its own way:"}]
                   + [{"text": x + (" (shown here)" if x == k else ""), "to": item_at(i, x)} for x in seen])
    drafted = f.get("drafted")
    if isinstance(drafted, dict) and drafted:
        pid = i.split("/", 1)[1] if "/" in i else i
        done = state in MODEL_CHANGE_FINISHED
        out.append([{"text": f"This change {'drafted' if done else 'drafts'} "
                     + ("a materialization:" if len(drafted) == 1 else "materializations:")}]
                   + [{"text": f"{n}, as drafted, in the workbench" if done else f"open {n} in the workbench",
                       "to": f"/?workbench={quote(n, safe='')}&proposal={quote(pid, safe='')}"} for n in drafted]
                   + [{"text": f"(it is {state}: nothing waits on it)" if done
                       else "(edit it there before saving, or accept the change as it is)"}])
    if k == UNEXPLAINED:
        q = group_query(f)
        pid = f["change"].split("/", 1)[1] if isinstance(f.get("change"), str) and "/" in f["change"] else ""
        got = [{"text": "all its events" + (f" (shaped {{{f['shape']}}})" if f.get("shape") else ""), "to": _events_at(q)},
               {"text": "the unexplained ones", "to": _events_at(f"{q} and unexplained()")}]
        if f.get("change"):
            got.append({"text": "its draft" + (f" (round {f['round']})" if (f.get("round") or 0) > 1 else ""),
                        "to": item_at(str(f["change"]))})
        if f.get("state") == "waiting":
            got.append({"text": "it waits for you in the Inbox", "to": "/inbox"})
            got += [{"text": f"Open {n} in the workbench", "to": f"/?workbench={quote(str(n), safe='')}&proposal={quote(pid, safe='')}"}
                    for n in (f.get("drafts") or []) if pid]
        out.append(got)
        if f.get("why") or f.get("latest"):
            out.append([{"text": f"{f.get('state')}: {f.get('why') or f.get('latest')}"}])
    if k == FINDING:
        about = f.get("about")
        word = "A craft note" if f.get("level") == "craft" else "A note" if f.get("level") == "note" else "A finding"
        said = f"{word} about {about or 'the model'}" + (f" ({f['where']})" if f.get("where") else "") + (
            ": resolved, check no longer finds it" if state == "resolved" else
            ": its request dismissed by the owner" if state == "dismissed" else "")
        got = [{"text": said, "to": part_at(about) if isinstance(about, str) else None}]
        if f.get("request"):
            got.append({"text": "its modelling request", "to": item_at(str(f["request"]))})
        if f.get("event"):
            got.append({"text": "its residual's events", "to": _events_at(f"item == {_lit(about)}")})
        out.append(got)
        if f.get("says"):
            out.append([{"text": str(f["says"])}])
    return out


def belongs_to(r: dict, k: str | None, f: dict) -> list[dict] | None:
    """The owner-facing object a built-in bookkeeping item belongs to, as link pairs: a modelling request raised for a
    group of unexplained events is that group's (the one thing the owner watches), one for a finding that finding's."""
    if k != REQUEST:
        return None
    about = f.get("about")
    if f.get("source") == "events" and isinstance(about, str) and about.startswith("events:"):
        g = f.get("group") or {}
        g = g if isinstance(g, dict) else {}
        label = (f"{g.get('type') or '(no type)'}" + (f" from {g['source']}" if g.get("source") else "")
                 + (f" shaped {{{g['shape']}}}" if g.get("shape") else ""))
        to = f"{UNEXPLAINED}/{about[len('events:'):]}"
        return [{"text": f"This is the group {label}:"}, {"text": to, "to": item_at(to, UNEXPLAINED)}]
    if f.get("source") in ("check", "craft") and f.get("code"):
        to = f["finding"] if isinstance(f.get("finding"), str) else f"{FINDING}/{f['code']}@{about or 'model'}"
        what = "craft note" if f.get("source") == "craft" else "finding"
        return [{"text": f"This is work on the {what} {f['code']} about {about or 'the model'}:"},
                {"text": to, "to": item_at(to, FINDING)}]
    return None


def _session_made(a: Asker, i: str) -> list[dict] | None:
    """An AI session's changes to the model, as link pairs: those its run made (each ``ergostat.model-change.made``
    caused by the run its ``session.started`` was caused by: two keyed reads, never the record walked). Round 3: a
    session said what the AI did, and not the change it made."""
    if a.p is None:
        return None
    began = a.p.events.query(n=1, item=i, type="session.started")
    run = began[-1].get("causedby") if began else None
    if not run:
        return None
    made = [e for e in a.p.events.caused_by(run) if e.get("type") == "ergostat.model-change.made" and e.get("item")]
    if not made:
        return None
    out: list[dict] = [{"text": f"Its run made {len(made)} change{'s' if len(made) != 1 else ''} to the model:"}]
    for e in made[:MOST_EXAMPLES]:
        title = (e.get("data") or {}).get("title")
        cid = str(e["item"]).rpartition("/")[2]
        out.append({"text": f"{title} ({cid})" if title else str(e["item"]), "to": item_at(e["item"], "ergostat.model-change")})
    return out


def _diagrams(a: Asker, k: str | None, i: str) -> list[dict] | None:
    """Its path on the two diagrams, when its materialization is counted anywhere in the model (a stock, a flow or a block
    takes it: the model's footprint, never its record)."""
    from ..spec.footprint import kind_footprint
    fp = kind_footprint(a.spec, k) if k else None
    if not fp or not (fp.get("counted_in") or fp.get("taken_by")):
        return None
    return [{"text": "its path in System dynamics", "to": f"/diagrams?item={quote(i, safe='')}"},
            {"text": "in Blocks", "to": f"/diagrams?view=blocks&item={quote(i, safe='')}"}]


def _item_notes(a: Asker, k: str | None, rows: list[dict], names: list[str]) -> None:
    """The readings said beside an item (``NOTED``), on the rows read: its materialization, its notes, what it belongs to
    and its path on the diagrams."""
    fields = _fields_of(a, k, rows) if {"notes", "belongs to", "examples"} & set(names) else {}
    for r in rows[:MOST_ROWS]:
        i = str(r.get("id"))
        f = fields.get(i, {})
        if "materialization" in names:
            r["materialization"] = k
        if "notes" in names:
            r["notes"] = _notes(a, k, r, f) or None
        if "belongs to" in names:
            r["belongs to"] = belongs_to(r, k, f) or (_session_made(a, i) if k == "session" else None)
        if "on the diagrams" in names:
            r["on the diagrams"] = _diagrams(a, k, i)
        if "examples" in names:                     # (a group of unexplained events': its newest, whole, by id)
            xs = [str(e) for e in (f.get("examples") or [])][:MOST_EXAMPLES] if k == UNEXPLAINED and a.p is not None else []
            r["examples"] = [e for e in (a.p.events.get(x) for x in xs) if e] or None
    a.computed_reading(f"materialization.{k}" if k else "items", "notes")


def unmodelled(a: Asker, i: str, after) -> Rows:
    """``item I | items`` of an id no materialization reads: its one row all the same (its id; its events are on the record),
    each column a ``show`` after it names there (none but the readings said beside it: it is not in the model)."""
    names = list(NO_ROWS["items"])
    for x in after:
        if x.name in ("show", "sort"):
            names += [c[0] for c in x.args["columns"] if c[0] not in names]
        elif x.name not in ("where", "first"):
            break
    row = {n: None for n in names}
    row["id"] = i
    noted = [n for n in names if n in NOTED]
    if noted:
        _item_notes(a, None, [row], noted)
    return Rows("items", [ITEM_COMPUTED[n] if n in ITEM_COMPUTED else col(n, cls=COMPILED) for n in names], [row])


def own_fields(a: Asker, k: str | None, ids: list[str]) -> Rows:
    """``item I | items | fields``: one item's fields as one row (a document of them), its materialization's shown first in
    their order, then the rest by name; never a lease (ergostat's to keep). Each column says how its field folds
    (``note``: every event's rule, as the materialization writes it); a built-in's fields its materialization does not show are
    ergostat's bookkeeping (``apart``: drawn apart, folded). A value naming another item of the model is a link pair to
    it (in a map or a list too). From ``item_fields``, the item's row alone: no fields, no row."""
    if k is None or not ids:
        return Rows("fields", [], [], materialization=k)
    i = ids[0]
    got = a.sql("select field, value from item_fields where materialization = :materialization and id = :id",
                {"materialization": k, "id": i})
    fields = {str(f): _json(v) for f, v in (got[1] if got else []) if f not in ("lease", "state")}
    if not fields:
        return Rows("fields", [], [], materialization=k)
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    shown = [str(x) for x in (getattr(kind, "show", None) or ()) if str(x) in fields]
    # (its sections' fields first, each section's in its order; then its show:'s, then the rest in the model's order,
    #  then those it does not declare, by name)
    sections = {str(s): [str(f) for f in fs] for s, fs in (getattr(kind, "sections", None) or {}).items()}
    section_of = {f: s for s, fs in sections.items() for f in fs}
    declared_order = [str(f) for f in (getattr(kind, "declared", None) or {})]
    order = [*dict.fromkeys([*(f for fs in sections.values() for f in fs if f in fields), *shown,
                             *(f for f in declared_order if f in fields)]),
             *sorted(x for x in fields if x not in shown and x not in declared_order and x not in section_of)]
    built_in = k.startswith("ergostat.")
    profile = text_profile(a, k)
    lists = list_profile(a, k)
    keys = {str(x) for x in (getattr(kind, "key", None) or ())}
    process = process_fields(kind)
    every = ((getattr(kind, "events", None) or {}).get("*") or {}) if isinstance(getattr(kind, "events", None), dict) else {}
    fold = getattr(kind, "fold", None) or {}
    cols = []
    from ..spec.ir import own_type
    declared = item_fields(a.spec, k)[0]
    for f in order:
        ty = (declared.get(f) if declared.get(f) in ("time", "duration") and _number_or_text(fields[f]) else None) \
            or own_type(k, f, [fields[f]]) or _typed_of(fields[f])       # (a time as one: its type, said or ergostat's)
        c = col(f, ty, cls=COMPILED)
        rule = None if built_in else every.get(f) or fold.get(f)
        if rule:
            c["note"] = str(rule)
        if built_in and f not in shown:
            c["apart"] = "ergostat's bookkeeping"
        # (facts for its arrangement, C8 ``arrange: shape``: its text's typical length and words (a list's items) across the
        #  materialization, whether it is the key, whether it is the loop's bookkeeping, and its section)
        if f in profile:
            c["length"], c["words"] = profile[f]
        if f in lists:
            c["items"] = lists[f]
        if f in keys:
            c["key"] = True
        if f in process:
            c["about"] = "process"
        if f in section_of:                  # (its section, and where it is in the model's order of them: [section, field])
            c["section"] = section_of[f]
            c["section_at"] = [list(sections).index(section_of[f]), sections[section_of[f]].index(f)]
        cols.append(c)
    held = known_ids(a, _strings(list(fields.values())))
    known = (lambda v: v != i and held(v))
    targets = relation_targets(a.spec, k)
    return Rows("fields", cols, [{f: _linked(fields[f], known, to=targets.get(f)) for f in order}], materialization=k)


TEXT_PROFILE = (
    # (each text field's typical length and words, over the materialization's objects: maps and lists left out)
    "select field, median(length(value)), median(length(value) - length(replace(value, ' ', '')) + 1) "
    "from item_fields where materialization = :materialization and typeof(value) = 'text' "
    "and substr(value, 1, 1) not in ('{', '[') and value != '' group by field")


LIST_PROFILE = (
    # (each list field's typical number of items, over the materialization's objects)
    "select field, median(json_array_length(value)) from item_fields where materialization = :materialization "
    "and typeof(value) = 'text' and substr(value, 1, 1) = '[' and json_valid(value) group by field")


def text_profile(a: Asker, k: str) -> dict[str, tuple[float, float]]:
    """Each text field of ``k``: its value's typical (median) length in characters and in words, over every object
    that holds it (the item index's ``item_fields``, compiled SQL: never the record)."""
    got = a.sql(TEXT_PROFILE, {"materialization": k})
    return {str(f): (float(n or 0), float(w or 0)) for f, n, w in (got[1] if got else [])}


def list_profile(a: Asker, k: str) -> dict[str, float]:
    """Each list field of ``k``: its typical (median) number of items, over every object that holds it."""
    got = a.sql(LIST_PROFILE, {"materialization": k})
    return {str(f): float(n or 0) for f, n in (got[1] if got else [])}


PROCESS_FOLDS = ("add", "count")      # a counter folded from moves: what the loop keeps to run an item


def process_fields(kind) -> set[str]:
    """The fields of a materialization that are its loop's bookkeeping, not what the item is or says: those the model
    marks so (a field's ``about: process``, where the model has it), a counter folded from moves (``fold: add`` or
    ``count``), and a computed field that reads only those (inferred, invariant 11)."""
    declared = getattr(kind, "declared", None) or {}
    out = {f for f, d in declared.items()
           if str(getattr(d, "about", "") or "") == "process"
           or (not str(getattr(d, "about", "") or "") and str(getattr(d, "fold", "") or "") in PROCESS_FOLDS)}
    word = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
    for _ in range(4):                  # (read through another: until nothing moves)
        more = set()
        for f, d in declared.items():
            expr = str(getattr(d, "expr", "") or "")
            if f in out or not expr or str(getattr(d, "about", "") or ""):
                continue
            reads = {w for w in word.findall(expr) if w in declared and w != f}
            if reads and reads <= out:
                more.add(f)
        if not more:
            break
        out |= more
    return {str(f) for f in out}


ID_LIKE = re.compile(r"[^\s/]+/\S+")
KNOWN_MOST = 500          # the values a list's or an item's fields are looked up as objects, at most


def _strings(v, depth: int = 0) -> list[str]:
    if isinstance(v, str):
        return [v]
    if depth > 4:
        return []
    if isinstance(v, list):
        return [x for y in v for x in _strings(y, depth + 1)]
    if isinstance(v, dict):
        return [x for y in v.values() for x in _strings(y, depth + 1)]
    return []


def known_ids(a: Asker, values) -> "callable":
    """Whether a value names an object of the model: an id its materializations' id patterns tell (``ticket/12``), or one the
    item index holds (an object a materialization keys by its data's fields: ``user/70072``), looked up for these values
    alone (at most ``KNOWN_MOST``), never the materialization's every item."""
    from ..spec.items import materializations_of
    cand = list(dict.fromkeys(v for v in values if isinstance(v, str) and ID_LIKE.fullmatch(v)))[:KNOWN_MOST]
    by_pattern = {v for v in cand if materializations_of(a.spec, v)}
    rest = [v for v in cand if v not in by_pattern]
    held: set[str] = set()
    if rest:
        got = a.sql("select id from item_list where id in (" + ", ".join(f":kn{j}" for j in range(len(rest))) + ")",
                    {f"kn{j}": x for j, x in enumerate(rest)})
        held = {str(r[0]) for r in (got[1] if got else [])}
    ok = by_pattern | held
    return lambda v: isinstance(v, str) and v in ok


def _number_or_text(v) -> bool:
    return isinstance(v, (int, float, str)) and not isinstance(v, bool)


def _typed_of(v) -> str:
    return ("bool" if isinstance(v, bool) else "number" if isinstance(v, int | float) else "list" if isinstance(v, list)
            else "json" if isinstance(v, dict) else "text")


def _linked(v, known, depth: int = 0, to: str | None = None):
    """A value with each id of an item of the model in it a link pair to that item (a map's and a list's too, to a
    depth); ``to``: the materialization its ids name (a relation's field: its one target), its links' address."""
    if known(v):
        return {"text": v, "to": item_at(v, to)}
    if depth > 4:
        return v
    if isinstance(v, list):
        return [_linked(x, known, depth + 1, to) for x in v]
    if isinstance(v, dict):
        return {x: _linked(y, known, depth + 1, to) for x, y in v.items()}
    return v


def relation_targets(spec, k: str) -> dict[str, str]:
    """``k``'s fields that are a relation's (its own field, or the field its ``from:`` copies) naming one
    materialization: field → that materialization (a field naming items of two is left out: its links say neither)."""
    kind = (getattr(spec, "items", None) or {}).get(k)
    declared = getattr(kind, "declared", None) or {}
    out: dict[str, str] = {}
    for name, r in (getattr(kind, "relations", None) or {}).items():
        ts = [t for t in (getattr(r, "kinds", None) or ()) if t in (getattr(spec, "items", None) or {})]
        if getattr(r, "remote", "") or len(ts) != 1:
            continue
        out[name] = ts[0]
        expr = str(getattr(declared.get(name), "expr", "") or "").strip()
        if expr in declared and expr not in out:
            out[expr] = ts[0]
    return out


MOST_RUN_LOGS = 10                 # runs whose log files one answer reads, at most (a page's chosen run is one)


def run_log_file(a: Asker, block: str, named) -> Path | None:
    """The run log a run's object names (its ``log`` field, ``file:logs/runs/BLOCK/NAME``, as the engine wrote it:
    adopt.py ``_log``), under the state directory; None for any other path, or one gone (pruned past ``storage: logs:
    runs:``)."""
    rel = str(named or "").removeprefix("file:")
    head = f"logs/runs/{block}/"
    if not block or not rel.startswith(head) or "/" in rel[len(head):] or ".." in rel or not rel[len(head):]:
        return None
    f = Path(a.p.dir) / rel
    return f if f.is_file() and not f.is_symlink() else None


def _run_logs(a: Asker, rows: list[dict]) -> None:
    """Each run's ``log``: its run log's last ``LOG_LINES`` lines while the file is kept, read by the name its object
    holds (never the record), the absolute paths taken out; else its ``said`` (the end event's, as its object keeps
    it). Story 3's gap 7: one run's log, as a block's ``log`` reading reads its block's."""
    from ..spec.runitems import run_of
    from ..web import agent_spec
    from ..web.server import _tail
    gone = []
    for j, r in enumerate(rows):
        block = (run_of(str(r.get("id"))) or ("", ""))[0]
        f = run_log_file(a, block, r.get("log")) if j < MOST_RUN_LOGS else None
        lines = _tail(f, LOG_LINES) if f is not None else []
        r["log"] = "\n".join(agent_spec.plain(a.p, lines)) if lines else None
        if r["log"] is None:
            gone.append(r)
    if gone:
        got = a.sql("select id, value from item_fields where materialization = :k and field = 'said' and id in ("
                    + ", ".join(f":r{i}" for i in range(len(gone))) + ")", {"k": RUN, **{f"r{i}": x["id"] for i, x in enumerate(gone)}})
        said = {i: v for i, v in (got[1] if got else [])}
        for r in gone:
            r["log"] = said.get(r["id"]) or None
    a.computed_reading("materialization." + RUN, "log")


def _item_computed(a: Asker, k: str, rows: list[dict], names: list[str]) -> None:
    """The computed columns named, on the rows read: why (the first MOST_WHYS rows; the rest none, said in notes) and
    the completion estimate (one forecast for them all)."""
    if "name" in names:
        _names(a, k, rows)
    if "purpose" in names:
        said = getattr((getattr(a.spec, "items", None) or {}).get(k), "description", None) or None
        for r in rows:
            r["purpose"] = said
    if any(n in WORK for n in names):
        _work(a, rows)
    if any(n in NOTED for n in names):
        _item_notes(a, k, rows, [n for n in names if n in NOTED])
    whys = [n for n in names if n in ("waiting", "next", "why", "evidence")]
    eta = [n for n in names if n.startswith("expected")]
    if whys:
        for j, r in enumerate(rows):
            got: dict = {}
            w = _why_of(a, str(r["id"]), got) if j < MOST_WHYS else None
            root = (w or {}).get("root") or {}
            r["waiting"] = root.get("says") if w else None
            r["next"] = (f"{root.get('owner')} to {root.get('action')}" + (f": {root['command']}" if root.get("command")
                                                                          else "")) if w else None
            r["why"] = w.get("summary") if w else got.get("said")
            r["evidence"] = [_evidence(x, str(r["id"])) for x in (w.get("evidence") or [])][:6] if w else None
        if len(rows) > MOST_WHYS:
            a.note(f"why: said for the first {MOST_WHYS} items only")
        a.computed_reading(f"materialization.{k}", "why")
    if eta:
        est = None
        from ..spec.ir import SESSION
        if not a.past and a.p is not None and k != SESSION:   # (an AI session is not work that gets done: none)
            try:
                from ..web.eta_api import estimates
                est = estimates(a.p, a.model, None)
            except Exception as e:
                a.note(f"expected: cannot say ({type(e).__name__})")
        got = (est or {}).get("items") or {}
        for r in rows:
            x = got.get(str(r["id"])) or {}
            r["expected done"], r["expected by"] = x.get("p50"), x.get("p90")
            r["expected why"] = x.get("why") or x.get("said")
        a.computed_reading(f"materialization.{k}", "expected done")


def _work(a: Asker, rows: list[dict]) -> None:
    """``sessions n``, ``runs n`` and ``cost`` on each item's row (its first MOST_IDS): the sessions and runs related to
    it (related.work_of: the runs that took it, its own and its runs' sessions) counted, and their ``cost_usd`` summed
    (each by its id, ``item_fields``); none for an item with neither. A session reached through a run whose cost is
    counted is not summed again: its ``cost_usd`` is the total of its turns, and each turn is a run already counted
    (pilot B, 2026-12-06: one $0.27 turn showed as $0.54). Read through the links the index keeps, never the record."""
    from .related import follow, work_of
    for r in rows[:MOST_IDS]:
        got = work_of(a, [str(r["id"])])
        sess = [i for i, (_, via) in got.items() if via == "sessions"]
        runs = [i for i, (_, via) in got.items() if via == "runs"]
        r["sessions n"], r["runs n"] = len(sess), len(runs)
        costs = costs_of(a, sess + runs)
        paid = [i for i in runs if i in costs]
        if paid and sess:
            through, _ = follow(a, [(i, RUN) for i in paid], "sessions")
            for _, s, _ in through:
                costs.pop(s, None)
        r["cost"] = round(sum(costs.values()), 6) if costs else None


def costs_of(a: Asker, ids: list[str]) -> dict[str, float]:
    """Each of ``ids``' ``cost_usd`` (a session's or a run's, by its id: ``item_fields``)."""
    out: dict[str, float] = {}
    for j in range(0, len(ids), MOST_ROWS):
        part = ids[j:j + MOST_ROWS]
        params = {f"id{i}": x for i, x in enumerate(part)}
        got = a.sql("select id, value from item_fields where field = 'cost_usd' and id in ("
                    + ", ".join(f":id{i}" for i in range(len(part))) + ")", params)
        for i, v in (got[1] if got else []):
            try:
                out[i] = float(v)
            except (TypeError, ValueError):
                pass
    return out


def _quoted(n: str) -> str:
    return '"' + n.replace('"', '""') + '"'


def _typed(v, ty: str | None):
    """A field's value as SQLite gives it, as its declared type reads it: a list or a map from its JSON, a boolean
    from 1 or 0."""
    if v is None:
        return None
    if ty in ("list", "json") and isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    if ty == "bool" and isinstance(v, int):
        return bool(v)
    return v


def stays(a: Asker, k: str, ids: list[str]) -> Rows:
    ids = ids[:MOST_IDS]
    params = {"materialization": k, **{f"id{i}": x for i, x in enumerate(ids)}}
    inside = ", ".join(f":id{i}" for i in range(len(ids))) or "null"
    sql = (f'select id, state as lane, entered as start, "left" as "end" from item_spans '
           f"where materialization = :materialization and id in ({inside}) order by id, entered")
    return _sql_rows(a, "stays", sql, params, [col("id", role="link"), col("lane", role="lane"),
                                                col("start", "time", "start"), col("end", "time", "end")], k)


def moves(a: Asker, k: str) -> Rows:
    sql = ('select s.from_state as "from", s.to_state as "to", s.n as count, '
           '(select median(sp."left" - sp.entered) from item_spans sp where sp.materialization = :materialization '
           'and sp.state = s.from_state and sp."left" is not null and sp."left" >= :since) as "median time" '
           'from materialization_steps s where s.materialization = :materialization order by s.n desc')
    return _sql_rows(a, "moves", sql, {"materialization": k}, [col("from", role="dim"), col("to", role="dim"),
                                                           col("count", "number", "measure"),
                                                           col("median time", "duration", "measure", unit="s")], k)


def _ranges(blocks: list[str], column: str) -> tuple[str, dict]:
    params: dict = {}
    ors = []
    for i, b in enumerate(blocks):
        params.update(_range(b, i))
        ors.append(f"({column} >= :lo{i} and {column} < :hi{i})")
    return "(" + (" or ".join(ors) or "0") + ")", params          # (no block: none)


def _field(alias: str, name: str, proj: str = ":materialization") -> str:
    return f"(select f.value from item_fields f where f.materialization = {proj} and f.id = {alias}.id and f.field = '{name}')"


# a run's fields as the item index keeps them, and the column each is
RUN_FIELDS = {"outcome": "outcome", "cost_usd": "cost", "rung": "rung", "seconds": "took", "moved": "produced",
              "error": "error", "tokens": "tokens", "item": "item", "lease_end": "lease", "given_back": "given back",
              "cpu": "cpu", "memory": "memory", "said": "said", "cost": "cost known", "note": "note"}


def runs(a: Asker, blocks: list[str] | None, ids: list[str] | None = None) -> Rows:
    """The runs of ``blocks`` (``ids`` among them: a ``where id``); with no blocks (None), the runs ``ids`` names, up to
    MOST_ROWS (an item's runs: ``items | runs``). Each with its ``block`` (a lane), ``agent`` and ``rung``."""
    inside, params = _ranges(blocks, "l.id") if blocks is not None else ("1", {})
    if ids is not None:
        most = MOST_IDS if blocks is not None else MOST_ROWS
        params.update({f"id{i}": x for i, x in enumerate(ids[:most])})
        inside += " and l.id in (" + (", ".join(f":id{i}" for i in range(len(ids[:most]))) or "null") + ")"
    # (a run links its sessions when it ends; before that, or when it linked none, its session is the one its block
    #  started as it began (a session's role its block, engine.py), and its cost the session's when it says none)
    started = ("(select s.id from item_list s join item_fields r on r.materialization = s.materialization and r.id = s.id "
               "and r.field = 'role' where s.materialization = :sessions and l.id like 'ergostat.run/' || r.value || '/%' "
               "and s.first >= l.first - 5 and (l.state = 'running' or s.first <= l.last) order by s.first limit 1)")
    # (the runs first, then their fields in one query by id: each field a subquery of the item views made one query
    #  of 18 views, 90 ms to prepare on Story 1 for 9 runs; these two, under 10 ms)
    sql = (f"select l.id as id, l.first as started, case when l.state = 'running' then null else l.last end as ended, "
           f"coalesce((select group_concat(k.target) from item_links k where k.materialization = :materialization and k.id = l.id "
           f"and k.relation = 'sessions'), {started}) as session from item_list l where l.materialization = :materialization "
           f"and {inside} order by l.first desc limit {MOST_ROWS}")
    from ..spec.ir import SESSION
    cols = [col("id", role="link"), col("started", "time", "start"), col("ended", "time", "end"),
            col("outcome", role="dim"), col("cost", "number", "measure", unit="usd"), col("session"),
            col("rung", role="dim"), col("took", "duration", unit="s"), col("produced"), col("error"),
            col("tokens", "number"), col("item", role="link"), col("lease", role="dim"),
            col("given back"), col("cpu", "duration", unit="s"), col("memory", "number", unit="MB"),
            col("said"), col("cost known"), col("note")]
    got = _sql_rows(a, "runs", sql, {"materialization": RUN, "sessions": SESSION, **params},
                    [col("id"), col("started"), col("ended"), col("session")], RUN)
    fields = {f: None for f in RUN_FIELDS.values()}
    if got.rows or a.dry:
        ids = [r["id"] for r in got.rows] or [""]
        bound = {f"r{i}": x for i, x in enumerate(ids)}
        names = ", ".join(f":r{i}" for i in range(len(ids)))
        sessions = sorted({str(r["session"]) for r in got.rows if r.get("session")}) or [""]
        sbound = {f"s{i}": x for i, x in enumerate(sessions)}
        fs = a.sql(f"select f.id, f.field, f.value from item_fields f where f.materialization = :materialization and f.field in "
                   f"({', '.join(repr(k) for k in RUN_FIELDS)}) and f.id in ({names})", {"materialization": RUN, **bound})
        cs = a.sql(f"select f.id, f.value from item_fields f where f.materialization = :sessions and f.field = 'cost_usd' "
                   f"and f.id in ({', '.join(f':s{i}' for i in range(len(sessions)))})", {"sessions": SESSION, **sbound})
        by: dict = {}
        for id_, f, v in (fs[1] if fs else []):
            by.setdefault(id_, {})[RUN_FIELDS[f]] = v
        cost = {id_: v for id_, v in (cs[1] if cs else [])}
        for r in got.rows:
            own = by.get(r["id"], {})
            r.update({**fields, **own})
            if r.get("cost") is None:                # (the session's cost when the run says none)
                r["cost"] = cost.get(r["session"])
    trace = _trace_fields(a, RUN, [r["id"] for r in got.rows])
    got = Rows("runs", cols, [{c["name"]: r.get(c["name"]) for c in cols} for r in got.rows], materialization=RUN)
    from ..spec import traces
    from ..spec.runitems import run_of
    for r in got.rows:
        r["block"] = (run_of(r["id"]) or ("", ""))[0]
        r["agent"] = getattr((getattr(a.spec, "blocks", None) or {}).get(r["block"]), "agent", None) or None
        if not r.get("rung"):                        # (the rung its start wrote; else its agent's in the model now)
            r["rung"] = getattr(a.model.agents.get(r["block"]), "kind", None)
        for k in ("cost", "took", "tokens", "cpu", "memory"):
            if isinstance(r.get(k), str):
                try:
                    r[k] = float(r[k])
                except ValueError:
                    r[k] = None
        priced = r.get("cost known")                   # (est.: from tokens, by a price table; none when reported)
        r["cost known"] = "est." if priced and priced != "reported" else None
        r["memory"] = _mb(r.get("memory"))
        r["woke"] = traces.woke_words(trace.get(r["id"], {}).get("woke"))     # its trace's parts, a line each
        r["did"] = traces.did_words(trace.get(r["id"], {}).get("did"), r.get("said"))
        r["said"] = traces.last_line(r.get("said"))      # (its last line, read for its words: the rest on the run's page)
    asked = _asked(a, [x["id"] for x in got.rows])
    from ..assist import RUNG_WORDS
    for r in got.rows:
        r["asked"] = asked.get(r["id"], [])
        # (who ran it, in words: its block, its rung and its agent, invariant 4; a lane of the runs that touched an item)
        rung = RUNG_WORDS.get(str(r.get("rung") or ""), r.get("rung") or "rung not known")
        r["who"] = f"{r['block']} ({rung}" + (f" {r['agent']}" if r.get("agent") and r["agent"] != r["block"] else "") + ")"
        r["failed"] = r.get("outcome") in FAILED_OUTCOMES     # (Spans' emphasis: a failed run in full ink)
    got.columns.insert(1, col("block", role="lane", cls=COMPUTED))
    got.columns[4:4] = [col("woke", cls=COMPUTED), col("did", cls=COMPUTED)]
    got.columns.insert(2, col("agent", role="dim", cls=COMPUTED))
    got.columns.append(col("asked", "list", cls=COMPUTED))
    got.columns.append(col("who", role="lane", cls=COMPUTED))
    got.columns.append(col("failed", "bool", cls=COMPUTED))
    if len(got.rows) >= MOST_ROWS:                   # (more than were read: how many, from the item index's count)
        c = a.sql(f"select count(*) from item_list l where l.materialization = :materialization and {inside}",
                  {"materialization": RUN, **params})
        if c and c[1]:
            got.doc = {**(got.doc if isinstance(got.doc, dict) else {}), "total": int(c[1][0][0])}
    return got


def _trace_fields(a: Asker, k: str, ids: list[str], names=("woke", "did", "produced")) -> dict[str, dict]:
    """The trace's fields (spec/traces.py) of these runs or episodes, from the item index by id: one query."""
    ids = [i for i in ids if i][:MOST_ROWS]
    if not ids or a.dry:
        return {}
    bound = {f"t{i}": x for i, x in enumerate(ids)}
    got = a.sql(f"select f.id, f.field, f.value from item_fields f where f.materialization = :k and f.field in "
                f"({', '.join(repr(n) for n in names)}) and f.id in ({', '.join(f':t{i}' for i in range(len(ids)))})",
                {"k": k, **bound})
    out: dict[str, dict] = {}
    for i, f, v in (got[1] if got else []):
        out.setdefault(i, {})[f] = v
    return out


EPISODE = "ergostat.episode"
EPISODE_FIELDS = {"kind": "kind", "why": "why", "value": "value", "was": "was", "rung": "rung"}


def episodes(a: Asker, blocks: list[str], ids: list[str] | None = None) -> Rows:
    """A continuous block's history (spec/episodeitems.py): its episodes, newest first, each with when it began and
    ended (the next one's start; none for the one it is in now: ``now``), what happened (``kind``: switched on,
    stepped, restarted ...), why, its value and the one before, and its trace's parts in a line (``woke``, ``did``,
    ``produced``). Each block's newest the item index keeps (``episodeitems.KEPT``), from its id range: never the
    record."""
    from ..spec import traces
    from ..spec.episodeitems import episode_of
    inside, params = _ranges(blocks, "l.id")
    params = {k: (v.replace(RUN + "/", EPISODE + "/", 1) if isinstance(v, str) else v) for k, v in params.items()}
    if ids is not None:
        params.update({f"id{i}": x for i, x in enumerate(ids[:MOST_IDS])})
        inside += " and l.id in (" + (", ".join(f":id{i}" for i in range(len(ids[:MOST_IDS]))) or "null") + ")"
    cols = [col("id", role="link"), col("block", role="lane", cls=COMPUTED), col("started", "time", "start"),
            col("ended", "time", "end", COMPUTED), col("kind", role="dim"), col("why"), col("woke", cls=COMPUTED),
            col("did", cls=COMPUTED), col("produced", cls=COMPUTED), col("value", "number"), col("was", "number"),
            col("rung", role="dim"), col("failed", "bool", cls=COMPUTED)]
    got = _sql_rows(a, "episodes", f"select l.id as id, l.first as started from item_list l where l.materialization = "
                    f":materialization and {inside} order by l.first desc limit {MOST_ROWS}", {"materialization": EPISODE, **params},
                    [col("id"), col("started")], EPISODE)
    ids_ = [r["id"] for r in got.rows]
    fs = _trace_fields(a, EPISODE, ids_, tuple(EPISODE_FIELDS) + ("woke", "did", "produced"))
    last: dict[str, float] = {}
    rows = []
    for r in got.rows:                                   # (newest first: each ends where its block's next began)
        b = (episode_of(r["id"]) or ("", ""))[0]
        f = fs.get(r["id"], {})
        row = {"id": r["id"], "block": b, "started": r["started"], "ended": last.get(b),
               **{c: f.get(k) for k, c in EPISODE_FIELDS.items()},
               "woke": traces.woke_words(f.get("woke")), "did": traces.did_words(f.get("did")),
               "produced": traces.produced_words(f.get("produced"))}
        for k in ("value", "was"):
            try:
                row[k] = float(row[k]) if row[k] not in (None, "") else None
            except (TypeError, ValueError):
                row[k] = None
        row["failed"] = row["kind"] in ("given up", "restarted")
        last[b] = r["started"]
        rows.append(row)
    a.computed_reading("materialization." + EPISODE, "ended")
    return Rows("episodes", cols, rows, materialization=EPISODE)


FAILED_OUTCOMES = ("failed", "timed-out")
MADE_RUNS = 200           # each block's newest runs read for what they made (the item index keeps 200: runitems.KEPT)
MADE_HOPS = 4             # through events about no item, as the process map's caused edges follow them (SPEC §4227)
MADE_LOOKS = 2000         # lookups of what an event caused, in all (each one indexed: the record's causedby index)
RUN_ENDS = ("agent.started", "agent.ran", "agent.failed", "agent.refused")   # (never followed: another run, or its end)
TITLED = ("title", "name", "question", "summary")   # an item's words, the first of its fields it has
ABOUT = ("question", "summary", "description")      # what it is about in its own words (a question's), beside its title


def made(a: Asker, blocks: list[str]) -> Rows:
    """What the blocks' runs made: a row per item an event of one of their runs landed on (the run's ``causedby``,
    followed through events about no item, ``MADE_HOPS`` at most, as the process map's caused edges are), newest first.
    The runs are each block's newest ``MADE_RUNS`` in the item index; each is followed by what it caused, one indexed
    lookup each (the record's causedby index, never a scan), ``MADE_LOOKS`` in all. A run's start and end are never
    followed (another block's run it started made its own). Columns: ``materialization``, ``item`` (its link), ``name``,
    ``name`` (its materialization's ``name:``, else its name field), ``title`` (its first of ``TITLED``), ``about`` (its
    other words: its title when it has a name, else its first of ``ABOUT`` when not its title), ``state``, ``events`` (how many of its runs' events), ``first`` and ``last``
    (of them), ``run`` (the latest run that made it: its link), ``block`` and ``n`` (1: ``show materialization, n | as
    pivot`` counts them)."""
    from ..spec.runitems import run_of
    inside, params = _ranges(blocks, "l.id")
    until = a.until if a.past else None
    sql = (f"select l.id, l.first from item_list l where l.materialization = :materialization and {inside} "
           + ("and l.first <= :until " if until is not None else "") + f"order by l.first desc limit {MADE_RUNS * max(1, len(blocks))}")
    got = a.sql(sql, {"materialization": RUN, **params})
    runs = [(str(r[0]), (run_of(str(r[0])) or ("", ""))[1]) for r in (got[1] if got else [])]
    ev = a.p.events
    on: dict[str, dict] = {}                          # item: {events, first, last, run, block}
    looks, cut = 0, False
    for rid, run in runs:
        if not run:
            continue
        block = (run_of(rid) or ("", ""))[0]
        ask, seen = [run], {run}
        for _ in range(MADE_HOPS):
            nxt = []
            for cid in ask:
                if looks >= MADE_LOOKS:
                    cut = True
                    break
                looks += 1
                for e in ev.caused_by(cid):
                    if until is not None and e["time"] > until:
                        continue
                    it = e.get("item")
                    if isinstance(it, str) and "/" in it and not it.startswith(RUN + "/"):
                        x = on.setdefault(it, {"events": 0, "first": e["time"], "last": e["time"], "run": rid,
                                               "block": block, "at": 0.0})
                        x["events"] += 1
                        x["first"], x["last"] = min(x["first"], e["time"]), max(x["last"], e["time"])
                        if e["time"] >= x["at"]:
                            x["run"], x["block"], x["at"] = rid, block, e["time"]
                    elif e.get("type") not in RUN_ENDS and e["id"] not in seen:
                        seen.add(e["id"])
                        nxt.append(e["id"])          # (about no item: what it caused, the next step)
            ask = nxt
            if not ask or cut:
                break
        if cut:
            break
    if cut:
        a.note(f"made: the first {MADE_LOOKS} lookups of what the runs caused (the newest runs first)")
    ids = sorted(on, key=lambda i: -on[i]["last"])[:MOST_ROWS]
    rows: list[dict] = []
    for j in range(0, len(ids), 400):
        part = ids[j:j + 400]
        ps = {f"m{k}": x for k, x in enumerate(part)}
        inside = ", ".join(f":m{k}" for k in range(len(part)))
        names = ", ".join(f"'{t}'" for t in dict.fromkeys((*TITLED, *ABOUT)))
        got = a.sql(f"select l.materialization, l.id, l.state, f.field, f.value from item_list l left join item_fields f "
                    f"on f.materialization = l.materialization and f.id = l.id and f.field in ({names}) "
                    f"where l.id in ({inside})", ps)
        by: dict[tuple, dict] = {}
        for k, i, state, fld, val in (got[1] if got else []):
            r = by.setdefault((k, i), {"materialization": k, "item": i, "state": state, "fields": {}})
            if fld and val not in (None, ""):
                r["fields"][fld] = val
        found = {i for _, i in by}
        for (k, i), r in by.items():
            f = r.pop("fields")
            title = next((str(f[t]) for t in TITLED if f.get(t)), None)
            about = next((str(f[t]) for t in ABOUT if f.get(t)), None)
            rows.append({**r, "name": f.get("name"), "title": title, "about": about if about != title else None})
        rows += [{"materialization": None, "item": i, "state": None, "name": None, "title": None, "about": None} for i in part
                 if i not in found]                  # (an item no materialization holds: still what it made)
    for k in {r["materialization"] for r in rows if r["materialization"] and names_by(a.spec, r["materialization"])}:
        named = [{"id": r["item"]} for r in rows if r["materialization"] == k]   # (its name: name: over its fields, _names)
        _names(a, k, named)
        said = {x["id"]: x["name"] for x in named if x.get("name")}
        for r in rows:
            if r["materialization"] == k and r["item"] in said:   # (named: its title is its other words, a draft's)
                r["name"] = said[r["item"]]
                r["about"] = r["title"] if r["title"] and r["title"] != r["name"] else None
    for r in rows:
        x = on[r["item"]]
        r.update(events=x["events"], first=x["first"], last=x["last"], run=x["run"], block=x["block"], n=1)
    rows.sort(key=lambda r: -(r["last"] or 0))
    cols = [col("materialization", role="dim"), col("item", role="link"), col("name"), col("title"), col("about"),
            col("state", role="dim"), col("events", "number", "measure", cls=COMPUTED),
            col("first", "time", "start", cls=COMPUTED), col("last", "time", "end", cls=COMPUTED),
            col("run", role="link", cls=COMPUTED), col("block", role="lane", cls=COMPUTED),
            col("n", "number", "measure", cls=COMPUTED)]
    a.computed_reading("made", "events")
    return Rows("made", cols, rows)


COMPARED_MOST = 200       # a role's newest comparisons read (its own ladder events, by its item: never a scan)


def _differed(dec_ok, effects: dict | None, inc: dict, cand: dict) -> str:
    """What differed between the two, in words: "decision billing → support; queue billing → support"."""
    from ..ladder import core
    out = []
    ef = effects or {}
    if ef.get("decision") is False or (not ef and not core.agree(cand or {}, inc or {})):
        a, b = (inc or {}).get("verdict"), (cand or {}).get("verdict")
        out.append(f"decision {a or 'none'} → {b or 'none'}" if a != b else "what it commands")
    for d in ef.get("differ") or []:
        if d.get("field") is None:
            out.append(f"{d.get('item')}: the incumbent {d.get('incumbent')}, the candidate {d.get('candidate')}")
        else:
            out.append(f"{d['field']} {d.get('incumbent')} → {d.get('candidate')}")
    if ef.get("drafts") and ef["drafts"][0] < ef["drafts"][1]:
        out.append(f"drafts {ef['drafts'][0]} of {ef['drafts'][1]}")
    if ef.get("actions") is False:
        out.append("actions")
    return "; ".join(out) if out else ("" if dec_ok else "what it made")


def compared(a: Asker, blocks: list[str]) -> Rows:
    """The role's comparisons on its move down the ladder (``ladder.compared``, paired with the candidate's
    ``ladder.decided`` about the same item): a row each, newest first, the newest ``COMPARED_MOST`` of each role. A
    block's own, or, for a role's candidate, the role's it shadows. Read from the role's own events by its item
    (``ergostat.ladder/ROLE``), never a scan. Columns: ``time``, ``item`` (what it was about: its link), ``incumbent``
    and ``candidate`` (what each did, in words), ``agreed`` (agreed or disagreed), ``differed`` (the fields that
    differed: phase 1's comparison per item and field), ``incumbent run`` and ``candidate run`` (their links), ``role``,
    ``by`` (the candidate), ``phase``."""
    from ..ladder import core
    spec = a.spec
    roles: list[str] = []
    for name in blocks:
        roles.append(name)
        roles += [r for r, b in (spec.blocks.items() if spec is not None else ())
                  if getattr(b, "moving", None) is not None and b.moving.to == name]
    until = a.until if a.past else None
    rows: list[dict] = []
    for role in dict.fromkeys(roles):
        item = core.item_of(role)
        comps = a.p.events.query(n=COMPARED_MOST, item=item, type="ladder.compared", until=until)
        if not comps:
            continue
        decs = a.p.events.query(n=2 * COMPARED_MOST, item=item, type="ladder.decided", until=until)
        by_about: dict[str, list[dict]] = {}
        for d in decs:
            by_about.setdefault(str((d.get("data") or {}).get("about")), []).append(d)
        for c in comps:
            x = c.get("data") or {}
            about = str(x.get("about") or "")
            dec = next((d for d in reversed(by_about.get(about, [])) if d["time"] <= c["time"]), None)
            dd = (dec or {}).get("data") or {}
            inc = (x.get("incumbent") or {}).get("decision") or {}
            cand = dd.get("decision") or {}
            ok = bool(x.get("agree"))
            inc_by = (x.get("incumbent") or {}).get("by") or role
            run, own = dd.get("run"), dd.get("own_run")
            if about.startswith("run/"):                 # (said before a run was about the item it made: that item)
                from ..ladder.engine import about_of
                about = about_of({}, about[4:], {"events": [{"item": d.get("item")} for d in (x.get("effects") or {})
                                                            .get("differ") or []] or cand.get("events") or []})
            rows.append({"time": c["time"], "item": about or None, "incumbent": core.said(inc),
                         "candidate": core.said(cand) if dec else None, "agreed": "agreed" if ok else "disagreed",
                         "differed": _differed(ok, x.get("effects"), inc, cand) or None,
                         "incumbent run": f"{RUN}/{inc_by}/{run}" if run and inc_by != "person" else None,
                         "candidate run": f"{RUN}/{dd.get('by')}/{own}" if own and dd.get("by") else None,
                         "role": role, "by": dd.get("by"), "phase": dd.get("phase")})
    rows.sort(key=lambda r: -r["time"])
    cols = [col("time", "time", "end"), col("item", role="link"), col("incumbent"), col("candidate"),
            col("agreed", role="dim"), col("differed"), col("incumbent run", role="link"),
            col("candidate run", role="link"), col("role", role="dim"), col("by", role="dim"), col("phase", role="dim")]
    return Rows("compared", cols, rows[:MOST_ROWS])


def _asked(a: Asker, ids: list[str]) -> dict[str, list[str]]:
    """The outward actions each run asked for (the gated actions its block asked while it ran: the item index's action
    records, by the run's start), each as ``action (state)``."""
    if not ids:
        return {}
    from ..actions import record as acts
    from ..spec.runitems import run_of
    by = {r: i for i in ids if (r := (run_of(i) or ("", ""))[1])}
    out: dict[str, list[str]] = {}
    try:
        stored = acts.stored(a.p, until=a.until if a.past else None)
    except Exception as e:                           # (never the answer's undoing)
        a.note(f"asked: the actions could not be read ({type(e).__name__})")
        return {}
    a.computed_reading("runs", "asked")
    for x in sorted(stored.values(), key=lambda x: x.get("time") or 0):
        if x.get("run") in by:
            out.setdefault(by[x["run"]], []).append(f"{x.get('action') or x.get('id')} ({x.get('state')})")
    return out


def sessions(a: Asker, blocks: list[str] | None, ids: list[str] | None = None) -> Rows:
    """The sessions the blocks' runs started; ``blocks`` None (the whole model selected): every session, a person's
    own as well as a run's. A run links its sessions when it ends, so a running run's session is found by its role:
    the block that started it (engine.py keeps a block's session as role BLOCK)."""
    from ..spec.ir import SESSION
    inside, params = _ranges(blocks, "k.id") if blocks is not None else ("", {})
    own = ""
    if ids is not None:
        params.update({f"id{i}": x for i, x in enumerate(ids[:MOST_IDS])})
        own = " and s.id in (" + (", ".join(f":id{i}" for i in range(len(ids[:MOST_IDS]))) or "null") + ")"
    theirs = ""
    if blocks is not None:
        from ..resident import home                  # (a block a resident agent fills: its session's role is the agent)
        named = list(dict.fromkeys([*blocks, *(home(a.spec.blocks[b]) for b in blocks
                                               if a.spec is not None and b in a.spec.blocks)]))
        params.update({f"role{i}": b for i, b in enumerate(named)})
        roles = ", ".join(f":role{i}" for i in range(len(named))) or "null"
        theirs = (" and (s.id in (select k.target from item_links k where k.materialization = :materialization and k.relation = "
                  f"'sessions' and {inside}) or s.id in (select f.id from item_fields f where f.materialization = :sessions "
                  f"and f.field in ('role', 'block') and f.value in ({roles})))")
    sql = (f"select s.id as id, s.first as started, s.last - s.first as took, {_field('s', 'turns', ':sessions')} as turns, "
           f"{_field('s', 'tokens_in', ':sessions')} as tokens, {_field('s', 'cost_usd', ':sessions')} as cost, "
           f"s.state as state, {_field('s', 'key', ':sessions')} as key, {_field('s', 'slot', ':sessions')} as slot, "
           f"{_field('s', 'holds', ':sessions')} as holds, {_field('s', 'context', ':sessions')} as context, "
           f"{_field('s', 'last_turn', ':sessions')} as last_turn, {_field('s', 'model', ':sessions')} as model "
           f"from item_list s where s.materialization = :sessions{own}{theirs} order by s.first desc limit 200")
    got = _sql_rows(a, "sessions", sql, {"materialization": RUN, "sessions": SESSION, **params},
                    [col("id", role="link"), col("started", "time"), col("took", "duration", unit="s"),
                     col("turns", "number"), col("tokens", "number"), col("cost", "number", unit="usd"),
                     # (a resident's session of many: its state, key, what it holds, its context, its last turn)
                     col("state"), col("key"), col("slot"), col("holds"), col("context", "number"),
                     col("last turn", "time"), col("model")], SESSION)
    for r in got.rows:
        h = _json(r.get("holds"))
        r["holds"] = ", ".join(map(str, h)) if isinstance(h, list) else (h or None)
        for k in ("turns", "tokens", "context"):
            if isinstance(r.get(k), str):
                try:
                    r[k] = float(r[k])
                except ValueError:
                    pass
    return got


TURNS_COLUMNS = (("key", "text"), ("session", "text"), ("run", "text"), ("started", "time"), ("ended", "time"),
                 ("items", "text"), ("cost", "number"), ("waited", "duration"), ("error", "text"))


def turns(a: Asker, names: list[str]) -> Rows:
    """``turns``: each turn of the resident blocks selected (a resident of many sessions: a row per session's turn),
    newest last: ``key`` (the session's name for its key: login, login-2), ``session`` (its item), ``run``,
    ``started``, ``ended``, ``items`` (what it was given), ``cost``, ``waited`` (seconds from the oldest news in its
    batch to its turn's start), ``error``; from ``ergostat.resident.turn`` and ``.turned`` (computed)."""
    from ..resident import TURN, TURNED, home, item_of
    cols = [col("key", cls=COMPUTED), col("session", role="link", cls=COMPUTED), col("run", cls=COMPUTED),
            col("started", "time", cls=COMPUTED), col("ended", "time", cls=COMPUTED), col("items", cls=COMPUTED),
            col("cost", "number", cls=COMPUTED, unit="usd"), col("waited", "duration", cls=COMPUTED, unit="s"),
            col("error", cls=COMPUTED), col("block", cls=COMPUTED)]
    rows: list[dict] = []
    for n in names:
        b = a.spec.blocks.get(n)
        if b is None or getattr(b, "resident", None) is None:
            continue
        a.computed_reading(f"block.{n}", "turns")
        evs = a.p.events.query(n=MOST_ROWS * 2, item=item_of(home(b)), type=f"{TURN},{TURNED}",
                               **({"until": a.until} if a.past else {}))
        open_: dict[tuple, dict] = {}
        for e in sorted(evs, key=lambda e: e.get("seq") or 0):
            d = e.get("data") or {}
            if home(b) != n:                         # a session its agent shares: the turns it took for this block,
                mine = (d.get("blocks") or {}).get(n)    # with this block's share of what it was given and spent
                if not isinstance(mine, dict) or not (mine.get("run") or mine.get("items")):
                    continue                         # (not woken and given nothing: no share of that turn)
                d = {**d, "run": mine.get("run") or d.get("run"), "items": mine.get("items"),
                     **({"cost_usd": mine.get("cost_usd")} if e["type"] == TURNED else {})}
            k = (d.get("run"), d.get("session"))
            if e["type"] == TURN:
                open_[k] = {"key": d.get("key") or "", "session": d.get("session"), "run": d.get("run"),
                            "started": d.get("started") or e["time"], "ended": None,
                            "items": ", ".join(d.get("items") or []) if isinstance(d.get("items"), list) else None,
                            "cost": None, "waited": d.get("waited"), "error": None, "block": n}
            else:
                r = open_.pop(k, None) or {"key": d.get("key") or "", "session": d.get("session"), "run": d.get("run"),
                                          "started": d.get("started") or e["time"], "items": None, "block": n,
                                          "waited": d.get("waited")}
                err = d.get("error")
                r.update({"ended": d.get("ended") or e["time"], "cost": d.get("cost_usd"),
                          "error": err if isinstance(err, str) else ("error" if err is True else None)})
                rows.append(r)
        rows += list(open_.values())                 # (a turn under way: no end yet)
    rows.sort(key=lambda r: r.get("started") or 0)
    return Rows("turns", cols, rows[-MOST_ROWS:])


EVENT_PROPS = {"type": "type", "source": "source", "item": "key", "key": "key"}


def event_terms(cond) -> str | None:
    """A ``where`` after ``events`` as the events language says it, so the record's index answers it; None when it
    holds a test the language has no word for (then it is held against the rows read)."""
    if cond.op in ("and", "or"):
        parts = [event_terms(c) for c in cond.args]
        return None if None in parts else "(" + f" {cond.op} ".join(parts) + ")"
    if cond.op == "not":
        inner = event_terms(cond.args[0])
        return None if inner is None else f"not ({inner})"
    if cond.op == "test":
        return "unexplained()" if cond.prop == "unexplained" else None
    if cond.op == "cmp" and cond.prop in EVENT_PROPS and cond.value[1].kind != "var" and cond.value[0] in ("=", "!=", "~"):
        op, v = cond.value
        path = EVENT_PROPS[cond.prop]
        return f"glob({path}, {text(v.text)})" if op == "~" else f"{path} {'==' if op == '=' else '!='} {text(v.text)}"
    return None


def events(a: Asker, about: list[tuple[str, str]], terms: list[str], n: int, whole: bool = False,
           offset: int = 0) -> Rows:
    """``about``: (kind, name) of blocks (as sources), items and sessions (by their key); ``whole``: whenever they were
    recorded (a session's, read whole), not only the window's; one item's: its history, from its start to the window's
    end. ``offset``: past the newest so many (a log's page further back)."""
    ors = []
    for kind, name in about:
        if kind == "block":
            ors.append(f"source == {text(name)} or source.startswith({text(name + '/')}) or key == {text(name)}")
        elif kind == "expr":                         # (an expression of the events language: a materialization's query)
            ors.append(name)
        else:
            ors.append(f"key == {text(name)}")
    if not ors:
        raise QueryError("events follows blocks, items or sessions: select them first")
    cols = [col("time", "time"), col("type", role="dim"), col("item"), col("source"), col("data", "json")]
    keys = ("seq", "id", "time", "type", "item", "source", "causedby", "data")
    if len(about) == 1 and about[0][0] == "item" and not whole and \
            (got := a.history(about[0][1], terms, n, offset)) is not None:
        # one item's history: the events its materialization folds into it, from its start to the window's end (a goal's,
        # an agent's and a run's derived ones too), each with what it made of it (its kind, move and field changes:
        # the log's ``changes``), the item folded once, never the record; its transcript's lines left out and its
        # roll-up said
        evs = [{**{k: e.get(k) for k in keys}, **{k: e.get(k) for k in ("kind", "move", "changes", "refused")}}
               for e in got["events"]]
        cols += [col("kind", cls=COMPUTED), col("move", "json", cls=COMPUTED), col("changes", "json", cls=COMPUTED)]
        return Rows("events", cols, [{**e, "unexplained": None} for e in evs], log=evs,
                    doc={"total": got["total"], "offset": got["offset"], "how": "its materialization's events of it",
                         **{k: got[k] for k in ("transcript_events", "rollup") if k in got}})
    q = " and ".join([f"({' or '.join(ors)})", *terms])
    got = a.events(q, n, whole, offset=offset) or {"events": [], "total": 0}
    evs = [{k: e.get(k) for k in keys} for e in got["events"]]
    rows = [{**e, "unexplained": None} for e in evs]
    return Rows("events", cols, rows, log=evs, doc={"total": got.get("total"), "offset": got.get("offset") or 0,
                                                    "how": "from the record's index"})


def session_materialization(spec, k: str | None) -> bool:
    """Whether ``k``'s items are AI sessions: the built-in ``session``, or a materialization showing a field as a Claude Code
    transcript (``formats: {transcript: claude-session}``)."""
    from ..spec.ir import SESSION
    kind = (getattr(spec, "items", None) or {}).get(k) if k else None
    return k == SESSION or "claude-session" in ((getattr(kind, "formats", None) or {}).values())


LOG_KEYS = ("seq", "id", "time", "type", "item", "source", "causedby", "data")


def _session_rows(a: Asker, rows: list[dict]) -> list[dict]:
    """A session each, folded into one row of a work log (``row: session``): when it began, its role, model, state,
    turns, tokens in and out, cost and how long, from its row and its fields in the item index (never its lines)."""
    ids = [str(r["id"]) for r in rows]
    if not ids:
        return []
    listed = _listed_rows(a, ids)
    fields: dict[str, dict] = {}
    for j in range(0, len(ids), MOST_ROWS):
        part = ids[j:j + MOST_ROWS]
        params = {f"sid{i}": x for i, x in enumerate(part)}
        got = a.sql("select id, field, value from item_fields where field in ('role', 'model', 'turns', 'tokens_in', "
                    "'tokens_out', 'cost_usd', 'seconds') and id in (" + ", ".join(f":sid{i}" for i in range(len(part)))
                    + ")", params)
        for i, f, v in (got[1] if got else []):
            fields.setdefault(i, {})[f] = v
    out = []
    for r in rows:
        i = str(r["id"])
        x, f = listed.get(i) or {}, fields.get(i, {})
        if x.get("first") is None:
            continue
        took = f.get("seconds") if isinstance(f.get("seconds"), (int, float)) else \
            (x["last"] - x["first"]) if x.get("last") is not None else None
        data = {"state": x.get("state"), "role": f.get("role"), "model": f.get("model"), "turns": f.get("turns"),
                "tokens_in": f.get("tokens_in"), "tokens_out": f.get("tokens_out"), "cost_usd": f.get("cost_usd"),
                "seconds": took, "running": x.get("state") == "running"}
        out.append({"seq": None, "id": f"session:{i}", "time": x["first"], "type": "session", "item": i,
                    "source": f.get("role"), "causedby": None, "data": data, "row": "session",
                    "via": r.get("via"), "from": r.get("from"), "materialization": r.get("materialization")})
    return out


def _run_rows(a: Asker, rows: list[dict]) -> list[dict]:
    """A run each, as one row of a work log (``row: run``): when it began, its block and rung, how it ended, how long,
    cost and its last line said; its two events read by its id (runitems.events_of: its start and what it caused),
    so a run past the cap on its block's runs is read as one kept."""
    from ..spec.runitems import events_of, run_of
    out = []
    for r in rows:
        i = str(r["id"])
        evs = events_of(a.p.events, i, until=a.until if a.past else None) if a.p is not None else []
        if not evs:
            continue
        d: dict = {}
        for e in evs:
            d.update(e.get("data") or {})
        block = d.get("block") or (run_of(i) or ("", ""))[0]
        rung = d.get("rung") or getattr((getattr(a.model, "agents", None) or {}).get(block), "kind", None)
        from ..spec.traces import last_line
        data = {"block": block, "rung": rung, "outcome": d.get("outcome"), "seconds": d.get("seconds"),
                "cost_usd": d.get("cost_usd"), "said": last_line(d.get("said")), "error": d.get("error"),
                "trigger": d.get("trigger"), "ended": d.get("ended"), "running": d.get("outcome") == "running"}
        out.append({"seq": evs[0].get("seq"), "id": f"run:{i}", "time": d.get("started") or evs[0]["time"], "type": "run",
                    "item": i, "source": block, "causedby": None, "data": data, "row": "run", "via": r.get("via"),
                    "from": r.get("from"), "materialization": RUN})
    return out


def work_log(a: Asker, rows: list[dict], base: str | None, terms: list[str], n: int, offset: int,
             via: list[str] | None = None) -> Rows:
    """Several items' events as one history (docs/stories/04-item-work-log.md gap 4): each item's own history (its
    events with each one's move and field changes, ``Asker.history``: its fold, kept until something new of it is
    recorded), each session folded into one row and each run one row (gap 5: opened in place), merged by time, the
    newest first, ``n`` past the newest ``offset``; ``via`` on each row (itself, or the relation it came by), and only
    those ``via`` names when given. Each item's newest ``offset + n`` are read, never the items' whole record at
    once."""
    rows = [{**r, "materialization": r.get("materialization") or base, "via": r.get("via") or "itself"} for r in rows]
    if via is not None:
        rows = [r for r in rows if r["via"] in via]
    sess = [r for r in rows if session_materialization(a.spec, r["materialization"])]
    runs = [r for r in rows if r["materialization"] == RUN]
    own = [r for r in rows if r not in sess and r not in runs]
    out: list[dict] = []
    total = 0
    head: dict = {}
    for r in own:
        got = a.history(str(r["id"]), terms, offset + n, 0)
        if got is None:
            continue
        total += got["total"]
        if r["via"] == "itself":
            head.update({k: got[k] for k in ("transcript_events", "rollup") if k in got})
        out += [{**{k: e.get(k) for k in LOG_KEYS}, **{k: e.get(k) for k in ("kind", "move", "changes", "refused")},
                 "row": "event", "via": r["via"], "from": r.get("from"), "materialization": r["materialization"]} for e in got["events"]]
    if not terms:                                    # (a test of the events' own words leaves the folded rows out)
        extra = _session_rows(a, sess) + _run_rows(a, runs)
        total += len(extra)
        out += extra
    out.sort(key=lambda e: (e.get("time") or 0, e.get("seq") or 0), reverse=True)
    page = out[offset:offset + n]
    cols = [col("time", "time"), col("type", role="dim"), col("item"), col("source"), col("data", "json"),
            col("kind", cls=COMPUTED), col("move", "json", cls=COMPUTED), col("changes", "json", cls=COMPUTED),
            col("via", role="dim", cls=COMPUTED), col("row", cls=COMPUTED)]
    return Rows("events", cols, [{**e, "unexplained": None} for e in page], log=page,
                doc={"total": total, "offset": offset, "how": "each item's history, merged", "work": True,
                     "items": len(rows), **head})


def definition(a: Asker, g: ModelGraph, parts: set[str]) -> Rows:
    """Its text as written: a materialization's definition, a block's or a goal's YAML from its file (literal)."""
    out = []
    for i in sorted(parts):
        n = g.nodes[i]
        txt = None
        if n.kind == "materialization":
            from ..datasources._itemviews import model_rows
            txt = next((r[5] for r in model_rows(a.spec)["model_materializations"] if r[0] == n.name), None)
        elif n.kind in ("block", "goal"):
            from ..web.agent_spec import _source
            x = (a.spec.blocks if n.kind == "block" else a.spec.goals).get(n.name)
            if x is not None:
                txt = _source(SimpleNamespace(where=x.where, implied=getattr(x, "implied", False), name=x.name))[0]
        else:
            continue
        out.append({"id": n.id, "text": txt})
    if not out:
        raise QueryError("definition follows a materialization, a block or a goal: select one first")
    return Rows("definition", [col("text", cls=LITERAL), col("id", cls=LITERAL)], out,
                doc={"format": "yaml", "text": "\n\n".join(r["text"] or "" for r in out)})


ASSIST = ("role", "candidate", "rung", "phase", "state", "said", "decision", "why", "you", "agree", "agreement")


def assist_rows(a: Asker, item: str) -> Rows:
    """An Inbox entry's role in assist (``moving: {phase: assist}``): one row, its candidate's state and, once the person
    answered, what it would have decided and whether they agreed (assist.py); none for an entry of no role in assist.
    Read by the entry's decision's id and its role's last comparisons, never the record."""
    from .. import assist
    x = assist.rows(a.p, a.spec, item)
    cols = [col(c, "bool" if c == "agree" else "text", cls=COMPUTED) for c in ASSIST]
    return Rows("assist", cols, [{c: x.get(c) for c in ASSIST}] if x else [])


def question_rows(a: Asker, item: str) -> Rows:
    """The questions an Inbox entry's role's candidate proposes (assist.py): each with the Query page's address that
    drafts it (a ``# ... !!make`` line), or with ``pages: ask`` the entry's page drafted for it. Shown at once."""
    from .. import assist
    x = assist.rows(a.p, a.spec, item)
    system = (a.page or {}).get("system") or ""
    pages = assist.pages_on(a.spec)
    rows = [{"question": q, "link": assist.question_link(q, system, x["about"], x["candidate"], pages), "by": x["candidate"]}
            for q in (x or {}).get("questions") or []]
    return Rows("questions", [col("question", cls=COMPUTED), col("link", cls=COMPUTED), col("by", cls=COMPUTED)], rows)


def inbox(a: Asker, state: str | None, ids: list[str] | None = None) -> Rows:
    """The Inbox's entries (``ergostat.inbox``'s items), newest first: id, state, type, subject (its summary), from,
    age, verbs; and the card each is drawn from (``fields``: its fields as one object, as C12 Decisions reads them;
    ``asked``, ``title``), so one entry is drawn from a model query (``inbox | where id = $item``). ``ids`` (a ``where
    id = ...`` the source answers): those entries alone, by id. Read from the item index by id, never the record."""
    params: dict = {"materialization": INBOX}
    extra = ""
    if state is not None:
        params["state"] = state
        extra = " and l.state = :state"
    if ids is not None:
        want = [x if x.startswith(f"{INBOX}/") else f"{INBOX}/{x}" for x in ids[:MOST_IDS]]
        params.update({f"id{i}": x for i, x in enumerate(want)})
        extra += " and l.id in (" + (", ".join(f":id{i}" for i in range(len(want))) or "null") + ")"
    card = ("(select json_group_object(f.field, json(case when json_valid(f.value) then f.value else json_quote(f.value) "
            "end)) from item_fields f where f.materialization = :materialization and f.id = l.id)")
    sql = (f"select l.id as id, l.state as state, {_field('l', 'class')} as type, {_field('l', 'summary')} as subject, "
           f"{_field('l', 'by')} as \"from\", :until - l.first as age, {card} as fields, "
           f"coalesce({_field('l', 'asked')}, l.first) as asked, {_field('l', 'title')} as title "
           f"from item_list l where l.materialization = :materialization{extra} order by l.first desc limit {MOST_ROWS}")
    got = _sql_rows(a, "inbox", sql, params, [col("id", role="link"), col("state", role="dim"), col("type"),
                                               col("subject"), col("from"), col("age", "duration", unit="s"),
                                               col("fields", "json"), col("asked", "time"), col("title")], INBOX)
    for r in got.rows:
        r["verbs"] = ["approve", "deny"] if r["state"] == "waiting" else []
        try:
            r["asked"] = float(r["asked"]) if r.get("asked") is not None else None
        except (TypeError, ValueError):
            r["asked"] = None
    got.columns.append(col("verbs", "list", "actions", COMPUTED))
    return got                  # (narrowed to the parts selected by answer._inbox_within)


# ---- what asks for the owner's attention (state.attention, the status's list), as rows: each entry its group, its
#      words and its link, of the parts selected (an entry about no part, the model's housekeeping, of the top level)
ATTENTION_GROUPS = ("waiting", "stuck", "correcting", "housekeeping", "suggestion")
ATTENTION_HEADS = {"waiting": "Waiting for you", "stuck": "Goals stuck", "correcting": "Goals correcting",
                   "housekeeping": "Model housekeeping", "suggestion": "Suggestions"}
# an entry's ``what`` → the part it is about (kind of the model query's graph); its other fields name theirs
ATTENTION_ABOUT = {"agent": "block", "alarm": "block", "daemon": "daemon", "sensor": "sensor", "stock": "stock",
                   "controller": "controller"}


def _attention_part(x: dict) -> str | None:
    """The part an attention entry is about (``kind.name`` in the graph), or None (about an item, or no part)."""
    if x.get("goal"):
        return f"goal.{x['goal']}"
    if str(x.get("fault") or "").startswith("block/"):
        return f"block.{x['fault'].split('/')[1]}"
    word, _, name = str(x.get("what") or "").partition(" ")
    if word == "sensor" and x.get("sensor"):
        return f"sensor.{x['sensor']}"
    return f"{ATTENTION_ABOUT[word]}.{name}" if word in ATTENTION_ABOUT and name else None


def attention(a: Asker, g: ModelGraph, sel) -> Rows:
    """The attention entries about the parts selected, in the order the Goals page drew them: what waits for the owner
    (an Inbox entry with its verbs), the goals stuck (each where its loop stops) and correcting (what acts on it), the
    model's housekeeping (faults, alarms, daemons, agents, sensors, messages that reached no work, dead letters and
    expired leases, precedence cycles, findings, quarantined workspaces, reports upstream, remotes not answering,
    residuals) and the suggestions. An entry about an item is the selection's when a materialization selected reads it; one
    about no part, only at the top level (``all``, or ``$system`` there). Read from the snapshot: no query text."""
    from .. import state as stt
    from ..runner import running_pid
    from ..spec import routes
    from ..spec.items import materializations_of
    snap = a.snap
    got = stt.attention(snap, bool(running_pid(a.p)) and snap.get("live", True), a.model)
    from .select import scoped_in, shown, start_parts, stuck_goals
    stuck_now = stuck_goals(snap.get("loops"))
    whole = sel.parts == start_parts(g, a.spec, sel.start, getattr(sel, "top", False),
                                     lambda: stuck_now, own=getattr(sel, "own", False))      # a system's whole (or all), not parts chosen in it
    top = whole and sel.start is None
    here = "" if getattr(sel, "top", False) else sel.start

    def mine(kind: str, name: str) -> bool:
        """Selected: chosen, or (a system's whole) contained by it (defined there, or ancillary, or in a child it is
        seen through to); never only below it: what a subsystem keeps to itself stays on its own pages."""
        if whole:            # (a goal there only because the system needs it: only while stuck)
            return shown(a.spec, here, name, stuck_now) if kind == "goal" else here in scoped_in(a.spec, kind, name)
        return f"{kind}.{name}" in sel.parts
    out: dict[str, list[dict]] = {k: [] for k in ATTENTION_GROUPS}
    for x in got:
        part = _attention_part(x)
        item = x.get("item") or (x["what"][5:] if str(x.get("what") or "").startswith("item ") else None)
        if top and x.get("goal") and getattr(sel, "top", False) and a.spec is not None:
            # (the top level's goals are its own and what crosses into it: a goal stuck below that nothing here
            # depends on stays on its own system's pages, the owner's decision of 2026-12-01)
            if not mine("goal", x["goal"]):
                continue
        elif top:
            pass
        elif part is not None:
            if not mine(*part.split(".", 1)):
                continue
        elif item and a.spec is not None:
            if not any(mine("materialization", k.name) for k in materializations_of(a.spec, item)):
                continue
        else:
            continue
        group = ("suggestion" if x.get("level") == "hint" else "waiting" if isinstance(x.get("answer"), list)
                 else x["state"] if x.get("goal") and x.get("state") in ("stuck", "correcting") else "housekeeping")
        word = (x.get("state") or ("request" if x.get("kind") == "request" else "waiting" if group == "waiting"
                else "fault" if x.get("level") == "bad" else "hint" if group == "suggestion" else "note"))
        link = (f"/goals/{x['goal']}" if x.get("goal") and not x.get("link") and not x.get("item")
                else f"/item/{item}" if item and not x.get("link") else x.get("link"))
        link, stops = (routes.link(a.spec, v) for v in (link, x.get("stuck_link")))   # at their systems' addresses
        out[group].append({"group": group, "level": x.get("level"), "word": word, "what": x.get("what") or "",
                           "about": part or item, "link": link,
                           "says": re.sub(r"\. ergostat inbox .*$", "", str(x.get("says") or "")),
                           "stops at": x.get("stuck"), "stops at link": stops,
                           "acting": x.get("acting"), "diagnosis in": x.get("diagnosis_in"),
                           "modelling": bool(x.get("modelling")),
                           "system": (g.nodes[part].system or "") if part in g.nodes else None,
                           "from": elsewhere(a.spec, sel.start, getattr(sel, "top", False), g.nodes[part].system)
                           if whole and part in g.nodes else None})
    for k in ("stuck", "correcting"):                    # (modelling's own goals after the system's)
        out[k].sort(key=lambda r: r["modelling"])
    rows = []
    for k in ATTENTION_GROUPS:
        n, upkeep = len(out[k]), sum(r["modelling"] for r in out[k])
        head = f"{ATTENTION_HEADS[k]} {n}" + (f" · model upkeep {upkeep}" if k == "stuck" and upkeep else "")
        rows += [{**r, "heading": head} for r in out[k]]
    a.computed_reading("attention", "attention")
    cols = [col("group", role="dim", cls=COMPUTED), col("heading", cls=COMPUTED), col("level", cls=COMPUTED),
            col("word", cls=COMPUTED), col("what", cls=COMPUTED), col("about", role="link", cls=COMPUTED),
            col("link", cls=COMPUTED), col("says", cls=COMPUTED), col("stops at", cls=COMPUTED),
            col("stops at link", cls=COMPUTED), col("acting", cls=COMPUTED),
            col("diagnosis in", "duration", cls=COMPUTED, unit="s"), col("modelling", "bool", cls=COMPUTED),
            col("system", cls=COMPUTED), col("from", cls=COMPUTED)]
    return Rows("attention", cols, rows[:MOST_ROWS])


def assumptions(a: Asker, sel) -> Rows:
    """What modelling assumed of the parts selected (docs/stories/21, numbers/assumptions.py): each choice it made about
    a materialization or a block where the record could have read another way, said (settled or can't tell), asked (a
    question in the Inbox) or answered (by whom), from ``ergostat.assumption``'s objects; those gone left out. The most valuable open
    first, then by what it is about."""
    from ..numbers.assumptions import KIND
    from ..spec import items as its
    cols = [col("about", role="dim", cls=COMPUTED), col("of", cls=COMPUTED), col("part", cls=COMPUTED),
            col("says", cls=COMPUTED), col("reading", cls=COMPUTED), col("sure", cls=COMPUTED), col("by", cls=COMPUTED),
            col("state", cls=COMPUTED), col("value", "number", cls=COMPUTED), col("link", role="link", cls=COMPUTED)]
    names = {x.split(".", 1)[1] for x in sel.parts if x.split(".", 1)[0] in ("block", "materialization")}
    if sel.materialization:
        names.add(sel.materialization)
    if a.spec is None or KIND not in (a.spec.items or {}) or not names:
        return Rows("assumptions", cols, [])
    _, _, got = its.in_states(a.p.events, a.spec, KIND, states=["said", "asked", "answered"], items=True)
    rows = []
    for it in got:
        f = it.fields or {}
        if f.get("of") not in names:
            continue
        rows.append({"about": f.get("about"), "of": f.get("of"), "part": f.get("part"), "says": f.get("says"),
                     "reading": f.get("reading"), "sure": f.get("sure"), "by": f.get("by"), "state": it.state,
                     "value": f.get("value"), "link": f"/item/{quote(it.id, safe='/.')}"})
    rows.sort(key=lambda r: (r["state"] != "asked", -float(r["value"] or 0.0), str(r["about"]), str(r["says"])))
    a.computed_reading("assumptions", "assumptions")
    return Rows("assumptions", cols, rows[:MOST_ROWS])


# ---- a materialization's schema (the Design Bible S9): its definition from the model, what its objects hold from the index
SCHEMA_BUCKETS = 10                 # a number field's spread, in this many buckets of its range
SCHEMA_VALUES = 8                   # a word field's spread, its commonest values
SCHEMA_HELD = ('select field, count(distinct value) as "distinct", count(*) as held '
               'from item_fields where materialization = :materialization group by field order by field')
SCHEMA_ITEMS = "select count(*) as items from item_list where materialization = :materialization"
SCHEMA_STATES = ("select state, count(*) as n from item_list where materialization = :materialization group by state "
                 "order by n desc, state")
SCHEMA_VALUES_SQL = (
    # (each field's commonest values, at most SCHEMA_VALUES a field: one read of the materialization's fields)
    'select field, value, n from (select field, value, count(*) as n, '
    'row_number() over (partition by field order by count(*) desc, value) as r '
    'from item_fields where materialization = :materialization group by field, value) '
    f'where r <= {SCHEMA_VALUES} order by field, n desc')
SCHEMA_NUMBERS_SQL = (
    # (each numeric field's range, median and SCHEMA_BUCKETS buckets of its range: its type the model's)
    'with v as (select field, cast(value as real) as x from item_fields where materialization = :materialization and field in '
    "(select field from model_fields where materialization = :materialization and type in ('number', 'integer', 'duration', "
    "'time')) and value is not null), r as (select field, min(x) as lo, max(x) as hi, median(x) as med from v "
    'group by field) '
    f'select v.field, r.lo, r.hi, r.med, min({SCHEMA_BUCKETS - 1}, cast((v.x - r.lo) * {SCHEMA_BUCKETS} / '
    'nullif(r.hi - r.lo, 0) as integer)) as b, count(*) as n from v join r on r.field = v.field group by v.field, b '
    'order by v.field, b')


SCHEMA_COMMONEST = 2                # the values a field's commonest names, the most first


def commonest(cats: list | None, distinct: int, count: int) -> str | None:
    """A field's commonest values in words, each with its share of the objects that hold it (``staging 37%, batch
    36%``); ``each value once`` when no value repeats among many (a key, an id); None when no object holds it."""
    if not cats or not count:
        return None
    if distinct == count and count > SCHEMA_VALUES:     # (a few objects each in its own: their shares say more)
        return "each value once"
    return ", ".join(f"{v} {round(100 * c / count)}%" for v, c in cats[:SCHEMA_COMMONEST])


def schema(a: Asker, k: str) -> dict:
    """A materialization as its definition declares it (literal: the model, as the ``model_*`` views hold it: its id, key,
    system, states in order with which are finished, and each field's type, values, fold, unit, description, whether it
    is a key and whether it is computed) beside what its objects hold now (compiled SQL over ``item_fields`` and
    ``item_list``, ``:materialization`` bound): each field's distinct values, how many objects have none (``empty``), and
    its spread, a distribution cell (S4: a number's buckets with its median, a word's commonest values). A field the
    objects hold that the definition does not declare is listed with ``declared: false`` (invariant 11)."""
    from ..datasources._itemviews import model_rows
    m = model_rows(a.spec)
    proj = next((r for r in m["model_materializations"] if r[0] == k), None)
    if proj is None:
        raise QueryError(f"{k} is not a materialization of the model")
    done = finished_of(a, k)
    states = [{"name": s, "ord": o, "finished": s in done} for p, s, o, _f in m["model_states"] if p == k]
    fields: dict[str, dict] = {}
    for p, f, ty, values, fold, unit, desc, is_key, computed, from_ in m["model_fields"]:
        if p == k:
            fields[f] = {"name": f, "type": ty, "values": json.loads(values) if values else None, "fold": fold,
                         "unit": unit, "description": desc, "key": bool(is_key), "computed": bool(computed),
                         "from": from_, "declared": True}
    params = {"materialization": k}
    counted = a.sql(SCHEMA_ITEMS, params)
    held = a.sql(SCHEMA_HELD, params)
    words = a.sql(SCHEMA_VALUES_SQL, params)
    numbers = a.sql(SCHEMA_NUMBERS_SQL, params)
    known = held is not None and counted is not None
    n = (counted[1][0][0] if counted and counted[1] else 0) or 0
    holds: dict[str, tuple] = {}
    for f, distinct, count in (held[1] if held else []):
        holds[f] = (distinct, count)
        fields.setdefault(f, {"name": f, "type": None, "values": None, "fold": None, "unit": None, "description": None,
                              "key": False, "computed": False, "from": None, "declared": False})
    cats: dict[str, list] = {}
    for f, v, c in (words[1] if words else []):
        cats.setdefault(f, []).append([v, c])
    if "state" in fields and "state" not in holds:        # (its state is the item's, in item_list: every object has one)
        got = a.sql(SCHEMA_STATES, params)
        if got is not None:
            cats["state"] = [[s, c] for s, c in got[1]]
            holds["state"] = (len(got[1]), n)
    buckets: dict[str, dict] = {}
    for f, lo, hi, med, b, c in (numbers[1] if numbers else []):
        d = buckets.setdefault(f, {"lo": lo, "hi": hi, "median": med, "counts": [0] * SCHEMA_BUCKETS})
        d["counts"][int(b or 0)] += c
    for f, d in fields.items():
        distinct, count = holds.get(f, (0, 0))
        d["distinct"] = distinct if known else None
        d["empty"] = max(0, n - count) if known else None
        spread = None
        if f in buckets:
            b = buckets[f]
            w = (b["hi"] - b["lo"]) / SCHEMA_BUCKETS
            rows = ([[b["lo"] + i * w, b["lo"] + (i + 1) * w, c] for i, c in enumerate(b["counts"])] if w
                    else [[b["lo"], b["hi"], sum(b["counts"])]])
            spread = {"kind": "buckets", "rows": rows, "stats": {"min": b["lo"], "median": b["median"], "max": b["hi"]}}
        elif f in cats:
            spread = {"kind": "booleans" if d["type"] == "boolean" else "categories", "rows": cats[f]}
        d["spread"] = None if spread is None else {"shape": "distribution", **spread, "n": count,
                                                   "nulls": max(0, n - count), "distinct": distinct}
        d["filled"] = count if known else None
        d["commonest"] = commonest(cats.get(f), distinct, count) if known else None
    return {"materialization": k, "id": proj[1], "system": proj[2], "description": proj[3],
            "key": json.loads(proj[4]) if proj[4] else [], "items": n if counted is not None else None,
            "states": states, "fields": sorted(fields.values(), key=lambda d: (not d["declared"], d["name"]))}


def scopes(a: Asker, g: ModelGraph, sg, parts: set[str]) -> Rows:
    """The scopes of the query's start (modelquery/scopes.py: each view's separable parts, the truly separable parts,
    each goal's loop and each materialization's lifecycle) that hold something the steps selected, a row each: its id, its
    view, its name, how many parts it holds and of which (stocks, flows, goals, materializations, blocks), the truly separable
    parts it falls in, the scopes it overlaps (a scope's id and the Jaccard index), and whether it gathers content wired
    to nothing (``rest``). From the model alone, computed once a slice. ``as graph`` draws the scope graph."""
    near: dict[str, list[str]] = {}
    for e in sg.edges:
        near.setdefault(e["a"], []).append(f"{e['b']} {e['jaccard']:g}")
        near.setdefault(e["b"], []).append(f"{e['a']} {e['jaccard']:g}")
    rows = [{**s.row(g), "overlaps": near.get(s.id, [])} for s in sg.scopes
            if s.elements & parts]
    cols = [col("scope", role="dim", cls=COMPUTED), col("view", role="dim", cls=COMPUTED), col("name", cls=COMPUTED),
            col("elements", "number", "measure", cls=COMPUTED), col("stocks", "list", cls=COMPUTED),
            col("flows", "list", cls=COMPUTED), col("goals", "list", cls=COMPUTED),
            col("materializations", "list", cls=COMPUTED), col("blocks", "list", cls=COMPUTED),
            col("parts", "list", cls=COMPUTED), col("rest", cls=COMPUTED), col("overlaps", "list", cls=COMPUTED)]
    return Rows("scopes", cols, rows, doc={"context": sorted(sg.context), "edges": sg.edges})
