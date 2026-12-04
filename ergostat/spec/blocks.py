"""The built-in blocks (SPEC §9.2): small functions ergostat computes itself on every reading of
their inputs. Each keeps the little state it needs (a hysteresis latch, a delay line, a count).

A block is stepped with ``get``, which returns a signal's current value (None: not known yet),
and the time. It returns its output, or None while it cannot say."""

from __future__ import annotations

import ast
import math
import operator
import time as _time
from collections import deque

from .ir import Block, Ref, Setpoint, Spec


class ExprError(Exception):
    pass


class TableError(Exception):
    pass


# ---- expressions: arithmetic only, no names but the block's own inputs

FUNCS = {"min": min, "max": max, "abs": abs, "round": round, "sqrt": math.sqrt, "floor": math.floor, "ceil": math.ceil,
         "log": math.log, "exp": math.exp}
BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq,
       ast.NotEq: operator.ne}


def compile_expr(text: str) -> ast.Expression:
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise ExprError(f"not an expression ({e.msg})") from None
    for node in ast.walk(tree):
        ok = isinstance(node, ast.Expression | ast.BinOp | ast.UnaryOp | ast.Compare | ast.BoolOp | ast.IfExp | ast.Call |
                        ast.Name | ast.Constant | ast.Load | ast.operator | ast.unaryop | ast.cmpop | ast.boolop)
        if not ok:
            raise ExprError(f"{type(node).__name__} is not allowed: arithmetic, comparisons, and/or, x if c else y, "
                            f"and {', '.join(FUNCS)}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in FUNCS):
            raise ExprError(f"only these functions: {', '.join(FUNCS)}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, int | float):
            raise ExprError("only numbers")
        unary = isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd | ast.Not)
        if isinstance(node, ast.BinOp | ast.UnaryOp) and type(node.op) not in BIN and not unary:
            raise ExprError(f"operator {type(node.op).__name__} is not allowed")
    return tree


def expr_names(tree: ast.Expression) -> set[str]:
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - calls


def eval_expr(tree, env: dict) -> float:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            if n.id not in env:
                raise ExprError(f"{n.id} is not one of its inputs")
            return env[n.id]
        if isinstance(n, ast.BinOp):
            return BIN[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else (not v) if isinstance(n.op, ast.Not) else v
        if isinstance(n, ast.Compare):
            left = ev(n.left)
            for op, right in zip(n.ops, n.comparators, strict=True):
                r = ev(right)
                if not CMP[type(op)](left, r):
                    return 0
                left = r
            return 1
        if isinstance(n, ast.BoolOp):
            vals = [ev(v) for v in n.values]
            return (all(vals) if isinstance(n.op, ast.And) else any(vals)) and 1 or 0
        if isinstance(n, ast.IfExp):
            return ev(n.body) if ev(n.test) else ev(n.orelse)
        if isinstance(n, ast.Call):
            return FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ExprError(type(n).__name__)
    return float(ev(tree))


# ---- tables

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def read_table(kind: str, raw):
    """A lookup's points (x → y, sorted), or a schedule's (minute of the week → value)."""
    if kind == "lookup":
        pts = list(raw.items()) if isinstance(raw, dict) else raw if isinstance(raw, list) else None
        if not pts:
            raise TableError("points, as a map (0: 0, 100: 5) or a list of [x, y]")
        out = []
        for p in pts:
            try:
                x, y = p
                out.append((float(x), float(y)))
            except (TypeError, ValueError):
                raise TableError(f"{p!r} is not a point: x and y, both numbers") from None
        return sorted(out)
    if not isinstance(raw, dict) or not raw:
        raise TableError('times to values: "09:00": 5, "18:00": 1 (daily), or "mon 09:00": 5 (weekly)')
    out = []
    for k, v in raw.items():
        words = str(k).split()
        days = list(range(7))
        if len(words) == 2:
            d = words[0].lower()[:3]
            if "-" in words[0]:
                a, b = (x.lower()[:3] for x in words[0].split("-", 1))
                if a not in DAYS or b not in DAYS:
                    raise TableError(f"{k}: days are mon..sun")
                days = list(range(DAYS.index(a), DAYS.index(b) + 1))
            elif d in DAYS:
                days = [DAYS.index(d)]
            else:
                raise TableError(f"{k}: days are mon..sun")
            words = words[1:]
        try:
            h, m = (int(x) for x in words[0].split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
            val = float(v)
        except (ValueError, AssertionError, IndexError, TypeError):
            raise TableError(f"{k}: {v!r}: a time HH:MM and a number") from None
        for d in days:
            out.append((d * 1440 + h * 60 + m, val))
    return sorted(out)


def schedule_value(table, now: float) -> float:
    lt = _time.localtime(now)
    minute = lt.tm_wday * 1440 + lt.tm_hour * 60 + lt.tm_min
    before = [v for t, v in table if t <= minute]
    return before[-1] if before else table[-1][1]          # before the first entry: last week's last


def lookup_value(table, x: float) -> float:
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 != x0 else y1
    return table[-1][1]


# ---- the blocks

class Builtin:
    def __init__(self, block: Block, spec: Spec):
        self.b, self.spec = block, spec
        self.out: float | None = None
        self.changed_at: float | None = None
        self.p = block.params

    def first(self, get) -> float | None:
        refs = list(self.b.inputs.values())
        return get(refs[0]) if refs else None

    def step(self, get, now: float) -> float | None:
        v = self.compute(get, now)
        if v is not None and (self.out is None or v != self.out):
            self.changed_at = now
        if v is not None:
            self.out = v
        return self.out if v is None and self.keeps() else v

    def keeps(self) -> bool:
        """Whether its last output stands while an input is unknown (a latch does; arithmetic does not)."""
        return False

    def compute(self, get, now: float) -> float | None:
        raise NotImplementedError


class OnOff(Builtin):
    """On while its goal is off; off again once the goal's value is back to ``until`` (or the goal
    holds). ``min-on`` and ``min-off`` keep it from chattering. With ``when: met``, on while the goal is met instead.
    A goal that reads stuck (its ``stall:``, SPEC §8) closes it at once, whatever its ``min-on``."""

    def keeps(self):
        return True

    def compute(self, get, now):
        g = self.spec.goals[self.b.goal]
        off = get(Ref("goal", g.name, "off"))
        y = get(g.of)                                      # (None while it is stale and seen as off: SPEC §9.6)
        on = bool(self.out)
        held = now - self.changed_at if self.changed_at is not None else math.inf
        if self.p.get("when") == "met":
            if off is None:
                return None
            want = not off
            if want == on or held >= (self.p.get("min-off" if want else "min-on") or 0):
                return 1.0 if want else 0.0
            return 1.0 if on else 0.0
        if g.stall and get(Ref("goal", g.name, "stuck")):
            return 0.0                                     # stuck: its gate closes until its reading moves
        if off is None or (y is None and not off):
            return None
        if not on:
            return 1.0 if off and held >= (self.p.get("min-off") or 0) else 0.0
        until: Setpoint | None = self.p.get("until")
        done = (not until.outside(y)) if until and y is not None else not off
        return 0.0 if done and held >= (self.p.get("min-on") or 0) else 1.0


class Compare(Builtin):
    def keeps(self):
        return True

    def compute(self, get, now):
        x = self.first(get)
        if x is None:
            return None
        on = bool(self.out)
        if self.p.get("above") is not None:
            a = float(self.p["above"])
            back = float(self.p.get("back-below", a))
            return 1.0 if (x > a or (on and x > back)) else 0.0
        b = float(self.p["below"])
        back = float(self.p.get("back-above", b))
        return 1.0 if (x < b or (on and x < back)) else 0.0


class Proportional(Builtin):
    """gain × |error|: the size of the correction (its direction is the valve's: the flow it moves),
    clamped to ``min`` and ``max``."""

    def compute(self, get, now):
        e = get(Ref("goal", self.b.goal, "error"))
        if e is None:
            return None
        if self.spec.goals[self.b.goal].stall and get(Ref("goal", self.b.goal, "stuck")):
            return 0.0                                     # stuck (its stall:): no correction until its reading moves
        u = float(self.p["gain"]) * abs(e)
        if self.p.get("max") is not None:
            u = min(u, float(self.p["max"]))
        if self.p.get("min") is not None and u > 0:
            u = max(u, float(self.p["min"]))
        return u


class Limit(Builtin):
    def compute(self, get, now):
        x = self.first(get)
        if x is None:
            return None
        if self.p.get("max") is not None:
            x = min(x, float(self.p["max"]))
        if self.p.get("min") is not None:
            x = max(x, float(self.p["min"]))
        rate = self.p.get("rate")
        last_t, self.last_t = getattr(self, "last_t", None), now
        if rate is not None and self.out is not None and last_t is not None:
            most = float(rate) * (now - last_t) / 3600
            x = max(self.out - most, min(self.out + most, x))
        return x


class Delay(Builtin):
    def __init__(self, block, spec):
        super().__init__(block, spec)
        self.line: deque = deque()

    def compute(self, get, now):
        x = self.first(get)
        if x is not None:
            self.line.append((now, x))
        d = float(self.p["delay"])
        out = None
        while self.line and self.line[0][0] <= now - d:
            out = self.line.popleft()[1]
            self.held = out
        return out if out is not None else getattr(self, "held", None)


class Schedule(Builtin):
    def compute(self, get, now):
        return schedule_value(self.p["table"], now)


class Lookup(Builtin):
    def compute(self, get, now):
        x = self.first(get)
        return None if x is None else lookup_value(self.p["table"], x)


class Select(Builtin):
    def compute(self, get, now):
        xs = [get(r) for r in self.b.inputs.values()]
        if self.p.get("known") and any(x is None for x in xs):
            return None                                    # (a gate joining several: one unknown, it is closed)
        xs = [x for x in xs if x is not None]
        if not xs:
            return None
        pick = self.p["pick"]
        if pick == "min":
            return min(xs)
        if pick == "max":
            return max(xs)
        return next((x for x in xs if x), 0.0)


class Expr(Builtin):
    def __init__(self, block, spec):
        super().__init__(block, spec)
        from .modelvalues import expr_places
        text, self.model = expr_places(str(self.p["expr"]))   # ${param.k}, ${aux.gain}: the model's numbers (§7b)
        self.tree = compile_expr(text)

    def compute(self, get, now):
        env = {}
        if self.model:
            from .modelvalues import value_of
            for name, ref in self.model.items():
                v = value_of(self.spec, ref, get)
                if v is None:
                    return None
                env[name] = v
        for port, r in self.b.inputs.items():
            v = get(r)
            if v is None:
                return None
            env[port.replace("-", "_")] = v
        self.env = env                                     # (what it was evaluated with: its trace's, spec/traces.py)
        try:
            return eval_expr(self.tree, env)
        except (ExprError, ArithmeticError, ValueError, TypeError):
            return None


class Timer(Builtin):
    def compute(self, get, now):
        x = self.first(get)
        if x is None:
            return None
        if not x:
            self.since = None
            return 0.0
        if getattr(self, "since", None) is None:
            self.since = now
        return 1.0 if now - self.since >= float(self.p["after"]) else 0.0


class Counter(Builtin):
    def compute(self, get, now):
        x = self.first(get)
        if not hasattr(self, "n"):
            self.n, self.was, self.reset_at = 0.0, False, now
        if self.p.get("reset") and now - self.reset_at >= float(self.p["reset"]):
            self.n, self.reset_at = 0.0, now
        if x is not None:
            if x and not self.was:
                self.n += 1
            self.was = bool(x)
        return self.n


class Alarm(Builtin):
    def keeps(self):
        return True

    def compute(self, get, now):
        x = self.x = self.first(get)                  # (the value it watched: its raising's, ergostat/alarms.py)
        if x is None:
            return None
        out = (self.p.get("above") is not None and x > float(self.p["above"])) or \
              (self.p.get("below") is not None and x < float(self.p["below"]))
        if not out:
            self.since = None
            return 0.0
        if getattr(self, "since", None) is None:
            self.since = now
        return 1.0 if now - self.since >= float(self.p.get("for") or 0) else 0.0


def _known(v) -> float | None:
    """A reading as a number, or None when it is missing or not a finite one (NaN, infinite, a bool's text)."""
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) else None


class Budget(Builtin):
    """An error budget sets a check level (SPEC §9.2): ``budget`` regressions allowed over the window its ``spent``
    input counts. Its output is a level, 0 (the lightest checks) to len(levels) - 1 (the strictest), where it starts.
    The level drops one step while the budget left is at least ``healthy`` of it, and the level has stood ``hold``;
    below ``healthy`` it never drops, and as the budget burns it rises at once, to the strictest when none is left. It
    drops only while its ``retroactive`` input (the way to find and revert regressions after they land) is declared and
    reads over 0; undeclared, off, unread, or ``spent`` unread, the level is the strictest. (Unread includes a reading
    past its sensor's clock: the engine gives a budget none, ``Engine.fresh_only``.) Each move says why (``why``); ``more`` is the budget
    left, a series of its own."""

    def __init__(self, block, spec):
        super().__init__(block, spec)
        self.why: tuple[str, str] | None = None             # (the decision, its reason) when the level moved this step
        self.more: dict[str, float] = {}

    def keeps(self):
        return True

    def compute(self, get, now):
        names, budget = list(self.p["levels"]), float(self.p["budget"])
        healthy, hold = float(self.p.get("healthy", 0.5)), float(self.p.get("hold", 86400.0))
        top = len(names) - 1
        cur = top if self.out is None else max(0, min(top, int(self.out)))   # (fewer levels since: within them)
        ins = self.b.inputs
        spent = _known(get(ins["spent"])) if "spent" in ins else None
        spent = spent if spent is not None and spent >= 0 else None          # (a count below 0 is no count)
        retro = _known(get(ins["retroactive"])) if "retroactive" in ins else None
        self.more = {} if spent is None else {"left": budget - spent}
        if "retroactive" not in ins:
            to, why = top, "no way to find and revert regressions after they land is declared (retroactive): it never drops"
        elif retro is None or retro <= 0:
            to, why = top, "the way to find and revert regressions after they land is off or unread: strictest"
        elif spent is None:
            to, why = top, "the regressions spent cannot be read: counted as the whole budget spent"
        else:
            share = (budget - spent) / budget
            words = f"{budget - spent:g} of {budget:g} regressions left ({share:.0%}; healthy at {healthy:.0%})"
            held = now - self.changed_at if self.changed_at is not None else 0.0
            if share <= 0:
                to, why = top, words
            elif share < healthy:                                           # unhealthy: it rises, or stays; never drops
                to, why = max(cur, min(top, math.ceil(top * (healthy - share) / healthy))), words
            elif cur > 0 and held < hold:
                to, why = cur, f"{words}: held at {names[cur]} until it has stood {hold:g} s"
            else:
                to, why = max(0, cur - 1), words
        if self.out is None or to != cur:
            what = "starts at" if self.out is None else "drops to" if to < cur else "rises to"
            self.why = (f"check level {what} {names[to]} ({to})", why)
        else:
            self.why = None
        return float(to)


class Sampled(Builtin):
    """A built-in indexed by a count, not the clock (SPEC §9.2, *Sampled*): it takes a sample of its input when it
    starts and at each ``each:`` (an event of a type recorded, a run of a block ended, or a signal turning on), and works
    on its samples only. ``sample`` holds the last; ``difference`` is the last less the one ``lag`` samples before;
    ``filter`` is the mean of the last ``last``, or moves ``alpha`` of the way to each."""

    def __init__(self, block, spec):
        super().__init__(block, spec)
        if block.type == "difference":
            n = int(self.p.get("lag") or 1) + 1
        elif block.type == "filter" and self.p.get("last"):
            n = int(self.p["last"])
        else:
            n = 1
        self.samples: deque = deque(maxlen=n)
        self.count: float | None = None                    # the count it last sampled at (each.event, each.runs)
        self.was: bool | None = None                       # its rise's signal, as last seen
        self.level: float | None = None                    # an alpha filter's level
        self.n = 0                                         # samples taken

    def keeps(self):
        return True

    def due(self, get) -> bool:
        r = self.p.get("each")
        if r is None:
            return False
        v = get(r)
        if r.kind == "each":
            c = v or 0.0
            if self.count is None or c != self.count:
                self.count = c
                return True
            return False
        on = bool(v)
        was, self.was = self.was, on
        return was is None or (on and not was)

    def compute(self, get, now):
        x = self.first(get)
        if x is None:
            return None
        if not self.due(get) and self.n:
            return self.value()
        self.n += 1
        self.samples.append(x)
        a = self.p.get("alpha")
        if self.b.type == "filter" and a:
            self.level = x if self.level is None else self.level + float(a) * (x - self.level)
        return self.value()

    def value(self) -> float | None:
        s = self.samples
        if self.b.type == "sample":
            return s[-1] if s else None
        if self.b.type == "difference":
            return s[-1] - s[0] if len(s) == s.maxlen else None
        if self.p.get("alpha"):
            return self.level
        return sum(s) / len(s) if s else None


SETTINGS = ("integral", "anneal")     # the built-ins whose output is a setting: a stock's level, each move an event


def trigger_key(b: Block, spec: Spec) -> str | None:
    """The signal whose every change is one step of an ``integral`` block: its ``each:`` (``each.event.TYPE``, events
    of the type the engine counted since it started, or ``each.runs.BLOCK``, as the sampled built-ins'; or a signal),
    else ``<measure>.#readings`` (how many readings of its goal's measure it has seen). None for any other block."""
    if b.type not in ("integral", "anneal", "cusum"):
        return None
    if isinstance(b.params.get("each"), Ref):
        r = b.params["each"]
        return f"block.{r.name}" if r.kind == "block" else str(r)
    g = spec.goals.get(b.goal or "")
    return f"{g.of}.#readings" if g else None


def readings_key(b: Block, spec: Spec) -> str | None:
    """A ``cusum`` block with ``each:``: the count of its goal's measure's readings, so a step waits for the first reading
    at or after its trigger (never the reading before the batch its event announces). None for any other block."""
    if b.type != "cusum" or not isinstance(b.params.get("each"), Ref):
        return None
    g = spec.goals.get(b.goal or "")
    return f"{g.of}.#readings" if g else None


SATURATED = 1e-6                       # (an integral's windup: a stock at or under this is empty)


class Integral(Builtin):
    """Integral action stepped on a trigger (SPEC §9.2, ``integral``; a goal's ``adapt:``, docs/proposals/goal-types.md):
    once per event of its ``each:`` kind, or per reading of its goal's measure, ``setting += gain × error`` (``scale:
    log``: ``ln setting += gain × error``), clamped to ``limits``. While the goal's error is within its deadband (its
    ``deadband:``, else the goal's tolerance) it does not step; with a ``leak`` it moves that share of the way back to
    its ``base`` (else its ``start``) instead: return to base while in band. Its output holds between steps (a level,
    not a rate): the setting a stock or another goal's setpoint takes (``out:``). It starts at ``start`` (or, after a
    restart, ``restored``: the value it last had, which the engine reads back from the metrics store)."""

    restored: float | None = None
    seen: float | None = None          # the trigger's count at its last look
    last_error: float | None = None
    raw: float | None = None           # (resolution:) the setting before it is rounded: steps smaller than one add up
    saturated: bool = False            # (windup:) its valve saturated at its last step

    def rounded(self, v: float) -> float:
        """``v`` rounded to its ``resolution`` (none: as it is), kept within its ``limits``."""
        res = self.p.get("resolution")
        if not res:
            return v
        q = round(round(v / float(res)) * float(res), 12)
        lim = self.p.get("limits")
        return min(max(q, float(lim[0])), float(lim[1])) if lim else q

    def keeps(self):
        return True

    def start_value(self) -> float:
        if self.p.get("start") is not None:
            return float(self.p["start"])
        for t in self.b.targets():         # a cascade: from the setpoint written
            if t.kind == "goal" and t.name in self.spec.goals:
                return float(self.spec.goals[t.name].hold.value)
        lim = self.p.get("limits")
        if self.p.get("scale") == "log":
            return float(lim[0]) if lim and lim[0] > 0 else 1.0
        return min(max(0.0, float(lim[0])), float(lim[1])) if lim else 0.0

    def compute(self, get, now):
        if self.out is None:
            self.out = self.rounded(float(self.restored) if self.restored is not None else self.start_value())
        v = self.stepped(get)
        if v is None or v == (self.raw if self.raw is not None else self.out):
            return self.out
        self.raw = v
        return self.rounded(v)

    def stepped(self, get) -> float | None:
        """The setting after the steps due now, unrounded; None when no step is due."""
        each = self.p.get("each")
        if isinstance(each, Ref):
            n = get(each)
            if n is None and each.kind == "each":      # no event counted yet: 0
                n = 0.0
        else:
            key = trigger_key(self.b, self.spec)
            n = get(Ref(*key.split(".", 1))) if key else None
        if n is None or n == self.seen:
            return None
        was, self.seen = self.seen, n
        if was is None:                    # what was counted before it first looked (a restart): never a step
            return None
        if isinstance(each, Ref) and each.kind != "each":   # {rise: SIGNAL}: a step each time it turns on
            if not n or was:
                return None
            steps = 1
        else:
            steps = max(1, min(int(n - was), 100))   # several events since it last looked: a step each
        e = get(Ref("goal", self.b.goal, "error"))
        if e is None:
            return None
        self.last_error = e
        g = self.spec.goals.get(self.b.goal)
        band = self.p.get("deadband")
        band = float(band) if band is not None else (g.tolerance if g else 0.0)
        log = self.p.get("scale") == "log"
        lim = self.p.get("limits")
        v = self.raw if self.raw is not None else self.out
        wu = self.p.get("windup")
        if isinstance(wu, dict):                       # anti-windup: the valve saturated while what it takes from is empty
            s = get(wu["on"])
            self.saturated = s is not None and s <= float(wu.get("below") or 0.0) + SATURATED
        for _ in range(steps):
            u = math.log(max(v, 1e-300)) if log else v
            if isinstance(wu, dict) and self.saturated and abs(e) > band:
                if wu["mode"] == "clamp":
                    if float(self.p["gain"]) * e > 0:  # (a step that would raise it: held; one that lowers it is taken)
                        continue
                else:                                  # back-calculation: toward what the valve achieves
                    tr = get(wu["track"])
                    if tr is not None:
                        u += float(wu["gain"]) * (float(tr) - u)
                        v = u
                        if lim:
                            v = min(max(v, float(lim[0])), float(lim[1]))
                        continue
            if abs(e) <= band:
                if not self.p.get("leak"):
                    return v
                base = float(self.p["base"]) if self.p.get("base") is not None else self.start_value()
                if log and base <= 0:
                    return v
                u += float(self.p["leak"]) * ((math.log(base) if log else base) - u)
            else:
                u += float(self.p["gain"]) * e
            v = math.exp(min(u, 700.0)) if log else u
            if lim:
                v = min(max(v, float(lim[0])), float(lim[1]))
        return v


def _counted(get, r) -> float | None:
    """A trigger's count now: an ``each.*`` count (0 before its first), a block's runs, or a signal."""
    n = get(r)
    return 0.0 if n is None and r.kind == "each" else n


class Anneal(Integral):
    """A temperature cooled and reheated (SPEC §9.2, ``anneal``; a goal's ``anneal:``): once per event of its ``each:``
    kind (else per reading of its goal's measure) it is multiplied by ``cool`` (0 to 1), and once per event of its
    ``reheat-on:`` kind ``reheat`` is added to it; kept within ``limits``. Its output holds between steps (a setting:
    ``out:`` a two-way flow into its stock), and it starts at ``start`` or, after a restart, where it was."""

    reheat_seen: float | None = None
    cause: str | None = None

    def start_value(self) -> float:
        if self.p.get("start") is not None:
            return float(self.p["start"])
        lim = self.p.get("limits")
        return float(lim[1]) if lim else 1.0

    def _new(self, n, was) -> int:
        if n is None or was is None or n == was:
            return 0
        return max(1, min(int(n - was), 100))

    def compute(self, get, now):
        if self.out is None:
            self.out = float(self.restored) if self.restored is not None else self.start_value()
        each, heat = self.p.get("each"), self.p.get("reheat-on")
        if isinstance(each, Ref):
            n = _counted(get, each)
        else:
            key = trigger_key(self.b, self.spec)
            n = get(Ref(*key.split(".", 1))) if key else None
        h = _counted(get, heat) if isinstance(heat, Ref) else None
        cools, self.seen = self._new(n, self.seen), n if n is not None else self.seen
        heats, self.reheat_seen = self._new(h, self.reheat_seen), h if h is not None else self.reheat_seen
        if not cools and not heats:
            return self.out
        v = self.out * float(self.p.get("cool", 1.0)) ** cools + float(self.p.get("reheat") or 0.0) * heats
        lim = self.p.get("limits")
        if lim:
            v = min(max(v, float(lim[0])), float(lim[1]))
        self.cause = ("reheated" if heats and not cools else "cooled" if not heats else "cooled and reheated")
        return v


class Cusum(Builtin):
    """A goal's drift detector (SPEC §9.2, ``cusum``; a goal's ``drift:``): Page's one-sided CUSUM of how far each new
    reading of its goal's measure is past the setpoint, less a ``slack`` (default: the goal's tolerance), ``S =
    max(0, S + d − slack)``, kept while the goal is met. Its output is 1 once S passes ``threshold`` with at least
    ``least`` readings in a row past the setpoint by more than the slack (never on one noisy reading), else 0; it starts again at 0 while the
    goal is missed. The engine holds a goal it watches met until it reads 1: the goal is reopened only on a sustained
    shift (``goal.drifted``). With ``each:`` (an event kind, ``{runs: B}`` or a signal, as an integral's) it steps once
    per trigger instead, on the first reading of its measure at or after it: a measure that is a statistic of a batch
    (a window scored) is summed once a batch, never once per reading of the clock that repeats it."""

    def __init__(self, block, spec):
        super().__init__(block, spec)
        self.s = 0.0                 # the sum
        self.run = 0                 # readings in a row that added to it (past the setpoint by more than the slack)
        self.seen: float | None = None
        self.last: dict = {}
        self.pending = False         # (each:) a trigger seen, its step waiting for a reading at or after it
        self.after: float | None = None
        self.nr: float | None = None   # (each:) the measure's readings counted at its last look

    def keeps(self):
        return True

    def _due(self, get) -> bool:
        """With ``each:``: whether a step is due now (a trigger since the last step, and a reading of the measure
        after the trigger was seen)."""
        each = self.p["each"]
        n = _counted(get, each)
        rk = readings_key(self.b, self.spec)
        nr = get(Ref(*rk.split(".", 1))) if rk else None
        before, self.nr = self.nr, nr
        if n is None:
            return False
        if self.seen is None:                     # what was counted before it first looked: never a step
            self.seen = n
            return False
        if n != self.seen:                        # (a reading seen with it, in the same look, is at or after it)
            self.seen, self.pending, self.after = n, True, before
        if not self.pending or nr is None or (self.after is not None and nr <= self.after):
            return False
        self.pending = False
        return True

    def compute(self, get, now):
        g = self.spec.goals.get(self.b.goal or "")
        if g is None:
            return self.out if self.out is not None else 0.0
        if isinstance(self.p.get("each"), Ref):
            due = self._due(get)
            if self.out or get(Ref("goal", g.name, "off")):   # its 1 seen (the goal reopened), or missed: start again
                self.s, self.run, self.pending = 0.0, 0, False  # at once, not at its next step: a 1 kept would let one
                return 0.0                                      # noisy reading reopen the goal once it is met again
            if not due:
                return self.out if self.out is not None else 0.0
        else:
            key = trigger_key(self.b, self.spec)
            n = get(Ref(*key.split(".", 1))) if key else None
            if n is None or n == self.seen:
                return self.out if self.out is not None else 0.0
            self.seen = n
        y, r, off = get(g.of), get(Ref("goal", g.name)), get(Ref("goal", g.name, "off"))
        r = g.hold.value if r is None else r
        if y is None or off is None:
            return self.out if self.out is not None else 0.0
        if off:                                  # missed (or its reopening seen): nothing to watch, start again
            self.s, self.run = 0.0, 0
            return 0.0
        op = g.hold.op
        d = (y - r) if op in ("<=", "<") else (r - y) if op in (">=", ">") else abs(y - r)
        k = self.p.get("slack")
        k = float(k) if k is not None else float(g.tolerance or 0.0)
        self.s = max(0.0, self.s + d - k)
        self.run = self.run + 1 if d - k > 0 else 0      # readings in a row past the setpoint by more than the slack
        self.last = {"cusum": self.s, "readings": self.run, "value": y, "setpoint": r}
        return 1.0 if self.s > float(self.p["threshold"]) and self.run >= int(self.p.get("least") or 2) else 0.0


TYPES = {"onoff": OnOff, "compare": Compare, "proportional": Proportional, "limit": Limit, "delay": Delay,
         "schedule": Schedule, "lookup": Lookup, "select": Select, "expr": Expr, "timer": Timer, "counter": Counter,
         "alarm": Alarm, "error-budget": Budget, "filter": Sampled, "difference": Sampled, "sample": Sampled,
         "integral": Integral, "anneal": Anneal, "cusum": Cusum}


def make(block: Block, spec: Spec) -> Builtin:
    return TYPES[block.type](block, spec)


def order(spec: Spec) -> list[str]:
    """The built-ins in an order where each comes after the built-ins it reads (a delay breaks a
    cycle: it reads its input's last value)."""
    names = [n for n, b in spec.blocks.items() if b.builtin and b.type != "judge"]   # the judge runs on its own clock
    deps: dict[str, set[str]] = {n: set() for n in names}
    for n in names:
        b = spec.blocks[n]
        for r in b.inputs.values():
            if r.kind == "block" and r.name in deps and spec.blocks[n].type != "delay":
                deps[n].add(r.name)
        for t in b.targets():
            if t.kind == "block" and t.name in deps and spec.blocks[t.name].type != "delay":
                deps[t.name].add(n)
        if b.goal:   # a goal set by a built-in (a cascade) is computed before the blocks reading it
            for m in names:
                if any(t.kind == "goal" and t.name == b.goal for t in spec.blocks[m].targets()) and m != n:
                    deps[n].add(m)
    out: list[str] = []
    seen: set[str] = set()

    def visit(n, stack=()):
        if n in seen or n in stack:
            return
        for d in sorted(deps[n]):
            visit(d, (*stack, n))
        seen.add(n)
        out.append(n)
    for n in sorted(names):
        visit(n)
    return out
