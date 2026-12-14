"""The self-healing bench (modelling2 step 9): a record changed upstream halfway (gen.py ``--drift``), materializations
inferred and written before the change, then the newest windows of events read one by one, each written materialization
re-scored, watched and repaired as ergostat's healer does (ergostat/numbers/projinfer/heal.py), every repair written
at once (as ``accept: all`` writes one the judge passes, nothing depending on the old shape).

    uv run python heal.py [--cases single,composite2,numeric] [--seeds 101,103,104,105] [--drifts none,rename,...]
                          [--events 5000] [--windows 24] [--out FILE.json]

What it says, a run (one case, seed and drift):
- ``onset``: the first window after the change; ``alarm``: the window the drifted type's materialization was found
  drifting (its delay from the onset, in windows); ``repair``: the window its repair was written, and what (its kind:
  additive or breaking); ``healed``: the window it was back at its level for heal.SETTLE windows;
- ``breaking`` (any breaking change written), ``false`` (alarms on a materialization of a type that did not change, or
  before the onset), ``repairs`` (how many, all materializations: more than one an episode is a flip-flop's sign);
- the drifted type's event F1 on the events after the change, as written (never healed) and as healed.

Inference is on the events before ``FIT`` of the record's time (the change is at 0.5); windows run from there to the
end. Tuning seeds only while tuning (101, 103, 104, 105); held-out (202) once, at the end."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gen  # noqa: E402
import methods  # noqa: E402
import scorer  # noqa: E402

FIT = 0.4
VERBOSE = [False]
TMP = [None]                # where the runs' temporary folders go (--tmp; the system's by default)


def infer_written(events: list[dict], out: Path):
    """modelling2 on ``events`` as methods.modelling2 runs it: the validated candidates compiled as one model, written
    under ``out``; ``(project, {name: yaml})``."""
    if str(methods.REPO) not in sys.path:
        sys.path.insert(0, str(methods.REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.store import Project
    out.mkdir(parents=True, exist_ok=True)
    (out / "ergostat.yaml").write_text("name: healbench\n")
    (out / "state").mkdir(exist_ok=True)
    p = Project(mdl.load(out), out / "state")
    db = out / "infer.db"
    for i in range(0, len(events), 5000):
        st.fold(p, events=[{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + 5000])], path=db)
        with st.opened(p, db) as c:
            due = st.families_due(c)
        if due:
            m2.search(None, db)
            m2.draft_candidates(p, db)
            m2.validate_all(p, 0.95, most=1000, path=db)
    with st.opened(p, db) as c:
        cands = st.meta(c, "candidates", {})
    ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
    spec, names = methods._compile(out, ok, mdl)
    p = Project(mdl.load(out), out / "state")
    return p, {x["name"]: x["yaml"] for x in ok if x["name"] in names}


class Compiler:
    """A materialization's text compiled in the model (trying.compiled), cached by its text."""

    def __init__(self, p):
        self.p, self.memo = p, {}

    def __call__(self, name: str, text: str):
        from ergostat.spec import trying
        k = (name, text)
        if k not in self.memo:
            after, _, errors = trying.compiled(self.p, name, text)
            self.memo[k] = None if errors or after is None else after.items.get(name)
        return self.memo[k]


def f1_of(kind, evs: list[dict], truth: dict, ttype: str) -> float:
    from ergostat.spec import workbench as wb
    members = methods._fold(wb, kind, evs) if kind is not None else {}
    mine = {e["id"] for e in evs if any(o[0] == ttype for o in truth.get(e["id"], []))}
    got = set(members)
    tp = len(mine & got)
    return 2 * tp / max(1, len(mine) + len(got))


def split_of(kind, evs: list[dict], truth: dict, ttype: str) -> float:
    """The share of the true objects (of ``ttype``, two events or more) whose events the materialization holds under more
    than one of its objects."""
    from ergostat.spec import workbench as wb
    members = methods._fold(wb, kind, evs) if kind is not None else {}
    under: dict = {}
    for e in evs:
        for t, o, _ in truth.get(e["id"], []):
            if t == ttype and e["id"] in members:
                under.setdefault(o, set()).update(members[e["id"]])
    many = [o for o, ks in under.items() if ks]
    return sum(1 for o in many if len(under[o]) > 1) / max(1, len(many))


def run_one(case: str, seed: int, drift: str, events: int, windows: int, log) -> dict:
    from ergostat.numbers.projinfer import heal as hl
    recs, key = gen.make(case, seed, events)
    if drift != "none":
        recs, key = gen.drift(recs, key, drift, seed)
    with tempfile.TemporaryDirectory(prefix="healbench-", dir=TMP[0]) as tmp:
        d = Path(tmp)
        gen.write(recs, key, d / "data", seed)
        evs = [json.loads(x) for x in open(d / "data" / "events.jsonl")]
        truth = {}
        for x in open(d / "data" / "truth.jsonl"):
            r = json.loads(x)
            truth[r["id"]] = r["of"]
        t0, t1 = evs[0]["time"], evs[-1]["time"]
        at = t0 + (key["drift"]["at"] if drift != "none" else 0.5 * (t1 - t0))
        fit = [e for e in evs if e["time"] < t0 + FIT * (t1 - t0)]
        rest = [e for e in evs if e["time"] >= t0 + FIT * (t1 - t0)]
        w0 = time.perf_counter()
        p, texts = infer_written(fit, d / "model")
        comp = Compiler(p)
        ttype = (key.get("drift") or {}).get("type") or next(iter(key["types"]))
        # the drifted type's materialization: the one taking most of its events before the change
        best, bf = None, 0.0
        for n, t in texts.items():
            f = f1_of(comp(n, t), fit, truth, ttype)
            if f > bf:
                best, bf = n, f
        first = dict(texts)
        if VERBOSE[0] and best:
            log(texts[best])
        span = (t1 - (t0 + FIT * (t1 - t0))) / windows
        mem = {n: {} for n in texts}
        for n, t in texts.items():
            if comp(n, t) is not None:
                hl.begin(mem[n], t, comp(n, t), fit)
        out = {"case": case, "seed": seed, "drift": drift, "materializations": len(texts), "target": best,
               "fit_f1": round(bf, 3), "onset": None, "alarm": None, "repair": None, "repair_kind": None,
               "repair_what": None, "healed": None, "breaking": 0, "false": 0, "repairs": 0, "actions": []}
        for k in range(windows):
            lo = t0 + FIT * (t1 - t0) + k * span
            win = [e for e in rest if lo <= e["time"] < lo + span]
            if out["onset"] is None and drift != "none" and lo + span > at:
                out["onset"] = k
            for n in list(texts):
                got = hl.step(mem[n], texts[n], lambda t, n=n: comp(n, t), win, k)
                ev, r = got["event"], got["repair"]
                if VERBOSE[0] and got["health"] is not None:
                    h = got["health"]
                    log(f"  w{k} {n}: {h['score']} {h['parts']} cusum {mem[n]['watch']['cusum']:.2f} "
                        f"{mem[n]['watch']['mode']} {ev or ''} {(r or {}).get('what') or ''} "
                        f"tried {got.get('tried')}")
                drifted = n == best and drift != "none" and out["onset"] is not None
                if ev == "drift":
                    if drifted and out["alarm"] is None:
                        out["alarm"] = k
                    elif not drifted:
                        out["false"] += 1
                if ev == "healed" and drifted and out["repair"] is not None and out["healed"] is None:
                    out["healed"] = k
                if r is not None:
                    texts[n] = r["text"]
                    hl.adopt(mem[n], k, r, r["text"], lambda t, n=n: comp(n, t), win)
                    out["repairs"] += 1
                    out["breaking"] += r["kind"] == "breaking"
                    out["actions"].append({"window": k, "materialization": n, "what": r["what"], "kind": r["kind"],
                                           "before": r["before"], "after": r["after"], "why": r["why"][:200]})
                    if drifted and out["repair"] is None:
                        out.update(repair=k, repair_kind=r["kind"], repair_what=r["what"])
        post = [e for e in rest if e["time"] >= at]
        if best is not None:
            out["f1_written"] = round(f1_of(comp(best, first[best]), post, truth, ttype), 3)
            out["f1_healed"] = round(f1_of(comp(best, texts[best]), post, truth, ttype), 3)
            out["split_written"] = round(split_of(comp(best, first[best]), rest, truth, ttype), 3)
            out["split_healed"] = round(split_of(comp(best, texts[best]), rest, truth, ttype), 3)
        out["seconds"] = round(time.perf_counter() - w0, 1)
        log(f"{case}-{seed} {drift}: target {best} onset {out['onset']} alarm {out['alarm']} repair {out['repair']} "
            f"({out['repair_what']}, {out['repair_kind']}) healed {out['healed']} false {out['false']} "
            f"breaking {out['breaking']} F1 {out.get('f1_written')} -> {out.get('f1_healed')} split "
            f"{out.get('split_written')} -> {out.get('split_healed')} ({out['seconds']}s)")
        return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", default="single,composite2,numeric")
    ap.add_argument("--seeds", default="101,103,104,105")
    ap.add_argument("--drifts", default="none," + ",".join(gen.DRIFTS))
    ap.add_argument("--events", type=int, default=5000)
    ap.add_argument("--windows", type=int, default=24)
    ap.add_argument("--out")
    ap.add_argument("--verbose", action="store_true", help="each window's health, each materialization")
    ap.add_argument("--tmp", help="the folder for the runs' temporary folders")
    a = ap.parse_args()
    TMP[0] = a.tmp
    VERBOSE[0] = a.verbose
    res = []
    say = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    for case in a.cases.split(","):
        for seed in map(int, a.seeds.split(",")):
            for drift in a.drifts.split(","):
                try:
                    res.append(run_one(case, seed, drift, a.events, a.windows, say))
                except ValueError as e:                   # a drift the case cannot have (a key of numbers' format)
                    say(f"{case}-{seed} {drift}: not run: {e}")
                except Exception as e:                    # noqa: BLE001 - one run's failure said, the rest go on
                    say(f"{case}-{seed} {drift}: failed: {type(e).__name__}: {e}")
                    res.append({"case": case, "seed": seed, "drift": drift, "error": f"{type(e).__name__}: {e}"})
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    print(summary(res))


def mean(xs) -> str:
    xs = [x for x in xs if x is not None]
    return f"{sum(xs) / len(xs):.3f}" if xs else "-"


def summary(res: list[dict]) -> str:
    rows = ["| drift | runs | found drifting | delay (windows) | repaired | additive | breaking | time to repair | "
            "healed | false alarms | repairs | F1 written -> healed | objects split written -> healed |",
            "|---|" + "---:|" * 12]
    for drift in dict.fromkeys(r["drift"] for r in res):
        rs = [r for r in res if r["drift"] == drift and "error" not in r]
        if not rs:
            continue
        al = [r["alarm"] - r["onset"] for r in rs if r.get("alarm") is not None and r.get("onset") is not None]
        rp = [r["repair"] - r["onset"] for r in rs if r.get("repair") is not None and r.get("onset") is not None]
        med = lambda xs: f"{sorted(xs)[len(xs) // 2]}" if xs else "-"  # noqa: E731
        fw = [r["f1_written"] for r in rs if r.get("f1_written") is not None]
        fh = [r["f1_healed"] for r in rs if r.get("f1_healed") is not None]
        rows.append(f"| {drift} | {len(rs)} | {len(al)} | {med(al)} | {len(rp)} | "
                    f"{sum(1 for r in rs if r.get('repair_kind') == 'additive')} | {sum(r['breaking'] for r in rs)} | "
                    f"{med(rp)} | {sum(1 for r in rs if r.get('healed') is not None)} | {sum(r['false'] for r in rs)} | "
                    f"{sum(r['repairs'] for r in rs)} | "
                    f"{(sum(fw) / len(fw)) if fw else 0:.3f} -> {(sum(fh) / len(fh)) if fh else 0:.3f} | "
                    f"{mean([r.get('split_written') for r in rs])} -> {mean([r.get('split_healed') for r in rs])} |")
    return "\n".join(rows)


if __name__ == "__main__":
    main()
