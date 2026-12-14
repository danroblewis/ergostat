"""The one place the corpus touches an engine: ``run(text, world, values)`` answers a model query written in the new
words (docs/proposals/model-algebra.md, revision 4, 20.1) on a world (a project, its live view, a window).

Which engine answers is chosen by ``ALGEBRA_ENGINE``:

- ``current`` (the default): today's ``ergostat.modelquery.answer.answer``. The query is first spelled in today's words
  (``spelling.downgrade``); a construct today's language has no form for raises ``Unsupported``.
- ``direct``: the same function given the new words as written, for an engine grown in place in ergostat/modelquery;
- ``MODULE:FUNCTION``: any other engine, called as ``FUNCTION(text, world, values) -> dict``, with the new words as
  written. It raises ``Refused`` (or any exception with a ``reason``) for a query it refuses.

An answer is a dict in today's answer form (``shape``, ``rows``, ``columns``, ``nodes``, ``loops``, ``events``,
``total``, ``series``, ``parts`` ...). Two forms are new, and an engine answers them so:

- a fork, ``as (a ⏎ b)`` (9.8): ``{"shape": "fork", "members": [answer, ...]}``, in the members' order;
- a bare slice, no ``as`` (12): ``{"shape": "slice", "sections": [{"section": "control", **answer}, ...]}``, each
  section named as 12.2's table names it in lower case (dynamics, control, process, parts, items, readings, events,
  runs), and an optional ``"first_ms"``: when the first section was ready, in ms after the request.

``essentials(answer)`` is what the corpus compares: never readings' values, which depend on the clock."""

from __future__ import annotations

import hashlib
import importlib
import os
import time
from dataclasses import dataclass, field
from typing import Any

from . import spelling
from .spelling import Unsupported

ENV = "ALGEBRA_ENGINE"


class Refused(Exception):
    """The engine refused the query: ``reason`` is what it said."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class World:
    """A project with its record, as a page would ask it: ``values`` the page's words ($system, $goal ...)."""
    name: str
    p: Any
    live: Any
    now: float
    since: float
    until: float
    values: dict = field(default_factory=dict)
    facts: Any = None                     # the generator's facts, for a generated model


ALGEBRA = "ergostat.modelquery.answer:algebra"     # the model algebra's engine, grown in place (doc section 20)


def engine_name() -> str:
    """The engine asked: ``ALGEBRA_ENGINE``; unset, the model algebra's own once the installed parser speaks it
    (``parse.ALGEBRA``), else today's (``current``)."""
    got = os.environ.get(ENV, "").strip()
    if got:
        return got
    parse = importlib.import_module("ergostat.modelquery.parse")
    return ALGEBRA if getattr(parse, "ALGEBRA", None) else "current"


def is_current() -> bool:
    return engine_name() == "current"


def _current(text: str, w: World, values: dict) -> dict:
    from ergostat.modelquery import QueryError
    from ergostat.modelquery.answer import answer
    old = spelling.downgrade(text)
    try:
        return answer(w.live, w.p, old, values, w.since, w.until, 60, time.monotonic() + 60)
    except QueryError as e:
        raise Refused(e.reason) from e


def _direct(text: str, w: World, values: dict) -> dict:
    """Today's entry point with the new words as written: for an engine grown in place in ergostat/modelquery."""
    from ergostat.modelquery import QueryError
    from ergostat.modelquery.answer import answer
    try:
        return answer(w.live, w.p, text, values, w.since, w.until, 60, time.monotonic() + 60)
    except QueryError as e:
        raise Refused(e.reason) from e


def _engine():
    name = engine_name()
    if name == "current":
        return _current
    if name == "direct":
        return _direct
    mod, _, fn = name.partition(":")
    return getattr(importlib.import_module(mod), fn or "run")


def run(text: str, w: World, values: dict | None = None, written: bool = False) -> dict:
    """The answer of ``text`` (the new words) on ``w``; ``Refused`` or ``Unsupported`` when there is none.
    ``written``: ask it as written, in today's words (a golden or a saved query), with no spelling between."""
    vals = {**w.values, **(values or {})}
    fn = _direct if written and is_current() else _engine()
    try:
        return fn(text, w, vals)
    except (Refused, Unsupported):
        raise
    except Exception as e:                  # (another engine's own refusal: anything with a reason)
        if hasattr(e, "reason"):
            raise Refused(e.reason) from e
        raise


def outcome(text: str, w: World, values: dict | None = None, written: bool = False) -> dict:
    """``essentials`` of the answer, or ``{"error": reason}``, or ``{"unsupported": why}``: never raises for a query."""
    try:
        return essentials(run(text, w, values, written))
    except Refused as e:
        return {"error": e.reason}
    except Unsupported as e:
        return {"unsupported": str(e)}


# ---------------------------------------------------------------- what is compared
LONG = 40


def _short(xs: list) -> list | dict:
    """A list as is when short, else its count and a digest: goldens stay readable and small."""
    xs = list(xs)
    if len(xs) <= LONG:
        return xs
    return {"n": len(xs), "sha1": hashlib.sha1("\n".join(map(str, xs)).encode()).hexdigest()[:16]}


def drawn(a: dict) -> list[str]:
    return sorted(n["id"] for n in a.get("nodes") or [] if isinstance(n, dict) and not str(n.get("id")).startswith("term:"))


def loops_drawn(a: dict) -> list[str]:
    return sorted(n["id"][4:] for n in a.get("nodes") or [] if isinstance(n, dict) and str(n.get("id")).startswith("sum:"))


def row_ids(a: dict) -> list:
    return sorted({str(r[0]) if isinstance(r, list) and r else str(r.get("id")) if isinstance(r, dict) else str(r)
                   for r in a.get("rows") or []})


def series_names(a: dict) -> list[str]:
    return sorted(f"{s.get('part') or ''}:{s.get('name') or ''}:{s.get('reading', '')}" for s in a.get("series") or []
                  if isinstance(s, dict))


def essentials(a: dict) -> dict:
    """The parts of an answer the corpus compares: its shape, its counts, and the ids it holds."""
    shape = a.get("shape")
    out: dict = {"shape": shape}
    if shape == "fork":
        out["members"] = [essentials(m) for m in a.get("members") or []]
        return out
    if shape == "slice":
        out["sections"] = {s.get("section"): essentials(s) for s in a.get("sections") or []}
        return out
    if isinstance(a.get("parts"), int):
        out["parts"] = a["parts"]
    if shape in ("dynamics", "control", "process"):
        out["nodes"] = _short(drawn(a))
        out["loops"] = loops_drawn(a) if shape == "control" else None
        if shape == "control":
            out["rows"] = [r.get("goal") for r in a.get("rows") or [] if isinstance(r, dict)]
        if shape == "process":
            out["materializations"] = sorted(str(x.get("name", x) if isinstance(x, dict) else x)
                                        for x in a.get("materializations") or [])
        return {k: v for k, v in out.items() if v is not None}
    if shape == "log":
        out["total"] = a.get("total")
        out["events"] = len(a.get("events") or [])
        return out
    if shape == "series":
        out["series"] = _short(series_names(a))
        return out
    if "rows" in a:
        out["of"] = a.get("of")
        out["rows"] = len(a.get("rows") or [])
        out["total"] = a.get("total")
        out["columns"] = [c.get("name") if isinstance(c, dict) else c for c in a.get("columns") or []]
        out["ids"] = _short(row_ids(a))
    return out


def ids(a: dict) -> set:
    """The set an answer holds, for ⊆ and =: a table's first column, a drawing's nodes, a log's events, the series."""
    shape = a.get("shape")
    if shape in ("dynamics", "control", "process"):
        return set(drawn(a))
    if shape == "log":
        return {(e.get("seq"), e.get("id")) for e in a.get("events") or []}
    if shape == "series":
        return set(series_names(a))
    return set(row_ids(a))
