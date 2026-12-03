"""The modelling_crossentropy template's programs (docs/MODELLING_CROSSENTROPY.md): modelling2's, with its key search's
structural choices made by the cross-entropy method (``numbers/projinfer_crossentropy``). Its state is its own
(``<state>/modelling_crossentropy/infer.db``), never modelling2's.

    modelling_crossentropy keys [--fitness F] [CEM settings]
        the key finder: modelling2's inference over the sample, then generations of the method over the choices it
        left open (each class's key, which classes are one kind of object), the distribution re-opened (the data
        changed); the best structure, when it beats the inference's own, inferred again in its place; then drafted,
        validated and written as modelling2 does
    modelling_crossentropy improve [--fitness F] [CEM settings]
        the structure search: the same on the sample as it is, while the distribution is not settled
    modelling_crossentropy entropy
        the sensor of structure-entropy: the distribution's entropy (0 decided, 1 nothing decided)
    modelling_crossentropy open
        the sensor of decisions-open: the choices whose likeliest option is under 0.9
    modelling_crossentropy fold|profile|keys-due|candidates|validate|write|drift|unexplained|coverage|violations ...
        modelling2's own (library/run/modelling2.py), on this template's state

CEM settings: --seed, --population, --elite, --smoothing, --floor, --generations, --rest-entropy, --margin, --budget, --doubt.
Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys

from . import modelling2 as m2
from .common import note, project

NAME = "modelling_crossentropy"
STATE = "cem"


def _store():
    from ...numbers.projinfer import store
    return store


def settings(argv: list[str], prog: str):
    ap = argparse.ArgumentParser(prog=f"{NAME} {prog}")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--population", type=int, default=30)
    ap.add_argument("--elite", type=float, default=0.2)
    ap.add_argument("--smoothing", type=float, default=0.7)
    ap.add_argument("--floor", type=float, default=0.02)
    ap.add_argument("--generations", type=int, default=8)
    ap.add_argument("--rest-entropy", type=float, default=0.15)
    ap.add_argument("--margin", type=float, default=0.005)
    ap.add_argument("--budget", type=float, default=20.0)
    ap.add_argument("--doubt", type=float, default=8.0)
    a = ap.parse_args(argv)
    cfg = {"seed": a.seed, "population": max(2, a.population), "elite": min(1.0, max(0.01, a.elite)),
           "smoothing": min(1.0, max(0.0, a.smoothing)), "floor": min(0.5, max(0.0, a.floor)),
           "generations": max(0, a.generations), "rest": a.rest_entropy, "margin": max(0.0, a.margin),
           "budget": max(0.0, a.budget), "doubt": max(0.0, a.doubt)}
    return a, cfg


def inference(p, path, cfg: dict, reopen: bool, curve=None, force: bool = False, said: dict | None = None):
    """``infer.infer`` with the method's choices: the inference, the generations over what it left open, and, when the
    best structure differs from the inference's own, the inference again with it."""
    from ...numbers.projinfer import infer as inf
    from ...numbers.projinfer_crossentropy import cem
    from ...numbers.projinfer_crossentropy.space import Space
    st = _store()

    def run(times, rows, vc, profiles, window):
        res = inf.infer(times, rows, vc, profiles, window)
        space = Space(res, rows, times, list(inf.cls_of_row), cfg.get("doubt", cem.DEFAULTS["doubt"]))
        with st.opened(p, path) as c:
            old = st.meta(c, STATE, {}) or {}
        got = cem.search(space, old, cfg, reopen=reopen, curve=curve, force=force)
        if got["changed"]:
            res = inf.infer(times, rows, vc, profiles, window, choose=space.choose(got["chosen"]))
        with st.opened(p, path) as c:
            st.set_meta(c, STATE, got)
        note(f"cem: {got['ran']} generations ({got['gen']} in all, {got['evals']} structures scored) over "
             f"{got['decisions']} choices in {got['seconds']:.1f}s; best {got['best_bits']} bits against the "
             f"inference's own {got['default_bits']}; {len(got['changed'])} choices changed; entropy "
             f"{got['entropy']}, {got['open']} open{', settled' if got['settled'] else ''}")
        if said is not None:
            said.update(got)
        return res
    return run


def search(p, cfg: dict, reopen: bool, path=None, curve=None, force: bool = False) -> dict:
    said: dict = {}
    got = m2.search(p, path, infer_=inference(p, path, cfg, reopen, curve, force, said))
    got["cem"] = said
    return got


def keys(argv: list[str]) -> int:
    a, cfg = settings(argv, "keys")
    m2.drain()
    p = project()
    got = search(p, cfg, reopen=True)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness)
    return 0


def improve(argv: list[str]) -> int:
    a, cfg = settings(argv, "improve")
    m2.drain()
    st = _store()
    p = project()
    with st.opened(p) as c:
        state = st.meta(c, STATE, {}) or {}
    if not state or state.get("settled"):
        note("improve: nothing to improve (no search yet, or the distribution is settled)")
        return 0
    got = search(p, cfg, reopen=False)
    note(f"improve: {got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness)
    return 0


def _reading(k: str, default):
    st = _store()
    p = project()
    with st.opened(p) as c:
        state = st.meta(c, STATE, {}) or {}
    return state.get(k, default)


def entropy(argv: list[str]) -> int:
    print(_reading("entropy", 0.0))
    return 0


def open_(argv: list[str]) -> int:
    print(int(_reading("open", 0)))
    return 0


def main(argv: list[str]) -> int:
    st = _store()
    was, st.DIR = st.DIR, NAME          # (this template's own state, for this run only)
    try:
        return _main(argv)
    finally:
        st.DIR = was


def _main(argv: list[str]) -> int:
    own = {"keys": keys, "improve": improve, "entropy": entropy, "open": open_}
    if argv and argv[0] in own:
        return own[argv[0]](argv[1:])
    if argv and argv[0] in ("fold", "profile", "keys-due", "candidates", "validate", "write", "drift", "unexplained",
                            "coverage", "violations"):
        return m2.main(argv)
    print(f"usage: {NAME} {{keys,improve,entropy,open,fold,profile,keys-due,candidates,validate,write,drift,"
          f"unexplained,coverage,violations}} ...", file=sys.stderr)
    return 2
