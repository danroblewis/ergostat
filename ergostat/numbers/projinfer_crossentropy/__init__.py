"""Materializations inferred from the raw event record by the cross-entropy method: the modelling_crossentropy template's
search (docs/MODELLING_CROSSENTROPY.md).

Everything but the search is modelling2's (``numbers/projinfer``: the store, the profiles, the domains, the key tests,
the joins, the Bayesian score, the drafts and the judge's path). ``space`` lays out the structural choices one
inference leaves open (each class's key, or none; which keyed classes are one kind of object) and scores a structure
by the bits it codes the sample in (``projinfer.score``: the prior, the prequential likelihood, its constraints as a
penalty); ``cem`` keeps a probability distribution over those choices and moves it toward the best structures it
samples, generation by generation."""
