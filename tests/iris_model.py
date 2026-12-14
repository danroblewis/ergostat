"""The Iris experiment (docs/proposals/associations.md section 3, story 9): flowers measured once, runs that evaluate
many flowers each, experiments the runs are part of. ``run.predicted`` names a run and a flower: an N:M association
made from events, with the prediction kept on the link; ``run.experiment`` a field holding another's key."""

from __future__ import annotations

import textwrap

MODEL = """
materializations:
  experiment:
    query: type.startswith('experiment.')
    key: experiment
    fields:
      experiment: text
      title: text
      state: {values: [planned, running, done]}
    events:
      planned:
        when: type == 'experiment.planned'
        experiment: data.experiment
        title: data.title
        state: set('planned')
      running:
        when: type == 'experiment.running'
        experiment: data.experiment
        state: set('running')
      done:
        when: type == 'experiment.done'
        experiment: data.experiment
        state: set('done')
  run:
    query: type.startswith('run.')
    key: run
    fields:
      run: text
      model: text
      accuracy: number
      state: {values: [started, evaluating, finished]}
    events:
      started:
        when: type == 'run.started'
        run: data.run
        model: data.model
        experiment: data.experiment
        state: set('started')
      predicted:
        when: type == 'run.predicted'
        run: data.run
        state: set('evaluating')
      finished:
        when: type == 'run.finished'
        run: data.run
        accuracy: data.accuracy
        state: set('finished')
    relations:
      experiment: {materialization: experiment, inverse: runs, role: part of}
      flowers: {materialization: flower, inverse: runs, role: evaluates, cardinality: N:M, from: run.predicted, facts: [predicted]}
  flower:
    query: type == 'flower.measured' or type == 'run.predicted'
    key: flower
    fields:
      flower: text
      species: text
      sepal_length: number
    events:
      measured:
        when: type == 'flower.measured'
        flower: data.flower
        species: data.species
        sepal_length: data.sepal_length
      predicted:
        when: type == 'run.predicted'
        flower: data.flower
"""

SPECIES = ("setosa", "versicolor", "virginica")


def write(d, text: str = MODEL) -> None:
    (d / "ergostat.yaml").write_text(textwrap.dedent(text))


def record(events, t0: float, flowers: int = 6, runs: int = 3, evaluated: int = 4) -> None:
    """Flowers measured, two experiments, ``runs`` runs of the first each evaluating the first ``evaluated`` flowers
    (the last run one fewer, and not finished)."""
    t = t0
    for i in range(flowers):
        events.add("flower.measured", source="lab", at=t, data={"flower": f"f-{i:03d}", "species": SPECIES[i % 3],
                                                                 "sepal_length": 4.5 + i / 10})
        t += 1
    for x, title in (("iris-baseline", "k-NN against the tree"), ("iris-wide", "wider grid")):
        events.add("experiment.planned", source="lab", at=t, data={"experiment": x, "title": title})
        t += 1
    events.add("experiment.running", source="lab", at=t, data={"experiment": "iris-baseline"})
    for r in range(runs):
        run = f"r-{r:02d}"
        events.add("run.started", source="lab", at=t, data={"run": run, "model": "knn", "experiment": "iris-baseline"})
        t += 1
        for i in range(evaluated - (1 if r == runs - 1 else 0)):
            events.add("run.predicted", source="lab", at=t,
                       data={"run": run, "flower": f"f-{i:03d}", "predicted": SPECIES[(i + r) % 3]})
            t += 1
        if r < runs - 1:
            events.add("run.finished", source="lab", at=t, data={"run": run, "accuracy": 0.9})
            t += 1
