"""The modelling_perceptron template's programs: modelling2's steps, the validator steered by an averaged perceptron
learned from the validator's own verdicts (``modelling_linear.py``, ``numbers/linear.py``)."""

from __future__ import annotations

from . import modelling_linear


def main(argv: list[str]) -> int:
    return modelling_linear.main(argv, "perceptron")
