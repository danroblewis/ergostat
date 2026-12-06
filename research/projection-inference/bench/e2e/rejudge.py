"""Re-judge the structure finder's models offline (insight wave2-4's ``offline.py``): the models ``fast.py --dump``
pickled before drafting, each judged again by a judge function under test, and counted at claim level against each
case's truth (``parts.claim_counts``): true loops kept, decoys kept, other false loops kept. A change to how loops are
judged (a null, a closure test, a threshold) is measured here in minutes over every case, seed and decoy stream,
without replaying the search.

    uv run python rejudge.py DUMP_DIR [--judge MODULE:FUNC ...] [--streams DIR] [--json]

``FUNC(model) -> None`` removes from ``model["loops"]`` the loops it rejects (``none``: keeps every one, the
baseline). Each dump is ``DUMP_DIR/<case spec>.pk``; its truth is ``STREAMS/<case spec>.truth.json``."""

from __future__ import annotations

import argparse
import copy
import importlib
import json
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _d in (str(HERE.parents[3]), str(HERE.parent), str(HERE)):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import fast  # noqa: E402
import parts as pg  # noqa: E402


def judge_fn(spec: str):
    if spec in ("none", ""):
        return lambda m: None
    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def rejudge(dump_dir: Path, judges: list[str], streams: Path = fast.STREAMS) -> list[dict]:
    out = []
    for f in sorted(Path(dump_dir).glob("*.pk")):
        spec = f.stem
        m0 = pickle.loads(f.read_bytes())
        truth = fast.load_truth(streams / f"{spec}.truth.json")
        row = {"case": spec, "arms": {}}
        for j in judges:
            m = dict(m0)
            m["loops"] = copy.deepcopy(m0.get("loops") or {})
            judge_fn(j)(m)
            row["arms"][j] = pg.claim_counts(fast.claims_of(m), truth, float(truth.get("time_scale") or 1.0))
        out.append(row)
    return out


def table(rows: list[dict]) -> str:
    """Each arm's totals over the dumps: true loops found (of the true ones), claims kept true, on a decoy, other."""
    arms = list(rows[0]["arms"]) if rows else []
    lines = ["arm                       runs  true loops found   true kept  decoy kept  other kept  clP"]
    for a in arms:
        cs = [r["arms"][a] for r in rows]
        found = sum(len(c["found"]) for c in cs)
        tl = sum(c["true_loops"] for c in cs)
        t, d, o = (sum(c[k] for c in cs) for k in ("true", "decoy", "other"))
        p = t / (t + d + o) if (t + d + o) else None
        lines.append(f"{a[:24]:24}  {len(cs):5}  {found:6} / {tl:<6}  {t:10}  {d:10}  {o:10}  "
                     f"{'-' if p is None else f'{p:.2f}'}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dump_dir", type=Path)
    ap.add_argument("--judge", action="append", default=None, help="MODULE:FUNC (repeat; none: the baseline)")
    ap.add_argument("--streams", type=Path, default=fast.STREAMS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    judges = ["none"] + [j for j in (a.judge or []) if j != "none"]
    rows = rejudge(a.dump_dir, judges, a.streams)
    print(json.dumps(rows, indent=1, default=str) if a.json else table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
