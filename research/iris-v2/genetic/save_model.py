#!/usr/bin/env python3
"""Publish the model that passed its inspection (the champion of the generation it adopted) as a new version:
models/iris-generation-N.json and model.json (the latest), with what is needed to use it on raw measurements.

stdin: the model item. stdout: version.published about the new version, classifier.published about the model.
"""
import json
import os

from iris_data import FEATURES, MEAN, MODEL, SPECIES, STD, WEIGHTS, moved, read_input, say

model = read_input()["item"]["fields"]
g = model.get("adopted")
scores = {k: model.get(k) for k in ("data_version", "train_wrong", "train_total", "test_wrong", "test_total")}
doc = {"model": MODEL, "generation": g, "species": SPECIES, "features": FEATURES, "mean": MEAN, "std": STD,
       "weights": dict(zip(WEIGHTS, model["weights"])), **scores}
here = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(here, "models"), exist_ok=True)
path = os.path.join("models", f"iris-generation-{g}.json")
for p in (path, "model.json"):
    with open(os.path.join(here, p), "w") as fh:
        json.dump(doc, fh, indent=2)
say("version.published", {"generation": g, "path": path, **scores}, item=f"version/iris-generation-{g}")
say("classifier.published", {"published": g})
moved("versions-publishing", 1)
