"""A materialization's fields (SPEC §5a): what an object is, each field's type and how values from events fold into it.

``fields: {NAME: {type, values, fold, description}}``. A type is ``text``, ``number``, ``integer``, ``boolean``, ``time``,
``duration``, ``map`` or ``list of T`` (left out: any value); ``values: [a, b, ...]`` lists the only values a field may
hold (text: a state's states). A fold is how a value an event
gives combines with the field's: ``replace`` (the default: newest by event time wins), ``first`` (the earliest by event
time), ``add``, ``min``, ``max``, ``append`` / ``append(N)``, ``union``, ``merge``, ``count``, ``mean``, ``variance``,
``stdev``, ``rms``, or a model's own function. ``from: EXPR`` makes a field computed: worked out from the object's
other fields after each event is folded (compile.py orders them, handlers.apply_event evaluates them), never told by
an event. An events entry's plain value is folded by its field's rule; a fold call
in it (``set(...)``, ``add(...)``) is that kind's own rule for the field."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime

BASE = ("text", "number", "integer", "boolean", "time", "duration", "map")
FOLDS = ("replace", "first", "add", "min", "max", "append", "union", "merge", "count", "mean", "variance", "stdev", "rms")
NUMERIC = ("number", "integer", "duration")
FITS = {                                         # a fold, and the types it fits (None: any type)
    "replace": None, "set": None, "first": None, "unset": None,
    "add": ("number", "integer", "duration", "list"), "ewma": ("number", "list"), "argmax": ("map",),
    "argmin": ("map",), "top": ("list",), "bottom": ("list",), "min": ("number", "integer", "time", "duration", "text"),
    "max": ("number", "integer", "time", "duration", "text"), "append": ("list",), "union": ("list",),
    "remove": ("list",), "merge": ("map",), "count": ("integer", "number"), "mean": ("number", "list"),
    "variance": ("number", "list"), "stdev": ("number", "list"), "rms": ("number", "list")}   # (a list: element by element)
CALL = {"replace": "set", "add": "add"}          # a fold's function in an expression (else its own name)
_LIST_OF = re.compile(r"^\s*list\s+of\s+(.+)$", re.S)
_APPEND = re.compile(r"^\s*append\s*\(\s*(\d+)\s*\)\s*$")


class BadField(ValueError):
    def __init__(self, msg: str, code: str = "bad-field"):
        super().__init__(msg)
        self.code = code


@dataclass
class Type:
    base: str | None                 # None: any value; "list", "values" (only those), or one of BASE
    of: Type | None = None           # a list's members
    values: list = field(default_factory=list)   # values: the only ones it may hold, in order

    def __str__(self) -> str:
        if self.base is None:
            return "any"
        if self.base == "list":
            return f"list of {self.of}"
        if self.base == "values":
            return "text (values: " + ", ".join(self.values) + ")"
        return self.base

    def fits(self, v) -> bool:
        """Whether value ``v`` is one of this type's (null always is: the field is empty)."""
        b = self.base
        if v is None or b is None:
            return True
        if b == "text":
            return isinstance(v, str)
        if b == "number":
            return isinstance(v, (int, float)) and not isinstance(v, bool)
        if b == "integer":
            return type(v) is int or (isinstance(v, float) and v.is_integer())
        if b == "boolean":
            return isinstance(v, bool)
        if b == "time":
            return (isinstance(v, (int, float)) and not isinstance(v, bool)) or (isinstance(v, str) and seconds(v) is not None)
        if b == "duration":
            return (isinstance(v, (int, float)) and not isinstance(v, bool)) or isinstance(v, str)
        if b == "map":
            return isinstance(v, dict)
        if b == "list":
            return isinstance(v, list) and all(self.of.fits(x) for x in v)
        if b == "values":
            return isinstance(v, str) and v in self.values
        return True


def seconds(v) -> float | None:
    """A time as seconds since the epoch: a number as it is, ISO 8601 text read; None when it is neither."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if not isinstance(v, str) or not v[:4].isdigit():
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        from datetime import timezone
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def narrowest(values) -> str | None:
    """The narrowest type every one of these values fits, as ``type:`` says it (``materialization try`` and ``review`` say it
    of a field with none, the judge asks for it): integer before number; boolean; time for ISO 8601 text; text; map;
    ``list of T`` (T its members' narrowest, ``list`` when they have none or mix). None when there are no values, or
    they mix kinds no type holds (left ``any``)."""
    vs = [v for v in values if v is not None]
    if not vs:
        return None
    if all(isinstance(v, bool) for v in vs):
        return "boolean"
    if all(type(v) is int for v in vs):
        return "integer"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vs):
        return "number"
    if all(isinstance(v, str) for v in vs):
        iso = all(("-" in v or ":" in v) and seconds(v) is not None for v in vs)
        return "time" if iso else "text"
    if all(isinstance(v, dict) for v in vs):
        return "map"
    if all(isinstance(v, list) for v in vs):
        of = narrowest([x for v in vs for x in v])
        return f"list of {of}" if of else "list"
    return None


def parse_type(raw) -> Type:
    if raw is None:
        return Type(None)
    if not isinstance(raw, str):
        raise BadField(f"{raw!r} is not a type ({', '.join(BASE)}, list of T; values: [a, b] for the only values)",
                       "bad-type")
    t = raw.strip()
    if t in BASE:
        return Type(t)
    if m := _LIST_OF.match(t):
        return Type("list", of=parse_type(m.group(1)))
    if t == "list":
        return Type("list", of=Type(None))
    raise BadField(f"{raw!r} is not a type ({', '.join(BASE)}, list of T; values: [a, b] for the only values)",
                   "bad-type")


ABOUT = ("content", "process")     # what a field is about (a field's ``about:``; none: inferred, modelquery/content.py)


@dataclass
class Field:
    name: str
    type: Type
    fold: str = "replace"            # one of FOLDS, or a model's own function's name
    bound: int | None = None         # append(N): the last N kept
    description: str = ""
    expr: str = ""                   # from: its expression over the object's other fields (computed: never folded)
    about: str = ""                  # content (what the item says or is about) or process (what the loop keeps to run
    #                                  it: counters, leases, health); "" not declared (inferred: modelquery/content.py)
    computed: object = field(default=None, compare=False)   # that expression compiled (handlers.Value), by compile.py

    def spec(self) -> dict:
        return {"type": "text" if self.type.base == "values" else str(self.type),
                **({"values": list(self.type.values)} if self.type.base == "values" else {}),
                "fold": self.fold + (f"({self.bound})" if self.bound else ""),
                **({"from": self.expr} if self.expr else {}),
                **({"description": self.description} if self.description else {}),
                **({"about": self.about} if self.about else {})}


def fits(fold: str, t: Type) -> bool:
    """Whether fold rule ``fold`` fits type ``t`` (a model's own function fits any)."""
    ok = FITS.get(fold)
    return ok is None or t.base is None or t.base in ok


def parse_field(name: str, raw, functions: dict) -> Field:
    """A ``fields:`` entry: ``{type, values, fold, description}``, a type alone (``text``), or nothing (any value,
    replace). ``values: [a, b]`` is the only values it may hold (text)."""
    if raw is None or isinstance(raw, str) and not raw.strip():
        return Field(name, Type(None))
    if isinstance(raw, str):
        return Field(name, parse_type(raw))
    if not isinstance(raw, dict):
        raise BadField(f"{json.dumps(raw, default=str)[:60]}: a field is {{type, values, fold, from, description}}")
    bad = set(raw) - {"type", "values", "fold", "from", "description", "about"}
    if bad:
        raise BadField(f"{', '.join(sorted(map(str, bad)))}: a field says only type, values, fold, from, description "
                       "and about")
    about = raw.get("about")
    if about not in (None, "", *ABOUT):
        raise BadField(f"about: {about!r}: a field is about the item's content (what it says or is about) or its "
                       "process (what the loop keeps to run it: a counter, a lease, health)", "bad-about")
    expr = raw.get("from")
    if expr is not None:
        if not isinstance(expr, str) or not expr.strip():
            raise BadField("from: an expression of the object's other fields giving its value (running < desired)",
                           "bad-computed")
        if raw.get("fold") not in (None, "", "replace"):
            raise BadField(f"fold: a computed field (from:) is worked out from the others after each event, never "
                           f"folded: no fold: {raw.get('fold')}", "bad-computed")
    if "values" in raw:
        vals = raw["values"]
        if not isinstance(vals, list) or not vals or not all(isinstance(x, (str, int, float)) and not isinstance(x, bool)
                                                             for x in vals):
            raise BadField("values: a list of the only values it may hold ([pending, running, done])", "bad-type")
        if raw.get("type") not in (None, "text"):
            raise BadField(f"values: are text; a field with values is not a {raw.get('type')}", "bad-type")
        t = Type("values", values=[str(x) for x in vals])
    else:
        t = parse_type(raw.get("type"))
    fold, bound = str(raw.get("fold") or "replace").strip(), None
    if m := _APPEND.match(fold):
        fold, bound = "append", int(m.group(1))
        if bound < 1:
            raise BadField("append(N): N is 1 or more", "bad-fold")
    if fold not in FOLDS and fold not in functions:
        raise BadField(f"fold: {fold!r} is not a fold ({', '.join(FOLDS)}, append(N), or one of the model's functions)",
                       "unknown-function")
    if not fits(fold, t):
        raise BadField(f"fold: {fold} does not fit a {t} (it folds {', '.join(FITS[fold])})", "bad-fold")
    return Field(name, t, fold, bound, str(raw.get("description") or ""), expr.strip() if expr is not None else "",
                 about=str(about or ""))


def wrapped(f: Field, text: str) -> str:
    """A plain value's expression folded by its field's rule: ``data.x`` for a field that adds is ``add(data.x)``."""
    if f.fold == "replace":
        return text
    if f.fold == "append" and f.bound:
        return f"append({text}, {f.bound})"
    return f"{CALL.get(f.fold, f.fold)}({text})"


def literal_text(v) -> str | None:
    """A YAML constant as an expression's text (None: a list or a map, which no expression writes)."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return repr(v)
    return None
