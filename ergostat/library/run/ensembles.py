"""The programs the ensemble modelling templates share (modelling_adaboost, modelling_random_forest): modelling2's steps
(``modelling2.py``: the fold, the profile, candidates, validation, writing, drift and the coverage sensors), with the
key search voted on by an ensemble of weak rules (``numbers/ensemble.py``), its teacher, and its fit. Every step reads
the incremental state modelling2 keeps (``numbers/projinfer/store.py``: a cursor, counters, a bounded sample), never
the whole record; the ensemble's own state (its examples, the decisions it voted on, its stumps or trees) is kept in
the same store's meta, bounded.

    METHOD keys --fitness F --margin M --teach N --seed S
        the key finder: modelling2's key search with the ensemble's vote installed (infer.KEY_VOTE), its unsure
        candidates labelled by the teacher at most N a search; then modelling2's steps onward
    METHOD unsure --margin M
        the sensor of examples-unsure: the key candidates the ensemble is unsure of and the teacher has not labelled
    METHOD teach --margin M --most N
        the teacher: at most N of them labelled by ergostat's own expensive check (score.evidence), on the sample
    METHOD error
        the sensor of the ensemble's error (AdaBoost: on the labelled examples; the forest: out of bag)
    METHOD size
        the sensor of the ensemble's size (stumps, or trees standing)
    METHOD fit ... (each method's knobs)
        the fit: AdaBoost's rounds, or the forest's trees; a family whose key the ensemble would now choose otherwise
        made due a key search again

Each prints its reading (a sensor's) or nothing, and a line for the log on standard error. No AI, no money."""

from __future__ import annotations

import argparse
import contextlib
import time

from . import modelling2 as m2
from .common import note, project

EXAMPLES = "ens.examples"
DECISIONS = "ens.decisions"


def _store():
    from ...numbers.projinfer import store
    return store


def model_of(method: str, state: dict | None, seed: int = 0):
    from ...numbers import ensemble as en
    return en.Boost(state) if method == "adaboost" else en.Forest(state, seed)


def load(c, method: str, seed: int = 0) -> tuple[dict, dict, object]:
    st = _store()
    return (st.meta(c, EXAMPLES, {}) or {}, st.meta(c, DECISIONS, {}) or {},
            model_of(method, st.meta(c, f"ens.{method}", None), seed))


def save(c, method: str, examples: dict, decisions: dict, model) -> None:
    from ...numbers import ensemble as en
    st = _store()
    en.bound(examples)
    st.set_meta(c, EXAMPLES, examples)
    st.set_meta(c, DECISIONS, decisions)
    st.set_meta(c, f"ens.{method}", model.s)


@contextlib.contextmanager
def voting(voter):
    """``infer.KEY_VOTE`` set for the duration (modelling2's own, None, after)."""
    from ...numbers.projinfer import infer as inf
    was = inf.KEY_VOTE
    inf.KEY_VOTE = voter
    try:
        yield voter
    finally:
        inf.KEY_VOTE = was


def search(p, method: str, margin: float, teach: int, seed: int = 0, path=None) -> dict:
    """modelling2's key search with the ensemble's vote: what it voted, and the search's own result."""
    from ...numbers import ensemble as en
    st = _store()
    with st.opened(p, path) as c:
        examples, decisions, model = load(c, method, seed)
        seen = int(st.meta(c, "ens.searches", 0) or 0) + 1
    v = en.Voter(model.score, examples, decisions, margin, teach, seen)
    with voting(v):
        got = m2.search(p, path, front="infer")
    with st.opened(p, path) as c:
        examples_now, _, model_now = load(c, method, seed)        # (a fit that ran meanwhile kept)
        for k, x in examples_now.items():
            if x.get("y") in (1, -1, 0) and k in examples and examples[k].get("y") is None:
                examples[k].update({"y": x["y"], "bits": x.get("bits")})
        save(c, method, examples, decisions, model_now)
        st.set_meta(c, "ens.searches", seen)
    got["taught"], got["swapped"] = v.taught, v.swapped
    return got


def keys(method: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"modelling_{method} keys")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--margin", type=float, default=0.3)
    ap.add_argument("--teach", type=int, default=6)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    m2.drain()
    p = project()
    got = search(p, method, a.margin, a.teach, a.seed)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts, the ensemble "
         f"{got['swapped']} keys changed, {got['taught']} taught, in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness)
    return 0


def sample_rows(p, path=None) -> tuple[list[dict], list[float]]:
    """The sample's rows as the key search reads them (modelling2.search: flattened, ids inside messages derived)."""
    from ...numbers.projinfer import flat
    from ...numbers.projinfer import templates as tp
    st = _store()
    with st.opened(p, path) as c:
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
    evs = m2.inherit([e for e in evs if not str(e.get("type") or "").startswith("ergostat.")])
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    return [tp.derive(flat.flatten(e), msgs) for e in evs], [float(e.get("time") or 0.0) for e in evs]


def teach_some(p, method: str, margin: float, most: int, seed: int = 0, path=None) -> dict:
    """At most ``most`` unsure examples labelled by the teacher (the surest last); one whose class the sample no longer
    holds is dropped."""
    from ...numbers import ensemble as en
    from ...numbers.projinfer import infer as inf
    st = _store()
    with st.opened(p, path) as c:
        examples, decisions, model = load(c, method, seed)
    todo = en.unsure(model.score, examples, margin)[:most]
    out = {"taught": 0, "dropped": 0, "left": 0}
    if todo:
        rows, times = sample_rows(p, path)
        inf.reset()
        cls = inf.classes(rows)
        for k in todo:
            x = examples[k]
            idx = cls.get(x["cls"])
            if not idx:
                del examples[k]
                out["dropped"] += 1
                continue
            y, bits = en.teacher(rows, times, idx, x["path"])
            x.update({"y": y, "bits": bits, "asked": round(model.score(x["x"]), 4)})
            out["taught"] += 1
        inf.reset()
    with st.opened(p, path) as c:
        _, _, model_now = load(c, method, seed)
        save(c, method, examples, decisions, model_now)
    out["left"] = len(en.unsure(model.score, examples, margin))
    return out


def teach(method: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"modelling_{method} teach")
    ap.add_argument("--margin", type=float, default=0.3)
    ap.add_argument("--most", type=int, default=6)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    m2.drain()
    t = time.perf_counter()
    got = teach_some(project(), method, a.margin, a.most, a.seed)
    note(f"teach: {got['taught']} labelled by the teacher, {got['dropped']} dropped, {got['left']} unsure left "
         f"({time.perf_counter() - t:.1f}s)")
    return 0


def unsure(method: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"modelling_{method} unsure")
    ap.add_argument("--margin", type=float, default=0.3)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    from ...numbers import ensemble as en
    st = _store()
    with st.opened(project()) as c:
        examples, _, model = load(c, method, a.seed)
    print(len(en.unsure(model.score, examples, a.margin)))
    return 0


def error(method: str, argv: list[str]) -> int:
    """The ensemble's error: AdaBoost's on the labelled examples, the forest's out of bag."""
    from ...numbers import ensemble as en
    st = _store()
    with st.opened(project()) as c:
        examples, _, model = load(c, method)
    data = en.labelled(examples)
    if method == "adaboost":
        print(round(en.error(model.score, data), 6))
    else:
        print(round(model.oob(data)[0], 6))
    return 0


def size(method: str, argv: list[str]) -> int:
    st = _store()
    with st.opened(project()) as c:
        _, _, model = load(c, method)
    print(len(model.s["stumps"] if method == "adaboost" else model.s["trees"]))
    return 0


def fit_step(p, method: str, knobs: dict, margin: float, seed: int = 0, path=None) -> dict:
    """The ensemble fitted a bounded step (``knobs``: the method's), and each family whose key it would now choose
    otherwise made due a key search again."""
    from ...numbers import ensemble as en
    st = _store()
    with st.opened(p, path) as c:
        examples, decisions, model = load(c, method, seed)
        got = model.run(examples, **knobs)
        due = en.flips(model.score, examples, decisions, margin)
        for f in due:
            c.execute("update fam set searched = 0 where fam = ?", (f,))
        st.set_meta(c, f"ens.{method}", model.s)
    got["due"] = due
    return got


def fit(method: str, argv: list[str]) -> int:
    if method == "adaboost":
        ap = argparse.ArgumentParser(prog="modelling_adaboost fit")
        ap.add_argument("--rounds", type=int, default=40)
        ap.add_argument("--target", type=float, default=0.05)
        ap.add_argument("--rate", type=float, default=1.0)
        ap.add_argument("--most", type=int, default=5)
    else:
        ap = argparse.ArgumentParser(prog="modelling_random_forest fit")
        ap.add_argument("--trees", type=int, default=60)
        ap.add_argument("--min", type=int, default=15)
        ap.add_argument("--target", type=float, default=0.1)
        ap.add_argument("--plateau", type=float, default=0.01)
        ap.add_argument("--depth", type=int, default=3)
        ap.add_argument("--most", type=int, default=2)
    ap.add_argument("--margin", type=float, default=0.3)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    m2.drain()
    if method == "adaboost":
        knobs = {"rounds": a.rounds, "target": a.target, "rate": a.rate, "most": a.most}
    else:
        knobs = {"trees": a.trees, "least": a.min, "target": a.target, "plateau": a.plateau, "depth": a.depth,
                 "most": a.most}
    got = fit_step(project(), method, knobs, a.margin, a.seed)
    note(f"fit: {method} {got}")
    return 0


def main(method: str, argv: list[str]) -> int:
    own = {"keys": keys, "teach": teach, "unsure": unsure, "error": error, "size": size, "fit": fit}
    theirs = {"fold": m2.fold, "profile": m2.profile, "keys-due": m2.keys_due, "candidates": m2.candidates,
              "validate": m2.validate, "write": m2.write, "drift": m2.drift, "unexplained": m2.unexplained,
              "coverage": m2.coverage, "violations": m2.violations}
    if argv and argv[0] in own:
        return own[argv[0]](method, argv[1:])
    if argv and argv[0] in theirs:
        return theirs[argv[0]](argv[1:])
    import sys
    print(f"usage: modelling_{method} {{{','.join([*own, *theirs])}}} ...", file=sys.stderr)
    return 2
