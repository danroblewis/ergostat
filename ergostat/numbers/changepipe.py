"""The change pipeline (SPEC §12e3): every change a modelling template makes to the model's structure (a materialization
added, modified, split, merged, re-keyed or deleted; stocks and flows drafted from one) goes, as a feedback loop of its
own, through

    drafted -> tried -> in shadow -> simulated -> dry run -> ready -> written (within the churn budget)
            -> verified | regressed -> reverted

- **tried**: ergostat's judge, as for any change (``judge.py``): a materialization's change judged on the events it takes
  (``unexplained.judged``) or simulated on the record after it was made (``projsim.py``); stocks and flows replayed
  against persistence. A change the judge fails never enters the pipeline.
- **in shadow**: a change that can lose something (it modifies, splits, merges, re-keys or deletes a materialization) folds
  the live events beside the materializations as they are for ``shadow-windows`` windows (each the judge's hold-out), every
  window compared on the same events by the materialization simulation (``projsim.simulate``/``verdict``): one window
  failed fails the change. An additive one (a new materialization taking events no materialization takes, a repair that keeps
  everything the old one read and adds to it) needs ``shadow-additive`` windows (none by default): it was judged on what
  it takes.
- **simulated**, then the **dry run** (``dryrun.run``): the whole model compiled and checked in memory with the change,
  every dependent still resolving. A hard interlock: refused, the change is refused with the reasons and never written.
- **ready**: it waits for the judge (the one valve onto the files) to write it, within the **churn budget**: the
  structural changes written in the last day, each costing by its class (``COSTS``: additive repairs cheap, splits,
  merges and re-keys more, deletes most), held at or under ``churn`` (the goal churn-bounded). Over it, it waits.
- **written**, then, after ``verify-windows`` windows of record, **verified** or **regressed**: the model as it is
  replayed beside the same model with the change undone, on the record since it was written (a materialization's by the
  materialization simulation; stocks and flows by the forecast error, ``verify.check_one``).
- **reverted**: a regressed change is undone at once, by policy, under ``accept: all`` when every materialization it touched
  is one ergostat inferred (stamped ``# inferred:``); the undoing is dry-run too, and recorded as a change of its own.
  A materialization the owner declared is never undone by policy: the undoing waits in the Inbox (``held``).

Each change's way through is an item of ``ergostat.pipeline-change`` (its states the stages); the stocks
changes-in-shadow, changes-ready, changes-written and changes-reverted count them, and the auxiliary churn is the day's
cost. The pipeline applies under a modelling2-family use (``uses.MODELLINGS[1:]``) to the structure changes its blocks
(and ergostat's finders) make; the owner's own changes are the owner's. Never the whole record: each step reads one
change's events, a window's newest events (``projsim.EVENTS`` at most) or the day's written events."""

from __future__ import annotations

import time

PIPE = "ergostat.pipeline-change"
BY = "change-pipeline"
DAY = 86400.0
COSTS = {"additive": 1.0, "modify": 2.0, "split": 3.0, "merge": 3.0, "rekey": 3.0, "delete": 5.0}
DEFAULTS = {"churn": 20.0, "shadow-windows": 3, "shadow-additive": 0, "verify-windows": 3}
OPEN = ("shadow", "simulated", "ready")
RECENT = 500             # the newest steps of the pipeline a pass reads, at most
DROPPED_BY = ("failed", "refused", "superseded", "dismissed", "rejected", "inconclusive", "sent-back")


# ---- what it applies to, and its settings

def settings(spec) -> dict | None:
    """The modelling use's pipeline settings (its ``with:``, defaults filled), or None when the model has no
    modelling2-family use (then nothing here applies)."""
    from ..library.uses import MODELLINGS
    for u in (getattr(spec, "uses", None) or {}).values():
        if isinstance(u, dict) and u.get("template") in MODELLINGS[1:]:
            v = u.get("values") or {}
            out = dict(DEFAULTS)
            for k in DEFAULTS:
                if v.get(k) is not None:
                    try:
                        out[k] = type(DEFAULTS[k])(v[k])
                    except (TypeError, ValueError):
                        pass
            costs = dict(COSTS)
            for k, c in (v.get("churn-costs") or {}).items() if isinstance(v.get("churn-costs"), dict) else ():
                if k in costs:
                    try:
                        costs[k] = float(c)
                    except (TypeError, ValueError):
                        pass
            out["costs"] = costs
            return out
    return None


def applies(spec, x: dict) -> bool:
    """A change the pipeline carries: a structure change not made by the owner, nor an undoing of the pipeline's own
    (an undoing restores what was verified before: it is never held back), under a modelling2-family use."""
    if settings(spec) is None or (x.get("kind") != "structure" and not (x.get("kind") == "control" and x.get("loop"))):
        return False                                 # (an observed loop modelling3 drafted: carried, verified by loopjudge)
    if x.get("made_by") in (None, "owner") or x.get("reverts"):
        return False
    return True


def window(spec) -> float:
    """One window: the judge's hold-out (``improve.hold-out``, ten minutes by default)."""
    return float(getattr(getattr(spec, "improve", None), "hold_out", None) or 600.0)


# ---- the ledger: each change's way through, an item of ergostat.pipeline-change

def item_of(pid: str) -> str:
    return f"{PIPE}/{pid}"


def stage(p, pid: str) -> tuple[str | None, dict]:
    """The change's stage and what its last step said (one query of its own events, the newest)."""
    got = p.events.query(n=1, type=f"{PIPE}.*", item=item_of(pid))
    if not got:
        return None, {}
    return got[-1]["type"].rsplit(".", 1)[-1], dict(got[-1].get("data") or {})


def put(p, pid: str, state: str, data: dict, at: float | None = None) -> None:
    p.events.add(f"{PIPE}.{state}", item=item_of(pid), source="ergostat", data=data, at=at)


def churn(p, now: float | None = None) -> float:
    """The cost of the structural changes written (and undone) in the last day: what the goal churn-bounded holds."""
    now = now or time.time()
    evs = p.events.query(n=None, type=f"{PIPE}.written,{PIPE}.reverted", since=now - DAY, until=now + 1)
    return round(sum(float((e.get("data") or {}).get("cost") or 0.0) for e in evs), 3)


# ---- its class and its cost

def _key(k) -> tuple:
    """Its key, and each kind of event's key: ``(key, {kind: key})``."""
    try:
        d = k.definition()
    except Exception:                                    # noqa: BLE001 - unreadable: nothing to compare
        return ()
    return (str(d.get("key")), {n: str(v.get("key")) for n, v in (d.get("events") or {}).items()})


def _rekeyed(old, new) -> bool:
    """Its key changed, or the key of a kind of event both have (a kind of event added is no re-key: its objects keep
    their ids)."""
    a, b = _key(old), _key(new)
    if not a or not b:
        return a != b
    return a[0] != b[0] or any(b[1][n] != x for n, x in a[1].items() if n in b[1])


def _extends(old, new) -> bool:
    """``new`` reads everything ``old`` did, as ``old`` did (each kind of event and field as written), and more."""
    try:
        a, b = old.definition(), new.definition()
    except Exception:                                    # noqa: BLE001
        return False
    if a.get("key") != b.get("key") or a.get("query") != b.get("query"):
        return False
    ea, eb = a.get("events") or {}, b.get("events") or {}
    return all(n in eb and all(eb[n].get(f) == v for f, v in d.items()) for n, d in ea.items()) and \
        all(f in (b.get("fields") or {}) for f in (a.get("fields") or {}))


def classify(spec, after, x: dict) -> str:
    """additive, modify, split, merge, rekey or delete: what the change does to the model's structure."""
    from . import projsim as ps
    heals = x.get("heals") or {}
    ch = ps.materialization_change(spec, after) if after is not None else None
    if ch is None:                                       # stocks and flows (or nothing the materializations show)
        if x.get("gone_parts"):
            return "delete"
        return "additive" if x.get("new_parts") and not x.get("rewires") else "modify"
    added, changed, removed = ch["added"], ch["changed"], ch["removed"]
    if heals.get("kind") == "breaking":
        return "rekey"
    if removed and not added and not changed:
        return "delete"
    if not changed and not removed:                      # new materializations only
        return "additive"
    rekeyed = any(_rekeyed(spec.items[n], after.items[n]) for n in changed)
    olds, news = len(changed) + len(removed), len(changed) + len(added)
    if removed or added:
        if olds > news:
            return "merge"                               # several materializations' objects into fewer
        if news > olds:
            if not removed and not rekeyed and (heals.get("kind") == "additive" or
                                                all(_extends(spec.items[n], after.items[n]) for n in changed)):
                return "additive"
            return "split"                               # one materialization's objects cut into more
        return "rekey"                                   # as many, under other names or keys
    if rekeyed:
        return "rekey"
    if heals.get("kind") == "additive" or all(_extends(spec.items[n], after.items[n]) for n in changed):
        return "additive"
    return "modify"


def windows_for(cfg: dict, cls: str, ch) -> int:
    if ch is None:                                       # stocks and flows: the judge's replay is their simulation
        return 0
    return int(cfg["shadow-additive"] if cls == "additive" else cfg["shadow-windows"])


# ---- the steps

def _after(p, x: dict):
    from . import trial as tr
    return tr.spec_after(p, tr.edits_of(x))


def enter(p, spec, x: dict, now: float, cfg: dict) -> tuple[str, dict]:
    """A change the judge passed, entering the pipeline: classed, costed, in shadow (or simulated at once, when it
    needs no window)."""
    from . import projsim as ps
    from . import trial as tr
    try:
        after = _after(p, x)
    except tr.TrialError as e:
        put(p, x["id"], "refused", {"why": f"its edit no longer applies ({e})", "change": _mc(x)}, at=now)
        return "refused", {}
    ch = ps.materialization_change(spec, after)
    cls = classify(spec, after, x)
    n = windows_for(cfg, cls, ch)
    base = {"change": _mc(x), "title": x.get("title"), "name": x.get("title"), "class": cls,
            "cost": cfg["costs"].get(cls, 2.0), "windows": n, "window": window(spec), "made_by": x.get("made_by"),
            "materializations": ch}
    if n <= 0:
        data = {**base, "since": now, "done": [], "why": f"{cls}: no window in shadow needed"}
        put(p, x["id"], "simulated", data, at=now)
        return "simulated", data
    data = {**base, "since": now, "done": [],
            "why": f"{cls}: folding live events beside the materializations as they are for {n} windows"}
    put(p, x["id"], "shadow", data, at=now)
    return "shadow", data


def shadow(p, spec, x: dict, led: dict, now: float) -> tuple[str, dict]:
    """Each window of live events completed since the change went into shadow, simulated: the same events through the
    materializations as they are and as it leaves them (``projsim``). One failed fails the change (the judge's verdict
    with it); all passed (or showing no difference), simulated."""
    from . import projsim as ps
    from . import trial as tr
    w, n, since = float(led.get("window") or window(spec)), int(led.get("windows") or 0), float(led.get("since") or now)
    done = list(led.get("done") or [])
    k = min(n, int((now - since) // w)) if w > 0 else n
    if k <= len(done):
        return "shadow", led
    try:
        after = _after(p, x)
    except tr.TrialError as e:
        put(p, x["id"], "refused", {**led, "why": f"its edit no longer applies ({e})"}, at=now)
        return "refused", led
    ch = ps.materialization_change(spec, after) or {"added": [], "changed": [], "removed": []}
    for i in range(len(done), k):
        a, b = since + i * w, since + (i + 1) * w
        ev = ps.simulate(p, spec, after, a, b, ch)
        held = max(ev["before"]["held_read"], ev["after"]["held_read"])
        v, why, _ = ps.verdict(ev, held >= ps.HELD_MOST)
        done.append({"window": i + 1, "since": a, "until": b, "verdict": v, "why": why[:400]})
        if v == "failed":
            data = {**led, "done": done, "why": f"failed in shadow, window {i + 1} of {n}: {why}"[:600]}
            put(p, x["id"], "failed", data, at=now)
            from . import proposals as pr
            pr.event(p, x["id"], "failed", {"verdict": {"verdict": "failed", "why": data["why"], "at": now, "by": BY,
                                                       "on": "shadow", "evidence": {"windows": done}}})
            return "failed", data
    if len(done) >= n:
        passed = sum(1 for d in done if d["verdict"] == "passed")
        data = {**led, "done": done, "why": f"simulated: {n} windows in shadow, {passed} passed, none failed"}
        put(p, x["id"], "simulated", data, at=now)
        return "simulated", data
    data = {**led, "done": done, "why": f"in shadow: {len(done)} of {n} windows, none failed"}
    put(p, x["id"], "shadow", data, at=now)
    return "shadow", data


def dry_run(p, x: dict, led: dict, now: float) -> tuple[str, dict]:
    """The hard interlock: the whole model compiled and checked in memory with the change, every dependent resolving;
    refused, the change is refused (and never written)."""
    from . import dryrun as dr
    from . import proposals as pr
    from . import trial as tr
    from . import yamledit as ye
    try:
        got = dr.run(p, ye.apply_together([ye.placed(e) for e in tr.edits_of(x)]))
    except (ye.EditError, tr.TrialError) as e:
        got = {"ok": False, "reasons": [f"its edit cannot be made: {e}"]}
    if not got["ok"]:
        why = "refused by the dry run: " + "; ".join(got["reasons"][:4])
        data = {**led, "why": why[:600], "reasons": got["reasons"][:10]}
        put(p, x["id"], "refused", data, at=now)
        pr.event(p, x["id"], "refused", {"why": why[:600], "dry_run": got["reasons"][:10]})
        return "refused", data
    data = {**led, "why": "dry run passed: the whole model compiles and checks with it, every dependent resolving",
            "dry_run": now}
    put(p, x["id"], "ready", data, at=now)
    return "ready", data


def gate(p, spec, x: dict, now: float | None = None) -> str | None:
    """The judge asks before writing a passed change: None, write it; else why it waits (in shadow, refused by the
    dry run, over the churn budget). Advances the change as far as it can go now."""
    now = now or time.time()
    if not applies(spec, x):
        return None
    cfg = settings(spec)
    st, led = stage(p, x["id"])
    if st is None:
        st, led = enter(p, spec, x, now, cfg)
    if st == "shadow":
        st, led = shadow(p, spec, x, led, now)
    if st == "simulated":
        st, led = dry_run(p, x, led, now)
    if st != "ready":
        return led.get("why") or st
    used, cost = churn(p, now), float(led.get("cost") or 0.0)
    if used + cost > cfg["churn"] + 1e-9:
        why = (f"ready, waiting for the churn budget: {used:g} of {cfg['churn']:g} spent in the last day, this one "
               f"costs {cost:g} ({led.get('class')})")
        if led.get("why") != why:
            put(p, x["id"], "ready", {**led, "why": why}, at=now)
        return why
    return None


def written(p, x: dict, now: float | None = None) -> None:
    """The judge wrote it: its cost spent, verified later."""
    st, led = stage(p, x["id"])
    if st != "ready":
        return
    put(p, x["id"], "written", {**led, "at": now or time.time(),
                                "why": f"written, {led.get('cost')} of the churn budget ({led.get('class')})"}, at=now)


def _mc(x: dict) -> str:
    from . import proposals as pr
    return pr.item_of(x["id"])


# ---- verified or regressed, and reverted

def _stamped(text: str, name: str, line: int | None) -> bool:
    """Whether the materialization ``name`` in this file's text carries ergostat's ``# inferred:`` stamp."""
    import re
    ls = text.splitlines()
    pat = re.compile(rf"^(\s*){re.escape(name)}:\s*(#.*)?$")
    starts = [i for i, s in enumerate(ls) if pat.match(s)]
    if line:
        starts.sort(key=lambda i: abs(i + 1 - line))
    for i in starts[:1]:
        ind = len(pat.match(ls[i]).group(1))
        for s in ls[i + 1:]:
            if s.strip() and len(s) - len(s.lstrip()) <= ind and not s.lstrip().startswith("#"):
                break
            if s.strip().startswith("# inferred:"):
                return True
    return False


def declared(without, texts: dict[str, str], spec, x: dict) -> list[str]:
    """The parts the undoing would put back that the owner declared (not stamped inferred): a materialization the change
    modified or removed, as it was before it; a stock, flow or auxiliary likewise."""
    from . import projsim as ps
    out = []
    ch = ps.materialization_change(without, spec)
    if ch is not None:
        for n in [*ch["changed"], *ch["removed"]]:      # as before the change: in the model without it
            k = without.items.get(n)
            w = getattr(k, "where", None)
            text = texts.get(str(getattr(w, "file", ""))) if w is not None else None
            if text is None and w is not None:
                try:
                    from pathlib import Path
                    text = Path(w.file).read_text(encoding="utf-8")
                except OSError:
                    text = ""
            if not _stamped(text or "", n, getattr(w, "line", None)):
                out.append(f"materialization {n}")
        return out
    for sec in ("stocks", "flows", "auxiliaries", "goals", "blocks", "agents"):
        b, a = getattr(without, sec, {}) or {}, getattr(spec, sec, {}) or {}
        for n in b:
            if (n not in a or repr(a[n]) != repr(b[n])) and not getattr(b[n], "inferred", None):
                out.append(f"{sec[:-1] if sec != 'auxiliaries' else 'auxiliary'} {n}")
    return out


def verify(p, spec, x: dict, led: dict, now: float, cfg: dict) -> tuple[str, dict]:
    """A written change, once ``verify-windows`` windows of record came after it: the model as it is beside the model
    with it undone, on that record. Regressed, it is reverted (by policy) or its undoing waits for the owner."""
    from . import projsim as ps
    from . import trial as tr
    from . import verify as vf
    from . import yamledit as ye
    from ..bench import adapter as ad
    w = float(led.get("window") or window(spec))
    at = float(led.get("at") or now)
    if now - at < int(cfg["verify-windows"]) * w or led.get("unjudged"):
        return "written", led
    try:
        texts = ye.apply_together(vf.revert(x))
    except ye.EditError as e:
        data = {**led, "unjudged": f"it can no longer be undone ({e}): a later change rewrote its lines"}
        put(p, x["id"], "written", data, at=now)
        return "written", data
    without, errors = tr.compiled(p.model.path, texts)
    if errors:
        data = {**led, "unjudged": "undone, the model would not compile"}
        put(p, x["id"], "written", data, at=now)
        return "written", data
    ch = ps.materialization_change(without, spec)
    if x.get("loop"):                                    # an observed loop: its decisions held out since it was written
        from . import loopjudge as lj
        verdict, why = lj.verify(p, spec, x, at, now)
        if verdict is None:
            data = {**led, "unjudged": why}
            put(p, x["id"], "written", data, at=now)
            return "written", data
        why = ("since it was written, " + why)
    elif ch is not None:
        v, why, ev = ps.judged(p, {}, without, spec, ch, at, now, w, int(cfg["verify-windows"]) * w * 7)
        if v is None:
            return "written", led
        verdict = "regressed" if v == "failed" else "verified"
        why = ("since it was written, the model is worse with it than without: " if verdict == "regressed" else
               "since it was written, no worse with it than without: ") + why
    else:
        thr = getattr(getattr(spec, "improve", None), "threshold", None) or 0.02
        got = vf.check_one(p, {"time": at, "edit": x.get("edit") or {}}, now, thr)
        if got["verdict"] is None:
            data = {**led, "unjudged": got["why"]}
            put(p, x["id"], "written", data, at=now)
            return "written", data
        verdict, why = got["verdict"], got["why"]
    data = {"change": x["id"], "title": x.get("title"), "why": why[:600], "by": BY}
    if verdict == "regressed":
        data["revert"] = {"files": [e.as_dict() for e in vf.revert(x)]}
    ad.event(p, x["id"], verdict, data, source=BY)
    out = {**led, "why": why[:600], "verified_at": now}
    put(p, x["id"], verdict, out, at=now)
    if verdict == "regressed":
        return revert(p, spec, x, out, now, without, texts)
    return verdict, out


def revert(p, spec, x: dict, led: dict, now: float, without, texts: dict[str, str]) -> tuple[str, dict]:
    """The regressed change undone: by policy at once under ``accept: all`` when everything it touched ergostat
    inferred (the undoing dry-run, then written, recorded as a change of its own); else its undoing waits for the
    owner in the Inbox."""
    from . import dryrun as dr
    from . import improve as im
    from . import observe as ob
    from . import proposals as pr
    from . import verify as vf
    owned = declared(without, texts, spec, x)
    auto = bool(getattr(getattr(spec, "improve", None), "everything", False)) and not owned
    raw = {"kind": "structure", "title": f"undo: {x.get('title')}"[:200], "parts": list(x.get("parts") or []),
           "edit": {"files": [e.as_dict() for e in vf.revert(x)]}, "confidence": 0.7,
           "reasons": [{"says": f"it regressed: {led.get('why')}"[:400], "evidence": f"regressed:{x['id']}"}],
           "reverts": {"change": x["id"], "owner": not auto,
                       **({"declared": owned} if owned else {})}}
    got = im.submit(p, BY, raw, at=now)
    if got["status"] != "proposed":
        data = {**led, "why": f"regressed; its undoing could not be proposed: {got['why']}"[:600]}
        put(p, x["id"], "regressed", data, at=now)
        return "regressed", data
    rid = got["id"]
    if not auto:
        why = ("regressed; its undoing waits for you in the Inbox: " +
               (f"it touches what you declared ({', '.join(owned[:3])})" if owned else "accept: is not all"))
        data = {**led, "why": why, "revert": pr.item_of(rid)}
        put(p, x["id"], "held", data, at=now)
        return "held", data
    try:
        dr.require(p, texts, "its undoing")
        pr.event(p, rid, "passed", {"verdict": {"verdict": "passed", "at": now, "by": BY, "on": "verify",
                                                "why": f"the change it undoes regressed: {led.get('why')}"[:600]}})
        g = ob.reference(p, now)
        pr.accept(p, rid, {"at": now, "window": g.until - g.since}, by=BY,
                  why=f"reverted: {x.get('title')} regressed"[:300],
                  policy=f"by policy (accept: all), reverted by {BY}: what it touched was inferred")
    except (dr.Refused, pr.ProposalError) as e:
        data = {**led, "why": f"regressed; its undoing was not written: {e}"[:600], "revert": pr.item_of(rid)}
        put(p, x["id"], "held", data, at=now)
        return "held", data
    data = {**led, "why": f"reverted by policy (accept: all): {led.get('why')}"[:600], "revert": pr.item_of(rid),
            "at": now}
    put(p, x["id"], "reverted", data, at=now)
    return "reverted", data


# ---- one pass of the block

def run(p, at: float | None = None) -> dict:
    """One pass: the changes the judge passed entered and moved through shadow and the dry run; the written ones
    verified once their record is long enough, a regressed one reverted (or held for the owner); one the judge or
    anything else turned away since, dropped. Returns what moved."""
    from . import proposals as pr
    now = at or time.time()
    spec = p.model.spec
    cfg = settings(spec)
    out = {"entered": 0, "shadow": 0, "simulated": 0, "ready": 0, "refused": 0, "failed": 0, "verified": 0,
           "regressed": 0, "reverted": 0, "held": 0, "dropped": 0, "churn": 0.0}
    if cfg is None:
        return out
    from . import version as ver
    v_now = ver.version(spec)
    stored = pr.stored(p)
    ids = {x["id"] for x in stored.values() if x["state"] in ("passed", "reviewing")}
    ids |= {str(e.get("item") or "").rsplit("/", 1)[-1] for e in p.events.query(
        n=RECENT, type=",".join(f"{PIPE}.{s}" for s in (*OPEN, "written")))}   # (never the whole record)
    for x in sorted((stored[i] for i in ids if i in stored), key=lambda y: y.get("created") or 0):
        if not applies(spec, x):
            continue
        st, led = stage(p, x["id"])
        if x["state"] in DROPPED_BY and st in OPEN:
            put(p, x["id"], "failed" if x["state"] in ("failed", "rejected") else "refused",
                {**led, "why": f"its change was {x['state']}: "
                               f"{(x.get('verdict') or {}).get('why') or x.get('why') or ''}"[:600]}, at=now)
            out["dropped"] += 1
            continue
        if x["state"] in ("passed", "reviewing") and x.get("version") == v_now:
            if st is None:
                st, led = enter(p, spec, x, now, cfg)
                out["entered"] += 1
            if st == "shadow":
                st, led = shadow(p, spec, x, led, now)
            if st == "simulated":
                st, led = dry_run(p, x, led, now)
            if st in out:
                out[st] += 1
            continue
        if x["status"] == "accepted" and st == "written":
            st, led = verify(p, spec, x, led, now, cfg)
            if st in out and st != "written":
                out[st] += 1
            if st == "reverted":
                spec = p.model.spec
    out["churn"] = churn(p, now)
    return out


def counts(p) -> dict[str, int]:
    """How many changes are at each stage now (the stocks' readings, for a reader without the item index)."""
    from . import proposals as pr
    out: dict[str, int] = {}
    for pid in pr.stored(p):
        st, _ = stage(p, pid)
        if st:
            out[st] = out.get(st, 0) + 1
    return out
