"""Two labellers' agreement on the independent sets' dev halves: the writer's labels (data/indep*/c|k*.json) against a
second labeller's, who saw the same texts, items, queues and actions but not the labels (data/relabel/out-*.json).
The second scored as if it were a linker against the first: P, R and F1 over (text, item) pairs, either's unsure
items neither a hit nor a miss. What no linker can be expected to pass on those texts.

    python3 agree.py"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pairs(first: dict, second: dict) -> tuple[int, int, int]:
    tp = fp = fn = 0
    for t1, t2 in zip(first["turns"], second["turns"]):
        units = [(set(t1.get("operator_refs") or ()), set(t1.get("operator_unsure") or ()),
                  set(t2.get("operator_refs") or ()), set(t2.get("operator_unsure") or ()))] if t1.get("operator") else []
        units += [(set(s1.get("refs") or ()), set(s1.get("unsure") or ()), set(s2.get("refs") or ()),
                   set(s2.get("unsure") or ())) for s1, s2 in zip(t1["steps"], t2["steps"])]
        for a, au, b, bu in units:
            skip = au | bu
            a, b = a - skip, b - skip
            tp += len(a & b)
            fp += len(b - a)
            fn += len(a - b)
    return tp, fp, fn


def main() -> None:
    rows = {}
    for out in sorted((HERE / "data" / "relabel").glob("out-*.json")):
        name = out.name.removeprefix("out-")
        folder = "indep" if name.startswith("c") else "indep2"
        got = pairs(json.loads((HERE / "data" / folder / name).read_text()), json.loads(out.read_text()))
        key = "independent" if folder == "indep" else "independent coding"
        rows[key] = tuple(x + y for x, y in zip(rows.get(key, (0, 0, 0)), got))
    for key, (tp, fp, fn) in rows.items():
        p, r = tp / (tp + fp), tp / (tp + fn)
        print(f"{key:20} second labeller against the first: P {p:.2f} R {r:.2f} F1 {2 * p * r / (p + r):.2f} "
              f"(tp {tp} fp {fp} fn {fn})")


if __name__ == "__main__":
    main()
