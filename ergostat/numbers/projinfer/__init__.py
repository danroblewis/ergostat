"""Projections inferred from the raw event record with programs only (no AI): the modelling2 template's engine.

``flat`` flattens an event into scalar fields; ``infer`` finds event classes, their subjects (keys), joins them into
projections and folds them (the method of docs/research/projection-inference.md); ``store`` keeps the incremental
state (a cursor, per-field counters, a value index, a bounded sample of events) under the project's state directory;
``draft`` turns an inferred projection into a projection definition and validates it on the sample."""
