"""M7 comfort, the post-paint critic (ARCHITECTURE §4.3 M7, comfort.md §9.2): the edge density the page solver
PREDICTED for the first screen (lib/layout/readers/m7-comfort.ts, from the layout and the components' skeletons)
against the edge density MEASURED on the rendered page, panel by panel. The residual is evidence (invariant 7): a
component whose drawn ink drifts from its profile shows here, and its profile is refitted.

Standard library only: a PNG decoder (8-bit RGB or RGBA, not interlaced: what a browser's screenshot is) and the
same Canny-like edge map the profile was fitted to and the human link was tested with (offline, numpy/scipy:
Gaussian σ 0.8 truncated at 4σ with reflected borders, Sobel, magnitude / 4, thinned along the dominant axis, kept
above 0.08 of the luminance range). Off the critical path: a 1280 × 780 first screen takes seconds.

    from ergostat.layout import comfort
    f = comfort.critic(png_bytes, geometry, rects, grid, titles)   # geometry: lib/layout/geometry.ts as JSON
    f["measured"], f["predicted"], f["residual"], f["panels"]
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

PARAMS = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "lib" / "layout" / "readers" / "m7-params.json"
T_EDGE = 0.08
SIGMA = 0.8


def params() -> dict:
    return json.loads(PARAMS.read_text())


# ---------------------------------------------------------------------------------------------------------------
# PNG (stdlib)

def decode_png(data: bytes, max_rows: int | None = None) -> tuple[int, int, list[list[float]]]:
    """Width, height and the luminance rows (0..1, Rec. 709 weights on the 8-bit values) of an 8-bit RGB or RGBA,
    non-interlaced PNG; only the first ``max_rows`` rows when given."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, idat = 8, []
    w = h = depth = ctype = inter = 0
    while pos < len(data):
        n, = struct.unpack(">I", data[pos:pos + 4]); kind = data[pos + 4:pos + 8]; body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    assert depth == 8 and ctype in (2, 6) and inter == 0, f"PNG kind not read here: depth {depth}, colour type {ctype}"
    bpp = 3 if ctype == 2 else 4
    stride = w * bpp
    rows_wanted = h if max_rows is None else min(h, max_rows)
    raw = zlib.decompressobj().decompress(b"".join(idat), (stride + 1) * rows_wanted)
    prev = bytearray(stride)
    out: list[list[float]] = []
    for r in range(rows_wanted):
        f = raw[r * (stride + 1)]
        cur = bytearray(raw[r * (stride + 1) + 1:(r + 1) * (stride + 1)])
        if f == 1:
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                cur[i] = (cur[i] + ((cur[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = cur
        R, G, B = cur[0::bpp], cur[1::bpp], cur[2::bpp]
        out.append([(0.2126 * x + 0.7152 * y + 0.0722 * z) / 255.0 for x, y, z in zip(R, G, B)])
    return w, rows_wanted, out


# ---------------------------------------------------------------------------------------------------------------
# the edge map (the same as the offline numpy one)

def _kernel(sigma: float = SIGMA) -> list[float]:
    r = int(4.0 * sigma + 0.5)
    k = [math.exp(-0.5 * (i / sigma) ** 2) for i in range(-r, r + 1)]
    s = sum(k)
    return [x / s for x in k]


def _reflect(i: int, n: int) -> int:
    # scipy's "reflect": d c b a | a b c d | d c b a
    while i < 0 or i >= n:
        i = -i - 1 if i < 0 else 2 * n - i - 1
    return i


def _conv_rows(img: list[list[float]], k: list[float]) -> list[list[float]]:
    r = len(k) // 2
    out = []
    for row in img:
        n = len(row)
        pad = [row[_reflect(i, n)] for i in range(-r, 0)] + row + [row[_reflect(i, n)] for i in range(n, n + r)]
        out.append([sum(k[j] * pad[i + j] for j in range(len(k))) for i in range(n)])
    return out


def _transpose(img):
    return [list(c) for c in zip(*img)]


def edges(L: list[list[float]]) -> list[list[bool]]:
    """Canny-like edges of a luminance image (rows of floats 0..1)."""
    k = _kernel()
    g = _transpose(_conv_rows(_transpose(_conv_rows(L, k)), k))
    H, W = len(g), len(g[0])
    rf = lambda i, n: _reflect(i, n)
    mag = [[0.0] * W for _ in range(H)]
    ax = [[0.0] * W for _ in range(H)]
    ay = [[0.0] * W for _ in range(H)]
    for y in range(H):
        up, mid, dn = g[rf(y - 1, H)], g[y], g[rf(y + 1, H)]
        for x in range(W):
            xl, xr = rf(x - 1, W), rf(x + 1, W)
            gx = (up[xr] - up[xl]) + 2 * (mid[xr] - mid[xl]) + (dn[xr] - dn[xl])
            gy = (dn[xl] - up[xl]) + 2 * (dn[x] - up[x]) + (dn[xr] - up[xr])
            mag[y][x] = math.hypot(gx, gy) / 4.0
            ax[y][x], ay[y][x] = abs(gx), abs(gy)
    E = [[False] * W for _ in range(H)]
    for y in range(H):
        m = mag[y]
        mu, md = mag[(y - 1) % H], mag[(y + 1) % H]      # (np.roll wraps around)
        for x in range(W):
            v = m[x]
            if v <= T_EDGE:
                continue
            if ax[y][x] >= ay[y][x]:
                ok = v >= m[(x - 1) % W] and v >= m[(x + 1) % W]
            else:
                ok = v >= mu[x] and v >= md[x]
            E[y][x] = ok
    return E


def density(E: list[list[bool]], box) -> float:
    """The share of edge pixels in a box (x, y, w, h), clipped to the image."""
    x, y, w, h = (int(round(v)) for v in box)
    H, W = len(E), len(E[0]) if E else 0
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return sum(sum(r[x0:x1]) for r in E[y0:y1]) / ((x1 - x0) * (y1 - y0))


# ---------------------------------------------------------------------------------------------------------------
# the prediction (the same as readers/m7-comfort.ts)

TEXT = {"title", "text", "label", "value", "number", "tick", "legend"}
GROUPS = ("text", "marks", "drawing", "row", "axis", "est")


def _group(role: str, kind: str, est) -> str:
    if est == "frame":
        return "est"
    if role in TEXT:
        return "text"
    if role in ("marks", "node"):
        return "drawing" if kind in ("diagram", "graph") else "marks"
    if role == "row":
        return "row"
    if role == "axis":
        return "axis"
    return "text"


def profile_of(panel: dict, title: str = "", fold: float = math.inf) -> dict:
    """The area (px²) each role group covers in a panel, above ``fold`` when given."""
    x, y, w, h = panel["box"]
    fr = {g: 0.0 for g in GROUPS}
    ylim = min(y + h, fold)
    if ylim <= y:
        return fr
    for q in panel["parts"]:
        qx, qy, qw, qh = q["box"]
        a = max(0.0, min(x + w, qx + qw) - max(x, qx)) * max(0.0, min(ylim, qy + qh) - max(y, qy))
        g = _group(q["role"], panel.get("kind", ""), q.get("est"))
        if q["role"] == "title":
            a = min(a, 7 * len(title) * (qh or 19))
        if g == "text" and q.get("font"):
            a *= 14 / q["font"]
        fr[g] += a
    return fr


def edges_of(panel: dict, title: str = "", fold: float = math.inf, p: dict | None = None) -> float:
    if panel["box"][1] >= fold:
        return 0.0
    c = (p or params())["coef"]
    fr = profile_of(panel, title, fold)
    return max(0.0, sum(c.get(g, 0.0) * fr[g] for g in GROUPS) + c.get("width", 0.0) * panel["box"][2])


def density_of(panel: dict, title: str = "", p: dict | None = None) -> float:
    return edges_of(panel, title, math.inf, p) / max(1.0, panel["box"][2] * panel["box"][3])


def predicted(geometry: dict, titles: dict, p: dict | None = None) -> dict:
    """The first screen's predicted edge density and each panel's density."""
    p = p or params()
    F = max(1, min(geometry.get("fold", p["fold"]), p["fold"]))
    tot, panels = 0.0, {}
    for q in geometry["panels"]:
        if q["box"][1] >= F:
            continue
        tot += edges_of(q, titles.get(q["id"], ""), F, p)
        panels[q["id"]] = density_of(q, titles.get(q["id"], ""), p)
    return {"density": tot / max(1, geometry["width"] * F), "panels": panels}


def count(E: list[list[bool]], box) -> int:
    """Edge pixels in a box (x, y, w, h), clipped to the image."""
    x, y, w, h = (int(round(v)) for v in box)
    H, W = len(E), len(E[0]) if E else 0
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    return sum(sum(r[x0:x1]) for r in E[y0:y1]) if x1 > x0 and y1 > y0 else 0


def critic(png: bytes, geometry: dict, rects: list[dict], grid: dict, titles: dict, fold: int | None = None) -> dict:
    """Predicted against measured: the first screen of the page's grid (density), and each panel drawn on it (its
    edges in its DOM rect, against its predicted edges scaled to its drawn width: a grid row's stretch below a short
    panel is white and adds none)."""
    p = params()
    F = fold or p["fold"]
    gx, gy = int(round(grid["x"])), int(round(grid["y"]))
    W, H, L = decode_png(png, max_rows=gy + F + 4)
    E = edges(L)
    meas = density(E, (gx, gy, grid["w"], F))
    pred = predicted(geometry, titles, p)
    byId = {q["id"]: q for q in geometry["panels"]}
    panels = []
    for r in rects:
        q = byId.get(r["id"])
        if q is None or r["y"] + r["h"] > H or q["box"][2] <= 0:
            continue
        m = count(E, (r["x"], r["y"], r["w"], r["h"]))
        e = edges_of(q, titles.get(r["id"], ""), math.inf, p) * r["w"] / q["box"][2]
        panels.append({"id": r["id"], "measured": m, "predicted": e, "ratio": (m + 1) / (e + 1)})
    panels.sort(key=lambda q: (-abs(math.log(q["ratio"])), q["id"]))
    return {"measured": meas, "predicted": pred["density"], "residual": meas - pred["density"], "ceiling": p["ceiling"],
            "panels": panels,
            "says": f"first screen edge density measured {1000 * meas:.0f}‰, predicted {1000 * pred['density']:.0f}‰"
                    + (f"; most off: {panels[0]['id']} (measured {panels[0]['ratio']:.1f}× its prediction)" if panels else "")}
