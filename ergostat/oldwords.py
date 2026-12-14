"""The old word for a materialization, "projection" (renamed 2026-12-13, NOTES.md), read where it comes in and nowhere else.

A model file, a saved query, an address, a flag, an event or a reading recorded before the rename still says it. Each
place such a thing comes in calls one function here, and everything past it knows the new word alone. Nothing ergostat
writes or shows uses the old one. A forward run of the model is still a projection: nothing here touches that.

- ``model``: a model file's (or a template's) keys; ``migrate``: the same, in its text (``check --migrate-queries``);
- ``sql``, ``promql``, ``events``, ``word``: a query's words; ``asked``: a query as the page asks it;
- ``url``: an API request's address; ``flags``: a command's; ``tool``: an MCP tool's; ``named``: a socket call's; ``both``: what a remote ergostat is asked;
- ``event``, ``data``: a recorded event of ergostat's own, or a remote ergostat's answer; ``series``, ``olds``: a
  measurement series named for a part of the modelling templates that had the word in its name;
- ``hashed``: text as it was hashed into an id that is recorded, so a thing keeps its id."""

from __future__ import annotations

import json
import re
from pathlib import Path

KEYS = {"projection": "materialization", "projections": "materializations", "per_projection": "per_materialization"}
# the parts of the modelling templates renamed with it: their readings are kept under the old names
PARTS = {f"projection{x}": f"materialization{x}" for x in (
    "-shortfall", "s-drifted", "s-drifting", "s-grown", "s-healed", "s-hold", "s-mended", "s-recovered", "s-searched",
    "s-unsearched", "s-written")}
_PART = re.compile(r"(?<![\w-])(" + "|".join(PARTS) + r")(?![\w-])")
_NEW_PART = re.compile(r"(?<![\w-])(" + "|".join(PARTS.values()) + r")(?![\w-])")
# ergostat's own names for its findings, panels and tables that held the word
NAMES = {"projection-not-chained", "projection-enters-many-times", "projection-top-level", "projections-alike",
         "projection-drift", "projection-arrivals", "projection-counts", "projection-definition", "projection-events",
         "projection-fields", "projection-model", "projection-now", "projection-schema", "projection-states",
         "projection-states-over-time", "projection-stays", "projection-summary", "items-by-projection",
         "diagram-projections", "other-projection"}
VIEWS = {"forecast_projections", "model_projections", "projection_steps", "projection_events"}
SECTIONS = {"sources", "systems", "projections", "materializations", "parameters", "auxiliaries", "variables", "stocks",
            "flows", "goals", "blocks", "agents", "loops", "claims", "contexts", "actions", "workspaces", "compute",
            "leases", "daemons", "processes", "uses"}
NAMED = SECTIONS | {"fields", "sensors", "relations", "states", "on", "events", "params", "with"}   # maps of the owner's names
OPAQUE = {"data", "set", "where", "labels", "env", "headers"}                   # the owner's own data
_REF = re.compile(r"^(projections?)([.:])(?=\S+$)")
_HELD = re.compile(r"(?<=\{)(projections?)(?=\})")
_ALIAS = re.compile(r"\bas\s+\"?projections?\b", re.I)


def new(s: str) -> str:
    """The old word in a name of ergostat's own, as the new one."""
    return s.replace("projection", "materialization")


def text(s: str) -> str:
    """A short value of ergostat's own: the word itself, a reference (``projections.gap``, ``projection:gap``), one of
    its names, or a template part's. Anything else is as it was."""
    if "projection" not in s:
        return s
    if s in KEYS:
        return KEYS[s]
    if s in NAMES:
        return new(s)
    if not any(c.isspace() for c in s):
        s = _REF.sub(lambda m: KEYS[m[1]] + m[2], s)
        return _PART.sub(lambda m: PARTS[m[1]], s)
    return s


# ---- the model's files

class Both(ValueError):
    """One map says both words: ``at``, the old key."""

    def __init__(self, old: str, m):
        self.old, self.map = old, m
        super().__init__(f"{old}: and {KEYS[old]}: are both written here, and {old}: is the old word for "
                         f"{KEYS[old]}: put them under one {KEYS[old]}:")


# where a model file says the word itself: a section, and the maps that name a materialization. Every other key is the
# owner's (a field, a handler's, a where:, a stock's name) and is left
_MAPS = {"sensor", "takes", "items", "item", "waiting", "rollup", "adds"}        # sensor: {projection: gap}
_MAPS_OF = {"sensors", "relations", "processes"}                                 # relations: {parent: {projection: gap}}
_BODY = ("relations", "pipeline", "dashboards")                                  # the parts of a materialization that do
_OWNERS = {"data", "set", "where", "labels", "env", "headers", "params"}         # never looked in


def model(x, found: list | None = None):
    """A model file's data, its old keys as the new ones, changed in place (a ``load.Map`` keeps each key's line).
    ``found`` is given each key renamed, ``(where, old)``; ``Both`` when a map has the two."""
    if not isinstance(x, dict):
        return x
    _renamed(x, found)
    for m in (x.get("materializations"), (x.get("adds") or {}).get("projections") if isinstance(x.get("adds"), dict) else None):
        for v in m.values() if isinstance(m, dict) else ():       # (one that folds ergostat's own events)
            if isinstance(v, dict) and any("projection" in y for y in _strings(v)):
                _each(v, lambda s, own=any(_OWN.search(y) for y in _strings(v)): events(s, own))
    _inside(x, found, top=True)
    return x


def _renamed(x: dict, found: list | None) -> None:
    """The keys of one map that says the word."""
    if not any(k in x for k in KEYS):
        return
    got = []
    for k, v in x.items():
        if k in KEYS:
            if KEYS[k] in x:
                raise Both(k, x)
            if found is not None:
                found.append((x.at(k) if hasattr(x, "at") else None, k))
            if hasattr(x, "lines") and k in x.lines:
                x.lines[KEYS[k]] = x.lines.pop(k)
        got.append((KEYS.get(k, k), v))
    x.clear()
    x.update(got)


def _inside(x, found: list | None, top: bool = False) -> None:
    for k, v in x.items() if isinstance(x, dict) else enumerate(x):
        if isinstance(v, str):
            if _PARTREF.match(v):
                x[k] = _PART.sub(lambda m: PARTS[m[1]], v)
        elif k == "dashboards" and isinstance(v, dict):
            for d in v.values():
                _page(d, found)
        elif k == "pages" and top:
            _page(v, found)
        elif not isinstance(v, dict | list) or k in _OWNERS:
            continue
        elif k == "materializations" and isinstance(v, dict):
            for body in v.values():
                _inside({p: body[p] for p in _BODY if p in body} if isinstance(body, dict) else {}, found)
        else:
            if isinstance(v, dict):
                if k == "blocks" and top:
                    for b in v.values():
                        if isinstance(b, dict):
                            _renamed(b, found)
                for m in (v,) if k in _MAPS else v.values() if k in _MAPS_OF else ():
                    if isinstance(m, dict):
                        _renamed(m, found)
            _inside(v, found)


def _page(x, found: list | None, sql_own: bool = False):
    """A dashboard's or a page's options: its keys, and the word as a value (a column, a word of the address)."""
    if isinstance(x, dict):
        sql_own = sql_own or any(_ALIAS.search(v) for v in _strings(x.get("query")))     # (a column its SQL names so itself)
        _renamed(x, found)
    elif not isinstance(x, list):
        return
    for k, v in x.items() if isinstance(x, dict) else enumerate(x):
        if isinstance(v, dict | list):
            _page(v, found, sql_own)
        elif isinstance(v, str) and k not in ("title", "description", "id") and not sql_own:
            x[k] = _HELD.sub(lambda m: KEYS[m[1]], text(v))


_PARTREF = re.compile(r"^[+-]?(stock|flow|auxiliary|goal)\.(" + "|".join(PARTS) + r")$")


def _each(x, f):
    """Every text in ``x`` by ``f``, in place, but a dashboard's."""
    if isinstance(x, str):
        return f(x)
    for k, v in list(x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()):
        if k != "dashboards":
            x[k] = _each(v, f)
    return x


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict | list):
        for v in x.values() if isinstance(x, dict) else x:
            yield from _strings(v)


def migrate(problems, files, write: bool = False) -> list[dict]:
    """Each old key ``check`` noted (``old-word``), written as the new in the model's own ``files``; with ``write``, the
    files written. ``{file, line, old, new, written}`` each."""
    mine, out = {Path(f).resolve() for f in files}, []
    for p in problems:
        f = p.where.file if p.code == "old-word" and p.where is not None else None
        if f is None or Path(f).resolve() not in mine:
            continue
        lines = Path(f).read_text(encoding="utf-8").split("\n")
        for n, k in p.renamed:
            got = re.sub(rf"(?<![\w$-]){k}(?=['\"]?\s*:)", KEYS[k], lines[n - 1], count=1)
            out.append({"file": f, "line": n, "old": lines[n - 1].strip(), "new": got.strip(), "written": write})
            lines[n - 1] = got
        if write:
            Path(f).write_text("\n".join(lines), encoding="utf-8")
    return out


# ---- the query languages

def word(s: str) -> str:
    """A bare word of a model query: the noun, a reference, or a part's name."""
    return text(s) if "projection" in s else s


_SQL = re.compile(r"('(?:[^']|'')*'|--[^\n]*|/\*.*?\*/)|(\bas\s+)?(?<![\w$])(" + "|".join(sorted(VIEWS | {"projections?"}, reverse=True)) +
                  r")\b(?!\s*\()", re.I | re.S)


def sql(s: str) -> str:
    """A SQL query's old views, columns and ``:projection`` as the new; text in quotes, and a column the query itself
    names ``as projection``, as written."""
    if "projection" not in s.lower():
        return s
    alias = _ALIAS.search(s)

    def one(m):
        if m[1] is not None or m[2]:
            return m[0]
        w, before = m[3].lower(), s[max(0, m.start(3) - 1):m.start(3)]
        return new(w) if w in VIEWS or before in (":", ".") or not alias else m[0]
    return _SQL.sub(one, s)


def promql(s: str) -> str:
    """A PromQL query's old variables (``$projection``, ``${projection_metric}``) and template parts' names as the new."""
    if "projection" not in s:
        return s
    s = re.sub(r"(\$\{?)projection(?=(?:_metric)?\b)", r"\1materialization", s)
    s = _PART.sub(lambda m: PARTS[m[1]], s)
    return re.sub(r"(?<![\w:])(" + "|".join(p.replace("-", "_") for p in PARTS) + r")\b", lambda m: new(m[1]), s)


_PATH = re.compile(r"\bdata\.(projections?)\b")
_OWN = re.compile(r"""['"](?:ergostat|agent|valve|controller|loop|residual)\.""")


def events(s: str, own: bool | None = None) -> str:
    """An events expression's old source (``'projection:gap'``) as the new, and, where it is about ergostat's own events
    (``own``; unsaid, when it names a type of theirs), their old field (``data.projection``): another source's event
    may have a field of that name, so it is left."""
    if "projection" not in s:
        return s
    s = re.sub(r"""(?<=['"])projection:|(?<=\$)projection\b(?=:?)""", lambda m: new(m[0]), s)
    return _PATH.sub(lambda m: "data." + KEYS[m[1]], s) if (_OWN.search(s) if own is None else own) else s


def query(source: str, s: str) -> str:
    """A query's text in the language ``source`` names (a model query's words are read by its own parser)."""
    if not isinstance(s, str):
        return s
    return sql(s) if source == "sql" else promql(s) if source == "promql" else events(s) if source == "events" else s


def asked(d):
    """A generated query as asked (its keys and the words they are given), and a data source's with its variables."""
    if not isinstance(d, dict):
        return d
    out = {KEYS.get(k, k): (asked(v) if isinstance(v, dict) else [asked(x) if isinstance(x, dict) else text(x) if
                            isinstance(x, str) else x for x in v] if isinstance(v, list) else
                            text(v) if isinstance(v, str) and k not in ("id", "text", "projection", "materialization") else v)
           for k, v in d.items()}
    if isinstance(out.get("text"), str) and isinstance(out.get("source"), str):
        out["text"] = query(out["source"], out["text"])
    return out


# ---- addresses

def url(path: str) -> str:
    """An API address as sent, its old words as the new: ``/api/projections/gap``, ``/api/projection-stays``,
    ``?projection=gap``. Any other address is as it was."""
    if "projection" not in path or not path.startswith("/api/"):
        return path
    at, q, rest = path.partition("?")
    at = re.sub(r"^(/api/)projection(?=s?(?:/|$)|-)", r"\1materialization", at)
    return at + q + re.sub(r"(?:(?<=^)|(?<=&))(projections?)(?==)", lambda m: KEYS[m[1]], rest)


def both(q: dict) -> dict:
    """Parameters as an ergostat of either side of the rename reads them (asking a remote one, whose age is not known)."""
    back = {v: k for k, v in KEYS.items()}
    return {**q, **{back[k]: v for k, v in q.items() if k in back}}


def flags(argv: list[str]) -> list[str]:
    """A command's old words: ``projection try``, ``--projection gap``, ``--batch-projection=b``. A value is as given."""
    return [KEYS[x] if i == 0 and x in KEYS else re.sub(r"^(--(?:batch-)?)projection(?=s?(?:=|$))", r"\1materialization", x)
            for i, x in enumerate(argv)]


def tool(name: str, a: dict) -> tuple[str, dict]:
    """A tool's old name (``projection_try``) and arguments (``projection``)."""
    return re.sub("^projection_", "materialization_", name), {KEYS.get(k, k): v for k, v in (a or {}).items()}


def named(req: dict) -> str | None:
    """The materialization a call to the engine's socket names, by its old key too (a block's program written before)."""
    return req.get("materialization") or req.get("projection") or None


# ---- what is recorded

OWN = ("ergostat.", "agent.", "valve.", "controller.", "loop.", "residual.")     # types of ergostat's own events
SOURCE = "projection:"                                                        # what a materialization emitted: projection:NAME


def data(x, named: bool = False):
    """Data of ergostat's own, its old keys, references and names as the new ones: a copy where it changes."""
    if isinstance(x, dict):
        return {(k if named else KEYS.get(k, k)): (v if k in OPAQUE and not named else data(v, not named and k in NAMED))
                for k, v in x.items()}
    if isinstance(x, list):
        return [data(v) for v in x]
    return text(x) if isinstance(x, str) else x


def event(e: dict) -> dict:
    """A recorded event as it reads now. What another source sent is never touched."""
    src, d = e.get("source"), e.get("data")
    if isinstance(src, str) and src.startswith(SOURCE):
        e["source"] = "materialization:" + src[len(SOURCE):]
        if isinstance(d, dict) and "projection" in d:         # (the rest of it is the owner's fields)
            e["data"] = {KEYS.get(k, k) if k == "projection" else k: v for k, v in d.items()}
        return e
    if not str(e.get("type") or "").startswith(OWN):
        return e
    if e["type"] == "ergostat.item.snapshot":                 # (an item's own document and fields but for this key)
        r = (d or {}).get("rollup")
        if isinstance(r, dict) and "projections" in r:
            e["data"] = {**d, "rollup": {KEYS.get(k, k): v for k, v in r.items()}}
        return e
    for k in ("data", "patch", "set"):
        if e.get(k):
            e[k] = data(e[k])
    return e


def read(raw: str) -> dict:
    """One recorded event's line of JSON, read."""
    e = json.loads(raw)
    return event(e) if "projection" in raw else e


def stored(raw: str):
    """A state file's JSON (a modelling program's, a remote's model as last read), read."""
    x = json.loads(raw)
    return data(x) if "projection" in raw else x


def series(s: str) -> str:
    """A measurement series named for a template's part, by the part's new name."""
    return _PART.sub(lambda m: PARTS[m[1]], s) if "projection" in s else s


def olds(s: str) -> tuple[str, ...]:
    """The names a series or an event's source is recorded under: its own, and the old one when it had one."""
    if "materialization" not in s:
        return (s,)
    was = SOURCE + s[len("materialization:"):] if s.startswith("materialization:") else \
        _NEW_PART.sub(lambda m: m[1].replace("materialization", "projection"), s)
    return (s,) if was == s else (s, was)


# ---- ids

def hashed(s: str) -> str:
    """Text as it was hashed before the rename, so what is recorded under the hash is found by it."""
    return s.replace("materialization", "projection").replace("materialized", "projected")


def hashed_json(x) -> str:
    """``x`` as the sorted JSON it was hashed as before the rename."""
    s = json.dumps(x, sort_keys=True, default=str)
    return json.dumps(json.loads(hashed(s)), sort_keys=True) if "materializ" in s else s
