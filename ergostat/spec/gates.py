"""Goals as gates, and blocks sampled by a count (SPEC §8, §9.2, §9.3): the keys any goal and any gated block may carry,
read and checked here so the compiler's own sections stay as they were.

- A goal's ``stall: {by: E, within: N | DURATION}``: missed, its error not better by ``E`` in ``N`` runs of the blocks it
  gates (or over the time), it reads stuck and closes its gates until its reading moves by ``E`` (or its setpoint moves,
  or it is met). ``within`` may be both: ``{runs: N, time: DURATION}``.
- A goal's ``while-missed: G`` (or a list): it is judged only while one of those goals is missed; otherwise it reads met.
- A machine block's ``goal:``: a name, as before; ``{name: G, when: met|missed, until: "<= 2", fresh: true}``; or
  ``{all: [...]}`` / ``{any: [...]}`` of those (gated by several goals). Each gate is an ``onoff`` ergostat puts in front
  of it (``implied``); several are joined by a ``select`` (all: the least of them; any: the most).
- The sampled built-ins (``filter``, ``difference``, ``sample``) take ``each:``: ``{event: TYPE}`` (each event of that
  type recorded), ``{runs: BLOCK}`` (each run of that block that ends) or ``{rise: SIGNAL}`` (each time it turns on)."""

from __future__ import annotations

import re

from .ir import Block, Ref, Setpoint

WHEN = ("missed", "met")
GATE_KEYS = {"name", "when", "until", "fresh"}
STALL_KEYS = {"by", "within", "description"}
SAMPLED = ("filter", "difference", "sample")
STEPPED = (*SAMPLED, "integral", "anneal", "cusum")   # the built-ins whose each: the engine counts (SPEC §9.2)
EACH = ("event", "runs", "rise")


# ---- goals

def stall(c, m, what: str) -> dict | None:
    """A goal's ``stall:``: ``{"by": E, "runs": N | None, "seconds": T | None}``; None when it has none (or a bad one)."""
    raw = m.get("stall")
    if raw is None:
        return None
    w = m.at("stall")
    if not isinstance(raw, dict):
        c.err(f"{what}.stall: {{by: E, within: N}} (N runs of its blocks) or {{by: E, within: 30m}} (a time): missed, its "
              f"error not better by E in that long, it reads stuck", w, "bad-stall")
        return None
    c.keys(raw, STALL_KEYS, f"{what}.stall")
    by = raw.get("by", 0)
    if isinstance(by, bool) or not isinstance(by, int | float) or by < 0:
        c.err(f"{what}.stall.by: 0 or more, in the goal's unit (how much its error must improve to count as progress)",
              raw.at("by") or w, "bad-number")
        return None
    within = raw.get("within")
    runs = secs = None
    if isinstance(within, dict):
        c.keys(within, {"runs", "time"}, f"{what}.stall.within")
        runs, t = within.get("runs"), within.get("time")
        secs = c.duration(within, "time", f"{what}.stall.within") if t is not None else None
    elif isinstance(within, int) and not isinstance(within, bool):
        runs = within
    elif isinstance(within, str):
        secs = c.duration(raw, "within", f"{what}.stall")
    if runs is not None and (isinstance(runs, bool) or not isinstance(runs, int) or runs < 1):
        c.err(f"{what}.stall.within: a whole number of runs, 1 or more", raw.at("within") or w, "bad-number")
        return None
    if runs is None and secs is None:
        c.err(f"{what}.stall.within: N (runs of the blocks it gates), a time (30m), or {{runs: N, time: 30m}}",
              raw.at("within") or w, "bad-stall")
        return None
    return {"by": float(by), "runs": runs, "seconds": secs}


def judged_while(c, m, what: str) -> list[str]:
    """A goal's ``while-missed:``: the goals it is judged under (checked to exist in ``check``)."""
    raw = m.get("while-missed")
    if raw is None:
        return []
    got = raw if isinstance(raw, list) else [raw]
    if not got or not all(isinstance(x, str) and x for x in got):
        c.err(f"{what}.while-missed: a goal's name, or a list of them (judged only while one of them is missed)",
              m.at("while-missed"), "bad-ref")
        return []
    return [x.removeprefix("goal.") for x in got]


# ---- a gated block's goal:

UNTIL_REF = re.compile(r"^\s*(<=|>=|==|<|>)\s*\$\{\s*([^}]*?)\s*\}\s*$")


def release_point(c, raw, at, what: str) -> Setpoint | None:
    """A release point (``until:``): ``"<= 15"``, or one of the model's declared numbers, ``"<= ${param.NAME}"`` or
    ``"<= ${goal.NAME.setpoint}"`` (read when the model is compiled, as an ``expr``'s ``${param.NAME}`` is). Said and
    None when it is neither."""
    sp = Setpoint.parse(raw)
    if sp is not None:
        return sp
    m = UNTIL_REF.match(raw) if isinstance(raw, str) else None
    if m:
        from .modelvalues import NotAValue, canonical, declared_from_doc
        try:
            ref = canonical(m.group(2))
        except NotAValue as e:
            c.err(f"{what}: {e}", at, "bad-setpoint")
            return None
        got = declared_from_doc(c.doc.sections).get(ref)
        if got is None:
            c.err(f"{what}: {ref} is not a declared number of the model (a parameter's value, a goal's setpoint or band)",
                  at, "unknown-ref", ref)
            return None
        return Setpoint(m.group(1), float(got))
    c.err(f"{what}: a setpoint like \"<= 15\" or \"<= ${{param.NAME}}\", quoted", at, "bad-setpoint")
    return None

def block_goal(c, m, what: str, params: dict) -> None:
    """A machine (or onoff) block's ``goal:`` read into ``params``: ``goal`` the first goal's name (as the simple form
    always was), and, for any other form, ``gates`` (each ``{name, when, until, fresh}``) and ``gate`` (all or any)."""
    raw = m.get("goal")
    if raw is None or isinstance(raw, str):
        return
    w = m.at("goal")
    how, items = "all", None
    if isinstance(raw, dict) and ("all" in raw or "any" in raw):
        if len(raw) != 1:
            c.err(f"{what}.goal: all: or any:, one of the two", w, "bad-gate")
            params.pop("goal", None)
            return
        how = "all" if "all" in raw else "any"
        items = raw[how]
        if not isinstance(items, list) or not items:
            c.err(f"{what}.goal.{how}: a list of goals (each a name, or {{name: G, when: met}})", w, "bad-gate")
            params.pop("goal", None)
            return
    elif isinstance(raw, dict):
        items = [raw]
    else:
        c.err(f"{what}.goal: a goal's name, {{name: G, when: met, fresh: true}}, or {{all: [...]}} / {{any: [...]}}", w,
              "bad-gate")
        params.pop("goal", None)
        return
    gates = []
    for i, x in enumerate(items):
        at = f"{what}.goal" + (f".{how}[{i}]" if len(items) > 1 or isinstance(raw, dict) and how in raw else "")
        if isinstance(x, str):
            x = {"name": x}
        elif isinstance(x, dict):
            c.keys(x, GATE_KEYS, at)
        else:
            c.err(f"{at}: a goal's name or {{name: G, when: met|missed, until: \"<= 2\", fresh: true}}", w, "bad-gate")
            continue
        name = x.get("name")
        if not isinstance(name, str) or not name:
            c.err(f"{at}.name: the goal that gates it", w, "missing-key")
            continue
        when = x.get("when", "missed")
        if when not in WHEN:
            c.err(f"{at}.when: missed (it runs while the goal is missed, the usual) or met (it runs while the goal is met)",
                  w, "bad-gate")
            when = "missed"
        until = None
        if x.get("until") is not None:
            until = release_point(c, x["until"], w, f"{at}.until")
            if until is not None and when == "met":
                c.err(f"{at}.until: a release point is for a gate open while its goal is missed", w, "bad-gate")
                until = None
        fresh = x.get("fresh", False)
        if not isinstance(fresh, bool):
            c.err(f"{at}.fresh: true or false (run only on a reading of the goal newer than the end of its last run)", w,
                  "bad-gate")
            fresh = False
        gates.append({"name": name.removeprefix("goal."), "when": when, "until": until, "fresh": fresh})
    if not gates:
        params.pop("goal", None)
        return
    params["goal"] = gates[0]["name"]
    params["gates"] = gates
    params["gate"] = how
    if params.get("until") is not None and gates[0].get("until") is None and len(gates) == 1:
        gates[0]["until"] = params["until"]
    fresh = [g["name"] for g in gates if g["fresh"]]
    if fresh:
        params["fresh"] = fresh


def gates_of(b: Block) -> list[dict]:
    """A block's gates: those written, or its plain ``goal:`` (and ``until:``) as one."""
    if b.params.get("gates"):
        return b.params["gates"]
    return [{"name": b.goal, "when": "missed", "until": b.params.get("until"), "fresh": False}] if b.goal else []


def acts_for(b: Block, goal: str) -> bool:
    """Whether ``b`` runs to bring ``goal`` back: one of its gates opens while that goal is missed (a gate open while it
    is met runs it for something else: saving a model once it is good)."""
    return any(g["name"] == goal and g["when"] == "missed" for g in gates_of(b))


def missed_gate(b: Block) -> str | None:
    """The first goal whose miss runs ``b`` (None: it runs only while its goals are met)."""
    return next((g["name"] for g in gates_of(b) if g["when"] == "missed"), None)


def fresh_goals(b: Block) -> list[str]:
    """The goals whose newest reading must be newer than the end of its last run before it runs again (``fresh: true``)."""
    return list(b.params.get("fresh") or ())


# ---- the sampled built-ins' each:

def each(c, m, what: str, params: dict) -> None:
    """A sampled built-in's ``each:`` as a reference: ``each.event.TYPE``, ``each.runs.BLOCK`` (counts the engine keeps)
    or the signal whose rise it samples on."""
    raw = m.get("each")
    w = m.at("each")
    if raw is None:
        c.err(f"{what}: a {m.get('type')} block needs each: (when it samples its input: {{event: TYPE}}, "
              f"{{runs: BLOCK}} or {{rise: block.X}})", m.where, "missing-key")
        return
    if not isinstance(raw, dict) or len(raw) != 1 or next(iter(raw)) not in EACH:
        c.err(f"{what}.each: one of {{event: TYPE}} (each such event recorded), {{runs: BLOCK}} (each run of it that "
              f"ends) or {{rise: SIGNAL}} (each time it turns on)", w, "bad-each")
        return
    k, v = next(iter(raw.items()))
    if not isinstance(v, str) or not v:
        c.err(f"{what}.each.{k}: a name", w, "bad-each")
        return
    if k == "event":
        params["each"] = Ref("each", "event", v)
    elif k == "runs":
        params["each"] = Ref("each", "runs", v.removeprefix("block."))
    else:
        r = c.ref(v, w, f"{what}.each.rise", ("stock", "flow", "auxiliary", "goal", "block"))
        if r is not None:
            params["each"] = r


def sampled_keys(c, m, what: str, t: str, params: dict) -> None:
    """``filter``'s ``last: N`` or ``alpha: A``; ``difference``'s ``lag: N``."""
    each(c, m, what, params)
    if t == "filter":
        if (m.get("last") is None) == (m.get("alpha") is None):
            c.err(f"{what}: a filter takes last: N (the mean of its last N samples) or alpha: A (each sample moves it A "
                  f"of the way, 0 to 1), one of the two", m.where, "missing-key")
        n = m.get("last")
        if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 1):
            c.err(f"{what}.last: a whole number of samples, 1 or more", m.at("last"), "bad-number")
            params.pop("last", None)
        a = m.get("alpha")
        if a is not None and (isinstance(a, bool) or not isinstance(a, int | float) or not 0 < a <= 1):
            c.err(f"{what}.alpha: over 0 and at most 1", m.at("alpha"), "bad-number")
            params.pop("alpha", None)
    if t == "difference":
        n = m.get("lag", 1)
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            c.err(f"{what}.lag: a whole number of samples back, 1 or more", m.at("lag"), "bad-number")
            params["lag"] = 1


def count_keys(spec) -> dict[str, set[str]]:
    """The counts the engine keeps for the sampled built-ins: event types and blocks, each to the built-ins on it."""
    out: dict[str, set[str]] = {}
    for b in spec.blocks.values():
        for r in (b.params.get("each") if b.type in STEPPED else None, b.params.get("reheat-on")):
            if isinstance(r, Ref):              # (an anneal's reheat-on: counted as its each is)
                out.setdefault(str(r), set()).add(b.name)
    return out


# ---- checks, once every part is known

def check(c, spec) -> None:
    for g in spec.goals.values():
        for w in g.judged_while:
            if w not in spec.goals:
                c.err(f"goal {g.name}.while-missed: {w!r} is not a goal" + c.suggest(w, spec.goals), g.where,
                      "unknown-ref", f"goal.{w}")
            elif w == g.name:
                c.err(f"goal {g.name}.while-missed: not itself", g.where, "bad-ref")
    for b in spec.blocks.values():
        for x in b.params.get("gates") or ():
            if x["name"] not in spec.goals and x["name"] != b.goal:    # (its first: reported with the references)
                c.err(f"block {b.name}.goal: {x['name']!r} is not a goal" + c.suggest(x["name"], spec.goals), b.where,
                      "unknown-ref", f"goal.{x['name']}")
        r = b.params.get("each") if b.type in STEPPED else None
        if isinstance(r, Ref) and r.kind == "each" and r.name == "runs":
            t = spec.blocks.get(r.port)
            if t is None or not t.machine:
                c.err(f"block {b.name}.each.runs: {r.port!r} is not a block that runs (a program, ai or person)"
                      + c.suggest(r.port, spec.blocks), b.where, "unknown-ref", f"block.{r.port}")
        elif isinstance(r, Ref) and r.kind != "each":
            if r.kind == "goal" and r.name not in spec.goals or r.kind == "block" and r.name not in spec.blocks or \
                    r.kind in ("stock", "flow", "auxiliary") and r.name not in spec.measured(r.kind):
                c.err(f"block {b.name}.each.rise: {r} is not in the model", b.where, "unknown-ref", str(r))


# ---- the gates put in front of a machine block

def implied(spec) -> None:
    """A machine block that names its goals runs while its gates are open: ergostat puts an ``onoff`` in front of it for
    each (one per goal, when, release point and stale policy, shared by the blocks that name it), and, for several, a
    ``select`` joining them (the least of them for all:, the most for any:), so the loop is drawn and run like any
    other."""
    made: dict[tuple, str] = {}

    def fresh_name(base: str) -> str:
        name, i = base, 2
        while name in spec.blocks:
            name = f"{base}-{i}"
            i += 1
        return name

    for b in list(spec.blocks.values()):
        if not b.machine:
            continue
        gates = [g for g in gates_of(b) if g["name"] in spec.goals]    # (an unknown goal: reported with the references)
        if not gates:
            continue
        names = []
        for g in gates:
            until = g.get("until")
            key = (g["name"], g["when"], str(until) if until else None, b.on_stale)
            if key not in made:
                name = fresh_name(f"keep-{g['name']}" if g["when"] == "missed" else f"while-{g['name']}-met")
                params = {"goal": g["name"], **({"until": until} if until else {}),
                          **({"when": "met"} if g["when"] == "met" else {})}
                said = "while it is met" if g["when"] == "met" else "while it is missed"
                spec.blocks[name] = Block(name, "onoff", {}, {"out": []}, params, system=b.system, where=b.where,
                                          implied=True, description=f"implied by {b.name}'s goal: {g['name']} ({said})",
                                          on_stale=b.on_stale)
                made[key] = name
            names.append(made[key])
        if len(names) == 1:
            spec.blocks[names[0]].outputs["out"].append(Ref("block", b.name))
            continue
        how = b.params.get("gate", "all")
        sel = fresh_name(f"gate-{b.name}")
        spec.blocks[sel] = Block(sel, "select", {f"g{i + 1}": Ref("block", n) for i, n in enumerate(names)},
                                 {"out": [Ref("block", b.name)]}, {"pick": "min" if how == "all" else "max", "known": True},
                                 system=b.system, where=b.where, implied=True,
                                 description=f"implied by {b.name}'s goal: {how} of {', '.join(g['name'] for g in gates)}")
