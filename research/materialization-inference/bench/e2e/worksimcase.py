"""The work simulator's worlds (examples/work-sim) as cases of this bench: a run's ``recording.jsonl`` is the stream and
its ``truth.json`` (modelling3-farm's shape, with each flow's event families and each stock's ``(kind: state)``) is
laid into the bench's common form (``truth.py``), so ``fast.py`` and ``parts.py`` grade modelling on them part by part.
Added beside farm, the dyngen cases and aws; it replaces none (the owner, 2026-12-06).

- ``work-package`` (``@SEED``): the package world (a FedRAMP review round), honest tier, the ``rules`` arm (AI off,
  about a second a run): comments, sections and the submission, keyed by the event's ``item``.
- ``work-pr`` (``@SEED``): one PR on the PR world, the scripted ``cascade`` arm (AI off, minutes a run; needs the
  fetched repository: ``WORKSIM_DATA=DATA/cac-content``): the PR, its checks, review threads and a coworker's question.
- ``work-calendar``: only from a finished run (``fast.py record work-calendar --from RUN``: a replay takes half an
  hour).

Any of them is recorded from an existing run folder with ``--from RUN`` (an AI arm's run, say). The world's own
events only: the score (``score.*``) is left out. Each event's true object is its ``item``'s kind (the part before
the slash, when the truth has that materialization) and its key the whole item; its state the event type's last word
when that is one of the kind's states, else the state the object is in (an arm's ``comment.responded`` moves no
comment)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
BENCH = REPO / "examples" / "work-sim" / "bench.py"
CASES = ("work-package", "work-pr", "work-calendar")
STOCK_OF = re.compile(r"\(([\w-]+):\s*([\w-]+)\)")


def is_worksim(name: str) -> bool:
    return name.split("@")[0].split("+")[0] in CASES


def lines_of(run: Path) -> list[dict]:
    out = []
    for x in open(Path(run) / "recording.jsonl"):
        r = json.loads(x)
        if str(r.get("event", "")).startswith("score.") or r.get("source") == "score":
            continue
        out.append({"at": float(r["at"]), "event": r["event"], "source": r.get("source"), "item": r.get("item"),
                    "data": r.get("data") or {}})
    out.sort(key=lambda r: r["at"])
    return out


def common(t: dict, lines: list[dict], case: str) -> dict:
    """A work-sim ``truth.json`` and its run's lines in the bench's common form (``truth.py``)."""
    import truth as tr
    pj = t.get("materializations") or {}
    records: dict = {}
    state: dict = {}
    for r in lines:
        it = r.get("item")
        kind = str(it).split("/", 1)[0] if isinstance(it, str) and "/" in it else None
        ob = []
        if kind in pj:
            last = r["event"].rsplit(".", 1)[-1]
            st = last if last in (pj[kind].get("states") or []) else state.get((kind, it))
            if st is not None:
                state[(kind, it)] = st
                ob = [[kind, it, st]]
        records.setdefault((r["source"], r["event"], tr.canonical(r["data"])), []).append(ob)
    stocks = {}
    for n, words in (t.get("stocks") or {}).items():
        m = STOCK_OF.search(words if isinstance(words, str) else "")
        if m and m.group(1) in pj:
            stocks[n] = {"of": {"type": m.group(1), "state": m.group(2)}}
    sinks = {f"{k}:{s}": {"of": {"type": k, "state": s}} for k, x in pj.items() for s in (x.get("finished") or [])}
    flows = {n: {"from": x.get("from"), "to": x.get("to"), "kind": x.get("kind", "internal"),
                 "families": list(x.get("families") or [])} for n, x in (t.get("flows") or {}).items()}
    loops = {}
    for n, x in (t.get("loops") or {}).items():
        dec = str(x.get("decides") or "")
        src, _, typ = dec.partition(" ")
        loops[n] = {"sensor": x.get("sensor"), "setpoint": x.get("setpoint"),
                    "acts_on": [a.split(":", 1)[-1] for a in x.get("acts_on") or []], "sign": x.get("sign"),
                    "lag_s": x.get("lag_s"), "every_s": x.get("every_s"),
                    "decides": f"{src}/{typ}" if typ else (dec or None), "shows": [typ] if typ else []}
    decoys = {}
    for i, d in enumerate(t.get("decoys") or []):
        fam = str(d).split(":", 1)[0].split(" on ", 1)[0].strip()
        if "/" in fam:
            decoys[f"decoy-{i}"] = {"family": fam, "field": None}
    dist = t.get("disturbances") or {}
    return {"case": case, "time_scale": 1.0, "objects": {"records": records},
            "materializations": {k: {"key": "item", "states": list(x.get("states") or []),
                                "finished": list(x.get("finished") or [])} for k, x in pj.items()},
            "stocks": stocks, "sinks": sinks, "flows": flows, "loops": loops, "cascades": t.get("cascades") or [],
            "decoys": decoys, "disturbances": dist if isinstance(dist, dict) else {}, "run": t.get("run"),
            "horizon": 6, "series": True}


def _simulate(name: str, seed: int, run: Path) -> None:
    base = name.split("@")[0]
    cmd = [sys.executable, "-I", str(BENCH), "run"]
    if base == "work-package":
        cmd += ["package", str(run), "--arm", "rules", "--seed", str(seed), "--tier", "honest"]
    elif base == "work-pr":
        data = os.environ.get("WORKSIM_DATA")
        if not data:
            raise SystemExit("work-pr: set WORKSIM_DATA to the fetched cac-content folder (examples/work-sim/fetch.sh), "
                             "or record it --from a finished run")
        cmd += ["pr", str(run), "--arm", "cascade", "--seed", str(seed), "--data", data]
    else:
        raise SystemExit(f"{base}: record it --from a finished run (examples/work-sim: bench.py run calendar ...)")
    subprocess.run(cmd, check=True, capture_output=True)


def record(name: str, seed: int, stream: Path, src: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="worksim-") as tmp:
        run = Path(src) if src else Path(tmp) / "run"
        if not src:
            _simulate(name, seed, run)
        lines = lines_of(run)
        t = json.loads((run / "truth.json").read_text())
    import heldout as ho
    return ho._write(stream, [{k: v for k, v in r.items() if v is not None or k != "item"} for r in lines],
                     common(t, lines, name.split("@")[0]))
