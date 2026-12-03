"""A continuous relaxation of the structure one inference (``projinfer.infer``) chose, and two ways of improving it:
``es`` (evolution strategies: the modelling_evolution_strategies template) and ``gain`` (every parameter its own
controller: the modelling_adaptive_gain template). ``relax`` holds what both share: the parameters (a soft weight on
each structural choice through a sigmoid, and the inference's thresholds), the loss (minus the Bayesian score, with the
invariants as penalties, on the bounded sample), the rounded structure and the inference run with it. Standard library
only."""
