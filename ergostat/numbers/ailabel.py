"""AI labels the candidates the programs drafted (insight report §5 step 7; wave2-5-1/2/3): each controller family
dyninfer found (its records followed by its valves' events, looped or not) and each reaction the shapes finder found
("B follows A on the same object within w", a pseudo-family: ``dyninfer/shapes.py``) is put to ``N`` independent AI
labellers, each given the same program digest (the candidates' numbers, the stocks and flows they can name), and each
answers, per candidate, its role (a controller, the outer loop of a cascade, or not one), what it senses, its sign,
its lag and its setpoint. AI never proposes a loop no program row stands for (it invents plausible rules on records
with no decision families: wave2-5-4), and never sees a name the record does not carry.

**Accepted** only when every labeller agrees (the role, the sensor, the sign) **and** a program re-check, no AI,
confirms it on the record (``recheck``): the controller acts (it has valves: its valves' events follow its records)
and senses (its actions at the labelled sensor, at the best lag, move with the level the labelled way in both halves
of the record, ``R_MIN`` at least, and never a stock its own valves fill). A reaction is re-checked on its own null
(its shifted triggers). What is accepted goes into the inference model as a loop marked ``labelled`` (by AI, the
labellers' agreement and the re-check said), drafted by ``dyndraft`` as any loop is, marked inferred (invariant 11),
judged and written through the change pipeline as any loop is (in the engine: loopjudge holds it out).

What the programs settled stays theirs: a loop a claims test refused (closure, the timing null, echoes, feedforward)
is never overruled by agreement (labellers agree on what is plausible, not on what is true: OCEL 59/66); a program's
sign or a law's setpoint is never replaced. A labelled setpoint is used only where the program has none its records
carry and would assume the median or read a line's crossing, and only within the levels the record kept.

**Split** (the labellers disagree, or agree against a program's test or sign): never written, never dropped; said as a
question for the Inbox (``ergostat.assumption``, kind ``ask``: ``assumptions.drafted``), each reading a button, the
answer a declared fact the next pass keeps (``assumptions.apply``).

Off unless the modelling3 use turns it on (``ai-label``); its cost bounded by a day's dollars and by asking only when
the candidates changed (the labels of a candidate set are kept by its signature). Standard library only; the call is
``modeller.call`` (``ERGOSTAT_AI`` names a stand-in that answers as ``claude -p`` does)."""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import statistics
from bisect import bisect_left, bisect_right

N = 3                     # independent labellers
MODEL = "opus"            # wave2-5-2: Haiku is no role reader alone (P 0.27-0.44); Opus 0.73 blind, 0.86 held out
R_MIN = 0.3               # the re-check: actions move with the level this much (|r|) in each half of the record
LAGS_MOST = 12            # lags the re-check tries
R_ONE = 0.6               # ... or this in the one half a dormant level moves in (``ONE_HALF_N`` records off nought)
ONE_HALF_N = 12
SP_TOL = 0.1              # labelled setpoints agree within this share of their median (or SP_ABS)
SP_ABS = 0.5
ROWS_MOST = 30            # candidates asked about in one call (the most active first)
REACTIONS_MOST = 20
TIMEOUT = 600.0
TESTED = ("closure", "open", "timing", "echo", "feedforward", "inputs", "shift", "stronger than")


# ---- the candidates: what the programs drafted

def _fam_name(f) -> str:
    return "/".join(str(x) for x in f if x)


def _fam(rec, decides: str):
    return next((f for f in rec.by_fam if _fam_name(f) == decides), None)


def _num(x) -> float:
    x = float(x)
    return round(x, 3 if abs(x) < 10 else 1 if abs(x) < 1000 else 0)


def _levels(series, span: tuple[float, float] | None = None) -> tuple[float, float, float] | None:
    """A level's low, median over time and high (on a grid of 200 instants across ``span``, else its own points)."""
    try:
        pts = series.levels()
        if span is not None and span[1] > span[0]:
            step = (span[1] - span[0]) / 200
            vs = series.grid(span[0], step, 201)
        else:
            vs = [v for _, v in pts]
    except Exception:                                   # noqa: BLE001
        return None
    vs = [v for v in vs if v is not None and math.isfinite(v)]
    if not vs:
        return None
    return min(vs), statistics.median(vs), max(vs)


def _span(m: dict) -> tuple[float, float] | None:
    rec = m.get("record")
    return (rec.t0, rec.t1) if rec is not None else None


def stock_rows(m: dict) -> dict:
    """``{stock: {id, what, lo, med, hi}}``: each stock dyninfer holds, as the labellers may name it (``S1``...)."""
    out = {}
    for i, (n, s) in enumerate(sorted((m.get("stocks") or {}).items()), 1):
        of = s.get("of") or {}
        what = (f"objects of {of['materialization']} in {'/'.join(of.get('states') or [])}" if of.get("materialization")
                and of.get("states") else f"the sum of {of.get('sum')} over {of.get('materialization')}" if of.get("sum")
                else f"a reading: {of.get('reading')}" if of.get("reading") else s.get("kind") or "a level")
        lv = _levels(s.get("series"), _span(m)) if s.get("series") is not None else None
        out[n] = {"id": f"S{i}", "name": n, "what": what, **({"lo": _num(lv[0]), "med": _num(lv[1]), "hi": _num(lv[2])}
                                                          if lv else {}),
                  **({"dormant": True} if s.get("dormant") else {})}
    return out


def flow_rows(m: dict) -> dict:
    out = {}
    for i, (n, f) in enumerate(sorted((m.get("flows") or {}).items()), 1):
        out[n] = {"id": f"F{i}", "name": n, "from": f.get("from"), "to": f.get("to") or f.get("sink"),
                  "moves": len(f.get("times") or ())}
    return out


def _fields(rec, fam) -> list[dict]:
    """The numbers a family's records carry that vary: path, count, low, median, high."""
    out = []
    for path, n in sorted(rec.paths(fam).items(), key=lambda x: -x[1])[:12]:
        vs = [v for _, v in rec.field(fam, path)]
        if len(set(vs)) < 2 or min(vs) > 1e9:
            continue
        out.append({"path": path, "n": n, "lo": _num(min(vs)), "med": _num(statistics.median(vs)), "hi": _num(max(vs)),
                    "distinct": len(set(vs))})
    return out[:8]


def _evidence(m: dict, decides: str) -> list[dict]:
    """The structure finder's fits of a controller's actions at each sensor (its best per sensor), as numbers."""
    prep = (m.get("searched") or {}).get(decides) or {}
    best: dict = {}
    for what, fs in (prep.get("fits") or {}).items():
        for f in fs:
            s = f.get("sensor")
            r2 = float(f.get("r2") or 0.0)
            if s is None or (s in best and r2 <= best[s]["r2"]):
                continue
            hz = f.get("hazard") or {}
            best[s] = {"sensor": s, "action": what, "lag": f.get("lag"), "r2": round(r2, 3),
                       "slope": 1 if (f.get("slope") or 0) > 0 else -1, "halves": f.get("signs"),
                       **({"echoes_its_own_valves": True} if f.get("follows") else {}),
                       **({"law": hz.get("form"), "bits": hz.get("bits"), "slips": hz.get("eps"),
                           "law_setpoint": hz.get("sp")} if hz else {})}
    return sorted(best.values(), key=lambda x: -x["r2"])[:6]


def rows(m: dict, drafts: list[dict] | None = None, shapes: dict | None = None) -> list[dict]:
    """The candidates to label: each controller family with valves or one that hands a value on (``C1``...), with
    the program's reading of it; each reaction the shapes finder found not strong enough to draft alone (``R1``...)."""
    rec = m.get("record")
    ctls = m.get("controllers") or {}
    loops = m.get("loops") or {}
    claims = m.get("claims") or {}
    handers = {src.rsplit(":", 1)[0] for src in (m.get("handed") or {}).values()}
    by_dec = {}
    for ln, lp in loops.items():
        by_dec.setdefault(lp.get("decides"), []).append((ln, lp))
    said = {}
    for d in drafts or []:
        if d.get("what") == "loop" and d.get("decides"):
            said.setdefault(d["decides"], []).append(d)
    out = []
    cands = [(dec, c) for dec, c in ctls.items() if c.get("valves") or dec in handers or dec in by_dec]
    cands.sort(key=lambda x: -int(x[1].get("records") or 0))
    for dec, c in cands[:ROWS_MOST]:
        fam = _fam(rec, dec) if rec is not None else None
        prog = []
        for ln, lp in by_dec.get(dec, []):
            cl = claims.get(ln) or {}
            prog.append({"loop": ln, "sensor": lp.get("sensor"), "sign": lp.get("sign"),
                         "lag_s": round(float(lp.get("lag_s") or 0.0)), "outer": not lp.get("valves"),
                         "claim": "kept" if cl.get("kept", True) else f"refused: {cl.get('why')}"})
        refused = [cl for ln, cl in claims.items() if cl.get("decides") == dec and not cl.get("kept")]
        out.append({"id": f"C{len(out) + 1}", "kind": "controller", "decides": dec,
                    "records": c.get("records"), "period_s": round(float(c.get("period") or 0.0), 1),
                    "valves": list(c.get("valves") or []), "hands_on": dec in handers,
                    "consts": c.get("consts") or {}, "fields": _fields(rec, fam) if fam is not None else [],
                    "evidence": _evidence(m, dec), "program": prog,
                    "refused": [{"sensor": cl.get("sensor"), "why": cl.get("why")} for cl in refused],
                    "drafted": [{"state": "written" if d.get("raw") else "waits" if d.get("waits") else "unexpressed",
                                 **({"why": d.get("unexpressed")} if d.get("unexpressed") else {})}
                                for d in said.get(dec, [])]})
    k = 0
    for i, r in enumerate((shapes or {}).get("reactions") or []):
        if r.get("strong") or k >= REACTIONS_MOST:
            continue
        k += 1
        out.append({"id": f"R{k}", "kind": "reaction", "index": i, "says": r.get("says"), "n": r.get("n"),
                    "share": r.get("share"), "shuffled": r.get("shuffled"), "p": r.get("p"), "lag_s": r.get("lag_s"),
                    "covers": r.get("covers"), "direct": r.get("direct"), "regular": r.get("regular"),
                    **({"then": r["then"]} if r.get("then") else {})})
    return out


# ---- the prompt

BRIEF = """You are a control-systems and system-dynamics engineer labelling candidates that PROGRAMS drafted from the
raw event record of a running system. Programs did the measuring: you only judge what each candidate is. You cannot
run anything; the numbers below are all you know. Names may be opaque tokens: judge by the numbers, not the names.

Definitions.
- A CONTROLLER decides, again and again, to move a level toward a setpoint: what it does (its valves: the flows its
  records are followed by) depends on a level it SENSES, and what it does changes that level (feedback, a closed
  loop). A rule, program or person can be one.
- NOT a controller: a schedule (acts at fixed times whatever the level), a relay/feedforward (acts on what arrives,
  never on the level its acts change), an echo (a "level" that is only the sum of its own past acts), a measurement
  or report, a lifecycle step that simply follows another (build then test; firing then resolved), a coincidence.
- An OUTER controller sets another controller's target (a cascade): it has no valves of its own and hands a value on.
- SIGN: +1 if MORE of the sensed level makes it act MORE on its valve (or hand on a higher value); -1 if LESS.
- LAG_S: typical seconds from a change in the sensed level to the valve's effect landing (including waiting for its
  next decision: about half its period plus any delay).
- SETPOINT: the level it holds the sensed stock at (a number), or null if you cannot tell.
- A REACTION row: "B follows A on the same object within w" (with the share of A followed, and how often B follows A
  when A's times are shifted at random). Say "controller" only when B is an act that corrects or responds to the
  condition A signals (a restart after a crash, a replacement after a failed check, a rollback after a bad deploy,
  a mitigation after an incident is declared); a lifecycle's next step, a report of the same state, or one act
  written twice is "not". SIGN for a reaction: +1.

For each candidate decide its role, and for a controller each loop it closes: what it senses (a stock id S..., one
of the stocks listed), its valves (flow ids F..., among the candidate's valves), its sign, lag and setpoint. A
controller may close more than one loop (different valves on different stocks). Prefer the program's evidence: an
"action" moving with a stock in both halves of the record ("halves" both the same sign) at a good r2 is a sensor; a
fit marked echoes_its_own_valves is not one.

Answer ONLY with JSON, no prose before or after:
{"labels": [{"id": "C1", "role": "controller|outer|not", "why": "one line: the numbers that decided it",
             "loops": [{"sensor": "S2", "valves": ["F3"], "sign": 1, "lag_s": 300, "setpoint": 8}]},
            {"id": "R1", "role": "controller|not", "why": "...", "sign": 1}]}
"loops" is [] for "not". Label every candidate id given."""


def _short(x: dict) -> str:
    return json.dumps(x, separators=(",", ":"), default=str)


def prompt(m: dict, rws: list[dict], seed: int = 0) -> str:
    """The labellers' prompt: the brief, the stocks and flows by id, each candidate's numbers (the order of the
    candidates and of each one's evidence shuffled by ``seed``, so labellers are not one reading in one order)."""
    rng = random.Random(seed)
    srows, frows = stock_rows(m), flow_rows(m)
    sid = {n: x["id"] for n, x in srows.items()}
    fid = {n: x["id"] for n, x in frows.items()}
    lines = [BRIEF, "", "## Stocks (levels the record keeps)"]
    for x in srows.values():
        lines.append(f"{x['id']}: {x['what']}" + (f"; level low {x['lo']}, median {x['med']}, high {x['hi']}"
                                                   if "lo" in x else "") + ("; dormant (mostly 0)" if x.get("dormant")
                                                                            else ""))
    lines += ["", "## Flows (moves between stocks; None: in from or out to nowhere)"]
    for x in frows.values():
        lines.append(f"{x['id']}: {sid.get(x['from'], x['from'])} -> {sid.get(x['to'], x['to'])}, {x['moves']} moves")
    lines += ["", "## Candidates"]
    rs = list(rws)
    rng.shuffle(rs)
    for r in rs:
        if r["kind"] == "controller":
            ev = [{**e, "sensor": sid.get(e["sensor"], e["sensor"])} for e in r["evidence"]]
            rng.shuffle(ev)
            prog = [{**p, "sensor": sid.get(p["sensor"], p["sensor"])} for p in r["program"]]
            lines.append(f"### {r['id']}: the family {r['decides']}: {r['records']} records, every ~{r['period_s']} s")
            lines.append(f"valves (flows whose moves follow its records within seconds): "
                         f"{', '.join(fid.get(v, v) for v in r['valves']) or 'none'}"
                         + ("; it hands a value to another controller" if r["hands_on"] else ""))
            if r["consts"]:
                lines.append(f"constants its records carry: {_short(r['consts'])}")
            if r["fields"]:
                lines.append("numbers its records carry: " + "; ".join(
                    f"{f['path']} ({f['distinct']} values, {f['lo']}..{f['med']}..{f['hi']})" for f in r["fields"]))
            lines.append("program fits of its actions at each stock (lag s, out-of-sample r2, slope sign, halves): "
                         + (" | ".join(_short(e) for e in ev) or "none"))
            if prog:
                lines.append("the program's reading: " + " | ".join(_short(p) for p in prog))
            for x in r["refused"]:
                lines.append(f"a program test refused a loop of it at {sid.get(x['sensor'], x['sensor'])}: {x['why']}")
        else:
            lines.append(f"### {r['id']}: a reaction: {r['says']}; window lag median {r['lag_s']} s; covers "
                         f"{r['covers']} of its objects; p {r['p']}" + ("; on the trigger's own object" if r["direct"]
                                                                       else "; on an object it references")
                         + ("; its lags are regular (a program's)" if r["regular"] else "")
                         + (f"; then: {'; '.join(r['then'])}" if r.get("then") else ""))
    return "\n".join(lines)


def parse(text: str) -> dict:
    """A labeller's answer: ``{id: label}`` (an answer that is no JSON: none)."""
    s, e = (text or "").find("{"), (text or "").rfind("}")
    if s < 0 or e <= s:
        return {}
    try:
        got = json.loads(text[s:e + 1])
    except ValueError:
        return {}
    out = {}
    for x in (got.get("labels") or []) if isinstance(got, dict) else []:
        if isinstance(x, dict) and isinstance(x.get("id"), str):
            out[x["id"]] = x
    return out


# ---- agreement, and the program's re-check

def _sign(x) -> int | None:
    try:
        v = int(x)
    except (TypeError, ValueError):
        return None
    return v if v in (-1, 1) else None


def _float(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def agree(rws: list[dict], answers: list[dict], m: dict) -> list[dict]:
    """Each candidate's verdict from its labels: ``unanimous`` (every labeller gave the same role and, for each loop,
    the same sensor and sign: lag the median, setpoint the median when they agree within ``SP_TOL``), ``split``
    (the readings each gave), or ``unlabelled`` (a labeller said nothing of it)."""
    srows = stock_rows(m)
    by_id = {x["id"]: n for n, x in srows.items()}
    frows = flow_rows(m)
    fby_id = {x["id"]: n for n, x in frows.items()}
    out = []
    for r in rws:
        labs = [a.get(r["id"]) for a in answers]
        if not labs or any(x is None for x in labs):
            out.append({"row": r, "verdict": "unlabelled", "labels": labs})
            continue
        roles = [str(x.get("role") or "").strip().lower() for x in labs]
        whys = [str(x.get("why") or "")[:200] for x in labs]
        if r["kind"] == "reaction":
            if len(set(roles)) == 1:
                out.append({"row": r, "verdict": "unanimous", "role": roles[0], "sign": 1, "why": whys})
            else:
                out.append({"row": r, "verdict": "split", "roles": roles, "why": whys})
            continue
        readings = []
        for x in labs:
            got = {}
            for lp in x.get("loops") or [] if str(x.get("role")).lower() != "not" else []:
                if not isinstance(lp, dict):
                    continue
                s = by_id.get(str(lp.get("sensor") or "").strip())
                if s is None:
                    continue
                got[s] = {"sign": _sign(lp.get("sign")), "lag_s": _float(lp.get("lag_s")),
                          "setpoint": _float(lp.get("setpoint")),
                          "valves": [fby_id[v] for v in lp.get("valves") or [] if v in fby_id]}
            readings.append(got)
        if len(set(roles)) != 1 or len({frozenset(g) for g in readings}) != 1 or any(
                len({g[s]["sign"] for g in readings}) != 1 or None in {g[s]["sign"] for g in readings}
                for s in readings[0]):
            out.append({"row": r, "verdict": "split", "roles": roles, "readings": readings, "why": whys})
            continue
        loops = []
        for s in readings[0]:
            lags = [g[s]["lag_s"] for g in readings if g[s]["lag_s"] is not None]
            sps = [g[s]["setpoint"] for g in readings]
            sp = None
            if all(v is not None for v in sps):
                med = statistics.median(sps)
                if all(abs(v - med) <= max(SP_ABS, SP_TOL * abs(med)) for v in sps):
                    sp = med
            vs = sorted(set(readings[0][s]["valves"]).intersection(*[set(g[s]["valves"]) for g in readings[1:]]))
            loops.append({"sensor": s, "sign": readings[0][s]["sign"], "lag_s": statistics.median(lags) if lags else None,
                          "setpoint": sp, "setpoints": sps, "valves": vs})
        out.append({"row": r, "verdict": "unanimous", "role": roles[0], "loops": loops, "why": whys})
    return out


def _corr(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 6:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy)


def _saw(m: dict, decides: str, path: str) -> bool:
    """A number its records carry that is what the controller read or was handed, never what it did (dyninfer's own
    exclusions, ``loops.decisions``): a reading of a stock or an auxiliary, a value handed to it, a count of objects
    named alike (``counted``). Such a number tracks the level by construction: it would re-check any loop at r 1."""
    key = f"{decides}:{path}"
    r = (m.get("readings") or {}).get(key) or {}
    return bool(r.get("stock") or r.get("aux") or key in (m.get("handed") or {})
                or path in ((m.get("counted") or {}).get(decides) or {}))


def recheck(m: dict, decides: str, sensor: str, sign: int, valves: list[str] | None = None) -> dict:
    """The program's re-check of a labelled loop, no AI: ``{ok, acts, senses, lag, r, how, action}``. It acts: the
    controller has valves (each labelled valve one of them). It senses: what it does after each record (its valves'
    moves within its window, or a number its records carry) at the level ``lag`` before, correlates the labelled way
    in each half of the record (cut at the inference's cut), at least ``R_MIN``, at the lag best in the first half;
    never a stock its own valves fill (an echo)."""
    from .dyninfer.loops import TIE, window
    rec = m["record"]
    ctl = (m.get("controllers") or {}).get(decides) or {}
    fam = _fam(rec, decides)
    mine = list(ctl.get("valves") or [])
    vs = [v for v in (valves or []) if v in mine] or mine
    out = {"ok": False, "acts": bool(vs), "senses": False, "lag": None, "r": None, "action": None}
    st = (m.get("stocks") or {}).get(sensor)
    if fam is None or not vs or st is None or st.get("series") is None:
        out["how"] = ("it has no valves of its own" if not vs else "no such family or stock")
        return out
    if any((m["flows"].get(v) or {}).get("to") == sensor for v in vs) and all(
            (m["flows"].get(v) or {}).get("from") != sensor for v in vs) and sign > 0:
        out["how"] = "its own valves fill what it would sense, and it acts more the fuller it is: an echo"
        return out
    ser = st["series"]
    win = window(rec, fam)
    marks = sorted(t for v in vs for t in (m["flows"].get(v) or {}).get("times") or ())
    ts = [rec.when[e] for e in rec.by_fam.get(fam, [])]
    acts = {"valves": [float(bisect_right(marks, t + win) - bisect_left(marks, t)) for t in ts]}
    for f in _fields(rec, fam):
        if _saw(m, decides, f["path"]):
            continue                              # (what it read or was handed: never its decision, as dyninfer's)
        vals = dict((rec.when[e], rec.nums.get(e, {}).get(f["path"])) for e in rec.by_fam.get(fam, []))
        acts[f"field:{f['path']}"] = [vals.get(t) for t in ts]
    period = float(ctl.get("period") or 0.0)
    grid = [float(x) for x in ((m.get("searched") or {}).get(decides) or {}).get("lags") or []]
    lags = sorted({0.0, *(x for x in grid if 0 <= x <= max(3 * period, 600.0))})[:LAGS_MOST]   # (never after it)
    best = None
    for name, ys in acts.items():
        for lag in lags:
            tr, te = ([], []), ([], [])
            for t, y in zip(ts, ys):
                if y is None:
                    continue
                x = ser.at(t - lag - TIE)
                if x is None or not math.isfinite(x):
                    continue
                h = tr if t <= rec.cut else te
                h[0].append(x)
                h[1].append(float(y))
            r1, r2 = _corr(*tr), _corr(*te)
            if r1 is None and r2 is None:
                continue
            if r1 is None or r2 is None:          # (a dormant level, still in one half: that half alone, harder)
                one = r1 if r1 is not None else r2
                h = tr if r1 is not None else te
                if sum(1 for x in h[0] if x) < ONE_HALF_N:
                    continue
                score = sign * one - (R_ONE - R_MIN)
                pick = score
            else:
                score = min(sign * r1, sign * r2)
                pick = sign * r1                  # (chosen on the first half alone; the second half only judges it)
            if best is None or pick > best[0]:
                best = (pick, score, name, lag, r1, r2)
    if best is None:
        out["how"] = "too few records, or a level that never moves, in both halves"
        return out
    _pick, score, name, lag, r1, r2 = best
    out.update(lag=lag, r=[None if r1 is None else round(r1, 3), None if r2 is None else round(r2, 3)], action=name)
    out["senses"] = score >= R_MIN
    out["ok"] = out["acts"] and out["senses"]
    said = lambda r: "no move of the level" if r is None else f"r {r:+.2f}"   # noqa: E731
    out["how"] = (f"{name} after each record at the level {lag:g} s before: {said(r1)} in the first half, "
                  f"{said(r2)} in the second" + ("" if out["senses"] else
                                                 f" (the labelled sign {sign:+d} wants {R_MIN} or more in both, or "
                                                 f"{R_ONE} in the one the level moves in)"))
    return out


# ---- applied to the inference

def _tested_away(cl: dict) -> bool:
    why = str(cl.get("why") or "")
    return not cl.get("kept", True) and not why.startswith("no law") and "its own valves fill" not in why


def _within(m: dict, sensor: str, v: float) -> bool:
    lv = _levels(((m.get("stocks") or {}).get(sensor) or {}).get("series"), _span(m))
    return lv is not None and lv[0] - 1e-9 <= v <= lv[2] + 1e-9


def apply(m: dict, verdicts: list[dict], model: str = MODEL, n: int = N) -> dict:
    """The verdicts kept on the inference ``m`` before it is drafted: a unanimous, re-checked loop the program had
    not read added to ``m["loops"]`` (``labelled``), a labelled setpoint kept on a program's loop where its own is no
    more than assumed or a line's crossing; every split, and every agreement the program's tests or sign stand
    against, kept as a question (``m["ailabel"]["asks"]``). Returns the counts."""
    from . import dyndraft as dd
    loops = m.setdefault("loops", {})
    claims = m.setdefault("claims", {})
    ctls = m.get("controllers") or {}
    lab = m.setdefault("ailabel", {})
    asks, accepted, settled, checks = [], [], [], []
    counts = {"rows": len(verdicts), "unanimous": 0, "split": 0, "accepted": 0, "confirmed": 0, "setpoints": 0,
              "refused": 0, "asked": 0, "reactions": 0}
    agreed = f"{n} of {n} labellers ({model}) agreed"
    owners = set(((m.get("declared") or {}).get("labels") or {}))
    for v in verdicts:
        r = v["row"]
        if v["verdict"] == "split":
            counts["split"] += 1
            asks.append({"row": r["id"], "kind": r["kind"], "decides": r.get("decides"), "says": r.get("says"),
                         "roles": v.get("roles"), "readings": v.get("readings"), "why": v.get("why"),
                         "because": "the labellers disagree"})
            continue
        if v["verdict"] != "unanimous":
            continue
        counts["unanimous"] += 1
        if r["kind"] == "reaction":
            if v["role"] == "controller":
                accepted.append({"reaction": r["index"], "says": r["says"], "labelled": agreed,
                                 "recheck": f"its shifted triggers: {r['shuffled']} against {r['share']}, p {r['p']}"})
                counts["reactions"] += 1
            else:
                settled.append({"row": r["id"], "says": r["says"], "reading": "not a controller", "labelled": agreed})
            continue
        dec = r["decides"]
        if dec in owners:                         # (the owner answered of it: a declared fact, never relabelled)
            counts.setdefault("owners", 0)
            counts["owners"] += 1
            continue
        have = {lp.get("sensor"): (ln, lp) for ln, lp in loops.items() if lp.get("decides") == dec}
        if v["role"] == "not":
            if have:
                asks.append({"row": r["id"], "kind": "controller", "decides": dec, "roles": ["not"] * n,
                             "why": v["why"], "because": "the labellers say no controller; the program found a loop"})
                counts["asked"] += 1
            else:
                settled.append({"row": r["id"], "decides": dec, "reading": "not a controller", "labelled": agreed})
            continue
        for L in v.get("loops") or []:
            s = L["sensor"]
            if s in have:
                ln, lp = have[s]
                if L["sign"] != lp.get("sign"):
                    asks.append({"row": r["id"], "kind": "controller", "decides": dec, "sensor": s,
                                 "because": f"the labellers say sign {L['sign']:+d}; the program's fit says "
                                            f"{lp.get('sign'):+d}", "why": v["why"]})
                    counts["asked"] += 1
                    continue
                counts["confirmed"] += 1
                lp.setdefault("labelled", {}).update({"by": "ai", "agreed": agreed, "lag_s": L["lag_s"]})
                if L["setpoint"] is not None and not isinstance(lp.get("setpoint"), dict):
                    _sp, how = dd.setpoint(m, lp)
                    own = how.startswith(("the constant", "held object", "handed", "implied by its law"))
                    if own and _sp is not None and abs(_sp - L["setpoint"]) > max(SP_ABS, SP_TOL * abs(_sp)):
                        asks.append({"row": r["id"], "kind": "setpoint", "decides": dec, "sensor": s,
                                     "because": f"the labellers say {L['setpoint']:g}; the program's says {_sp:g} "
                                                f"({how})", "why": v["why"]})
                        counts["asked"] += 1
                    elif not own and _within(m, s, L["setpoint"]):
                        lp["labelled"]["setpoint"] = round(L["setpoint"], 3)
                        lp["labelled"]["setpoint_was"] = how
                        counts["setpoints"] += 1
                continue
            refused = [cl for cl in claims.values() if cl.get("decides") == dec and cl.get("sensor") == s
                       and _tested_away(cl)]
            if refused:
                asks.append({"row": r["id"], "kind": "controller", "decides": dec, "sensor": s,
                             "because": f"the labellers say it senses this; a program test said not a loop: "
                                        f"{refused[0].get('why')}", "why": v["why"]})
                counts["refused"] += 1
                continue
            chk = recheck(m, dec, s, L["sign"], L["valves"])
            checks.append({"row": r["id"], "decides": dec, "sensor": s, **chk})
            if not chk["ok"]:
                asks.append({"row": r["id"], "kind": "controller", "decides": dec, "sensor": s, "sign": L["sign"],
                             "because": f"the labellers agree; the program's re-check does not: {chk['how']}",
                             "why": v["why"]})
                counts["asked"] += 1
                continue
            ctl = ctls.get(dec) or {}
            period = float(ctl.get("period") or 0.0)
            vs = [x for x in L["valves"] if x in (ctl.get("valves") or [])] or list(ctl.get("valves") or [])
            name = f"loop:{dec}" if not have and f"loop:{dec}" not in loops else f"loop:{dec}#{s}"
            prog_lag = period / 2 + float(chk["lag"] or 0.0)
            rs = [x for x in chk["r"] if x is not None]
            lp = {"name": name, "decides": dec, "sensor": s, "sensor_lag": float(chk["lag"] or 0.0), "setpoint": None,
                  "acts_on": [f"flow:{x}" for x in vs], "valves": vs, "sign": L["sign"], "period_s": period,
                  "inferred": True, "lag_s": prog_lag,
                  "evidence": {"r2": round(min(abs(x) for x in rs) ** 2, 4), "slope": L["sign"], "halves": [L["sign"]] * 2,
                               "recheck": chk["how"]},
                  "labelled": {"by": "ai", "agreed": agreed, "recheck": chk["how"], "lag_s": L["lag_s"],
                               **({"setpoint": round(L["setpoint"], 3)} if L["setpoint"] is not None
                                  and _within(m, s, L["setpoint"]) else {})}}
            loops[name] = lp
            have[s] = (name, lp)
            claims[name] = {"decides": dec, "sensor": s, "r2": lp["evidence"]["r2"], "inferred": True, "kept": True,
                            "closure": "labelled by AI, re-checked by a program", "labelled": True}
            accepted.append({"loop": name, "decides": dec, "sensor": s, "sign": L["sign"], "labelled": agreed,
                             "recheck": chk["how"]})
            counts["accepted"] += 1
    said = [{"row": v["row"]["id"], "decides": v["row"].get("decides"), "says": v["row"].get("says"),
             "verdict": v["verdict"], "role": v.get("role") or v.get("roles"),
             "loops": [{k: L.get(k) for k in ("sensor", "sign", "lag_s", "setpoint")} for L in v.get("loops") or []]}
            for v in verdicts]
    lab.update({"accepted": accepted, "asks": asks, "settled": settled, "checks": checks, "counts": counts,
                "verdicts": said})
    return counts


# ---- the step

def signature(rws: list[dict]) -> str:
    """What the candidates are, never how many records each has: labels kept for one are reused while it holds."""
    core = [{k: r.get(k) for k in ("kind", "decides", "valves", "hands_on", "says")} | {
        "sensors": sorted(str(e["sensor"]) for e in r.get("evidence") or [])} for r in rws]
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:16]


def asked_key(rws: list[dict], model: str, n: int) -> str:
    """The key a candidate set's answers are kept under: the labellers' model and number, and the candidates."""
    return f"{model}/{n}/{signature(rws)}"


def ask(m: dict, rws: list[dict], n: int = N, model: str = MODEL, call=None, timeout: float = TIMEOUT) -> tuple[list[dict], dict]:
    """``n`` independent labellers on the candidates (each its own call, its own order): their answers and the
    cost ``{usd, calls, failed, seconds}``."""
    if call is None:
        from .modeller import call as call
    answers, cost = [], {"usd": 0.0, "calls": 0, "failed": 0, "seconds": 0.0, "model": model}
    for k in range(n):
        got = call(prompt(m, rws, seed=k), model, timeout)
        cost["calls"] += 1
        cost["usd"] += float(got.get("usd") or 0.0)
        cost["seconds"] += float(got.get("seconds") or 0.0)
        if got.get("error"):
            cost["failed"] += 1
        answers.append(parse(got.get("result") or ""))
    cost["usd"] = round(cost["usd"], 4)
    cost["seconds"] = round(cost["seconds"], 1)
    return answers, cost


def label(m: dict, drafts: list[dict] | None = None, shapes: dict | None = None, n: int = N, model: str = MODEL,
          call=None, kept: dict | None = None) -> dict:
    """The step (the module's words) on the inference ``m``: the candidates, their labels (asked, or ``kept`` by the
    candidates' signature: ``{signature: answers}``), the verdicts applied to ``m``. ``m["ailabel"]``: what was
    asked, accepted, settled and asked of the owner, and its cost."""
    rws = rows(m, drafts, shapes)
    lab = m.setdefault("ailabel", {})
    lab.update({"rows": rws, "model": model, "n": n})
    if not rws:
        lab["counts"] = {"rows": 0}
        lab["cost"] = {"usd": 0.0, "calls": 0}
        return lab
    sig = asked_key(rws, model, n)
    lab["signature"] = sig
    if kept is not None and sig in kept:
        answers, cost = kept[sig], {"usd": 0.0, "calls": 0, "kept": True, "model": model}
    else:
        answers, cost = ask(m, rws, n, model, call)
        if kept is not None and not cost.get("failed"):
            kept[sig] = answers
    lab["answers"] = answers
    lab["cost"] = cost
    if cost.get("failed"):
        lab["counts"] = {"rows": len(rws), "failed": cost["failed"]}
        return lab                               # (a labeller that said nothing: no agreement, nothing applied)
    apply(m, agree(rws, answers, m), model, n)
    return lab


def promote(shapes: dict, accepted: list[dict]) -> int:
    """The reactions the labellers agreed are controllers (each re-checked on its own null when found) drafted as the
    shapes' strong ones are, marked labelled."""
    k = 0
    rs = (shapes or {}).get("reactions") or []
    for a in accepted:
        i = a.get("reaction")
        if i is None or not 0 <= i < len(rs):
            continue
        rs[i]["strong"] = True
        rs[i]["labelled"] = {"by": "ai", "agreed": a["labelled"], "recheck": a["recheck"]}
        rs[i]["says"] = str(rs[i].get("says") or "") + f" (labelled a controller: {a['labelled']}; {a['recheck']})"
        k += 1
    return k


# ---- the Inbox: what the labellers could not settle, and the owner's answers

def questions(m: dict, nm=None) -> list[dict]:
    """Each kept question (``m["ailabel"]["asks"]``) as an assumption row (``assumptions.drafted``): asked, its
    readings the loops the labellers said (each its sensor and sign) and "not a loop", the lean even (policy leaves
    it to the owner under ``asks: structure``). A reaction's: a controller or not."""
    from . import dyndraft as dd
    nm = nm or (lambda s: str(s).replace(":", "-"))
    out, seen = [], set()
    for a in ((m or {}).get("ailabel") or {}).get("asks") or []:
        dec = a.get("decides")
        opts: list[tuple] = []
        if a.get("sensor"):
            sg = a.get("sign") or next((lp.get("sign") for lp in (m.get("loops") or {}).values()
                                        if lp.get("decides") == dec and lp.get("sensor") == a["sensor"]), None)
            opts.append((a["sensor"], sg))
        for g in a.get("readings") or []:
            for s, x in (g or {}).items():
                if (s, x.get("sign")) not in opts:
                    opts.append((s, x.get("sign")))
        if a.get("kind") == "reaction":
            key = dd.key_of("label", "reaction", str(a.get("says") or "")[:120])
            readings = [{"verb": "approve", "label": "a controller: it acts on what the trigger signals",
                         "reading": "a controller", "answer": {"label": {"reaction": a.get("says"), "controller": True}}},
                        {"verb": "pick-2", "label": "not a controller", "reading": "not a controller",
                         "answer": {"label": {"reaction": a.get("says"), "controller": False}}}]
            title = "Is this reaction a controller?"
            of = "reaction"
        else:
            key = dd.key_of("label", dec, *(s for s, _ in opts[:1]))
            readings = [{"verb": "approve" if i == 0 else f"pick-{i + 1}",
                         "label": f"a loop: it watches {nm(s)}" + (f" (sign {sg:+d})" if sg in (-1, 1) else ""),
                         "reading": nm(s), "answer": {"label": {"decides": dec, "sensor": s, "sign": sg}}}
                        for i, (s, sg) in enumerate(opts[:3])]
            readings.append({"verb": f"pick-{len(readings) + 1}", "label": "not a loop", "reading": "not a loop",
                             "answer": {"label": {"decides": dec, "not": True}}})
            title = f"Is {dec} a controller{', and what does it watch' if len(opts) > 1 else ''}?"
            of = dd.name_of("observed", str(dec).split("/")[-1])
        if key in seen:
            continue
        seen.add(key)
        why = "; ".join(w for w in (a.get("why") or []) if w)[:600]
        out.append({"key": key, "about": "label", "of": of, "part": "block", "decides": dec, "ask": True,
                    "says": f"{a.get('because')}" + (f": {a.get('says')}" if a.get("says") else "")
                            + (f". The labellers: {why}" if why else ""),
                    "title": title, "reading": readings[0]["reading"], "sure": "can't tell", "by": "program",
                    "readings": readings, "lean": 0.5, "value": round(0.5 * 3 / 1.0, 3),
                    "stable": f"{a.get('because')} {[r['reading'] for r in readings]}"})
    return out


def answered(m: dict, labels: dict) -> None:
    """The owner's answers kept on a pass's model (``assumptions.apply``): "not a loop" takes the controller's loops
    out (said, not written); a loop at a sensor is read there as the owner said (its lag the program re-check's best,
    its sign the owner's), marked labelled by the owner."""
    loops = m.setdefault("loops", {})
    claims = m.setdefault("claims", {})
    for dec, lb in (labels or {}).items():
        if not isinstance(lb, dict):
            continue
        if lb.get("not"):
            for ln in [ln for ln, lp in loops.items() if lp.get("decides") == dec]:
                loops.pop(ln)
                claims[ln] = {**(claims.get(ln) or {}), "decides": dec, "kept": False, "closure": "the owner's",
                              "why": "the owner answered: not a loop"}
            continue
        s, sg = lb.get("sensor"), _sign(lb.get("sign"))
        if s not in (m.get("stocks") or {}) or sg is None:
            continue
        if any(lp.get("decides") == dec and lp.get("sensor") == s for lp in loops.values()):
            continue
        ctl = (m.get("controllers") or {}).get(dec) or {}
        if not ctl.get("valves"):
            continue
        chk = recheck(m, dec, s, sg)
        period = float(ctl.get("period") or 0.0)
        name = f"loop:{dec}" if f"loop:{dec}" not in loops else f"loop:{dec}#{s}"
        loops[name] = {"name": name, "decides": dec, "sensor": s, "sensor_lag": float(chk.get("lag") or 0.0),
                       "setpoint": None, "acts_on": [f"flow:{v}" for v in ctl["valves"]], "valves": list(ctl["valves"]),
                       "sign": sg, "period_s": period, "inferred": True,
                       "lag_s": period / 2 + float(chk.get("lag") or 0.0),
                       "evidence": {"r2": None, "recheck": chk.get("how")},
                       "labelled": {"by": "owner", "agreed": "the owner answered", "recheck": chk.get("how")}}
        claims[name] = {"decides": dec, "sensor": s, "inferred": True, "kept": True, "closure": "the owner's answer",
                        "labelled": True}
