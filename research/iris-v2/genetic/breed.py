#!/usr/bin/env python3
"""Breed the next generation from the ranked one. It ranks and selects nothing: ergostat ranked the generation and
each individual's state says what its rank made it. Here only the chance: each child has two different parents
drawn at random from the elite and parent states, takes each weight from one or the other (uniform crossover), and
each weight is mutated with probability `rate` by a normal of sd --sigma (the setting goal diverse adapts, given as
${sigma} on the command line).

The elites survive into the next generation (to be scored again, on the data as it is now); the others retire.

stdin: the model item. It reads the population (the individuals of the ranked generation). stdout: individual.survived
per elite, individual.retired per other, individual.born per child, generation.opened, classifier.bred; the births.
"""
import argparse
import random

from iris_data import items, moved, read_input, say

ap = argparse.ArgumentParser()
ap.add_argument("--sigma", type=float, required=True)
sigma = ap.parse_args().sigma
model = read_input()["item"]["fields"]
g = int(model["adopted"])
rate, size = float(model["rate"]), int(model["size"])
ranked = [it for st in ("elite", "parent", "culled") for it in items("individual", st) if it["fields"].get("gen") == g]
elites = [it for it in ranked if it["state"] == "elite"]
parents = [it["fields"]["genome"] for it in ranked if it["state"] in ("elite", "parent")]
for it in ranked:
    if it["state"] == "elite":
        say("individual.survived", {"gen": g + 1, "data": model.get("data_version") or 0}, item=it["id"])
    else:
        say("individual.retired", {"retired": True, "died": g}, item=it["id"])
for k in range(len(elites) + 1, size + 1):
    a, b = random.sample(parents, 2)
    child = [x if random.random() < 0.5 else y for x, y in zip(a, b)]
    child = [round(c + random.gauss(0, sigma), 4) if random.random() < rate else c for c in child]
    say("individual.born", {"gen": g + 1, "born": g + 1, "origin": "child", "data": model.get("data_version") or 0,
                            "sigma": round(sigma, 5), "genome": child}, item=f"individual/g{g + 1}-{k}")
say("generation.opened", {"gen": g + 1, "size": size, "sigma": round(sigma, 5), "rate": rate}, item=f"generation/g{g + 1}")
say("classifier.bred", {"bred": g + 1})
moved("births", size - len(elites))
