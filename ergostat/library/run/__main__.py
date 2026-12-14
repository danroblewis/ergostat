"""``python -m ergostat.library.run PROGRAM ...``: the programs the built-in templates run (see ``__init__``)."""

from __future__ import annotations

import sys

from ... import oldwords


def main(argv: list[str]) -> int:
    from . import collect, each, modelling, modelling2, modelling_annealing, modelling_least_squares, modelling_active, modelling_crossentropy, modelling_halving, modelling_genetic, ping, report, standin, todo, upkeep
    progs = {"collect": collect.main, "each": each.main, "ping": ping.main, "due": report.due, "report": report.report,
             "summary": report.summary, "modelling": modelling.main, "modelling2": modelling2.main, "modelling_annealing": modelling_annealing.main, "modelling_least_squares": modelling_least_squares.main, "modelling_active": modelling_active.main, "modelling_crossentropy": modelling_crossentropy.main, "modelling_halving": modelling_halving.main, "modelling_genetic": modelling_genetic.main, "upkeep": upkeep.main, "todo": todo.main,
             "standin": None}
    from . import modelling_adaboost, modelling_random_forest
    progs.update({"modelling_adaboost": modelling_adaboost.main, "modelling_random_forest": modelling_random_forest.main})
    from . import modelling_passive_aggressive, modelling_perceptron
    progs.update(modelling_perceptron=modelling_perceptron.main, modelling_passive_aggressive=modelling_passive_aggressive.main)
    progs["modelling_evolution_strategies"] = lambda a: __import__(f"{__package__}.modelling_evolution_strategies", fromlist=["main"]).main(a)
    progs["modelling_adaptive_gain"] = lambda a: __import__(f"{__package__}.modelling_adaptive_gain", fromlist=["main"]).main(a)
    progs["modelling_kalman"] = __import__(f"{__package__}.modelling_kalman", fromlist=["main"]).main
    from . import modelling_knn, modelling_lvq, modelling_nearest_centroid  # noqa: E401 (prototypes)
    progs.update({"modelling_knn": modelling_knn.main, "modelling_lvq": modelling_lvq.main, "modelling_nearest_centroid": modelling_nearest_centroid.main})
    progs["modelling_oneplusone"] = lambda a: __import__(f"{__package__}.modelling_oneplusone", fromlist=["main"]).main(a)
    progs.update({n: (lambda n: lambda a: __import__(f"{__package__}.{n}", fromlist=["main"]).main(a))(n) for n in ("modelling_naive_bayes", "modelling_lda")})
    progs["modelling3"] = lambda a: __import__(f"{__package__}.modelling3", fromlist=["main"]).main(a)
    from .relaxed import PROGRAMS as relaxed; progs.update(relaxed)    # modelling_gradient, modelling_spsa, modelling_kiefer_wolfowitz
    argv = argv[:1] + oldwords.flags(argv[1:])
    if not argv or argv[0] not in progs:
        print(f"usage: python -m ergostat.library.run {{{','.join(progs)}}} ...", file=sys.stderr)
        return 2
    from ..uses import MODELLINGS
    if argv[0] in MODELLINGS[1:] and argv[1:2] in (["changes"], ["churn"]):   # the change pipeline, shared by every
        return modelling2.main(argv[1:])                                    # modelling2-family template (§12e3)
    if argv[0] == "standin":
        subs = {"act": standin.act, "level": standin.level, "lower": standin.lower, "improver": standin.improver}
        named = {"load": standin.scaled, "replicas": standin.scaled, "signal": standin.alert, "firing": standin.alert}
        if len(argv) < 2 or argv[1] not in {**subs, **named}:
            print(f"usage: ... standin {{{','.join([*subs, *named])}}} ...", file=sys.stderr)
            return 2
        return named[argv[1]](argv[1:]) if argv[1] in named else subs[argv[1]](argv[2:])
    return progs[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
