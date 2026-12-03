"""The modelling_halving template's programs: modelling2's (projections inferred from the raw event record by programs,
no AI, in small frequent steps), with the inference's choices searched by successive halving
(``numbers/projhalving.py``, docs/MODELLING_HALVING.md). Its state is its own (``<state>/modelling_halving/infer.db``).

    modelling_halving keys|rungs [--fitness F] [--eta 3] [--trials 27] [--slice 250] [--seed 1] [--margin 0.02]
                                 [--budget 60]
        the key finder (keys, while families are due) and the rung runner (rungs, while a bracket is open): the open
        bracket run rung by rung (one is opened when none is: the bracket's size the stock challengers), each rung's
        settings scored on the same slice of the sample, 1/eta promoted; until it is crowned or the budget's seconds
        pass. Crowned: the inference run on the whole sample with the winning setting (the incumbent unless a challenger
        beat it on the last rung's slice by margin bits an event), each class's key written, drafts made candidates,
        validated, proposed and judged at once (modelling2's onward pass); a written projection a new draft of the same
        kind beats on the same events challenged through the judge
    modelling_halving validate [--fitness F] [--eta 3] [--slice 250]
        the validator: modelling2's, each candidate's variants halved on its newest events first
    modelling_halving drift [--fitness F] [--trials 27]
        modelling2's drift checker; a projection drifting restores the bracket's size
    modelling_halving challengers | trials-open | lead
        the sensors of the stock challengers (the next bracket's size), the stock trials-open (the open bracket's
        trials not yet stopped or crowned) and the auxiliary incumbent-lead (bits an event the last crown's winner
        saved over the runner-up, on the same slice)
    modelling_halving fold | profile | keys-due | candidates | write | unexplained | coverage | violations
        modelling2's, on this template's state

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time

from . import modelling2 as m2
from .common import note, project

DIR = "modelling_halving"
STATE = "halving"


def _store():
    from ...numbers.projinfer import store
    return store


def _ph():
    from ...numbers import projhalving
    return projhalving


def _args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="modelling_halving")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--eta", type=int, default=3)
    ap.add_argument("--trials", type=int, default=27)
    ap.add_argument("--slice", type=int, default=250)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--margin", type=float, default=0.02)
    ap.add_argument("--budget", type=float, default=60.0)
    a = ap.parse_args(argv)
    a.eta, a.trials, a.slice = max(2, a.eta), max(0, min(243, a.trials)), max(50, a.slice)
    return a


@contextlib.contextmanager
def locked(p, path=None):
    """One bracket at a time (the key finder and the rung runner are two blocks on one bracket): True when held."""
    st = _store()
    f = (path.parent if path is not None else st.path_of(p).parent) / "bracket.lock"
    try:
        import fcntl
    except ImportError:                                  # (no flock: the blocks' own spacing keeps them apart)
        yield True
        return
    with open(f, "a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


@contextlib.contextmanager
def halved_validation(p, eta: int, first: int):
    """modelling2's validator with each candidate's variants halved first (projhalving.variants): the survivors are
    the alternatives it decides among."""
    from ...numbers.projinfer import draft as dr
    from ...spec import trying
    ph = _ph()
    orig = m2._validate_one

    def one(p_, x, evs, fitness):
        def compiled(t):
            after, _, errors = trying.compiled(p_, x["name"], t)
            return None if errors or after is None else after.items.get(x["name"])

        def val(kind, part, sp):
            ids = {e["id"] for e in part}
            return dr.validate(kind, part, set(x["target"]) & ids, sp, held=True)
        try:
            keep = ph.variants(x, evs, fitness, compiled, val, eta, first)
        except Exception as e:                           # noqa: BLE001 - halving is a saving: on a fault, all of them
            note(f"validate: variants of {x.get('name')} not halved: {type(e).__name__}: {e}")
            keep = x.get("variants") or {}
        return orig(p_, {**x, "variants": keep or x.get("variants") or {}}, evs, fitness)
    m2._validate_one = one
    try:
        yield
    finally:
        m2._validate_one = orig


def bracket(p, a, path=None, deadline: float | None = None, curve=None, log=note, hard: bool = False) -> dict | None:
    """The open bracket run (one opened, of the stock challengers' size, when none is), until it is crowned or the
    deadline passes. Crowned: the incumbent updated and the inference run on the whole sample with it (modelling2's
    search: keys written, drafts kept). Returns the crown and the search's result, or None while the bracket is open."""
    st, ph = _store(), _ph()
    with st.opened(p, path) as c:
        state = st.meta(c, STATE, {}) or {}
        due = st.families_due(c)
        fresh = [r[0] for r in c.execute("select fam from fam where searched = 0 and n >= ?", (st.FAMILY_MIN,))]
        cands = st.meta(c, "candidates", {})
        rows = c.execute("select ev, h, r from sample order by seq").fetchall()
        vc = st.value_index(c)
        profs = st.profiles(c)
        window = st.span(c)
        msgs = st.miner(c).messages()
    state.setdefault("challengers", a.trials)
    if fresh and state.get("brackets"):
        ph.wake(state, a.trials, f"new kinds of event ({len(fresh)})")
    if any(x.get("state") == "drifting" for x in cands.values()):
        ph.wake(state, a.trials, "a projection drifting")
    br = state.get("open")
    if br is None:
        if not due and state.get("brackets"):
            return None
        n = min(int(state["challengers"]), a.trials)
        br = ph.open_bracket(state, n, a.seed, int(state.get("brackets") or 0) + 1)
        log(f"bracket {br['number']}: {n} challengers to the incumbent")
    evs = [json.loads(ev) for ev, _, _ in rows]
    ordered = ph.order([(e, h, r) for e, (_, h, r) in zip(evs, rows, strict=True)
                        if not str(e.get("type") or "").startswith("ergostat.")], a.seed)
    crowned = ph.run(br, state, ordered, (vc, profs, window, msgs), a.eta, a.slice, a.margin, deadline, curve,
                     hard=hard)
    if crowned is None:
        state["open"] = br
        with st.opened(p, path) as c:
            st.set_meta(c, STATE, {**(st.meta(c, STATE, {}) or {}), **state})
        log(f"bracket {br['number']}: rung {br['rung']} next, {len(br['alive'])} trials alive "
            f"({br['evaluations']} evaluated)")
        return None
    state["open"] = None
    ph.after(state, crowned, a.trials, a.eta)
    with st.opened(p, path) as c:
        st.set_meta(c, STATE, {**(st.meta(c, STATE, {}) or {}), **state})
    log(f"bracket {crowned['number']}: crowned {'a challenger' if crowned['challenger'] else 'the incumbent'} "
        f"(lead {crowned['lead']:+.3f} bits an event on {crowned['slice']} events; {crowned['evaluations']} trials); "
        f"next bracket {state['challengers']} challengers; setting {ph.diff(state.get('incumbent') or {}) or 'modelling2s'}")
    with ph.applied(state.get("incumbent")):
        got = m2.search(p, path)
    return {"crowned": crowned, "search": got}


def keys(argv: list[str]) -> int:
    a = _args(argv)
    m2.drain()
    p = project()
    with locked(p) as ok:
        if not ok:
            note("keys: a bracket is running already")
            return 0
        got = bracket(p, a, deadline=time.perf_counter() + a.budget)
        if got is None:
            return 0
        s = got["search"]
        note(f"keys: {s['classes']} classes, {s['keys']} keys written, {s['drafts']} drafts in {s['seconds']:.1f}s")
        onward(p, a)
    return 0


def onward(p, a, path=None) -> dict:
    """modelling2's onward pass (candidates drafted, validated, proposed and judged at once), its validator halving
    the variants; then the written projections challenged by the new drafts of their own kind."""
    with halved_validation(p, a.eta, a.slice):
        said = m2.onward(p, a.fitness, path)
    try:
        said["challenged"] = challenge_all(p if path is not None else project(), a, path)
    except Exception as e:                               # noqa: BLE001 - a challenge that cannot be made waits
        note(f"challenge: {type(e).__name__}: {e}")
    return said


def challenge_all(p, a, path=None) -> dict:
    """Each written projection against the newest draft of its own kind (the same family and key: the same objects)
    when the draft says it otherwise (its states, kinds of event, fields): both held against the same events of the
    sample (draft.validate, scored on held-out time); the challenger, passing fitness with no violation and no broken
    constraint, replaces the incumbent in place, through the judge, only when it saves ``margin`` bits an event or more.
    Tried again only when the draft's evidence grew by a quarter."""
    from ...numbers import improve as im
    from ...numbers.projinfer import draft as dr
    from ...spec import trying
    st = _store()
    spec = p.model.spec
    out = {"challenged": 0, "proposed": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        drafts = st.meta(c, "drafts", {})
        evs = st.sample_events(c)
    before = m2.snapshot(cands)
    accept_all = m2._accept_all(spec)
    for ident, d in drafts.items():
        inc = cands.get(ident)
        if d.get("why") or not inc or inc.get("state") != "written" or inc.get("healing") or \
                inc["name"] not in (spec.items or {}) or not inc.get("yaml"):
            continue
        texts = {v: t for v, t in (d.get("variants") or {}).items() if t and t != inc["yaml"]}
        if not texts or d.get("events", 0) < m2.GROW * max(1, int(inc.get("challenged_at") or 0)):
            continue
        inc["challenged_at"] = d.get("events", 0)
        fams = [list(f) for f in {tuple(f) for f in (inc.get("families") or []) + (d.get("families") or [])}]
        mine = [e for e in evs if [e.get("source"), e.get("type")] in fams]
        target = set(d.get("target") or []) | set(inc.get("target") or [])
        held = dr.validate(spec.items[inc["name"]], mine, target, inc.get("state_path"), held=True)
        hs = held.get("score") or {}
        if not hs.get("events"):
            continue
        out["challenged"] += 1
        best = None
        for v, t in texts.items():
            after, _, errors = trying.compiled(p, inc["name"], t)
            if errors or after is None or inc["name"] not in after.items:
                continue
            g = dr.validate(after.items[inc["name"]], mine, target, d.get("state_path") if v == "full" else None,
                            held=True)
            s = g.get("score") or {}
            if g.get("violations") != 0 or (g.get("fitness") or 0) < a.fitness or m2.broken(s) or \
                    s.get("events") != hs.get("events"):
                continue
            total = s["prior"] + s["bits"]
            if best is None or total < best[0]:
                best = (total, v, t, s)
        if best is None:
            continue
        lead = (hs["prior"] + hs["bits"] - best[0]) / max(1, hs["events"])
        if lead <= a.margin:
            continue
        r = {"kind": "additive", "text": best[2], "what": f"a challenger ({best[1]}) beat it on the same events",
             "why": f"the newest draft of its kind saves {lead:.3f} bits an event on the same {hs['events']} held-out "
                    f"events of the sample ({hs.get('per_event')} -> {best[3].get('per_event')})",
             "before": hs.get("per_event"), "after": best[3].get("per_event")}
        try:
            raw = m2._heal_change(p, spec, inc, r, accept_all)
            got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "key-finder", raw,
                            run=os.environ.get("ERGOSTAT_RUN") or None)
        except Exception as e:                           # noqa: BLE001 - one that cannot be made is said
            got = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}"}
        if got["status"] == "not-proposed":
            note(f"challenge: {inc['name']}: not proposed: {got['why']}")
            continue
        inc["healing"] = {"change": got["id"], "what": r["what"], "kind": "additive", "why": r["why"][:400],
                          "text": r["text"], "before": r["before"], "after": r["after"]}
        m2.put(p, m2.CANDIDATE, inc["item"], "written", {"why": f"challenged: {r['why']}"[:500],
                                                          "challenger": best[1]})
        out["proposed"] += 1
    m2.saved(p, path, cands, before)
    return out


def validate(argv: list[str]) -> int:
    a = _args(argv)
    m2.drain()
    p = project()
    with halved_validation(p, a.eta, a.slice):
        got = m2.validate_all(p, a.fitness, 6)
    note(f"validate: {got['validated']} validated, {got['rejected']} rejected")
    return 0


def drift(argv: list[str]) -> int:
    a = _args(argv)
    m2.drain()
    p = project()
    got = m2.drift_all(p, a.fitness)
    note(f"drift: {got['checked']} checked, {got['drifting']} drifting, {got['violations']} violations")
    if got.get("drifting"):
        st, ph = _store(), _ph()
        with st.opened(p) as c:
            state = st.meta(c, STATE, {}) or {}
            ph.wake(state, a.trials, "a projection drifting")
            st.set_meta(c, STATE, state)
    return 0


def _state(p) -> dict:
    st = _store()
    with st.opened(p) as c:
        return st.meta(c, STATE, {}) or {}


def challengers(argv: list[str]) -> int:
    s = _state(project())
    br = s.get("open")
    print(len(br.get("configs") or []) if br else int(s.get("challengers") or 0))
    return 0


def trials_open(argv: list[str]) -> int:
    s = _state(project())
    print(len((s.get("open") or {}).get("alive") or []))
    return 0


def lead(argv: list[str]) -> int:
    s = _state(project())
    print(round(float(s.get("lead") or 0.0), 4))
    return 0


def main(argv: list[str]) -> int:
    own = {"keys": keys, "rungs": keys, "validate": validate, "drift": drift, "challengers": challengers,
           "trials-open": trials_open, "lead": lead}
    theirs = {"fold": m2.fold, "profile": m2.profile, "keys-due": m2.keys_due, "candidates": m2.candidates,
              "write": m2.write, "unexplained": m2.unexplained, "coverage": m2.coverage, "violations": m2.violations}
    if not argv or argv[0] not in {**own, **theirs}:
        print(f"usage: modelling_halving {{{','.join([*own, *theirs])}}} ...", file=sys.stderr)
        return 2
    st = _store()
    was = st.DIR
    st.DIR = DIR                                       # (this template's own state, beside modelling2's)
    try:
        return {**own, **theirs}[argv[0]](argv[1:])
    finally:
        st.DIR = was
