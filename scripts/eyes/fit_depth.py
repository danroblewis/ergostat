"""Fit the glance's scroll-depth model on GazeMining (Menges 2020, Zenodo 5031618, public domain; gm_depth.py's rows):
D(t), the deepest scroll by t in viewport heights. A reader who scrolls at all (1 - q0; q0 = 0 here: the participants
were told to explore each page) starts at S ~ Exp(mean tau) after the page shows, then goes down at a rate r ~ Exp(mean
rho) viewport heights a second: P(D(t) >= d) = (1 - q0) * int_0^t f_S(s) exp(-d / (rho (t - s))) ds.
Scored: Brier of P(D(t) >= d), d in {0.01, 0.25, 0.5, 1, 2}, t on a grid up to 15 s (the owner's glance is 5-15 s);
leave one participant out; baseline: the one-screen assumption (P = 0 for every d > 0)."""
import json, math, sys
rows = json.load(open(sys.argv[1]))
GRID = [2, 4, 5.6, 7, 10, 15]
DS = [0.01, 0.25, 0.5, 1, 2]

def p_depth(t, d, tau, rho, q0=0.0, n=96):
    if d <= 0: return 1.0
    h = t / n; s = 0.0
    for i in range(n):
        u = (i + 0.5) * h
        s += math.exp(-u / tau) / tau * math.exp(-d / (rho * (t - u))) * h
    return (1 - q0) * s

def items(rs):
    for r in rs:
        for t in GRID:
            if r["span"] < t: continue
            for d in DS:
                yield t, d, 1 if r["deep"][str(t)] >= d else 0

def brier(rs, tau, rho):
    e = [(p_depth(t, d, tau, rho) - y) ** 2 for t, d, y in items(rs)]
    return sum(e) / len(e), len(e)

def base(rs):
    e = [y for t, d, y in items(rs)]
    return sum(e) / len(e)

TAUS = [2 * 1.1 ** i for i in range(30)]
RHOS = [0.005 * 1.15 ** i for i in range(45)]
def fit(rs):
    best = None
    for tau in TAUS:
        for rho in RHOS:
            b = brier(rs, tau, rho)[0]
            if best is None or b < best[0]: best = (b, tau, rho)
    return best[1], best[2]

ps = sorted({r["p"] for r in rows})
lo = []
for p in ps:
    tr = [r for r in rows if r["p"] != p]; te = [r for r in rows if r["p"] == p]
    tau, rho = fit(tr)
    b, n = brier(te, tau, rho)
    lo.append({"held_out": p, "tau": round(tau, 3), "rho": round(rho, 4), "brier": round(b, 5), "baseline": round(base(te), 5), "n": n})
tau, rho = fit(rows)
B = sum(x["brier"] * x["n"] for x in lo) / sum(x["n"] for x in lo)
B0 = sum(x["baseline"] * x["n"] for x in lo) / sum(x["n"] for x in lo)
# per-session bootstrap-free SE of the gain: per held-out item differences
diffs = []
for x in lo:
    p = x["held_out"]; te = [r for r in rows if r["p"] == p]
    for t, d, y in items(te):
        diffs.append(y - (p_depth(t, d, x["tau"], x["rho"]) - y) ** 2)
m = sum(diffs) / len(diffs)
se = (sum((v - m) ** 2 for v in diffs) / (len(diffs) - 1)) ** 0.5 / len(diffs) ** 0.5
out = {"tau": round(tau, 3), "rho": round(rho, 4), "lopo": lo, "brier": round(B, 5), "baseline": round(B0, 5), "gain": round(B0 - B, 5),
       "gain_se_items": round(se, 5), "n_items": len(diffs), "n_sessions": len(rows),
       "table": {str(t): {"observed": [round(sum(1 for r in rows if r["span"] >= t and r["deep"][str(t)] >= d) / sum(1 for r in rows if r["span"] >= t), 3) for d in DS],
                          "fitted": [round(p_depth(t, d, tau, rho), 3) for d in DS]} for t in GRID}, "ds": DS}
json.dump(out, open(sys.argv[2], "w"), indent=1)
print(json.dumps({k: v for k, v in out.items() if k != "table"}))
for t, v in out["table"].items(): print(t, v)
