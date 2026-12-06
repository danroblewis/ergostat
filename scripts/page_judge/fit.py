"""Fit the solver's term weights to the owner's picks, and say what the picks support and contradict.

    python3 fit.py --root DIR [--picks DIR/picks.jsonl] [--out DIR/proposed-weights.json]
    python3 fit.py --root DIR --simulate        # how many picks are needed (a simulated judge on the real pool)

The weights it proposes are a proposal (invariant 14): written to a file, never applied. The method is in
judge_model.py and docs/solver/proposals/weights-from-picks.md.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge_model as jm  # noqa: E402


def binom_p(k: int, n: int) -> float:
    """Two-sided exact binomial test against a fair coin."""
    if n == 0:
        return 1.0
    pk = [math.comb(n, i) / 2 ** n for i in range(n + 1)]
    return min(1.0, sum(p for p in pk if p <= pk[k] + 1e-15))


def cv_accuracy(X, Y, w0, folds: int = 5, seed: int = 0) -> tuple[float, float, int]:
    """Held-out accuracy on the decisive picks: the fitted weights' and the current weights' (each fold fitted on the
    rest; "same" picks are fitted on but not scored)."""
    idx = [i for i, y in enumerate(Y) if y != 0.5]
    if len(idx) < folds:
        return float("nan"), float("nan"), len(idx)
    rnd = random.Random(seed)
    rnd.shuffle(idx)
    hit_f = hit_0 = 0
    for k in range(folds):
        test = set(idx[k::folds])
        tr = [i for i in range(len(Y)) if i not in test]
        z = jm.fit([X[i] for i in tr], [Y[i] for i in tr], w0)
        for i in test:
            hit_f += (jm.predict(z, w0, X[i]) > 0.5) == (Y[i] == 1)
            s0 = sum(w * d for w, d in zip(w0, X[i]))
            hit_0 += (s0 > 0) == (Y[i] == 1) if s0 != 0 else 0.5
    return hit_f / len(idx), hit_0 / len(idx), len(idx)


def report(root: Path, picks_path: Path, out: Path | None) -> dict:
    pool = jm.load_pool(root)
    terms, base = jm.terms_of(pool)
    w0 = [base[t] for t in terms]
    picks = jm.load_picks(picks_path)
    rows = jm.rows_of(picks, pool, terms)
    X, Y = [r[0] for r in rows], [r[1] for r in rows]
    n_dec = sum(1 for y in Y if y != 0.5)
    print(f"{len(picks)} picks ({len(rows)} with term values on both sides, {n_dec} decisive, {len(rows) - n_dec} same)")
    res: dict = {"picks": len(picks), "fitted_on": len(rows), "decisive": n_dec, "current": base}
    if not rows:
        print("nothing to fit yet")
        return res
    z = jm.fit(X, Y, w0)
    sd = jm.laplace_sd(z, X, Y, w0)
    w = jm.weights_of(z, w0)
    beta = math.exp(z[0])
    # the current weights alone: how often their score's side is the one picked
    agree0 = [((sum(a * d for a, d in zip(w0, x)) > 0) == (y == 1)) for x, y in zip(X, Y) if y != 0.5 and sum(a * d for a, d in zip(w0, x)) != 0]
    print(f"the current weights pick his side in {sum(agree0)} of {len(agree0)} decisive picks"
          f" (p = {binom_p(sum(agree0), len(agree0)):.3f} against chance); beta {beta:.2f}")
    print()
    print(f"{'term':<11} {'now':>6} {'proposed':>9} {'factor':>7} {'±sd':>6}  {'agrees':>9}  verdict")
    lines = []
    for k, t in enumerate(terms):
        th, s = z[k + 1], sd[k + 1]
        n = sum(1 for x, y in zip(X, Y) if y != 0.5 and abs(x[k]) > 1e-6)
        a = sum(1 for x, y in zip(X, Y) if y != 0.5 and abs(x[k]) > 1e-6 and (x[k] > 0) == (y == 1))
        p = binom_p(a, n)
        if n == 0:
            verdict = "no evidence (no pick differed in it)"
        elif abs(th) > 2 * s and th > 0:
            verdict = "his picks want it weighed more"
        elif abs(th) > 2 * s:
            verdict = "his picks want it weighed less"
        elif n >= 8 and p < 0.05 and a / n > 0.5:
            verdict = "supported (he picks the side it prefers)"
        elif n >= 8 and p < 0.05:
            verdict = "contradicted (he picks the side it penalises)"
        else:
            verdict = "not settled"
        lines.append({"term": t, "now": base[t], "proposed": round(w[k], 4), "factor": round(math.exp(th), 3), "sd_log": round(s, 3),
                      "agrees": a, "differs": n, "p": round(p, 4), "verdict": verdict})
        print(f"{t:<11} {base[t]:>6g} {w[k]:>9.3f} {math.exp(th):>7.2f} {s:>6.2f}  {a:>4}/{n:<4}  {verdict}")
    acc_f, acc_0, n_cv = cv_accuracy(X, Y, w0)
    print()
    print(f"held-out accuracy (5-fold, {n_cv} decisive picks): fitted {acc_f:.0%}, current weights {acc_0:.0%}, chance 50%")
    worth = acc_f == acc_f and acc_f > acc_0
    print("the fitted weights predict his held-out picks better than the current ones: a proposal worth reading" if worth else
          "the fitted weights predict his held-out picks no better than the current ones: no change proposed yet")
    whys = [p for p in picks if p.get("why")]
    if whys:
        print(f"\n{len(whys)} picks said why:")
        for p in whys[-15:]:
            print(f"  {p['page']} {p['choice']}: {p['why']}")
    res.update(worth_proposing=worth, beta=beta, terms=lines, proposed={l["term"]: l["proposed"] for l in lines}, cv={"fitted": acc_f, "current": acc_0, "n": n_cv},
               note="A proposal (invariant 14): never applied by this script; the owner decides.")
    if out:
        out.write_text(json.dumps(res, indent=1))
        print(f"\nproposed weights written to {out}")
    return res


def simulate(root: Path, runs: int, seed: int) -> None:
    """A judge with weights of its own (the current ones, each moved by a random factor about the prior's size) picks
    on the real pool, its pairs chosen as the page chooses them; how close the fit comes, by the number of picks."""
    pool = jm.load_pool(root)
    terms, base = jm.terms_of(pool)
    w0 = [base[t] for t in terms]
    rnd = random.Random(seed)
    sizes = [10, 20, 40, 80, 160]
    print(f"{len(pool)} pages, {len(jm.candidates(pool))} pairs; {runs} simulated judges; columns: picks, rank agreement of the"
          " fitted weight factors with the judge's (on the terms the pool varies), held-out accuracy (the judge's own: its ceiling)")
    vk: set[int] = set()
    for pid, a, b in jm.candidates(pool):
        dd = jm.delta(pool, terms, pid, a, b)
        if dd:
            vk |= {k for k, d in enumerate(dd) if abs(d) > 1e-6}
    varied = sorted(vk)
    agg = {n: [] for n in sizes}
    for r in range(runs):
        th_true = [rnd.gauss(0, jm.TAU) for _ in terms]
        beta_true = 1.0
        z_true = [math.log(beta_true)] + th_true
        picks: list[dict] = []
        z = None
        while len(picks) < max(sizes):
            pr = jm.next_pair(pool, picks, z, rnd)
            if not pr:
                break
            pid, a, b = pr
            d = jm.delta(pool, terms, pid, a, b)
            p = jm.predict(z_true, w0, d) if d else 0.5
            picks.append({"page": pid, "left": a, "right": b, "choice": "left" if rnd.random() < p else "right"})
            if len(picks) % 10 == 0:
                rows = jm.rows_of(picks, pool, terms)
                z = jm.fit([x[0] for x in rows], [x[1] for x in rows], w0, iters=100)
            if len(picks) in sizes:
                rows = jm.rows_of(picks, pool, terms)
                X, Y = [x[0] for x in rows], [x[1] for x in rows]
                zf = jm.fit(X, Y, w0)
                rc = spearman([zf[k + 1] for k in varied], [th_true[k] for k in varied])
                # (held out: fresh pairs from the pool, the judge's expected agreement)
                test = rnd.sample(jm.candidates(pool), min(300, len(jm.candidates(pool))))
                acc = ceil = 0.0
                m = 0
                for pid, a, b in test:
                    dd = jm.delta(pool, terms, pid, a, b)
                    if not dd:
                        continue
                    pt = jm.predict(z_true, w0, dd)
                    pf = jm.predict(zf, w0, dd)
                    acc += pt if pf > 0.5 else 1 - pt
                    ceil += max(pt, 1 - pt)
                    m += 1
                agg[len(picks)].append((rc, acc / max(m, 1), ceil / max(m, 1)))
    for n in sizes:
        xs = agg[n]
        if xs:
            print(f"  {n:>4} picks: rank agreement {sum(x[0] for x in xs) / len(xs):.2f}, accuracy {sum(x[1] for x in xs) / len(xs):.0%} of a ceiling {sum(x[2] for x in xs) / len(xs):.0%}")


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for k, i in enumerate(o):
            r[i] = k
        return r
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    if n < 2:
        return float("nan")
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--picks", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--runs", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    root = Path(a.root)
    if a.simulate:
        return simulate(root, a.runs, a.seed)
    report(root, Path(a.picks) if a.picks else root / "picks.jsonl", Path(a.out) if a.out else root / "proposed-weights.json")


if __name__ == "__main__":
    main()
