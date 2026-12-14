"""The per-object loop shapes as a dynamics stage of the fast replay (``fast.py --dynamics shapes_stage:dyn``):
modelling3's structure finder as it is (``fast.infer_dynamics``), then ``dyninfer.shapes`` over the same record and
``shapedraft``'s drafts written into the model as the change pipeline would write them (a draft that breaks the model
is refused and said). ``shapes_stage:only`` writes the shapes' drafts alone (no structure finder), to see what they add.

    uv run python fast.py table --seeds 1,2,3 --dynamics shapes_stage:dyn aws
    uv run python shapes_stage.py RECORDING.jsonl [OUT.json]     # the shapes found on one record, said"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
for _d in (str(REPO), str(HERE)):
    if _d not in sys.path:
        sys.path.insert(0, _d)


def write(events: list[dict], mdir: Path, info: dict, found: dict | None = None) -> dict:
    """The shapes' drafts written into ``mdir``'s model: ``info`` gains ``written``, ``refused``, ``unexpressed``,
    ``says`` and ``shapes_s``."""
    import yaml

    import fast
    from ergostat import model as mdl
    from ergostat.numbers import improve as imp
    from ergostat.numbers import shapedraft as sd
    from ergostat.numbers import yamledit as ye
    from ergostat.numbers.dyninfer import shapes as sh
    t = time.perf_counter()
    found = sh.find(events) if found is None else found
    props = sd.drafts(found)
    info.setdefault("written", [])
    info.setdefault("refused", [])
    info.setdefault("unexpressed", [])
    info.setdefault("says", {})
    want = {p for d in props["dynamics"] if d.get("raw") for p in d.get("materializations") or []}
    f = mdir / "ergostat.yaml"
    for x in props["materializations"]:
        if x["name"] not in want:
            continue
        doc = yaml.safe_load(f.read_text()) or {}
        pj = doc.setdefault("materializations", {})
        if x["name"] in pj:
            continue
        before = f.read_text()
        pj[x["name"]] = x["yaml"]
        f.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
        errs = fast.problems(mdir)
        if errs:
            f.write_text(before)
            info["refused"].append(f"materialization {x['name']}: {errs[0][:200]}")
        else:
            info["written"].append(f"materialization {x['name']} (shapes)")
    for d in props["dynamics"]:
        if d.get("raw") is None:
            info["unexpressed"].append(f"shapes {d['key']}: {d['unexpressed']}")
            continue
        spec = mdl.load(mdir).spec
        if any(p not in spec.items for p in d.get("materializations") or []):
            info["refused"].append(f"shapes {d['key']}: its materialization was refused")
            continue
        try:
            es = imp.edits(spec, d["raw"]["edit"])
            new = ye.apply_together(es)
            old = {p: Path(p).read_text() for p in new}
            for p, text in new.items():
                Path(p).write_text(text if text.endswith("\n") else text + "\n")
            errs = fast.problems(mdir)
            if errs:
                for p, text in old.items():
                    Path(p).write_text(text)
                raise ValueError("; ".join(errs[:2]))
        except Exception as e:                              # noqa: BLE001  (a draft that cannot be written: said)
            info["refused"].append(f"shapes {d['key']}: {type(e).__name__}: {str(e)[:200]}")
            continue
        info["written"].append(f"shapes {d['key']}")
        for b in d.get("blocks") or [d["block"]]:
            info["says"][b] = sd.says_of(d)
    info["shapes_s"] = round(time.perf_counter() - t, 2)
    info["shapes"] = {"convergence": [x["says"] for x in found["convergence"]],
                      "scalers": [x["says"] for x in found["scalers"]],
                      "laws": [x["says"] for x in found.get("laws") or []],
                      "reactions": [{"says": x["says"], "strong": x.get("strong")} for x in found["reactions"]]}
    return info


def dyn(events: list[dict], mdir, work: float = 6000.0, declared=()) -> dict:
    import fast
    mdir = Path(mdir)
    info = fast.infer_dynamics(events, mdir, work=work, declared=declared, shapes=False)
    return write(events, mdir, info)


def only(events: list[dict], mdir, work: float = 6000.0, declared=()) -> dict:
    return write(events, Path(mdir), {})


def main(argv=None) -> int:
    from ergostat.numbers import shapedraft as sd
    from ergostat.numbers.dyninfer import shapes as sh
    a = argv if argv is not None else sys.argv[1:]
    evs = []
    for line in open(a[0]):
        r = json.loads(line)
        evs.append({"source": r.get("source"), "type": r.get("type") or r.get("event"),
                    "time": r.get("time") if r.get("time") is not None else r.get("at"), "data": r.get("data")})
    t = time.perf_counter()
    found = sh.find(evs)
    props = sd.drafts(found)
    for k in ("convergence", "scalers", "reactions"):
        for x in found[k]:
            print(k, "|", x["says"], "| strong" if x.get("strong") else "")
    for d in props["dynamics"]:
        print("draft", d["key"], "->", "written" if d.get("raw") else f"unexpressed: {d['unexpressed']}")
    print(f"{time.perf_counter() - t:.1f} s")
    if len(a) > 1:
        found.pop("_index")
        Path(a[1]).write_text(json.dumps({"found": found, "drafts": props}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
