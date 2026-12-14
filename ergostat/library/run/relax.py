"""What the modelling_evolution_strategies and modelling_adaptive_gain templates' programs share
(``numbers/projinfer_relax``): modelling2's key search with the inference's structure chosen by a method over its
continuous relaxation, the method's state kept in the store's meta, and the sensors reading it. Each template's own
module (``modelling_evolution_strategies.py``, ``modelling_adaptive_gain.py``) names its method, its settings and its
programs; everything else is modelling2's own, on modelling2's state (one modelling template a model)."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager

from . import modelling2 as m2
from .common import note


def _st():
    from ...numbers.projinfer import store
    return store


def load_state(p, key: str, path=None) -> dict:
    st = _st()
    with st.opened(p, path) as c:
        return st.meta(c, key, {}) or {}


def save_state(p, key: str, state: dict, path=None) -> None:
    st = _st()
    with st.opened(p, path) as c:
        st.set_meta(c, key, state)


@contextmanager
def infer_as(fn):
    """``infer.infer`` replaced by ``fn`` for modelling2's key search (``m2.search`` calls it once)."""
    from ...numbers.projinfer import infer as inf
    own = inf.infer
    inf.infer = fn
    try:
        yield
    finally:
        inf.infer = own


def written_sig(out: dict) -> str:
    return json.dumps([out.get("plan"), out.get("stateless"), out.get("values")], sort_keys=True, default=str)


def search(p, method, key: str, cfg: dict, fresh: bool, path=None, curve=None, emit=None, loop: bool = False) -> dict:
    """modelling2's key search, its inference the method's: the search run on the sample modelling2 reads, the drafts
    of classes whose state field the structure leaves out without their state variant. Returns modelling2's summary
    with the search's (``relax``)."""
    from ...numbers.projinfer_relax import search as rs
    state = load_state(p, key, path)
    if fresh:
        state["fresh"] = True
    said: dict = {}

    def infer(times, rows, vc=None, profiles=None, window=None):
        out = rs.run(method, (times, rows, vc, profiles, window), state, cfg, curve=curve, emit=emit, loop=loop)
        said.update(out)
        return out["res"]

    with infer_as(infer):
        got = m2.search(p, path, front="infer")
    _finish(p, key, state, said, path)
    got["relax"] = {k: v for k, v in said.items() if k not in ("res", "state", "structure", "plan")}
    return got


def _finish(p, key: str, state: dict, out: dict, path=None) -> None:
    from ...numbers.projinfer_relax.search import drop_state
    st = _st()
    with st.opened(p, path) as c:
        drafts = st.meta(c, "drafts", {}) or {}
        n = drop_state(drafts, out.get("stateless") or [])
        if n:
            st.set_meta(c, "drafts", drafts)
    state["written"] = written_sig(out)
    state["stateless_drafts"] = n
    save_state(p, key, state, path)


def improve(p, method, key: str, cfg: dict, path=None, curve=None, emit=None, loop: bool = False) -> dict | None:
    """The method's steps on the sample as it is, while the search is not settled: the key search again (and what it
    hands on) only when the structure to write changed. None when there was nothing to do."""
    from ...numbers.projinfer_relax import search as rs
    state = load_state(p, key, path)
    if not state.get("runs") or state.get("settled"):
        return None
    args = rs.load(p, path)
    if not args[1]:
        return None
    out = rs.run(method, args, state, cfg, curve=curve, emit=emit, loop=loop)
    sig = written_sig(out)
    if sig == state.get("written"):
        save_state(p, key, state, path)
        return {**{k: v for k, v in out.items() if k not in ("res", "state", "structure", "plan")}, "rewritten": False}
    plan, values = out.get("plan"), out.get("values") or {}

    def infer(times, rows, vc=None, profiles=None, window=None):
        return rs.apply((times, rows, vc, profiles, window), plan, values)

    with infer_as(infer):
        m2.search(p, path, front="infer")
    _finish(p, key, state, out, path)
    return {**{k: v for k, v in out.items() if k not in ("res", "state", "structure", "plan")}, "rewritten": True}


def reading(key: str, field: str, default=0.0, path=None):
    from .common import project
    v = load_state(project(), key, path).get(field, default)
    return default if v is None else v


def emitter(p, proj: str):
    """A method's generation (or controller) told as events of the template's materialization ``proj``."""
    def put(iid: str, state: str, data: dict) -> None:
        if p is not None:
            p.events.add(f"{proj}.{state}", item=f"{proj}/{iid}", source="ergostat", data=data)
    return put


def summary(name: str, got: dict) -> None:
    r = got.get("relax") or got
    note(f"{name}: {r.get('evaluations', 0)} structures scored in {r.get('seconds', 0.0):.1f}s; the inference's own "
         f"{r.get('own_bits', 0):.0f} bits, written {r.get('bits', 0):.0f}; {len(r.get('changed') or [])} choices "
         f"changed; {time.strftime('%H:%M:%S')}")
