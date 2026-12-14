"""The materialization-inference benchmark: make the datasets, run a method on a suite, both with names and name-blind, on
the whole record and on a time split, and print one summary table. See README.md.

    python3 bench.py make     --suite tuning|heldout|all|dyn-tuning|dyn-heldout [--size small|medium|large]
    uv run python bench.py run --suite tuning|heldout|all [--size small] [--method modelling2|blob|MODULE:FUNC]
                               [--only NAME,...] [--conditions names,blind] [--splits all,time] [--out FILE.json]
                               [--markdown]
    python3 bench.py selfcheck [--size small]       the scorer against the answer key itself (all 1.0) and a floor
    python3 bench.py list      [--size small]       the datasets of each suite

The dev dataset is the owner's real record (under ~/.ergostat). No suite holds it: it is built or read only when asked
for by its exact name with the explicit flag, `--only dev --allow-dev`.

Datasets are made once into --data (default: bench/data, ignored by git) and reused.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import blind as bl  # noqa: E402
import dyngen  # noqa: E402
import gen  # noqa: E402
import scorer  # noqa: E402

SIZES = {"small": {"syn": 5_000, "mix": 20_000, "aws_days": 1},
         "medium": {"syn": 50_000, "mix": 200_000, "aws_days": 4},
         "large": {"syn": 200_000, "mix": 1_000_000, "aws_days": 8}}
CUT = 0.6                     # the time split: infer on the first 60% of the record, score on the rest
CASES = [*gen.CASES, "mix"]
# tuning: tune a method on these, freely. heldout: score on these only, never look at them while tuning: other seeds of
# the same generators and another seed of aws-sim
SUITES = {"tuning": [("syn", c, 101) for c in CASES] + [("aws", "aws", 6)],
          "heldout": [("syn", c, 202) for c in CASES] + [("aws", "aws", 11)],
          # the dynamics datasets (dyngen.py): materializations scored as above, and stocks, flows, loops and cascades by
          # dynscore.py (compare.py's dynamics columns, dynbench.py). In neither suite above, so their tables stay as
          # they were: asked for by name (--suite dyn-tuning)
          "dyn-tuning": [("dyn", c, seed) for seed in (101, 102, 103) for c in dyngen.CASES],
          "dyn-heldout": [("dyn", c, seed) for seed in (202, 203, 204) for c in dyngen.CASES]}
# the dev record is the owner's real record (~/.ergostat): in no suite, built or read only by its exact name, `--only
# dev`, with the explicit flag `--allow-dev`
DEV = ("dev", "dev", 0)
KINDS = ("syn", "aws", "dev", "dyn")


def wants_dev(only: str | None, allow_dev: bool) -> bool:
    """Whether the dev dataset is asked for: its exact name in --only and --allow-dev. Its name without the flag is an
    error, never a silent skip or a fallback."""
    named = "dev" in (only.split(",") if only else [])
    if named and not allow_dev:
        raise SystemExit("dev is the owner's real record (~/.ergostat): ask for it with --only dev --allow-dev")
    return named and allow_dev


def datasets(suite: str, dev: bool = False) -> list:
    if suite not in (*SUITES, "all"):
        raise SystemExit(f"unknown suite {suite!r}")
    got = SUITES["tuning"] + SUITES["heldout"] if suite == "all" else list(SUITES[suite])
    return got + [DEV] if dev else got


def ds_name(kind: str, case: str, seed: int) -> str:
    return "dev" if kind == "dev" else f"{case}-{seed}"


def ds_dir(data: Path, size: str, kind: str, case: str, seed: int) -> Path:
    if kind not in KINDS:
        raise ValueError(f"unknown dataset kind {kind!r} (one of {', '.join(KINDS)})")
    return data / ("dev" if kind == "dev" else size) / ds_name(kind, case, seed)


def make_one(data: Path, size: str, kind: str, case: str, seed: int, record: str | None = None,
             allow_dev: bool = False) -> Path:
    """Make one dataset (or find it made). The dev dataset, the owner's real record, only with allow_dev; an unknown
    kind is an error."""
    if kind == "dev" and not allow_dev:
        raise ValueError("the dev dataset is the owner's real record: built or read only with allow_dev")
    d = ds_dir(data, size, kind, case, seed)
    if (d / "key.json").exists():
        return d
    t0 = time.perf_counter()
    if kind == "syn":
        n = SIZES[size]["mix" if case == "mix" else "syn"]
        recs, key = gen.make(case, seed, n)
        got = gen.write(recs, key, d, seed)
    elif kind == "dyn":
        got = dyngen.write(case, seed, d, SIZES[size]["syn"])
    elif kind == "aws":
        import real
        got = real.make_aws(d, seed, SIZES[size]["aws_days"])
    elif kind == "dev":
        import real
        got = real.make_dev(d, record, allow=True)
    else:
        raise ValueError(f"unknown dataset kind {kind!r}")
    print(f"made {d} ({got} events, {time.perf_counter() - t0:.0f}s)", file=sys.stderr)
    return d


def load(d: Path):
    with open(d / "events.jsonl") as fh:
        events = [json.loads(line) for line in fh if line.strip()]
    with open(d / "truth.jsonl") as fh:
        truth = {}
        for line in fh:
            r = json.loads(line)
            truth[r["id"]] = r["of"]
    return events, truth, json.loads((d / "key.json").read_text())


def method_of(name: str):
    if ":" in name:
        mod, fn = name.split(":", 1)
        return getattr(importlib.import_module(mod), fn)
    import methods
    return methods.METHODS[name]


def oracle_for(truth: dict, key: dict):
    """The answer key as a method's output: what the scorer gives a perfect method."""
    def method(events, apply_to=None):
        out: dict = {}
        for e in apply_to if apply_to is not None else events:
            for t, o, s in truth.get(e["id"], []):
                out.setdefault(t, {}).setdefault(e["id"], {})[str(o)] = s
        return [{"name": t, "members": m, "finished": key["types"].get(t, {}).get("finished", [])} for t, m in out.items()]
    return method


def run(a, method_name: str | None = None, oracle: bool = False) -> list:
    data = Path(a.data)
    conds = a.conditions.split(",")
    splits = a.splits.split(",")
    rows, details = [], []
    only = set(a.only.split(",")) if a.only else None
    for kind, case, seed in datasets(a.suite, wants_dev(a.only, a.allow_dev)):
        name = ds_name(kind, case, seed)
        if only and name not in only and case not in only:
            continue
        try:
            d = make_one(data, a.size, kind, case, seed, a.record, allow_dev=a.allow_dev)
        except SystemExit as e:
            print(f"skipped {name}: {e}", file=sys.stderr)
            continue
        events, truth, key = load(d)
        for cond in conds:
            if cond == "blind":
                b = bl.Blind(values=not a.keep_types)
                evs, k = [b.event(e) for e in events], b.key(key)
            else:
                evs, k = events, key
            for split in splits:
                if split == "time":
                    cut = int(len(evs) * CUT)
                    train, apply_to = evs[:cut], evs[cut:]
                else:
                    train, apply_to = evs, evs
                scored = {e["id"]: truth[e["id"]] for e in apply_to if e["id"] in truth}
                fn = oracle_for(truth, key) if oracle else method_of(method_name)
                t0 = time.perf_counter()
                kw = {"log": lambda m: print("   " + m, file=sys.stderr)} if method_name == "modelling2" else {}
                got = fn(train, None if split == "all" else apply_to, **kw)
                secs = time.perf_counter() - t0
                res = scorer.score(scored, got, k)
                us = 1e6 * secs / max(1, len(train) + (len(apply_to) if split == "time" else 0))
                r = scorer.row(name, cond, split, res["summary"], us)
                rows.append(r)
                print(scorer.table([r]).splitlines()[1], file=sys.stderr, flush=True)
                details.append({"dataset": name, "condition": cond, "split": split, "seconds": round(secs, 2),
                                "us_per_event": round(us, 1), **res})
    if a.out:
        Path(a.out).write_text(json.dumps({"method": "oracle" if oracle else method_name, "suite": a.suite,
                                           "size": a.size, "results": details}, indent=1, default=str))
    print(scorer.table(rows, markdown=a.markdown))
    if a.detail:
        for x in details:
            print(f"\n{x['dataset']} {x['condition']} {x['split']}")
            for t, v in x["types"].items():
                print(f"  {t:32} {v['events']:7} ev {v['objects']:6} obj  f1 {v['f1']:.2f} R {v['recall']:.2f} "
                      f"P {v['precision']:.2f}  key {'ok' if v.get('key_ok') else 'no'} "
                      f"{v.get('key_complete', 0):.2f}/{v.get('key_pure', 0):.2f}  states "
                      f"{v.get('states_purity', 0):.2f}/{v.get('states_completeness', 0):.2f}  finished "
                      f"{v.get('finished_true')} / {v.get('finished_inferred')}  <- {v['match']}")
            for s in x["spurious"]:
                print(f"  spurious: {s['name']} ({s['events']} events, {s['majority_share']} one type's)")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["make", "run", "selfcheck", "list"])
    ap.add_argument("--suite", default="tuning", choices=["tuning", "heldout", "all", "dyn-tuning", "dyn-heldout"])
    ap.add_argument("--size", default="small", choices=list(SIZES))
    ap.add_argument("--method", default="modelling2")
    ap.add_argument("--only", help="dataset names or cases, comma-separated (single, mix-101, aws, dev)")
    ap.add_argument("--conditions", default="names,blind")
    ap.add_argument("--splits", default="all,time")
    ap.add_argument("--keep-types", action="store_true", help="name-blind: hash field names only, keep type/source")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--allow-dev", action="store_true",
                    help="allow the dev dataset (the owner's real record), and only with --only dev")
    ap.add_argument("--record", help="the dev dataset's record (default: the largest ~/.ergostat/ergostat-factory-*)")
    ap.add_argument("--out")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--detail", action="store_true", help="per true type, and the spurious materializations")
    a = ap.parse_args()
    if a.command == "list":
        for s in SUITES:
            print(s + ": " + ", ".join(ds_name(*x) for x in SUITES[s]))
        print("dev (in no suite; only with --only dev --allow-dev): dev")
    elif a.command == "make":
        only = set(a.only.split(",")) if a.only else None
        for kind, case, seed in datasets(a.suite, wants_dev(a.only, a.allow_dev)):
            if only and ds_name(kind, case, seed) not in only and case not in only:
                continue
            try:
                make_one(Path(a.data), a.size, kind, case, seed, a.record, allow_dev=a.allow_dev)
            except SystemExit as e:
                print(f"skipped {ds_name(kind, case, seed)}: {e}", file=sys.stderr)
    elif a.command == "selfcheck":
        a.suite = "all" if a.suite == "tuning" else a.suite
        rows = run(a, oracle=True)
        bad = [r for r in rows if r[6] != 1.0 or r[7] != 1.0 or r[11] < 0.999 or r[8] != f"{r[4]}/{r[4]}"
               or r[12] != f"{r[4]}/{r[4]}" or r[13].split("/")[0] != r[13].split("/")[1]]
        print(f"\noracle: {len(rows) - len(bad)} of {len(rows)} runs perfect" + (f"; not: {[r[:3] for r in bad]}" if bad else ""))
        a.out = None
        run(a, "blob")
    else:
        run(a, a.method)


if __name__ == "__main__":
    main()
