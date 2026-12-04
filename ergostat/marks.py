"""What is written inside a block (docs/bible/proposals/block-symbols.md, accepted 2026-12-04): one **mark** per block,
decided here once and read by both drawings, the whole Blocks view (``blockdiagram.block_fn``, S7's nodes) and the loop
row (``modelquery/control._block``), and by Export SVG through them.

A mark is the block's law as the textbooks write it, or, when the law is not known, what kind of operator the block
is (its rung's mark):

- ``math``: a maths tree, the subset of the side panel's MathML trees (``mi``, ``mn``, ``mo``, ``mtext``, ``mrow``,
  ``msub``, ``msup``, one ``mfrac``, ``mover`` for a hat, an ``mtable`` of lines for a
  law on two lines). Never a TeX or caret string: the page draws it with one tspan
  renderer, sub- and superscripts shifted, a hat drawn as a path, so nothing hangs on a font's glyphs.
- ``sketch``: a named static nonlinearity (relay, ideal-relay, ideal-relay-mirror, saturation, deadzone, zoh, cusum,
  impulses), or ``{"points": [[x, y], ...]}``, a table drawn as a polyline through its points.
- ``source``: ``declared`` (the model wrote the law), ``identified`` (fitted from the record) or ``structural``
  (ergostat read it from the wiring); invariant 11.
- ``said``: the words used on hover and in the legend; ``text``: the mark as plain text (tests, a tooltip).
- ``key``: which mark it is (the legend's line, the tests); ``linear``: a linear gain, the only mark the row puts a
  sign in front of (section 4); ``alt``: the continuous-time equivalent of a sampled block's z-form, for the hover;
  ``above``: the word written above the box (``identified 12:03``, ``declared kubernetes-hpa``, ``not identified``);
  ``reset``: a resident's reset arrow and x0 (``{"x0": True}``).
"""

from __future__ import annotations

import time

# ---- the maths tree (the same lists as blockdiagram's MathML: [tag, child, ...], strings are text)


def mi(x: str) -> list:
    return ["mi", x]


def mo(x: str) -> list:
    return ["mo", x]


def mt(x: str) -> list:
    return ["mtext", x]


def mn(x) -> list:
    return ["mn", num(x)]


def row(*xs) -> list:
    return ["mrow", *[x for x in xs if x is not None]]


def sub(a, b) -> list:
    return ["msub", a if isinstance(a, list) else mi(a), b if isinstance(b, list) else mi(b)]


def sup(a, b) -> list:
    return ["msup", a if isinstance(a, list) else mi(a), b]


def frac(a, b) -> list:
    return ["mfrac", a, b]


def hat(x: str) -> list:
    return ["mover", mi(x), mo("^")]


def num(x) -> str:
    if x is None:
        return "?"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return (str(int(x)) if x == int(x) else f"{x:g}").replace("-", "−")


DOT = mo("·")
F = row(mi("f"), mo("("), DOT, mo(")"))                       # f(·): the agent's own map
FHAT = row(hat("f"), mo("("), DOT, mo(")"))                   # f̂(·): a fitted map
FX = row(mi("f"), mo("("), mi("x"), mo(","), DOT, mo(")"))    # f(x, ·): a map with memory
SIGMA_F = row(mo("Σ"), mi("f"), mo("("), sub("e", "k"), mo(")"))
KP = sub("K", "p")
KI = sub("K", "i")
KI_Z = row(KI, mi("z"), mo("/"), mo("("), mi("z"), mo("−"), mn(1), mo(")"))   # K_i z/(z − 1), on one line
KI_S = row(KI, mo("/"), mi("s"))
E_ST = sup("e", row(mo("−"), mi("s"), mi("τ")))
E_SH = sup("e", row(mo("−"), mi("s"), mi("T")))


def text(t) -> str:
    """A tree as plain text: x_k for a subscript, x^(…) for a superscript, f̂ for a hat (for tests and tooltips only;
    the drawing never writes these)."""
    if t is None:
        return ""
    if isinstance(t, str):
        return t
    tag, *kids = t
    kids = [k for k in kids if not isinstance(k, dict)]
    if tag in ("mi", "mn", "mtext"):
        return "".join(text(k) for k in kids)
    if tag == "mo":
        o = "".join(text(k) for k in kids)
        return {"−": " − ", "+": " + ", "=": " = ", "∈": " ∈ ", ",": ", ", ":": ": "}.get(o, o)
    if tag == "msub":
        return f"{text(kids[0])}_{text(kids[1])}"
    if tag == "msup":
        return f"{text(kids[0])}^({text(kids[1])})"
    if tag == "mfrac":
        a, b = text(kids[0]), text(kids[1])
        return f"{a if ' ' not in a else f'({a})'}/{b if ' ' not in b else f'({b})'}"
    if tag == "mtable":
        return " ".join(text(k) for k in kids)
    if tag == "mover":
        return text(kids[0]) + "̂"
    out = "".join(text(k) for k in kids)
    return out[1:] if out.startswith(" − ") else out    # a leading minus is a sign, not an operation


def mk(key: str, math=None, source: str = "structural", said: str = "", *, sketch=None, linear: bool = False,
       alt=None, above: str | None = None, **more) -> dict:
    out = {"key": key, "math": math, "sketch": sketch, "source": source, "said": said, "linear": linear,
           "text": text(math) if math is not None else (sketch if isinstance(sketch, str) else "table" if sketch else "")}
    if alt is not None:
        out["alt"], out["alt_text"] = alt, text(alt)
    if above:
        out["above"] = above
    out.update(more)
    return out


# ---- what each block is

RELAYS = ("onoff", "compare", "alarm", "timer")


def _band(spec, b) -> tuple[str, str]:
    """An on/off block's sketch: the relay with its band (hysteresis), the ideal relay, or the ideal relay mirrored (on
    when met); and its words."""
    if b.type == "compare":
        back = b.params.get("back-above") is not None or b.params.get("back-below") is not None
        return ("relay" if back else "ideal-relay"), ("a comparator with hysteresis" if back else "a comparator")
    if b.type in ("alarm", "timer"):
        what = f"on once its input has been past for {num(b.params.get('after'))} s (≥ T)" if b.type == "timer" else "an alarm"
        return "ideal-relay", what
    g = spec.goals.get(b.goal) if b.goal else None
    gates = b.params.get("gates") or [{}]
    when = (gates[0] or {}).get("when") if isinstance(gates[0], dict) else None
    if when == "met":
        return "ideal-relay-mirror", "on/off, on when its goal is met"
    from .blockdiagram import _hold, _until
    until = b.params.get("until")
    back = _until(until) if until else None
    band = bool(until) and (not g or back != _hold(g)) or bool(g and g.tolerance)
    if band:
        on = f"on past {g.of.name} {_hold(g)}" if g else "on past its threshold"
        off = f"off once back to {back}" if back else f"off once back within its tolerance ({num(g.tolerance)})"
        return "relay", f"a relay with hysteresis: {on}, {off}"
    return "ideal-relay", "an ideal relay: on and off at one threshold"


def _clamp(lo, hi) -> str:
    return (f", kept within [{num(lo)}, {num(hi)}]" if lo is not None and hi is not None else
            f", at most {num(hi)}" if hi is not None else f", at least {num(lo)}" if lo is not None else "")


def _dur(sec) -> str:
    from .durations import human
    return human(sec) if sec else ""


def _points(table) -> list[list[float]] | None:
    try:
        pts = [[float(x), float(y)] for x, y in table]
    except (TypeError, ValueError):
        return None
    return pts if len(pts) >= 2 else None


def _expr_math(e: str):
    """An expression short enough for the box (``2a − b``): its letters italic, the rest upright; else None."""
    s = " ".join(str(e or "").split()).replace("-", "−")
    if not s or len(s) > 10:
        return None
    out, word = [], ""
    for ch in s:
        if ch.isalpha():
            word += ch
            continue
        if word:
            out.append(mi(word))
            word = ""
        if ch != " ":
            out.append(mn(ch) if ch.isdigit() or ch == "." else mo("·" if ch == "*" else ch))
    if word:
        out.append(mi(word))
    return row(*out)


def rung_mark(spec, n: str) -> dict:
    """The mark when no law is declared or identified: what kind of operator the block is, by who fills it (3.5)."""
    from .spec.ir import block_rung
    b = spec.blocks[n]
    rung = block_rung(spec, n)
    if b.type == "ai" and getattr(b, "resident", None) is not None:
        handoff = getattr(b.resident, "handoff", None)
        cap = b.resident.caption() if hasattr(b.resident, "caption") else ""
        return mk("resident", FX, "structural",
                  "a resident: its own map, with memory x, what it was given turn by turn; reset to x₀, its handoff note, "
                  f"at each handoff{f' (past {handoff} tokens)' if handoff else ''}"
                  + (f"; a bank of identical sessions on separate channels: {cap}" if cap else ""), reset={"x0": True},
                  **({"sessions": cap} if cap else {}))
    if rung == "narrow-ai":
        return mk("narrow", FHAT, "structural", "narrow AI: a fitted map, its model's own")
    if rung == "decision":
        k = b.params.get("answers") or b.params.get("choices")
        kk = mn(len(k)) if isinstance(k, list | tuple | dict) and k else mi("k")
        listed = f": {', '.join(map(str, k))}" if isinstance(k, list | tuple) and k else ""
        return mk("decision", row(FHAT, mo("∈"), mo("{"), kk, mo("}")), "structural",
                  f"a decision: a fitted map onto its fixed answers{listed}")
    if rung == "person":
        return mk("f", F, "structural", "a person: their own map, not identified")
    if rung == "ai":
        return mk("f", F, "structural", "an AI run: its own map; what it keeps between runs is in the world it reads, "
                                        "not in the block")
    return mk("f", F, "structural", f"{rung or 'a block'}: its own map, not identified")


def mark(d, n: str) -> dict:
    """Block ``n``'s mark, from the diagram's reading of the model (``blockdiagram._Diagram``: its settings and what each
    block reads) and its snapshot's identified laws (``snap["laws"]``, kept from the moment one is fitted:
    numbers/external.held)."""
    s = d.s
    b = s.blocks[n]
    T = b.every
    sampled = b.on is not None or bool(T) or b.type in ("integral", "filter", "difference", "sample")
    knob = d.setting_of.get(n)
    reads = d.reads.get(n, [])
    reads_error = any(k.startswith("goal.") and k.endswith(".e") for _, k in reads)
    only_error = len(reads) == 1

    # an external block: its law identified (from the moment it is fitted, never reverting on a window with no fit),
    # its law declared (an assumption), or none
    if b.type == "external":
        law = (d.snap.get("laws") or {}).get(n)
        if law:
            fam, p = law.get("family"), law.get("params") or {}
            at = law.get("at")
            above = "identified" + (f" {time.strftime('%H:%M', time.localtime(at))}" if at else "")
            said = f"identified from the record: {law.get('said') or law.get('short')}"
            if fam == "onoff":
                return mk("relay", None, "identified", said, sketch="relay", above=above)
            if fam == "stepper":
                return mk("zoh", None, "identified", said, sketch="zoh", above=above)
            if fam == "ratio":
                return mk("saturation", None, "identified", said, sketch="saturation", above=above)
            if fam == "proportional":
                return mk("Kp", KP, "identified", said, linear=True, above=above)
            if fam == "pi":
                return mk("PI", row(KP, mo("+"), KI_S), "identified", said, linear=True, above=above)
            return mk("fhat", FHAT, "identified", said, above=above)
        if b.law is not None:
            from .control.laws import law as known
            short = known(b.law).short()
            said = f"declared {b.law.kind}: {short} (an assumption until tested against the record)"
            if b.law.kind == "kubernetes-hpa":
                return mk("saturation", None, "declared", said, sketch="saturation", above=f"declared {b.law.kind}")
            return mk("f", F, "declared", said, above=f"declared {b.law.kind}")
        return mk("external", F, "structural", "an external controller: its law not identified", above="not identified")

    if b.type in ("program", "ai", "person") and b.params.get("gain") is not None and b.params.get("integral-time") is not None:
        kp, ti = b.params["gain"], b.params["integral-time"]
        said = f"a PI law, declared: K_p = {num(kp)}, T_i = {num(ti)} s" + (f", T = {num(T)} s" if T else "")
        if sampled:
            return mk("PI", ["mtable", ["mtr", row(KP, mo("+"))], ["mtr", KI_Z]], "declared", said + "; K_p(1 + 1/(T_i s)) in continuous time",
                      linear=True, alt=row(KP, mo("("), mn(1), mo("+"), mn(1), mo("/"), mo("("), sub("T", "i"), mi("s"),
                                           mo(")"), mo(")")))
        return mk("PI", row(KP, mo("+"), KI_S), "declared", said, linear=True)

    # a block that steps a setting by its goal's error alone: it integrates (3.6)
    if b.type == "integral" or (knob and reads_error and only_error and b.type not in ("onoff", "compare", "anneal", "cusum")):
        g = b.params.get("gain")
        alt = KI_S
        if b.type == "integral" or g is not None:
            gw = f"K_i T = {num(g)} a step per unit of error" if g is not None else "K_i T, its step per unit of error"
            return mk("integral", KI_Z, "declared", f"integral action: u_k = u_(k−1) + K_i T e_k; {gw}"
                      + ("; on ln of the setting" if b.params.get("scale") == "log" else ""), linear=True, alt=alt,
                      sampled=True)
        return mk("accumulate", SIGMA_F, "structural",
                  "it adds up its own steps on the error: u_k = u_(k−1) + f(e_k); the step is its own", sampled=True)

    t = b.type
    if t == "proportional":
        clamp = _clamp(b.params.get("min"), b.params.get("max"))
        return mk("Kp", KP, "declared", f"u = K_p e, K_p = {num(b.params.get('gain'))}{clamp}", linear=True)
    if t == "delay":
        tau = b.params.get("delay")
        return mk("delay", E_ST, "declared", f"a pure delay, τ = {_dur(tau) if isinstance(tau, int | float) else tau}",
                  linear=True)
    if t in RELAYS:
        sk, said = _band(s, b)
        implied = bool(b.implied) or n.startswith("keep-")
        if implied:
            said += ". Ergostat's own relay: it wakes the goal's actuators (most AI loops read relay → f(·) → 1/s)"
        return mk(sk, None, "structural" if implied else "declared", said, sketch=sk)
    if t == "limit":
        if b.params.get("rate") is not None:
            return mk("rate-limit", mt("rate limit"), "declared", f"a rate limit: at most {num(b.params['rate'])} a second")
        return mk("saturation", None, "declared", "a saturation: its input" + _clamp(b.params.get("min"), b.params.get("max")),
                  sketch="saturation")
    if t == "filter":
        if b.params.get("last"):
            N = b.params["last"]
            return mk("avg", sub(mt("avg"), mn(N)), "declared",
                      f"the mean of its last {N} samples: (1 − z^(−{N}))/({N}(1 − z^(−1)))", linear=True)
        a = b.params.get("alpha")
        return mk("filter", row(mi("α"), mo("/"), mo("("), mn(1), mo("−"), mo("("), mn(1), mo("−"), mi("α"), mo(")"),
                                sup("z", row(mo("−"), mn(1))), mo(")")), "declared",
                  f"a level moved α of the way to each sample (α = {num(a)}), indexed by the count, not the clock",
                  linear=True)
    if t == "difference":
        L = b.params.get("lag") or 1
        return mk("difference", row(mn(1), mo("−"), sup("z", row(mo("−"), mn(L) if L != 1 else mi("L")))), "declared",
                  f"its sample less the one {L} before", linear=True)
    if t == "sample":
        return mk("zoh", None, "declared", "its input sampled and held (a zero-order hold)", sketch="zoh")
    if t == "counter":
        r = b.params.get("reset")
        return mk("counter", mo("Σ"), "declared", "how many times its input became nonzero"
                  + (f", reset {r}" if r else ""))
    if t == "anneal":
        return mk("anneal", sup("c", mi("k")), "declared",
                  f"a geometric schedule: T ← {num(b.params.get('cool'))} T each step")
    if t in ("schedule", "lookup"):
        pts = _points(b.params.get("table") or [])
        what = "its table against the clock" if t == "schedule" else "its table, linear between its points"
        if pts:
            return mk(t, None, "declared", what, sketch={"points": pts})
        return mk(t, F, "declared", what)
    if t == "expr":
        e = str(b.params.get("expr", ""))
        m = _expr_math(e)
        return mk("expr", m or F, "declared", f"u = {e}")
    if t == "select":
        return mk("select", mt(str(b.params.get("pick") or "first")), "declared", f"the {b.params.get('pick') or 'first'} of its inputs")
    if t == "cusum":
        return mk("cusum", None, "declared",
                  f"CUSUM: S ← max(0, S + d − k), on once S > h = {num(b.params.get('threshold'))}", sketch="cusum")
    if t == "budget":
        return mk("budget", None, "declared", f"its levels ({', '.join(map(str, b.params.get('levels') or []))}), "
                                              "stricter as the budget burns", sketch="zoh")
    if t == "judge":
        return mk("judge", row(F, mo("∈"), mo("{"), mt("pass"), mo(","), mt("fail"), mo("}")), "structural",
                  f"a judge: pass or fail" + (f", its threshold {b.params.get('threshold')}" if b.params.get("threshold") is not None else ""))
    if b.event_rule:
        return mk("emit", None, "structural", "an event rule: an impulse at each event it says, Σ δ(t − t_k)",
                  sketch="impulses")
    if s.role(b) == "collector":
        return mk("collector", mi("H"), "structural", "a collector: it measures, never acts (a sensor's mark)")
    return rung_mark(s, n)


# ---- the parts that are not blocks (the whole Blocks view only)

def process_math(pr: dict):
    """A goal's ``process:`` as a fraction: K e^(−θs) over τs + 1, or over s (integrating)."""
    k = mn(f"{float(pr['gain']):.3g}")
    th = pr.get("theta") or 0.0
    top = row(k, sup("e", row(mo("−"), mn(f"{th:.3g}"), mi("s")))) if th else k
    bottom = mi("s") if pr["form"] == "integrating" else row(mn(f"{pr['tau']:.3g}"), mi("s"), mo("+"), mn(1))
    return frac(top, bottom)


ONE_OVER_S = frac(mn(1), mi("s"))


def parts(d) -> None:
    """Each drawn part that is not a block given its mark: a stock's 1/s, a goal's process, a sensor's H (its switch and
    e^(−sT) when it polls, avg τ over a window), the samplers' switches, the hold's staircase and the dead zone."""
    for nid, n in d.nodes.items():
        if "mark" in n:
            continue
        fn, role = n.get("fn") or {}, n.get("role")
        m = None
        if role == "process" and fn.get("process_of") and fn.get("frac"):
            pr = d.s.goals[fn["process_of"]].process
            how = f"identified {pr['identified']}" if pr.get("identified") else "declared"
            m = mk("process", process_math(pr), "identified" if pr.get("identified") else "declared",
                   f"the loop {fn['process_of']}'s process ({how})", linear=True, above=how)
        elif fn.get("expr") == "1/s":
            m = mk("stock", ONE_OVER_S, "structural", "a stock: an integrator of its flows", linear=True)
        elif role == "sensor":
            H = row(mi("H"), mo("("), mi("s"), mo(")")) if fn.get("arg") else mi("H")
            if fn.get("sampled"):
                m = mk("sensor-poll", row(H, mo("="), E_SH), "structural", f"a sensor that polls every {fn.get('T')}: "
                       "a sampler, a delay of up to T", sampled=True, T=fn.get("T"), slight=bool(fn.get("slight")))
            elif str(fn.get("expr", "")).startswith("avg"):
                m = mk("sensor-avg", row(H, mo(":"), mt(fn["expr"])), "structural",
                       "a sensor that is a rate over a window: a moving average, (1 − e^(−sτ))/(sτ)", linear=True)
            else:
                m = mk("sensor", row(H, mo("="), mn(1), *([mo(","), mt(f"every {fn['every']}")] if fn.get("every") else [])),
                       "structural", "a sensor: what it reads goes back as it is", linear=True)
        elif n.get("kind") == "sampler":
            m = mk("sampler", None, "structural", f"a sampler: closed once every {fn.get('T')}", sketch="switch",
                   T=fn.get("T"))
        elif nid.startswith("evs:"):
            label = fn.get("name") or "event"
            m = mk("event-sampler", None, "structural", f"an event-based sampler ({fn.get('kind', '')})", sketch="switch",
                   T=None if label in ("event", "miss") else label, impulses=label in ("event", "miss"))
        elif nid.startswith("zoh:"):
            m = mk("zoh", None, "structural", "a zero-order hold: each value held for one period", sketch="zoh")
        elif nid.startswith("dz:"):
            m = mk("deadzone", None, "declared", "a dead zone: no step while the error is inside its band", sketch="deadzone")
        elif nid.startswith("dly:"):
            m = mk("delay", E_ST, "declared", "a dead time before the run", linear=True)
        if m is not None:
            n["mark"] = m
