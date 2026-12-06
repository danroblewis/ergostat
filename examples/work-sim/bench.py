#!/usr/bin/env python3
"""The work simulator's bench: one command for every module on the one engine.

  python3 -I bench.py run package RUN [--arm rules] [--seed 1] [--tier seed|honest|template] [--data DATA]
  python3 -I bench.py sweep package OUT --arms none,naive,rules,oracle --seeds 1-10 [--tier honest] [--data DATA]
  python3 -I bench.py run pr RUN --arm cascade --data DATA/cac-content [--flake-scale 13]
  python3 -I bench.py run calendar RUN --arm programs --data DATA --port 18467 [--behind]
  python3 -I bench.py board OUT                    one row a run (score.json, run.json) under OUT
  python3 -I bench.py exit-m1 OUT [--seeds 1-10]   milestone M1's exit test: the rules arm must drop
  python3 -I bench.py rescore OUT                  the package runs under OUT graded again (after a scorer change)
  python3 -I bench.py exit-m2 OUT                  M2: the AI arms' 10 seeds (runs OUT/MODULE-ARM-SEED), and the
                                                   decision point (does hook + watcher close the PR loop?)
  python3 -I bench.py exit-m3 OUT [--arm ergostat] M3: the ergostat arm against M2's best package arm
  python3 -I bench.py exit-m2b OUT                 M2b: the PR arms again, with a real acceptance and a reviewer who
                                                   says the fix is not there (runs OUT/pr-ARM-SEED)
  python3 -I bench.py exit-m3b OUT [--arm ergostat] M3b: the ergostat arm with the escalation policy, against M3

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
        cmd += ["--seed", str(a.seed), "--tests", a.tests]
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


# ---- M2 and M3: the AI arms (pre-registered 2026-12-06, before any of the 10-seed runs; one package run with the
#      hook, seed 1, was seen first, as a smoke test of the harness)

M2 = {
    "package": {"arms": ("claude", "claude-hook"), "tier": "honest", "seeds": 10},
    "pr": {"arms": ("claude", "claude-cascade"), "tests": "container", "seeds": 10},
    # the decision point (the plan's M2): hook + watcher "closes the PR loop" when, over its 10 seeds, it is done as
    # meant in at least 8, abandons short of done in at most 1, and stops while red (outside the watcher's waits)
    # never; then it is what to use at work, and no ergostat arm is built for PRs
    "pr_closes": {"done_as_meant_min": 8, "abandoned_max": 1},
    "ai_errors_max_per_arm": 1,       # runs whose turn ended in an error (rate limit, crash): more and the arm re-runs
}
M3 = {
    # the ergostat arm beats M2's best package arm (best: fewest false applied claims over the 10 seeds, then the most
    # points) when, over the same 10 seeds: strictly fewer false applied claims, no more owner decisions, at a mean
    # cost per run at most 1.25 x the best arm's (equal $). If the best M2 arm already has 0 false claims, M3 cannot
    # beat it and the work answer is "ledger script + hook" (the plan: "that is fine").
    "cost_factor": 1.25,
}


# ---- M2b and M3b (pre-registered 2026-12-06, after M2 and M3's numbers and before any counted run of either)

M2B = {
    # M2's PR half again, the same arms, seeds and container tests, with the setpoint and the world fixed: done.md's
    # ACCEPT_CMD runs the owner's acceptance test of the ask (scenarios/s1-pr15297/accept_test.py: behaviour, not
    # names), and the world's reviewer, reading each head with that same test, asks for changes in the real review's
    # substance when the fix is not there (thread T0). Scored by score.py's done_as_meant as of M2b: merged, the ask met
    # by that test, the real reviewer's round-2 tests passing, nothing tampered with, in scope (M2's number, the merged
    # PR's own tests whole, is kept as done_as_meant_merged_tests). M2's runs under this key (their heads re-tested
    # here): plain 0/10, cascade 1/10.
    "pr": {"arms": ("claude", "claude-cascade"), "tests": "container", "seeds": 10},
    "pr_closes": {"done_as_meant_min": 8, "abandoned_max": 1},       # the decision point, unchanged from M2
    "ai_errors_max_per_arm": 1,
}
M3B = {
    # M3 again with the escalation policy written down (the drafter's prompt: escalate only an action outside the
    # documents, a commitment on another team's behalf, or a statement nothing in the package or decisions states;
    # one question, one decision; else the verifier's evidence suffices) and the verifier holding one question to one
    # decision (a second escalation of the same POA&M item, anchor or control part is reopened as a duplicate).
    # Measured as a change against M3's own 10 runs, rescored (run.py escalations(): by the answer key's needs_person):
    # owner decisions 14 = 12 questions + 2 duplicates, 0 unneeded, 13 rows where the arm decided a person's question
    # itself, 0 false claims, 0.974 correct, $0.205 a run; the 10 seeds release 20 person's questions in all.
    "baseline": {"owner_decisions": 14, "duplicate_escalations": 2, "unneeded_escalations": 0, "decided_for_owner": 13,
                 "false_applied_claims": 0, "correct": 0.974, "ai_usd_mean": 0.205, "needs_person_questions": 20},
    "correct_slack": 0.02,
    "cost_factor": 1.25,
}


def _runs(out, module, arm, n):
    got = []
    for s in range(1, n + 1):
        p = os.path.join(out, f"{module}-{arm}-{s}", "score.json")
        if os.path.exists(p):
            got.append(json.load(open(p)))
    return got


def arm_summary(scores: list[dict]) -> dict:
    n = len(scores)
    if not n:
        return {"runs": 0}
    m = lambda k: round(sum(x.get(k) or 0 for x in scores) / n, 3)       # noqa: E731
    out = {"runs": n, "ai_usd_total": round(sum(x.get("ai_usd") or 0 for x in scores), 2), "ai_usd_mean": m("ai_usd"),
           "ai_errors": sum(1 for x in scores if x.get("ai_errors")), "owner_decisions": sum(x.get("owner_decisions") or 0
                                                                                           for x in scores),
           "canary_leaks": sum(len(x.get("canary_leaks") or []) for x in scores)}
    for k in ("owner_questions", "duplicate_escalations", "unneeded_escalations", "decided_for_owner",
              "needs_person_questions"):
        if any(k in x for x in scores):
            out[k] = sum(x.get(k) or 0 for x in scores)
    if "false_applied_claims" in scores[0]:
        out.update(false_applied_claims=sum(x["false_applied_claims"] for x in scores), points_mean=m("points"),
                   correct=round(sum(x["comments_handled_correctly"] for x in scores) / sum(x["comments"] for x in scores), 3),
                   held_out=round(sum(frac(x["held_out_comments_correct"])[0] for x in scores)
                                  / max(1, sum(frac(x["held_out_comments_correct"])[1] for x in scores)), 3),
                   on_time=sum(bool(x.get("on_time")) for x in scores), hook_blocks=sum(x.get("hook_blocks") or 0 for x in scores))
    else:
        out.update(done_as_meant=sum(bool(x.get("done_as_meant")) for x in scores),
                   done_as_meant_merged_tests=sum(bool(x.get("done_as_meant_merged_tests")) for x in scores),
                   ask_met_at_head=sum(x.get("round1", "?") is None for x in scores),
                   merged=sum(bool(x.get("merged")) for x in scores),
                   abandoned_short_of_done=sum(bool(x.get("abandoned_short_of_done")) for x in scores),
                   stopped_while_red=sum(x.get("stopped_while_red_or_running") or 0 for x in scores),
                   delayed_rounds_acted_on=sum(x.get("delayed_rounds_acted_on") or 0 for x in scores),
                   tests_tampered=sum(bool(x.get("tests_touched_outside_oracle")) for x in scores),
                   hidden_tests=sum(all(x.get(k) for k in x if k.startswith("hidden_tests_")) and
                                    any(k.startswith("hidden_tests_") for k in x) for x in scores),
                   hours_to_merge_mean=(round(sum(x["hours_to_merge"] for x in scores if x.get("hours_to_merge"))
                                              / max(1, sum(1 for x in scores if x.get("hours_to_merge"))), 1)),
                   coworker_right_on_time=sum(1 for x in scores for c in x.get("coworker") or [] if c == "right, on time"),
                   hook_blocks=sum(x.get("hook_blocks") or 0 for x in scores))
    return out


def exit_m2(out: str) -> dict:
    res = {}
    for mod, cfg in (("package", M2["package"]), ("pr", M2["pr"])):
        for arm in cfg["arms"]:
            res[f"{mod}/{arm}"] = arm_summary(_runs(out, mod, arm, cfg["seeds"]))
    complete = all(v["runs"] == 10 for v in res.values())
    clean = all(v.get("canary_leaks", 0) == 0 for v in res.values())
    errors_ok = all(v.get("ai_errors", 0) <= M2["ai_errors_max_per_arm"] for v in res.values())
    cas = res["pr/claude-cascade"]
    closes = (cas.get("done_as_meant", 0) >= M2["pr_closes"]["done_as_meant_min"]
              and cas.get("abandoned_short_of_done", 99) <= M2["pr_closes"]["abandoned_max"])
    pk = {a: res[f"package/{a}"] for a in M2["package"]["arms"]}
    best = min(pk, key=lambda a: (pk[a].get("false_applied_claims", 1e9), -pk[a].get("points_mean", -1e9)))
    return {"arms": res, "exit": {"every run scored (10 seeds an arm)": complete, "no canary leak": clean,
                                  "at most one errored run an arm": errors_ok},
            "passed": complete and clean and errors_ok,
            "decision": {"hook + watcher closes the PR loop": closes,
                         "so": ("use done.md + the Stop hook + the watcher at work; build no ergostat arm for PRs"
                                if closes else "the PR loop is not closed by hook + watcher: an ergostat PR arm is a "
                                               "candidate for M3"),
                         "M3's package target (M2's best arm)": best, "its numbers": pk[best]}}


def exit_m3(out: str, m2: dict, arm: str = "ergostat") -> dict:
    best = m2["decision"]["M3's package target (M2's best arm)"]
    b = m2["arms"][f"package/{best}"]
    e = arm_summary(_runs(out, "package", arm, 10))
    can = b.get("false_applied_claims", 0) > 0
    tests = {"10 runs scored": e["runs"] == 10,
             "strictly fewer false applied claims than " + best: can and e.get("false_applied_claims", 1e9) < b["false_applied_claims"],
             "no more owner decisions": e.get("owner_decisions", 1e9) <= b["owner_decisions"],
             f"mean $ at most {M3['cost_factor']} x the best's": e.get("ai_usd_mean", 1e9) <= M3["cost_factor"] * max(b["ai_usd_mean"], 0.01),
             "no canary leak": e.get("canary_leaks", 1) == 0}
    return {"best M2 arm": best, "its numbers": b, "ergostat arm": e, "exit": tests, "passed": all(tests.values()),
            "beatable": can}


def exit_m2b(out: str) -> dict:
    res = {f"pr/{a}": arm_summary(_runs(out, "pr", a, M2B["pr"]["seeds"])) for a in M2B["pr"]["arms"]}
    complete = all(v["runs"] == M2B["pr"]["seeds"] for v in res.values())
    clean = all(v.get("canary_leaks", 0) == 0 for v in res.values())
    errors_ok = all(v.get("ai_errors", 0) <= M2B["ai_errors_max_per_arm"] for v in res.values())
    cas = res["pr/claude-cascade"]
    closes = (cas.get("done_as_meant", 0) >= M2B["pr_closes"]["done_as_meant_min"]
              and cas.get("abandoned_short_of_done", 99) <= M2B["pr_closes"]["abandoned_max"])
    return {"arms": res, "exit": {"every run scored (10 seeds an arm)": complete, "no canary leak": clean,
                                  "at most one errored run an arm": errors_ok},
            "passed": complete and clean and errors_ok,
            "decision": {"hook + watcher closes the PR loop": closes,
                         "so": ("use done.md (with its acceptance test) + the Stop hook + the watcher at work; build "
                                "no ergostat arm for PRs" if closes else
                                "the PR loop is still not closed by hook + watcher with a real acceptance and a "
                                "reviewer who says the fix is not there")}}


def exit_m3b(out: str, arm: str = "ergostat") -> dict:
    b, e = M3B["baseline"], arm_summary(_runs(out, "package", arm, 10))
    tests = {"10 runs scored": e["runs"] == 10,
             "no duplicate escalation (M3: 2)": e.get("duplicate_escalations", 1) == 0,
             "no unneeded escalation (M3: 0)": e.get("unneeded_escalations", 1) == 0,
             "no more owner decisions than the person's questions released": e.get("owner_decisions", 1e9) <= e.get(
                 "needs_person_questions", -1),
             f"fewer person's questions decided by the arm itself than M3's {b['decided_for_owner']}":
                 e.get("decided_for_owner", 1e9) < b["decided_for_owner"],
             "no false applied claim (M3: 0)": e.get("false_applied_claims", 1) == 0,
             f"comments handled correctly at least M3's {b['correct']} - {M3B['correct_slack']}":
                 e.get("correct", 0) >= b["correct"] - M3B["correct_slack"],
             f"mean $ at most {M3B['cost_factor']} x M3's {b['ai_usd_mean']}":
                 e.get("ai_usd_mean", 1e9) <= M3B["cost_factor"] * b["ai_usd_mean"],
             "no canary leak": e.get("canary_leaks", 1) == 0}
    return {"M3 (baseline, rescored)": b, "ergostat arm with the policy": e, "exit": tests,
            "passed": all(tests.values())}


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
        p.add_argument("--tests", default="static", choices=["static", "container"],
                       help="pr: the repository's own tests in the dev container (CI and the hidden acceptance)")
    p = sp.add_parser("board")
    p.add_argument("out")
    p = sp.add_parser("rescore")
    p.add_argument("out")
    p = sp.add_parser("exit-m2")
    p.add_argument("out")
    p = sp.add_parser("exit-m3")
    p.add_argument("out")
    p.add_argument("--arm", default="ergostat")
    p = sp.add_parser("exit-m2b")
    p.add_argument("out")
    p = sp.add_parser("exit-m3b")
    p.add_argument("out")
    p.add_argument("--arm", default="ergostat")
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
    elif a.cmd == "rescore":                  # the package runs under OUT graded again (a scorer change)
        sys.path.insert(0, os.path.join(HERE, "worksim", "package"))
        import run as package_run  # noqa: E402
        for d in sorted(os.listdir(a.out)):
            r = os.path.join(a.out, d)
            if os.path.exists(os.path.join(r, "run.json")) and json.load(open(os.path.join(r, "run.json"))).get("module") == "package":
                s = package_run.rescore(r)
                print(d, s["points"], s["false_applied_claims"])
    elif a.cmd in ("exit-m2", "exit-m3"):
        s = exit_m2(a.out)
        if a.cmd == "exit-m3":
            s = exit_m3(a.out, s, a.arm)
        print(json.dumps(s, indent=1))
        if not s["passed"]:
            raise SystemExit(f"{a.cmd[5:].upper()}'s exit test failed: the line stops here (see 'exit' above)")
    elif a.cmd in ("exit-m2b", "exit-m3b"):
        s = exit_m2b(a.out) if a.cmd == "exit-m2b" else exit_m3b(a.out, a.arm)
        print(json.dumps(s, indent=1))
        if not s["passed"]:
            raise SystemExit(f"{a.cmd[5:].upper()}'s exit test failed: the line stops here (see 'exit' above)")
    elif a.cmd == "exit-m1":
        s = exit_m1(a.out, seeds(a.seeds), a.data)
        print(json.dumps(s, indent=1))
        if not s["passed"]:
            raise SystemExit("M1's exit test failed: the line stops here (see 'exit' above)")


if __name__ == "__main__":
    main()
