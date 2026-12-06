"""The programs of the modelling_perceptron and modelling_passive_aggressive templates: modelling2's steps (the fold,
the profiler, the key finder, the candidate finder, the writer, the drift checker and the sensors of coverage, run as
modelling2 runs them, on its store), with the validator replaced by one that an online linear classifier steers
(``numbers/linear.py``), and the classifier's own trainer and sensors:

    modelling_perceptron validate --fitness F [--most N] [--seed S] [--explore E] [--goal G] [--doubt D]
    modelling_passive_aggressive validate ... [--aggressiveness C]
        the validator: the folded candidates ordered by the classifier (the most doubtful first); a confident
        rejection ruled by the classifier, once it is trusted (the check spared; ``explore`` of them still checked);
        the others held against the sample by modelling2's check (its expensive one), at most N a run, each verdict
        first scored against the classifier (a mistake or not) and then learned from
    ... keys [the validator's flags]
        the key finder (modelling2's), and what it drafted made candidates, validated as above, proposed and judged
    ... learn [--seed S] [--epochs K] [--aggressiveness C]
        the trainer: K passes over the kept verdicts in a seeded order while its error on them is over the goal
    ... wrong | error | examples | spared | loss
        the sensors: the kept verdicts it decides wrong; their share; the verdicts kept; the checks spared (a running
        total); PA's mean hinge loss a check

Every other subcommand is modelling2's (``library/run/modelling2.py``). Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys

from . import modelling2 as m2
from .common import note, project

META = "linear"
NAMES = {"perceptron": "modelling_perceptron", "pa": "modelling_passive_aggressive"}


def _store():
    from ...numbers.projinfer import store
    return store


def _lin():
    from ...numbers import linear
    return linear


def knobs(ap: argparse.ArgumentParser, kind: str) -> None:
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--most", type=int, default=6)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--explore", type=float, default=0.2)
    ap.add_argument("--goal", type=float, default=0.15)
    ap.add_argument("--doubt", type=float, default=0.5)
    ap.add_argument("--aggressiveness", type=float, default=0.1)


def model(c, kind: str):
    st = _store()
    return _lin().Model.load(st.meta(c, META), kind)


def keep(p, path, m) -> None:
    st = _store()
    with st.opened(p, path) as c:
        st.set_meta(c, META, m.dump())


def validate_all(p, fitness: float, most: int = 6, path=None, *, kind: str = "perceptron", seed: int = 0,
                 explore: float = 0.2, goal: float = 0.15, doubt: float = 0.5, C: float = 0.1,
                 on_check=None) -> dict:
    """The folded candidates, ordered and ruled by the classifier (module docstring); ``on_check(x, state)`` called
    after each expensive check (the bench's anytime curve)."""
    lin = _lin()
    st = _store()
    out = {"validated": 0, "rejected": 0, "spared": 0, "checked": 0, "mistakes": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
        profs = st.profiles(c)
        span = st.span(c)
        m = model(c, kind)
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    folded = [x for x in cands.values() if x["state"] in ("folded",)]
    if not folded:
        return out
    raw = {}
    for x in folded:
        raw[x["id"]] = f = lin.features(x, profs, len(evs), span)
        m.see(f, x["id"], x.get("events"))              # (each candidate seen once a size: the standardiser's points)
    margins = {i: m.margin(f) for i, f in raw.items()}
    trusted = m.trusted(goal)
    todo, checks = [], 0
    for x in lin.order(folded, margins, seed):
        mg = margins[x["id"]]
        sure_no = trusted and mg < 0 and not lin.doubtful(m, mg, doubt)
        if sure_no and m.draw(seed) >= explore:
            m.spared += 1
            why = (f"the {kind_word(kind)} says the validator would reject it (margin {mg:+.2f}, past its doubt; "
                   f"its error on {len(m.buffer)} verdicts {m.error():.0%}): turned away without the check, drafted "
                   f"again when its evidence grows by a quarter")
            x.update(state="rejected", why=why, margin=round(mg, 4), ruled="classifier")
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": why, "margin": round(mg, 4), "ruled": "classifier",
                                                           "classifier": kind_word(kind)})
            todo.append(x)
            out["rejected"] += 1
            out["spared"] += 1
            continue
        if checks >= most:
            continue
        if sure_no:
            m.explored += 1
        checks += 1
        state, got = m2._validate_one(p, x, evs, fitness)
        y = 1 if state == "validated" else -1
        res = m.learn(raw[x["id"]], y, x["id"], C)
        out["checked"] += 1
        out["mistakes"] += int(res["mistake"])
        extra = {"margin": res["margin"], "mistake": res["mistake"], "classifier": kind_word(kind),
                 "said": "validated" if res["margin"] > 0 else "rejected", "explored": bool(sure_no)}
        m2.verdict(p, x, state, got, fitness, extra)
        x.update(margin=res["margin"], mistake=res["mistake"], ruled="validator")
        todo.append(x)
        out[state] += 1
        if on_check is not None:
            on_check(x, state)
    m2.settle(p, path, todo, cands, out)
    keep(p, path, m)
    return out


def kind_word(kind: str) -> str:
    return "perceptron" if kind == "perceptron" else "passive-aggressive classifier"


def _validator(a, kind: str):
    def go(p, fitness, most=6, path=None):
        return validate_all(p, fitness, max(most, a.most), path, kind=kind, seed=a.seed, explore=a.explore,
                            goal=a.goal, doubt=a.doubt, C=a.aggressiveness)
    return go


def validate(argv: list[str], kind: str) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAMES[kind]} validate")
    knobs(ap, kind)
    a = ap.parse_args(argv)
    m2.drain()
    p = project()
    got = _validator(a, kind)(p, a.fitness, a.most)
    note(f"validate: {got['checked']} checked ({got['mistakes']} the classifier's mistakes), {got['validated']} "
         f"validated, {got['rejected']} rejected ({got['spared']} by the classifier, the check spared)")
    return 0


def keys(argv: list[str], kind: str) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAMES[kind]} keys")
    knobs(ap, kind)
    a = ap.parse_args(argv)
    m2.drain()
    p = project()
    got = m2.search(p, front="infer")
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    m2.onward(p, a.fitness, validate=_validator(a, kind))
    return 0


def learn_all(p, kind: str, seed: int = 0, epochs: int = 1, goal: float = 0.15, C: float = 0.1, path=None) -> dict:
    st = _store()
    with st.opened(p, path) as c:
        m = model(c, kind)
    before = m.wrong()
    passes = 0
    for _ in range(max(1, epochs)):
        if not m.buffer or m.error() <= goal:
            break
        m.epoch(seed, C)
        passes += 1
    keep(p, path, m)
    return {"passes": passes, "wrong_before": before, "wrong": m.wrong(), "examples": len(m.buffer)}


def learn(argv: list[str], kind: str) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAMES[kind]} learn")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--goal", type=float, default=0.15)
    ap.add_argument("--aggressiveness", type=float, default=0.1)
    a = ap.parse_args(argv)
    m2.drain()
    p = project()
    got = learn_all(p, kind, a.seed, a.epochs, a.goal, a.aggressiveness)
    note(f"learn: {got['passes']} passes over {got['examples']} verdicts, {got['wrong_before']} -> {got['wrong']} wrong")
    return 0


def reading(what: str, kind: str) -> int:
    st = _store()
    p = project()
    with st.opened(p) as c:
        m = model(c, kind)
    print({"wrong": lambda: m.wrong(), "error": lambda: round(m.error(), 6), "examples": lambda: len(m.buffer),
           "spared": lambda: m.spared,
           "loss": lambda: round(m.loss / max(1, m.checks), 6)}[what]())
    return 0


def main(argv: list[str], kind: str) -> int:
    own = {"validate": validate, "keys": keys, "learn": learn}
    sensors = ("wrong", "error", "examples", "spared", "loss")
    if argv and argv[0] in own:
        return own[argv[0]](argv[1:], kind)
    if argv and argv[0] in sensors:
        return reading(argv[0], kind)
    if argv and argv[0] in ("fold", "profile", "keys-due", "candidates", "write", "drift", "unexplained", "coverage",
                            "violations"):
        return m2.main(argv)
    print(f"usage: {NAMES[kind]} {{fold,profile,keys-due,keys,candidates,validate,learn,write,drift,unexplained,"
          f"coverage,violations,{','.join(sensors)}}} ...", file=sys.stderr)
    return 2
