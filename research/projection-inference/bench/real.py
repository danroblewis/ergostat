"""The real datasets of the benchmark, in its format (``events.jsonl``, ``truth.jsonl``, ``key.json``; see gen.py),
made with the spike's own data makers and answer keys (research/projection-inference/):

- ``aws``: every examples/aws-sim simulator in batch mode (``make_aws_data.py``: seed, days), the key the simulators'
  own checker (``score.aws_truth``: each event's object kind, id and state; each kind's final states). It has no key
  paths: key correctness is scored by grouping only.
- ``dev``: an ergostat record (by default the factory project's own, ``~/.ergostat/ergostat-factory-*/``), the key the
  projections ergostat itself folds it into (``truth_dev.py`` over a compiled model, then ``score.dev_truth``: each
  event's projection by its ``item``). It is never committed: it is the owner's record.

    python3 real.py aws OUT_DIR [--seed 6] [--days 4]
    python3 real.py dev OUT_DIR [--record EVENTS.jsonl] [--model ergostat.yaml]
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPIKE = HERE.parent
REPO = HERE.parents[2]
sys.path.insert(0, str(SPIKE))


def _spike_score():
    import score       # the spike's scorer (its answer keys), importing its flat and infer: standard library
    return score


def _write(out: Path, truth: list, ids: list, key: dict) -> int:
    with open(out / "truth.jsonl", "w") as fh:
        for eid, t in zip(ids, truth):
            fh.write(json.dumps({"id": eid, "of": [list(t)] if t else []}) + "\n")
    (out / "key.json").write_text(json.dumps(key, indent=1))
    return len(ids)


def _ids(path: Path) -> list:
    with open(path) as fh:
        return [json.loads(line)["id"] for line in fh]


def make_aws(out: Path, seed: int = 6, days: float = 4) -> int:
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw"
    subprocess.run([sys.executable, str(SPIKE / "make_aws_data.py"), str(raw), "--seed", str(seed), "--days", str(days)],
                   check=True, capture_output=True)
    shutil.move(str(raw / "events.jsonl"), str(out / "events.jsonl"))
    shutil.rmtree(raw, ignore_errors=True)
    truth, end = _spike_score().aws_truth(str(out / "events.jsonl"))
    states: dict = {}
    for t in truth:
        if t:
            states.setdefault(t[0], set()).add(str(t[2]))
    key = {"types": {k: {"keys": {}, "states": sorted(v), "start": [], "finished": sorted(end.get(k, ())),
                         "attributes": [], "note": "examples/aws-sim/check_streams.py's own fold"}
                     for k, v in states.items()},
           "non_objects": {"*": "readings (metric streams) and what the checker does not fold"}}
    return _write(out, [(t[0], str(t[1]), str(t[2]).lower()) if t else None for t in truth],
                  _ids(out / "events.jsonl"), key)


def default_record() -> str | None:
    got = [p for p in glob.glob(os.path.expanduser("~/.ergostat/ergostat-factory-*/events/head.jsonl"))
           if os.path.getsize(p) > 0]
    return max(got, key=os.path.getsize) if got else None      # the largest: the spike's (30,209 events)


def make_dev(out: Path, record: str | None = None, model: str | None = None) -> int:
    record = record or default_record()
    if not record or not Path(record).exists():
        raise SystemExit("dev: no record (give --record EVENTS.jsonl: an ergostat project's events/head.jsonl)")
    out.mkdir(parents=True, exist_ok=True)
    with open(record) as src, open(out / "events.jsonl", "w") as dst:
        for line in src:
            if line.strip():
                dst.write(line if line.endswith("\n") else line + "\n")
    kinds = out / "kinds.json"
    cmd = [str(SPIKE / "truth_dev.py"), model or str(REPO / "ergostat.yaml"), str(kinds)]
    if importlib.util.find_spec("ergostat") is not None:
        subprocess.run([sys.executable, *cmd], check=True, capture_output=True, cwd=REPO)
    else:
        subprocess.run(["uv", "run", "--project", str(REPO), "python", *cmd], check=True, capture_output=True, cwd=REPO)
    truth, end, fields = _spike_score().dev_truth(str(out / "events.jsonl"), str(kinds))
    kk = json.loads(kinds.read_text())
    seen = {t[0] for t in truth if t}
    key = {"types": {k: {"keys": {}, "states": kk[k]["states"], "start": kk[k]["states"][:1], "finished": sorted(end[k]),
                         "attributes": sorted(fields.get(k, ())), "note": "ergostat's own projection, by item"}
                     for k in seen},
           "non_objects": {"*": "ergostat's events no projection of the model folds"}}
    return _write(out, [(t[0], str(t[1]), str(t[2]).lower()) if t else None for t in truth],
                  _ids(out / "events.jsonl"), key)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["aws", "dev"])
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--days", type=float, default=4)
    ap.add_argument("--record")
    ap.add_argument("--model")
    a = ap.parse_args()
    n = make_aws(Path(a.out), a.seed, a.days) if a.set == "aws" else make_dev(Path(a.out), a.record, a.model)
    print(f"{a.set}: {n} events -> {a.out}")


if __name__ == "__main__":
    main()
