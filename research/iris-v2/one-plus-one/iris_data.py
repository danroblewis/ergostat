"""What every program here shares: the classifier, run forward only, and reading the dataset out of ergostat.

The dataset is not in this file. It is the `flower` materialization's items, each one flower added by ingest.py from a
CSV dropped in incoming/: its measurements (cm), its species and its split (train or test). A program that needs
the flowers reads them with flowers(), which asks the running engine ($ERGOSTAT_READ: milliseconds, and every event
recorded before the run began), else the command line ($ERGOSTAT_CMD item --materialization flower --json).

The classifier: a softmax over the 3 species, from 15 weights (for each species, one weight per standardised
measurement and a bias). Nothing in this folder differentiates it: it is trained
by mutation and selection.
"""

import json
import math
import os
import shlex
import subprocess
import sys

MODEL = "model/iris"              # the one model: trained, held, and trained again when its data changes
SPECIES = ["setosa", "versicolor", "virginica"]
FEATURES = ["sepal_length", "sepal_width", "petal_length", "petal_width"]
WEIGHTS = [f"w_{s}_{f}" for s in SPECIES for f in FEATURES] + [f"b_{s}" for s in SPECIES]

# The model's input scaling, fixed once (the original 150 flowers' means and standard deviations, cm). Fixed, not
# recomputed from the data: new flowers must not change what an old weight means.
MEAN = [5.8433, 3.0573, 3.758, 1.1993]
STD = [0.8253, 0.4344, 1.7594, 0.7597]


def standardise(x):
    return [(v - m) / s for v, m, s in zip(x, MEAN, STD)]


def probabilities(w, x):
    """The classifier, forward: each species' probability for measurements x (cm), with weights w (a list in
    WEIGHTS' order)."""
    z = standardise(x)
    scores = [sum(w[k * 4 + j] * z[j] for j in range(4)) + w[12 + k] for k in range(3)]
    top = max(scores)
    e = [math.exp(s - top) for s in scores]
    return [v / sum(e) for v in e]


def weights_of(fields: dict):
    """The 15 weights from an item's `weights` field (a list in WEIGHTS' order)."""
    return [float(v) for v in fields.get("weights") or [0.0] * len(WEIGHTS)]


def fitness(w, fl):
    """How the (1+1)-ES compares two models: the mean negative log-probability of the true species over flowers fl
    (no deadband: any change of the weights changes it), and how many of them it puts in another species."""
    loss, wrong = 0.0, 0
    for f in fl:
        ps = probabilities(w, f["x"])
        loss -= math.log(max(ps[f["y"]], 1e-12))
        wrong += max(ps) > ps[f["y"]]
    return loss / max(len(fl), 1), wrong


def items(materialization: str, state: str | None = None) -> list[dict]:
    """Every item of a materialization (optionally in one state), as ergostat has folded them: [{id, state, fields}]."""
    if os.environ.get("ERGOSTAT_READ"):                # the engine's fast read path: milliseconds, every match
        cmd = shlex.split(os.environ["ERGOSTAT_READ"]) + ["items", "--materialization", materialization, "--all"]
        if state:
            cmd += ["--state", state]
        got = json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)
        return got if isinstance(got, list) else got.get("items", [])
    cmd = shlex.split(os.environ.get("ERGOSTAT_CMD", "ergostat"))
    cmd += ["item", "--materialization", materialization, "--json", "-n", "1000000", "--since", "100y"]
    if state:
        cmd += ["--state", state]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return json.loads(out).get("items", [])


def flowers(split: str | None = None) -> list[dict]:
    """The dataset: each flower's id, measurements (cm), species index and split; only one split's when asked."""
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
