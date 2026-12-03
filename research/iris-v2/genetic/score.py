#!/usr/bin/env python3
"""Score one individual on the training flowers: its mean clipped log-probability of each flower's species (the
loss is its negative; each flower's say is floored at log 0.05) and how many it misclassifies. It ranks nothing:
ergostat takes the scored individuals best first. It says the genome again so its generation folds the population's
spread (fold: variance per weight).

stdin: the individual. It reads the training flowers. stdout: individual.scored, and the one it scored.
"""
from iris_data import flowers, judge, moved, read_input, say

ind = read_input()["item"]["fields"]
train = flowers("train")
got = [judge(ind["genome"], f) for f in train]
say("individual.scored", {"gen": ind["gen"], "loss": round(-sum(lp for lp, _ in got) / len(train), 5),
                          "wrong": sum(w for _, w in got), "flowers": len(train), "genome": ind["genome"]})
moved("scoring", 1)
