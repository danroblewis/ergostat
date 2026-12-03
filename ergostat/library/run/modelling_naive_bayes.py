"""The modelling_naive_bayes template's programs (docs/MODELLING_NAIVE_BAYES.md): modelling2's, with a naive Bayes
model of the events each kind of object produces (numbers/projgen) learned by folding, a data-quality loop on it
(implausible events quarantined, readmitted, misfits reweighted, kinds with too much quarantined sent back to the key
search), and the key search spent only where the model is unsure. The commands: ``generative.py``."""

from __future__ import annotations

from . import generative


def main(argv: list[str]) -> int:
    return generative.main("modelling_naive_bayes", "nb", argv)
