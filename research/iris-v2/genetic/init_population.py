#!/usr/bin/env python3
"""Found the population: --size random genomes (each weight drawn from a normal with sd --spread), the first
generation. The knobs are the model's parameters (population, mutation-rate, founder-spread), given on the command
line as ${param.NAME}; sigma is the setting goal diverse adapts (${sigma}).

It takes the model at new: made by ingest's first data change, so there are flowers to score the founders on.
stdin: the model item. stdout: individual.born per founder, generation.opened, classifier.created; the births.
"""
import argparse
import random

from iris_data import moved, read_input, say

ap = argparse.ArgumentParser()
ap.add_argument("--size", type=int, required=True)
ap.add_argument("--rate", type=float, required=True)
ap.add_argument("--sigma", type=float, required=True)
ap.add_argument("--spread", type=float, required=True)
a = ap.parse_args()
data = int(read_input()["item"]["fields"].get("data_version") or 0)

for k in range(1, a.size + 1):
    say("individual.born", {"gen": 1, "born": 1, "origin": "founder", "data": data,
                            "genome": [round(random.gauss(0, a.spread), 4) for _ in range(15)]},
        item=f"individual/g1-{k}")
say("generation.opened", {"gen": 1, "size": a.size, "sigma": a.sigma, "rate": a.rate}, item="generation/g1")
say("classifier.created", {"created": True, "bred": 1, "adopted": 0, "size": a.size, "rate": a.rate})
moved("foundings", a.size)
