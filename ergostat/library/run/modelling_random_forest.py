"""The modelling_random_forest template's programs: modelling2's steps, with each class's key voted on by a random
forest of shallow trees grown on bootstrap samples of the labelled key candidates (``numbers/ensemble.py``), taught by
ergostat's own object-ness evidence where it is unsure. The commands are ``ensembles.py``'s: ``keys``, ``unsure``,
``teach``, ``error`` (out of bag), ``size``, ``fit`` (--trees N --min N --target E --plateau D --depth D --most N),
and modelling2's own (``fold``, ``profile``, ``keys-due``, ``candidates``, ``validate``, ``write``, ``drift``,
``unexplained``, ``coverage``, ``violations``)."""

from __future__ import annotations

from . import ensembles


def main(argv: list[str]) -> int:
    return ensembles.main("random_forest", argv)
