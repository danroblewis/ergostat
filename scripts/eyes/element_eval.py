"""The eye models at ELEMENT level, checked and refitted on public eye data (scripts/eye_elements.py's output).

    python3 scripts/eyes/element_eval.py UEYES.jsonl MASSVIS.jsonl OUT.json

The page's element model (lib/layout/readers/eyes-elements.ts) in numpy: M1's share of the first 3 s over each element
(the fitted UEyes prior over the element and a margin of PAD px, times exp(M1's content utility)), M2's gaze chain with
the elements as states in reading order (row-major), started from M1's shares. Scored per held-out image and viewer
(30% of images and 30% of viewers held out, split by a hash of their ids) on

- first-visit order: Kendall tau-b, per test image, between the predicted order (expected fixations before the first on
  an element, within B = 15) and the observed mean first-visit index over the test viewers (never visited: B);
- reached within the glance: Brier score of P(the element is fixated within the first B fixations), per test viewer
  and element;

against: salience plus reading order (order: the reading order; reach: a logistic in reading rank, the count of
elements and the element's area, fitted on the training images and viewers); the panel split by area (the image as one
panel, its fixations split by area); M1 alone; the M2 chain alone (its own start). M2's chain is also refitted at
element level on UEyes' training images and viewers (a conditional logit over element-to-element moves, L-BFGS) and
scored the same way. MASSVIS is research-only: it is used to check, never to fit, and nothing from it is committed.
Fixation data is a model input only; nothing here runs in ergostat."""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import erf

UI = Path(__file__).resolve().parents[2] / "ergostat" / "web" / "ui" / "src" / "lib" / "layout" / "readers"
M1 = json.loads((UI / "m1-params.json").read_text())
M2 = json.loads((UI / "m2-params.json").read_text())
B = M2["B"]
DEG = 0.0213
PAD = 24.0
NUMBER = {"number", "bar-value", "latest"}
TEXT = {"title", "note", "empty", "header-cell", "cell", "unit", "label", "delta", "pane-head", "mark-label", "tick",
        "legend-entry", "said", "bar-label", "lane-label", "span-label", "node-label", "edge-label", "heading", "paragraph",
        "field-label", "field", "code", "button"} | NUMBER


def hfrac(s: str) -> float:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def load(path):
    out = []
    for line in open(path):
        d = json.loads(line)
        els = [e for e in d["elements"] if e["box"][2] > 0 and e["box"][3] > 0]
        if len(els) < 2:
            continue
        # (reading order: row-major by the element's top, 8 px rows, then its left)
        els.sort(key=lambda e: (round(e["box"][1] / 8), e["box"][0]))
        idx = {e["id"]: i for i, e in enumerate(els)}
        viewers = []
        for v in d["viewers"]:
            seq = [idx.get(f[4]) if f[4] is not None else None for f in v["fix"]]
            if len(seq) >= 3:
                viewers.append((str(v["subject"]), seq))
        if viewers:
            out.append({"image": d["image"], "W": float(d["size"][0]), "H": float(d["size"][1]), "els": els,
                        "boxes": np.array([e["box"] for e in els], float), "roles": [e["role"] for e in els], "viewers": viewers})
    return out


# ---- M1, as m1-attention.ts (the prior's mass over a box; the content utility)
def prior_mass(d, W, V, boxes):
    h = W / 2
    x0, y0 = np.clip(boxes[:, 0], 0, W), np.clip(boxes[:, 1], 0, V)
    x1, y1 = np.clip(boxes[:, 0] + boxes[:, 2], 0, W), np.clip(boxes[:, 1] + boxes[:, 3], 0, V)
    m = np.zeros(len(boxes))
    tot = 0.0
    for c in M1["prior"][d]:
        fx = lambda x: 0.5 * erf(((x - h) / h - c["mx"]) / (math.sqrt(2) * c["sx"]))
        fy = lambda y: 0.5 * erf(((y - V / 2) / h - c["my"]) / (math.sqrt(2) * c["sy"]))
        m += c["w"] * (fx(x1) - fx(x0)) * (fy(y1) - fy(y0))
        tot += c["w"] * (fx(W) - fx(0)) * (fy(V) - fy(0))
    return m / tot


def kind(role):
    return "number" if role in NUMBER else "text" if role in TEXT else "face" if role == "face" else "graphic"


def utility(d, roles, boxes, W):
    L = M1["logit"][d]
    u = np.zeros(len(roles))
    for i, r in enumerate(roles):
        k = kind(r)
        area = max(1.0, boxes[i, 2] * boxes[i, 3]) / (W * W)
        v = L[k] + L["beta"] * (math.log(area) - math.log(1e-3))
        if k not in ("graphic", "face"):
            v += L["delta"] * (math.log(max(1.0, boxes[i, 3]) / W) - math.log(0.015))
        v += L["gamma"] * M1["ink"].get(k if k != "face" else "graphic", 0.7)
        u[i] = v
    return u


def m1_share(img, pad=PAD):
    W, V, b = img["W"], img["H"], img["boxes"].copy()
    b[:, 0] -= pad; b[:, 1] -= pad; b[:, 2] += 2 * pad; b[:, 3] += 2 * pad
    m = prior_mass("3", W, V, b)
    w = m * np.exp(utility("3", img["roles"], img["boxes"], W))
    covered = prior_mass("3", W, V, img["boxes"]).sum()
    bg = max(1e-9, 1 - covered)
    return w / (bg + w.sum()), bg / (bg + w.sum())


# ---- M2, as m2-paths.ts chainOf
def features(img):
    b, W, H = img["boxes"], img["W"], img["H"]
    k = len(b)
    c = np.stack([b[:, 0] + b[:, 2] / 2, b[:, 1] + b[:, 3] / 2], 1)
    la = np.log(np.maximum(1, b[:, 2] * b[:, 3]) / (W * H))
    dx = c[None, :, 0] - c[:, None, 0]; dy = c[None, :, 1] - c[:, None, 1]
    d = np.hypot(dx, dy)
    dd = np.where(d > 0, d, 1)
    eye = np.eye(k, dtype=bool)
    nxt = np.zeros((k, k)); nxt[np.arange(k - 1), np.arange(1, k)] = 1
    prv = np.zeros((k, k)); prv[np.arange(1, k), np.arange(k - 1)] = 1
    top, bot, lef, rig = b[:, 1], b[:, 1] + b[:, 3], b[:, 0], b[:, 0] + b[:, 2]
    vo = np.maximum(0, np.minimum(bot[:, None], bot[None]) - np.maximum(top[:, None], top[None])) / np.maximum(1, np.minimum(b[:, 3][:, None], b[:, 3][None]))
    ho = np.maximum(0, np.minimum(rig[:, None], rig[None]) - np.maximum(lef[:, None], lef[None])) / np.maximum(1, np.minimum(b[:, 2][:, None], b[:, 2][None]))
    off = ~eye
    F = np.zeros((k, k, 10))
    F[..., 0] = la[None, :]
    F[..., 1] = d * DEG
    F[..., 2] = np.where(off & (d > 0), dx / dd, 0)
    F[..., 3] = np.where(off & (d > 0), dy / dd, 0)
    F[..., 4] = nxt
    F[..., 5] = prv
    F[..., 6] = (off & ((vo > 0.5) | (ho > 0.5))).astype(float)
    F[..., 7] = eye
    F[..., 8] = (c[:, 0] / W)[None, :]
    F[..., 9] = (c[:, 1] / H)[None, :]
    G = np.stack([la, c[:, 0] / W, c[:, 1] / H, (np.arange(k) == 0).astype(float), np.hypot(c[:, 0] - W / 2, c[:, 1] - H / 2) * DEG], 1)
    return F, G


def softmax_rows(U):
    U = U - U.max(-1, keepdims=True)
    E = np.exp(U)
    return E / E.sum(-1, keepdims=True)


def chain(img, beta, gamma):
    F, G = img.setdefault("_f", features(img))
    return softmax_rows(F @ beta), softmax_rows(G @ gamma)


def with_background(P, s0, bg):
    """The chain with a background state (the last): from anywhere the eye lands on no element with M1's background
    share, and from there goes to an element by M1's shares. UEyes: 45% of fixations land on no element."""
    k = len(s0)
    Q = np.zeros((k + 1, k + 1))
    Q[:k, :k] = (1 - bg) * P; Q[:k, k] = bg
    Q[k, :k] = (1 - bg) * s0; Q[k, k] = bg
    return Q, np.concatenate([(1 - bg) * s0, [bg]])


def reach_and_ttff(P, p0):
    """For each element j: P(fixated within B), E[min(T_j, B)]."""
    k = len(p0)
    r, t = np.zeros(k), np.zeros(k)
    for j in range(k):
        v = p0.copy(); v[j] = 0
        e = v.sum()
        for _ in range(B - 1):
            v = v @ P; v[j] = 0
            e += v.sum()
        r[j] = 1 - v.sum(); t[j] = e
    return r, t


# ---- the observed
def observed(img, viewers):
    k = len(img["els"])
    first = np.full((len(viewers), k), float(B))
    reached = np.zeros((len(viewers), k))
    for a, (_, seq) in enumerate(viewers):
        for n, e in enumerate(seq[:B]):
            if e is not None and first[a, e] == B:
                first[a, e] = n; reached[a, e] = 1
    return first.mean(0), reached


def kendall(a, b):
    a, b = np.asarray(a), np.asarray(b)
    i, j = np.triu_indices(len(a), 1)
    x, y = np.sign(a[i] - a[j]), np.sign(b[i] - b[j])
    c = ((x * y) > 0).sum(); d = ((x * y) < 0).sum()
    tx = ((x == 0) & (y != 0)).sum(); ty = ((y == 0) & (x != 0)).sum()
    den = math.sqrt((c + d + tx) * (c + d + ty))
    return (c - d) / den if den else 0.0


# ---- the refit of M2 at element level (UEyes, train images x train viewers)
def transitions(imgs, train_viewer):
    for img in imgs:
        for s, seq in img["viewers"]:
            if not train_viewer(s):
                continue
            prev = None
            for n, e in enumerate(seq[:B]):
                if e is None:
                    prev = None; continue
                if prev is None and n == 0:
                    yield img, None, e
                elif prev is not None:
                    yield img, prev, e
                prev = e


def refit(imgs, train_viewer):
    starts, moves = {}, {}
    for img, i, j in transitions(imgs, train_viewer):
        key = id(img)
        if i is None: starts.setdefault(key, (img, []))[1].append(j)
        else: moves.setdefault(key, (img, []))[1].append((i, j))

    def nll(theta):
        beta, gamma = theta[:10], theta[10:]
        ll, gb, gg = 0.0, np.zeros(10), np.zeros(5)
        for img, pairs in moves.values():
            F, G = img.setdefault("_f", features(img))
            P = softmax_rows(F @ beta)
            ii = np.array([p[0] for p in pairs]); jj = np.array([p[1] for p in pairs])
            ll += np.log(P[ii, jj] + 1e-300).sum()
            gb += F[ii, jj].sum(0) - np.einsum("nk,nkf->f", P[ii], F[ii])
        for img, js in starts.values():
            F, G = img.setdefault("_f", features(img))
            p0 = softmax_rows(G @ gamma)
            js = np.array(js)
            ll += np.log(p0[js] + 1e-300).sum()
            gg += G[js].sum(0) - len(js) * (p0 @ G)
        return -ll, -np.concatenate([gb, gg])
    x0 = np.array(M2["beta"] + M2["gamma"], float)
    r = minimize(nll, x0, jac=True, method="L-BFGS-B", options={"maxiter": 200})
    return r.x[:10], r.x[10:], -r.fun, sum(len(p) for _, p in moves.values())


def logistic_fit(X, y):
    def f(w):
        z = X @ w; p = 1 / (1 + np.exp(-z))
        return -(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12)).sum(), X.T @ (p - y)
    return minimize(f, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


def sr_features(img):
    k = len(img["els"]); b = img["boxes"]
    return np.stack([np.ones(k), np.arange(k) / k, np.full(k, math.log(k)), np.log(np.maximum(1, b[:, 2] * b[:, 3]) / (img["W"] * img["H"]))], 1)


def evaluate(imgs, test_img, test_viewer, train_viewer, refitted=None, sr=None):
    rows = {m: {"tau": [], "brier": []} for m in ("element model", "element model, no background", "element model, M2 refitted", "salience + reading order",
                                                    "panel split by area", "M1 alone", "M2 chain alone")}
    for img in imgs:
        if not test_img(img["image"]):
            continue
        vs = [v for v in img["viewers"] if test_viewer(v[0])]
        if not vs:
            continue
        mean_first, reached = observed(img, vs)
        if np.ptp(mean_first) == 0:
            continue
        k = len(img["els"])
        share, bg = m1_share(img)
        P, p0 = chain(img, np.array(M2["beta"]), np.array(M2["gamma"]))
        preds = {}
        s0 = share / share.sum() if share.sum() > 0 else p0
        r, t = reach_and_ttff(P, s0); preds["element model, no background"] = (t, r)
        Q, q0 = with_background(P, s0, bg)
        rb, tb = reach_and_ttff(Q, q0); preds["element model"] = (tb[:k], rb[:k])
        if refitted is not None:
            P2, _ = chain(img, refitted[0], refitted[1])
            Q2, q2 = with_background(P2, s0, bg)
            r2, t2 = reach_and_ttff(Q2, q2); preds["element model, M2 refitted"] = (t2[:k], r2[:k])
        rc, tc = reach_and_ttff(P, p0); preds["M2 chain alone"] = (tc, rc)
        preds["M1 alone"] = (-share, 1 - (1 - share) ** B)
        a = img["boxes"][:, 2] * img["boxes"][:, 3] / (img["W"] * img["H"])
        preds["panel split by area"] = (-a, 1 - (1 - np.minimum(1, a)) ** B)
        if sr is not None:
            preds["salience + reading order"] = (np.arange(k) - 1e-6 * a, 1 / (1 + np.exp(-(sr_features(img) @ sr))))
        for m, (order, pr) in preds.items():
            rows[m]["tau"].append(kendall(order, mean_first))
            rows[m]["brier"].extend(((pr[None, :] - reached) ** 2).ravel().tolist())
    out = {}
    for m, v in rows.items():
        if not v["tau"]:
            continue
        t, b = np.array(v["tau"]), np.array(v["brier"])
        out[m] = {"tau": round(float(t.mean()), 4), "tau_se": round(float(t.std(ddof=1) / math.sqrt(len(t))), 4), "images": len(t),
                  "brier": round(float(b.mean()), 4), "n": len(b)}
    # (paired per image: the element model's tau minus each other's, mean and SE)
    base = np.array(rows["element model"]["tau"])
    for m, v in rows.items():
        if m != "element model" and len(v["tau"]) == len(base) and len(base) > 1:
            d = base - np.array(v["tau"])
            out[m]["element model minus this, tau"] = [round(float(d.mean()), 4), round(float(d.std(ddof=1) / math.sqrt(len(d))), 4)]
    return out


def main(argv):
    ueyes, massvis, out = argv
    U, Mv = load(ueyes), load(massvis)
    test_img = lambda s: hfrac("img:" + s) < 0.3
    test_viewer = lambda s: hfrac("viewer:" + s) < 0.3
    train_viewer = lambda s: not test_viewer(s)
    train = [i for i in U if not test_img(i["image"])]
    beta, gamma, ll, n = refit(train, train_viewer)
    # (the salience + reading-order baseline's logistic, on UEyes' training images and viewers)
    X, y = [], []
    for img in train:
        vs = [v for v in img["viewers"] if train_viewer(v[0])]
        if not vs:
            continue
        _, reached = observed(img, vs)
        f = sr_features(img)
        for row in reached:
            X.append(f); y.append(row)
    sr = logistic_fit(np.concatenate(X), np.concatenate(y))
    res = {"ueyes": evaluate(U, test_img, test_viewer, train_viewer, (beta, gamma), sr),
           "massvis (check only, research licence)": evaluate(Mv, lambda s: True, test_viewer, train_viewer, (beta, gamma), sr),
           "refit": {"beta": [round(float(x), 4) for x in beta], "gamma": [round(float(x), 4) for x in gamma],
                     "transitions": n, "loglik": round(ll, 1), "dataset": "UEyes (CC BY 4.0) element level, train images x train viewers"},
           "split": "30% of images and 30% of viewers held out by a hash of their ids (MASSVIS: every image, the held-out viewers)",
           "B": B, "pad": PAD}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
