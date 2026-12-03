#!/usr/bin/env python3
"""Publish the model that passed its inspection as a new version: models/iris-move-N.json (N: the moves
accepted) and model.json (the latest), with what is needed to use it on raw measurements (the species, the input scaling, the weights by name).

stdin: the model item. stdout: version.published about the new version, classifier.published about the model.
"""
import json
import os

from iris_data import FEATURES, MEAN, MODEL, SPECIES, STD, WEIGHTS, moved, read_input, say, weights_of

model = read_input()["item"]["fields"]
step = model.get("moves")
doc = {"model": MODEL, "step": step, "data_version": model.get("data_version"), "species": SPECIES,
       "features": FEATURES, "mean": MEAN, "std": STD, "weights": dict(zip(WEIGHTS, weights_of(model))),
       "train_wrong": model.get("train_wrong"), "train_total": model.get("train_total"),
       "test_wrong": model.get("test_wrong"), "test_total": model.get("test_total")}
here = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(here, "models"), exist_ok=True)
path = os.path.join("models", f"iris-move-{step}.json")
for p in (path, "model.json"):
    with open(os.path.join(here, p), "w") as fh:
        json.dump(doc, fh, indent=2)
say("version.published", {"step": step, "path": path, "data_version": model.get("data_version"),
                          "train_wrong": model.get("train_wrong"), "train_total": model.get("train_total"),
                          "test_wrong": model.get("test_wrong"), "test_total": model.get("test_total")},
    item=f"version/iris-move-{step}")
say("classifier.published", {"published": step})
moved("versions-publishing", 1)
