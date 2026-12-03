#!/usr/bin/env python3
"""Classify every flower in the dataset with the parent, whenever its weights or its data changed.

stdin: the model item. It reads the flowers from ergostat. stdout: flower.scored about each flower (the probability
the model gives its true species, its guess, and wrong / unsure (under 0.9) / confident), then classifier.evaluated
about the model: the step and data version this was of, its loss on the training flowers (what its children must
match), and how many flowers of each split it got wrong.
"""
from iris_data import SPECIES, fitness, flowers, probabilities, read_input, say, weights_of

model = read_input()["item"]["fields"]
w = weights_of(model)
everything = flowers()
count = {"train": [0, 0], "test": [0, 0]}                 # [wrong, all]
for f in everything:
    ps = probabilities(w, f["x"])
    p = ps[f["y"]]
    confidence = "wrong" if max(ps) > p else "unsure" if p < 0.9 else "confident"
    count[f["split"]][0] += confidence == "wrong"
    count[f["split"]][1] += 1
    say("flower.scored", {"p": round(p, 4), "guess": SPECIES[ps.index(max(ps))], "confidence": confidence},
        item=f["id"])
loss, _ = fitness(w, [f for f in everything if f["split"] == "train"])
say("classifier.evaluated", {"evaluated": model.get("step"), "evaluated_data": model.get("data_version") or 0,
                             "loss": round(loss, 6), "train_wrong": count["train"][0], "train_total": count["train"][1],
                             "test_wrong": count["test"][0], "test_total": count["test"][1]})
