"""The model's own numbers, readable wherever an expression is written (SPEC §7b, *The model's numbers everywhere*).

A model writes "5%" once: as a parameter, or as a goal's setpoint, and every other place reads it by name:

- ``param.NAME`` (or ``parameter.NAME``): a parameter's declared value (a duration in hours, as an equation reads it);
- ``goal.NAME.setpoint`` and ``goal.NAME.band`` (its ``tolerance``): the goal's setpoint, as declared, or as a block
  set it while ergostat runs (a cascade's ``out: goal.NAME``);
- ``stock.NAME``, ``flow.NAME`` (its rate per hour) and ``aux.NAME`` (or ``auxiliary.NAME``): the part's value now.

Where each is read:

- a materialization's expressions (``query:``, ``when:``, an event kind's values, a computed field's ``from:``, ``emit:``):
  ``param.*`` and ``goal.*.setpoint/.band`` as **declared**, bound into the expression when the model is compiled (a
  fold must give the same object on every rebuild, so a value that moves as ergostat runs is refused there). The values
  read are in the item index's key, so a changed parameter or setpoint folds the record again;
- ``${REF}`` in a block's ``run:``, ``prompt:`` and a sensor's ``command:``, worked out live as the run starts;
- ``${REF}`` as a value of a ``takes: where:`` (or a sensor's ``where:``), worked out live at each look of the queue;
- in a SQL query (a sensor's, a goal's, a panel's), bound as ``:param_NAME``, ``:goal_NAME_setpoint``,
  ``:goal_NAME_band``, ``:stock_NAME``, ``:flow_NAME``, ``:aux_NAME`` (a hyphen written ``_``): live in a sensor's
  reading, declared on a page.
- in an ``expr`` block's ``expr:``, ``${param.NAME}`` (declared, at compile time; a live part is one of its ``in:``)."""

from __future__ import annotations

import contextvars
import hashlib
import json
import re

ROOTS = {"param": "param", "parameter": "param", "stock": "stock", "flow": "flow", "aux": "auxiliary",
         "auxiliary": "auxiliary", "goal": "goal"}
LIVE = ("stock", "flow", "auxiliary")
GOAL_ATTRS = {"setpoint": "setpoint", "band": "band", "tolerance": "band"}
NAME = r"[a-z][a-z0-9-]*"
REF_TEXT = re.compile(rf"^(param|parameter|stock|flow|aux|auxiliary|goal)\.({NAME})(?:\.(setpoint|band|tolerance))?$")
PLACE = re.compile(r"\$\{\s*([^}]*?)\s*\}")          # ${REF} in a command, a prompt, a where: value


class NotAValue(ValueError):
    """A reference that names nothing of the model, or names it wrongly."""


def canonical(text: str) -> str:
    """``aux.x`` → ``auxiliary.x``, ``parameter.k`` → ``param.k``, ``goal.g.tolerance`` → ``goal.g.band``. NotAValue
    for text that is no reference to the model's numbers."""
    m = REF_TEXT.match(str(text).strip())
    if not m and re.fullmatch(NAME, str(text).strip()):     # ${sigma}: a setting, the stock a goal's adapt: steps
        return f"stock.{str(text).strip()}"
    if not m:
        raise NotAValue(f"{text!r} is not one of the model's numbers: param.NAME, stock.NAME, flow.NAME, aux.NAME, "
                        f"goal.NAME.setpoint or goal.NAME.band")
    root, name, attr = ROOTS[m.group(1)], m.group(2), m.group(3)
    if root == "goal":
        if attr is None:
            raise NotAValue(f"{text}: a goal's number is goal.{name}.setpoint or goal.{name}.band")
        return f"goal.{name}.{GOAL_ATTRS[attr]}"
    if attr is not None:
        raise NotAValue(f"{text}: .{attr} is a goal's (goal.NAME.{attr})")
    return f"{root}.{name}"


def known(spec, ref: str) -> str | None:
    """Why canonical ``ref`` names nothing in ``spec``; None when it names something."""
    kind, name = ref.split(".")[:2]
    table = {"param": getattr(spec, "parameters", {}), "stock": spec.stocks, "flow": spec.flows,
             "auxiliary": spec.auxiliaries, "goal": spec.goals}[kind]
    if name in table:
        return None
    word = {"param": "a parameter", "stock": "a stock", "flow": "a flow", "auxiliary": "an auxiliary", "goal": "a goal"}[kind]
    have = ", ".join(sorted(table)[:12])
    return f"{ref}: {name} is not {word} of the model" + (f" (there are: {have})" if have else "")


# ---- declared values: what the model's files say

def _number(v):
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def declared_from_doc(sections) -> dict:
    """The declared numbers straight from the model's sections (before they are compiled: a materialization is compiled
    before the parameters and goals): ``param.NAME`` and ``goal.NAME.setpoint`` / ``.band``. A value that does not
    read is left out (its own section says why)."""
    from ..durations import DurationError, parse_duration
    from .ir import Setpoint
    out: dict = {}
    for name, m in (sections.get("parameters") or {}).items():
        v = m.get("value") if isinstance(m, dict) else m
        if isinstance(v, str):
            try:
                out[f"param.{name}"] = parse_duration(v, "value") / 3600.0
            except DurationError:
                pass
        elif _number(v) is not None:
            out[f"param.{name}"] = _number(v)
    for name, m in (sections.get("goals") or {}).items():
        if not isinstance(m, dict):
            continue
        hold = m.get("hold")
        sp = Setpoint.parse(hold)
        if sp is None and isinstance(hold, str):
            t = re.match(r"^\s*(<=|>=|==|<|>)\s*(\d+(?:\.\d+)?\s*(?:ms|s|m|h|d|w))\s*$", hold)
            if t:
                try:
                    sp = Setpoint(t.group(1), parse_duration(t.group(2), "hold") / 3600.0)
                except DurationError:
                    sp = None
        if sp is not None:
            out[f"goal.{name}.setpoint"] = sp.value
            out[f"goal.{name}.band"] = _number(m.get("tolerance")) or 0.0
    return out


def declared(spec) -> dict:
    """The declared numbers of a compiled model: each parameter's value, each goal's setpoint and band."""
    out = {f"param.{n}": p.value for n, p in (getattr(spec, "parameters", None) or {}).items() if p.value is not None}
    for n, g in spec.goals.items():
        out[f"goal.{n}.setpoint"] = g.hold.value
        out[f"goal.{n}.band"] = g.tolerance
    return out


def live(spec, signals: dict | None) -> dict:
    """The model's numbers now: the declared ones, each goal's setpoint as it is now (a block may set it), and every
    stock's, flow's and auxiliary's value as the engine last worked it out (absent: not known yet)."""
    out = declared(spec)
    sig = signals or {}
    for n in spec.goals:
        v = sig.get(f"goal.{n}")
        if _number(v) is not None:
            out[f"goal.{n}.setpoint"] = float(v)
    for kind, table in (("stock", spec.stocks), ("flow", spec.flows), ("auxiliary", spec.auxiliaries)):
        for n in table:
            v = sig.get(f"{kind}.{n}")
            if _number(v) is not None:
                out[f"{kind}.{n}"] = float(v)
    return out


# ---- ${REF} in text

def ref_of(raw: str, bare=None) -> str | None:
    """The model's number a ``${...}`` place of a command or prompt names (canonical), or None when it is the shell's
    own (an environment variable, ``${ERGOSTAT_ITEM#ticket/}``, ``${X:-1}``...), passed to it untouched. Only a name in
    one of the model's namespaces (``param.``, ``parameter.``, ``stock.``, ``flow.``, ``aux.``, ``auxiliary.``,
    ``goal.``) is a reference, and NotAValue when written wrongly; a bare name (a setting: its stock) is one only when
    ``bare`` (the model's stock names) has it."""
    s = str(raw).strip()
    head, dot, _ = s.partition(".")
    if dot and head in ROOTS:
        return canonical(s)
    if bare is not None and re.fullmatch(NAME, s) and s in bare:
        return f"stock.{s}"
    return None


def refs_in(text) -> list[str]:
    """The ``${REF}`` places of a text, as written."""
    return PLACE.findall(text) if isinstance(text, str) else []


def text_of(v: float) -> str:
    """A number as a command reads it: a whole number without its point, else as Python writes it shortest."""
    return str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else repr(float(v))


def substitute(text: str, values: dict, quote=None, bare=None) -> tuple[str, list[str]]:
    """``text`` with each ``${REF}`` its number now (``quote``: how a value is written, as ``shlex.quote``), and the
    places it could not fill (no such number, or none known yet): those are left as written. A place that is no
    reference of the model's (``ref_of``: the shell's own ``${VAR}``, ``${VAR#x}``) is left as written and not missing.
    ``bare``: the model's stock names (a bare ``${NAME}`` a setting); None: those ``values`` has."""
    missing: list[str] = []
    if bare is None:
        bare = {k.split(".", 1)[1] for k in values if k.startswith("stock.")}

    def one(m):
        try:
            ref = ref_of(m.group(1), bare)
        except NotAValue:
            missing.append(m.group(1))
            return m.group(0)
        if ref is None:
            return m.group(0)
        v = values.get(ref)
        if v is None:
            missing.append(m.group(1))
            return m.group(0)
        s = text_of(v)
        return quote(s) if quote else s
    return PLACE.sub(one, text), missing


def placeholder(v) -> str | None:
    """The reference of a value that is a ``${REF}`` and nothing else (a ``where:`` value), canonical; else None."""
    if not isinstance(v, str):
        return None
    m = PLACE.fullmatch(v.strip())
    if not m:
        return None
    try:
        return canonical(m.group(1))
    except NotAValue:
        return None


UNKNOWN = object()     # a where: value whose number is not known now: it matches nothing


def where_now(where: dict, values: dict) -> dict:
    """A ``where:`` with each ``${REF}`` value its number now (a number matches a whole number: ``1`` is ``1.0``); one
    not known now matches nothing. The same dict when it has none."""
    if not where or not any(placeholder(v) or (isinstance(v, list) and any(placeholder(x) for x in v))
                            for v in where.values()):
        return where
    def one(v):
        ref = placeholder(v)
        if ref is None:
            return v
        got = values.get(ref)
        return UNKNOWN if got is None else (int(got) if float(got).is_integer() else got)
    out = {}
    for k, v in where.items():
        out[k] = [one(x) for x in v] if isinstance(v, list) else one(v)
    return out


# ---- SQL

def sql_name(ref: str) -> str:
    """``goal.acc.setpoint`` → ``goal_acc_setpoint``; ``auxiliary.x`` → ``aux_x``: the bind parameter's name."""
    kind, _, rest = ref.partition(".")
    return ("aux" if kind == "auxiliary" else kind) + "_" + rest.replace("-", "_").replace(".", "_")


def sql_binds(values: dict) -> dict:
    """The model's numbers as a SQL query binds them (``:param_k``, ``:goal_acc_setpoint``, ``:stock_queue``)."""
    return {sql_name(k): v for k, v in values.items()}


def sql_binds_for(spec, signals: dict | None = None) -> dict:
    """Every number of the model a SQL query may bind, null when not known now (so a query naming one always runs)."""
    names = {f"param.{n}" for n in (getattr(spec, "parameters", None) or {})}
    names |= {f"goal.{n}.{a}" for n in spec.goals for a in ("setpoint", "band")}
    names |= {f"{k}.{n}" for k, t in (("stock", spec.stocks), ("flow", spec.flows), ("auxiliary", spec.auxiliaries))
              for n in t}
    have = live(spec, signals) if signals is not None else declared(spec)
    return {sql_name(r): have.get(r) for r in names}


# ---- folds: the declared numbers bound into a materialization's expressions at compile time

class Binding:
    """What the materializations being compiled may read (the declared numbers), and what they did read (in the item
    index's key: a change folds the record again)."""

    def __init__(self, values: dict):
        self.values = values
        self.reads: dict = {}

    def digest(self) -> str:
        return hashlib.sha1(json.dumps(sorted(self.reads.items()), default=str).encode()).hexdigest()[:16] \
            if self.reads else ""


BINDING: contextvars.ContextVar[Binding | None] = contextvars.ContextVar("ergostat_model_values", default=None)


# ---- an expr block's expr:

def expr_places(text: str) -> tuple[str, dict]:
    """An ``expr:`` with each ``${REF}`` a name of its own (``_m0``...), and those names' references (canonical); a
    place that is no reference is left as written (the expression then does not parse, said by check)."""
    names: dict = {}

    def one(m):
        try:
            ref = canonical(m.group(1))
        except NotAValue:
            return m.group(0)
        name = next((k for k, v in names.items() if v == ref), None) or f"_m{len(names)}"
        names[name] = ref
        return name
    return PLACE.sub(one, text), names


def value_of(spec, ref: str, get=None):
    """One number now: a declared one from the model, a part's (and a goal's setpoint) through ``get`` (Ref → value,
    the engine's), else the declared setpoint. None: not known."""
    from .ir import Ref
    kind, name, *attr = ref.split(".")
    if kind == "param":
        p = (getattr(spec, "parameters", None) or {}).get(name)
        return None if p is None else p.value
    if kind == "goal":
        g = spec.goals.get(name)
        if g is None:
            return None
        if attr and attr[0] == "band":
            return g.tolerance
        v = get(Ref("goal", name)) if get else None
        return g.hold.value if v is None else v
    return get(Ref(kind, name)) if get else None
