#!/usr/bin/env python3
"""Classify every flower with the current model, and say the model's energy: the negative log-likelihood of the
training flowers' species (what annealing lowers).

stdin: the model item. It reads the flowers from ergostat.
stdout: flower.scored about each flower (the probability the model gives its true species, its guess, and wrong /
unsure (p < 0.9) / confident), then classifier.evaluated about the model: the move and data version this was of,
its loss, and how many flowers of each split it got wrong.
"""
import math

from iris_data import SPECIES, flowers, probabilities, read_input, say, weights_of

model = read_input()["item"]["fields"]
w = weights_of(model)
count = {"train": [0, 0], "test": [0, 0]}                 # [wrong, all]
loss = 0.0
for f in flowers():
    ps = probabilities(w, f["x"])
    p = ps[f["y"]]
    confidence = "wrong" if max(ps) > p else "unsure" if p < 0.9 else "confident"
    count[f["split"]][0] += confidence == "wrong"
    count[f["split"]][1] += 1
    if f["split"] == "train":
        loss -= math.log(max(p, 1e-12))
    say("flower.scored", {"p": round(p, 4), "guess": SPECIES[ps.index(max(ps))], "confidence": confidence},
        item=f["id"])
say("classifier.evaluated", {"evaluated": model.get("moves") or 0, "evaluated_data": model.get("data_version") or 0,
                             "loss": round(loss, 4),
                             "train_wrong": count["train"][0], "train_total": count["train"][1],
                             "test_wrong": count["test"][0], "test_total": count["test"][1]})
