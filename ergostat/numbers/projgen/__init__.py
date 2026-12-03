"""Generative models of the events each kind of object produces, learned by folding sufficient statistics (the
modelling_naive_bayes and modelling_lda templates; docs/MODELLING_NAIVE_BAYES.md, docs/MODELLING_LDA.md).

- ``features``: an event's signature from its values only (never its fields' names): the words and shapes it holds,
  the kinds of object whose ids it names, the time since the last event naming the same object.
- ``nb``: Gaussian and multinomial naive Bayes, learned and unlearned by the fold's sign.
- ``da``: discriminant analysis (nearest mean, LDA, RDA, QDA) on pooled and per-kind covariances, as a ladder of rungs.
- ``learner``: the loop over modelling2's sample (``projinfer.store``): each new event scored before it is learned
  (prequential), labelled by ergostat's own expensive checks (the key search's drafts, the validator's verdicts),
  learned, quarantined, readmitted, reweighted; the key search spent where the model is unsure.

Standard library only."""
