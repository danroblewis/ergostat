"""Reading ``actions:``, an ``ai`` block's ``workdir:``, ``workspace:``, ``read:``, ``tools:`` and ``actions:``, and a
``program`` block's ``workspace:`` and ``actions:`` (SPEC §12k) into the spec, every mistake said with where it was
written. Called by the spec compiler with itself."""

from __future__ import annotations

import itertools
import math
import re
import string

from ..durations import DurationError, parse_duration
from ..spec.ir import BYPASS, GATES, NAME, Action, bypass_kind
from . import operating as op
from . import risk as rk
from . import schedule as sch
from .risk import HIGHEST, THRESHOLD

ACTION_KEYS = {"run", "gate", "class", "args", "timeout", "wait", "in", "description", "fenced", "risk"}
BUILT_IN = ("item", "branch", "workdir", "block", "run")      # what every action's template may name
TOOL = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\(.+\))?$")         # Read, Edit, Bash(python3:*)
SANDBOX_KEYS = ("workdir", "workspace", "read", "tools", "actions", "sees", "drafts")


def actions(c, spec) -> None:
    shaped = []
    for name, m, what in c.named("actions"):
        c.keys(m, ACTION_KEYS, what)
        if not m.get("run"):
            c.err(f"{what}: run: the command it runs, a template ({{branch}}, {{item}}, and its args: filled in, quoted)",
                  m.where, "missing-key")
            continue
        by_state = by_states(c, m.get("gate"))           # (checked once operating: is read: state_maps, below)
        # A map by state: its §12k columns start from auto, so only §12k's own freeze/incident steps tighten it and
        # with neither in force the gate is exactly resolve's cell, never the normal cell's.
        base = by_state.get(sch.DEFAULT, by_state.get(sch.ELSE))
        gates = {"normal": "auto"} if by_state else \
            columns(c, m, "gate", what, cell_of, "auto (run at once), approve (held until the owner approves), "
                    "deny (never run) or {reshape: ACTION} (that smaller action asked for at once, this one held)")
        shapes = {k: g[1] for k, g in gates.items() if isinstance(g, tuple)}      # a reshape cell: approve, for itself
        gates = {k: "approve" if k in shapes else g for k, g in gates.items()}
        gates = rk.schedule(gates.get("normal", "approve"), gates)
        args = m.get("args") or {}
        if not isinstance(args, dict):
            c.err(f"{what}.args: a map of each argument's name to what it is (title: the pull request's title)",
                  m.at("args"), "not-a-map")
            args = {}
        for a in args:
            if not isinstance(a, str) or not NAME.match(a.replace("_", "-")):
                c.err(f"{what}.args: {a!r}: an argument's name is lowercase letters, digits, - and _", m.at("args"), "bad-name")
            elif a in BUILT_IN:
                c.err(f"{what}.args.{a}: {{{a}}} is ergostat's own (the session's), not the session's to say: name it "
                      f"something else", m.at("args"), "reserved-name")
        try:
            used = {f for _, f, _, _ in string.Formatter().parse(str(m["run"])) if f is not None}
        except ValueError as e:
            c.err(f"{what}.run: a command template ({e}); write a literal brace as {{{{ or }}}}", m.at("run"), "bad-template")
            used = set()
        for f in sorted(used - set(args) - set(BUILT_IN)):
            c.err(f"{what}.run: {{{f}}} is neither one of its args: nor ergostat's own ({', '.join(BUILT_IN)})",
                  m.at("run"), "unknown-ref")
        cls = str(m.get("class") or name)
        if not NAME.match(cls):
            c.err(f"{what}.class: a name (lowercase letters, digits and -): the class it is counted in", m.at("class"),
                  "bad-name")
            cls = name
        where, fenced = m.get("in"), m.get("fenced", True)
        if not isinstance(fenced, bool):
            c.err(f"{what}.fenced: true (the default: not run once a later lease is taken on its item, or its own "
                  f"expired) or false (run once approved, whatever became of that lease)", m.at("fenced"), "bad-value")
            fenced = True
        s, ts = risk(c, m, what)
        ts = {k: ts.get(k, ts.get("normal", THRESHOLD)) for k in rk.COLUMNS}      # unwritten: normal's
        plain = (base if base in GATES else "approve") if by_state else gates["normal"]
        spec.actions[name] = Action(name, str(m["run"]), plain, cls, {str(k): str(v) for k, v in args.items()},
                                    c.duration(m, "timeout", what, 120.0), c.duration(m, "wait", what, 300.0),
                                    str(where) if where else None, c.text(m, "description"), m.where, fenced,
                                    s, ts["normal"], gates, ts, shapes, by_state)
        if shapes:
            shaped.append((name, m, what))
    for name, m, what in shaped:
        reshapes(c, spec, name, m.get("gate"), what)


def by_states(c, v) -> dict:
    """A ``gate:`` map read by declared operating state (SPEC §12k, *Gates by declared state*): when the model declares
    states under ``operating:``, or the map has ``else:``. Any other map is by §12k column, as before."""
    body = c.doc.sections.get("operating") or {}
    states = isinstance(body, dict) and any(k != "away-after" for k in body)
    return v if isinstance(v, dict) and (sch.ELSE in v or states) else {}


def state_maps(c, spec) -> None:
    """Each gate by state checked once the states are read (after ``operating:``), each mistake at its line: a key
    neither a state nor ``else`` (``unknown-ref``), a value not a gate (``bad-value``), a declared state left out with no
    ``else`` (``gate-uncovered``), a map in a model that declares no states (``gate-needs-states``). What is refused is
    left out, so it resolves to ``else`` or ``deny``. Any map gate: the bypass kind is built in."""
    known = {sch.DEFAULT, *spec.operating}
    for a in spec.actions.values():
        m = a.states
        if not m:
            continue
        what, at = f"action {a.name}.gate", getattr(m, "at", lambda _: None)
        if not spec.operating:
            c.err(f"{what}: a gate by operating state needs the states declared under operating:", a.where,
                  "gate-needs-states")
        good = {}
        for k, g in m.items():
            if k != sch.ELSE and k not in known:
                c.err(f"{what}.{k}: not an operating state of the model ({', '.join(sorted(known))}) nor else" +
                      c.suggest(str(k), known), at(k) or a.where, "unknown-ref")
            elif g not in GATES:
                c.err(f"{what}.{k}: auto, approve or deny, not {g!r}", at(k) or a.where, "bad-value")
            else:
                good[str(k)] = g
        if sch.ELSE not in m and (left := sorted(known - set(m))):
            c.err(f"{what}: no cell for {', '.join(left)} and no else: write them, or else:", a.where, "gate-uncovered")
        a.states = good or {sch.ELSE: "deny"}
    if any(a.states for a in spec.actions.values()):
        spec.items[BYPASS] = bypass_kind()


def cell_of(g):
    """A gate cell as written: a gate, or ``{reshape: ACTION}`` (as ``("reshape", ACTION)``); None: neither."""
    if isinstance(g, dict) and list(g) == ["reshape"] and isinstance(g["reshape"], str) and NAME.match(g["reshape"]):
        return "reshape", g["reshape"]
    return g if g in GATES else None


def reshapes(c, spec, name: str, m, what: str) -> None:
    """Each reshape cell's target (``bad-reshape`` at its line, the cell left ``approve`` with no reshape): one of the
    ``actions:``, taking no arg the full act does not, and never reshaping again under any state and presence in which
    the full act's own cell is that reshape (each action's column resolved as at a request, ``risk.column``)."""
    full = spec.actions[name]
    for col, to in list(full.reshapes.items()):
        t, why = spec.actions.get(to), None
        if t is None:
            why = f"{to!r} is not one of the actions:" + c.suggest(to, spec.actions)
        elif set(t.args) - set(full.args):
            why = f"{to} takes {', '.join(sorted(set(t.args) - set(full.args)))}, which {name} is not given"
        else:
            hit = [ct for st, pr, named in itertools.product(op.STATES, ("present", "away"), ((), (name,), (to,), (name, to)))
                   for o in [op.Operating(st, pr, None, "", actions=named)]
                   if rk.column(full, o) == col and (ct := rk.column(t, o)) in t.reshapes]
            if hit:
                why = f"{to} reshapes again under {hit[0]} (to {t.reshapes[hit[0]]}): a reshape is followed once, no chains"
        if why:
            c.err(f"{what}.gate.{col}: {why}", m.at(col), "bad-reshape")
            del full.reshapes[col]


def columns(c, m, key: str, what: str, ok, says: str) -> dict:
    """``key:`` as one value (the ``normal`` column) or a map of operating columns (SPEC §12k) to values ``ok`` takes
    (None: refused). Each unknown column or refused value is ``bad-value`` at its line, and left unwritten."""
    v = m.get(key)
    if v is None:
        return {}
    whole = isinstance(v, dict)
    cells, at = (v, getattr(v, "at", lambda _: m.at(key))) if whole else ({"normal": v}, lambda _: m.at(key))
    out = {}
    for k, x in cells.items():
        got = ok(x) if k in rk.COLUMNS else None
        if got is None:
            c.err(f"{what}.{key}" + (f"{f'.{k}' if whole else ''}: {says}, not {x!r}" if k in rk.COLUMNS else
                  f": {k!r} is not an operating column ({', '.join(rk.COLUMNS)})"), at(k), "bad-value")
        else:
            out[k] = got
    return out


def risk(c, m, what: str) -> tuple[int | None, dict]:
    """``risk: {severity: 1..5, threshold: 1 < T ≤ 100}`` (SPEC §12k, ``risk.py``): a floor and a ceiling on each; the
    threshold may be a map by operating column."""
    r = m.get("risk")
    if r is None:
        return None, {}
    if not isinstance(r, dict):
        c.err(f"{what}.risk: a map, {{severity: 1 to 5, threshold: above 1, at most {HIGHEST:g} (default 8)}}", m.at("risk"),
              "not-a-map")
        return None, {}
    c.keys(r, {"severity", "threshold"}, f"{what}.risk")
    s = r.get("severity")
    if isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 5:
        c.err(f"{what}.risk.severity: a whole number from 1 to 5 (how much harm the act can do), not {s!r}",
              r.at("severity"), "bad-value")
        s = 5
    def ok(t):
        return None if isinstance(t, bool) or not isinstance(t, int | float) or not 1 < t <= HIGHEST else float(t)
                                                        # (NaN and ±inf fail the range; a huge int never meets float())
    return s, columns(c, r, "threshold", f"{what}.risk", ok,
                      f"a number above 1 and at most {HIGHEST:g} (the score that steps its gate)")


def operating(c, spec) -> None:
    """``operating: {away-after: 2h}`` (main file only, SPEC §12k, ``operating.py``): how long with no event from the
    owner before they read as away, from 5m to 7d."""
    m, w = c.doc.operating, c.doc.operating_at
    if m is None:
        return
    if not isinstance(m, dict):
        c.err("operating: a map (away-after: 2h)", w, "not-a-map")
        return
    v = m.get("away-after")                             # (every other key: a declared state, ergostat/operating/compile.py)
    if v is None:
        return
    try:
        s = parse_duration(v, "operating.away-after")
    except (DurationError, OverflowError, ValueError):
        s = math.nan
    if not op.AWAY_LEAST <= s <= op.AWAY_MOST:          # (NaN fails it too)
        c.err(f"operating.away-after: a duration from 5m to 7d (how long with no event from the owner before they "
              f"read as away), not {v!r}", m.at("away-after"), "bad-value")
        return
    spec.away_after = s


def blocks(c, spec) -> None:
    """An ``ai`` block's directory and what its session may use: ``workdir:`` (a folder) or ``workspace:`` (a pool, a
    workspace per item); ``read:`` (more folders it may read); ``tools:`` (Claude Code's tools it may use) and
    ``actions:`` (the gated actions it may ask for). ``tools:`` or ``actions:`` puts its session in the sandbox. A
    ``program`` block may name ``workspace:`` (its item's workspace, in its environment) and ``actions:`` (asked for
    with ``ergostat act``); it has no session to sandbox."""
    for b in spec.blocks.values():
        if b.type not in ("ai", "program"):
            continue
        what = f"block {b.name}"
        p = b.params
        if p.get("workdir") is not None and p.get("workspace") is not None:
            c.err(f"{what}: workdir: or workspace:, not both (a workspace is the folder each item's run works in)",
                  b.where, "both-keys")
        if p.get("workdir") is not None and not isinstance(p["workdir"], str):
            c.err(f"{what}.workdir: a folder (from the model's folder, or a whole path)", b.where, "bad-path")
            p.pop("workdir")
        ws = p.get("workspace")
        if ws is not None and str(ws) not in spec.workspaces:
            c.err(f"{what}.workspace: {ws!r} is not a pool under workspaces:" + c.suggest(str(ws), spec.workspaces),
                  b.where, "unknown-ref", f"workspace.{ws}")
            p.pop("workspace")
        for key in ("read", "tools", "actions"):
            v = p.get(key)
            if v is None:
                continue
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
                c.err(f"{what}.{key}: a list" + {"read": " of folders", "tools": " of Claude Code's tools (Read, Edit, "
                      "Bash(python3:*))", "actions": " of the actions: it may ask for"}[key], b.where, "bad-value")
                p.pop(key)
                continue
            p[key] = v
        for t in p.get("tools") or []:
            if not TOOL.match(t) or t.startswith("mcp__"):
                c.err(f"{what}.tools: {t!r}: one of Claude Code's tools, as its permission rules write it (Read, Edit, "
                      f"Bash, Bash(python3:*)); outward acts are actions:, not tools", b.where, "bad-value")
        sv = p.get("sees")
        if sv is not None:                             # read tools served beside its valves (sees.py)
            from .sees import ALL as SEES
            got = [sv] if isinstance(sv, str) else sv
            if b.type != "ai" or not isinstance(got, list) or not all(isinstance(x, str) for x in got):
                c.err(f"{what}.sees: an ai block's read tools, a list of {', '.join(SEES)} (or all)", b.where, "bad-value")
                p.pop("sees")
            else:
                bad = [x for x in got if x != "all" and x not in SEES]
                if bad:
                    c.err(f"{what}.sees: {', '.join(bad)}: not a read tool ({', '.join(SEES)}, or all)", b.where,
                          "bad-value")
                p["sees"] = [x for x in got if x not in bad]
        dv = p.get("drafts")
        if dv is not None:                             # drafting tools served beside its valves (sees.DRAFTS)
            from .sees import DRAFTS
            got = [dv] if isinstance(dv, str) else dv
            bad = [x for x in got if x not in DRAFTS] if isinstance(got, list) else [str(got)]
            if b.type != "ai" or bad:
                c.err(f"{what}.drafts: an ai block's drafting tools, a list of {', '.join(DRAFTS)}"
                      + (f" ({', '.join(map(str, bad))} is not one)" if bad else ""), b.where, "bad-value")
                p.pop("drafts")
            else:
                p["drafts"] = list(got)
        for a in p.get("actions") or []:
            if a not in spec.actions:
                c.err(f"{what}.actions: {a!r} is not one of the actions:" + c.suggest(a, spec.actions), b.where,
                      "unknown-ref", f"action.{a}")
        if b.type == "ai" and "run" in p and p.get("tools") is not None and "session" not in str(p["run"]):
            c.err(f"{what}: tools: are given to the Claude Code session ergostat starts: without run:, or with a run: "
                  f"that starts it through ergostat session (actions: alone its run: may ask for with ergostat act)",
                  b.where, "sandbox-needs-session", "")
