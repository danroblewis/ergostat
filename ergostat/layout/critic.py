"""The critic: findings in plain sentences about a page (a dashboard), each naming its panel and what to do (the layout
report's ARCHITECTURE.md §8, phase 2). ``ergostat check --layout`` prints them.

What votes (a finding at weight 1) is only what the architecture marks ready, and the hard rules:

- **legibility**: no text under the label floor (10 px at a 16 px root; Legge & Bigelow 2011's acuity and critical
  print size in CSS px, the 9–10 px floor being the research's choice above acuity);
- **targets**: every click or drag a panel declares has a target at least 24 px (WCAG 2.2 SC 2.5.8), and the form
  the page draws keeps every gesture the panel declares (function decides form);
- **colour**: red, amber and ink told apart by lightness in each theme (greyscale; the commonest colour-vision
  deficiency, Machado et al. 2009, CIEDE2000, is said beside it) and the APCA contrast of muted and red text in the dark theme (apca-w3 0.1.9);
- **group gaps**: a writer and the panels that read what it sets are told apart from the rest by space alone (no
  boxes: invariant 13), so the gap around them must be at least twice the gap inside them;
- **reading order**: a writer before its readers in reading order (row by row, left to right);
- **hidden data**: what the form drawn at this width leaves out (columns, rows, series, the axes).

What does not vote yet is reported with weight 0 and says so: the glance budget (the owner's 15–30 eye movements, a
parameter), the questions a page answers (derived from its queries, inferred), the distance between a writer and its
readers in degrees (WM-3's constants are from memory), and Heer's error for a sparkline under 24 px.

The page is laid out as the stylesheet lays it out (panels.css: twelve columns, 16 px apart, rows 12 px apart; s 4, m
6, l 8, full 12; at 900 px and under s and m are 6 and l and full 12; at 640 every panel 12), each panel as tall as
the vocabulary says (ergostat/layout/vocabulary.py) for the four components it knows, else as the page's frame is."""

from __future__ import annotations

import base64
import json
import math
import re
import urllib.request
from pathlib import Path

from . import colour
from . import vocabulary as v

DESIGNS = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "lib" / "designs" / "current.json"

# ---- the numbers the findings rest on, each with its source and whether it was checked against it (2026-12-05)
SOURCES = {
    "target": ("24 CSS px", "WCAG 2.2 SC 2.5.8 Target Size (Minimum), w3.org/WAI/WCAG22/Understanding/target-size-minimum",
               "verified"),
    "label-floor": ("10 px at a 16 px root", "Legge & Bigelow 2011, J Vision 11(5):8: critical print size 0.2° x-height "
                    "(verified); the 9–10 px floor is the research's choice at about 1.5× acuity (perception.md 2.5), "
                    "and 1 CSS px = 0.0213° (CSS Values 4, verified)", "verified source, floor chosen"),
    "apca": ("Lc 60 content text, 45 large, 30 any other text", "APCA in a Nutshell (git.apcacontrast.com); constants "
             "apca-w3 0.1.9", "verified"),
    "machado": ("severity 1.0 matrices", "Machado, Oliveira & Fernandes 2009, IEEE TVCG 15(6), the authors' page", "verified"),
    "lightness": ("ΔL* 7 at least between --bad, --warn and --ink, in each theme", "the owner, 2026-12-05: monochrome "
                  "first, red and amber told apart by lightness so they read in greyscale; 7 L* is this critic's floor "
                  "(the tokens were set 2026-12-06 at 7.4 and more)", "owner's rule, floor chosen"),
    "cvd-share": ("about 8% of men, 1 in 200 women; deutan about 6% of men", "colourblindawareness.org (8%, 0.5%; 1% "
                  "deuteranopes + 5% deuteranomalous: the 6% is a sum)", "verified, the sum is ours"),
    "gap-ratio": ("between-group gap ≥ 2 × in-group gap", "ARCHITECTURE M3 ρ ≈ 2; Oyama 1961's power law α ≈ 2.89 "
                  "(verified in Wagemans et al. 2012) gives P ≈ 0.88 at 2×; fitted on dot lattices, never on panels",
                  "exponent verified, transfer to panels unverified"),
    "heer": ("error flat above 24 px, +3.5 to 4.1 value units per halving below", "Heer, Kong & Agrawala 2009, CHI "
             "(full text)", "verified"),
    "wm3": ("no look-back within about 2°, about one by 10°", "memory.md WM-3", "unverified (from memory)"),
    "glance": ("15–30 eye movements in 5–15 s", "the owner, 2026-12-05 (his guess); a parameter", "owner's parameter"),
    "fixations-per-panel": ("about 2 fixations a panel passed (its title and one look at its body)", "eye-scanpaths.md "
                            "(a placeholder)", "unverified"),
    "deg-per-px": ("0.0213° a CSS px", "CSS Values 4 reference pixel", "verified"),
    # (the owner's first read of a solved page, 2026-12-06: scratchpad p-solver4/owner-review-1.md; ground truth)
    "empty": ("a panel with nothing to draw", "the owner, 2026-12-06: \"nothing to draw\", \"not measurable yet\", \"has no "
              "states\" are \"the opposite of information\"", "owner's read"),
    "scroll": ("data that needs a scroll to be seen", "the owner, 2026-12-06: \"I wonder if the sparkline is flat because "
               "it's actually flat or because I haven't scrolled there yet\"", "owner's read"),
    "stretch": ("width beyond what its content needs, white inside", "the owner, 2026-12-06: \"the absence of ink does not "
                "imply anything is missing; it's just wide because my window is wide\"", "owner's read"),
    "prose": ("words with no figure", "the owner, 2026-12-06, of a text panel: \"a lack of context to make me read that "
              "part\"", "owner's read"),
    "parts": ("a drawing of parts not connected, or of parts wired to nothing", "the owner, 2026-12-06: \"why aren't they "
              "rendered as separate panels?\"; invariant 8 (found by graph analysis)", "owner's read"),
}

LABEL_FLOOR = 10.0
LIGHTNESS_MIN = 7.0                                    # ΔL* between red, amber and ink, each theme (SOURCES lightness)
GAP_RATIO = 2.0
GLANCE = (15, 30)
DEG_PER_PX = 0.0213
PAGE_PAD = 16.0                                        # the page's side margin (measured on the live page at 1280)
ROW_HEAD = 41.0                                        # a dashboard row's heading and the 24 px above it (measured)
HEIGHT = {"diagram": 432.0, "graph": 288.0, "log": 288.0, "document": 80.0, "decisions": 160.0, "transcript": 288.0}
ASKED = {"slice", "system", "row", "item", "goal", "agent", "materialization", "session", "field", "n", "offset", "q",
         "sort", "finished", "state_", "look_"}      # page words, not a variable a panel on the page sets
AS_KIND = {"table": "table", "schema": "document", "datasheet": "document", "series": "time-chart", "time-chart": "time-chart", "stat": "stat",
           "spans": "spans", "document": "document", "log": "log", "decisions": "decisions", "transcript": "transcript",
           "dynamics": "diagram", "control": "diagram", "process": "diagram", "graph": "graph", "bars": "bars"}


# ---- the page, as a list of panels

def pages(names=None) -> dict:
    """ergostat's default pages (lib/designs/current.json), by name."""
    d = json.loads(DESIGNS.read_text())["pages"]
    return {k: d[k] for k in (names or d)}


def _entries(q) -> list:
    return q if isinstance(q, list) else [q] if isinstance(q, dict) else []


def _text(e: dict) -> tuple[str, str]:
    for src in ("model", "sql", "promql", "events"):
        if isinstance(e.get(src), str):
            return src, e[src]
    return "", ""


def kind_of(p: dict) -> str:
    if p.get("kind") or p.get("panel"):
        k = str(p.get("kind") or p.get("panel"))
        return "document" if k == "datasheet" else k     # (C19 took C8's fields: read as the document of fields it was)
    for e in _entries(p.get("query")):
        src, t = _text(e)
        m = re.search(r"\|\s*as\s+([a-z-]+)(?:\s+of\s+\w+)?(?:\s+per\s+\w+)?(?:\s*\([^)]*\))?\s*$", t.strip())
        if m:
            return AS_KIND.get(m.group(1), m.group(1))
    return "table"


def flat(page: dict) -> list:
    """The page's panels in order, each with the row (a dashboard row's heading) it is under, and whether that row is
    folded (``_collapsed``: not drawn until opened). A page as the solver drew it (``drawn``: the page's own list, a
    row a mark ``{panel: row}`` and each of its panels after it with ``inRow``) is read alike."""
    out = []
    if "drawn" in page:
        rows = {}
        for p in page["drawn"]:
            if p.get("panel") == "row":
                rows[p.get("id")] = bool(p.get("collapsed"))
                continue
            r = p.get("inRow")
            out.append({**p, "_row": r, "_collapsed": rows.get(r, False) if r else False})
        return out
    for p in page.get("panels", []):
        if "panels" in p:
            for q in p["panels"]:
                out.append({**q, "_row": p.get("row") or p.get("id"), "_collapsed": bool(p.get("collapsed"))})
        else:
            out.append({**p, "_row": None, "_collapsed": False})
    return out


def variables_read(p: dict) -> set:
    text = json.dumps(p.get("query")) + json.dumps(p.get("draw") or {})
    return {m for m in re.findall(r"\$([a-z_][a-z0-9_]*)", text)} - ASKED


def written(p: dict) -> str | None:
    c = (p.get("on") or {}).get("click")
    return c.get("set") if isinstance(c, dict) else None


def title(p: dict) -> str:
    return str(p.get("name") or p.get("title") or p.get("id") or "a panel")


# ---- what each panel's answer looks like (asked of a running ergostat, as the page asks it)

class Asker:
    """A running ergostat's /api/query, asked as the page asks it (its address as `slice`)."""

    def __init__(self, url: str | None, since: int | str = "start"):
        self.url, self.since = (url or "").rstrip("/"), since

    def ask(self, p: dict, address: str, words: dict | None = None) -> list:
        if not self.url:
            return []
        qs = []
        for i, e in enumerate(_entries(p.get("query"))):
            src, t = _text(e)
            if not src:
                continue
            qs.append({"id": str(e.get("id", i)), "source": src, "text": t,
                       "params": {"system": "", "slice": address, **(words or {})}})
        if not qs:
            return []
        raw = base64.urlsafe_b64encode(json.dumps({"since": self.since, "until": None, "points": 120, "queries": qs}).encode()).decode().rstrip("=")
        try:
            with urllib.request.urlopen(f"{self.url}/api/query?q={raw}", timeout=30) as r:
                return json.load(r).get("results", [])
        except Exception as e:                                     # (said, never covered)
            return [{"error": f"could not ask {self.url}: {e}"}]


def draw_of(p: dict) -> dict:
    """A panel's options as the vocabulary reads them: a datasheet's as the document of fields it was (C19, 2026-12-16),
    arranged by shape unless it says list or row (lib/layout/facts.ts sheetAsDocument)."""
    d = p.get("draw") or {}
    if (p.get("kind") or p.get("panel")) != "datasheet":
        return d
    shape = None if d.get("arrange") == "list" or d.get("layout") == "row" else "shape"
    return {**{k: v for k, v in d.items() if k != "arrange"}, "format": "fields", **({"arrange": shape} if shape else {})}


def sheet_as_document(s: dict) -> dict:
    """A page's section (or panel) of a datasheet as the solver's catalogue knows it: the document of fields C19 took
    over from C8 (the catalogue's facts are the same as before the split)."""
    if not isinstance(s, dict) or (s.get("kind") or s.get("panel")) != "datasheet":
        return s
    return {**s, **({"kind": "document"} if "kind" in s or "panel" not in s else {}),
            **({"panel": "document"} if "panel" in s else {}), "draw": draw_of(s)}


def stats_of(kind: str, p: dict, results: list) -> tuple[dict, dict, bool]:
    """The vocabulary's description and answer shape for a panel: (cfg, stats, answered)."""
    d = draw_of(p)
    cfg = {"title": title(p), "size": p.get("size") or "m", "fit": bool(p.get("fit")) or kind in ("stat", "time-chart"),
           "tall": bool(p.get("tall")), "note_lines": 1 if (p.get("note") or p.get("says")) else 0,
           "says": bool(p.get("says")), "writes": {"click": written(p), "drag": (p.get("on") or {}).get("drag") == "window"},
           "legend": d.get("legend"), "mode": d.get("mode"), "limits": d.get("limits"), "shared": p.get("axis") == "share",
           "lane": d.get("lane") is not None, "spark": bool(d.get("spark")), "of": bool(d.get("of")),
           "label": d.get("label") is not None or kind == "stat" and bool(results and results[0].get("series"))}
    ok = [r for r in results if not r.get("error")]
    rows = sum(len(r.get("rows") or []) for r in ok[:1])
    series = sum(len(r.get("series") or []) for r in ok)
    cols = [c.get("name") for c in (ok[0].get("columns") or [])] if ok else []
    if kind == "table":
        named = [c if isinstance(c, dict) else {"name": c} for c in d.get("columns") or []]
        named = [c for c in named if c.get("name") != "..."] or [{"name": c} for c in cols if c != "id"]
        width = {}
        for r in ok[:1]:
            idx = {c.get("name"): i for i, c in enumerate(r.get("columns") or [])}
            for c in named:
                i = idx.get(c.get("name"))
                vals = [len(str(row[i])) for row in (r.get("rows") or [])[:200] if i is not None and i < len(row)]
                vals.sort()
                width[c.get("name")] = max(len(str(c.get("title", c.get("name")))), vals[int(0.9 * (len(vals) - 1))] if vals else 6)
        cfg["columns"] = [{"name": c.get("name"), "chars": min(40, width.get(c.get("name"), 8)), "format": c.get("format"),
                           "title": c.get("title")} for c in named]
        n = rows or (series if series else 0)
        if isinstance(d.get("page"), int) and not isinstance(d.get("page"), bool) and d["page"] > 0:
            n = min(n, d["page"])                     # (a paged table draws a page of its rows at once: facts.ts)
        return cfg, {"rows": n, "columns": len(named)}, bool(ok)
    if kind == "stat":
        if d.get("count"):                            # (a counted query: one tile, its number its rows)
            counted = [r for r in ok if d.get("count") is True or str(r.get("id")) in map(str, d.get("count") or [])]
            tiles = sum(1 for r in counted if r.get("rows") or not d.get("hide_zero"))
        else:
            tiles = series or sum(len(r.get("rows") or []) for r in ok)
        cfg["label"] = cfg["label"] or bool(series) or bool(d.get("count"))
        cfg["grouped"] = any(isinstance(e, dict) and e.get("group") for e in _entries(p.get("query"))) or bool(d.get("group"))
        return cfg, {"tiles": max(1, tiles)}, bool(ok)
    if kind == "time-chart":
        ss = [s for r in ok for s in (r.get("series") or [])]
        key = (lambda s: id(s)) if d.get("split") == "series" else (lambda s: (s.get("kind"), s.get("unit") or ""))
        panes = len({key(s) for s in ss})
        return cfg, {"series": max(1, series), "panes": max(1, panes)}, bool(ok)
    if kind == "spans":
        lane = d.get("lane") if isinstance(d.get("lane"), str) else (d.get("lane") or {}).get("column")
        distinct = set()
        for r in ok[:1]:
            idx = {c.get("name"): i for i, c in enumerate(r.get("columns") or [])}
            if lane in idx:
                distinct = {row[idx[lane]] for row in r.get("rows") or []}
        return cfg, {"lanes": max(1, len(distinct)), "lane_chars": max([len(str(x)) for x in distinct] or [8]),
                     "labels": 0}, bool(ok)
    first = {}
    if ok and ok[0].get("rows"):
        first = dict(zip(cols, ok[0]["rows"][0])) if isinstance(ok[0]["rows"][0], list) else dict(ok[0]["rows"][0])
    if kind == "document":
        val = ok[0].get("value") if ok else None
        if not first and isinstance(val, dict):     # (a document of fields answered as its value: its fields and words)
            cols, first = list(val), {k: (", ".join(map(str, v)) if isinstance(v, list) else v) for k, v in val.items()}
        d = doc_draw(d, ok[0] if ok else None)
        cfg.update(document_cfg(d))
        return cfg, document_stats(d, cols, first), bool(ok)
    if kind in ("diagram", "graph"):
        return cfg, {"nodes": sum(len(r.get("nodes") or []) for r in ok[:1]),
                     **(layered_of(ok[0]) if ok and ok[0].get("edges") else {})}, bool(ok)
    if kind == "log":
        from .characteristics import history_of
        evs = [x for r in ok for x in r.get("events") or [] if isinstance(x, dict)]
        h = history_of(evs) if d.get("changes") else {"drawn": False, "change_lines": 0}
        cfg.update({"compact": bool(d.get("compact")), "changes": h["drawn"],
                    **({"page": d["page"]} if isinstance(d.get("page"), int) else {})})
        return cfg, {"rows": len(evs) or rows, **({"change_lines": h["change_lines"]} if h["drawn"] else {})}, bool(ok)
    if kind == "bars":
        cfg["beside"] = max(0, len(d.get("columns") or []) - 1)
        cat = d.get("category") or (cols[0] if cols else "")
        i = cols.index(cat) if cat in cols else None
        labels = [len(str(r[i] if isinstance(r, list) else r.get(cat, ""))) for r in (ok[0].get("rows") or [])] if ok and i is not None else []
        return cfg, {"rows": rows, "label_chars": max([1, *labels])}, bool(ok)
    if kind == "decisions":
        chars = sum(len(v) for r in (ok[0].get("rows") or [] if ok else []) for v in (r if isinstance(r, list) else r.values())
                    if isinstance(v, str))
        return cfg, {"entries": rows, "chars": chars}, bool(ok)
    nodes = sum(len(r.get("nodes") or []) for r in ok[:1])
    return cfg, {"rows": rows, "series": series, "nodes": nodes}, bool(ok)


def layered_of(answer: dict) -> dict:
    """A drawing's layers (its longest path, the feedback edges cut by a depth-first walk in its nodes' order) and the
    most parts in one layer: lib/layout/split.ts ``layeredOf``, the same."""
    ids = [str(n.get("id")) for n in answer.get("nodes") or []]
    known = set(ids)
    out = {i: [] for i in ids}
    for e in answer.get("edges") or []:
        s_, t = str(e.get("source", e.get("from"))), str(e.get("target", e.get("to")))
        if s_ in known and t in known and s_ != t:
            out[s_].append(t)
    state: dict = {}
    dag = {i: [] for i in ids}
    for root in ids:
        if root in state:
            continue
        stack = [(root, iter(out[root]))]
        state[root] = 1
        while stack:
            u, it = stack[-1]
            v = next(it, None)
            if v is None:
                state[u] = 2
                stack.pop()
                continue
            if state.get(v) == 1:
                continue
            dag[u].append(v)
            if v not in state:
                state[v] = 1
                stack.append((v, iter(out[v])))
    # (a system's box, drawn open with its own words and readings, is about three layers wide)
    wide = {str(n.get("id")) for n in answer.get("nodes") or [] if n.get("kind") == "system"}
    depth: dict = {}
    for i in reversed(_topo(ids, dag)):
        depth[i] = (3 if i in wide else 1) + max([depth[v] for v in dag[i]] or [0])
    if not depth:
        return {}
    per: dict = {}
    for i, d_ in depth.items():
        k = d_ - (2 if i in wide else 0)
        per[k] = per.get(k, 0) + 1
    return {"layers": max(depth.values()), "breadth": max(per.values())}


def _topo(ids: list, dag: dict) -> list:
    seen, order = set(), []
    for root in ids:
        if root in seen:
            continue
        stack = [(root, iter(dag[root]))]
        seen.add(root)
        while stack:
            u, it = stack[-1]
            v = next(it, None)
            if v is None:
                order.append(u)
                stack.pop()
            elif v not in seen:
                seen.add(v)
                stack.append((v, iter(dag[v])))
    return order[::-1]


def doc_draw(d: dict, answer: dict | None) -> dict:
    """A document's options with its format: the one its draw names, else its answer's own (a definition is YAML, a
    log its tail), as the page draws it (lib/layout/facts.ts docDraw, panels/kinds/general.tsx)."""
    if d.get("format") or not isinstance(answer, dict) or not isinstance(answer.get("format"), str):
        return d
    return {**d, "format": answer["format"]}


def document_cfg(d: dict) -> dict:
    """A document's options as the vocabulary reads them (the page's lib/layout/facts.ts documentCfg)."""
    f = str(d.get("format") or "markdown")
    fmt = ("row" if d.get("layout") == "row" else "fields") if f == "fields" else "code" if f in ("yaml", "log-tail", "code") \
        else "text"
    return {"format": fmt, "head": bool(d.get("crumbs") or d.get("heading")),
            **({"lines": d["lines"]} if isinstance(d.get("lines"), int) else {})}


def document_stats(d: dict, cols: list, row: dict) -> dict:
    """What a document says (facts.ts documentStats): its fields, their characters, its labels' longest, its lines."""
    named = [c.get("name") if isinstance(c, dict) else str(c) for c in d.get("columns") or []]
    if str(d.get("format") or "markdown") == "fields":
        shown = named or cols
        return {"fields": len(shown), "chars": sum(len(str(row.get(c) if row.get(c) is not None else "")) for c in shown),
                "label_chars": max([1, *(len(str(c)) for c in shown)])}
    text = str(row.get(d.get("column") or (cols[0] if cols else ""), "") or "")
    return {"chars": len(text), "lines": len(text.split("\n"))}


# ---- the page laid out

def spans_at(size: str, vw: float) -> int:
    if isinstance(size, str) and re.fullmatch(r"c\d+", size):     # (the solver's span, in twelfths, at its band)
        return int(size[1:])
    if vw <= 640:
        return 12
    if vw <= 900:
        return 6 if size in ("s", "m") else 12
    return {"s": 4, "m": 6, "l": 8, "full": 12}.get(size or "m", 6)


def laid_out(panels: list, vw: float, gap: dict | None = None) -> list:
    """Each panel's box on the page: CSS grid auto-placement (no dense), a row as tall as its tallest panel, each
    dashboard row its own grid under its heading; ``gap`` the solver's gaps (column, row, group) when it chose them."""
    gc = (gap or {}).get("column", v.GRID_GAP_COL)
    gr = (gap or {}).get("row", v.GRID_GAP_ROW)
    gg = (gap or {}).get("group", v.SP[5])
    width = vw - 2 * PAGE_PAD
    col = (width - 11 * gc) / 12
    y, out, row_y, row_h, at, section = 0.0, [], 0.0, 0.0, 0, object()
    for p in panels:
        if p["_row"] != section:
            if out:
                y = row_y + row_h + gg                # (sections stand apart by the sections' gap, either way)
            if p["_row"]:
                y += ROW_HEAD
            section, row_y, row_h, at = p["_row"], y, 0.0, 0
        n = spans_at(p.get("size"), vw)
        if at + n > 12:
            row_y, at = row_y + row_h + gr, 0
            row_h = 0.0
        x = PAGE_PAD + at * (col + gc)
        w = n * col + (n - 1) * gc
        out.append({**p, "_box": [x, row_y, w, p["_h"]], "_span": n})
        row_h = max(row_h, p["_h"])
        at += n
    for p in out:                                     # (a grid row stretches its panels, but stat tiles and documents)
        if p["_kind"] not in ("stat", "document"):
            row = [q for q in out if q["_box"][1] == p["_box"][1] and q["_row"] == p["_row"]]
            p["_box"][3] = max(q["_h"] for q in row)
    return out


# ---- findings

def finding(rule, panels, says, do, weight=1, status="ready", source=None) -> dict:
    return {"rule": rule, "panels": panels, "says": says, "do": do, "weight": weight, "status": status,
            "source": SOURCES.get(source or rule, ("", "", ""))}


def critique(page: dict, name: str, vw: float = 1280, asker: Asker | None = None, address: str | None = None,
             words: dict | None = None) -> dict:
    """The findings about one page at one width: ``{page, width, findings, panels}``."""
    asker = asker or Asker(None)
    address = address or f"/{name}"
    panels, info = [p for p in flat(page) if not p.get("_collapsed")], []   # (a folded row: its heading alone)
    gap = page.get("gap")
    for p in panels:
        k = kind_of(p)
        res = asker.ask(p, address, words)
        cfg, st, answered = stats_of(k, p, res)
        p["_kind"], p["_cfg"], p["_stats"], p["_answered"] = k, cfg, st, answered
        p["_errors"] = [r.get("error") for r in res if r.get("error")]
        p["_info"] = information_of(p, res)
        # (a panel whose empty words are its question's answer, none_is_answer: "Nothing waits for you." is an answer)
        p["_empty"] = answered and not p.get("none_is_answer") and not isinstance(p.get("query"), list) and k not in ("document",) and not any(
            any(isinstance(r.get(f), list) and r.get(f) for f in ("rows", "series", "nodes", "events", "known"))
            or (isinstance(r.get("nodes"), dict) and (r["nodes"].get("id") or []))
            for r in res if not r.get("error"))
        if p.get("quiet") and answered and not any(r.get("rows") or r.get("series") for r in res if not r.get("error")):
            continue                                  # (quiet: nothing to say, not drawn)
        info.append(p)
    gc = (gap or {}).get("column", v.GRID_GAP_COL)
    width = vw - 2 * PAGE_PAD
    col = (width - 11 * gc) / 12
    for p in info:                                    # each panel's width, its form there, and its height
        n = spans_at(p.get("size"), vw)
        w = n * col + (n - 1) * gc
        p["_w"] = w
        vk = "diagram" if p["_kind"] == "graph" else p["_kind"]
        if vk in v.KINDS:
            f = v.choose(vk, p["_cfg"], p["_stats"], w, built_only=True)
            p["_form"] = f
            p["_sk"] = v.skeleton(vk, f["id"], p["_cfg"], p["_stats"], w)
            p["_h"] = p["_sk"]["box"][3]
        else:
            p["_form"], p["_sk"] = None, None
            p["_h"] = HEIGHT.get(p["_kind"], v.PANEL_H) if not p.get("fit") or p["_kind"] not in HEIGHT else HEIGHT[p["_kind"]]
    placed = laid_out(info, vw, gap)
    out: list = []
    out += _legibility(placed)
    out += _targets(placed)
    out += _hidden(placed, vw)
    out += _groups(placed, page)
    out += _colour(placed)
    out += _unvalidated(placed, page)
    out += _owner_read(placed, vw)
    fonts = [x["font"] for p in placed for x in (p["_sk"] or {}).get("parts", []) if x.get("font")]
    targets = [min(t["box"][2], t["box"][3]) for p in placed for t in (p["_sk"] or {}).get("targets", [])]
    writers = [p for p in placed if written(p)]
    checked = [f"label floor {LABEL_FLOOR:g} px (smallest text drawn: {min(fonts):g} px)" if fonts else "label floor",
               f"targets {v.TARGET_FINE:g} px ({len(targets)} declared, the smallest {min(targets):g} px)" if targets
               else "targets (none declared)", "red, amber and ink apart in lightness (each theme)", "APCA in dark",
               f"group gaps and reading order ({len(writers)} writer{'s' if len(writers) != 1 else ''})",
               "hidden data", f"{sum(1 for p in placed if p['_sk'])} of {len(placed)} panels sized by the vocabulary, "
               "the rest by the frame's default height (an estimate)"]
    return {"page": name, "width": vw, "checked": checked, "findings": out, "panels": [
        {"id": p.get("id"), "title": title(p), "kind": p["_kind"], "box": [round(x) for x in p["_box"]],
         "form": p["_form"]["id"] if p["_form"] else None, "answered": p["_answered"], "errors": p["_errors"]}
        for p in placed]}


def _legibility(placed: list) -> list:
    out = []
    for p in placed:
        small = [x for x in (p["_sk"] or {}).get("parts", []) if x.get("font") and x["font"] < LABEL_FLOOR]
        if small:
            out.append(finding("label-floor", [title(p)], f"{title(p)} draws {', '.join(x['role'] for x in small)} at "
                               f"{min(x['font'] for x in small):g} px, under the {LABEL_FLOOR:g} px floor for a label.",
                               "Draw its labels at 10 px or more (--canvas-sm is 11)."))
    return out


def _targets(placed: list) -> list:
    out = []
    for p in placed:
        if not p["_sk"]:
            continue
        declared = v.declared_gestures(p["_cfg"])
        f = p["_form"]
        if declared and not f["legal"]:
            lost = [g for g in declared if g not in f["keeps"]]
            words = {"click": f"the click that sets ${p['_cfg']['writes']['click']}", "drag": "the drag that sets the window"}
            legal = v.choose(p["_kind"], p["_cfg"], p["_stats"], p["_w"])
            out.append(finding("target", [title(p)], f"{title(p)} is {round(p['_w'])} px wide, so the page draws it "
                               f"{f['id']} ({f['reason']}), and that form drops {' and '.join(words[g] for g in lost)}.",
                               f"Give it a width where it keeps the gesture (whole from {v.NARROW:g} px)"
                               + (f", or draw it as the proposed {legal['id']}" if not legal["built"] and legal["legal"] else "")
                               + "."))
        for t in p["_sk"]["targets"]:
            h = min(t["box"][3], t["box"][2])
            if h < v.TARGET_FINE:
                spaced = t["pitch"] >= v.TARGET_FINE
                out.append(finding("target", [title(p)], f"{title(p)}'s {t['what']} targets ({t['gesture']}, {t['count']} of "
                                   f"them) are {h:g} px tall, under the {v.TARGET_FINE:g} px floor"
                                   + (f"; they are {t['pitch']:g} px apart, so WCAG's spacing exception holds between "
                                      "lanes but not between neighbours in one lane" if spaced and t["what"] == "span" else
                                      f"; they are {t['pitch']:g} px apart" if not spaced else "") + ".",
                                   "Raise --lane-h to 24 px or more (a lane's span then 20 px with its 2 px inset: 28 px "
                                   "lanes give 24)" if t["what"] == "span" else
                                   "Make each target at least 24 px tall (its row's line height, or a list form with 24 px rows).",
                                   weight=1 if not spaced else 0.5))
    return out


def information_of(p: dict, results: list) -> tuple[float, str, bool]:
    """How much a panel's answer says, 0 to 1, what lowered it, and whether it is prose: lib/layout/facts.ts
    ``informationOf``, the same rules (a table's shown cells all blank, a chart with no reading: nothing; a flat chart a
    third; a drawing's parts wired to nothing; a document of sentences with no number)."""
    ok = [r for r in results if not r.get("error")]
    if not ok or isinstance(p.get("query"), list):
        return 1.0, "", False
    if p.get("none_is_answer") and not any(r.get("rows") or r.get("series") for r in ok):
        return 1.0, "", False                                     # (its empty words are its answer: never "nothing")
    r, k, d = ok[0], p.get("_kind"), doc_draw(draw_of(p), ok[0])
    cols = [c["name"] if isinstance(c, dict) else str(c) for c in r.get("columns") or []]
    rows = [dict(zip(cols, x)) if isinstance(x, list) else dict(x) for x in r.get("rows") or []]
    blank = lambda x: x is None or x == "" or x == []          # noqa: E731
    if k in ("table", "bars") and rows:
        named = [c.get("name") if isinstance(c, dict) else str(c) for c in d.get("columns") or []]
        shown = [c for c in named if c and c != "..."] or [c for c in cols if c != "id"]
        filled = sum(1 for x in rows for c in shown if not blank(x.get(c)))
        if shown and not filled:
            return 0.0, "every cell it shows is blank", False
        share = filled / (len(rows) * len(shown)) if shown else 1
        return (1.0, "", False) if share >= 0.5 else (0.4 + share, f"{round(100 * (1 - share))}% of its cells blank", False)
    if k == "time-chart" and r.get("series"):
        nums = [[float(x) for x in (sr.get("values") or []) if x is not None and x != ""] for sr in r["series"]]
        read = [n for n in nums if n]
        if not read:
            return 0.0, "no reading in the window", False
        if all((sr.get("kind") or sr.get("role")) == "count" and n and not any(n) for sr, n in zip(r["series"], nums)):
            return 0.0, "nothing counted in the window", False     # (characteristics: a count zero in every bucket)
        if not any(max(n) - min(n) > 1e-12 for n in read):
            return 0.35, "a flat line all the window" if len(read) == 1 else f"its {len(read)} series flat all the window", False
        return 1.0, "", False
    if k in ("diagram", "graph") and r.get("nodes"):
        wired = {str(e.get("source", e.get("from"))) for e in r.get("edges") or []} | \
                {str(e.get("target", e.get("to"))) for e in r.get("edges") or []}
        alone = [n for n in r["nodes"] if str(n.get("id")) not in wired]
        if alone:
            share = len(alone) / len(r["nodes"])
            return (0.15 if share >= 1 else max(0.3, 1 - 0.8 * share)), \
                f"{len(alone)} of its {len(r['nodes'])} parts wired to nothing", False
        return 1.0, "", False
    if k == "document" and str(d.get("format") or "") == "fields" and rows and not d.get("crumbs") and d.get("heading") != 1:
        named = [c.get("name") if isinstance(c, dict) else str(c) for c in d.get("columns") or []]
        shown = [c for c in named if c] or [c for c in cols if c != "id"]
        if shown and all(blank(x.get(c)) for x in rows for c in shown):
            return 0.0, "every field it shows is blank", False
        return 1.0, "", False
    if k == "document" and str(d.get("format") or "markdown") in ("markdown", "text") and rows:
        text = " ".join(str(x.get(str(d.get("column") or (cols[0] if cols else "")), "") or "") for x in rows)
        if len(re.findall(r"[.!?](\s|$)", text)) >= 1 and len(re.findall(r"\d", text)) < 3 and len(text) > 80:
            return 1.0, "", True
    return 1.0, "", False


def _owner_read(placed: list, vw: float) -> list:
    """The owner's first read of a solved page (2026-12-06) as checks: a panel with nothing to draw; data behind a scroll;
    width with nothing in it; prose with no figure; a drawing of parts not connected, or wired to nothing."""
    out = []
    for p in placed:
        info, why, prose = p.get("_info", (1.0, "", False))
        if p.get("_answered") and (info == 0 or p.get("_empty")):
            out.append(finding("empty", [title(p)], f"{title(p)} has nothing to draw now ({why or 'its answer is empty'}): "
                               "an empty state on the page is the opposite of information.",
                               "Leave it off the page while it is empty (quiet: true), and give its place to something "
                               "with something to say.", weight=2))
        sk = p.get("_sk") or {}
        if (sk.get("hidden") or {}).get("overflowPx"):
            out.append(finding("scroll", [title(p)], f"At {vw:g} px {title(p)} needs a sideways scroll to show "
                               f"{sk['hidden']['overflowPx']:.0f} px of its columns: what is past the edge is not trusted.",
                               "Give it the width its columns need, or show fewer columns.", weight=2))
        f = p.get("_form")
        if f and p.get("_answered") and not p.get("_empty") and info > 0 and p["_kind"] not in ("time-chart", "spans"):
            nat = v.size(p["_kind"] if p["_kind"] != "graph" else "diagram", f["id"], p["_cfg"], p["_stats"], p["_w"]).get("natW") or 0
            if nat and p["_w"] > 1.3 * nat and (p["_w"] - nat) * p["_h"] > 0.04 * vw * 780:
                out.append(finding("stretch", [title(p)], f"{title(p)} is {round(p['_w'])} px wide but its content needs "
                                   f"about {nat:.0f}: {round(p['_w'] - nat)} px of white across it say nothing.",
                                   "Size it to its content (a smaller size) and put something beside it."))
        if prose and not (p.get("draw") or {}).get("crumbs") and (p.get("draw") or {}).get("heading") != 1:
            out.append(finding("prose", [title(p)], f"{title(p)} is words alone, with no figure or number: it goes unread.",
                               "Say it beside the figure it is about, as a grey caption, or fold it.", weight=0.5))
        if p["_kind"] in ("diagram",) and why.endswith("wired to nothing"):
            out.append(finding("parts", [title(p)], f"{title(p)} draws {why}.", "Draw each connected part as a panel of its "
                               "own, and leave out what is wired to nothing (the solver does both).", weight=1))
    return out


def diagram_width(nodes: int) -> float:
    """A diagram's drawing width from its count of parts: an estimate (the page's lib/layout/contract.ts diagramWidth),
    until the diagrams describe themselves in the vocabulary."""
    return 120 + 110 * math.ceil(math.sqrt(nodes)) if nodes > 0 else 0


def _hidden(placed: list, vw: float) -> list:
    out = []
    for p in placed:
        if p["_kind"] == "diagram" and not p["_sk"]:
            nat = diagram_width(p["_stats"].get("nodes") or 0)
            k = min(1.0, (p["_w"] - v.DRAW_SIDES) / nat) if nat else 1.0
            if nat and k < v.LABEL_FLOOR / v.DRAW_LABEL:
                # (never clipped: the canvas always shows the whole drawing; too narrow, its words shrink)
                out.append(finding("hidden", [title(p)], f"At {vw:g} px {title(p)} is {round(p['_w'])} px wide and its drawing "
                                   f"about {nat:.0f} px (estimated from its {p['_stats']['nodes']} parts): drawn whole at "
                                   f"{k:.0%}, its words under the {v.LABEL_FLOOR:g} px floor.",
                                   "Give it the page's width, or fold its systems.", weight=1, status="estimate"))
        sk, f = p["_sk"], p["_form"]
        if not sk:
            continue
        hd = sk["hidden"]
        bits = []
        if hd.get("cols") and p["_kind"] == "bars":
            bits.append(f"the {hd['cols']} numbers beside each bar")
        elif hd.get("cols"):
            bits.append(f"{hd['cols']} of its {p['_stats'].get('columns')} columns")
        if hd.get("rows") and p["_kind"] == "table":
            bits.append(f"{hd['rows']} of its {p['_stats'].get('rows')} rows (they scroll inside its "
                        f"{v.PANEL_H:g} px box)" if f["id"] != "tiny" else f"its {hd['rows']} rows (it is drawn as their count)")
        if hd.get("series"):
            bits.append(f"{hd['series']} of its {p['_stats'].get('series')} series")
        if hd.get("axes"):
            bits.append("its axes (a sparkline a series)")
        if hd.get("small"):
            bits.append(f"its drawing's words (drawn whole, fitted into its box, its smallest words under the "
                        f"{v.LABEL_FLOOR:g} px floor)")
        if hd.get("rows") and p["_kind"] == "log":
            bits.append(f"{hd['rows']} of its events (they scroll, or are a page away)")
        if hd.get("overflowPx"):
            bits.append(f"about {hd['overflowPx']:.0f} px of its columns' width (it scrolls sideways)")
        if bits:
            do = ("Give it more width (whole from 420 px), or name its key columns (draw: keys)" if f["id"] in ("narrow", "tiny")
                  and p["_kind"] == "table" else "Give it more width (whole from 420 px)" if f["id"] != "whole"
                  else "Make it fit: as tall as its rows (fit: true), or page it (draw: page)" if hd.get("rows")
                  else "Give it more width")
            out.append(finding("hidden", [title(p)], f"At {vw:g} px {title(p)} is {round(p['_w'])} px wide and drawn {f['id']}: "
                               f"it leaves out {'; '.join(bits)}.", do + ".", source="heer"
                               if f["id"] == "sparks" else "hidden"))
    return out


def _groups(placed: list, page: dict) -> list:
    out = []
    order = {id(p): i for i, p in enumerate(placed)}
    for w in placed:
        var = written(w)
        if not var:
            continue
        readers = [p for p in placed if p is not w and var in variables_read(p)]
        if not readers:
            out.append(finding("reading-order", [title(w)], f"{title(w)} sets ${var} and no panel on the page reads it.",
                               f"Read ${var} in the panels it should narrow, or drop the click."))
            continue
        before = [p for p in readers if order[id(p)] < order[id(w)]]
        for p in before:
            out.append(finding("reading-order", [title(w), title(p)], f"{title(p)} reads ${var} but comes before "
                               f"{title(w)}, which sets it: read in order, it is read as if nothing were chosen.",
                               f"Move {title(w)} above or to the left of {title(p)}."))
        group = [w, *readers]
        inside, around = _gaps(group, placed)
        if inside is None:
            continue
        ratio = (around / inside) if inside else float("inf")
        p_group = ratio ** 2.89 / (1 + ratio ** 2.89) if math.isfinite(ratio) else 1.0
        if ratio < GAP_RATIO:
            names = ", ".join(title(p) for p in readers)
            why = (f"other panels sit closer to them ({around:g} px) than they sit to each other ({inside:g} px), so space "
                   "groups them with their neighbours instead" if ratio < 1 else
                   f"the space around them ({around:g} px) is {ratio:.1f}× the space between them ({inside:g} px), so "
                   f"nothing but their words groups them (by Oyama's power law, about a {p_group:.0%} chance of being "
                   "seen as one group; 2× gives about 88%)")
            out.append(finding("gap-ratio", [title(w)] + [title(p) for p in readers],
                               f"{title(w)} sets ${var}, read by {names}: {why}.",
                               f"Put {title(w)} and {names} next to each other (one row, or the writer above its readers), "
                               f"with at least twice the grid's gap around them: a dashboard row of their own gives 24 px "
                               f"against the {v.GRID_GAP_ROW:g} px inside.", source="gap-ratio"))
    return out


def _gaps(group: list, placed: list) -> tuple:
    """The largest gap between neighbours inside a group, and the smallest gap from the group to any other panel."""
    def gap(a, b):
        ax, ay, aw, ah = a["_box"]
        bx, by, bw, bh = b["_box"]
        dx = max(0.0, max(bx - (ax + aw), ax - (bx + bw)))
        dy = max(0.0, max(by - (ay + ah), ay - (by + bh)))
        return max(dx, dy) if dx == 0 or dy == 0 else math.hypot(dx, dy)
    ids = {id(p) for p in group}
    if len(group) < 2:
        return None, None
    inside = max(min(gap(a, b) for b in group if b is not a) for a in group)
    others = [p for p in placed if id(p) not in ids]
    around = min((gap(a, b) for a in group for b in others), default=float("inf"))
    return round(inside, 1), round(around, 1)


def _colour(placed: list) -> list:
    out = []
    t = colour.tokens()
    hued = [title(p) for p in placed if _can_hue(p)]
    close = []                     # (theme, a, b, ΔL*) for each state colour too near ink or the other in lightness
    for theme in ("light", "dark"):
        for a, b in (("bad", "warn"), ("ink", "bad"), ("ink", "warn")):
            dl = colour.pair(t[theme], a, b)["normal"][1]
            if dl < LIGHTNESS_MIN:
                close.append((theme, a, b, dl))
    pr = colour.pair(t["light"], "bad", "warn")
    if close:
        out.append(finding("machado", hued or ["the page"],
                           "Read in greyscale (and for about 6% of men, deuteranopes, for whom red against amber is "
                           f"{pr['deutan'][0]:.1f} ΔE00 in the light theme) state colours are told apart by lightness "
                           "alone, and these are under ΔL* " + f"{LIGHTNESS_MIN:g}: "
                           + "; ".join(f"{th} --{a} {t[th][a]} and --{b} {t[th][b]}, {dl:.1f} L*" for th, a, b, dl in close)
                           + (f" (panels here that can draw a state in hue: {', '.join(hued)})" if hued else "") + ".",
                           "Separate red and amber from ink and from each other by lightness as well as hue (the owner's "
                           "decision, 2026-12-05): a token change in style.css, never a solver choice.",
                           source="lightness"))
    dark = t["dark"]
    muted = colour.apca(colour.rgb(dark["muted"]), colour.rgb(dark["bg"]))
    bad = colour.apca(colour.rgb(dark["bad"]), colour.rgb(dark["bg"]))
    quiet = []
    for p in placed:
        parts = [x for x in (p["_sk"] or {}).get("parts", []) if x.get("fg") == "muted" and x.get("font", 99) < 24]
        if parts:
            quiet.append(f"{title(p)} ({', '.join(sorted({x['role'] for x in parts}))})")
    if abs(muted) < colour.LC_CONTENT:
        out.append(finding("apca", [q.split(" (")[0] for q in quiet] or ["the page"],
                           f"In the dark theme muted text (--muted {dark['muted']} on {dark['bg']}) is Lc {abs(muted):.0f} "
                           f"by APCA, under the Lc {colour.LC_CONTENT:g} floor for content text (WCAG 2 says "
                           f"{colour.wcag(colour.rgb(dark['muted']), colour.rgb(dark['bg'])):.1f}:1, which overstates "
                           f"light-on-dark); it carries 11–12 px words here: {'; '.join(quiet) or 'notes and axes'}.",
                           "Raise dark --muted's lightness until it reads Lc 60 or more (a token change), or draw these "
                           "words in --ink-2.", source="apca"))
    if abs(bad) < colour.LC_CONTENT:
        out.append(finding("apca", ["the page"], f"In the dark theme the red word for off (--bad {dark['bad']}) is Lc "
                           f"{abs(bad):.0f} by APCA, under Lc {colour.LC_CONTENT:g}: the one word that must be read is in "
                           "the band APCA keeps for headlines.", "Lighten dark --bad (a token change).", source="apca"))
    return out


def _can_hue(p: dict) -> bool:
    """Whether a panel can draw a state in red or amber: a goal's status, a stat over its cap, a bar past its range."""
    d = p.get("draw") or {}
    text = json.dumps(p.get("query"))
    cols = [c.get("name") if isinstance(c, dict) else c for c in d.get("columns") or []]
    return (any(c in ("state", "status", "exception") for c in cols) or bool(d.get("cap")) or bool(d.get("mark"))
            or "show name, from, open loop, state" in text or p.get("_kind") == "decisions")


def _unvalidated(placed: list, page: dict) -> list:
    """The models that do not vote yet: computed, said, weight 0."""
    out = []
    lo, hi = GLANCE
    seen, at, k = 0.0, [], None
    for i, p in enumerate(placed):
        seen += 2                                     # (its title and one look at its body: a placeholder, unverified)
        at.append(seen)
        if k is None and (p["_kind"] == "decisions" or _can_hue(p)):
            k = (i, seen, p)
    inside = sum(1 for n in at if n <= lo)
    within = sum(1 for n in at if n <= hi)
    said_k = (f"; {title(k[2])}, where an off state or a decision shows, is panel {k[0] + 1}, after about {k[1]:.0f}"
              if k else "")
    out.append(finding("glance", [title(p) for p in placed[:within]] or ["the page"],
                       f"Read in order at about 2 fixations a panel, {inside} of its {len(placed)} panels are reached within "
                       f"{lo} fixations and {within} within {hi} (a glance of {lo}–{hi} eye movements, the owner's "
                       f"estimate){said_k}. The eye-path model is not validated: weight 0.",
                       "Nothing yet: the eye-path model (M2) must beat reading order on held-out data first.",
                       weight=0, status="critic only", source="glance"))
    qs = []
    for p in placed:
        for e in _entries(p.get("query")):
            src, t = _text(e)
            if src == "model":
                t = re.sub(r"^\s*\((?:[^()]|\([^()]*\))*\)\s*", "$slice ", t)      # ((A; B): its scope, as $slice)
                steps = [s.strip() for s in t.split("|")][1:]
                q = " › ".join(s for s in steps if s and not s.startswith(
                    ("show", "as ", "sort", "where", "drop", "first", "say", "keep $row", "has ", "lacks ")))
                if q:
                    qs.append(f"{q} ({title(p)})")
                break
    if qs:
        out.append(finding("questions", ["the page"], "The questions this page answers, inferred from its queries' steps: "
                           + "; ".join(dict.fromkeys(qs)) + ". Inferred, not written: weight 0.",
                           "Nothing: they are derived from the page's base query (the owner, 2026-12-05).",
                           weight=0, status="inferred"))
    for w in placed:
        var = written(w)
        for p in [q for q in placed if var and q is not w and var in variables_read(q)]:
            (ax, ay, aw, ah), (bx, by, bw, bh) = w["_box"], p["_box"]
            d = math.hypot((bx + bw / 2) - (ax + aw / 2), (by + bh / 2) - (ay + ah / 2)) * DEG_PER_PX
            looks = 0 if d <= 2 else min(1.0, (d - 2) / 8)
            out.append(finding("wm3", [title(w), title(p)], f"{title(p)} is {d:.1f}° from {title(w)}, whose ${var} it reads: "
                               f"about {looks:.1f} look-backs to hold what was chosen. WM-3's constants are from memory: "
                               "weight 0.", "Nothing yet.", weight=0, status="critic only", source="wm3"))
    for p in placed:
        if p["_form"] and p["_form"]["id"] == "sparks":
            err = 3.5 * math.log2(v.HEER_KNEE / v.SPARK_ROW_H)
            out.append(finding("heer", [title(p)], f"{title(p)} draws sparklines {v.SPARK_ROW_H:g} px tall, under Heer's "
                               f"{v.HEER_KNEE:g} px knee: about +{err:.1f} units of error on a 0–100 scale when a value is "
                               "read off the line (its number beside it is exact). Not admitted until its gate passes: weight 0.",
                               "Nothing: the number is said beside each line.", weight=0, status="critic only"))
    return out


# ---- in words

def said(report: dict) -> list[str]:
    """The findings as lines of text, the ones that vote first."""
    lines = []
    for f in sorted(report["findings"], key=lambda f: (-f["weight"], f["rule"])):
        tag = "" if f["weight"] == 1 else f" [{f['status']}, weight {f['weight']:g}]"
        lines.append(f"{f['rule']}{tag}: {f['says']} Do: {f['do']}")
    return lines


# ---- one number to compare two layouts of a page by (hand and solved)

PAGE_CONSTANT = ("machado", "apca")             # the colour tokens' findings: the same for every layout of a page


def votes(report: dict) -> dict:
    """The findings that vote, summed by rule (their weights), the colour tokens' set apart (they wait for the owner and
    are the same however the page is laid out): ``{total, by_rule, constant}``."""
    by: dict = {}
    const = 0.0
    for f in report["findings"]:
        if not f["weight"]:
            continue
        if f["rule"] in PAGE_CONSTANT:
            const += f["weight"]
            continue
        by[f["rule"]] = by.get(f["rule"], 0) + f["weight"]
    return {"total": round(sum(by.values()), 2), "by_rule": dict(sorted(by.items())), "constant": const}
