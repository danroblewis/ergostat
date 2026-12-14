"""What every program here shares: the classifier run forward, its fitness, reading items out of ergostat, and
saying events.

The dataset is not in this file. It is the `flower` materialization's items, each added by ingest.py from a CSV dropped in
incoming/. The population is not here either: it is the `individual` materialization's items, each one genome (the
classifier's 15 weights, a list).

The classifier: a softmax over the 3 species, from 15 weights (for each species, one weight per standardised
measurement, then the 3 biases). Nothing in this folder differentiates it: the genetic algorithm only breeds genomes,
scores them, and lets ergostat rank them.

v2: items are read with $ERGOSTAT_READ (the engine's socket, milliseconds), which reads every event recorded before
the run began (ERGOSTAT_SEQ), so the web-API workaround and the wait for the listing to catch up are gone.
"""

import json
import math
import os
import shlex
import subprocess
import sys

MODEL = "model/iris"              # the population's controller: its champion and generation count
SPECIES = ["setosa", "versicolor", "virginica"]
FEATURES = ["sepal_length", "sepal_width", "petal_length", "petal_width"]
WEIGHTS = [f"w_{s}_{f}" for s in SPECIES for f in FEATURES] + [f"b_{s}" for s in SPECIES]

# The input scaling, fixed once (the original 150 flowers' means and standard deviations, cm), so new flowers never
# change what an old weight means.
MEAN = [5.8433, 3.0573, 3.758, 1.1993]
STD = [0.8253, 0.4344, 1.7594, 0.7597]

# The fitness's floor on each flower's log-probability: a flower the genome gives under 5% to its species counts as
# 5%, so a few flowers it cannot learn (mislabelled ones) cannot outweigh the rest.
CLIP = math.log(0.05)


def probabilities(w, x):
    z = [(v - m) / s for v, m, s in zip(x, MEAN, STD)]
    scores = [sum(w[k * 4 + j] * z[j] for j in range(4)) + w[12 + k] for k in range(3)]
    top = max(scores)
    e = [math.exp(s - top) for s in scores]
    return [v / sum(e) for v in e]


def judge(w, f):
    """One flower under genome w: (the clipped log-probability of its species, whether it is misclassified)."""
    ps = probabilities(w, f["x"])
    return max(math.log(max(ps[f["y"]], 1e-12)), CLIP), ps.index(max(ps)) != f["y"]


def items(materialization: str, state: str | None = None) -> list[dict]:
    """Every item of a materialization (in one state, if asked), as ergostat has folded them: [{id, state, fields}]."""
    if os.environ.get("ERGOSTAT_READ"):
        cmd = shlex.split(os.environ["ERGOSTAT_READ"]) + ["items", "--materialization", materialization, "--all"]
        if state:
            cmd += ["--state", state]
        got = json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)
        return got if isinstance(got, list) else got.get("items", [])
    cmd = shlex.split(os.environ.get("ERGOSTAT_CMD", "ergostat"))
    cmd += ["item", "--materialization", materialization, "--json", "-n", "1000000", "--since", "100y"]
    if state:
        cmd += ["--state", state]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout).get("items", [])


def flowers(split: str | None = None) -> list[dict]:
    """The dataset: each flower's id, measurements (cm), species index, split and state; only one split's when asked."""
    out = []
    for it in items("flower"):
        f = it["fields"]
        if f.get("species") not in SPECIES or (split and f.get("split") != split):
            continue
        out.append({"id": it["id"], "x": [float(f[k]) for k in FEATURES], "y": SPECIES.index(f["species"]),
                    "split": f.get("split"), "state": it["state"]})
    return out


def read_input() -> dict:
    """What ergostat hands a run on standard input."""
    return json.load(sys.stdin)


def say(event: str, data: dict, item: str | None = None) -> None:
    """One event line on standard output (no item: about the item this run holds)."""
    line = {"event": event, "data": data}
    if item:
        line["item"] = item
    print(json.dumps(line), flush=True)


def moved(flow: str, n: float) -> None:
    """Say how much this run moved along a flow, so ergostat reads its stocks again at once."""
    print(json.dumps({"out": f"flow.{flow}", "moved": n}), flush=True)
