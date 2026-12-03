"""The modelling_adaboost template's programs: modelling2's steps, with each class's key voted on by AdaBoost over
decision stumps (``numbers/ensemble.py``), taught by ergostat's own object-ness evidence where it is unsure. The
commands are ``ensembles.py``'s: ``keys``, ``unsure``, ``teach``, ``error``, ``size``, ``fit`` (--rounds R --target E
--rate L --most N), and modelling2's own (``fold``, ``profile``, ``keys-due``, ``candidates``, ``validate``,
``write``, ``drift``, ``unexplained``, ``coverage``, ``violations``)."""

from __future__ import annotations

from . import ensembles


def main(argv: list[str]) -> int:
    return ensembles.main("adaboost", argv)
