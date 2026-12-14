"""What modelling3 assumed (story 21, docs/stories/21-what-modelling-could-not-settle.md): each choice a pass made where
the record could have read another way, said as an object of ``ergostat.assumption`` with how sure it is, and the few
whose answer would change the model asked in the Inbox (kind ``ask``), the most valuable first, at most ``MOST_OPEN``
at a time. An answer is a declared fact (invariant 11) the next pass keeps (``apply``): never a new general rule.

**What a pass says** (``drafted``, from dyninfer's model and the drafts of that pass):

- **a setpoint its records do not say**: a line (the loop is written at the median it kept, ``assumed:``, and asked in
  the Inbox by ``numbers/assumed.py``: keep it or say the level).
- **which stock a loop watches**, where another candidate fits its decisions about as well (R² within ``THIN``): asked,
  each candidate with its R². Answered, the next pass reads the loop at that sensor and refits its lag, sign and
  setpoint there (ask structure, fit numbers: askhuman-2). A clear margin is a line, settled.
- **a loop's law and how often it slips from it** (the rung signal of invariant 5): a line on its block. Its decisions'
  action against the level (``a + b·level``), and the share of decisions that moved against what that law says (or
  moved where it says hold): about 0, a program could do this; up to ``RELATION``, it follows its law mostly; past it,
  a relation, perhaps not a controller. Measured, never asked.
- **an end** (a state nothing has left): a line on its materialization, settled once ``ENOUGH`` entered it and none left,
  else can't tell. Not asked: modelling has no other reading to draft from an answer yet, and a question whose answer
  changes nothing is worth nothing (value of information).
- **a key** of each materialization modelling inferred: a line, settled (modelling2's key finder chose it).

**Value of a question**: the chance the draft is wrong there, times the facts the answer moves, over its cost to answer
(a pick 1, a number 2): askhuman-1's order (0.64 -> 0.935 in ten answers, median 7 a draft). Facts given to the order,
never a hand-kept list (invariant 14).

**Who answers** (``asks``, a setting of the modelling3 template, read by the Inbox; only under ``accept: all``):
``structure`` (the default, story 21): policy answers a structural question whose reading the record leans to by
``LEAN`` or more, with that reading, and leaves a near-even one to the owner; ``owner``: every question is the owner's;
``all``: policy answers every one with the reading it leans to, however little. Each policy answer says its rung (program: the
record's lean, no AI) and can be undone as any answer."""

from __future__ import annotations

import statistics

from . import dyndraft as dd

KIND = "ergostat.assumption"
MOST_OPEN = 3                 # questions open in the Inbox at a time, the most valuable first (story 21, decision 3)
ENOUGH = 20                   # entered a state and none left: settled an end
THIN = 0.1                    # a runner-up sensor within this R² of the chosen one: can't tell
LEAN = 0.75                   # policy answers a structural question only when the record leans this far to a reading
PROGRAM = 0.1                 # slips under this share: a program could do this
RELATION = 0.6                # slips past this share: a relation, perhaps not a controller
ASKS = ("structure", "owner", "all")


def item_of(key: str) -> str:
    return f"{KIND}/{key}"


def band(slips: float) -> str:
    """The rung signal's words for a slip rate (story 21, decision 5)."""
    if slips < PROGRAM:
        return "a program could do this"
    if slips <= RELATION:
        return "follows its law mostly"
    return "a relation, perhaps not a controller"


def _q(xs: list[float], f: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    i = (len(xs) - 1) * f
    lo = int(i)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def _num(x: float) -> float:
    return round(float(x), 3 if abs(x) < 10 else 1 if abs(x) < 1000 else 0)


def slips(pts: list[tuple[float, float, float]], fit: tuple[float, float]) -> tuple[float, int]:
    """The share of decisions that went against their law ``a + b·level``: moved the other way, or moved where it says
    hold (its predicted action under half a unit), of those where either moved. ``(share, decisions counted)``."""
    a, b = fit
    n = bad = 0
    for _, x, y in pts:
        pred = a + b * x
        ps = 0 if abs(pred) < 0.5 else (1 if pred > 0 else -1)
        ys = 0 if abs(y) < 1e-9 else (1 if y > 0 else -1)
        if ps == 0 and ys == 0:
            continue
        n += 1
        if ps != ys and ys != 0:
            bad += 1
    return (bad / n if n else 0.0), n


def _block(decides: str) -> str:
    return dd.name_of("observed", decides.split("/")[-1])


def _sensor_name(m: dict, spec, s: str) -> str:
    names = dd.stock_names(m, spec)
    return names.get(s) or s.replace(":", "-")


def drafted(m: dict, spec, found: list[dict], declared: dict | None = None) -> list[dict]:
    """Everything this pass assumed (see the module's words), each ``{key, about, of, part, says, reading, sure, by,
    value, lean, ask?, readings?, owner?, answer?...}``."""
    declared = declared or {}
    out: list[dict] = []
    try:
        names = dd.stock_names(m, spec)
    except Exception:                                   # noqa: BLE001  (a model it cannot name: its own words)
        names = {}
    nm = (lambda s: names.get(s) or str(s).replace(":", "-"))
    loops = m.get("loops") or {}
    ctls = m.get("controllers") or {}
    sensing: dict[str, int] = {}
    for lp in loops.values():
        proj = str(lp.get("sensor") or "").split(":", 1)[0]
        sensing[proj] = sensing.get(proj, 0) + 1
    # ---- loops: the law and its slips; the sensor where another fits about as well
    for ln, lp in sorted(loops.items()):
        decides = lp.get("decides") or ln
        if isinstance(lp.get("setpoint"), dict):
            continue                                    # (the outer loop of a cascade: its decisions are setpoints)
        block = _block(decides)
        try:
            pts = dd.decisions(m, lp, free=True)
        except Exception:                               # noqa: BLE001
            pts = []
        fit = dd.fit_line(pts) if pts else None
        if fit is not None:
            share, n = slips(pts, fit)
            if n >= 8:
                a, b = fit
                out.append({"key": dd.key_of("slips", decides), "about": "slips", "of": block, "part": "block",
                            "decides": decides,
                            "says": (f"its law: action = {_num(a):g} {'+' if b >= 0 else '-'} {abs(_num(b)):g}·"
                                     f"{nm(lp.get('sensor'))}; it slips from it {share:.0%} of {n} decisions: "
                                     f"{band(share)}"),
                            "reading": band(share), "slips": round(share, 3), "decisions": n,
                            "stable": f"{band(share)} {round(share, 1)} {b > 0}",
                            "sure": "settled", "by": "program", "value": 0.0})
        fits = sorted(((s, x.get("r2")) for s, x in ((ctls.get(decides) or {}).get("lags") or {}).items()
                       if isinstance(x, dict) and isinstance(x.get("r2"), (int, float))), key=lambda t: -t[1])
        chosen = lp.get("sensor")
        if fits and chosen:
            best = next((r for s, r in fits if s == chosen), fits[0][1])
            rivals = [(s, r) for s, r in fits if s != chosen and best - r <= THIN]
            said = declared.get("sensors", {}).get(decides)
            key = dd.key_of("sensor", decides)
            if said:
                continue
            if not rivals:
                runner = next(((s, r) for s, r in fits if s != chosen), None)
                out.append({"key": key, "about": "sensor", "of": block, "part": "block", "decides": decides,
                            "says": f"it watches {nm(chosen)} (R² {best:.2f})" + (
                                f"; the next, {nm(runner[0])}, fits at {runner[1]:.2f}" if runner else ""),
                            "reading": nm(chosen), "sure": "settled", "by": "program", "value": 0.0,
                            "stable": f"{chosen} {runner[0] if runner else ''}"})
                continue
            cands = [(chosen, best)] + rivals[:2]
            margin = best - max(r for _, r in rivals)
            lean = 0.5 + 0.5 * min(1.0, max(0.0, margin) / THIN)     # (even at no margin, sure at THIN)
            out.append({"key": key, "about": "sensor", "of": block, "part": "block", "decides": decides,
                        "ask": True,
                        "says": (f"{decides} decides on one of these, and they move together, so the fit cannot tell "
                                 f"them apart: " + " · ".join(f"{nm(s)} (R² {r:.2f})" for s, r in cands)
                                 + "; answered, the loop is read at that one and its lag and setpoint refitted there"),
                        "title": f"Which does {decides} watch?",
                        "reading": nm(chosen), "sure": "can't tell", "by": "program",
                        "readings": [{"verb": "approve" if i == 0 else f"pick-{i + 1}", "label": nm(s),
                                      "reading": nm(s), "answer": {"sensor": s, "decides": decides}}
                                     for i, (s, _) in enumerate(cands)],
                        "lean": round(lean, 3),
                        "value": round(2 * (1.0 - lean) * 3 / 1.0, 3)})      # (wrong-chance x 3 facts / a pick)
    # ---- a setpoint modelling3 assumed (the median level a loop kept: numbers/assumed.py asks it in the Inbox)
    for d in found:
        if d.get("what") != "loop" or not d.get("assumed") or d.get("setpoint") is None:
            continue
        out.append({"key": dd.key_of("setpoint", d["decides"]), "about": "setpoint", "of": d.get("block") or
                    _block(d["decides"]), "part": "block", "decides": d["decides"],
                    "says": (f"its records say no setpoint: held at the median level it kept, {d['setpoint']:g}, "
                             f"assumed (asked in the Inbox: keep it or say the level)"),
                    "reading": f"{d['setpoint']:g}", "sure": "can't tell", "by": "program", "value": 0.0,
                    "stable": f"{d['setpoint']:g}"})
    # ---- what the AI labellers split on, or agreed on against a program's test, sign or re-check (numbers/ailabel.py):
    #      the owner's question, never written and never dropped (a near-even lean: policy leaves it to the owner)
    from . import ailabel as al
    for q in al.questions(m, nm):
        if q["decides"] and q["decides"] in (declared.get("labels") or {}):
            continue
        out.append(q)
    # ---- ends and keys of the materializations, as lines
    ends: dict[tuple, int] = {}
    left: set = set()
    for f in (m.get("flows") or {}).values():
        proj = f.get("materialization")
        if not proj or f.get("kind") != "count":
            continue
        a = dd._state(f.get("from"), proj)
        z = dd._state(f.get("to"), proj) or f.get("sink")
        if a:
            left.add((proj, a))
        if z:
            ends[(proj, z)] = ends.get((proj, z), 0) + len(f.get("times") or ())
    for (proj, st), n in sorted(ends.items()):
        if (proj, st) in left or proj.startswith("ergostat."):
            continue
        k = (getattr(spec, "items", None) or {}).get(proj)
        if k is not None and st in (getattr(k, "finished", None) or []):
            continue                                    # (declared finished: nothing assumed)
        sure = "settled" if n >= ENOUGH else "can't tell"
        out.append({"key": dd.key_of("end", proj, st), "about": "end", "of": proj, "part": "materialization",
                    "says": (f"{st}: none of the {n} that entered it in the events read has left it: an end"
                             if n >= ENOUGH else
                             f"{st}: nothing has left it, but only {n} entered it in the events read: an end, perhaps"),
                    "reading": "an end", "sure": sure, "by": "program", "entered": n, "stable": sure,
                    "value": round((0.5 * (1 - n / ENOUGH) + 0.1) * (1 + sensing.get(proj, 0)), 3)
                    if n < ENOUGH else 0.0})
    try:
        from ..library.run import modelling2 as m2
        inferred = set(m2.inferred_materializations(spec))
    except Exception:                                   # noqa: BLE001
        inferred = set()
    for name in sorted(inferred):
        k = spec.items.get(name)
        if k is None:
            continue
        key = "/".join(map(str, k.key)) if k.key else k.id
        out.append({"key": dd.key_of("key", name), "about": "key", "of": name, "part": "materialization",
                    "says": f"an object is told by {key}", "reading": str(key), "sure": "settled",
                    "by": "program", "value": 0.0})
    return out


# ---- the record: each assumption an object, said again only when what it says changes

FIELDS = ("about", "of", "part", "says", "reading", "sure", "by", "rung", "value", "lean", "title", "decides", "readings",
          "slips", "decisions", "entered")


def sync(p, rows: list[dict], kept: dict, answered=()) -> tuple[dict, dict]:
    """Each row written as its object when it is new or says something new (``ergostat.assumption.said``, a line, or
    ``.asked``, a question); one no longer drafted ``gone``; one answered kept as answered (a declared fact) whatever the pass says.
    ``kept``: the last pass's ``{key: {state, says, reading, sure}}``; ``answered``: the keys answered in the record
    (an answer is given where the owner is, never in the pass's own state). Returns ``(kept, counts)``."""
    out, n = {}, {"said": 0, "asked": 0, "gone": 0, "kept": 0}
    now = {r["key"]: r for r in rows}
    for key in answered:
        kept[key] = {**(kept.get(key) or {}), "state": "answered"}
    for key, r in now.items():
        was = kept.get(key) or {}
        if was.get("state") == "answered":
            out[key] = was
            n["kept"] += 1
            continue
        state = "asked" if r.get("ask") else "said"
        # (said again only when what it means changes, never for a count that grew: ``stable``, else its words)
        sig = {"state": state, "says": r.get("stable") or r["says"], "reading": r.get("reading"), "sure": r.get("sure")}
        if all(was.get(k) == v for k, v in sig.items()):
            out[key] = was
            n["kept"] += 1
            continue
        data = {k: r[k] for k in FIELDS if r.get(k) not in (None, "", [])}
        data.setdefault("rung", "program")
        p.events.add(f"{KIND}.{state}", item=item_of(key), source="ergostat", data=data)
        out[key] = sig
        n[state] += 1
    for key, was in kept.items():
        if key in now or was.get("state") in ("gone", "answered"):
            if key not in out:
                out[key] = was
            continue
        p.events.add(f"{KIND}.gone", item=item_of(key), source="ergostat",
                     data={"sure": "gone", "why": "the pass no longer drafts what it was about"})
        out[key] = {**was, "state": "gone"}
        n["gone"] += 1
    return out, n


def _items(p, spec, states) -> list:
    from ..spec import items as its
    if KIND not in (getattr(spec, "items", None) or {}):
        return []
    _, _, got = its.in_states(p.events, spec, KIND, states=list(states), items=True)
    return got


def answered_keys(p, spec) -> set:
    """The keys of the questions answered in the record."""
    return {it.id.split("/", 1)[1] for it in _items(p, spec, ["answered"])}


def declared(p, spec) -> dict:
    """The answers given, as the facts a pass keeps: ``{sensors: {decides: sensor}}``."""
    out: dict = {"sensors": {}, "labels": {}}
    for it in _items(p, spec, ["answered"]):
        a = (it.fields or {}).get("answer") or {}
        if not isinstance(a, dict):
            continue
        if isinstance(a.get("label"), dict) and a["label"].get("decides"):
            out["labels"][a["label"]["decides"]] = a["label"]
        elif a.get("sensor") and a.get("decides"):
            out["sensors"][a["decides"]] = a["sensor"]
    return out


def apply(m: dict | None, said: dict) -> None:
    """The answers kept on a pass's model before it is drafted: a loop read at the sensor the owner (or policy) named,
    its lag and fit taken there (its numbers refitted at it, never asked)."""
    if not m:
        return
    m["declared"] = said
    if said.get("labels"):                       # (a labelling question answered: numbers/ailabel.py)
        from . import ailabel as al
        al.answered(m, said["labels"])
    for lp in (m.get("loops") or {}).values():
        s = said.get("sensors", {}).get(lp.get("decides"))
        if not s or s == lp.get("sensor") or s not in (m.get("stocks") or {}):
            continue
        fit = ((m.get("controllers") or {}).get(lp.get("decides")) or {}).get("lags", {}).get(s) or {}
        lp["sensor"] = s
        if fit.get("lag") is not None:
            lp["sensor_lag"] = float(fit["lag"])
        if fit.get("lag_s") is not None:
            lp["lag_s"] = float(fit["lag_s"])
        lp["evidence"] = {**(lp.get("evidence") or {}), "r2": fit.get("r2"), "declared": True}


# ---- the Inbox: the most valuable open questions, and their answers

def setting(spec) -> str:
    """Who answers under accept: all (the template's ``asks``, on the structure finder's run line), else ``structure``."""
    for b in (getattr(spec, "blocks", None) or {}).values():
        w = str((getattr(b, "params", None) or {}).get("run") or "").split()
        if "--asks" in w and w.index("--asks") + 1 < len(w) and w[w.index("--asks") + 1] in ASKS:
            return w[w.index("--asks") + 1]
    return "structure"


def policy_verb(f: dict, asks: str) -> str | None:
    """The verb policy answers with under ``asks``; None when the question is the owner's."""
    if asks == "owner":
        return None
    return "approve" if asks == "all" or float(f.get("lean") or 0.0) >= LEAN else None


def entries(p, spec, now: float) -> list[dict]:
    """The open questions as Inbox entries (kind ``ask``, type question), the ``MOST_OPEN`` most valuable; each says
    its readings as buttons, and who answers it under ``accept: all``."""
    got = [it for it in _items(p, spec, ["asked"]) if isinstance((it.fields or {}).get("readings"), list)]
    if not got:
        return []
    got.sort(key=lambda it: (-float((it.fields or {}).get("value") or 0.0), it.entered or 0.0))
    asks = setting(spec)
    out = []
    rest = len(got) - MOST_OPEN
    for it in got[:MOST_OPEN]:
        f = it.fields or {}
        key = it.id.split("/", 1)[1]
        rs = [r for r in f["readings"] if isinstance(r, dict) and r.get("verb")]
        verbs = [r["verb"] for r in rs]
        pv = policy_verb(f, asks)
        e = {"id": f"ask/{key}", "kind": "ask", "type": "question", "time": float(it.entered or now),
             "link": f"/item/{it.id}", "verbs": verbs, "class": f"ask:{f.get('about')}",
             "subject": f"{f.get('part') or 'part'}.{f.get('of')}" if f.get("of") else "",
             "summary": str(f.get("title") or f.get("says") or key), "title": str(f.get("title") or f.get("says")),
             "why": "", "waits": (f"what modelling could not settle: {f.get('sure') or 'open'}; the answer is kept as "
                                  f"a declared fact the next pass keeps"
                                  + (f" ({rest} more asked as these are answered)" if rest > 0 else "")),
             "details": [],
             "buttons": [{"verb": r["verb"], "label": str(r.get("label") or r["verb"])} for r in rs],
             "change": {"summary": str(f.get("says") or "")},
             "from": {"name": "modelling", "rung": "program"}}
        if pv is None:
            e["owners"] = ("accept: all leaves it to you: asks: owner" if asks == "owner"
                           else "accept: all leaves it to you: the record does not lean far enough either way")
        else:
            e["policy_verb"] = pv
        out.append(e)
    return out


class AskError(ValueError):
    pass


def answer(p, spec, key: str, verb: str, n: float | None = None, note: str | None = None, by: str = "owner") -> str:
    """An open question answered with one of its readings: written as
    ``ergostat.assumption.answered`` with the reading, the fact the next pass keeps, and who gave it."""
    from ..spec import items as its
    it = its.one(p.events, spec, item_of(key), KIND)
    if it is None or it.state != "asked":
        raise AskError(f"{key} is not an open question")
    f = it.fields or {}
    r = next((x for x in f.get("readings") or [] if isinstance(x, dict) and x.get("verb") == verb), None)
    if r is None:
        raise AskError(f"{key} is answered with " + " or ".join(str(x.get("verb")) for x in f.get("readings") or []))
    a = dict(r.get("answer") or {})
    reading = str(r.get("reading") or r.get("label") or verb)
    policy = "policy" in str(note or "")
    p.events.add(f"{KIND}.answered", item=item_of(key), source=by,
                 data={"answer": a, "reading": reading, "sure": "answered", "by": by,
                       "rung": "program" if policy else "person", **({"note": note} if note else {})})
    return f"answered: {reading}; kept as a declared fact, read by the next modelling pass"
