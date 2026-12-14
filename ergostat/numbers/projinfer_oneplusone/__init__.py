"""Materializations inferred from the raw event record by a (1+1) evolution strategy (the modelling_oneplusone template's
engine, docs/MODELLING_ONEPLUSONE.md).

It reuses projinfer's parts (the store's sample, value profiles, key search, joins and templates as the seed; the
Bayesian score, ``score.code``, as the fitness; draft's expression language for what it writes) and differs from
modelling2 only in how it improves what it found:

- ``evolve``: the genome (a set of kinds of object, each its families of events, each family's key fields, and its
  state field), the evaluation set, the mutations, the two measures (the description length in bits, and the blunt
  share of events left unexplained or breaking an invariant), and the strategy's state (the parent, ln sigma, the
  last children's outcomes) with Rechenberg's 1/5 success rule as an integral controller;
- ``emit``: a genome as modelling2's drafts (each kind a materialization's YAML), and as the benchmark's materializations.

Standard library only (and projinfer's)."""
