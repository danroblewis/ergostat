#!/usr/bin/env python3
"""Classify every flower with the model's weights: after it adopted a champion (the adopt block, an emit block,
copied the champion onto it) or after its data changed.

stdin: the model item. It reads the dataset. stdout: flower.scored per flower (wrong, else unsure below 0.9 on its
species, else confident), classifier.evaluated (the generation and data version it was of, wrong and total per split),
and the new flowers by the band they first went to.
"""
from iris_data import SPECIES, flowers, moved, probabilities, read_input, say

model = read_input()["item"]["fields"]
w = model["weights"]
count = {"train": [0, 0], "test": [0, 0]}                 # [wrong, all]
first = {"wrong": 0, "unsure": 0, "confident": 0}         # new flowers, by the band they first go to
for f in flowers():
    ps = probabilities(w, f["x"])
    p, guess = ps[f["y"]], ps.index(max(ps))
    confidence = "wrong" if guess != f["y"] else "unsure" if p < 0.9 else "confident"
    count[f["split"]][0] += confidence == "wrong"
    count[f["split"]][1] += 1
    first[confidence] += f["state"] == "new"
    say("flower.scored", {"p": round(p, 4), "guess": SPECIES[guess], "confidence": confidence}, item=f["id"])
say("classifier.evaluated", {"evaluated_gen": model.get("adopted"), "evaluated_data": model.get("data_version") or 0,
                             "train_wrong": count["train"][0], "train_total": count["train"][1],
                             "test_wrong": count["test"][0], "test_total": count["test"][1]})
for band, n in first.items():
    moved(f"flowers-first-{band}", n)
