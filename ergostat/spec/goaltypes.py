"""Goal types: plugins that say how a goal is held (SPEC §8, *Goal types*; docs/proposals/goal-types.md).

A goal may carry one nested section named by a goal type, holding that type's parameters:

    goals:
      one-fifth:
        share: child.better
        hold: "== 0.2"
        tolerance: 0.05
        adapt: {setting: sigma, scale: log, gain: -0.2, limits: [0.001, 10], each: child.settled}

A goal type is a YAML file: ``goal-type:`` its name, ``params:`` the section's schema, ``one-of:`` groups of params of
which exactly one is given, ``needs:`` what the goal itself must have (``measure``: one of stock, flow, auxiliary,
query, share, mean, variance), ``adds:`` the parts the section implies (any section a model may hold, and
``settings:``: each a stock with the two-way flow ``NAME-steps`` that steps it) with ``${goal}``, ``${goal.KEY}`` (the
goal's own keys), ``${PARAM}`` and ``${dir}`` (the type's folder) filled in, and ``reading:`` how to read it. The built-in
types are ergostat's (``ergostat/library/goal-types/``); an owner's own are declared in the main file's ``goal-types:``
map, by name and path, and used like a built-in.

The parts are expanded when the model is read, after every file and ``uses:``, so everything after (compile, check,
the engine, the diagrams) sees ordinary parts. Each is marked made by its goal (``MadeBy``: invariant 11, told apart
from what the owner declared), is in the goal's system, and is never written into the owner's YAML: removing the
section removes them. A name the owner already declared is an error, never merged."""

from __future__ import annotations

import re
from pathlib import Path

from .load import Map, Problem, Where

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "library" / "goal-types"
TYPE_KEYS = {"goal-type", "description", "params", "one-of", "needs", "let", "adds", "reading"}
PARAM_KEYS = {"type", "values", "default", "required", "description", "kinds"}
PARAM_TYPES = ("number", "name", "ref", "list", "event-kind", "text", "duration", "bool", "map")
ADDS = ("settings", "stocks", "flows", "auxiliaries", "parameters", "blocks", "materializations", "goals", "goal")
MEASURES = ("stock", "flow", "auxiliary", "variable", "query", "share", "mean", "variance")
NAME = re.compile(r"^[a-z][a-z0-9-]*$")
VAR = re.compile(r"\$\{([a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)?)\}")
WHOLE = re.compile(r"^\$\{([a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)?)\}$")
REF = re.compile(r"^(goal|stock|flow|auxiliary|block)\.([a-z][a-z0-9-]*)$")
FALSE = (None, "", False, [], {})


class MadeBy(Where):
    """Where a part a goal type made was asked for: the goal's line, and which goal and type made it."""

    def __init__(self, file, line: int, goal: str, goal_type: str):
        super().__init__(file, line)
        self.goal, self.goal_type = goal, goal_type
        self.made_by = f"goal.{goal} ({goal_type})"

    def __str__(self) -> str:
        return f"{self.file.name}:{self.line} (goal {self.goal}: {self.goal_type})"


class GoalType:
    def __init__(self, name: str, path: Path, body: dict, builtin: bool):
        self.name, self.path, self.body, self.builtin = name, path, body, builtin
        self.params: dict = body.get("params") or {}
        self.one_of: list = body.get("one-of") or []
        self.needs = body.get("needs")
        self.adds: dict = body.get("adds") or {}
        self.description = str(body.get("description") or "")
        self.reading = str(body.get("reading") or "")


def _read(path: Path, problems: list, name: str | None, builtin: bool, at: Where | None) -> GoalType | None:
    from .load import read_file
    errs: list = []
    data = read_file(path, errs) if path.is_file() else None
    problems += errs
    if data is None:
        if not errs:
            problems.append(Problem("error", f"goal-types: {name}: no such file {path}", at, "goal-type-missing"))
        return None
    w = getattr(data, "where", None) or Where(path, 1)
    def bad(msg):
        problems.append(Problem("error", f"goal type {name or path.stem} ({path.name}): {msg}", w, "bad-goal-type"))
    if not isinstance(data, dict):
        bad("a map: goal-type, params, adds ...")
        return None
    if set(data) - TYPE_KEYS:
        bad(f"unknown key {sorted(set(data) - TYPE_KEYS)[0]!r} (known: {', '.join(sorted(TYPE_KEYS))})")
        return None
    own = str(data.get("goal-type") or path.stem)
    if name is not None and own != name:
        bad(f"says goal-type: {own}, and is declared as {name}: one name")
        return None
    params = data.get("params") or {}
    if not isinstance(params, dict):
        bad("params: a map of each parameter to its {type, default, required, description}")
        return None
    for p, spec in params.items():
        if not NAME.match(str(p)) or not isinstance(spec, dict) or set(spec) - PARAM_KEYS or \
                (spec.get("type") is not None and spec.get("type") not in PARAM_TYPES):
            bad(f"params.{p}: {{type: one of {', '.join(PARAM_TYPES)}, or values: [...]; default, required, description}}")
            return None
    one_of = data.get("one-of") or []
    if not isinstance(one_of, list) or not all(isinstance(g, list) and all(x in params for x in g) for g in one_of):
        bad("one-of: a list of groups of its params ([[setting], [sets]]): exactly one group is given")
        return None
    let = data.get("let") or {}
    if not isinstance(let, dict) or not all(NAME.match(str(k)) and k not in params for k in let):
        bad("let: a map of names (none a param's) to values made from the params, ${...} and {if, equals, value, else}")
        return None
    adds = data.get("adds") or {}
    if not isinstance(adds, dict) or set(adds) - set(ADDS):
        bad(f"adds: a map of model sections ({', '.join(ADDS)})")
        return None
    return GoalType(own, path, data, builtin)


def builtins(problems: list) -> dict[str, GoalType]:
    out = {}
    for path in sorted(BUILTIN_DIR.glob("*.yaml")):
        t = _read(path, problems, None, True, None)
        if t is not None:
            out[t.name] = t
    return out


def available(doc) -> dict[str, GoalType]:
    """The goal types a model can see: the built-ins, and its own ``goal-types:`` (its own over a built-in's name)."""
    got = getattr(doc, "_goal_types", None)
    if got is not None:
        return got
    got = builtins(doc.problems)
    decl, at = doc.goal_types or {}, doc.goal_types_at
    if not isinstance(decl, dict):
        doc.problems.append(Problem("error", "goal-types: a map of each goal type's name to its file "
                                    "(retry-budget: ./goal-types/retry-budget.yaml)", at, "bad-goal-types"))
        decl = {}
    for name, rel in decl.items():
        w = decl.at(name) if hasattr(decl, "at") else at
        if not NAME.match(str(name)) or not isinstance(rel, str):
            doc.problems.append(Problem("error", f"goal-types: {name}: a name (lowercase, -) and the path of its file",
                                        w, "bad-goal-types"))
            continue
        t = _read((doc.root / rel).resolve(), doc.problems, str(name), False, w)
        if t is not None:
            got[str(name)] = t
    doc._goal_types = got
    return got


def _check(t: GoalType, given, goal: str, gm: Map, w) -> tuple[dict, list[str]]:
    """The section's values (defaults filled) and what is wrong with it, each said naming both levels."""
    errs = []
    head = f"goal {goal}: {t.name}"
    if not isinstance(given, dict):
        return {}, [f"{head}: a map of its parameters ({', '.join(t.params)})"]
    for k in given:
        if k not in t.params:
            errs.append(f"{head}: unknown key {k!r} (known: {', '.join(t.params)})")
    vals = {}
    for p, ps in t.params.items():
        v = given.get(p, ps.get("default"))
        if v is None:
            if ps.get("required"):
                errs.append(f"{head}: needs {p}: ({ps.get('description') or ps.get('type') or 'its value'})")
            vals[p] = None
            continue
        typ, why = ps.get("type"), None
        if ps.get("values") is not None and v not in ps["values"]:
            why = f"one of {', '.join(map(str, ps['values']))}"
        elif typ == "number" and (isinstance(v, bool) or not isinstance(v, int | float)):
            why = "a number"
        elif typ == "name" and not (isinstance(v, str) and NAME.match(v)):
            why = "a name: lowercase letters, digits and -, starting with a letter"
        elif typ == "ref":
            kinds = ps.get("kinds") or ["goal", "stock", "flow", "auxiliary", "block"]
            if isinstance(v, str) and NAME.match(v) and len(kinds) == 1:
                v = f"{kinds[0]}.{v}"
            m = REF.match(str(v)) if isinstance(v, str) else None
            if not m or m.group(1) not in kinds:
                why = f"a reference, {' or '.join(k + '.NAME' for k in kinds)}"
        elif typ == "list" and not isinstance(v, list):
            why = "a list"
        elif typ == "map" and not isinstance(v, dict):
            why = "a map"
        elif typ == "bool" and not isinstance(v, bool):
            why = "true or false"
        elif typ == "event-kind" and not (isinstance(v, str) and re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.:/-]*$", v)):
            why = "an event type (child.settled)"
        elif typ in ("text", "duration") and (isinstance(v, bool) or not isinstance(v, str | int | float)):
            why = "a text"
        if why:
            errs.append(f"{head}.{p}: {why}")
        vals[p] = v
    if t.one_of:
        hit = [g for g in t.one_of if any(given.get(x) is not None for x in g)]
        if len(hit) != 1:
            say = " or ".join(", ".join(g) for g in t.one_of)
            errs.append(f"{head}: give one of {say}" + (" (not more than one)" if hit else ""))
    if t.needs == "measure" and not any(gm.get(k) is not None for k in MEASURES):
        errs.append(f"goal {goal}: {t.name} needs the goal's measure: stock:, flow:, auxiliary:, query:, share:, mean: or "
                    f"variance:")
    elif t.needs in ("stock", "flow", "auxiliary") and gm.get(t.needs) is None:
        errs.append(f"goal {goal}: {t.name} needs a goal on a {t.needs} ({t.needs}:)")
    return vals, errs


def _fill(x, env: dict):
    """``x`` with each ``${NAME}`` its value: a whole value takes the value as it is (a number, a list; None drops the
    key), a part of a text its text. A map with ``if: ${X}`` is kept only when X is set; ``{if: C, value: V, else:
    E}`` is V or E (with ``equals: X``, V when C is X). A ``${...}`` naming nothing here is left as written (a block's
    ``${stock.x}``)."""
    if isinstance(x, dict):
        if "if" in x:
            cond = _fill(x["if"], env)
            if set(x) <= {"if", "equals", "value", "else"} and "value" in x:
                yes = cond == _fill(x["equals"], env) if "equals" in x else cond not in FALSE
                return _fill(x["value"], env) if yes else _fill(x.get("else"), env)
            if cond in FALSE:
                return None
            x = {k: v for k, v in x.items() if k != "if"}
        out = {}
        for k, v in x.items():
            kk = _fill(k, env) if isinstance(k, str) else k
            vv = _fill(v, env)
            if vv is not None and kk not in FALSE:
                out[kk] = vv
        return out
    if isinstance(x, list):
        return [y for y in (_fill(v, env) for v in x) if y is not None]
    if isinstance(x, str):
        m = WHOLE.match(x)
        if m and m.group(1) in env:
            return env[m.group(1)]
        return VAR.sub(lambda m: ("" if env[m.group(1)] is None else str(env[m.group(1)])) if m.group(1) in env
                       else m.group(0), x)
    return x


def _as_map(x, where):
    if isinstance(x, dict):
        m = Map({k: _as_map(v, where) for k, v in x.items()})
        m.where, m.lines = where, {k: where for k in x}
        return m
    if isinstance(x, list):
        return [_as_map(v, where) for v in x]
    return x


def expand(doc, put) -> None:
    """Every goal's goal-type section expanded into the parts it adds (SPEC §8, *Goal types*); the section taken off
    the goal, which then compiles as any goal. Errors name the goal and the type."""
    from .compile import GOAL_KEYS
    goals = doc.sections.get("goals") or {}
    doc.goal_made = {}
    if not any(isinstance(m, dict) and set(m) - GOAL_KEYS for m in goals.values()) and not doc.goal_types:
        return
    types = available(doc)
    for goal, gm in list(goals.items()):
        if not isinstance(gm, dict):
            continue
        extra = [k for k in gm if k not in GOAL_KEYS]
        sections = [k for k in extra if k in types]
        for k in extra:
            if k not in types and isinstance(gm[k], dict):
                doc.problems.append(Problem("error", f"goal {goal}: no goal type {k!r} (known: "
                                            f"{', '.join(sorted(types)) or 'none'}; an owner's own are declared in "
                                            f"goal-types:)", gm.at(k), "unknown-goal-type", f"goal.{goal}"))
                del gm[k]
        if not sections:
            continue
        if len(sections) > 1:
            doc.problems.append(Problem("error", f"goal {goal}: one goal type a goal ({', '.join(sections)} are "
                                        f"{len(sections)})", gm.at(sections[1]), "two-goal-types", f"goal.{goal}"))
        key = sections[0]
        t, given, at = types[key], gm[key], gm.at(key) or gm.where
        for k in sections:
            del gm[k]
        vals, errs = _check(t, given, goal, gm, at)
        for e in errs:
            doc.problems.append(Problem("error", e, at, "bad-goal-section", f"goal.{goal}"))
        if errs:
            continue
        env = {**vals, "goal": goal, "dir": str(t.path.parent),
               **{f"goal.{k}": v for k, v in gm.items() if isinstance(k, str) and NAME.match(k)}}
        for k, v in (t.body.get("let") or {}).items():         # values made from the params, in order
            env[k] = _fill(v, env)
        adds = _fill(t.adds, env) or {}
        has_measure = any(gm.get(k) is not None for k in MEASURES)
        for k, v in (adds.get("goal") or {}).items():          # keys the goal takes when it gives none of its own
            if gm.get(k) is not None or (has_measure and k in (*MEASURES, "source")):
                continue
            gm[k] = v
            if hasattr(gm, "lines"):
                gm.lines[k] = at
        w0 = gm.where or at
        w = MadeBy(w0.file, w0.line, goal, t.name) if w0 is not None else None
        defaults = dict(doc.defaults.get(("goals", goal)) or {})
        if gm.get("system") is not None:
            defaults["system"] = gm["system"]
        made = []
        parts: list[tuple[str, str, dict]] = []
        for name, s in (adds.get("settings") or {}).items():     # a setting: its stock, and the flow that steps it
            s = s if isinstance(s, dict) else {}
            parts.append(("stocks", name, {k: v for k, v in s.items() if k in ("unit", "description", "limit")}))
            parts.append(("flows", f"{name}-steps", {"to": name, "two-way": True,
                                                     "description": f"the steps goal {goal}'s {t.name} makes to {name}"}))
        for section in ADDS[1:-1]:
            for name, entry in (adds.get(section) or {}).items():
                parts.append((section, name, entry if isinstance(entry, dict) else {}))
        for section, name, entry in parts:
            if not isinstance(name, str) or not NAME.match(name):
                doc.problems.append(Problem("error", f"goal {goal}: {t.name} adds {section} {name!r}, which is not a "
                                            f"name", at, "bad-goal-section", f"goal.{goal}"))
                continue
            if (section, name) in doc.defined:
                doc.problems.append(Problem(
                    "error", f"goal {goal}: {t.name} adds {section[:-1] if section != 'auxiliaries' else 'auxiliary'} "
                    f"{name}, and the model declares one (at {doc.defined[(section, name)]}): rename one", at,
                    "goal-type-clash", f"goal.{goal}"))
                continue
            if defaults.get("system") and "system" not in entry and section != "materializations":
                entry = {**entry, "system": defaults["system"]}
            put(section, name, _as_map(entry, w), w, defaults)
            made.append(f"{section}.{name}")
        doc.goal_made[goal] = {"type": t.name, "path": str(t.path), "builtin": t.builtin, "values": vals,
                               "made": made, "reading": _fill(t.reading, env) if t.reading else ""}
