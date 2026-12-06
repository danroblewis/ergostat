"""The page's colours as a viewer sees them: the stylesheet's tokens in each theme (read from styles/style.css, so a
token changed is a finding changed), contrast by WCAG 2 and by APCA, and colour difference (CIEDE2000) under the
commonest colour-vision deficiencies (Machado, Oliveira & Fernandes 2009). The reference is the gap study's script
(cvd.py); every constant here was checked against its source on 2026-12-05 (critic.py SOURCES)."""

from __future__ import annotations

import math
import re
from pathlib import Path

STYLE = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "styles" / "style.css"

# Machado, Oliveira & Fernandes 2009, severity 1.0 (dichromacy), applied to linear RGB (verified: the authors' page)
MACHADO = {
    "protan": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deutan": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "tritan": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}
# APCA, apca-w3 0.1.9 (verified: unpkg.com/apca-w3@0.1.9/src/apca-w3.js)
APCA = {"trc": 2.4, "r": 0.2126729, "g": 0.7151522, "b": 0.0721750, "normBG": 0.56, "normTXT": 0.57, "revTXT": 0.62,
        "revBG": 0.65, "blkThrs": 0.022, "blkClmp": 1.414, "scale": 1.14, "offset": 0.027, "loClip": 0.1,
        "deltaYmin": 0.0005}
# APCA's levels (verified: git.apcacontrast.com APCA_in_a_Nutshell): 60 for content text that is not body text, 45 for
# larger, heavier text (headlines; readtech: fonts over 36 px), 30 the least for any other text, 15 for non-text
LC_CONTENT, LC_LARGE, LC_SPOT, LC_NONTEXT = 60.0, 45.0, 30.0, 15.0


def tokens(style: Path = STYLE) -> dict:
    """{theme: {token: '#rrggbb'}} for light (:root) and dark (the stylesheet's dark block), as the page draws them."""
    text = style.read_text()
    light = dict(re.findall(r"^\s*--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", text.split("@media")[0], re.M))
    dark: dict = {}
    m = re.search(r'\[data-theme="dark"\][^{]*\{(.*?)\}', text, re.S)
    if m:
        dark = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", m.group(1)))
    return {"light": light, "dark": {**light, **dark}}


def rgb(h: str) -> list:
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _enc(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def simulate(c: list, kind: str) -> list:
    """The colour a viewer with ``kind`` (protan, deutan, tritan: dichromacy) sees."""
    m = MACHADO[kind]
    li = [_lin(x) for x in c]
    return [_enc(min(1.0, max(0.0, sum(m[i][j] * li[j] for j in range(3))))) for i in range(3)]


def lab(c: list) -> tuple:
    li = [_lin(x) for x in c]
    x = 0.4124 * li[0] + 0.3576 * li[1] + 0.1805 * li[2]
    y = 0.2126 * li[0] + 0.7152 * li[1] + 0.0722 * li[2]
    z = 0.0193 * li[0] + 0.1192 * li[1] + 0.9505 * li[2]

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x / 0.95047), f(y), f(z / 1.08883)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def de2000(a: tuple, b: tuple) -> float:
    """CIEDE2000 between two CIELAB colours."""
    L1, a1, b1 = a
    L2, a2, b2 = b
    cb = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(cb ** 7 / (cb ** 7 + 25 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1 = math.degrees(math.atan2(b1, a1p)) % 360
    h2 = math.degrees(math.atan2(b2, a2p)) % 360
    dl, dc = L2 - L1, c2p - c1p
    dh = 0 if c1p * c2p == 0 else (h2 - h1 if abs(h2 - h1) <= 180 else (h2 - h1 - 360 if h2 - h1 > 180 else h2 - h1 + 360))
    dH = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))
    lb, cbp = (L1 + L2) / 2, (c1p + c2p) / 2
    if c1p * c2p == 0:
        hb = h1 + h2
    elif abs(h1 - h2) <= 180:
        hb = (h1 + h2) / 2
    elif h1 + h2 < 360:
        hb = (h1 + h2 + 360) / 2
    else:
        hb = (h1 + h2 - 360) / 2
    t = (1 - 0.17 * math.cos(math.radians(hb - 30)) + 0.24 * math.cos(math.radians(2 * hb))
         + 0.32 * math.cos(math.radians(3 * hb + 6)) - 0.20 * math.cos(math.radians(4 * hb - 63)))
    dth = 30 * math.exp(-((hb - 275) / 25) ** 2)
    rc = 2 * math.sqrt(cbp ** 7 / (cbp ** 7 + 25 ** 7))
    sl = 1 + 0.015 * (lb - 50) ** 2 / math.sqrt(20 + (lb - 50) ** 2)
    sc, sh = 1 + 0.045 * cbp, 1 + 0.015 * cbp * t
    rt = -math.sin(math.radians(2 * dth)) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dH / sh) ** 2 + rt * (dc / sc) * (dH / sh))


def wcag(a: list, b: list) -> float:
    def y(c):
        li = [_lin(x) for x in c]
        return 0.2126 * li[0] + 0.7152 * li[1] + 0.0722 * li[2]
    hi, lo = max(y(a), y(b)), min(y(a), y(b))
    return (hi + 0.05) / (lo + 0.05)


def apca(text: list, bg: list) -> float:
    """APCA lightness contrast Lc of ``text`` on ``bg`` (negative: light text on a dark ground)."""
    k = APCA

    def ys(c):
        return k["r"] * c[0] ** k["trc"] + k["g"] * c[1] ** k["trc"] + k["b"] * c[2] ** k["trc"]

    def clamp(y):
        return y if y > k["blkThrs"] else y + (k["blkThrs"] - y) ** k["blkClmp"]
    t, b = clamp(ys(text)), clamp(ys(bg))
    if abs(b - t) < k["deltaYmin"]:
        return 0.0
    if b > t:
        s = (b ** k["normBG"] - t ** k["normTXT"]) * k["scale"]
        return 0.0 if s < k["loClip"] else (s - k["offset"]) * 100
    s = (b ** k["revBG"] - t ** k["revTXT"]) * k["scale"]
    return 0.0 if s > -k["loClip"] else (s + k["offset"]) * 100


def pair(theme_tokens: dict, a: str, b: str) -> dict:
    """Two tokens told apart: ΔE00 and ΔL* for normal vision and each dichromacy."""
    A, B = rgb(theme_tokens[a]), rgb(theme_tokens[b])
    out = {"normal": (de2000(lab(A), lab(B)), abs(lab(A)[0] - lab(B)[0]))}
    for kind in MACHADO:
        sa, sb = simulate(A, kind), simulate(B, kind)
        out[kind] = (de2000(lab(sa), lab(sb)), abs(lab(sa)[0] - lab(sb)[0]))
    return out
