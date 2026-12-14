"""The modelling3 template's programs (SPEC §12e3a, docs/MODELLING3.md): modelling2's (materializations inferred from the
raw event record by programs, no AI), unchanged and on this template's own state (``<state>/modelling3/infer.db``),
then the dynamics on them: ``numbers/dyninfer`` infers stocks, flows, loops and cascades from the model's materializations
and the record's newest events, and ``numbers/dyndraft`` drafts what the model can express, through the judge.

    modelling3 dynamics-due [--regrow R]
        the sensor of dynamics-due: 1 when the dynamics are to be inferred again: never inferred, the model's
        materializations or structure changed since, or the world's events grew by R since (its newest events counted, by
        their stamps; ergostat's own never, so when a pass runs does not depend on how many blocks ran), or any of the
        world's came and FLOOR_S passed since (a slow world's), else 0
    modelling3 dynamics [--events N] [--regrow R]
        the structure finder: dyninfer over the newest N events and the model's materializations; each draft an object of
        ergostat.structure: found (a change ready), waiting (for the stocks or flows it stands on), or unexpressed
        (why the model cannot say it yet); one already proposed or written is left as it is, one turned down found
        again only once the record grew by R since
    modelling3 propose
        the structure writer: each found draft proposed to the judge (improve.submit)
    modelling3 follow
        the sensor of structures-proposed: each proposed draft followed, written when its change is, turned down when
        the judge, the pipeline or the owner turned it down; prints how many are still proposed
    modelling3 fold | profile | keys-due | keys | candidates | validate | write | drift | health | unexplained |
              coverage | violations | changes | churn
        modelling2's, on this template's state
    modelling3 serve COMMAND [ARGS...]
        a sensor's daemon (SPEC §9.7): each reading asked on standard input answered by COMMAND run in this one
        long-lived process, the project kept loaded while its files are unchanged, instead of a process started a
        reading (a tenth of a second or more of start-up and loading, every ten seconds, for each of its sensors)

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI, but the structure finder's labelling step when the use turns it on
(``ai-label``: ``--ai-label MODEL``, ``numbers/ailabel.py``): the programs' candidates labelled by independent AI
labellers, at most ``--ai-label-daily`` dollars a day, asked again only when the candidates change."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import time

from . import modelling2 as m2
from .common import note, project

DIR = "modelling3"
BY = "modelling3"
STRUCTURE = "ergostat.structure"
META = "structures"            # the store's meta key: each draft's key -> its state, change, raw and evidence
ASSUMED = "assumed"            # ... and what the last pass assumed (numbers/assumptions.py): key -> its state and words
LAST = "dynamics"              # ... and the last inference: its signature, the record's newest seq, events read
ENDED = ("failed", "inconclusive", "rejected", "dismissed", "refused", "regressed", "reverted", "sent-back")          # a change's ends that turn its draft down


def _store():
    from ...numbers.projinfer import store
    return store


@contextlib.contextmanager
def own_state():
    """modelling2's steps on this template's own state file (``<state>/modelling3/infer.db``)."""
    with _store().folder(DIR):
        yield


def put(p, key: str, state: str, data: dict) -> None:
    p.events.add(f"{STRUCTURE}.{state}", item=f"{STRUCTURE}/{key}", source="ergostat", data=data)


def _read(p) -> tuple[dict, dict]:
    st = _store()
    with st.opened(p) as c:
        return st.meta(c, META, {}) or {}, st.meta(c, LAST, {}) or {}


def _keep(p, drafts: dict | None = None, last: dict | None = None) -> None:
    import json
    st = _store()
    with st.opened(p) as c:
        if drafts is not None:
            st.set_meta(c, META, json.loads(json.dumps(drafts, default=str)))
        if last is not None:
            st.set_meta(c, LAST, last)


def due(p, regrow: float) -> int:
    """1 when the dynamics are to be inferred again (see the module's words), else 0."""
    from ...numbers import dyndraft as dd
    spec = p.model.spec
    if not dd.theirs(spec):
        return 0
    _, last = _read(p)
    now = time.time()
    if not last:
        return 1 if dd.world_since(p, -1, 0.0, now) >= 50 else 0
    if last.get("signature") != dd.signature(spec):
        return 1
    # (the world's events alone, never ergostat's own, come since the last pass: the same count however the events of
    # one instant and ergostat's own runs were ordered)
    since = float(last.get("until", last.get("at")) or 0.0)
    grown = dd.world_since(p, int(last.get("seq") or 0), since, now)
    if grown:
        # (a slow world's evidence, read again once it has grown at all and its newest is FLOOR_S on: by the world's
        # own stamps, which a sensor's daemon reads alike whatever clock it runs on)
        w = dd.newest(p, 1)
        if w and float(w[-1].get("time") or 0.0) - since >= FLOOR_S:
            return 1
    return 1 if grown >= (regrow - 1.0) * max(50, int(last.get("read") or 0)) else 0


FLOOR_S = 600.0             # dynamics-due fires once the world has grown and its newest is this long after a pass


SEARCH_WORK = 6_000.0       # the joint structure search's budget a pass, in its units of work (``schedule.Budget``:
                            # a system scored one, a materialization set built 100), never seconds, so
                            # a pass makes the same model whatever the host's load; SEARCH_CAP_S of wall time a ceiling
SEARCH_CAP_S = 600.0


FOLDS = "folds.pickle"      # what each materialization made of each event a pass read (``dyndraft.read_events``), kept


def _folds(p, kept: dict | None = None) -> dict:
    """The structure finder's memory of what each materialization made of each event (``dyndraft.read_events``): read, or
    with ``kept`` written (whole, then moved into place). Anything unreadable is nothing kept."""
    import pickle
    path = _store().path_of(p).with_name(FOLDS)
    if kept is None:
        try:
            with open(path, "rb") as f:
                got = pickle.load(f)
            return got if isinstance(got, dict) and got.get(" version") == 1 else {" version": 1}
        except Exception:                                   # noqa: BLE001  (none yet, or unreadable: asked afresh)
            return {" version": 1}
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f:
            pickle.dump(kept, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
    return kept


def declared(spec) -> list[str]:
    """The model's materializations the owner declared (not stamped ``# inferred:``): the search never changes them, nor
    their stocks and flows."""
    from ...numbers import dyndraft as dd
    inferred = set(m2.inferred_materializations(spec))
    return sorted(n for n in dd.every_materialization(spec) if n not in inferred)


LABELS = "ailabel"          # the store's meta key: the labellers' answers by their candidates' signature, and the spend
LABELS_KEPT = 20           # candidate sets whose answers are kept


def _label(p, m, ai: dict | None, shapes: dict | None = None) -> None:
    """The labelling step on a pass's model (``numbers/ailabel.py``) when the use turns it on: the candidates' answers
    reused while the candidates are the same (no call), else asked of ``ai["n"]`` labellers within the day's dollars
    (``ai["daily"]``) and the project's budget (``modeller.asked``); what it cost and what it did said."""
    if not ai or str(ai.get("model") or "off") == "off":
        return
    import json
    from ...numbers import ailabel as al
    from ...numbers import modeller as md
    from ...numbers.modeller_spend import Capped
    st = _store()
    with st.opened(p) as c:
        kept = st.meta(c, LABELS, {}) or {}
    answers = kept.setdefault("answers", {})
    day = time.strftime("%Y-%m-%d", time.gmtime())
    spent = float((kept.get("spent") or {}).get(day) or 0.0)
    daily = float(ai.get("daily") or 0.0)
    rws = al.rows(m, None, shapes)
    if not rws:
        return                                   # (no candidates: nothing to ask)
    sig = al.asked_key(rws, ai["model"], int(ai["n"]))
    if sig not in answers:
        est = ai["n"] * md.unsaid(al.prompt(m, rws), ai["model"])["usd"] / 4    # (its reserve: four times what it says)
        if daily and spent + est > daily:
            note(f"dynamics: labelling skipped: the day's ${spent:.2f} of ${daily:.2f} is spent (about ${est:.2f} "
                 f"wanted)")
            return

    def call(text, model, timeout):
        return md.asked(p, text, model, timeout)
    try:
        lab = al.label(m, None, shapes, n=int(ai["n"]), model=ai["model"], call=call, kept=answers)
        if shapes is not None:
            al.promote(shapes, lab.get("accepted") or [])    # (reactions agreed and re-checked: drafted as strong)
    except Capped as e:
        note(f"dynamics: labelling stopped: {e}")
        return
    except Exception as e:                              # noqa: BLE001  (said; the pass drafts as the programs found)
        note(f"dynamics: labelling failed ({type(e).__name__}: {e}); drafted as the programs found")
        return
    usd = float((lab.get("cost") or {}).get("usd") or 0.0)
    kept["spent"] = {day: round(spent + usd, 4)}
    for k in list(answers)[:-LABELS_KEPT]:
        answers.pop(k, None)
    with st.opened(p) as c:
        st.set_meta(c, LABELS, json.loads(json.dumps(kept, default=str)))
    cn = lab.get("counts") or {}
    note(f"dynamics: labelled {cn.get('rows', 0)} candidates by {ai['n']} labellers ({ai['model']}, "
         f"${usd:.3f}{', answers kept' if (lab.get('cost') or {}).get('kept') else ''}): "
         + ", ".join(f"{k} {v}" for k, v in cn.items() if k != "rows"))


def infer(p, spec, most: int, budget: float = SEARCH_WORK, evs: list[dict] | None = None,
          before: float | None = None, ai: dict | None = None):
    """The model of the newest ``most`` events over the model's materializations: the joint structure search's
    (``dyninfer.search.improve``, at most ``budget`` units of its work, ``SEARCH_CAP_S`` seconds a ceiling, the owner's
    declared materializations never changed) and its
    proposals (``search.proposals``); with no budget, or when the search fails, stage 1's (``dyninfer.infer``) and no
    proposals. ``(model or None, events, proposals or None)``. ``before``: the newest stamped before it alone (a pass's
    start)."""
    from ...numbers import dyndraft as dd
    from ...numbers import dyninfer
    evs = dd.newest(p, most, before) if evs is None else evs
    if len(evs) < 50:
        return None, evs, None
    kept = _folds(p)
    projs = dd.materializations(spec, evs, every=True, kept=kept)
    _folds(p, kept)
    t0, t1 = float(evs[0]["time"]), float(evs[-1]["time"])
    cut = t0 + (1 - dd.HOLD_OUT) * (t1 - t0)
    shapes = _shapes(evs if len(evs) < most or most >= SHAPES_MOST else dd.newest(p, SHAPES_MOST, before))
    if budget and budget > 0:
        try:
            from ...numbers.dyninfer import search
            try:                                     # (turned away as readings or records: no objects' events)
                apart = {f"{s_}/{t_}" for s_, t_ in verdicts(p)}
            except Exception:                        # noqa: BLE001  (modelling2's state unread: none known)
                apart = set()
            m = search.improve(evs, projs, cut, work=budget, budget_s=SEARCH_CAP_S, declared=declared(spec),
                               sayable=True, apart=apart)
            _answers(p, spec, m)
            _label(p, m, ai, shapes)
            m[SHAPES] = shapes
            return m, evs, search.proposals(m, spec)
        except Exception as e:                              # noqa: BLE001  (said, and stage 1's model drafted)
            note(f"dynamics: the search failed ({type(e).__name__}: {e}); stage 1's inference drafted instead")
    m = dyninfer.infer(evs, projs, cut)
    _answers(p, spec, m)
    _label(p, m, ai, shapes)
    m[SHAPES] = shapes
    return m, evs, None


SHAPES = "_shapes"     # (the pass's model carries the shapes found, index and all, from infer to find; never kept)
SHAPES_MOST = 250_000  # the newest events the shapes read, at most: linear and cheap (13 s for aws-sim's 2 hours,
#                        210k events), and a convergence or a scaler law needs the hours a 50k window does not hold


def _shapes(evs: list[dict]) -> dict | None:
    """The per-object loop shapes over the pass's events (``dyninfer.shapes``: convergence, scaler laws, reactions),
    drafted beside the structure search's (``shapedraft.engine``); None when it fails, said."""
    from ...numbers.dyninfer import shapes as sh
    try:
        return sh.find(evs)
    except Exception as e:                              # noqa: BLE001  (said; the pass drafts the search's alone)
        note(f"dynamics: the shapes finder failed ({type(e).__name__}: {e})")
        return None


def _answers(p, spec, m) -> None:
    """What the owner (or policy) answered of modelling's questions, kept on the pass's model before it is drafted
    (``numbers/assumptions.apply``: story 21)."""
    from ...numbers import assumptions as asm
    try:
        asm.apply(m, asm.declared(p, spec) if p is not None else {})
    except Exception as e:                              # noqa: BLE001  (said; the pass drafts as if none were given)
        note(f"dynamics: the answers given could not be read ({type(e).__name__}: {e})")


def _assumed(p, spec, m, found: list[dict]) -> dict:
    """What this pass assumed, each an object of ``ergostat.assumption`` (story 21): settled, or open as a question in
    the Inbox; answered ones kept."""
    from ...numbers import assumptions as asm
    st = _store()
    with st.opened(p) as c:
        kept = st.meta(c, ASSUMED, {}) or {}
    rows = asm.drafted(m, spec, found, (m or {}).get("declared"))
    kept, n = asm.sync(p, rows, kept, asm.answered_keys(p, spec))
    import json
    with st.opened(p) as c:
        st.set_meta(c, ASSUMED, json.loads(json.dumps(kept, default=str)))
    return n


def materialization_drafts(props: dict, spec) -> list[dict]:
    """The materializations the search added or re-keyed, as drafts of ``ergostat.structure`` (``what: materialization``): each
    proposed through modelling2's path (``modelling2.several``, then ``improve.submit``); a re-key's new version is
    named beside the old (``NAME-v2``), which modelling2's cleanup retires once the new one is verified and nothing
    reads the old."""
    from ...numbers import dyndraft as dd
    out = []
    for x in (props or {}).get("materializations") or []:
        name = x["name"]
        if name in (spec.items or {}):
            name = m2._version(spec, name)
        sup = x.get("supersedes")
        key = dd.key_of("projection", *x.get("families") or [], *x.get("key") or [], x.get("state_field") or "")   # (its id is hashed from the old word: kept, as recorded)
        saved = x.get("saved")
        says = (f"a materialization {name} keyed by {' + '.join(x.get('key') or [])} on {', '.join(x.get('families') or [])}"
                f" ({x.get('move')}): the joint structure search found it saves "
                f"{saved if saved is not None else '?'} bits of the record held out" +
                (f"; it supersedes {sup}, retired once it is verified and nothing reads it" if sup else ""))
        out.append({"key": key, "what": "materialization", "says": says, "materialization": name, "supersedes": sup,
                    "proj": {"name": name, "yaml": x["yaml"], "supersedes": sup, "saved": saved},
                    "raw": {"several": True}, "unexpressed": None})
    return out


def several_raw(p, d: dict, key: str) -> dict:
    """A search's materialization as modelling2's change (``modelling2.several``), citing the structure it was found as."""
    x = d["proj"]
    raw = m2.several(p, [{"name": x["name"], "yaml": x["yaml"]}], [])
    raw["title"] = (f"materialization {x['name']} inferred by the joint structure search" +
                    (f" (a new version of {x['supersedes']})" if x.get("supersedes") else ""))[:200]
    raw["reasons"] = [{"says": d.get("says") or raw["title"], "evidence": f"structure:{STRUCTURE}/{key}"}]
    return raw


def free_series(p) -> dict:
    """``{collector: [metric names]}`` of the metric samples the project's collectors write (free series, SPEC §6,
    *Metric samples*: labelled ``ergostat_sensor``); {} when the metrics store does not answer."""
    import json as _json
    m = p.measurements
    try:
        sel = "{" + f'project="{m.project}",ergostat_sensor!=""' + "}"
        got = _json.loads(m._req("/api/v1/series", {"match[]": sel, "start": str(int(time.time() - 3 * 86400))}))
    except Exception:                                         # noqa: BLE001  (no store, or another kind of store)
        return {}
    out: dict = {}
    for x in got.get("data") or []:
        if x.get("ergostat_sensor") and x.get("__name__"):
            out.setdefault(x["ergostat_sensor"], set()).add(x["__name__"])
    return {k: sorted(v) for k, v in out.items()}


def verdicts(p) -> dict:
    """``{(source, type): "records" | "readings"}``: the families modelling2's candidate finder turned away as one or
    the other (a candidate rejected as readings, a metric series; or as one event each, named nowhere else)."""
    st = _store()
    with st.opened(p) as c:
        cands = st.meta(c, "candidates", {}) or {}
    out: dict = {}
    for x in cands.values():
        why = str(x.get("why") or "")
        kind = "readings" if why.startswith("readings:") else "records" if "records, not objects" in why else None
        if kind is None:
            continue
        for fam in x.get("families") or []:
            if len(fam) == 2:
                out.setdefault((str(fam[0] or ""), str(fam[1] or "")), kind)
    return out


def find(p, most: int, regrow: float, budget: float = SEARCH_WORK, ai: dict | None = None) -> dict:
    """The structure finder (see the module's words): what the joint structure search found, each draft said as an
    object."""
    from ...numbers import dyndraft as dd
    spec = p.model.spec
    t = time.perf_counter()
    seq = p.events.last_seq()
    now = time.time()                    # (the pass reads the world's events stamped before it began)
    m, evs, props = infer(p, spec, most, budget, before=now, ai=ai)
    drafts, was_last = _read(p)
    out = {"found": 0, "waiting": 0, "unexpressed": 0, "kept": 0, "read": len(evs)}
    # (the world's events to now, counted on from the last pass's count: a turned-down draft's evidence grows by them)
    world = (int(was_last["world"]) + dd.world_since(p, int(was_last["seq"]), float(was_last["until"]), now)
             if "world" in (was_last or {}) and "until" in was_last else dd.world_since(p, -1, 0.0, now))
    last = {"signature": dd.signature(spec), "seq": seq, "until": now, "world": world, "read": len(evs),
            "at": time.time()}
    if m is None:
        _keep(p, last=last)
        note(f"dynamics: {len(evs)} events: too few to infer from")
        return out
    shapes = m.pop(SHAPES, None)
    summ = dd.summary(m)
    if props is not None:
        sr = m.get("search") or {}
        summ["search"] = {"saved": sr.get("saved"), "changes": len(props.get("changes") or []),
                          "materializations": len(props.get("materializations") or []), "seconds": sr.get("seconds"),
                          "work": sr.get("work"), "stopped": sr.get("stopped")}
    last["summary"] = summ
    if props is None:
        found = dd.drafts(m, spec)
    else:
        later = [{**d, "raw": None, "waits": [f"materialization {d['materialization']}"]} for d in props.get("waiting") or []]
        found = materialization_drafts(props, spec) + list(props.get("dynamics") or []) + later
    held = {d.get("materialization") for d in drafts.values() if d.get("state") == "proposed" and d.get("what") == "stocks"}
    busy = {tuple(f) for d in drafts.values() if d.get("state") == "proposed" for f in d.get("families") or ()}
    found += dd.record_drafts(spec, evs, verdicts(p), free_series(p), busy)
    if shapes is not None:
        from ...numbers import shapedraft as sd
        try:
            have = {d["key"] for d in found}
            found += [d for d in sd.engine(shapes, spec, float(evs[-1]["time"]) - float(evs[0]["time"]))
                      if d["key"] not in have]
        except Exception as e:                          # noqa: BLE001  (said; the search's drafts stand)
            note(f"dynamics: the shapes could not be drafted ({type(e).__name__}: {e})")
    for d in found:
        k = d["key"]
        was = drafts.get(k) or {}
        fitted = bool(d.get("fitted") or was.get("fitted"))
        if was.get("state") == "proposed" and d["what"] == "stocks" and d.get("raw") and _widened_under(p, was) \
                and (_shape(d.get("raw")) != _shape(was.get("raw")) if fitted else _said(d.get("raw")) != _said(was.get("raw"))):
            # (one with a fitted law was fitted on record the change it replaces is held out on: it starts afresh, its
            # own record held out from now; one that fits nothing is held out since the change it replaces was made)
            put(p, k, "found", {"what": d["what"], "says": d["says"], "materialization": d.get("materialization"),
                                "why": "found again on its materialization as another change widened it: redrafted, "
                                       + ("held out from now (its law fitted on the record)" if fitted else
                                          "held out since the change it replaces was made")})
            drafts[k] = {**was, "state": "found", "says": d["says"], "raw": d["raw"], "seq": seq, "world": world,
                         "read": len(evs), "replaces": was.get("change"), "afresh": fitted, "fitted": d.get("fitted")}
            out["found"] += 1
            continue
        refit = None
        if was.get("state") == "written" and d["what"] == "loop" and d.get("lag_seen"):
            # (a loop written, its lag refitted on its sensor lag as the record grew: each pass's fit kept, pooled)
            seen = d["lag_seen"]
            said = was.get("said_lag", ((was.get("raw") or {}).get("loop") or {}).get("lag_s"))
            if "said_lag" not in was and said is not None:
                was["said_lag"] = said                    # (the sensor lag it was written with: its first fit)
            if "lags_seen" not in was:
                was["lags_seen"] = [float(said)] if said is not None else []
            was["lags_seen"].append(float(seen.get("lag") or 0.0))
            refit = dd.refit_lag(spec, d, was["lags_seen"], said, k, seen)
        if refit:
            # (its words said again, a change of words)
            raw = dict(refit)
            lag = raw.pop("lag_s")
            was["refit_said"] = raw.pop("sensor_lag")
            said = re.sub(r"lag \d+(?:\.\d+)?s", f"lag {lag}s", str(was.get("says") or d["says"]), count=1)
            put(p, k, "found", {"what": "loop", "says": said, "why": raw["reasons"][0]["says"]})
            drafts[k] = {**was, "state": "found", "says": said, "raw": raw, "seq": seq, "world": world, "read": len(evs),
                         "refit": True}
            out["found"] += 1
            continue
        if was.get("state") in ("proposed", "written"):
            out["kept"] += 1
            continue
        if d["what"] == "stocks" and d.get("raw") and d.get("materialization") in held:
            out["kept"] += 1                              # a materialization's stocks under test: another set found for it
            continue                                      # waits for its verdict (stable drafts, one hold-out at a time)
        if was.get("state") == "turned-down" and len(evs) + (world - int(was["world"]) if "world" in was else
                                                              seq - int(was.get("seq") or 0)) < regrow * max(1, int(
                was.get("read") or 0)):
            out["kept"] += 1                              # turned down: found again only once the record grew
            continue
        state = "found" if d.get("raw") else "waiting" if d.get("waits") else "unexpressed"
        why = d.get("unexpressed") or (f"it waits for {', '.join(d['waits'])} in the model" if d.get("waits") else None)
        said = {"what": d["what"], "says": d["says"], **({"why": why} if why else {}),
                **{k_: d[k_] for k_ in ("materialization", "decides", "rung", "sensor", "valves", "setpoint", "skill", "block",
                                        "goal", "agent", "stocks", "flows", "outer", "inner", "supersedes",
                                        "families")
                   if d.get(k_) is not None}}
        if was.get("state") == state and was.get("says") == d["says"] and state != "found":
            out["kept"] += 1
            continue
        put(p, k, state, said)
        drafts[k] = {"state": state, "says": d["says"], "raw": d.get("raw"), "seq": seq, "world": world, "read": len(evs),
                     "what": d["what"], **({"proj": d["proj"]} if d.get("proj") else {}),
                     **{k_: d[k_] for k_ in ("materialization", "families", "fitted") if d.get(k_)}}
        out[state] += 1
    _keep(p, drafts, last)
    try:
        if asm_on(spec):
            a = _assumed(p, spec, m, found)
            out["asked"] = a.get("asked", 0)
    except Exception as e:                              # noqa: BLE001  (said; what was drafted stands)
        note(f"dynamics: what it assumed could not be said ({type(e).__name__}: {e})")
    sr = summ.get("search")
    note(f"dynamics: {'the search' if sr else 'dyninfer'} over {len(evs)} events: {summ['stocks']} stocks, "
         f"{summ['flows']} flows, {summ['loops']} loops ({summ['cascades']} in cascades), {summ['dormant']} dormant; "
         f"{summ['bits']} bits" + (f"; the search took {sr['changes']} changes ({sr['materializations']} materializations), "
                                    f"{sr['saved']} bits saved, in {sr['seconds']}s, {sr.get('work')} of its work"
                                    + (f" (stopped at its {sr['stopped']} budget)" if sr.get("stopped") else
                                       " (converged)") if sr else ""))
    out["seconds"] = round(time.perf_counter() - t, 2)
    return out


def asm_on(spec) -> bool:
    from ...numbers.assumptions import KIND
    return KIND in (getattr(spec, "items", None) or {})


def _said(raw) -> str:
    import json
    return json.dumps((raw or {}).get("edit"), sort_keys=True, default=str)


def _shape(raw) -> str:
    """What a stocks draft's edit adds, without its words or its laws' numbers: each part's section, name, ends and
    sensor (a law refitted on more record is the same structure; a flow added or gone is another)."""
    import json
    out = []
    for e in (raw or {}).get("edit") or []:
        if not isinstance(e, dict):
            continue
        for x in [e, *(e.get("more") or [])]:
            st = x.get("set") or {}
            out.append((e.get("add"), x.get("name"), st.get("from"), st.get("to"),
                        json.dumps(st.get("sensor"), sort_keys=True, default=str)))
    return json.dumps(sorted(out, key=str), default=str)


def _widened_under(p, draft: dict) -> bool:
    """A proposed draft's change, still under the judge, carried over another change that widened the materialization it
    counts (``proposals.widened``): its flows were found on the materialization as it was, and may no longer conserve."""
    from ...numbers import proposals as pr
    y = pr.stored(p).get(str(draft.get("change") or "").removeprefix(f"{pr.MODEL_CHANGE}/")) or {}
    return bool(y.get("widened")) and y.get("status") == "pending" and y.get("state") not in pr.JUDGED


def follow(p) -> int:
    """The sensor of structures-proposed: each proposed draft followed to written or turned down as its change is (the
    judge's verdict, read: never a decision); prints how many are still proposed."""
    propose(p, submit=False)
    drafts, _ = _read(p)
    return sum(1 for d in drafts.values() if d.get("state") == "proposed")


def propose(p, submit: bool = True) -> dict:
    """The structure writer: each found draft proposed (with ``submit``); each proposed followed to written or turned
    down."""
    from ...numbers import improve as im
    from ...numbers import proposals as pr
    drafts, _ = _read(p)
    out = {"proposed": 0, "written": 0, "turned-down": 0, "not": 0}
    stored = pr.stored(p)
    for k, d in sorted(list(drafts.items())):
        if d.get("state") == "proposed":
            y = stored.get(str(d.get("change") or "").removeprefix(f"{pr.MODEL_CHANGE}/")) or {}
            st = y.get("state")
            if st in pr.WRITTEN and st != "regressed":
                put(p, k, "written", {"change": pr.item_of(y["id"]), "why": f"its change was written ({st})"})
                d["state"] = "written"
                if d.pop("refit", None) and d.get("refit_said") is not None:
                    d["said_lag"] = d.pop("refit_said")       # (the sensor lag its words now say)
                out["written"] += 1
                sup = (d.get("proj") or {}).get("supersedes")
                if sup and sup in m2.inferred_materializations(p.model.spec):   # (the owner's is never retired by policy)
                    m2.superseded(p, None, sup, d["proj"]["name"], y["id"])
            elif d.get("refit") and (st == "superseded" or st in ENDED):   # (a written loop's words not said again:
                put(p, k, "written", {"change": pr.item_of(y["id"]),           # still written, as it was)
                                      "why": f"its lag's refit was not written ({st})"})
                d["state"] = "written"
                d.pop("refit", None)
                d.pop("refit_said", None)
            elif st == "superseded":                    # the model changed under it (another draft written first):
                put(p, k, "waiting", {"change": pr.item_of(y["id"]), "why": "its change was superseded by another "
                                      "written first: drafted again on the model as it is now"})
                drafts.pop(k, None)                         # (the finder drafts it afresh at its next inference)
                out["superseded"] = out.get("superseded", 0) + 1
            elif st in ENDED:
                why = (y.get("verdict") or {}).get("why") or y.get("why") or st
                put(p, k, "turned-down", {"change": pr.item_of(y["id"]), "why": f"its change was {st}: {why}"[:600]})
                d["state"] = "turned-down"
                out["turned-down"] += 1
            continue
        if not submit or d.get("state") != "found" or not d.get("raw"):
            continue
        old = stored.get(str(d.get("replaces") or "").removeprefix(f"{pr.MODEL_CHANGE}/")) or {} \
            if d.get("replaces") else {}
        live = old.get("status") == "pending" and old.get("state") not in pr.JUDGED
        since = old.get("made") if live and not d.get("afresh") else None
        try:
            raw = several_raw(p, d, k) if d.get("proj") else d["raw"]
            got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "structure-writer", raw,
                            run=os.environ.get("ERGOSTAT_RUN") or None, held_since=since)
        except Exception as e:                           # noqa: BLE001 - one that cannot be made is said, the rest go on
            got = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}"}
        if got.get("status") == "proposed" and live:     # the redraft (held out since the one it replaces was made,
            pr.event(p, old["id"], "superseded", {"why": f"redrafted on its materialization as it is now: "   # or afresh)
                                                         f"{pr.item_of(got['id'])}, held out "
                                                         + ("from now (its law refitted)" if not since else
                                                            "since this was made"),
                                                  "replaced_by": got["id"]})
        d.pop("replaces", None)
        d.pop("afresh", None)
        if got.get("status") == "proposed":
            put(p, k, "proposed", {"change": pr.item_of(got["id"]), "why": f"proposed to the judge: {got.get('title')}"})
            d.update(state="proposed", change=got["id"])
            out["proposed"] += 1
        elif d.pop("refit", None):                   # (a written loop's words not said again: still written)
            put(p, k, "written", {"why": f"its lag's refit was not proposed: {got.get('why')}"[:600]})
            d["state"] = "written"
        else:
            put(p, k, "turned-down", {"why": f"not proposed: {got.get('why')}"[:600]})
            d["state"] = "turned-down"
            out["not"] += 1
    _keep(p, drafts)
    if out.get("superseded"):                       # drafted again at once: the inference is due (dynamics-due)
        _, last = _read(p)
        _keep(p, last={**last, "signature": None})
    return out


def _files_key(p) -> tuple:
    """The model's files as they are (each one's path, size and time written): the kept project is loaded again when
    any of them changes."""
    from pathlib import Path
    files = {str(Path(p.model.path).resolve())} | {str(Path(f).resolve()) for f in getattr(p.model.spec, "files", None)
                                                   or ()}
    out = []
    for f in sorted(files):
        try:
            st = os.stat(f)
            out.append((f, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((f, None, None))
    return tuple(out)


def serve(argv: list[str]) -> int:
    """``modelling3 serve COMMAND ...`` (the module's words): JSON lines in (``{"op": "read", "sensor", "request"}``,
    ``{"op": "stop"}``), each reading answered as ``{"reading": V, "request": ID}`` (or ``{"error": WHY, ...}``) and
    what COMMAND observed besides it tagged with the sensor (SPEC §9.7, *The protocol*)."""
    import io
    import json
    import sys
    from . import common
    from ...spec.engine import number_in, observations
    kept: dict = {}
    load = common.project

    def loaded():
        p = kept.get("p")
        if p is None or _files_key(p) != kept.get("key"):
            p = kept["p"] = load()
            kept["key"] = _files_key(p)
        return p
    out = sys.stdout
    say = lambda obj: (out.write(json.dumps(obj, default=str) + "\n"), out.flush())   # noqa: E731
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or msg.get("op") == "stop":
            if isinstance(msg, dict):
                break
            continue
        if msg.get("op") != "read":
            continue
        req, sensor = msg.get("request"), msg.get("sensor")
        buf = io.StringIO()
        try:
            for mod in (common, m2, sys.modules[__name__]):
                mod.project = loaded
            with contextlib.redirect_stdout(buf):
                main(list(argv))
        except SystemExit:
            pass
        except Exception as e:                       # noqa: BLE001 - one reading's fault answered, the daemon goes on
            say({"error": f"{type(e).__name__}: {e}"[:300], "request": req})
            kept.clear()
            continue
        finally:
            for mod in (common, m2, sys.modules[__name__]):
                mod.project = load
        text = buf.getvalue()
        seen, _refused = observations(text)
        for o in seen:
            say({**o, "sensor": sensor})
        v, why = number_in(text, None)
        say({"reading": v, "request": req} if v is not None else {"error": why or "no number", "request": req})
    return 0


def main(argv: list[str]) -> int:
    if argv and argv[0] == "serve":
        return serve(argv[1:])
    mine = ("dynamics-due", "dynamics", "propose", "follow")
    if argv and argv[0] in mine:
        ap = argparse.ArgumentParser(prog="modelling3")
        ap.add_argument("command", choices=mine)
        ap.add_argument("--events", type=int, default=50_000)
        ap.add_argument("--regrow", type=float, default=1.25)
        ap.add_argument("--asks", default="structure", choices=("structure", "owner", "all"),
                        help="who answers modelling's questions under accept: all (read by the Inbox, story 21)")
        ap.add_argument("--ai-label", default="off",
                        help="the labellers' model (off: none; numbers/ailabel.py): the programs' candidates "
                             "labelled by AI, accepted on unanimity and a program re-check")
        ap.add_argument("--ai-label-n", type=int, default=3)
        ap.add_argument("--ai-label-daily", type=float, default=2.0,
                        help="the most the labelling step spends in a day, in dollars")
        ap.add_argument("--search", type=float, default=SEARCH_WORK,
                        help="the joint structure search's budget a pass, in its units of work (0: stage 1's "
                             "inference alone)")
        a = ap.parse_args(argv)
        with own_state():
            p = project()
            if a.command == "dynamics-due":
                print(due(p, a.regrow))
            elif a.command == "follow":
                print(follow(p))
            elif a.command == "dynamics":
                ai = {"model": a.ai_label, "n": max(2, min(a.ai_label_n, 7)), "daily": max(0.0, a.ai_label_daily)}
                got = find(p, max(1000, min(a.events, 500_000)), a.regrow, max(0.0, min(a.search, 1_000_000.0)),
                           ai=ai)
                note("dynamics: " + ", ".join(f"{k} {v}" for k, v in got.items()))
            else:
                got = propose(p)
                note("propose: " + ", ".join(f"{k} {v}" for k, v in got.items()))
        return 0
    with own_state():
        return m2.main(argv)
