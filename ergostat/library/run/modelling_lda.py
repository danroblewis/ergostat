"""The modelling_lda template's programs (docs/MODELLING_LDA.md): modelling2's, with a discriminant model of the events
each kind of object produces (numbers/projgen) learned by folding, its complexity chosen by a control loop (nearest
mean, LDA, RDA, QDA: a rung up while the error goal is missed), and the key search spent only where the model is
unsure. The commands: ``generative.py``."""

from __future__ import annotations

from . import generative


def main(argv: list[str]) -> int:
    return generative.main("modelling_lda", "lda", argv)
