"""Public eye-tracking data at ELEMENT level, for fitting and validating the eye models (M1 attention, M2 paths) inside
panels: each image's elements (role, box or polygon) and each viewer's fixations, each fixation assigned to the
element it lands in (the smallest that holds it; within a margin of the nearest when none does). The roles are
ergostat's (ergostat/web/ui/src/lib/layout/elements/types.ts), so a fitted weight per role reads the same on the page.

Standard library only. The data is downloaded by hand into its own folder (never into the repository) and is
untrusted: read as data, never run. Nothing from a research-only set is committed or shipped.

Datasets (licences as their hosts state them):

| set | what is there at element level | licence | use |
|---|---|---|---|
| UEyes (Jiang et al. CHI 2023; zenodo 8010312) | 1,980 UI screenshots, 62 viewers, raw Gazepoint fixations; no element boxes in the release, so text lines and faces from Apple Vision (the M1 fit's `ueyes_seg.jsonl`) | CC BY 4.0 | fit and ship |
| MASSVIS eye tracking (Borkin, Bylinskii et al. InfoVis 2015; github massvis/eyetracking, massvis/dataset) | 393 visualisations, 33 viewers, fixations (encoding 10 s, recognition 2 s) and hand-drawn element polygons (title, label, axis, legend, data: bars, line, points, annotation, pictogram ...) | research and educational use only; no redistribution | internal validation only, never fitted for shipping, nothing committed |
| WebSaliency (Chakraborty et al. 2022) | 450 web pages at 1280x720, 41 viewers, 5 s scanpaths; no element boxes, so the M2 fit's XY-cut blocks (coarse) | none found | internal validation only |
| FiWI (Shen & Zhao 2014) | 149 pages, 11 viewers; no element boxes | none stated | internal validation only (not loaded here) |
| SalChartQA (Wang et al. CHI 2024; DaRUS 10.18419/darus-3884) | question-driven BubbleView on 3,000 charts; no element boxes | non-commercial research | not obtained |
| GazeMining (Menges et al.; zenodo 4737774) | dynamic web pages with gaze, a segmentation by visual change (4.7 GB) | CC0 | not obtained (the one CC0 set with scrolling; worth it for the fold) |

usage:
  python3 -I scripts/eye_elements.py ueyes  --images DIR --fixations fix_raw.json --seg ueyes_seg.jsonl --out OUT.jsonl
  python3 -I scripts/eye_elements.py massvis --root DIR (holding elementLabels/ and fixationsByVis/) --out OUT.jsonl
  python3 -I scripts/eye_elements.py websaliency --scanpaths FILE.json [FILE.json ...] --aois ws_aois.json --out OUT.jsonl
  python3 -I scripts/eye_elements.py summary OUT.jsonl

Each output line: {"dataset", "licence", "shippable", "image", "size": [w, h], "elements": [{"id", "role", "label",
"box": [x, y, w, h], "poly"?: [[x, y], ...]}], "viewers": [{"subject", "phase", "fix": [[t_ms, dur_ms, x, y, element id or
null], ...]}]}. Coordinates in the image's own pixels.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import struct
import sys
from collections import defaultdict

# ---- MASSVIS's element names as ergostat's roles (the first word, then what is in brackets)
MASSVIS_ROLES = [
    (r"^text \(title\)", "title"), (r"^text \(header row\)", "header-cell"), (r"^text \(axis label\)", "label"),
    (r"^text \(label\)", "label"), (r"^text \(paragraph\)", "paragraph"), (r"^text \(source\)", "note"), (r"^text", "paragraph"),
    (r"^annotation \(arrow\)", "mark"), (r"^annotation", "mark-label"), (r"^legend", "legend"), (r"^axis", "axis"),
    (r"^data \(bars", "bar"), (r"^data \((line|area)", "line"), (r"^data \((points|circle)", "line"), (r"^data \(table", "cell"),
    (r"^data \((map|diagram|tree/network|grid/matrix)", "node"), (r"^data", "plot"),
    (r"^graphical element", "mark"), (r"^object", "mark"),
]


def massvis_role(name: str) -> str:
    for pat, role in MASSVIS_ROLES:
        if re.search(pat, name.strip().lower()):
            return role
    return "mark"


def image_size(path: str) -> tuple[int, int]:
    """An image's width and height from its header, PNG or JPEG (no imaging library)."""
    with open(path, "rb") as f:
        head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if head[:2] != b"\xff\xd8":
            raise ValueError(f"not a PNG or JPEG: {path}")
        f.seek(2)
        while True:
            m = f.read(4)
            if len(m) < 4 or m[0] != 0xFF:
                raise ValueError(f"no frame header: {path}")
            if 0xC0 <= m[1] <= 0xCF and m[1] not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", f.read(5)[1:5])
                return w, h
            f.seek(struct.unpack(">H", m[2:4])[0] - 2, 1)


def bbox(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def in_poly(x, y, poly) -> bool:
    inside, n = False, len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def assign(x: float, y: float, elements: list[dict], margin: float = 0.0):
    """The element a fixation lands in: the smallest that holds it (a polygon's inside, else a box's); none holds it:
    the nearest within `margin` px (a fixation is a degree wide; the tracker's error is about as much), else None."""
    best, area = None, float("inf")
    for e in elements:
        bx, by, bw, bh = e["box"]
        if not (bx <= x <= bx + bw and by <= y <= by + bh):
            continue
        if "poly" in e and not in_poly(x, y, e["poly"]):
            continue
        if bw * bh < area:
            best, area = e["id"], bw * bh
    if best is not None or margin <= 0:
        return best
    near, dist = None, margin
    for e in elements:
        bx, by, bw, bh = e["box"]
        d = ((max(bx - x, 0, x - bx - bw)) ** 2 + (max(by - y, 0, y - by - bh)) ** 2) ** 0.5
        if d <= dist:
            near, dist = e["id"], d
    return near


# ---- UEyes: text lines and faces (Apple Vision, the M1 fit's segmentation) and the raw Gazepoint fixations
def is_number(s: str) -> bool:
    d, a = sum(c.isdigit() for c in s), sum(c.isalpha() for c in s)
    return d >= 1 and d >= 2 * a


def load_ueyes(images: str, fixations: str, seg: str, margin: float = 20.0):
    parts = {}
    for line in open(seg):
        r = json.loads(line)
        if "error" in r:
            continue
        els = []
        for i, p in enumerate(r.get("parts", [])):
            role = "mark" if p["kind"] == "face" else "number" if is_number(p.get("s", "")) else "label"
            els.append({"id": f"e{i}", "role": role, "label": p["kind"], "chars": len(p.get("s", "")), "box": [p["x"], p["y"], p["w"], p["h"]]})
        parts[r["image"]] = els
    by = defaultdict(lambda: defaultdict(list))
    for m, part, i, start, dur, sx, sy, _on in json.load(open(fixations)):
        by[m][part].append((i, start, dur, sx, sy))
    for m, viewers in sorted(by.items()):
        if m not in parts or not os.path.exists(os.path.join(images, m)):
            continue
        W, H = image_size(os.path.join(images, m))
        # (the display showed each screenshot scaled to fit a 1920x1200 screen, centred: the M1 fit's mapping)
        sc = min(1920 / W, 1200 / H)
        ox, oy = (1920 - W * sc) / 2, (1200 - H * sc) / 2
        els = parts[m]
        out = []
        for subj, fs in sorted(viewers.items()):
            fix = []
            for _i, start, dur, sx, sy in sorted(fs):
                X, Y = (sx * 1920 - ox) / sc, (sy * 1200 - oy) / sc
                if 0 <= X <= W and 0 <= Y <= H:
                    fix.append([round(start * 1000), round(dur * 1000), round(X, 1), round(Y, 1), assign(X, Y, els, margin)])
            out.append({"subject": subj, "phase": "free", "fix": fix})
        yield {"dataset": "ueyes", "licence": "CC BY 4.0", "shippable": True, "image": m, "size": [W, H], "elements": els, "viewers": out}


# ---- MASSVIS: hand-drawn element polygons and the encoding (10 s) and recognition (2 s) fixations
def load_massvis(root: str, margin: float = 0.0):
    for path in sorted(glob.glob(os.path.join(root, "elementLabels", "*"))):
        name = os.path.basename(path)
        polys: dict[str, tuple[str, list]] = {}
        with open(path, newline="") as f:
            for row in csv.reader(f):
                if len(row) < 4:
                    continue
                pid, label, x, y = row[0].strip(), ",".join(row[1:-2]).strip(), float(row[-2]), float(row[-1])
                polys.setdefault(pid, (label, []))[1].append([x, y])
        els = [{"id": f"p{pid}", "role": massvis_role(label), "label": label, "box": bbox(pts), "poly": pts}
               for pid, (label, pts) in polys.items() if len(pts) >= 3]
        viewers = []
        for phase in ("enc", "rec"):
            for f in sorted(glob.glob(os.path.join(root, "fixationsByVis", name, phase, "*.csv"))):
                fix, t = [], 0
                for row in csv.reader(open(f, newline="")):
                    if len(row) < 4:
                        continue
                    x, y, dur = float(row[1]), float(row[2]), float(row[3])
                    fix.append([round(t), round(dur), x, y, assign(x, y, els, margin)])
                    t += dur
                viewers.append({"subject": os.path.splitext(os.path.basename(f))[0], "phase": phase, "fix": fix})
        if not viewers:
            continue
        w = max((e["box"][0] + e["box"][2] for e in els), default=0)
        h = max((e["box"][1] + e["box"][3] for e in els), default=0)
        yield {"dataset": "massvis", "licence": "research and educational use only; no redistribution", "shippable": False,
               "image": name, "size": [round(w), round(h)], "elements": els, "viewers": viewers}


# ---- WebSaliency: 5 s scanpaths on 1280x720 pages, shown centred on a 1280x1024 screen; the M2 fit's XY-cut blocks
def load_websaliency(scanpaths: list[str], aois: str, margin: float = 0.0):
    boxes = json.load(open(aois))
    by = defaultdict(list)
    for f in scanpaths:
        for r in json.load(open(f)):
            by[r["name"]].append(r)
    for name, rs in sorted(by.items()):
        a = boxes.get(name) or boxes.get(name + ".png")
        if not a:
            continue
        els = [{"id": f"b{i}", "role": "block", "label": "xy-cut", "box": b} for i, b in enumerate(a["boxes"])]
        viewers = []
        for r in rs:
            fix = []
            for k, (x, y) in enumerate(zip(r["X"], r["Y"])):
                y -= (1024 - 720) / 2
                if 0 <= x <= 1280 and 0 <= y <= 720:
                    fix.append([None, None, x, y, assign(x, y, els, margin)])
            viewers.append({"subject": str(r["subject"]), "phase": r.get("split", ""), "fix": fix})
        yield {"dataset": "websaliency", "licence": "none found", "shippable": False, "image": name, "size": [1280, 720],
               "elements": els, "viewers": viewers}


def summary(path: str) -> dict:
    """What the data says per role: its share of fixations, of first fixations, and of the area; the share of fixations
    landing on no element; per role the mean index of a viewer's first fixation on it."""
    fx, first, area, firstidx, n_img, n_fix, none = defaultdict(int), defaultdict(int), defaultdict(float), defaultdict(list), 0, 0, 0
    for line in open(path):
        r = json.loads(line)
        n_img += 1
        role = {e["id"]: e["role"] for e in r["elements"]}
        W, H = r["size"]
        for e in r["elements"]:
            area[e["role"]] += e["box"][2] * e["box"][3] / max(1, W * H)
        for v in r["viewers"]:
            seen = set()
            for k, f in enumerate(v["fix"]):
                n_fix += 1
                if f[4] is None:
                    none += 1
                    continue
                rl = role[f[4]]
                fx[rl] += 1
                if k == 0:
                    first[rl] += 1
                if rl not in seen:
                    seen.add(rl)
                    firstidx[rl].append(k)
    tot = max(1, n_fix - none)
    nv = max(1, sum(first.values()))
    return {"images": n_img, "fixations": n_fix, "on no element": round(none / max(1, n_fix), 3),
            "by role": {rl: {"fixations": round(fx[rl] / tot, 3), "first": round(first[rl] / nv, 3), "area per image": round(area[rl] / max(1, n_img), 3),
                             "first reached at": round(sum(firstidx[rl]) / max(1, len(firstidx[rl])), 1)}
                        for rl in sorted(fx, key=lambda k: -fx[k])}}


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("set", choices=["ueyes", "massvis", "websaliency", "summary"])
    ap.add_argument("path", nargs="?")
    ap.add_argument("--images"), ap.add_argument("--fixations"), ap.add_argument("--seg"), ap.add_argument("--root")
    ap.add_argument("--scanpaths", nargs="*"), ap.add_argument("--aois"), ap.add_argument("--out")
    ap.add_argument("--margin", type=float, default=None, help="px: a fixation outside every element goes to the nearest this close")
    a = ap.parse_args(argv)
    if a.set == "summary":
        print(json.dumps(summary(a.path), indent=1))
        return 0
    m = {} if a.margin is None else {"margin": a.margin}
    rows = (load_ueyes(a.images, a.fixations, a.seg, **m) if a.set == "ueyes" else load_massvis(a.root, **m) if a.set == "massvis"
            else load_websaliency(a.scanpaths, a.aois, **m))
    n = 0
    with open(a.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
            n += 1
    print(f"{n} images -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
