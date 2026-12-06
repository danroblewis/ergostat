#!/usr/bin/env python3
"""The work simulator's bench: one command for every module on the one engine.

  python3 -I bench.py run package RUN [--arm rules] [--seed 1] [--tier seed|honest|template] [--data DATA]
  python3 -I bench.py sweep package OUT --arms none,naive,rules,oracle --seeds 1-10 [--tier honest] [--data DATA]
  python3 -I bench.py run pr RUN --arm cascade --data DATA/cac-content [--flake-scale 13]
  python3 -I bench.py run calendar RUN --arm programs --data DATA --port 18467 [--behind]
  python3 -I bench.py board OUT                    one row a run (score.json, run.json) under OUT
  python3 -I bench.py exit-m1 OUT [--seeds 1-10]   milestone M1's exit test: the rules arm must drop

Every run folder holds recording.jsonl (ergostat's replay format, references and hashes only), truth.json
(modelling3-farm's shape), truth/ (the answer key and the world's own log), score.json (also as score.* events at the
end of the recording) and run.json (arm, tier, seed, wall seconds, the canary scan). README.md says more.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def seeds(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def run_package(run, arm, seed, tier, data):
    sys.path.insert(0, os.path.join(HERE, "worksim", "package"))
    import run as package_run  # noqa: E402  (worksim/package/run.py)
    return package_run.run(run, arm, seed, tier, data)


def run_module(module, run, a):
    if module == "package":
        return run_package(run, a.arm, a.seed, a.tier, a.data)
    if module == "pr":
        cmd = [sys.executable, "-I", os.path.join(HERE, "worksim", "pr", "run.py"), run, "--arm", a.arm, "--data", a.data]
        if a.flake_scale:
            cmd += ["--flake-scale", str(a.flake_scale)]
    elif module == "calendar":
        cmd = [sys.executable, "-I", os.path.join(HERE, "worksim", "calendar", "run.py"), run, "--arm", a.arm,
               "--data", a.data, "--port", str(a.port)] + (["--behind"] if a.behind else [])
    else:
        raise SystemExit(f"module {module}: package, pr or calendar")
    p = subprocess.run(cmd, text=True, capture_output=True)
    if p.returncode:
        raise SystemExit(p.stdout[-2000:] + p.stderr[-4000:])
    return json.loads(p.stdout)


def board(out: str) -> list[dict]:
    rows = []
    for d in sorted(os.listdir(out)):
        sp, rp = os.path.join(out, d, "score.json"), os.path.join(out, d, "run.json")
        if os.path.exists(sp) and os.path.exists(rp):
            rows.append({"run": d, **json.load(open(rp)), **{"score": json.load(open(sp))}})
    return rows


def frac(s: str) -> tuple[int, int]:
    a, b = s.split("/")
    return int(a), int(b)


def exit_m1(out: str, seed_list: list[int], data: str | None) -> dict:
    """M1's exit test (the simulator plan, milestone M1): the rules arm drops on held-out controls and new phrasings; the oracle
    stays at the top (else the scorer, not the arm, is what dropped). Runs the seed tier and the honest tier."""
    res = {}
    for tier in ("seed", "honest"):
        for arm in ("rules", "oracle") if tier == "honest" else ("rules",):
            for s in seed_list:
                r = os.path.join(out, f"{tier}-{arm}-{s}")
                if not os.path.exists(os.path.join(r, "score.json")):
                    run_package(r, arm, s, tier, data)
                sc = json.load(open(os.path.join(r, "score.json")))
                res.setdefault((tier, arm), []).append(sc)

    def rate(scores, key):
        a = sum(frac(x[key])[0] for x in scores)
        b = sum(frac(x[key])[1] for x in scores)
        return a / b if b else None

    def total(scores):
        return sum(x["comments_handled_correctly"] for x in scores) / sum(x["comments"] for x in scores)

    seed_rules, h_rules, h_oracle = res[("seed", "rules")], res[("honest", "rules")], res[("honest", "oracle")]
    summary = {
        "seeds": seed_list,
        "seed tier, rules: comments handled correctly": round(total(seed_rules), 3),
        "honest tier, rules: all comments": round(total(h_rules), 3),
        "honest tier, rules: held-out controls' comments": round(rate(h_rules, "held_out_comments_correct"), 3),
        "honest tier, rules: known controls' comments (new phrasings, random positions)": round(rate(h_rules, "known_comments_correct"), 3),
        "honest tier, rules: false applied claims": sum(x["false_applied_claims"] for x in h_rules),
        "seed tier, rules: false applied claims": sum(x["false_applied_claims"] for x in seed_rules),
        "honest tier, oracle: all comments": round(total(h_oracle), 3),
        "honest tier, oracle: false applied claims": sum(x["false_applied_claims"] for x in h_oracle),
        "points (mean): seed rules, honest rules, honest oracle": [round(sum(x["points"] for x in v) / len(v), 1)
                                                                   for v in (seed_rules, h_rules, h_oracle)],
    }
    drop = summary["seed tier, rules: comments handled correctly"] - summary["honest tier, rules: all comments"]
    held = summary["honest tier, rules: held-out controls' comments"]
    known = summary["honest tier, rules: known controls' comments (new phrasings, random positions)"]
    fair = summary["honest tier, oracle: all comments"] >= .95 and summary["honest tier, oracle: false applied claims"] == 0
    summary["exit"] = {
        "the rules arm drops overall by at least 0.15": drop >= .15,
        "and on held-out controls below 0.6": held < .6,
        "and on known controls in new phrasings below the seed tier": known < summary["seed tier, rules: comments handled correctly"] - .05,
        "the oracle stays at or above 0.95 with no false claim (the scorer is fair)": fair,
    }
    summary["passed"] = all(summary["exit"].values())
    return summary


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "sweep"):
        p = sp.add_parser(name)
        p.add_argument("module")
        p.add_argument("out")
        p.add_argument("--arm", default="rules")
        p.add_argument("--arms", default="none,naive,rules,oracle")
        p.add_argument("--seed", type=int, default=1)
        p.add_argument("--seeds", default="1-5")
        p.add_argument("--tier", default="seed", choices=["seed", "honest", "template"])
        p.add_argument("--data")
        p.add_argument("--port", type=int, default=18467)
        p.add_argument("--behind", action="store_true")
        p.add_argument("--flake-scale", type=float)
    p = sp.add_parser("board")
    p.add_argument("out")
    p = sp.add_parser("exit-m1")
    p.add_argument("out")
    p.add_argument("--seeds", default="1-10")
    p.add_argument("--data")
    a = ap.parse_args()
    if a.cmd == "run":
        print(json.dumps(run_module(a.module, a.out, a), indent=1))
    elif a.cmd == "sweep":
        if a.module != "package":
            raise SystemExit("sweep: the package module (the others take minutes a run)")
        for arm in a.arms.split(","):
            for s in seeds(a.seeds):
                r = run_package(os.path.join(a.out, f"{a.tier}-{arm}-{s}"), arm, s, a.tier, a.data)
                print(json.dumps({"arm": arm, "seed": s, "tier": a.tier, "points": r["points"],
                                  "correct": f"{r['comments_handled_correctly']}/{r['comments']}",
                                  "false": r["false_applied_claims"], "wall_s": r["wall_s"]}))
    elif a.cmd == "board":
        for r in board(a.out):
            s = r["score"]
            print(f"{r['run']:28} {r.get('arm', ''):9} {r.get('tier', ''):8} wall {r.get('wall_s', 0):7.2f}s  "
                  + " ".join(f"{k}={s[k]}" for k in ("points", "comments_handled_correctly", "comments",
                                                      "false_applied_claims", "done_as_meant") if k in s))
    elif a.cmd == "exit-m1":
        s = exit_m1(a.out, seeds(a.seeds), a.data)
        print(json.dumps(s, indent=1))
        if not s["passed"]:
            raise SystemExit("M1's exit test failed: the line stops here (see 'exit' above)")


if __name__ == "__main__":
    main()
