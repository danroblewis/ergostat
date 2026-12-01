"""A goal made from a query (the owner, 2026-11-30, on the Query page: "Make a goal from this"; an alert or a monitor
in ergostat's words is a goal, a setpoint on what a sensor reads): the query's source and text and the owner's
setpoint (direction, level, unit) drafted as the goal and the sensor that reads it, shown as the YAML it adds, then
written on the owner's Save as the owner's own declared model (invariant 11: never ``inferred:``), accepted in the
same step as Accept writes any change (``proposals.accept``), and refused when the model it leaves fails ``check``.

What a sensor reads, by the query's source:

- ``model``: a model query whose answer is one series (or one row) of a stock's level, a flow's rate or an
  auxiliary's value: the goal is on that part (``stock: NAME``), read by the part's own sensors. Several series, or a
  reading that is not a quantity a goal holds, are refused, saying to choose one.
- ``promql``: one series (``sum(...)``, a label matcher): ``query:``, read by the goal's own sensor from this
  project's readings (SPEC §8, *A goal on a query*).
- ``sql``: one SELECT over the item views answering one number (one row, or one series' latest): ``query:`` with
  ``source: sql``, read every minute with ``:since`` an hour before (``datasources.sql.reading``).
- ``events``: not read by a sensor (a log of events, not a number); counted in SQL over the ``events`` view instead,
  which the refusal writes out."""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from . import proposals as pr
from . import trial as tr
from . import version as ver
from . import yamledit as ye

DIRECTIONS = {"<=": "at most", ">=": "at least", "==": "at"}
HOLDS = {"stock": "level", "flow": "rate", "auxiliary": "value"}    # what a goal holds of each kind, as a model query reads it
NAME = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
LOOKED = 3600.0             # the window a query is tried over before it is drafted (its series counted)


class GoalError(Exception):
    """Why no goal is drafted from this query, in words the page shows."""


def _number(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise GoalError(f"the level is a number, not {str(v)[:40]!r}") from None
    if x != x or x in (float("inf"), float("-inf")):
        raise GoalError("the level is a finite number")
    return x


def _model_part(live, p, text: str, params: dict) -> tuple[str, str]:
    """The part a model query's answer is one reading of (``stock.NAME``) and its unit; GoalError otherwise."""
    from ..modelquery import QueryError
    from ..modelquery.answer import answer
    now = time.time()
    try:
        got = answer(live, p, text, {k: str(v) for k, v in (params or {}).items() if v is not None}, now - LOOKED, now,
                     12, time.monotonic() + 10.0, False)
    except QueryError as e:
        raise GoalError(f"model: {getattr(e, 'reason', None) or e}") from None
    shape = got.get("shape")
    if shape == "series":
        ss = got.get("series") or []
        if len(ss) != 1:
            raise GoalError(f"the model query answers {len(ss)} series, and a goal holds one: choose one part (keep "
                            "stock.NAME) or reduce it to one")
        part, reading = ss[0].get("part") or "", ss[0].get("reading") or ""
    elif shape == "table" and len(got.get("rows") or []) == 1 and (got.get("columns") or [{}])[0].get("name") == "id":
        part, reading = str(got["rows"][0][0]), HOLDS.get(str(got["rows"][0][0]).partition(".")[0], "")
    else:
        n = len(got.get("rows") or got.get("series") or [])
        raise GoalError(f"the model query answers {shape or 'nothing'}" + (f" of {n}" if n else "") + ", and a goal "
                        "holds one number: ask it as series of one part (… | keep stock.NAME | as series)")
    kind, _, name = part.partition(".")
    if HOLDS.get(kind) != reading:
        raise GoalError(f"the series is {part or 'computed'}'s {reading or 'reading'}, which no goal holds: a goal holds a "
                        "stock's level, a flow's rate or an auxiliary's value; choose one of those")
    spec = p.model.spec
    x = {"stock": spec.stocks, "flow": spec.flows, "auxiliary": spec.auxiliaries}[kind].get(name)
    if x is None:
        raise GoalError(f"{part} is not a part of the model as it is now")
    return part, (getattr(x, "unit", "") or "").strip()


def _promql_one(p, text: str) -> tuple[float | None, str]:
    """That the PromQL answers one series (a sensor reads one, as an instant query), and its latest value."""
    from .. import datasources
    from ..query.buckets import grid
    if re.search(r"\$\{?[A-Za-z_]", text):
        raise GoalError("the query reads a page's variable ($NAME), and a sensor has no page: write the value into it")
    now = time.time()
    try:
        got = datasources.query(p.model.spec, "promql", text, grid(now - LOOKED, now, 12), 10.0,
                                store=getattr(p, "measurements", None), project=p)
    except datasources.SourceError as e:
        raise GoalError(f"promql: {e}") from None
    ss = got.get("series") or []
    if len(ss) > 1:
        raise GoalError(f"the query answers {len(ss)} series, and a sensor reads one: choose one (a label matcher, "
                        "{name=\"...\"}) or reduce them to one (sum(...), max(...))")
    vals = [v for v in (ss[0].get("values") or []) if v is not None] if ss else []
    return (vals[-1] if vals else None), ("" if ss else "it answers no series now; the sensor reads nothing until it does")


def _sql_one(p, text: str) -> tuple[float | None, str]:
    from ..datasources.sql import reading, unreadable
    why = unreadable(text)
    if why:
        raise GoalError(why)
    v, why = reading(p.model.spec, p.events, text, 10.0)
    if v is None and not why.startswith("its series has no value"):
        raise GoalError(why)
    return v, why


def _file(p, spec, system: str) -> Path:
    from .display import system_file
    return (system_file(spec, system) if system else None) or Path(p.model.path)


def draft(live, p, ask: dict) -> dict:
    """The goal a query and a setpoint make (``ask``: ``source``, ``text``, ``direction`` (<=, >=, ==), ``level``,
    ``unit``, ``name`` and ``system``, each optional but the first two and the level; ``params``: the page's words a
    model query reads): ``name``, ``yaml`` (what it adds, as written), ``file`` (where), ``reads`` (what its sensor
    reads, in words), ``now`` (what it reads now, when it can say) and ``edit``. GoalError, in words, when no goal can
    be made of it."""
    from ..datasources import canonical
    from .chaindraft import _free, _taken
    from .display import _with_system, system_of
    spec = getattr(p.model, "spec", None)
    if spec is None:
        raise GoalError("the model is an ergostat.toml: goals are declared in ergostat.yaml")
    a = ask if isinstance(ask, dict) else {}
    source, text = canonical(str(a.get("source") or "")), str(a.get("text") or "").strip()
    if not text:
        raise GoalError("the query is empty: write the query whose answer the goal holds")
    op = str(a.get("direction") or "<=").strip()
    if op not in DIRECTIONS:
        raise GoalError(f"the direction is one of {', '.join(DIRECTIONS)}, not {op[:10]!r}")
    level = _number(a.get("level"))
    unit = str(a.get("unit") or "").strip()
    try:
        system = system_of(spec, {"system": a.get("system")})
    except pr.ProposalError as e:
        raise GoalError(str(e).removeprefix("not kept: ")) from None
    taken = _taken(spec)
    now, note = None, ""
    if source == "events":
        raise GoalError("a sensor does not read the events language: it answers events, not a number. Count them in "
                        "SQL over the events view instead (SELECT sum(n) FROM events WHERE type = '...' AND at > "
                        ":since: the last hour's), and make the goal from that")
    if source == "model":
        part, own_unit = _model_part(live, p, text, a.get("params") or {})
        if unit and own_unit and unit != own_unit:
            raise GoalError(f"{part} is in {own_unit}, not {unit}: write the level in {own_unit}")
        unit = own_unit
        kind, _, pname = part.partition(".")
        default = f"{pname}-held"
        body = [f"    {kind}: {pname}"]
        reads = f"{part}'s {HOLDS[kind]}, as its own sensors read it"
    elif source == "promql":
        now, note = _promql_one(p, text)
        default = "query-held"
        body = [f"    query: {json.dumps(text)}"]
        reads = "this PromQL, every 15 s, from this project's readings"
    elif source == "sql":
        now, note = _sql_one(p, text)
        default = "query-held"
        body = [f"    query: {json.dumps(text)}", "    source: sql"]
        reads = "this SQL, every minute, over the item views (:since an hour before, :until now)"
    else:
        raise GoalError(f"a goal is made from a model, PromQL or SQL query, not {source or 'no source'}")
    name = str(a.get("name") or "").strip() or _free(default, set(taken))
    if not NAME.match(name):
        raise GoalError(f"the goal's name is lowercase letters, digits and -, starting with a letter, not {name[:64]!r}")
    if name in spec.goals:
        raise GoalError(f"a goal named {name} is in the model already: name this one otherwise")
    if source != "model" and name in taken:
        raise GoalError(f"{name} is a part of the model already, and a goal on a query is its own auxiliary of that "
                        "name: name this one otherwise")
    f = _file(p, spec, system)
    lines = [f"  {name}:", *body, f'    hold: "{op} {ye.number(level)}"']
    if unit and source != "model":
        lines.append(f"    unit: {ye.scalar(unit)}")
    lines = _with_system(lines, system, f)
    from .chaindraft import _section_edits
    edit = ye.merge(_section_edits(f, {"goals": [lines]}, quote=False))
    root = Path(p.model.path).parent
    try:
        shown = str(f.resolve().relative_to(root.resolve()))
    except ValueError:
        shown = f.name
    yaml = "\n".join(["goals:", *lines])
    return {"name": name, "yaml": yaml, "file": shown, "reads": reads, "now": now, "unit": unit,
            "hold": f"{op} {ye.number(level)}", **({"note": note} if note else {}),
            "hash": hashlib.sha256(yaml.encode()).hexdigest()[:16], "edit": edit.as_dict()}


def save(live, p, ask: dict, snap: dict, by: str = "owner") -> dict:
    """The owner's Save of the goal ``draft`` makes of ``ask``: written as the owner's own change, accepted at once
    (``proposals.accept``). ``ask["expect"]``: the ``hash`` of the YAML the owner was shown; refused when what would be
    written is not that (the model or the query changed since). Refused (ProposalError) when the model it leaves does
    not pass ``check``."""
    from .improve import finding_id, kind_of
    try:
        d = draft(live, p, ask)
    except GoalError as e:
        raise pr.ProposalError(f"not saved: {e}") from None
    if ask.get("expect") and ask["expect"] != d["hash"]:
        raise pr.ProposalError("not saved: what it would write has changed since it was shown; look at it again")
    spec = p.model.spec
    edit = ye.Edit.from_dict(d["edit"])
    try:
        texts = tr.texts_after([edit])
    except (ye.EditError, tr.TrialError) as e:
        raise pr.ProposalError(f"not saved: {e}") from None
    after, problems = tr.compiled(p.model.path, texts, findings=True)
    errors = [str(x) for x in problems if x.level == "error"]
    if errors:
        raise pr.ProposalError("not saved: it does not pass check: " + "; ".join(errors[:3]))
    _, was = tr.compiled(p.model.path, {}, findings=True)
    seen = {finding_id(x.code, x.about) for x in was if x.level != "error"}
    new = sorted({finding_id(x.code, x.about) for x in problems if x.level != "error"} - seen)
    v = ver.version(spec)
    x = {"kind": kind_of(spec, after, "control"), "made_by": by, "scope": "save",
         "scope_words": "saved from a query, on the Query page", "title": f"Goal {d['name']}: {d['hold']}",
         "target": f"goal.{d['name']}", "parts": [f"goal.{d['name']}"], "touched": [],
         "reason": "a goal made from a query by the owner: its setpoint the owner's own",
         "change": "a goal declared: a setpoint on what a sensor reads",
         "findings": {"answered": [], "new": new, "notes_answered": [], "notes_new": []},
         "edit": pr._joined([edit]), "status": "pending", "created": time.time(), "structure": ver.structure(spec),
         "version": v}
    with pr.locked(p):
        props = pr.stored(p)
        pid = pr._id("goal", d["name"], v, d["yaml"], time.time())
        props[pid] = x = {**x, "id": pid}
        pr.save(p, props)
    got = pr.accept(p, x["id"], snap, by=by)
    return {**got, "goal": d["name"], "yaml": d["yaml"], "file": d["file"]}
