#!/usr/bin/env python3
"""Score one child on the training flowers: its loss (mean negative log-probability of the true species) and how
many it gets wrong. It does not compare it with its parent: the child's `better` field does, in ergostat.

stdin: the child item. It reads the training flowers from ergostat. stdout: child.scored about it (with its name,
the child materialization's key).
"""
from iris_data import fitness, flowers, moved, read_input, say, weights_of

child = read_input()["item"]["fields"]
train = flowers("train")
loss, wrong = fitness(weights_of(child), train)
say("child.scored", {"child": child["child"], "loss": round(loss, 6), "train_wrong": wrong, "train_total": len(train)})
moved("children-scoring", 1)
