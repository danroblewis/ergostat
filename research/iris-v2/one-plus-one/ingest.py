#!/usr/bin/env python3
"""Add the flowers in each CSV dropped in incoming/ to the dataset, then move the file to incoming/done/.

A CSV has the columns sepal_length, sepal_width, petal_length, petal_width (cm), species, and optionally split
(train or test; train when left out). Row N of FILE.csv becomes the flower FILE-N.

stdin: ignored. stdout: a flower.added event about each new flower (it starts as new: not classified yet), then
classifier.data-changed about the model (its data grew by that many flowers, so it must be evaluated again), and the
files it took in.
"""
import csv
import glob
import os

from iris_data import FEATURES, MODEL, SPECIES, moved, say

here = os.path.dirname(os.path.abspath(__file__))
done = os.path.join(here, "incoming", "done")
os.makedirs(done, exist_ok=True)
files = sorted(glob.glob(os.path.join(here, "incoming", "*.csv")))
for path in files:
    stem = os.path.splitext(os.path.basename(path))[0]
    added = 0
    with open(path, newline="") as fh:
        for n, row in enumerate(csv.DictReader(fh), start=1):
            if row.get("species") not in SPECIES:
                continue
            name = f"{stem}-{n}"
            say("flower.added", {"flower": name, **{k: float(row[k]) for k in FEATURES}, "species": row["species"],
                                 "split": row.get("split") or "train", "source": os.path.basename(path)},
                item=f"flower/{name}")
            added += 1
    say("classifier.data-changed", {"data_version": added, "source": os.path.basename(path)}, item=MODEL)
    os.replace(path, os.path.join(done, os.path.basename(path)))
moved("files-ingested", len(files))
