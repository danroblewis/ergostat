"""The answer key for the dev record: the materializations ergostat itself folds it into (its built-in ones and the factory
model's own), read from ergostat's compiled model, never written by hand. Run with ergostat importable:

    uv run python research/materialization-inference/truth_dev.py MODEL.yaml OUT.json

Each materialization: its id glob (the item's prefix: `ergostat.model-change/*`), its states, the event type that moves an
item to each state (`on`), its finished states and its shown fields. Read only to score (score.py), after inferring.
"""

import json
import sys
from pathlib import Path

from ergostat import model


def main():
    m = model.load_main(Path(sys.argv[1]))
    out = {}
    for name, k in m.spec.items.items():
        out[name] = {"id": k.id, "states": list(k.states), "on": dict(k.on), "finished": list(k.finished),
                     "show": list(k.show), "fold": dict(k.fold)}
    Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
    print(len(out), "materializations:", ", ".join(sorted(out)))


if __name__ == "__main__":
    main()
