"""The modelling3 template's programs (SPEC §12e3a, docs/MODELLING3.md): modelling2's (projections inferred from the
raw event record by programs, no AI), unchanged and on this template's own state (``<state>/modelling3/infer.db``),
then the dynamics on them: ``numbers/dyninfer`` infers stocks, flows, loops and cascades from the model's projections
and the record's newest events, and ``numbers/dyndraft`` drafts what the model can express, through the judge.

    modelling3 dynamics-due [--regrow R]
        the sensor of dynamics-due: 1 when the dynamics are to be inferred again: never inferred, the model's
        projections or structure changed since, or the record grew by R since (its newest events counted), else 0
    modelling3 dynamics [--events N] [--regrow R]
        the structure finder: dyninfer over the newest N events and the model's projections; each draft an object of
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

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import contextlib
import os
import time

from . import modelling2 as m2
from .common import note, project

DIR = "modelling3"
BY = "modelling3"
STRUCTURE = "ergostat.structure"
META = "structures"            # the store's meta key: each draft's key -> its state, change, raw and evidence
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
    if not last:
        return 1 if p.events.last_seq() >= 50 else 0
    if last.get("signature") != dd.signature(spec):
        return 1
    grown = p.events.last_seq() - int(last.get("seq") or 0)
    return 1 if grown >= (regrow - 1.0) * max(50, int(last.get("read") or 0)) else 0


def find(p, most: int, regrow: float) -> dict:
    """The structure finder (see the module's words): what dyninfer found, each draft said as an object."""
    from ...numbers import dyndraft as dd
    spec = p.model.spec
    t = time.perf_counter()
    seq = p.events.last_seq()
    m, evs = dd.infer(p, spec, most)
    drafts, _ = _read(p)
    out = {"found": 0, "waiting": 0, "unexpressed": 0, "kept": 0, "read": len(evs)}
    last = {"signature": dd.signature(spec), "seq": seq, "read": len(evs), "at": time.time()}
    if m is None:
        _keep(p, last=last)
        note(f"dynamics: {len(evs)} events: too few to infer from")
        return out
    summ = dd.summary(m)
    last["summary"] = summ
    for d in dd.drafts(m, spec):
        k = d["key"]
        was = drafts.get(k) or {}
        if was.get("state") in ("proposed", "written"):
            out["kept"] += 1
            continue
        if was.get("state") == "turned-down" and len(evs) + seq - int(was.get("seq") or 0) < regrow * max(1, int(
                was.get("read") or 0)):
            out["kept"] += 1                              # turned down: found again only once the record grew
            continue
        state = "found" if d.get("raw") else "waiting" if d.get("waits") else "unexpressed"
        why = d.get("unexpressed") or (f"it waits for {', '.join(d['waits'])} in the model" if d.get("waits") else None)
        said = {"what": d["what"], "says": d["says"], **({"why": why} if why else {}),
                **{k_: d[k_] for k_ in ("projection", "decides", "rung", "sensor", "valves", "setpoint", "skill", "block",
                                        "goal", "agent", "stocks", "flows", "outer", "inner") if d.get(k_) is not None}}
        if was.get("state") == state and was.get("says") == d["says"] and state != "found":
            out["kept"] += 1
            continue
        put(p, k, state, said)
        drafts[k] = {"state": state, "says": d["says"], "raw": d.get("raw"), "seq": seq, "read": len(evs),
                     "what": d["what"]}
        out[state] += 1
    _keep(p, drafts, last)
    note(f"dynamics: dyninfer over {len(evs)} events: {summ['stocks']} stocks, {summ['flows']} flows, "
         f"{summ['loops']} loops ({summ['cascades']} in cascades), {summ['dormant']} dormant; {summ['bits']} bits")
    out["seconds"] = round(time.perf_counter() - t, 2)
    return out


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
                out["written"] += 1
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
        got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "structure-writer", d["raw"],
                        run=os.environ.get("ERGOSTAT_RUN") or None)
        if got.get("status") == "proposed":
            put(p, k, "proposed", {"change": pr.item_of(got["id"]), "why": f"proposed to the judge: {got.get('title')}"})
            d.update(state="proposed", change=got["id"])
            out["proposed"] += 1
        else:
            put(p, k, "turned-down", {"why": f"not proposed: {got.get('why')}"[:600]})
            d["state"] = "turned-down"
            out["not"] += 1
    _keep(p, drafts)
    if out.get("superseded"):                       # drafted again at once: the inference is due (dynamics-due)
        _, last = _read(p)
        _keep(p, last={**last, "signature": None})
    return out


def main(argv: list[str]) -> int:
    mine = ("dynamics-due", "dynamics", "propose", "follow")
    if argv and argv[0] in mine:
        ap = argparse.ArgumentParser(prog="modelling3")
        ap.add_argument("command", choices=mine)
        ap.add_argument("--events", type=int, default=50_000)
        ap.add_argument("--regrow", type=float, default=1.25)
        a = ap.parse_args(argv)
        with own_state():
            p = project()
            if a.command == "dynamics-due":
                print(due(p, a.regrow))
            elif a.command == "follow":
                print(follow(p))
            elif a.command == "dynamics":
                got = find(p, max(1000, min(a.events, 500_000)), a.regrow)
                note("dynamics: " + ", ".join(f"{k} {v}" for k, v in got.items()))
            else:
                got = propose(p)
                note("propose: " + ", ".join(f"{k} {v}" for k, v in got.items()))
        return 0
    with own_state():
        return m2.main(argv)
