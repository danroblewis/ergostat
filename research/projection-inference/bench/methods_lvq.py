"""modelling_lvq as a bench method (methods_prototypes.py says how): ``--method methods_lvq:run``."""

from methods_prototypes import run_template


def run(events, apply_to=None, budget_s: float = 60.0, seed: int = 0, log=None, curve=None, **kw):
    return run_template("modelling_lvq", events, apply_to, budget_s=budget_s, seed=seed, log=log, curve=curve, **kw)
