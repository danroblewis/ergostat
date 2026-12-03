"""What the generative modelling templates' programs share (modelling_naive_bayes, modelling_lda; numbers/projgen): the
commands over modelling2's incremental state, kept in the template's own folder (``<state>/<template>/infer.db``).

    <template> learn [settings]
        the learner: one bounded step (relabel when the teacher changed, the new sampled events scored before they are
        learned, the labelled learned or quarantined, the stalest verdicts refreshed); then the families due a key
        search that the model explains spared (marked searched)
    <template> keys [settings] [--fitness F]
        the key finder: the families due a key search that the model is unsure of (or that the review sent back)
        searched, modelling2's onward pass after (candidates drafted, validated, proposed and judged at once)
    <template> keys-due [settings]
        the sensor of keys-due: the due families the model is unsure of
    <template> waiting | learned | misfit | quarantined | arrival-error | train-error | residual | rung | spared
        the learner's sensors
    modelling_naive_bayes reweight | review [settings]
        naive Bayes's loops: misfits learned again harder while model-good is missed; the kinds with too much
        quarantined sent back to the key search
    modelling_lda escalate [settings]
        discriminant analysis's loop: the model judged at its rung, the rung raised while model-good is missed
    <template> fold | profile | candidates | validate | write | drift | unexplained | coverage | violations
        modelling2's, on this template's state

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys

from . import modelling2 as m2
from .common import note, project


def _store():
    from ...numbers.projinfer import store
    return store


def _ln():
    from ...numbers.projgen import learner
    return learner


def settings(method: str, argv: list[str]):
    ln = _ln()
    d = ln.Settings()
    ap = argparse.ArgumentParser(prog=method)
    ap.add_argument("--seed", type=int, default=d.seed)
    ap.add_argument("--confidence", type=float, default=d.confidence)
    ap.add_argument("--doubt", type=float, default=d.doubt)
    ap.add_argument("--error", type=float, default=d.error)
    ap.add_argument("--limit", type=float, default=d.limit)
    ap.add_argument("--eta", type=float, default=d.eta)
    ap.add_argument("--floor", type=float, default=d.floor)
    ap.add_argument("--residual", type=float, default=d.residual)
    ap.add_argument("--ridge", type=float, default=d.ridge)
    ap.add_argument("--top", type=int, default=d.top)
    ap.add_argument("--batch", type=int, default=d.batch)
    ap.add_argument("--fitness", type=float, default=0.95)
    a = ap.parse_args(argv)
    s = ln.Settings(method=method, seed=a.seed, confidence=a.confidence, doubt=a.doubt, error=a.error, limit=a.limit,
                    eta=a.eta, floor=a.floor, residual=a.residual, ridge=a.ridge, top=max(1, min(5, a.top)),
                    batch=max(100, a.batch))
    return s, a


def learn(p, s, path=None) -> dict:
    st, ln = _store(), _ln()
    with st.opened(p, path) as c:
        got = ln.step(c, s, st.miner(c).messages())
        spend, spare = ln.gate(c, s, st.families_due(c))
        if spare:
            ln.searched(c, spare, spared=True)
    got["spared"] = len(spare)
    got["due"] = len(spend)
    return got


def keys(p, s, fitness: float, path=None) -> dict | None:
    """The search spent on the families the model is unsure of; None when there are none."""
    st, ln = _store(), _ln()
    with st.opened(p, path) as c:
        spend, spare = ln.gate(c, s, st.families_due(c))
        if spare:
            ln.searched(c, spare, spared=True)
    if not spend:
        return None
    got = m2.search(p, path)
    with st.opened(p, path) as c:
        ln.searched(c, spend, spared=False)
    note(f"keys: {len(spend)} families the model is unsure of searched ({len(spare)} spared): {got['classes']} "
         f"classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, fitness, path)
    return got


READINGS = ("waiting", "learned", "misfit", "quarantined", "arrival-error", "train-error", "residual", "rung", "spared")


def main(name: str, method: str, argv: list[str]) -> int:
    ln = _ln()
    own = ["learn", "keys", "keys-due", *READINGS] + (["reweight", "review"] if method == "nb" else ["escalate"])
    theirs = {"fold": m2.fold, "profile": m2.profile, "candidates": m2.candidates, "validate": m2.validate,
              "write": m2.write, "drift": m2.drift, "unexplained": m2.unexplained, "coverage": m2.coverage,
              "violations": m2.violations}
    if not argv or argv[0] not in [*own, *theirs]:
        print(f"usage: {name} {{{','.join([*own, *theirs])}}} ...", file=sys.stderr)
        return 2
    st = _store()
    was = st.DIR
    st.DIR = name                                      # (this template's own state, beside modelling2's)
    try:
        if argv[0] in theirs:
            return theirs[argv[0]](argv[1:])
        cmd = argv[0]
        s, a = settings(method, argv[1:])
        if cmd not in READINGS and cmd != "keys-due":
            m2.drain()
        p = project()
        if cmd in READINGS:
            with st.opened(p) as c:
                v = ln.reading(c, s, cmd)
            print(int(v) if cmd in ("waiting", "learned", "misfit", "quarantined", "rung", "spared") else v)
        elif cmd == "keys-due":
            with st.opened(p) as c:
                print(len(ln.gate(c, s, st.families_due(c))[0]))
        elif cmd == "learn":
            got = learn(p, s)
            note("learn: " + ", ".join(f"{k} {v}" for k, v in got.items()))
        elif cmd == "keys":
            if keys(p, s, a.fitness) is None:
                note("keys: the model explains every family due a search: none spent")
        elif cmd == "reweight":
            with st.opened(p) as c:
                note(f"reweight: {ln.reweight(c, s)['reweighted']} misfits learned again, harder")
        elif cmd == "review":
            with st.opened(p) as c:
                got = ln.review(c, s)
            note(f"review: {len(got['sent'])} kinds sent back to the key search ({got['forced']} families)")
        elif cmd == "escalate":
            with st.opened(p) as c:
                got = ln.evaluate(c, s)
            note("escalate: nothing new to judge" if got is None else
                 f"escalate: rung {got['rung']} judged on {got['judged']} events: {got['error']}% wrong, {got['result']}")
        return 0
    finally:
        st.DIR = was
