"""A rendering's PREDICTED elements, its data-ink and its eye characterisation, before it is drawn: the facts the page's
constraint model (z3page.py) reads per rendering and width. Pure, standard library.

Ported from the page's own code, the essentials only:

- the elements: lib/layout/elements/predict.ts, here from the same vocabulary skeleton (vocabulary.py ``skeleton``) and
  the answer's characteristics (characteristics.py): each element a role, a box (panel-relative), its words' characters
  and font, and ``data`` (its ink comes from the answer) or not (template: features.ts TEMPLATE_ROLES: a title, a note, a
  column's heading, an axis and its words, a field's label, a button);
- ink by area (features.ts ``inkArea``): words their ink box (characters x 0.52 of the font wide, 1.2 fonts tall), a
  stroke its length x width, a node its outline, a bar or a tile's number its ink box; containers none. Data-ink = data
  ink / all ink (docs/solver/findings/template-ink.md);
- the eye models over elements (lib/layout/readers/eyes-elements.ts): M1's prior mass (m1-params.json, UEyes, 3 s) and
  content utility as the start of M2's fitted gaze chain (m2-params.json) over the elements, with a background state,
  and the expected looks before the first lands on an answer element within the glance (E[min(T, B)]).

The owner (2026-12-06, by the coordinator): eye-tracking enters the model only as per-rendering characterisation
constants (this panel alone, on the first screen), never a whole-page loop inside the solve. So ``eyes(...)`` is run on
one panel's elements alone; what its neighbours do to it is not modelled here (z3page's optional measure-after
experiment does that, off by default)."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from . import catalogue as cat
from . import vocabulary as v

UI = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "lib" / "layout" / "readers"
CHAR_W, DIGIT_W, INK_H = 0.52, 0.56, 1.2           # predict.ts: a character's width, a digit's, a line's ink height
TEMPLATE_ROLES = {"title", "note", "header-cell", "tick", "axis", "field-label", "button"}
CONTAINERS = {"tile", "row", "pane", "plot", "header", "value", "drawing"}
THIN = {"edge", "line", "threshold", "axis", "spark"}


def _words(chars: float, font: float) -> tuple[float, float]:
    return max(0.0, chars) * font * CHAR_W, font * INK_H


def predict(component: str, opts: dict, form: str, chars: dict, w_px: float, title: str = "") -> dict:
    """The elements of ``component`` drawn in ``form`` at ``w_px`` wide: ``{h, els: [{id, role, box, data, ink, font,
    answer}]}`` (panel-relative boxes; ink in px^2). A component the vocabulary does not describe: its title and one
    data box (an estimate, said ``est``)."""
    kind, cfg, st = cat.inputs(component, opts, chars)
    els: list[dict] = []

    def add(id_, role, box, data, ink, font=0.0, answer=False):
        els.append({"id": id_, "role": role, "box": [round(x, 1) for x in box], "data": data, "ink": max(0.0, ink),
                    "font": font, "answer": answer})

    tw, th = _words(len(title or "x"), v.TEXT)
    if not kind:                                        # (rule-sized: a box of marks, no title row over it)
        h = 220.0
        add("marks", "marks", [0, 0, w_px, h], True, 0.08 * w_px * h, answer=True)
        return {"h": h, "els": els, "est": True}
    cfg = {**cfg, "title": title or "x"}
    try:
        sk = v.skeleton(kind, form, cfg, st, w_px)
    except Exception:
        return {"h": 0.0, "els": [], "est": True}
    parts = sk["parts"]
    for p in parts:
        if p.get("id") == "title":
            b = p["box"]
            ww = min(b[2], tw)
            add("title", "title", [b[0], b[1], ww, th], False, ww * th, v.TEXT)
    cols = [p for p in parts if str(p.get("id", "")).startswith("col:")]
    if kind in ("table", "decisions", "bars", "document"):
        colspec = {c["name"]: c for c in cat.table_columns(chars)} if kind in ("table", "bars") else {}
        means = {str(c.get("name")): float((c.get("chars") or {}).get("mean") or 4) for c in chars.get("column") or []}
        addresses = {str(c.get("name")) for c in chars.get("column") or [] if c.get("address")}
        # (a cell with no value is drawn as a dash: the absence of data, template ink; a column's share of empty cells)
        rows_n = max(1, int(chars.get("rows") or 0))
        empty = {str(c.get("name")): min(1.0, int(c.get("nulls") or 0) / rows_n) for c in chars.get("column") or []}
        if chars.get("shape") == "series":
            means = {"series": float(((chars.get("text") or {}).get("names") or {}).get("mean") or 10),
                     **{k: 4.0 for k in ("last", "avg", "min", "max")}}
        for c in cols:
            name = c["id"][4:]
            ww, hh = _words(len(name), v.TEXT_SM)
            ww = min(ww, c["box"][2])
            add(f"h:{name}", "header-cell", [c["box"][0], c["box"][1] + 6, ww, hh], False, ww * hh, v.TEXT_SM)
        rows = [p for p in parts if p.get("role") == "row"]
        for r in rows:
            for c in cols or [{"id": "col:text", "box": [0, 0, w_px, 0]}]:
                name = c["id"][4:]
                n = means.get(name, colspec.get(name, {}).get("chars", 8) * 0.6)
                ww, hh = _words(n, v.TEXT)
                ww = min(ww, max(0.0, c["box"][2] - v.CELL_PAD_R))
                e = empty.get(name, 0.0)
                if e < 1.0:
                    add(f"{r['id']}/{name}", "cell", [c["box"][0], r["box"][1] + 6, ww, hh], name not in addresses,
                        ww * hh * (1 - e), v.TEXT)     # (a column of page addresses: template ink, not data)
                if e > 0:
                    add(f"{r['id']}/{name}~", "cell", [c["box"][0], r["box"][1] + 6, ww, hh], False, ww * hh * e, v.TEXT)
        if kind in ("bars",):
            for r in rows:
                add(f"{r['id']}/bar", "bar", [w_px * 0.3, r["box"][1] + 3, w_px * 0.4, r["box"][3] - 6], True,
                    w_px * 0.4 * max(1.0, r["box"][3] - 6) * 0.5)
        if kind == "document":
            body = next((p for p in parts if p.get("role") in ("text", "value", "marks")), None)
            if body:
                b = body["box"]
                # (a definition, the model's own text (yaml, code, json): the page's template, not data to read)
                add("body", "text", b, chars.get("format") not in ("yaml", "code", "json"), b[2] * b[3] * 0.35, v.TEXT)
    elif kind == "log":
        n = min(v.LOG_NAT_CHARS, w_px / (v.TEXT * CHAR_W))
        for r in [p for p in parts if p.get("role") == "row"]:
            ww, hh = _words(n * 0.8, v.TEXT)
            add(f"{r['id']}/text", "cell", [r["box"][0], r["box"][1] + 6, min(ww, r["box"][2]), hh], True,
                min(ww, r["box"][2]) * hh, v.TEXT)
    elif kind == "stat":
        many = int(st.get("tiles") or 1) > 1
        font = v.TEXT_XL * (1.0 if many else 1.9)
        for p in parts:
            pid = str(p.get("id", ""))
            if pid.startswith("num"):
                ww, hh = _words(4, font)
                ww = min(ww, p["box"][2])
                add(pid, "number", [p["box"][0], p["box"][1], ww, hh], True, ww * hh * 0.6, font, answer=True)
            elif pid.startswith("label"):
                ww, hh = _words(10, v.TEXT_SM)
                add(pid, "label", [p["box"][0], p["box"][1], min(ww, p["box"][2]), hh], True,
                    min(ww, p["box"][2]) * hh, v.TEXT_SM)
            elif pid.startswith("spark"):
                add(pid, "spark", p["box"], True, p["box"][2] * 1.5)
    elif kind == "time-chart":
        series = int(st.get("series") or 1)
        for p in parts:
            pid, b = str(p.get("id", "")), p["box"]
            if pid.endswith(":plot"):
                for k in range(min(series, 12)):
                    add(f"{pid}/line{k}", "line", b, True, b[2] * 1.5 * 1.3)
                add(f"{pid}/latest", "latest", [b[0] + b[2] - 3, b[1] + b[3] / 2, 6, 6], True, 36, answer=True)
            elif pid.endswith(":ticks"):
                nt = max(2, min(5, int(b[3] // 36) + 1))
                ww, hh = _words(3, v.CANVAS_SM)
                for j in range(nt):
                    add(f"{pid}/{j}", "tick", [b[0] + b[2] - ww - 8, b[1] + j * b[3] / max(1, nt - 1), ww, hh], False,
                        ww * hh, v.CANVAS_SM)
            elif pid == "xaxis":
                add("xaxis", "axis", [b[0], b[1], b[2], 1], False, b[2])
                n = max(2, round(b[2] / 200))
                ww, hh = _words(5, v.TEXT_SM)
                for j in range(n):
                    add(f"xtick{j}", "tick", [b[0] + j * b[2] / n, b[1] + 4, ww, hh], False, ww * hh, v.TEXT_SM)
            elif pid == "legend" or pid.endswith(":head"):
                ww, hh = _words(min(b[2] / (v.TEXT_SM * CHAR_W), 14 * series), v.TEXT_SM)
                add(pid, "legend", [b[0], b[1], min(ww, b[2]), hh], True, min(ww, b[2]) * hh, v.TEXT_SM)
            elif pid.startswith("spark") and p.get("role") != "label":
                add(pid, "line", b, True, b[2] * 1.5, answer=True)
    elif kind == "diagram":
        d = next((p for p in parts if p.get("id") == "drawing"), None)
        if d:
            b = d["box"]
            k = v._drawing_scale(st, w_px)
            nodes, edges = int(chars.get("nodes") or 0), int(chars.get("edges") or 0)
            lab = float(((chars.get("text") or {}).get("labels") or {}).get("mean") or 10)
            nw, nh = (lab * v.DRAW_LABEL * CHAR_W + 16) * k, 28 * k
            cols_ = max(1, int(chars.get("layers") or 1))
            rows_ = max(1, math.ceil(nodes / cols_))
            idle = int(chars.get("idle_nodes") or 0)      # (the last ones: ergostat's upkeep and lone collectors,
            for i in range(nodes):                       #  drawn but carrying none of the page's data: template ink)
                cx = b[0] + (i % cols_ + 0.5) * b[2] / cols_
                cy = b[1] + (i // cols_ + 0.5) * b[3] / rows_
                box = [cx - nw / 2, cy - nh / 2, nw, nh]
                data = i < nodes - idle
                add(f"node{i}", "node", box, data, 2 * (nw + nh) * 1.5, v.DRAW_LABEL * k, answer=data)
                ww, hh = _words(lab, v.DRAW_LABEL * k)
                add(f"node{i}/label", "label", [cx - ww / 2, cy - hh / 2, ww, hh], data, ww * hh, v.DRAW_LABEL * k)
            span = math.hypot(b[2] / cols_, b[3] / rows_)
            for j in range(edges):
                add(f"edge{j}", "edge", [b[0], b[1], 1, 1], True, span * 1.5)
    else:                                               # (spans and the rest: their parts by role, an ESTIMATE: a
        for p in parts:                                 #  lane's bars a quarter of their box, its words their ink box)
            pid, b, role = str(p.get("id", "")), p["box"], p.get("role")
            if pid == "title" or b[2] <= 0 or b[3] <= 0:
                continue
            if role in ("marks", "row", "value"):
                add(pid, "bar", b, True, 0.25 * b[2] * b[3], answer=True)
            elif role in ("label", "text", "legend"):
                ww, hh = _words(min(b[2] / (v.TEXT_SM * CHAR_W), 16), v.TEXT_SM)
                add(pid, "label", [b[0], b[1], ww, hh], True, ww * hh, v.TEXT_SM)
            elif role in ("axis", "tick"):
                add(pid, "tick", b, False, b[2] * 1.0)
    hidden = sk.get("hidden") or {}
    if hidden.get("rows") or hidden.get("cols"):        # ("12 more", "N more columns when wider": template words)
        ww, hh = _words(14, v.TEXT_SM)
        add("more", "note", [0, sk["box"][3] - hh, ww, hh], False, ww * hh, v.TEXT_SM)
    for p in parts:
        if p.get("id") == "empty":
            ww, hh = _words(16, v.TEXT)
            add("empty", "empty", [p["box"][0], p["box"][1], ww, hh], True, ww * hh, v.TEXT)
    return {"h": float(sk["box"][3]), "els": els, "est": kind in v.ESTIMATED}


def data_ink(els: list[dict], within: tuple[float, float] | None = None) -> tuple[float, float]:
    """(data ink, template ink), px^2, of elements (cut to a box ``within`` = (w, h) from the top left)."""
    d = t = 0.0
    for e in els:
        if e["role"] in CONTAINERS:
            continue
        ink = e["ink"]
        if within and e["box"][1] >= within[1]:
            continue
        if e["data"] and e["role"] not in TEMPLATE_ROLES:
            d += ink
        else:
            t += ink
    return d, t


# ---- the eye models over one panel's elements (eyes-elements.ts essentials)

@lru_cache(maxsize=1)
def _params() -> tuple[dict, dict]:
    return json.loads((UI / "m1-params.json").read_text()), json.loads((UI / "m2-params.json").read_text())


def _erf(x: float) -> float:
    return math.erf(x)


def _prior_mass(W: float, V: float, box) -> float:
    """M1's prior mass of a box on the first screen (3 s): a mixture of anisotropic Gaussians in Clarke & Tatler's
    coordinates (origin the screen's centre, both axes over half its width), normalised over the screen."""
    m1, _ = _params()
    h = W / 2

    def mass(x0, x1, y0, y1):
        s = 0.0
        for c in m1["prior"]["3"]:
            fx = lambda x: 0.5 * _erf(((x - h) / h - c["mx"]) / (math.sqrt(2) * c["sx"]))   # noqa: E731
            fy = lambda y: 0.5 * _erf(((y - V / 2) / h - c["my"]) / (math.sqrt(2) * c["sy"]))   # noqa: E731
            s += c["w"] * (fx(x1) - fx(x0)) * (fy(y1) - fy(y0))
        return s
    z = mass(0, W, 0, V) or 1.0
    x, y, w, hh = box
    x0, x1 = max(0.0, x), min(W, x + w)
    y0, y1 = max(0.0, y), min(V, y + hh)
    return mass(x0, x1, y0, y1) / z if x1 > x0 and y1 > y0 else 0.0


_KIND = {"title": "text", "label": "text", "tick": "text", "legend": "text", "cell": "text", "header-cell": "text",
         "node": "text", "empty": "text", "note": "text", "text": "text", "number": "number", "latest": "number",
         "line": "graphic", "spark": "graphic", "edge": "graphic", "bar": "graphic", "marks": "graphic",
         "axis": "graphic"}


def _utility(e: dict, W: float) -> float | None:
    m1, _ = _params()
    k = _KIND.get(e["role"])
    if not k:
        return None
    L = m1["logit"]["3"]
    b = e["box"]
    u = L[k] + L["beta"] * (math.log(max(1.0, b[2] * b[3]) / (W * W)) - math.log(1e-3))
    if k != "graphic":
        lh = min(b[3], 1.5 * e["font"]) if e.get("font") else b[3]
        u += L["delta"] * (math.log(max(1.0, lh) / W) - math.log(0.015))
    return u + L["gamma"] * m1["ink"][k]


def eyes(els: list[dict], W: float, V: float, x0: float = 0.0, y0: float = 0.0, most: int = 48) -> dict:
    """One panel's elements placed at (x0, y0) on a first screen W x V, alone: ``looks`` (expected fixations before
    the first on an answer element, within the glance B, E[min(T, B)]), ``answer_top`` (px from the panel's top to its
    first answer element), ``numbers`` (large numbers it draws: competing answers for the eye)."""
    _, m2 = _params()
    B = int(m2["B"])
    nodes = [e for e in els if e["role"] in _KIND and e["box"][2] > 0 and e["box"][3] > 0][:most]
    answers = [i for i, e in enumerate(nodes) if e["answer"]] or \
        [i for i, e in enumerate(nodes) if e["role"] not in ("title", "note")]
    numbers = sum(1 for e in els if e["role"] == "number" and (e.get("font") or 0) >= 24)
    top = min((nodes[i]["box"][1] for i in answers), default=None)
    if not nodes or not answers:
        return {"looks": float(B), "answer_top": top, "numbers": numbers}
    boxes = [[e["box"][0] + x0, e["box"][1] + y0, e["box"][2], e["box"][3]] for e in nodes]
    # M1 shares as the chain's start, with the background as an outside option
    w = []
    cov = 0.0
    for e, b in zip(nodes, boxes):
        if b[1] >= V:
            w.append(0.0)
            continue
        m = _prior_mass(W, V, [b[0] - 24, b[1] - 24, b[2] + 48, b[3] + 48])
        u = _utility({**e, "box": b}, W)
        cov += m
        w.append(m * math.exp(u) if u is not None else 0.0)
    bg = max(1e-9, 1 - cov)
    s = sum(w)
    if s <= 0:
        return {"looks": float(B), "answer_top": top, "numbers": numbers}
    bgshare = min(0.95, bg / (bg + s))
    k = len(nodes)
    beta, H = m2["beta"], V
    c = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for b in boxes]
    la = [math.log(max(1.0, b[2] * b[3]) / (W * H)) for b in boxes]
    P = [[0.0] * k for _ in range(k)]
    for i in range(k):
        u = []
        for j in range(k):
            dx, dy = c[j][0] - c[i][0], c[j][1] - c[i][1]
            d = math.hypot(dx, dy)
            x = beta[0] * la[j] + beta[1] * d * 0.0213 + beta[8] * c[j][0] / W + beta[9] * c[j][1] / H
            if i == j:
                x += beta[7]
            else:
                if d > 0:
                    x += beta[2] * dx / d + beta[3] * dy / d
                if j == i + 1:
                    x += beta[4]
                if j == i - 1:
                    x += beta[5]
                a, bb = boxes[i], boxes[j]
                vo = max(0, min(a[1] + a[3], bb[1] + bb[3]) - max(a[1], bb[1])) / max(1, min(a[3], bb[3]))
                ho = max(0, min(a[0] + a[2], bb[0] + bb[2]) - max(a[0], bb[0])) / max(1, min(a[2], bb[2]))
                if vo > 0.5 or ho > 0.5:
                    x += beta[6]
            u.append(x)
        mx = max(u)
        ex = [math.exp(x - mx) for x in u]
        z = sum(ex)
        P[i] = [(1 - bgshare) * x / z for x in ex]
    p0 = [(1 - bgshare) * x / s for x in w]
    tgt = set(answers)
    # E[min(T, B)] with the targets absorbing; the background state returns by p0
    vv = [0.0 if i in tgt else p0[i] for i in range(k)]
    vb = bgshare
    e = sum(vv) + vb
    for _ in range(1, B):
        nv = [0.0] * k
        for i in range(k):
            if vv[i]:
                row = P[i]
                for j in range(k):
                    nv[j] += vv[i] * row[j]
        nb = bgshare * (sum(vv) + vb)
        for j in range(k):
            nv[j] += vb * p0[j]
            if j in tgt:
                nv[j] = 0.0
        vv, vb = nv, nb
        e += sum(vv) + vb
    return {"looks": round(e, 2), "answer_top": top, "numbers": numbers}
