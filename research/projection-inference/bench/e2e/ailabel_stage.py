"""AI labelling of the programs' candidates as a dynamics stage of the fast replay (report §5 step 7,
``ergostat/numbers/ailabel.py``): the shapes finder over the record (``dyninfer.shapes``), modelling3's structure finder
(``fast.infer_dynamics``) with the labelling step between the finder and the writer (every controller family and every
reaction not strong enough alone put to ``AILABEL_N`` labellers; what all agree on and a program re-checks drafted;
the rest kept as Inbox questions), then the shapes' drafts written, the reactions the labellers agreed on with them.

    uv run python fast.py table --seeds 1,2,3 --dynamics ailabel_stage:dyn farm dyn-workqueue ...
    AILABEL_MODEL=sonnet AILABEL_N=3 ...                 # the labellers' model and how many (default opus, 3)
    AILABEL_KEEP=DIR                                     # each case's answers kept by its candidates' signature,
                                                         # reused on a rerun (no new calls): AILABEL_KEEP=... again

``ailabel_stage:base`` is the same stage with no labelling (the program pipeline: modelling3 + shapes), the
before arm. The cost of each run is in its grade.json (``info.ailabel.cost``) and the table's ``usd`` column
(``ailabel_stage.py cost DIR``)."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
for _d in (str(REPO), str(HERE)):
    if _d not in sys.path:
        sys.path.insert(0, _d)


def _kept(mdir: Path) -> tuple[dict | None, Path | None]:
    d = os.environ.get("AILABEL_KEEP")
    if not d:
        return None, None
    f = Path(d) / f"{Path(mdir).name}.json"
    return (json.loads(f.read_text()) if f.exists() else {}), f


def dyn(events: list[dict], mdir, work: float = 6000.0, declared=(), label: bool = True) -> dict:
    import fast
    import shapes_stage
    from ergostat.numbers import ailabel as al
    from ergostat.numbers.dyninfer import shapes as sh
    mdir = Path(mdir)
    t = time.perf_counter()
    found = sh.find(events)
    shapes_s = time.perf_counter() - t
    model = os.environ.get("AILABEL_MODEL") or al.MODEL
    n = int(os.environ.get("AILABEL_N") or al.N)
    kept, kf = _kept(mdir)

    def hook(m, evs, spec, info):
        from ergostat.numbers.dyninfer import search
        t0 = time.perf_counter()
        try:
            drafts = (search.proposals(m, spec) or {}).get("dynamics") or []
        except Exception:                                   # noqa: BLE001  (the writer's states unread: none said)
            drafts = []
        lab = al.label(m, drafts, found, n=n, model=model, kept=kept)
        promoted = al.promote(found, (lab.get("accepted") or []))
        info["ailabel"] = {"counts": lab.get("counts"), "cost": lab.get("cost"), "accepted": lab.get("accepted"),
                           "asks": lab.get("asks"), "settled": lab.get("settled"), "checks": lab.get("checks"),
                           "verdicts": lab.get("verdicts"),
                           "promoted": promoted, "rows": len(lab.get("rows") or []),
                           "seconds": round(time.perf_counter() - t0, 1)}
        if kf is not None:
            kf.parent.mkdir(parents=True, exist_ok=True)
            kf.write_text(json.dumps(kept))
    info = fast.infer_dynamics(events, mdir, work=work, declared=declared, hook=hook if label else None,
                                shapes=False)
    info = shapes_stage.write(events, mdir, info, found)
    info["shapes_s"] = round(info.get("shapes_s", 0.0) + shapes_s, 2)
    return info


def base(events: list[dict], mdir, work: float = 6000.0, declared=()) -> dict:
    return dyn(events, mdir, work, declared, label=False)


def cost(root: Path) -> None:
    """Each run's labelling cost and counts under ``root`` (a ``fast.py table --out`` folder)."""
    tot = calls = 0.0
    for g in sorted(Path(root).glob("*/grade.json")):
        r = json.loads(g.read_text())
        a = (r.get("info") or {}).get("ailabel") or {}
        c = a.get("cost") or {}
        tot += float(c.get("usd") or 0.0)
        calls += float(c.get("calls") or 0)
        print(f"{r['case']:28s} ${float(c.get('usd') or 0):.3f} {c.get('calls', 0)} calls {c.get('seconds', 0)} s  "
              f"{json.dumps(a.get('counts'))}")
    print(f"total ${tot:.2f}, {calls:.0f} calls")


def accuracy(root: Path) -> None:
    """The labellers' own sign, lag and setpoint on each true loop the run drafted (matched by the grader), beside the
    program's: what the labels would score were they used in place of the program's numbers."""
    import fast
    import parts as pg
    rows = {"sign": [[], []], "lag": [[], []], "setpoint": [[], []]}
    for g in sorted(Path(root).glob("*/grade.json")):
        r = json.loads(g.read_text())
        says = json.loads((g.parent / "says.json").read_text()) if (g.parent / "says.json").exists() else {}
        truth = fast.load_truth(fast.STREAMS / f"{r['case']}.truth.json")
        ts = float(truth.get("time_scale") or 1.0)
        ver = {v.get("decides"): v for v in ((r.get("info") or {}).get("ailabel") or {}).get("verdicts") or []
               if v.get("verdict") == "unanimous" and v.get("loops")}
        for tl, x in (((r.get("detail") or {}).get("loops") or {}).get("per") or {}).items():
            y = truth["loops"][tl]
            dec = (says.get(x["block"]) or {}).get("decides")
            v = ver.get(dec)
            if v is None:
                continue
            L = v["loops"][0] if len(v["loops"]) == 1 else None
            if L is None:
                continue
            if y.get("sign") is not None and x.get("sign") is not None:
                rows["sign"][0].append(float(x["sign"]))
                rows["sign"][1].append(1.0 if L["sign"] == y["sign"] else 0.0)
            if x.get("lag") is not None:
                rows["lag"][0].append(float(x["lag"]))
                rows["lag"][1].append(float(pg.lag_grade(L["lag_s"], y, ts) or 0.0) if L.get("lag_s") else 0.0)
            spt = y.get("setpoint")
            if isinstance(spt, (int, float)) and x.get("setpoint") is not None:
                rows["setpoint"][0].append(float(x["setpoint"]))
                sp = L.get("setpoint")
                rows["setpoint"][1].append(0.0 if sp is None else max(0.0, 1 - abs(sp - spt) / max(1e-9, abs(spt))))
    for k, (a, b) in rows.items():
        if a:
            print(f"{k:9s} on {len(a)} found loops: as drafted {sum(a) / len(a):.2f}, the labellers' {sum(b) / len(b):.2f}")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "cost":
        cost(Path(sys.argv[2]))
    elif len(sys.argv) > 2 and sys.argv[1] == "accuracy":
        accuracy(Path(sys.argv[2]))
