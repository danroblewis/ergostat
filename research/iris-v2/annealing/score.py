#!/usr/bin/env python3
"""Score one candidate: run the classifier at its weights (its parent's plus its move) on every training flower,
and say each flower's loss (-ln of the probability it gives the flower's species) and whether it gets it wrong. It
adds nothing up: ergostat sums them into the candidate's loss and wrong.

stdin: the candidate item. It reads the training flowers from ergostat. stdout: candidate.loss per training flower,
then candidate.scored (each with the candidate's name, its materialization's key). It says no flow moved: which flow the
candidate leaves by (accepted or rejected) is ergostat's decision, made after this run.
"""
import math

from iris_data import flowers, probabilities, read_input, say

c = read_input()["item"]["fields"]
w = [a + b for a, b in zip(c["parent_weights"], c["move"])]
train = flowers("train")
for f in train:
    ps = probabilities(w, f["x"])
    p = ps[f["y"]]
    say("candidate.loss", {"candidate": c["candidate"], "flower": f["id"], "loss": round(-math.log(max(p, 1e-12)), 5),
                           "wrong": int(max(ps) > p)})
say("candidate.scored", {"candidate": c["candidate"], "scored": True, "flowers": len(train)})
