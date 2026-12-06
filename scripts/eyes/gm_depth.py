"""GazeMining: the deepest scroll by time t (in viewport heights) per session, from the first gaze on the page."""
import json, glob, os, sys
root = sys.argv[1]
GRID = [2, 4, 5.6, 7, 10, 15, 30]
rows = []
for f in sorted(glob.glob(os.path.join(root, "p*", "*.json"))):
    d = json.load(open(f)); ev = d["Events"]
    geo = next(e for e in ev if e["type"] == "webviewGeometry"); V = geo["height"]
    end = min([s["qtVideoTs"] for s in d["States"] if s["type"] in ("beforeUnload", "loadStarted") and s["qtVideoTs"] > 500] + [10**12])
    sc = sorted((e["qtVideoTs"], e["scrollY"]) for e in ev if e["type"] in ("qtScroll", "jsScroll") and "scrollY" in e and e["qtVideoTs"] < end)
    gz = [g["qtVideoTs"] for g in d["Gaze"] if g["qtVideoTs"] < end and ((g.get("leftY") or 0) > 0 or (g.get("rightY") or 0) > 0)]
    t0 = gz[0]; span = (min(end, gz[-1]) - t0) / 1000
    deep = {t: max([s for ts, s in sc if ts <= t0 + t * 1000] + [0]) / V for t in GRID}
    first = next(((ts - t0) / 1000 for ts, s in sc if s > 0), None)
    rows.append({"p": f.split(os.sep)[-2], "span": span, "deep": deep, "first": first, "t0": t0 / 1000})
json.dump(rows, open(sys.argv[2], "w"))
print("t0 (s from recording start to first gaze) median", sorted(r["t0"] for r in rows)[24])
print("first scroll from first gaze: ", sorted(round(r["first"], 1) if r["first"] is not None else 999 for r in rows))
for t in GRID:
    xs = sorted(r["deep"][t] for r in rows if r["span"] >= t)
    n = len(xs)
    print(t, "n", n, "P(any)", round(sum(x > 0 for x in xs) / n, 2), "P(>=.25)", round(sum(x >= .25 for x in xs) / n, 2), "P(>=.5)", round(sum(x >= .5 for x in xs) / n, 2),
          "P(>=1)", round(sum(x >= 1 for x in xs) / n, 2), "P(>=2)", round(sum(x >= 2 for x in xs) / n, 2), "median", round(xs[n // 2], 2))
