"""The page as a constraint model, solved by Z3 (docs/solver/MODEL.md; docs/solver/THRESHOLDS.md; invariant 14).

The owner (2026-12-06): describe the page AS a constraint model — every quantity declared as a boolean or an integer at
the top, predicates defined by constraints, the rules thresholds over those predicates (satisfy, not a weighted sum),
the solver choosing which panels exist (``included[p]``), each panel's characteristics functions of its size and its
data, "why not" an unsatisfiable core.

Layers:

1. **The instance** (``instance``, outside the solver): the page's candidates (today's candidate generation: the
   Query page's sections) with their answers' characteristics (characteristics.py); each component that can draw an
   answer emitted as a candidate of its own (``KEY~component``; the section's own component is ``KEY``), so which
   component draws it is the solver's choice; each candidate's renderings (generator.py: component, options, form,
   ``H[w]``, ``legible[w]``, ``conv[k]``); its takeaways (takeaways.py: propositions the data makes true, each with its importance, the data it rests on and
   its redundancy key; ``conveys`` and ``load`` per rendering and size); per rendering and span
   its predicted elements (elements.py): data and template ink, the elements a reader takes in, and its eye
   characterisation alone on the first screen (looks to its answer, where its answer starts, its large numbers).
   Everything here is a constant to the solver.
2. **The variables**, declared first: ``included[p]``; ``at[p,r,w]`` (candidate p drawn with rendering r at span w: the
   choice; ``ren[p,r]`` its materialization); ``x[p]``, ``y[p]``, ``w[p]``, ``h[p]``.
3. **The predicates**, each defined by a constraint: ``top[p]`` (wholly on the first screen), ``visible[p]`` (starts on
   it), ``legible[p]``, ``dense[p]`` (data-ink and density, functions of size and data), ``conveys[p,t]``,
   ``conveyed[t]``, ``conveyed_first[t]``; and the integer terms ``data_ink[p]``, ``template_ink[p]``, ``area[p]``,
   ``elements[p]``, ``load_first``.
4. **The rules**, each a named threshold over the predicates, grouped in FAMILIES, each family tracked by one selector
   (so a "why not" is a core of families, then minimised) and switchable (``settings["families"]``).
5. **Aspirations** (Simon): the page's and the first screen's coverage of the takeaways' importance, raised a level at a
   time while satisfiable (one satisfiability check a level).
6. **Preferences** (MaxSMT, soft): the section's own component (the page's configuration), the layout last solved here
   (stability), more of what is included on the first screen.

A formula grounded per page: no quantifiers (measured 2-6x slower, and Z3's optimiser refuses them: the research).
Z3 is an optional extra (``ergostat[solver]``): imported only here, only when a page is solved by the model."""

from __future__ import annotations

import functools
import hashlib
import itertools
import json
import math
import re
import time

from . import catalogue as cat
from . import elements as E
from . import generator as G
from .characteristics import characteristics

from . import takeaways as TK

# ---- the thresholds (docs/solver/THRESHOLDS.md: each value and its reason; settable: the model's page-solver:)
THRESHOLDS: dict[str, float] = {
    "data_ink": 50,          # % of a panel's ink that is its data's (Tufte; template-ink.md measured 0.5-0.98 a page)
    "density": 3,            # data ink per 100 px^2 of its box, at least (white space bounded)
    "imp_first": 8,          # a takeaway this important is conveyed on the first screen
    "imp_page": 5,           # ... this important, somewhere on the page
    "load_first": 60,        # chunks the first screen asks: its takeaways and the elements they rest on
    "page_screens": 4,
    "fill_first": 70,        # % of the importance of the fill_count most important takeaways the first screen conveys
    "fill_count": 4,         # ... those takeaways: about four, what a reader takes in at a glance (Cowan 2001)
    "fill_page": 75,         # % of the first screen its panels cover, at least: "no holes" given up below this
    "holes_step": 5,         # "no holes" aspires to holes of at most this % of the first screen, loosened by this step
    "distance": 1,           # relevance R1: a candidate's part at most this far from the subject (scope graph)
    "top_band": 320,         # eyes: the top takeaway's answer starts within this many px of the page's top
    "numbers_first": 4,      # eyes: at most this many large numbers (competing answers) on the first screen
    "looks_max": 6,          # eyes: the top takeaway's answer found within this many looks (its panel alone)
    "coverage_step": 10,     # aspiration levels, per cent
    "solve_seconds": 240,    # the budget of a whole solve (the owner: up to 5 minutes is fine)
}

# the rule families, each a switch (True: on). Order = the order the solver gives one up in when the whole set cannot
# be met (the last first): docs/solver/THRESHOLDS.md
FAMILIES: dict[str, dict] = {
    "legible": {"on": True, "says": "every panel is legible at its size: no words under 10 px, no plot under its floor"},
    "dense": {"on": True, "says": "every panel's data-ink is at least {data_ink}% of its ink and its density at least "
                                  "{density} data ink per 100 px^2"},
    "conveys something": {"on": True, "says": "every panel conveys at least one takeaway at its size"},
    "said once": {"on": True, "says": "no proposition is said by two panels on the page (never given up)"},
    "not redundant": {"on": True, "says": "one answer drawn once: one component a section (by construction: a section "
                                          "has one place and one choice)"},
    "more novel than shared": {"on": True, "says": "every panel conveys more importance no other panel conveys than "
                                                   "importance another panel also conveys (redundancy is soft)"},
    "no overlap": {"on": True, "says": "no two panels overlap"},
    "shelves": {"on": False, "says": "panels side by side start at the same top (the grid's rows; off: masonry)"},
    "packed": {"on": True, "says": "every panel rests on the page's top or on a panel above it, and its left and right "
                                   "edges touch the page's edges or a panel beside it"},
    "first screen filled": {"on": True, "says": "the first screen conveys at least {fill_first}% of the importance of the "
                                                "{fill_count} most important takeaways"},
    "no holes": {"on": True, "says": "the first screen's empty space beside and under its panels (measured by the packer, "
                                     "after growing each within its height range) is at most {holes_step}% of it, loosened "
                                     "{holes_step}% at a time to {fill_page}% covered"},
    "page length": {"on": True, "says": "the page is at most {page_screens} screens long"},
    "relevant": {"on": True, "says": "every panel's part is at most {distance} step from the subject in the scope graph"},
    "takeaways on the page": {"on": False, "says": "every takeaway of importance {imp_page} or more is conveyed on the "
                                                  "page"},
    "takeaways first": {"on": True, "says": "every takeaway of importance {imp_first} or more is conveyed on the first "
                                            "screen, and the single most important one"},
    "off shown first": {"on": True, "says": "a part that is off, at the subject or one step from it, is on the first "
                                            "screen"},
    "fits": {"on": True, "says": "the first screen's panels fit on it (their area at most its area; then placed by the "
                                 "packer)"},
    "first-screen load": {"on": True, "says": "the first screen asks at most {load_first} chunks: its takeaways and the "
                                              "elements they rest on"},
    "eyes: answer in the top band": {"on": True, "says": "the top takeaway's answer element starts within {top_band} px "
                                                         "of the page's top"},
    "eyes: competing numbers": {"on": True, "says": "at most {numbers_first} large numbers on the first screen"},
    "no wider than needed": {"on": False, "says": "a preference: a panel at no wider a span than the narrowest of its "
                                                  "renderings that conveys the same takeaways (proposed, "
                                                  "docs/solver/proposals/review-1.md)"},
    "coverage counts what is so": {"on": False, "says": "a preference of the aspirations: the page's and the first "
                                                         "screen's coverage count only takeaways drawn from data, not "
                                                         "an absence, a bare count or a list of ids (proposed, "
                                                         "docs/solver/proposals/review-2.md)"},
    "earns its place": {"on": False, "says": "every panel conveys at least one takeaway drawn from data: not only an "
                                              "absence, a bare count or a list of ids (proposed, "
                                              "docs/solver/proposals/review-3.md)"},
    "eyes: looks": {"on": False, "says": "the top takeaway's answer is found within {looks_max} looks (its panel alone, "
                                         "M1+M2 over its elements)"},
}
RELAX_ORDER = ["first screen filled", "no holes", "eyes: looks", "eyes: competing numbers", "eyes: answer in the top band",
               "first-screen load", "more novel than shared", "off shown first", "takeaways first", "takeaways on the page",
               "page length", "packed", "dense", "earns its place", "conveys something"]
COLS = 12
# (a check's budget is WORK, Z3's resource count (rlimit), never the clock: the same facts give the same page however
# loaded the machine. A second of budget is this much of each solver's work: what it did in a second of the master's
# checks on the owner's Mac under its usual load (measured 2026-12-07, a load of 12-18 on 14 cores: the SMT core about
# 10 M a second, the SAT core 2-4 M), so a budget asks about what the clock's budget asked there)
WORK_PER_SECOND = 10_000_000                     # the SMT core (the master's solver)
FD_WORK_PER_SECOND = 3_000_000                   # the SAT core (QF_FD: Model.fd_check)
WALL_FACTOR = 30                                 # (no solve's deadline: a check's clock backstop, times its budget)
PREFERENCES = "improving"                        # (how the preferences' weighted sum is minimised: "improving", a
#                                                   page of less weight given up asked for from the last satisfying one
#                                                   until none is; "cores", the core-guided rounds before, kept to compare)
PREF_SECONDS = 3.0                               # s of work: one improving check of the preferences (one that runs out
#                                                   ends the search; at 10 s the last check ran out on $system and the
#                                                   goal page all the same, 7 s more each)
PREF_BUDGET = 30.0                               # s of work: all the improving checks of one solve
CORE_REFINE = True                               # (why-not's deletion shrinks by each trial's own core)
NEARBY_SECONDS = 0.5                             # (a search for a witness near the page solved: Model.nearby)
HOLE_SECONDS = 5.0                               # s: a master check while the holes' level is still an aspiration
HOLE_ROUNDS = 6                                  # first screens packed over a holes' level before it is loosened
PLACE_NODES = 1_000_000                          # the exact placement searches' work a solve may spend on searches that
                                                 # decide nothing (``placeable``'s nodes, 200,000 each); past it each search
                                                 # gets PLACE_NODES_AFTER: the quick proofs still found (they generalise),
                                                 # the long undecided ones not walked (c33: 23 undecided searches, 193 s)
PLACE_NODES_AFTER = 20_000
HOLE_UNIT = 16                                   # px: the holes' area in the master in columns x this (a row gap)
PACKING_BOUNDS = True                            # (the master's packing-aware relaxation, row_weights: a switch only
#                                                   to measure it against the area alone; it cuts off no placeable page)
BANDS_LENGTH = __import__("os").environ.get("ERGOSTAT_BANDS_LENGTH", "0") == "1"     # (bands: the page's length
#                                                   in bands, exact; off: the area, as masonry. Measured 2026-12-07:
#                                                   exact, it binds where masonry's never did (its pages run 5.5 screens
#                                                   under a length of 4) and $system's first screen fell 85.7 -> 59.7:
#                                                   a changed rule, not a layout; proposals/bands.md)
BANDS_IMPLIED = __import__("os").environ.get("ERGOSTAT_BANDS_IMPLIED", "1") == "1"   # (bands: the masonry fits
#                                                   relaxations kept beside the exact band fit; a method switch)
SHORTER_DOMINATES = False                        # (7917debeb's pruning, reverted in 7bfb7d2cd: a switch to measure)
CROSS_DOMINANCE = True                           # (a rendering dominated by one of another component of its section,
#                                                   Model._prune_across: the same page, fewer choices; a switch to measure)
UNREACHED = 99                                   # a part the subject does not reach (ergostat's own bookkeeping)
SPANS = {"wide": [3, 4, 6, 8, 9, 12], "medium": [4, 6, 8, 12], "narrow": [12]}      # the grid's classes (style.css)
GAP = {"wide": 16, "medium": 12, "narrow": 12}                                      # description.ts GAPS row
OPTIONS = {"height", "legend", "split", "spark", "layout", "form", "columns", "per-row", "part", "loose"}
DATA_OPTIONS = {"start", "end", "lane"}          # (options read from the answer's columns, not chosen)              # the options the page applies (draw:)


def settings_of(given: dict | None) -> dict:
    """The thresholds and families, the model's ``page-solver:`` over the defaults (unknown names are refused by
    ``check_setting``)."""
    g = given or {}
    th = {**THRESHOLDS, **{k: float(v) for k, v in (g.get("thresholds") or {}).items() if k in THRESHOLDS}}
    fam = {k: bool((g.get("families") or {}).get(k, f["on"])) for k, f in FAMILIES.items()}
    return {"thresholds": th, "families": fam, "measure_after": bool(g.get("measure-after", False)),
            "solve": "monolithic" if g.get("solve") == "monolithic" else "benders",
            # (how the page is placed: masonry on the 12 columns (the default), or a stack of bands (bands.py; the
            # owner, 2026-12-07; proposals/bands.md), off until the owner decides)
            "layout": "bands" if g.get("layout") == "bands" else "masonry"}


def check_setting(v) -> list[str]:
    """What is wrong with a ``page-solver:`` setting, each in words (none: it is right)."""
    if v is None:
        return []
    if not isinstance(v, dict):
        return ["page-solver: a map of thresholds:, families: and measure-after:"]
    out = [f"page-solver: {k} is not a key (thresholds, families, measure-after, solve, layout)" for k in v
           if k not in ("thresholds", "families", "measure-after", "solve", "layout")]
    if v.get("layout") not in (None, "masonry", "bands"):
        out.append("page-solver.layout: masonry (the default) or bands (a stack of bands: proposals/bands.md)")
    if v.get("solve") not in (None, "benders", "monolithic"):
        out.append("page-solver.solve: benders (content in Z3, places by the packer) or monolithic (one formula)")
    for k, x in (v.get("thresholds") or {}).items():
        if k not in THRESHOLDS:
            out.append(f"page-solver.thresholds: {k} is not one ({', '.join(THRESHOLDS)})")
        elif isinstance(x, bool) or not isinstance(x, int | float) or x < 0:
            out.append(f"page-solver.thresholds.{k}: a number, 0 or more")
    for k, x in (v.get("families") or {}).items():
        if k not in FAMILIES:
            out.append(f"page-solver.families: {k!r} is not one ({', '.join(FAMILIES)})")
        elif not isinstance(x, bool):
            out.append(f"page-solver.families.{k}: true or false")
    return out


# ================================================================= the instance (constants; no solver here)

def _graph_of(sections: list[dict], answers: dict) -> dict:
    """The model's parts (id -> kind) as the page's own answers name them: its Parts section (``$system | as table``:
    kind, name), else its diagrams' nodes; and the wires its drawings draw. The takeaways read the role of what each is
    about from it."""
    nodes: dict = {}
    edges: set = set()
    for s in sections:
        a = answers.get(s["key"]) or {}
        cols = [c.get("name") if isinstance(c, dict) else c for c in a.get("columns") or []]
        if "kind" in cols and "name" in cols and isinstance(a.get("rows"), list):
            ki, ni = cols.index("kind"), cols.index("name")
            for r in a["rows"]:
                if isinstance(r, list) and len(r) > max(ki, ni):
                    nodes[f"{r[ki]}.{r[ni]}"] = str(r[ki])
                elif isinstance(r, dict):
                    nodes[f"{r.get('kind')}.{r.get('name')}"] = str(r.get("kind"))
        for n in a.get("nodes") or []:
            if isinstance(n, dict) and n.get("id") is not None and str(n["id"]) not in nodes:
                nodes[str(n["id"])] = str(n.get("kind") or "")
        for e in a.get("edges") or [] if isinstance(a.get("edges"), list) else []:
            if isinstance(e, dict) and e.get("source") is not None and e.get("target") is not None:
                edges.add((str(e["source"]), str(e["target"])))
    # (and the wires every drawing on the page draws: a part is wired to nothing only when none of them wires it, never
    # because one drawing of a selection, its stocks alone, leaves its flows out)
    # (and each drawing's wires, compared as the same thing in every drawing: a drawing whose wires another one draws
    # all of says no structure of its own, takeaways._drawing)
    wires = []
    for s in sections:
        a = answers.get(s["key"]) or {}
        if isinstance(a.get("nodes"), list) and isinstance(a.get("edges"), list) and a["edges"]:
            w = TK._wire_keys([n for n in a["nodes"] if isinstance(n, dict)],
                              [e for e in a["edges"] if isinstance(e, dict)], nodes)
            if w:
                wires.append(frozenset(w))
    return {"nodes": nodes, "edges": sorted(edges), "wires": wires}


def instance(sections: list[dict], answers: dict, band: str = "wide", drawn: dict | None = None,
             fold: int = 860, width: int | None = None, base: str = "", chrome: int = 0,
             drew_nothing: set | None = None, status: dict | None = None) -> dict:
    """The page's instance from its sections (each ``{key, title, kind, section, label?, materialization?}``: ``kind`` the
    component its configuration names) and their answers (by key), with the diagrams' drawn sizes (by key, drawnSize.ts
    ``{w, h, rw, rh}``). Returns ``{candidates, takeaways, band, fold, width, hash}``."""
    t0 = time.perf_counter()
    from .critic import sheet_as_document          # (a datasheet, C19: the document of fields the catalogue knows)
    sections = [sheet_as_document(s) for s in sections]
    spans = SPANS.get(band, SPANS["wide"])
    # (the grid the page draws on: its own width when it says it, else the band's; every size fact reads it)
    grid = f"{band}@{int(width)}" if isinstance(width, int | float) and width > 0 else band
    # (``status``: what the engine's status says of an item by its id (an open fault: off), a fact of its rows)
    context = {"base": base, "graph": _graph_of(sections, answers), "status": dict(status or {})}
    cands, asked = [], set()
    for s in sections:
        a = answers.get(s["key"])
        q = " ".join(str(s.get("query") or "").split())
        if s.get("query") and q in asked:
            continue                                # (the same query asked twice is one answer: the first kept)
        asked.add(q)
        if not isinstance(a, dict) or a.get("error"):
            continue
        dz = (drawn or {}).get(s["key"])
        ch = characteristics({**a, **({"drawn": dz} if dz else {})})
        if isinstance(s.get("draw"), dict):          # (its configuration's draw options: those the vocabulary reads)
            ch = {**ch, "draw": s["draw"]}
        if isinstance(dz, dict) and dz.get("empty"):
            ch = {**ch, "empty": True}           # (the canvas has nothing to draw: measured by the page)
        own = s.get("kind")
        # (relevance: the subject's own whole-slice sections 0; a part of it (a scope, a materialization's items) 1)
        distance = 0 if s.get("section") in ("candidate", "generated") else 1 if (s.get("label") or
                                                                                  s.get("section") == "items") else 0
        if s.get("internal"):
            distance = UNREACHED                     # (ergostat's own materialization: not a part of the subject at all)
        # (a rendering the page drew with almost nothing in it, measured there (useMasonry: drawn far shorter than its
        # facts): a fact of this section, `KEY|RID`, so it is not offered again)
        rs = [r for r in G.renderings(ch, own, grid) if set(r["options"]) <= OPTIONS
              and f"{s['key']}|{r['id']}" not in (drew_nothing or set())]
        # (a stock-and-flow drawing laid out as a snake of N stocks a row: its size measured by the page, `KEY|snake:N`;
        # each a rendering of the diagram with the draw options layout: snake, per-row: N)
        for vk, vz in sorted((drawn or {}).items()):
            # (one connected part of the drawing, or the whole without what is wired to nothing: the page cut it by
            # graph analysis (lib/layout/split.ts, the same as DiagramPanel draws with draw: part / loose) and measured
            # it, `KEY|part:I` and `KEY|loose`, with its nodes: a rendering of the section drawing that part only)
            if isinstance(vz, dict) and (vk.startswith(s["key"] + "|part:") or vk == s["key"] + "|loose"
                                         or vk.startswith(s["key"] + "|snake:")) and isinstance(vz.get("nodes"), list):
                ids = {str(x) for x in vz["nodes"]}
                sub = {**a, "nodes": [n for n in a.get("nodes") or [] if isinstance(n, dict) and str(n.get("id")) in ids],
                       "edges": [e for e in a.get("edges") or [] if isinstance(e, dict)
                                 and str(e.get("source", e.get("from"))) in ids and str(e.get("target", e.get("to"))) in ids],
                       "drawn": {k: vz[k] for k in ("w", "h", "rw", "rh") if k in vz}}
                chv = characteristics(sub)
                opt = {"part": int(vk.rsplit(":", 1)[1]), "loose": "quiet"} if "|part:" in vk else \
                    {"layout": "snake", "per-row": int(vk.rsplit(":", 1)[1]), "loose": "drop"} if "|snake:" in vk \
                    else {"loose": "drop"}
                tag = ",".join(f"{k}={x}" for k, x in opt.items())
                for r in G.renderings(chv, own, grid):
                    if r["component"] == "diagram":
                        rs.append({**r, "id": f"diagram[{tag}]:{r['form']}", "options": {**r["options"], **opt},
                                   "_chars": chv, "_nodes": ids})
                continue
            if not vk.startswith(s["key"] + "|snake:") or not isinstance(vz, dict):
                continue
            n = int(vk.rsplit(":", 1)[1])
            chv = characteristics({**a, "drawn": vz})
            for r in G.renderings(chv, own, grid):
                if r["component"] == "diagram":
                    rs.append({**r, "id": f"diagram[layout=snake,per-row={n}]:{r['form']}",
                               "options": {**r["options"], "layout": "snake", "per-row": n}, "_chars": chv})
        # (spans draw the columns named start and end unless told which: the answer's own start, end and lane columns,
        # by the roles the engine gives them, are the options it is drawn with, so it draws what its facts say)
        roles = {str(c.get("role")): str(c.get("name")) for c in ch.get("column") or [] if c.get("role")}
        span_cols = {k: roles[k] for k in ("start", "end", "lane") if k in roles and roles[k] != k}
        if span_cols:
            rs = [{**r, "options": {**r["options"], **span_cols}} if r["component"] == "spans" else r for r in rs]
        # (a takeaway about ergostat's own upkeep of the model (a modelling goal, its loop: content upkeep) is about no
        # part of the subject, as ergostat's own materialization is not (internal): out of reach, never asked for)
        tks = [{**t, "imp": round(float(t["importance"]), 2),
                **({"distance": UNREACHED} if t.get("content") == "upkeep" else {})}
               for t in TK.takeaways_for({"id": s["key"], "query": s.get("query") or "", "answer": a, "chars": ch},
                                         context)]
        by: dict = {}
        for r in rs:
            by.setdefault(r["component"], []).append(r)
        for comp, rr in by.items():
            if comp != own and not any(r.get("sized") == "exact" for r in rr):
                continue                            # (another component only where its drawing is held to its facts:
                #  catalogue tolerance <= 2 px; an estimate-sized one, an xy plot of a runs table, drew nothing there)
            if s.get("section") == "candidate" and comp != own and own in by:
                continue                            # (a candidate panel the base query's kind offers: its own component;
                #  the slice's sections are offered in every component that draws them)
            cid = s["key"] if comp == own else f"{s['key']}~{comp}"
            c = {"id": cid, "group": s["key"], "component": comp, "own": comp == own, "title": s.get("title") or s["key"],
                 "section": s.get("section"), "distance": distance, "chars": ch, "empty": bool(ch.get("empty"))}
            c["takeaways"] = tks
            # (what each column of one value is worth: its takeaways resting on it alone; the caption states the most
            # worth first, generator.said_once_stated)
            ch["once_worth"] = {n: max((t["imp"] for t in tks if t.get("rests_on") and all(
                str(r).startswith("row:") and str(r).split(":", 2)[-1] == n for r in t["rests_on"])), default=0)
                for n in G.said_once(ch)}
            dz = [t["distance"] for t in tks if isinstance(t.get("distance"), int | float)]
            c["distance"] = distance if distance == UNREACHED else min(dz) if dz else distance
            c["internal"] = bool(s.get("internal"))
            c["options"] = []
            for r in rr:
                for w in spans:
                    if w not in r["H"]:
                        continue
                    c["options"].append(_option(c, r, w, grid, fold, chrome))
            if c["options"]:
                cands.append(c)
    # (the candidates in an order of what they are worth, never the plan's: the most important takeaway each holds,
    # then its most data ink, then its id. The solver's search follows the order its variables are declared in, so
    # among pages of equal worth the one it finds first was the plan's order's: the same answers listed in another
    # order drew another page (review9: the program page's widths and lead panel moved with the sections' order)
    def worth(c):
        return (-max((float(t["imp"]) for t in c["takeaways"]), default=0.0),
                -max((int(o["data_ink"]) for o in c["options"]), default=0), str(c["id"]))
    cands.sort(key=worth)
    tks: dict = {}
    for c in cands:
        for t in c["takeaways"]:
            tks.setdefault(t["id"], {**t, "holders": []})["holders"].append(c["id"])
    for t in tks.values():
        t["conveyable"] = any(t["id"] in o["conveys"] for c in cands if c["id"] in t["holders"] for o in c["options"])
    inst = {"candidates": cands, "takeaways": tks, "band": band, "grid": grid, "fold": int(fold), "width": width,
            "spans": spans, "gap": GAP.get(band, 16),
            "seconds": round(time.perf_counter() - t0, 3)}
    inst["hash"] = hashlib.sha1(json.dumps(_signature(inst), sort_keys=True, default=str).encode()).hexdigest()[:16]
    return inst


def _option(c: dict, r: dict, w: int, band: str, fold: int, chrome: int = 0) -> dict:
    """One (rendering, span) of a candidate, with every constant the model reads at it. ``chrome``: what the page draws
    with each panel beside its rendering, measured by the page: since the textbook page (the owner, 2026-12-06: no
    headers) no heading over it, only its caption line under it, the takeaway it conveys said from its data; part of
    its height when it conveys one (the page draws a caption only then)."""
    px = cat.grid_px(w, band)
    hr = int(math.ceil(r["H"][w]))                     # (the rendering alone)
    ch = r.get("_chars") or c["chars"]
    pr = E.predict(r["component"], {k: x for k, x in r["options"].items() if k not in ("layout", "per-row", "part", "loose", "start", "end", "lane")}, r["form"],
                   ch, px, c["title"])
    di, ti = E.data_ink(pr["els"], (px, hr))
    comp = r["component"]
    ld = TK.load(c["takeaways"], r, w, hr, ch, band)   # (the takeaways it conveys, the elements they rest on)
    conveys = [t for t in ld["takeaways"] if _drawn_in(c, t, r.get("_nodes"))]
    # (its caption line, under it, only when what it conveys is worth saying: a takeaway of importance imp_page or more
    # that a caption may say (takeaways.captionable: "2 items", "4 parts in 3 stages", "approval is 0" are not
    # statements, they are ink the data does not need); a drawing's caption always: its subject, as a figure is labelled
    said = any(t["imp"] >= THRESHOLDS["imp_page"] and TK.captionable(t) for t in c["takeaways"] if t["id"] in conveys)
    # (and a line more when it says its columns of one value once: "every row: kind block", generator.said_once)
    once = bool(G.said_once_stated(ch, r["options"], px))
    h = hr + (int(chrome) if said or r["component"] in ("diagram", "graph") else 0) + (int(chrome) if once else 0)
    eye = E.eyes(pr["els"], px, fold) if pr["els"] else {"looks": 15.0, "answer_top": None, "numbers": 0}
    return {"rid": r["id"], "w": w, "h": h, "form": r["form"], "options": r["options"],
            "legible": bool(r["legible"].get(w)), "why": r["why"].get(w, ""),
            "data_ink": int(round(di / 100)), "template_ink": int(round(ti / 100)), "area": int(px * h // 100),
            "load": int(ld["elements"]), "looks": eye["looks"],
            "answer_top": int(eye["answer_top"]) if eye["answer_top"] is not None else None,
            "numbers": int(eye["numbers"]),
            "conveys": conveys}


def _once(chars: dict, options: dict, w: int, grid: str) -> list[list]:
    """The columns of one value in every row a table's column set leaves out that its caption states once
    (generator.said_once_stated, at its width): ``[[name, value], ...]``, in the answer's order."""
    return G.said_once_stated(chars, options, cat.grid_px(w, grid))


def _on_once(t: dict, once: list) -> bool:
    """Whether a takeaway rests on cells of the columns a table says once alone (``once``: _once's)."""
    cols = {str(n) for n, _ in once}
    refs = [str(r) for r in t.get("rests_on") or []]
    return bool(cols) and bool(refs) and all(r.startswith("row:") and r.split(":", 2)[-1] in cols for r in refs)


def _drawn_in(c: dict, tid: str, nodes: set | None) -> bool:
    """Whether a takeaway's nodes are in a rendering that draws only some of the drawing's nodes (a part)."""
    if nodes is None:
        return True
    t = next((x for x in c["takeaways"] if x["id"] == tid), None)
    refs = [r for r in (t or {}).get("rests_on") or [] if str(r).startswith("node:")]
    return all(str(r)[5:] in nodes for r in refs)


def _signature(inst: dict) -> list:
    """What the model reads of the instance: the data version a solved page is kept under (the same facts, the same
    page)."""
    return [inst["band"], inst["fold"] // 40, [(c["id"], [(o["rid"], o["w"], o["h"], o["legible"], o["data_ink"],
                                                          o["template_ink"], o["load"], tuple(o["conveys"]))
                                                         for o in c["options"]]) for c in inst["candidates"]],
            sorted((t["id"], t["imp"]) for t in inst["takeaways"].values())]


# ================================================================= the model


def _ink_ratio(o: dict) -> float:
    return o["data_ink"] / max(1, o["data_ink"] + o["template_ink"])


def _sig(o: dict) -> tuple:
    """Every constant of a rendering the model reads but what it conveys."""
    return (o["w"], o["h"], o["legible"], o["data_ink"], o["template_ink"], o["area"], o["load"], o["looks"],
            o["answer_top"], o["numbers"], o["grow"])


def _worse(b: dict, a: dict, same_takeaways=None) -> bool:
    """Whether rendering ``b`` is dominated by ``a``: at the same span conveying the same takeaways, ``a`` no shorter,
    no heavier to read, with no more large numbers, its answer no lower and no more looks to find, so ``b`` can do
    nothing ``a`` cannot do better under every rule (capacities, load, eyes; packing is monotone in height): left out,
    the same page. ``same_takeaways``: how two renderings' takeaways are compared (default: the same ids, one
    component's)."""
    # (equal under every rule, the one with less of its ink from its data is the worse: its address column or its
    # headings are template ink; the rules cannot tell them apart, the reader can)
    same = (a["h"], a["load"], a["numbers"], a["looks"]) == (b["h"], b["load"], b["numbers"], b["looks"])
    alike = same_takeaways(a, b) if same_takeaways else set(a["conveys"]) == set(b["conveys"])
    return (a is not b and a["w"] == b["w"] and alike
            # (a reaches what b can grow to. Tried 2026-12-07 and reverted: letting the shorter of two
            # renderings without a height range dominate the taller (the control drawing without its ten
            # lone collectors over the one with them) left "no holes" too little height to cover the
            # first screen, the packer's rounds ran out and $system's page was spilled: 89.9 -> 60.8 of
            # importance on the first screen. The taller is kept; what fills holes with ink that says
            # nothing is a rule question, docs/solver/proposals/review-1.md, review-3.md)
            and (a["grow"] >= b["grow"] or (SHORTER_DOMINATES and b["grow"] <= b["h"]))
            and a["h"] <= b["h"] and a["load"] <= b["load"] and a["numbers"] <= b["numbers"]
            and (a["answer_top"] or 0) <= (b["answer_top"] or 0) and a["looks"] <= b["looks"]
            and (not same or _ink_ratio(a) > _ink_ratio(b)))

class Model:
    """The grounded formula for one page: variables, predicates, rule families (each a selector), and incremental
    checks (push/pop) for aspirations and why-not."""

    def __init__(self, inst: dict, settings: dict, previous: dict | None = None, master: bool = True):
        """``master``: the content model only (logic-based Benders: what is on the page, drawn how and how wide, and
        what is on the first screen); the places are the packer's (``pack``), whose failures come back as no-goods.
        ``master=False``: the whole page in one formula, places as variables (the first version, kept to compare)."""
        import z3
        self.master = master
        self.z3 = z3
        self.inst, self.S = inst, settings
        self.th = settings["thresholds"]
        self.on = settings["families"]
        # the panel rules are unary (legible, dense, conveys something): an option they forbid is left out when the
        # formula is grounded (the same page, a smaller formula), and a candidate with no option left is answered "why
        # not" from those facts directly (``self.out``), no solver needed
        self.P, self.out = [], {}
        for c in inst["candidates"]:
            keep, why = [], {}
            if self.on.get("relevant") and c["distance"] > self.th["distance"]:
                self.out[c["id"]] = {"group": c["group"], "options": len(c["options"]), "by": {"relevant": len(c["options"])},
                                     "candidate": c}
                continue
            if c.get("empty") or all(o["form"] == "empty" for o in c["options"]):
                self.out[c["id"]] = {"group": c["group"], "options": len(c["options"]),
                                     "by": {"nothing to draw": len(c["options"])}, "candidate": c}
                continue
            for o in c["options"]:
                bad = [f for f in ("legible", "dense", "conveys something") if self.on.get(f) and not _passes(f, o, self.th)]
                for f in bad:
                    why[f] = why.get(f, 0) + 1
                if not bad:
                    keep.append(o)
            # (its HEIGHT RANGE, as the packer may use it: each option may be drawn taller, up to the tallest step of
            # its own rendering at its span (the same component, options but its height, and form) that conveys the
            # same takeaways with the same load and large numbers and meets the panel rules, so drawn taller it says
            # the same to every rule; the packer grows it into the empty space under it (``grow``). A step that
            # conveys more is an option of its own, the master's choice)
            keep = [dict(o) for o in keep]
            for o in keep:
                fam = (_family(o["rid"]), o["w"], o["form"], frozenset(o["conveys"]), o["load"], o["numbers"])
                o["grow"] = max([x["h"] for x in keep if x["h"] >= o["h"] and (_family(x["rid"]), x["w"], x["form"],
                                 frozenset(x["conveys"]), x["load"], x["numbers"]) == fam], default=o["h"])
            # (two renderings of one candidate the model cannot tell apart, every constant it reads the same, are one
            # choice: the first kept. The same page; fewer symmetric choices for the solver)
            seen, uniq = set(), []
            for o in keep:
                sig = (_sig(o), tuple(sorted(o["conveys"])))
                if sig not in seen:
                    seen.add(sig)
                    uniq.append(o)
            keep = uniq
            # (dominated renderings, _worse: left out, the same page)
            keep = [b for b in keep if not any(_worse(b, a) for a in keep)]
            if keep:
                self.P.append({**c, "options": keep})
            else:
                self.out[c["id"]] = {"group": c["group"], "options": len(c["options"]), "by": why, "candidate": c}
        self.dominated_across = self._prune_across(previous) if CROSS_DOMINANCE else 0
        # the takeaways by PROPOSITION (their key): two candidates asking the same thing convey one takeaway, and the
        # page's rules and coverage count it once
        self.TK, self.says_of = {}, {}
        for p in self.P:
            for t in p["takeaways"]:
                k = t.get("key") or t["id"]
                x = self.TK.setdefault(k, {"id": k, "kind": t["kind"], "says": t["says"], "imp": t["imp"],
                                           "caption": TK.captionable(t),
                                           "level": t.get("level"), "distance": t.get("distance"), "holders": [],
                                           "content": t.get("content") or "data",
                                           "conveyable": False})
                x["imp"] = max(x["imp"], t["imp"])
                x["holders"].append((p["id"], t["id"]))
                far = self.on.get("relevant") and isinstance(t.get("distance"), int | float) and \
                    t["distance"] > self.th["distance"]          # (a proposition about a part too far: never asked for)
                x["conveyable"] = x["conveyable"] or (not far and any(t["id"] in o["conveys"] for o in p["options"]))
                self.says_of[t["id"]] = t["says"]
        self.tids = {tid for x in self.TK.values() for _, tid in x["holders"]}
        seen = set(self.TK)
        self.unconveyable = [{"takeaway": k, "says": x["says"], "imp": x["imp"]} for k, x in self.TK.items()
                             if not x["conveyable"]]
        for c in inst["candidates"]:
            for t in c["takeaways"]:
                k = t.get("key") or t["id"]
                if k not in seen:
                    seen.add(k)
                    self.unconveyable.append({"takeaway": k, "says": t["says"], "imp": t["imp"]})
        self.F = int(inst["fold"])
        self.gap = int(inst["gap"])
        self.grounding: dict[str, float] = {}
        self.s = (settings.get("make_solver") or z3.Solver)()      # (a tactic solver for measurement, else Solver)
        self.work = self.aside = 0.0                    # (the solvers' work spent so far, in seconds of work; aside:
        #                                                  the part spent searching for witnesses, Model.nearby)
        self.fd, self.fd_had = None, 0                  # (the SAT core's copy of the formula, and how much of it it has)
        self.version = 0                                # (pops so far: a witness is checked again after one)
        self.centre = None                              # (the page solved: where why-not searches for witnesses)
        self.counter = 0                                # (names of fresh assumption literals: a count, never a clock)
        self.deadline = None                            # (the clock's backstop, perf_counter: set by solve)
        self.pages = []                                 # (each satisfying page found: [model, assertions it was checked
        #                                                  against, the solver's version (pops)]: witnesses, Model.witness)
        self.sel = {f: z3.Bool(f"family:{f}") for f in FAMILIES}
        self.packing_bounds, self.nogoods = [], []      # (the packing's valid inequalities; the proved no-goods)
        self.place_left = PLACE_NODES                    # (the undecided placement searches' work left: Model.placeable)
        # ("no holes" as an aspiration: holes at most holes_step %, loosened a step at a time (before any family is
        # given up) down to fill_page % covered; each level a selector, so a core names the level that cannot hold)
        st = max(1, int(settings["thresholds"]["holes_step"]))
        top_lvl = max(st, 100 - int(settings["thresholds"]["fill_page"]))
        self.hole_levels = list(range(st, top_lvl, st)) + [top_lvl]
        self.hole_sel = {L: z3.Bool(f"holes<={L}") for L in self.hole_levels}
        self.holes_at = self.hole_levels[0]
        self.says = {f: FAMILIES[f]["says"].format(**{k: _n(v) for k, v in self.th.items()}) for f in FAMILIES}
        self.says.update({f"holes<={L}": f"no holes: the first screen's empty space at most {L}% of it"
                          for L in self.hole_levels})
        t = time.perf_counter()
        self._declare()
        self.grounding["variables and predicates"] = round(time.perf_counter() - t, 3)
        for f in FAMILIES:
            if not self.on.get(f):
                continue                                # (a family switched off is not grounded at all)
            t = time.perf_counter()
            getattr(self, "_rule_" + f.replace(":", "").replace(" ", "_").replace("-", "_"))()
            self.grounding[f] = round(time.perf_counter() - t, 3)

    def _prune_across(self, previous: dict | None) -> int:
        """Dominated renderings ACROSS a section's components (its own and KEY~xy, KEY~stat ...), as ``_worse`` within
        one: one component's rendering conveying the same propositions as another's, no better under any rule, is left
        out. The same page: every rule reads a rendering's constants and the propositions (takeaway keys) it conveys,
        so the propositions must be the same ones with the same facts (importance, level, distance, content, kind,
        caption), and the preferences must not favour the dominated one's component: it is not the section's own when
        the other is not (own component), not the one the layout last solved here chose (stability), and its
        "first screen" weight (its most important takeaway) is no lower. A component left with no rendering is
        dropped; its section is still drawn by the others. Returns the renderings left out."""
        prev = (previous or {}).get("placed") or {}
        groups: dict = {}
        for p in self.P:
            groups.setdefault(p["group"], []).append(p)

        def facts(p):
            by = {}
            for t in p["takeaways"]:
                k = t.get("key") or t["id"]
                by[t["id"]] = (k, t["imp"], t.get("level"), t.get("distance"), t.get("content") or "data", t["kind"],
                               TK.captionable(t))
            return by

        def first_weight(p):                         # (solve's "first screen" preference weight)
            return max(1, int(round(max((t["imp"] for t in p["takeaways"]), default=1))))

        dropped = 0
        for gid, ps in groups.items():
            if len(ps) < 2:
                continue
            F = {p["id"]: facts(p) for p in ps}
            said = {p["id"]: {} for p in ps}             # (each component's own importance by key, as TK.redundancy's)
            for p in ps:
                for t in p["takeaways"]:
                    k = t.get("key") or t["id"]
                    said[p["id"]][k] = max(said[p["id"]].get(k, 0.0), float(t.get("importance", t["imp"])))
            kept_prev = (prev.get(gid) or {}).get("candidate")
            out: dict = {p["id"]: set() for p in ps}
            for q in ps:                                  # (q's renderings, each against every other component's)
                if q["id"] == kept_prev:
                    continue
                for p in ps:
                    if p is q or (q["own"] and not p["own"]) or first_weight(p) > first_weight(q):
                        continue

                    def alike(a, b, p=p, q=q):
                        fa = {F[p["id"]][t] for t in a["conveys"] if t in F[p["id"]]}
                        fb = {F[q["id"]][t] for t in b["conveys"] if t in F[q["id"]]}
                        return fa == fb and all(said[p["id"]].get(x[0]) == said[q["id"]].get(x[0]) for x in fa)
                    # (two renderings the model cannot tell apart, every constant it reads the same, are one choice,
                    # as within a component: the one of the component the preferences favour, else the first)
                    first = ps.index(p) < ps.index(q) or (p["own"] and not q["own"]) or first_weight(p) < first_weight(q)
                    for j, b in enumerate(q["options"]):
                        if j not in out[q["id"]] and any(
                                _worse(b, a, alike) or (first and _sig(a) == _sig(b) and alike(a, b))
                                for i, a in enumerate(p["options"]) if i not in out[p["id"]]):
                            out[q["id"]].add(j)
            for p in ps:
                if out[p["id"]]:
                    dropped += len(out[p["id"]])
                    p["options"] = [o for j, o in enumerate(p["options"]) if j not in out[p["id"]]]
        self.P = [p for p in self.P if p["options"]]
        return dropped

    # ---- declarations first: every variable and predicate
    def _declare(self):
        """Every variable first. A section (``group``: one answer) has one place, ``x, y, w, h``, and is drawn by at most
        one of its candidates (its components) in one (rendering, span): the choice ``at[p,r,w]``. So the pairwise rules
        (no overlap, packing) are over sections, not over every component that could draw one."""
        z3, s = self.z3, self.s
        Sum, If, And, Or, Not, Implies = z3.Sum, z3.If, z3.And, z3.Or, z3.Not, z3.Implies
        ymax = int(self.th["page_screens"] * self.F) + 4000
        self.V, self.G = {}, {}
        for p in self.P:
            g = self.G.setdefault(p["group"], {"id": p["group"], "members": []})
            g["members"].append(p["id"])
        for gid, g in self.G.items():
            g.update({k: z3.Int(f"{k}[{gid}]") for k in (("w", "h") if self.master else ("x", "y", "w", "h"))})
            # (a section's own names, never a candidate's: its own candidate's id is the section's key, and one name is
            # one variable in Z3, so "the section is included" was "its own component is chosen", and no other
            # component of it (KEY~xy, KEY~time-chart ...) could ever be: a scatter of a table was never drawn)
            g.update({"included": z3.Bool(f"included[section:{gid}]"), "top": z3.Bool(f"top[section:{gid}]"),
                      "visible": z3.Bool(f"visible[section:{gid}]")})
        for p in self.P:
            i, g = p["id"], self.G[p["group"]]
            v = {"included": z3.Bool(f"included[{i}]"), "legible": z3.Bool(f"legible[{i}]"),
                 "dense": z3.Bool(f"dense[{i}]"), "x": g.get("x"), "y": g.get("y"), "w": g["w"], "h": g["h"],
                 "top": z3.Bool(f"top[{i}]"), "visible": z3.Bool(f"visible[{i}]"),
                 "at": [z3.Bool(f"at[{i},{o['rid']},{o['w']}]") for o in p["options"]]}
            v["ren"] = {}
            for o, b in zip(p["options"], v["at"]):
                v["ren"].setdefault(o["rid"], []).append(b)
            self.V[i] = v
        for gid, g in self.G.items():
            pairs = [(o, b) for i in g["members"] for o, b in zip(next(p for p in self.P if p["id"] == i)["options"],
                                                                   self.V[i]["at"])]
            g["pairs"] = pairs
            s.add(z3.PbEq([(b, 1) for _, b in pairs] + [(Not(g["included"]), 1)], 1))
            if self.master:                          # (on the first screen: chosen here, its place the packer's)
                # (pure Booleans and pseudo-Boolean sums, no integer arithmetic: a panel on the first screen takes no
                # rendering taller than the screen; tb, "this rendering, on the first screen", is what the sums count)
                s.add(Implies(g["top"], g["included"]), g["visible"] == g["top"])
                s.add(*[Implies(g["top"], Not(b)) for o, b in pairs if o["h"] > self.F])
                g["tb"] = []
                for k, (o, b) in enumerate(pairs):
                    tb = z3.Bool(f"tb[{gid},{k}]")
                    s.add(tb == And(b, g["top"]))
                    g["tb"].append((o, tb))
                # (w and h as terms to read back, never asserted)
                g["w"], g["h"] = Sum([If(b, o["w"], 0) for o, b in pairs]), Sum([If(b, o["h"], 0) for o, b in pairs])
            else:
                s.add(g["w"] == Sum([If(b, o["w"], 0) for o, b in pairs]), g["h"] == Sum([If(b, o["h"], 0) for o, b in pairs]))
                s.add(g["x"] >= 0, g["x"] + g["w"] <= COLS, g["y"] >= 0, g["y"] <= ymax)
                s.add(Implies(Not(g["included"]), And(g["x"] == 0, g["y"] == 0)))
                s.add(g["top"] == And(g["included"], g["y"] + g["h"] <= self.F),
                      g["visible"] == And(g["included"], g["y"] < self.F))
            for i in g["members"]:
                v = self.V[i]
                s.add(v["included"] == Or(v["at"]), v["top"] == And(v["included"], g["top"]),
                      v["visible"] == And(v["included"], g["visible"]))
        self.conveys = {(p["id"], t["id"]): z3.Bool(f"conveys[{p['id']},{t['id']}]") for p in self.P
                        for t in p["takeaways"]}
        self.conveyed = {t: z3.Bool(f"conveyed[{t}]") for t in self.TK}
        self.conveyed_first = {t: z3.Bool(f"conveyed_first[{t}]") for t in self.TK}
        self.D = {}
        for p in self.P:
            i, v, opts = p["id"], self.V[p["id"]], p["options"]
            ats = v["at"]
            # functions of size and data: each a sum over the choice (integer tables over (r, w))
            term = lambda k: Sum([If(b, o[k], 0) for o, b in zip(opts, ats) if o[k]] or [z3.IntVal(0)])  # noqa: E731
            di, ti, area, load = term("data_ink"), term("template_ink"), term("area"), term("load")
            s.add(v["legible"] == Or([b for o, b in zip(opts, ats) if o["legible"]] or [z3.BoolVal(False)]))
            # (dense as a table over the choice: every quantity in it is a constant of the rendering and span, so the
            # same predicate, decided per option, with no arithmetic in the formula)
            s.add(v["dense"] == Or([b for o, b in zip(opts, ats) if _passes("dense", o, self.th)] or [z3.BoolVal(False)]))
            for t in p["takeaways"]:
                s.add(self.conveys[(i, t["id"])] == Or([b for o, b in zip(opts, ats) if t["id"] in o["conveys"]]
                                                       or [z3.BoolVal(False)]))
            self.D[i] = {"data_ink": di, "template_ink": ti, "area": area, "load": load,
                         "conveys_any": Or([self.conveys[(i, t["id"])] for t in p["takeaways"]] or [z3.BoolVal(False)])}
        for k, spec in self.TK.items():
            s.add(self.conveyed[k] == Or([self.conveys[h] for h in spec["holders"]]))
            s.add(self.conveyed_first[k] == Or([And(self.conveys[h], self.V[h[0]]["top"]) for h in spec["holders"]]))
        self.load_first = Sum([If(self.conveyed_first[t], 1, 0) for t in self.TK] or [z3.IntVal(0)]) + \
            Sum([If(And(self.V[p["id"]]["top"], self.D[p["id"]]["conveys_any"]), self.D[p["id"]]["load"], 0)
                 for p in self.P] or [z3.IntVal(0)])
        imps = sorted((t["imp"] for t in self.TK.values() if t["conveyable"]), reverse=True)
        self.top_t = None
        if imps and (len(imps) == 1 or imps[0] > imps[1]):
            self.top_t = next(t for t, x in self.TK.items() if x["conveyable"] and x["imp"] == imps[0])

    def _add(self, fam: str, c):
        self.s.add(self.z3.Implies(self.sel[fam], c))

    # ---- the rule families
    def _rule_legible(self):
        for p in self.P:
            self._add("legible", self.z3.Implies(self.V[p["id"]]["included"], self.V[p["id"]]["legible"]))

    def _rule_dense(self):
        for p in self.P:
            self._add("dense", self.z3.Implies(self.V[p["id"]]["included"], self.V[p["id"]]["dense"]))

    def _rule_conveys_something(self):
        for p in self.P:
            self._add("conveys something", self.z3.Implies(self.V[p["id"]]["included"], self.D[p["id"]]["conveys_any"]))

    def _rule_not_redundant(self):
        pass                                            # (one drawing a section: the section's choice, by construction)

    def _rule_no_wider_than_needed(self):
        pass                                            # (a preference, not a hard rule: solve's preferences read it)

    def _rule_earns_its_place(self):
        """(proposed, off: review-3.md) An included panel conveys a takeaway drawn from data."""
        z3 = self.z3
        for p in self.P:
            data = [self.conveys[(p["id"], t["id"])] for t in p["takeaways"] if t["id"] in self.tids
                    and (t.get("content") or "data") not in ("absence", "existence", "identifier")]
            self._add("earns its place", z3.Implies(self.V[p["id"]]["included"], z3.Or(data) if data else z3.BoolVal(False)))

    def _rule_coverage_counts_what_is_so(self):
        pass                                            # (read by coverage and coverage_at: what the aspirations count)

    def _counted(self) -> list:
        """The takeaways the coverage aspirations count: every conveyable one, or with "coverage counts what is so"
        (proposed, off) only those drawn from data."""
        on = self.on.get("coverage counts what is so")
        return [t for t, x in self.TK.items() if x["conveyable"]
                and not (on and x.get("content") in ("absence", "existence", "identifier"))]

    def _rule_said_once(self):
        """The same proposition (takeaway key) in two panels is a repeat the reader reads twice: at most one included
        panel conveys each key, anywhere on the page; which one is the rest of the model's (the owner's decision,
        2026-12-07: "yes, never show the same takeaway twice, choose the best option considering other things in the
        model"). Not in RELAX_ORDER: when the rules cannot all hold, others give way."""
        z3 = self.z3
        by_key: dict = {}
        for p in self.P:
            for t in p["takeaways"]:
                if t["id"] in self.tids:
                    by_key.setdefault(t["key"], {}).setdefault(p["group"], []).append(
                        z3.And(self.conveys[(p["id"], t["id"])], self.V[p["id"]]["included"]))
        for k, per in by_key.items():
            if len(per) > 1:
                self._add("said once", z3.PbLe([(z3.Or(v), 1) for v in per.values()], 1))

    def _rule_more_novel_than_shared(self):
        """Redundancy is soft (the owner, 2026-12-06; TAKEAWAYS.md 5a): for every included panel, the importance of the
        propositions (takeaway keys) it conveys that no other included panel conveys exceeds that of those another does.
        Panels of one section (its components) never count each other: only one of them is drawn."""
        z3 = self.z3
        data = TK.redundancy({p["id"]: [t for t in p["takeaways"] if t["id"] in self.tids] for p in self.P})
        group = {p["id"]: p["group"] for p in self.P}
        ck: dict = {}                                   # conveys_key[p, k]: p conveys some takeaway with key k
        for p in self.P:
            for t in p["takeaways"]:
                if t["id"] in self.tids:
                    ck.setdefault((p["id"], t["key"]), []).append(self.conveys[(p["id"], t["id"])])
        ck = {k: z3.Or(v) for k, v in ck.items()}
        for p in self.P:
            i = p["id"]
            mine = data["panels"].get(i, {})
            shared_keys = {k for k in mine if k in data["keys"]}
            if not shared_keys:
                continue                                # (nothing it holds is held elsewhere: novel by construction)
            # (pseudo-Boolean: novel > shared, as  sum novel_k w_k + sum (not shared_k) w_k >= 1 + sum w_k over shared)
            terms, bound = [], 1
            for k, imp in mine.items():
                w = int(round(100 * imp))
                if (i, k) not in ck:
                    continue
                others = [ck[(q, k)] for q in data["keys"].get(k, []) if q != i and group.get(q) != group[i]
                          and (q, k) in ck]
                other = z3.Or(others) if others else z3.BoolVal(False)    # (conveys implies included)
                terms.append((z3.And(ck[(i, k)], z3.Not(other)), w))
                terms.append((z3.Not(z3.And(ck[(i, k)], other)), w))
                bound += w
            if terms:
                self._add("more novel than shared", z3.Implies(self.V[i]["included"], z3.PbGe(terms, bound)))

    def _rule_no_overlap(self):
        if self.master:
            return                                  # (the packer's: pack)
        z3 = self.z3
        for A, B in itertools.combinations(self.G.values(), 2):
            self._add("no overlap", z3.Implies(z3.And(A["included"], B["included"]), z3.Or(
                A["x"] + A["w"] <= B["x"], B["x"] + B["w"] <= A["x"],
                A["y"] + A["h"] + self.gap <= B["y"], B["y"] + B["h"] + self.gap <= A["y"])))

    def _rule_shelves(self):
        if self.master:
            return                                  # (the packer's: pack)
        z3 = self.z3
        for A, B in itertools.combinations(self.G.values(), 2):
            self._add("shelves", z3.Implies(z3.And(A["included"], B["included"], A["y"] < B["y"] + B["h"],
                                                   B["y"] < A["y"] + A["h"]), A["y"] == B["y"]))

    def _rule_packed(self):
        if self.master:
            return                                  # (the packer's: pack)
        # (masonry, not rows: a section rests on the page's top or on one above it that it overlaps in x; its left and
        # right edges touch the page's edges or a section beside it that overlaps it in y, so a tall panel can stand
        # beside two short ones stacked: the owner, 2026-12-06, "maybe we've over-constrained our layout options")
        z3 = self.z3
        for v in self.G.values():
            others = [q for q in self.G.values() if q is not v]
            yov = lambda q: z3.And(q["included"], q["y"] < v["y"] + v["h"], v["y"] < q["y"] + q["h"])   # noqa: E731
            xov = lambda q: z3.And(q["x"] < v["x"] + v["w"], v["x"] < q["x"] + q["w"])                     # noqa: E731
            self._add("packed", z3.Implies(v["included"], z3.Or(v["y"] == 0, *[z3.And(q["included"], xov(q),
                      q["y"] + q["h"] + self.gap == v["y"]) for q in others])))
            self._add("packed", z3.Implies(v["included"], z3.Or(v["x"] == 0, *[z3.And(yov(q),
                      q["x"] + q["w"] == v["x"]) for q in others])))
            self._add("packed", z3.Implies(v["included"], z3.Or(v["x"] + v["w"] == COLS, *[z3.And(yov(q),
                      v["x"] + v["w"] == q["x"]) for q in others])))

    def _rule_first_screen_filled(self):
        """The first screen is filled with IMPORTANCE, not area (the owner, 2026-12-07: "i would have settled for data
        density, but importance is better"): the takeaways it conveys weigh at least ``fill_first`` per cent of what the
        ``fill_count`` most important conveyable takeaways weigh together (a reader takes in about four at a glance:
        Cowan). White space is "no holes"'s and the packer's."""
        z3 = self.z3
        imps = sorted((int(round(100 * x["imp"])) for x in self.TK.values() if x["conveyable"]), reverse=True)
        if not imps:
            return
        need = -(-int(self.th["fill_first"]) * sum(imps[:int(self.th["fill_count"])]) // 100)
        ts = [t for t, x in self.TK.items() if x["conveyable"]]
        self._add("first screen filled", z3.PbGe([(self.conveyed_first[t], int(round(100 * self.TK[t]["imp"])))
                                                  for t in ts], need))

    def _rule_no_holes(self):
        """Empty space on the first screen beside and under its panels (the owner, 2026-12-07: short panels beside a
        good one "leave a ton of white space"). Measured exactly by the packer (``pack``: each column's first screen
        not covered by a first-screen panel, after each is grown within its height range); a first screen it measures
        over the level comes back as a no-good under that level. Here, the master's part: when the page goes on past
        the first screen, the first screen's panels, each at its tallest growth, must have the area to cover it to the
        level (a necessary condition: the packer can do no better)."""
        if self.master:
            z3 = self.z3
            spill = z3.Or([z3.And(g["included"], z3.Not(g["top"])) for g in self.G.values()] or [z3.BoolVal(False)])
            # (in units of a column x HOLE_UNIT px, each term rounded up and the need down: still a necessary
            # condition, and small coefficients keep the pseudo-Boolean sum fast)
            # (a panel covers no more of a column than the first screen: its growth past the fold covers nothing, so
            # its cover is capped at the screen, still a necessary condition and a tighter one)
            terms = [(tb, -(-o["w"] * min(o["grow"] + self.gap, self.F) // HOLE_UNIT)) for g in self.G.values()
                     for o, tb in g["tb"]]
            if not terms:
                return
            for L in self.hole_levels:
                need = (100 - L) * COLS * self.F // (100 * HOLE_UNIT)
                self._add("no holes", z3.Implies(z3.And(self.hole_sel[L], spill), z3.PbGe(terms, need)))
            return
        """Empty space between panels, measured: the panels' area against the page's (12 x its bottom)."""
        z3 = self.z3
        self.bottom = z3.Int("bottom")
        area = []
        for g in self.G.values():
            self.s.add(z3.Implies(g["included"], self.bottom >= g["y"] + g["h"]), self.bottom >= 0)
            area += [z3.If(b, o["w"] * o["h"], 0) for o, b in g["pairs"]]
        self.area_all = z3.Sum(area) if area else z3.IntVal(0)
        self._add("no holes", 100 * self.area_all >= int(self.th["fill_page"]) * COLS * self.bottom)

    def _rule_page_length(self):
        if self.master and self.S.get("layout") == "bands" and BANDS_LENGTH:   # (in bands: exact, bands.py)
            from . import bands
            bands.encode_length(self)
            return
        if self.master:                             # (the page's area at most its length's: a capacity the packer meets)
            z3 = self.z3
            self._add("page length", z3.PbLe([(b, o["w"] * (o["h"] + self.gap)) for g in self.G.values()
                                              for o, b in g["pairs"]] or [(z3.BoolVal(False), 1)],
                                             COLS * (int(self.th["page_screens"] * self.F) + self.gap)))
            return
        for g in self.G.values():
            self._add("page length", self.z3.Implies(g["included"], g["y"] + g["h"] <= int(self.th["page_screens"] * self.F)))

    def _rule_relevant(self):
        for p in self.P:
            if p["distance"] > self.th["distance"]:
                self._add("relevant", self.z3.Not(self.V[p["id"]]["included"]))

    def _rule_takeaways_on_the_page(self):
        for t, spec in self.TK.items():
            if spec["conveyable"] and self.th["imp_page"] <= spec["imp"]:
                self._add("takeaways on the page", self.conveyed[t])

    def _rule_takeaways_first(self):
        for t, spec in self.TK.items():
            if spec["conveyable"] and spec["imp"] >= self.th["imp_first"]:
                self._add("takeaways first", self.conveyed_first[t])
        if self.top_t:
            self._add("takeaways first", self.conveyed_first[self.top_t])

    def _rule_off_shown_first(self):
        z3 = self.z3
        for k, x in self.TK.items():
            if x["conveyable"] and x.get("level") == "off" and (x.get("distance") is None or x["distance"] <= 1):
                self._add("off shown first", self.conveyed_first[k])

    def _rule_fits(self):
        """The first screen's panels fit on it: their areas (with the row gap) at most the screen's. A relaxation of
        the packing, which the packer then checks exactly (masonry), its failure a no-good back to the master."""
        if not self.master:
            return
        if self.S.get("layout") == "bands":         # (in bands: exact, bands.py; the relaxations below still hold of
            from . import bands                     #  every band layout, a placement like any, and are kept: implied,
            bands.encode_fits(self)                 #  they let a check refute a first screen sooner)
            if not BANDS_IMPLIED:
                return
        z3 = self.z3
        self._add("fits", z3.PbLe([(tb, o["w"] * (o["h"] + self.gap)) for g in self.G.values() for o, tb in g["tb"]]
                                  or [(z3.BoolVal(False), 1)], COLS * (self.F + self.gap)))
        if not PACKING_BOUNDS:
            return
        # (packing-aware, and still a relaxation: at every height the panels crossing it are a row of spans side by
        # side, so each row-weighting's sum of weight x (height + gap) is at most the screen's height (row_weights):
        # the widest row (two panels over half the columns are never side by side), the minimum widths a row can hold,
        # and every mix. Each holds of any first screen that can be placed at all, so it cuts off none; it is the
        # area's bound made exact for rows. Weights to integers by their common denominator)
        for u in row_weights(tuple(self.inst.get("spans") or SPANS["wide"])):
            d = math.lcm(*[x.denominator for x in u.values()])
            terms = [(tb, int(u[o["w"]] * d) * (o["h"] + self.gap)) for g in self.G.values() for o, tb in g["tb"]
                     if u.get(o["w"])]
            if terms:
                c = z3.PbLe(terms, d * (self.F + self.gap))
                self.packing_bounds.append(c)
                self._add("fits", c)
        # (and the panels never side by side, stacked (``stacks``): those over half the columns, with the tallest of
        # the narrower ones too wide to stand beside them, in the screen's height. "The tallest" as a threshold: for
        # each height H one of them reaches, the stack with H in place of it; heights to a row gap, rounded down, so
        # each is still implied)
        for K, E in stacks(self.inst.get("spans") or SPANS["wide"]):
            ks = [(tb, o["h"] + self.gap) for g in self.G.values() for o, tb in g["tb"] if o["w"] in K]
            if not ks:
                continue
            es = [(o["h"] + self.gap, tb) for g in self.G.values() for o, tb in g["tb"] if o["w"] in E]
            for H in sorted({h // self.gap * self.gap for h, _ in es} | {0}):
                big = [tb for h, tb in es if h >= H]
                c = z3.PbLe(ks + ([(z3.Or(big), H)] if H else []), self.F + self.gap)
                self.packing_bounds.append(c)
                self._add("fits", c)

    def _rule_first_screen_load(self):
        if self.master:                             # (pseudo-Boolean: the first screen's takeaways and their elements)
            z3 = self.z3
            terms = [(self.conveyed_first[t], 1) for t in self.TK] + \
                [(tb, o["load"]) for g in self.G.values() for o, tb in g["tb"] if o["load"]]
            self._add("first-screen load", z3.PbLe(terms or [(z3.BoolVal(False), 1)], int(self.th["load_first"])))
            return
        self._add("first-screen load", self.load_first <= int(self.th["load_first"]))

    def _holders_top(self):
        """The panels that can convey the top takeaway, each with its own takeaway id for it."""
        if not self.top_t:
            return []
        return [(next(p for p in self.P if p["id"] == pid), tid) for pid, tid in self.TK[self.top_t]["holders"]]

    def _rule_eyes_answer_in_the_top_band(self):
        z3 = self.z3
        for p, tid in self._holders_top():
            v = self.V[p["id"]]
            if self.master:                             # (the packer puts the top takeaway's panel first, at the top:
                far = [b for o, b in zip(p["options"], v["at"]) if (o["answer_top"] or 0) > int(self.th["top_band"])]
                if far:                                 #  so no rendering whose answer starts below the band)
                    self._add("eyes: answer in the top band", z3.Implies(z3.And(self.conveys[(p["id"], tid)], v["top"]),
                                                                         z3.Not(z3.Or(far))))
                continue
            off = z3.Sum([z3.If(b, o["answer_top"] or 0, 0) for o, b in zip(p["options"], v["at"])])
            at = v["y"]
            self._add("eyes: answer in the top band", z3.Implies(z3.And(self.conveys[(p["id"], tid)], v["top"]),
                                                                 at + off <= int(self.th["top_band"])))

    def _rule_eyes_competing_numbers(self):
        z3 = self.z3
        if self.master:
            terms = [(tb, o["numbers"]) for g in self.G.values() for o, tb in g["tb"] if o["numbers"]]
            if terms:
                self._add("eyes: competing numbers", z3.PbLe(terms, int(self.th["numbers_first"])))
            return
        terms = []
        for p in self.P:
            v = self.V[p["id"]]
            n = [z3.If(b, o["numbers"], 0) for o, b in zip(p["options"], v["at"]) if o["numbers"]]
            if n:
                terms.append(z3.If(v["visible"], z3.Sum(n), 0))
        if terms:
            self._add("eyes: competing numbers", z3.Sum(terms) <= int(self.th["numbers_first"]))

    def _rule_eyes_looks(self):
        z3 = self.z3
        for p, tid in self._holders_top():
            v = self.V[p["id"]]
            bad = [b for o, b in zip(p["options"], v["at"]) if o["looks"] > self.th["looks_max"]]
            if bad:
                self._add("eyes: looks", z3.Implies(self.conveys[(p["id"], tid)], z3.Not(z3.Or(bad))))

    # ---- checks
    def active(self, relaxed=()) -> list:
        return [self.sel[f] for f in FAMILIES if self.on.get(f) and f not in relaxed] + (
            [self.hole_sel[self.holes_at]] if self.on.get("no holes") and "no holes" not in relaxed else [])

    def loosen_holes(self, core, base: list) -> list | None:
        """When a core names the holes' level and a looser one is left: the next level, in ``base`` (None: none)."""
        if not any(str(c).startswith("holes<=") for c in core or []) or self.holes_at == self.hole_levels[-1]:
            return None
        self.holes_at = self.hole_levels[self.hole_levels.index(self.holes_at) + 1]
        return [b for b in base if not str(b).startswith("holes<=")] + [self.hole_sel[self.holes_at]]

    def hole_cut(self, cut: list, share: float):
        """A first screen the packer measured with holes of ``share`` % is not one at any level under it."""
        z3 = self.z3
        no = z3.Not(z3.And([z3.And(i["lit"], i["gtop"]) for i in cut]))
        for L in self.hole_levels:
            if L < share:
                self.s.add(z3.Implies(z3.And(self.sel["no holes"], self.hole_sel[L]), no))

    def coverage_at(self, first: bool, lvl: int):
        """Coverage at least ``lvl`` per cent, pseudo-Boolean: the conveyed takeaways' importance (hundredths)."""
        z3 = self.z3
        ts = self._counted()
        imp = {t: int(round(100 * self.TK[t]["imp"])) for t in ts}
        tot = sum(imp.values())
        if not tot:
            return z3.BoolVal(True)
        return z3.PbGe([((self.conveyed_first if first else self.conveyed)[t], imp[t]) for t in ts], -(-lvl * tot // 100))

    def coverage(self, first: bool):
        z3 = self.z3
        # (in hundredths, integers: an importance of 5.5 as a real made the coverage a mixed integer and real sum, the
        # aspiration checks timing out at 30 s; the same meaning, integer arithmetic)
        ts = self._counted()
        imp = {t: int(round(100 * self.TK[t]["imp"])) for t in ts}
        tot = sum(imp.values())
        got = z3.Sum([z3.If((self.conveyed_first if first else self.conveyed)[t], imp[t], 0) for t in ts]
                     or [z3.IntVal(0)])
        return got, tot

    def _limits(self, s, timeout_s: float, rate: int):
        s.set("rlimit", max(rate // 4, int(timeout_s * rate)))
        wall = (self.deadline - time.perf_counter()) if self.deadline is not None else timeout_s * WALL_FACTOR
        s.set("timeout", max(1000, int(wall * 1000)))

    def placeable(self, items: list[dict], placement: bool = False):
        """``placeable`` on this page's first screen within the solve's search work: the nodes walked by searches
        that decided nothing are counted (``place_left``, PLACE_NODES; one answered from the cache walks none); once
        it is spent each search walks PLACE_NODES_AFTER at most. A proof or a placement is never charged: it is what
        the packing converges by. Work, never the clock: the same facts, the same page."""
        n = 200_000 if self.place_left > 0 else PLACE_NODES_AFTER
        its = tuple(sorted(((int(i["w"]), int(i["h"]) + self.gap) for i in items), reverse=True))
        hits = _search.cache_info().hits
        r, _, used = _search(its, int(self.F), int(self.gap), int(n))
        if r is None and _search.cache_info().hits == hits:
            self.place_left -= used
        return placeable(items, self.F, self.gap, nodes=n, placement=placement)

    def check(self, assumptions, timeout_s: float, aside: bool = False):
        """A check with a budget of ``timeout_s`` seconds of WORK (Z3's resource count, ``WORK_PER_SECOND`` a second),
        not of the clock: the same facts get the same answer however busy the machine is. A clock limit stays only as
        a backstop (the whole solve's deadline, else ``WALL_FACTOR`` times the budget), for a machine so loaded that the
        work takes far longer."""
        self._limits(self.s, timeout_s, WORK_PER_SECOND)
        before = _work_count(self.s)
        r = self.s.check(*assumptions)
        done = max(0, _work_count(self.s) - before) / WORK_PER_SECOND
        self.work += done
        if aside:                                       # (a search for a witness: never counted against a budget, so
            self.aside += done                          #  what the budgets decide is as without it)
        if r == self.z3.sat:
            self.pages.append([self.s.model(), 0, self.version])
        return r

    def fd_check(self, assumptions, timeout_s: float):
        """The same check by Z3's SAT core with its own pseudo-Boolean constraints (``QF_FD``), on its own copy of the
        formula (every assertion so far): the master is pure Booleans and pseudo-Boolean sums, which the SAT core
        often decides where the SMT core runs out (the owner's $system, 2026-12-07: first-screen coverage 30 % under
        page 60 % unreachable in 2-4 s, where the SMT core had no answer in its 10). Its defaults only:
        ``pb.resolve=rounding`` was faster again but unsound in z3 5.4.1 (it answered unsat to four satisfiable
        coverage levels of $system, each a page the other two solvers found and checked). A decided answer of either
        is the formula's. Returns the answer and its page (None: not sat)."""
        z3 = self.z3
        if self.fd is None:
            self.fd, self.fd_had = z3.SolverFor("QF_FD"), 0
        A = self.s.assertions()
        if len(A) > self.fd_had:
            self.fd.add([A[i] for i in range(self.fd_had, len(A))])
            self.fd_had = len(A)
        self._limits(self.fd, timeout_s, FD_WORK_PER_SECOND)
        before = _work_count(self.fd)
        r = self.fd.check(*assumptions)
        self.work += max(0, _work_count(self.fd) - before) / FD_WORK_PER_SECOND
        if r == z3.sat:
            m = self.fd.model()
            self.pages.append([m, 0, self.version])
            return r, m
        return r, None

    def witness(self, lits: list, q=None) -> bool:
        """Whether a page found by an earlier check satisfies every assertion, every literal in ``lits`` and ``q``:
        then a check of them is sat, and needs not be asked (the same answer, no search). Each page is checked against
        the assertions made since it was last checked (they only grow; a pop starts it again)."""
        z3 = self.z3
        want = z3.And(list(lits) + ([q] if q is not None else []))
        A = None
        for x in self.pages:
            m, upto, ver = x
            if upto < 0 or not z3.is_true(m.eval(want, model_completion=True)):
                continue
            if A is None:
                A = list(self.s.assertions())
            if ver != self.version or upto > len(A):
                upto, x[2] = 0, self.version
            if upto < len(A) and not z3.is_true(m.eval(z3.And(A[upto:]), model_completion=True)):
                x[1] = -1                               # (an assertion since breaks it: never a witness again)
                continue
            x[1] = len(A)
            return True
        return False

    def spent(self) -> float:
        """The solver's work so far, in seconds of work (deterministic: the budget's clock), but the searches for
        witnesses (``aside``)."""
        return self.work - self.aside

    def nearby(self, lits: list, q, free: set, centre) -> bool:
        """A witness searched for near a page found (``centre``): the question ``q`` with every section but those in
        ``free`` kept as it is there, first the first screen's (the rest free: room made below the fold), then the
        rest's (the first screen free). Each a small search (``NEARBY_SECONDS``, aside); a page found is a witness
        (``pages``), proving the question sat as a check of it would; none found, nothing is concluded."""
        z3 = self.z3
        if not self.master or centre is None:
            return False
        ev = lambda e: z3.is_true(centre.eval(e, model_completion=True))           # noqa: E731
        self.counter += 1
        a = z3.Bool(f"near:{self.counter}")
        self.s.add(z3.Implies(a, q))
        for part in (True, False):                      # (the first screen kept, then the rest kept)
            fix = []
            for gid, g in self.G.items():
                top = ev(g["top"])
                if gid in free or top != part:
                    continue
                b = next((b for _, b in g["pairs"] if ev(b)), None)
                fix += [b if b is not None else z3.Not(g["included"]), g["top"] if top else z3.Not(g["top"])]
            if self.check(list(lits) + [a] + fix, NEARBY_SECONDS, aside=True) == z3.sat:
                return True
        return False


def _work_count(s) -> int:
    """The solver's context's resource count so far (rlimit units)."""
    try:
        st = s.statistics()
        return int(st.get_key_value("rlimit count")) if "rlimit count" in st.keys() else 0
    except Exception:
        return 0


def _fact(f: str, xs: list[dict]) -> str:
    opts = [o for x in xs for o in x["candidate"]["options"]]
    if f == "legible":                           # (at its widest span: the most it can be)
        why = max(((o["w"], o["why"]) for o in opts if o["why"]), default=(0, ""))[1]
        return f": at its widest, {why}" if why else ""
    if f == "dense":
        best = max((round(100 * o["data_ink"] / max(1, o["data_ink"] + o["template_ink"])) for o in opts), default=0)
        return f": its best data-ink {best}%"
    return ""


def _passes(f: str, o: dict, th: dict) -> bool:
    """Whether one (rendering, span) meets a panel rule: the same thresholds the formula states (dense[p])."""
    if f == "legible":
        return o["legible"]
    if f == "dense":
        di, ti = o["data_ink"], o["template_ink"]
        return 100 * di >= th["data_ink"] * (di + ti) and 100 * di >= th["density"] * o["area"]
    return bool(o["conveys"])


def _n(x: float) -> str:
    return f"{x:g}"


# ================================================================= solving

def solve(inst: dict, settings: dict | None = None, previous: dict | None = None, why_not: bool = True,
          log=lambda *a: None, header: dict | None = None, on_page=None, yields=None) -> dict:
    """Solve one page: the families as hard rules (given up in RELAX_ORDER, said, only when the whole set is
    unsatisfiable), the coverage aspirations raised, the preferences as MaxSMT, the why-not cores for each section left
    out or kept off the first screen. Returns the placement, the conflicts and the profile (where the time went).

    Each solve in a Z3 context of its own: Z3's search depends on what its context already holds (its terms' ids, its
    caches), so in a process that had solved pages before (the server, all day) the same facts got another page:
    $system's first screen 95.7 solved first, 77.8 solved again in the same process. A caller never runs two solves
    at once, nor other Z3 work beside one (the server's lock, web/layout_solve.py).

    ``yields() -> bool``: another solve waits for this one (the server's lock). The page is placed and given
    (``on_page``) whatever; its why-nots after it are only explanation, so they stop and say so while another page
    waits, never holding a reader's page behind them (c32: a look's pages waited 95-239 s behind each other's why-nots)."""
    import z3
    z3.z3._main_ctx = None                              # (a fresh main context: the next term made creates it)
    S = settings or settings_of(None)
    th = S["thresholds"]
    budget = float(th["solve_seconds"])
    t0 = time.perf_counter()
    prof: dict = {"instance": inst.get("seconds")}
    tb = time.perf_counter()
    M = Model(inst, S, previous, master=S.get("solve", "benders") != "monolithic")
    # (the budget is the solver's WORK, in seconds of it (Model.check), never the clock: the same facts, the same page,
    # however loaded the machine; the clock is only a backstop at the budget's end, for a machine far slower)
    M.deadline = t0 + budget
    left = lambda: max(2.0, budget - M.spent())                           # noqa: E731
    prof["grounding"] = {**M.grounding, "total": round(time.perf_counter() - tb, 3)}
    prof["size"] = {"candidates": len(M.P), "options": sum(len(p["options"]) for p in M.P),
                    "takeaways": len(M.TK), "assertions": len(M.s.assertions())}
    checks = []

    def timed(label, assumptions, timeout):
        t, w = time.perf_counter(), M.spent()
        r = M.check(assumptions, timeout)
        checks.append({"what": label, "result": str(r), "seconds": round(time.perf_counter() - t, 3),
                       "work": round(M.spent() - w, 3), "budget": round(timeout, 3)})
        log(f"  {label}: {r} ({checks[-1]['seconds']} s)")
        return r

    def asked(label, assumptions, timeout):
        """A master check of the packer's loop: the SMT core alone (the SAT core decided none of them in time on the
        captured pages, and cost a second each), its page."""
        r = timed(label, assumptions, timeout)
        return r, (M.s.model() if r == z3.sat else None)

    def decided(label, assumptions, timeout):
        """A check asked of the SMT core as before; when it runs out, of the SAT core (Model.fd_check, half the
        budget again): either's decided answer is the formula's. So the solver's history, and every page after, is
        the same as before whenever nothing runs out. Returns the answer and its page (sat)."""
        r = timed(label, assumptions, timeout)
        if r != z3.unknown:
            return r, (M.s.model() if r == z3.sat else None)
        t, w = time.perf_counter(), M.spent()
        r, m = M.fd_check(assumptions, timeout / 2)
        checks.append({"what": label + " (SAT core)", "result": str(r), "seconds": round(time.perf_counter() - t, 3),
                       "work": round(M.spent() - w, 3), "budget": round(timeout / 2, 3)})
        log(f"  {label} (SAT core): {r} ({checks[-1]['seconds']} s)")
        return r, m

    # 1. the rules, all on; the families given up one at a time (said) when they cannot all hold
    relaxed: list[str] = []
    page_conflict = None
    r = timed("the rules", M.active(), left())
    if r == z3.unsat:
        page_conflict = _family_core(M, M.active(), None, min(60.0, left()))
        while r == z3.unsat and left() > 10:          # (give up the family of the core latest in RELAX_ORDER's order)
            core = _family_core(M, M.active(relaxed), None, min(30.0, left())) or []
            if M.loosen_holes(core, []) is not None:      # (the holes' level loosened a step before any family goes)
                r = timed(f"the rules, holes at most {M.holes_at}%", M.active(relaxed), left())
                continue
            f = next((f for f in RELAX_ORDER if f in core), None)
            if f is None:
                break
            relaxed.append(f)
            r = timed(f"the rules without {', '.join(relaxed)}", M.active(relaxed), left())
    if page_conflict is not None:
        page_conflict = {"what": "every rule at once", "constraints": [
            {"id": f, "says": M.says.get(f, f), "kind": "hard"} for f in page_conflict]}
    if r != z3.sat:
        return {"ok": False, "why": "no page satisfies the rules" if r == z3.unsat else "the budget ran out",
                "conflicts": [page_conflict] if page_conflict else [], "profile": {**prof, "checks": checks},
                "relaxed": relaxed}
    last = M.s.model() if r == z3.sat else None
    # 2. aspirations: the page's coverage, then (that kept) the first screen's, raised a step at a time
    base = M.active(relaxed)
    step = int(th["coverage_step"])
    asp = {}
    unknown: dict = {}                                   # (each aspiration check that ran out of work, how often)
    for first in (False, True):
        got, tot = M.coverage(first)
        best, lo, hi = 0, 1, 100 // step                 # (levels step..100, a binary search: unknown is not reached)
        kept = None
        if tot and last is not None:                     # (the level the last satisfying page already reaches: a floor)
            try:
                have = last.eval(got, model_completion=True).as_long()
                lvl0 = (100 * have // tot) // step * step
            except Exception:
                lvl0 = 0
            if lvl0 > 0:
                kept = z3.Bool(f"aspire:{'first' if first else 'page'}>={lvl0}")
                M.s.add(z3.Implies(kept, M.coverage_at(first, lvl0)))
                best, lo = lvl0, lvl0 // step + 1
        def reach(page) -> int:                          # (the level a satisfying page already reaches)
            try:
                return (100 * page.eval(got, model_completion=True).as_long() // tot) // step * step
            except Exception:
                return 0
        while tot and lo <= hi and left() > 10:
            mid = (lo + hi) // 2
            lvl = mid * step
            c = z3.Bool(f"aspire:{'first' if first else 'page'}>={lvl}")
            M.s.add(z3.Implies(c, M.coverage_at(first, lvl)))
            what = f"{'first-screen' if first else 'page'} coverage >= {lvl}%"
            rr, page = decided(what, base + [c], min(10.0, left()))
            if rr == z3.unknown:
                # (a level whose check ran out of work, counted and said: not reached, as unsat is. Asked once more with
                # twice the work it stayed unknown on the goal page (2026-12-07, the solve 165 -> 259 s), so not asked)
                unknown[what] = unknown.get(what, 0) + 1
            if rr == z3.sat:
                got_lvl = max(lvl, min(100, reach(page)))  # (the page may prove a higher level: no check for it)
                if got_lvl > lvl:
                    c = z3.Bool(f"aspire:{'first' if first else 'page'}>={got_lvl}")
                    M.s.add(z3.Implies(c, M.coverage_at(first, got_lvl)))
                best, lo = got_lvl, got_lvl // step + 1
                kept = c
                last = page
            else:
                hi = mid - 1
        if best:
            base = base + [kept]
        asp["first" if first else "page"] = best
    # 3. preferences (soft; a core-guided MaxSAT: each soft literal assumed, those in a core given up, the heaviest
    # kept first): the section's own component (the page's configuration), the layout last solved here, the first screen
    t = time.perf_counter()
    prev = (previous or {}).get("placed") or {}
    soft: list[tuple] = []
    for p in M.P:
        v = M.V[p["id"]]
        if not p["own"]:
            soft.append((3, "own component", z3.Not(v["included"])))
        q = prev.get(p["group"])
        if q and q.get("candidate") == p["id"]:
            soft.append((2, "stability", v["included"]))
            # (its section's span as before: one of the section's choices at that span, in pure Booleans (the same as
            # w[section] == w, since at most one choice is made), so the master stays pseudo-Boolean)
            soft.append((1, "stability", z3.Or([b for o, b in M.G[p["group"]]["pairs"] if o["w"] == int(q.get("w", 0))]
                                               or [z3.BoolVal(False)])))
        # (on the first screen, weighed by what it conveys: the most important takeaway it holds; a panel of
        # importance 1 is given up first when they cannot all be there)
        top_imp = max((t["imp"] for t in p["takeaways"] if t["id"] in M.tids), default=1)
        soft.append((max(1, int(round(top_imp))), "first screen", z3.Implies(v["included"], v["top"])))
        if M.on.get("no wider than needed"):          # (proposed, off: review-1.md)
            narrowest: dict = {}
            for o in p["options"]:
                k = frozenset(o["conveys"])
                narrowest[k] = min(narrowest.get(k, 99), o["w"])
            for o, b in zip(p["options"], v["at"]):
                if o["w"] > narrowest[frozenset(o["conveys"])]:
                    soft.append((1, "no wider than needed", z3.Not(b)))
    lits = []
    for k, (wgt, why, c) in enumerate(sorted(soft, key=lambda x: -x[0])):
        b = z3.Bool(f"prefer:{why}:{k}")
        M.s.add(z3.Implies(b, c))
        lits.append((b, why, wgt, c))
    on = [b for b, _, _, _ in lits]
    given_up: list[str] = []
    model = None
    pref = {"method": PREFERENCES, "of": len(lits), "weight": sum(w for _, _, w, _ in lits), "rounds": 0}

    def cost(m) -> int:                              # (the weight of the preferences a page does not meet)
        return sum(w for _, _, w, c in lits if not z3.is_true(m.eval(c, model_completion=True)))

    if PREFERENCES == "improving" and lits:
        # (solution-improving, anytime: every preference asked at once first (sat: the page as before); else from the
        # last satisfying page, a page of less weight given up asked for until none is (the optimum, proved), a check
        # runs out of work or the preferences' work is spent. The objective is the same weighted sum; only how it is
        # sought changed. The page kept is the best found, never worse than the one the aspirations left)
        tw = M.spent()
        pref["first"] = cost(last) if last is not None else None
        r = timed("preferences", base + on, min(20.0, left()))       # (as before: the same page when sat)
        pref["rounds"] = 1
        if r == z3.sat:
            model = M.s.model()
        elif last is not None:
            best_m, best_c = last, cost(last)
            k = 0
            while best_c > 0 and left() > 10 and M.spent() - tw < PREF_BUDGET:
                k += 1
                g = z3.Bool(f"prefer:cost<{best_c}:{k}")
                M.s.add(z3.Implies(g, z3.PbLe([(z3.Not(b), w) for b, _, w, _ in lits], best_c - 1)))
                r = timed(f"preferences: given up under {best_c}", base + [g],
                          min(PREF_SECONDS, left(), max(1.0, PREF_BUDGET - (M.spent() - tw))))
                m = M.s.model() if r == z3.sat else None
                pref["rounds"] += 1
                if r != z3.sat:
                    pref["proved"] = r == z3.unsat
                    break
                c = cost(m)
                if c < best_c:
                    best_m, best_c = m, c
            model = best_m
        pref["work"] = round(M.spent() - tw, 3)
    else:                                            # ("cores": the method before, kept to compare)
        lits3 = [(b, y, w) for b, y, w, _ in lits]
        for _ in range(40):
            if left() < 10:
                break
            r = timed("preferences", base + on, min(20.0, left()))
            pref["rounds"] += 1
            if r == z3.sat:
                model = M.s.model()
                break
            if r != z3.unsat:
                break
            core = set(str(x) for x in M.s.unsat_core())
            drop = [b for b in on if str(b) in core]
            if not drop:
                break
            # (the lightest in the core; never named `last`, the last satisfying page this falls back on: given that
            # name it made the fallback a Boolean, "'BoolRef' object has no attribute 'eval'" on the owner's $system)
            lightest = min(drop, key=lambda b: next(w for x, _, w in lits3 if x is b))
            on = [b for b in on if b is not lightest]
            given_up.append(next(y for x, y, _ in lits3 if x is lightest))
        if model is None:                            # (the budget spent: the last satisfying page, never none)
            model = M.s.model() if M.check(base, min(60.0, max(left(), 10.0))) == z3.sat else last
    if model is not None and lits:
        met = [z3.is_true(model.eval(c, model_completion=True)) for _, _, _, c in lits]
        pref["cost"], pref["kept"] = cost(model), sum(met)
        if PREFERENCES == "improving":
            given_up = [y for (_, y, _, _), ok in zip(lits, met) if not ok]
            # (what the page drawn keeps, the packer's checks after a no-good assume. Measured, not kept: a bound on
            # the weight given up instead (any preferences), whose checks after a no-good ran out: goal page 36 -> 63 s;
            # the improving checks by the SAT core: more rounds, the same cost, 18 s more)
            on = [b for (b, _, _, _), ok in zip(lits, met) if ok]
    prof["preferences_solved"] = pref
    prof["preferences"] = round(time.perf_counter() - t, 3)
    # 4. the subproblem: the packer places what the master chose; a first-screen set it cannot place is a no-good,
    # and the master is asked again (with the preferences it kept)
    pos, rounds, tp = None, 0, time.perf_counter()
    chosen = model                                   # (the master's choice under every preference, before any no-good)
    info: dict = {}
    best = None                                      # (the first screen with the least holes packed: kept to fall back on)
    tried: dict = {}                                 # (first screens packed over each holes' level)
    if M.master:
        while rounds < 40:
            rounds += 1
            pos, cut, info = pack(M, model)
            holes_on = bool(M.on.get("no holes")) and "no holes" not in relaxed
            if pos is not None and (not holes_on or info["share"] <= M.holes_at or not cut):
                break
            if pos is None and not cut:
                break
            if pos is not None:                      # (placed, its holes over the level: a no-good under that level)
                if best is None or info["share"] < best[0]:
                    best = (info["share"], pos, model, info)
                # (HOLE_ROUNDS first screens tried at a level, none under it: the level is loosened a step, and the
                # best packed so far kept when it is under the new one)
                tried[M.holes_at] = tried.get(M.holes_at, 0) + 1
                nb = M.loosen_holes(["holes<="], base) if tried[M.holes_at] > HOLE_ROUNDS else None
                if nb is not None:
                    base = nb
                    checks.append({"what": f"holes at most {M.holes_at}% (after {HOLE_ROUNDS} first screens over the "
                                           f"level before)", "result": "loosened", "seconds": 0.0})
                    if best[0] <= M.holes_at:
                        _, pos, model, info = best
                        break
                M.hole_cut(cut, info["share"])
                checks.append({"what": f"packed: holes {info['share']}% of the first screen, over {M.holes_at}%",
                               "result": "no-good", "seconds": 0.0})
            else:
                # (a no-good that generalises: no placement at all exists (``placeable``, an exact search, by
                # the panels' sizes), so the least set of those sections that still has none, over every variant of
                # each at its span or wider and its height or taller, with any others on the first screen beside them:
                # no such first screen can be placed either. When the search is not decided, the first screen as
                # chosen, exactly (its sections, renderings, and no other on it): what the packer failed to place)
                why = M.placeable(cut) if M.S.get("layout") != "bands" else None
                if why is False:
                    for i in list(cut):
                        trial = [x for x in cut if x is not i]
                        if trial and M.placeable(trial) is False:
                            cut = trial
                    gone = _lifted(M, cut)
                    M.s.add(z3.Not(gone))
                    M.nogoods.append(gone)                   # (what it rules out: checked, tests/test_layout_z3page)
                    tried["proved"] = tried.get("proved", 0) + 1
                else:
                    on_top = {i["g"] for i in cut}
                    M.s.add(z3.Not(z3.And([z3.And(i["lit"], i["gtop"]) for i in cut]
                                          + [z3.Not(g["top"]) for gid, g in M.G.items() if gid not in on_top])))
                    tried["undecided"] = tried.get("undecided", 0) + 1
                checks.append({"what": f"not placed: {len(cut)} panels" + (" (none can be, proved: spans and heights "
                                f"{sorted((i['w'], i['h']) for i in cut)})" if why is False else ""),
                               "result": "no-good", "seconds": 0.0})
            # (while "no holes" holds, a check gets HOLE_SECONDS: an aspiration not reached in that time is not
            # reached, as the coverage levels are, and the level is loosened a step; past the last, the family given up)
            budget_of = lambda: min(HOLE_SECONDS if "no holes" not in relaxed and M.on.get("no holes") else 30.0,  # noqa: E731
                                    left())
            r = timed(f"after a no-good ({rounds})", base + on, budget_of())
            found = M.s.model() if r == z3.sat else None
            if r != z3.sat:
                r, found = asked(f"after a no-good ({rounds}), without the preferences", base, budget_of())
                on = [] if r == z3.sat else on
            while r != z3.sat and left() > 10:       # (the rules and what packing proved cannot hold together: the
                if r == z3.unknown:                  #  family the core gives up first, said)
                    nb = M.loosen_holes(["holes<="], base) if "no holes" not in relaxed else None
                    if nb is None and "no holes" not in relaxed and M.on.get("no holes"):
                        relaxed.append("no holes")       # (its last level not reached in time: given up, said)
                        nb = [b for b in base if str(b) != "family:no holes" and not str(b).startswith("holes<=")]
                    if nb is None:
                        break
                    base = nb
                    r, found = asked(f"after a no-good ({rounds}), holes at most {M.holes_at}%", base, budget_of())
                    continue
                core = _family_core(M, base, None, min(30.0, left())) or []
                nb = M.loosen_holes(core, base)
                if nb is not None:                   # (the holes' level loosened a step first)
                    base = nb
                    r, found = asked(f"after a no-good ({rounds}), holes at most {M.holes_at}%", base, budget_of())
                    continue
                f = next((f for f in RELAX_ORDER if f in core and f not in relaxed), None)
                if f is None:
                    asp_lits = [b for b in base if str(b).startswith("aspire:") and str(b) in core]
                    if not asp_lits:
                        break
                    base = [b for b in base if b is not asp_lits[-1]]          # (an aspiration lowered instead)
                else:
                    relaxed.append(f)
                    base = [b for b in base if str(b) != f"family:{f}"]
                r, found = asked(f"after a no-good ({rounds}), without {f or 'an aspiration'}", base,
                                   min(30.0, left()))
            if r != z3.sat:
                break
            model = found                            # (the SMT core's page, or the SAT core's where it ran out)
        if best is not None and (pos is None or (cut and info.get("share", 0) > best[0])):
            _, pos, model, info = best               # (the rounds or the budget spent: the least holes packed)
        if pos is not None and info.get("share", 0) > M.holes_at and "no holes" not in relaxed and M.on.get("no holes"):
            relaxed.append("no holes")               # (said: the page drawn has more holes than the level asked)
        if pos is None and chosen is not None:      # (the master's first choice, under every preference: its first
            # screen as far as it fits, the least important below the fold. Not its last: forty no-goods later it had
            # forbidden every good first screen, and $system's spilled page led with one part of its drawing)
            model = chosen
            pos, _, info = pack(M, model, spill=True)
            if pos is not None and "fits" not in relaxed:
                relaxed.append("fits")
        if pos is None:
            return {"ok": False, "why": "the packer placed no first screen the master chose", "conflicts": [],
                    "profile": {**prof, "checks": checks}, "relaxed": relaxed}
    prof["packing"] = {"rounds": rounds, "seconds": round(time.perf_counter() - tp, 3),
                       **{k: v for k, v in tried.items() if isinstance(k, str)}}
    lay = read(M, model, pos, info.get("grown"))
    lay["holes"] = {k: info[k] for k in ("holes", "share", "H1") if k in info} | {"level": M.holes_at}
    lay["layout"] = S.get("layout", "masonry")
    if info.get("bands") is not None:                # (the bands the page is drawn in, top to bottom: bands.py)
        lay["bands"] = info["bands"]
    measured = None
    if S.get("measure_after"):
        measured = _measure_after(M, base, lay, min(60.0, left()))
    if on_page is not None:                          # (the page, at once: its why-nots follow)
        from .review import ledger, review
        early = {"ok": True, **lay, "conflicts": [], "aspiration": asp, "aspiration_unknown": unknown, "relaxed": relaxed, "top_takeaway": M.top_t,
                 "unconveyable": M.unconveyable, "thresholds": th, "hash": inst.get("hash"),
                 "profile": {**prof, "checks": list(checks), "total": round(time.perf_counter() - t0, 3)},
                 "families": {f: {"on": bool(M.on.get(f)) and f not in relaxed, "says": M.says[f]} for f in FAMILIES}}
        early["review"] = review(inst, early, S, header)
        early["ledger"] = ledger(inst, early)
        on_page(early)
    # 4. why not: each section left out, and each kept off the first screen, a minimal core of families
    conflicts = []
    tw = time.perf_counter()
    waits = (lambda: bool(yields())) if yields is not None else (lambda: False)          # noqa: E731
    left_why = lambda: 0.0 if waits() else left()                                       # noqa: E731
    if why_not:
        groups: dict = {}
        for p in M.P:
            groups.setdefault(p["group"], []).append(p)
        direct: dict = {}
        for cid, x in M.out.items():
            direct.setdefault(x["group"], []).append(x)
        for g, xs in direct.items():
            if g in groups:
                continue
            cs = []
            if any("nothing to draw" in x["by"] for x in xs):
                cs.append({"id": "nothing to draw", "says": "its answer is empty: nothing to draw", "kind": "fact"})
            for f in ("relevant", "legible", "dense", "conveys something"):
                n = sum(x["by"].get(f, 0) for x in xs)
                if n:
                    says = M.says[f] + f" (it breaks it in {n} of its {sum(x['options'] for x in xs)} renderings and spans)"
                    if f == "relevant" and any(x["candidate"].get("internal") for x in xs):
                        says = "it is ergostat's own materialization, not a part of the subject (relevant)"
                    cs.append({"id": f, "says": says + _fact(f, xs), "kind": "hard"})
            conflicts.append({"panel": g, "what": "on the page", "constraints": cs})
        # (the questions, each "can it be": asked together first. A page with ANY of them is a witness for those it
        # has (Model.witness answers them sat, no check of their own); when none of them can be, each cannot, and
        # only its core is left to find. The same answers as asked one at a time, far fewer searches)
        asks = {}
        for g, ps in groups.items():
            placed = lay["placed"].get(g)
            if not placed:
                asks[g] = ("on the page", z3.Or([M.V[p["id"]]["included"] for p in ps]))
            elif not placed["top"] and any(t["imp"] >= th["imp_page"] for p in ps for t in p["takeaways"]):
                asks[g] = ("on the first screen", z3.Or([M.V[p["id"]]["top"] for p in ps]))
        M.centre = model
        _witness_together(M, base, [q for _, q in asks.values()], left_why)
        for g, ps in groups.items():
            if left_why() < 5:
                conflicts.append({"panel": g, "what": "not asked: another page's solve was waiting" if waits()
                                  else "not asked: the budget ran out", "constraints": []})
                continue
            placed = lay["placed"].get(g)
            if not placed:
                q = asks[g][1]
                c = _family_core(M, base, q, min(10.0, left_why()), {g})
                if c:
                    conflicts.append({"panel": g, "what": "on the page", **_explained(M, c, ps)})
            elif g in asks:
                q = asks[g][1]
                c = _family_core(M, base, q, min(10.0, left_why()), {g})
                if c:
                    conflicts.append({"panel": g, "what": "on the first screen", **_explained(M, c, ps)})
    prof["why_not"] = round(time.perf_counter() - tw, 3)
    prof["checks"] = checks
    prof["total"] = round(time.perf_counter() - t0, 3)
    unconv = M.unconveyable
    from .review import ledger, review
    res = {"ok": True, **lay, "conflicts": conflicts}
    found = review(inst, res, S, header)
    return {"ok": True, "review": found, "ledger": ledger(inst, res), **lay, "aspiration": asp, "aspiration_unknown": unknown, "preferences_given_up": given_up, "relaxed": relaxed, "page_conflict": page_conflict,
            "conflicts": conflicts, "unconveyable": unconv, "top_takeaway": M.top_t,
            "families": {f: {"on": bool(M.on.get(f)) and f not in relaxed, "says": M.says[f]} for f in FAMILIES},
            "thresholds": th, "profile": prof, "measured": measured, 
            "hash": inst.get("hash")}


def _lifted(M: Model, cut: list[dict]):
    """What a proved no-good rules out, by SIZES (a lifted cut): every first screen with, for each panel of the
    unplaceable set, a panel of its own at that span or wider and that height or taller (a placement of those would
    place the set, each cut down to its size). Such panels exist exactly when Hall's condition holds: for every set A
    of the set's sizes no larger than one another (an antichain), the first-screen panels at least as large as one of
    A are as many as the set's panels at least as large as one of A. So it is the conjunction of those counts, each a
    pseudo-Boolean sum (a section is one panel: its choices are exclusive)."""
    import z3
    hall = _hall([(i["w"], i["h"]) for i in cut])
    if hall is None:                                # (too many to state: the sections as chosen, each at its size or more)
        return z3.And([z3.Or([tb for o, tb in M.G[i["g"]]["tb"] if o["w"] >= i["w"] and o["h"] >= i["h"]]
                             or [z3.BoolVal(False)]) for i in cut])
    out = []
    for A, need in hall:
        lits = [tb for g in M.G.values() for o, tb in g["tb"] if any(o["w"] >= a[0] and o["h"] >= a[1] for a in A)]
        out.append(z3.PbGe([(t, 1) for t in lits], need) if len(lits) >= need else z3.BoolVal(False))
    return z3.And(out)


def _hall(sizes: list[tuple], most: int = 256) -> list | None:
    """Hall's condition for panels at least as large as each of ``sizes`` (span, height): each antichain A of the
    distinct sizes with how many of ``sizes`` are at least as large as one of A; panels P contain such a set exactly
    when, for each, at least that many of P are at least as large as one of A. None: more than ``most`` antichains."""
    ge = lambda a, b: a[0] >= b[0] and a[1] >= b[1]                         # noqa: E731
    ds = sorted(set(sizes))
    anti = []
    for k in range(1, len(ds) + 1):
        for A in itertools.combinations(ds, k):
            if not any(a != b and ge(a, b) for a in A for b in A):
                anti.append(A)
                if len(anti) > most:
                    return None
    return [(A, sum(1 for t in sizes if any(ge(t, a) for a in A))) for A in anti]


def _complete(M: Model, m) -> bool:
    try:
        return all(m.eval(M.V[p["id"]]["included"], model_completion=True) is not None for p in M.P)
    except Exception:
        return False


def pack(M: Model, m, spill: bool = False) -> tuple[dict | None, list, dict]:
    """The subproblem (logic-based Benders): place the sections the master chose, at the spans and heights it chose,
    masonry on the 12 columns (each on the lowest skyline under it, the leftmost of equals), the first screen's set
    wholly on the first screen; each first-screen panel then grown within its height range into the empty space under
    it (``grow``: drawn taller, it says the same to every rule); its holes measured. Tried in three orders (the top
    takeaway's panel and the most important first; the tallest first; the widest first), the one with the least holes
    kept. Returns the places, the no-good and the measure: when no order can place the first-screen set, none and that
    set, minimised (sound for this packer: it is its feasibility check); when placed, the places, the first-screen
    set as chosen (a no-good should its holes be over the level), and ``{holes, share, H1, grown}``."""
    import z3
    ev = lambda e: m.eval(e, model_completion=True)                         # noqa: E731
    items = []
    for gid, g in M.G.items():
        if not z3.is_true(ev(g["included"])):
            continue
        o, b = next((o, b) for o, b in g["pairs"] if z3.is_true(ev(b)))
        top = z3.is_true(ev(g["top"]))
        imp = max((M.TK[k]["imp"] for k, x in M.TK.items() for pid, tid in x["holders"] if tid in o["conveys"]),
                  default=0)
        first = bool(M.top_t) and any(tid in o["conveys"] for _, tid in M.TK[M.top_t]["holders"])
        items.append({"g": gid, "w": o["w"], "h": o["h"], "grow": max(o["h"], int(o.get("grow") or o["h"])), "top": top,
                      "imp": imp + (100 if first else 0), "lit": b, "gtop": g["top"]})
    if M.S.get("layout") == "bands":
        from . import bands
        lay = lambda its: bands.place(its, M.F, M.gap, M.inst.get("spans") or SPANS["wide"],   # noqa: E731
                                      int(M.th["page_screens"] * M.F) if BANDS_LENGTH else None)
    else:
        lay = lambda its: _skyline(its, M.F, M.gap, place=lambda t: M.placeable(t, placement=True))  # noqa: E731
    got = lay(items)
    if got is not None:
        return got["pos"], [i for i in items if i["top"]], got
    if spill:                                       # (no time left to ask the master again: the least important of its
        for i in sorted([i for i in items if i["top"]], key=lambda i: i["imp"]):   # first screen go below the fold,
            i["top"] = False                        # one at a time, until the rest is placed; never no page at all)
            got = lay(items)
            if got is not None:
                return got["pos"], [i for i in items if i["top"]], got
    # (the first screen it cannot place: the no-good's, minimised by the master's loop where a proof allows)
    return None, [i for i in items if i["top"]], {}


def _skyline(items: list[dict], F: int, gap: int, place=None) -> dict | None:
    """Masonry: the first screen's panels first (each on the lowest skyline under it), grown into the space under
    them, then the rest. The first screen's holes: of each column, down to ``H1`` (the fold when the page goes on past
    it, else the first screen panels' bottom), what no first-screen panel covers (a panel covers its height and the
    row gap under it). ``{pos, grown, holes (columns x px), share (% of 12 x H1), H1}`` of the order with the least
    holes. When none of the three orders places the first screen, the exact search's placement (``placeable``: each
    panel on the skyline under it, in an order and at columns it finds) when one exists, else None: what cannot be
    placed is only what no placement can place. ``place(tops) -> (answer, positions)``: that search (a solve's, within
    its work: Model.placeable)."""
    orders = [lambda i: (-i["imp"], -i["h"]), lambda i: (-i["h"], -i["w"]), lambda i: (-i["w"], -i["h"])]
    tops = [i for i in items if i["top"]]
    best = None
    for key in orders:
        sky, pos, ok = [0] * COLS, {}, True
        for it in sorted(tops, key=key):
            x, y = _lowest(sky, it["w"])
            if y + it["h"] > F:
                ok = False
                break
            pos[it["g"]] = (x, y)
            for c in range(x, x + it["w"]):
                sky[c] = y + it["h"] + gap
        if not ok:
            continue
        got = _measured(items, pos, F, gap, key)
        if best is None or got["share"] < best["share"]:
            best = got
    if best is None and tops:
        ok, pos = place(tops) if place is not None else placeable(tops, F, gap, placement=True)
        if ok:
            best = {**_measured(items, pos, F, gap, orders[0]), "searched": True}
    return best


def _measured(items: list[dict], pos: dict, F: int, gap: int, key, H1: int | None = None, cap: dict | None = None) -> dict:
    """A first screen placed (``pos``: each first-screen panel's column and top): each grown, the lowest first, to the
    next first-screen panel under it in its columns, else to H1; its holes measured; the rest placed under it, each on
    the lowest skyline, in the order ``key``. (The band packer, bands.py: ``H1`` given, and ``cap``, the lowest bottom
    each may grow to: its band's.)"""
    tops = [i for i in items if i["top"]]
    rest = [i for i in items if not i["top"]]
    hs = {i["g"]: i["h"] for i in tops}
    if H1 is None:
        H1 = F if rest else max((pos[i["g"]][1] + hs[i["g"]] for i in tops), default=0)
    for it in sorted(tops, key=lambda i: -pos[i["g"]][1]):
        x, y = pos[it["g"]]
        under = [pos[q["g"]][1] - gap for q in tops if q is not it and pos[q["g"]][1] >= y + hs[it["g"]]
                 and pos[q["g"]][0] < x + it["w"] and x < pos[q["g"]][0] + q["w"]]
        hs[it["g"]] = max(hs[it["g"]], min(it["grow"], min(under, default=H1) - y, (cap or {}).get(it["g"], H1) - y))
    holes = 0
    for c in range(COLS):
        cov = sorted((pos[i["g"]][1], pos[i["g"]][1] + hs[i["g"]] + gap) for i in tops
                     if pos[i["g"]][0] <= c < pos[i["g"]][0] + i["w"])
        y0 = covered = 0
        for a, b in cov:
            a, b = max(a, y0), min(b, H1)
            if b > a:
                covered += b - a
                y0 = b
        holes += H1 - covered
    share = round(100 * holes / (COLS * H1), 1) if H1 else 0.0
    sky = [0] * COLS
    for it in tops:
        x, y = pos[it["g"]]
        for c in range(x, x + it["w"]):
            sky[c] = max(sky[c], y + hs[it["g"]] + gap)
    place = dict(pos)
    for it in sorted(rest, key=key):
        x, y = _lowest(sky, it["w"])
        place[it["g"]] = (x, y)
        for c in range(x, x + it["w"]):
            sky[c] = y + it["h"] + gap
    return {"pos": place, "grown": dict(hs), "holes": holes, "share": share, "H1": H1}


@functools.lru_cache(maxsize=64)
def row_weights(spans: tuple, cols: int = COLS) -> list[dict]:
    """The packing's valid inequalities, as weights on the spans: every ``u`` (u[w] >= 0) with sum u[w] <= 1 over each
    row of spans side by side (a multiset of spans summing to at most ``cols``), the vertices of that polytope. At any
    height on the first screen the panels crossing it are such a row, so for a first screen that can be placed at all
    (by any placement, so by the packer) sum_i u[w_i] (h_i + gap) <= F + gap: the fractional strip packing's bound,
    contiguity left out (Fekete and Schepers' dual feasible functions; the configuration LP's dual). It holds of every
    placeable first screen, so it cuts off none: a necessary condition, like the area (u = w / 12, among them), with
    the widest row (u = 1 for a span over half) and every mix between. Each ``{w: Fraction}``, the zero left out."""
    from fractions import Fraction
    spans = sorted({int(w) for w in spans if 0 < int(w) <= cols})
    rows, stack = set(), [((), 0)]
    while stack:                                    # (every multiset of spans fitting side by side, then the maximal)
        r, s = stack.pop()
        rows.add(r)
        for w in spans:
            if (not r or w >= r[-1]) and s + w <= cols:
                stack.append((r + (w,), s + w))
    maxi = [r for r in rows if r and not any(sum(r) + w <= cols for w in spans)]
    cons = [[Fraction(r.count(w)) for w in spans] for r in maxi]
    n, out = len(spans), set()
    eye = [[Fraction(int(i == j)) for j in range(n)] for i in range(n)]
    for pick in itertools.combinations(range(len(cons) + n), n):
        A = [cons[k] if k < len(cons) else eye[k - len(cons)] for k in pick]
        b = [Fraction(1) if k < len(cons) else Fraction(0) for k in pick]
        u = _solve_exact(A, b)
        if u is None or any(x < 0 for x in u) or not any(u):
            continue
        if all(sum(c * x for c, x in zip(row, u)) <= 1 for row in cons):
            out.add(tuple(u))
    # (a vertex dominated by another, no larger in any span, says less: left out)
    vs = [u for u in out if not any(v != u and all(a >= b for a, b in zip(v, u)) for v in out)]
    return [{w: x for w, x in zip(spans, u) if x} for u in sorted(vs)]


def _solve_exact(A: list, b: list) -> list | None:
    """A x = b over the rationals (Gauss-Jordan), None when singular."""
    n = len(A)
    M = [list(r) + [v] for r, v in zip(A, b)]
    for c in range(n):
        p = next((r for r in range(c, n) if M[r][c] != 0), None)
        if p is None:
            return None
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[r][c] != 0:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * x for a, x in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def stacks(spans: list[int], cols: int = COLS) -> list[tuple[set, set]]:
    """The packing's other valid inequalities: sets of panels that are never side by side, so stacked in the first
    screen's height. Panels of spans over half the columns never are (two of them are wider than the page), and one
    more beside them only if it is narrow enough: for each such least span m, ``(K, E)``: K the spans m or wider (all of
    them stacked), E the narrower spans too wide to stand beside an m (one of them, stacked with K): sum over K of
    (h + gap), plus the tallest of E's, at most F + gap. A column's height bound: every placed first screen meets it."""
    spans = sorted({int(w) for w in spans if 0 < int(w) <= cols})
    return [({w for w in spans if w >= m}, {w for w in spans if w < m and w + m > cols})
            for m in spans if 2 * m > cols]


def _bounded_out(its: list[tuple[int, int]], height: int, weights: list[dict], cliques: list) -> bool:
    """Whether panels of ``(span, height + gap)`` break a valid inequality in ``height``: no placement of them exists."""
    for d, u in weights:
        if sum(u.get(w, 0) * h for w, h in its) > d * height:
            return True
    for K, E in cliques:
        if sum(h for w, h in its if w in K) + max((h for w, h in its if w in E), default=0) > height:
            return True
    return False


def placeable(items: list[dict], F: int, gap: int, nodes: int = 200_000, placement: bool = False):
    """Whether a first screen's panels can be placed on it AT ALL (any order, any columns), not only by the packer's
    three orders: True, False (proved: no placement exists), or None (not decided within ``nodes``). Complete: take a
    placement's panels by their tops and put each, in that order, at its columns on the skyline of those before it:
    each lands no lower than it was, so still a placement; repeated, the tops stop moving, and then each panel sits on
    the skyline at its columns and the tops come in order. So a search over which panel next and its columns, each on
    the skyline under it and no higher up the page than the one before (every column below that top is closed: no
    later panel can start under it), finds a placement when one exists. A first screen this proves unplaceable the
    packer cannot place, nor any with more panels on it, or any of them wider or taller: the generalising no-good's
    proof. ``placement``: ``(answer, {g: (x, y)})``, the placement found (by the items' ``g``) when there is one."""
    its = tuple(sorted(((int(i["w"]), int(i["h"]) + gap) for i in items), reverse=True))
    r, found, _ = _search(its, int(F), int(gap), int(nodes))
    if not placement:
        return r
    if not r:
        return r, None
    pos, free = {}, sorted(items, key=lambda i: (-int(i["w"]), -int(i["h"])))
    for w, h, x, y in found:                        # (each size's place to one panel of that size)
        i = next(i for i in free if (int(i["w"]), int(i["h"]) + gap) == (w, h))
        free.remove(i)
        pos[i["g"]] = (x, y)
    return True, pos


@functools.lru_cache(maxsize=4096)
def _search(its: tuple, F: int, gap: int, nodes: int) -> tuple:
    """``placeable``'s search over the panels' sizes ``(span, height + gap)``: ``(answer, the places found, the nodes it
    searched)``; the same sizes, the same answer (kept)."""
    top = F + gap
    found: list = []
    spans = sorted({w for w, _ in its} | {COLS})
    weights = [(d, {w: int(x * d) for w, x in u.items()}) for u in row_weights(tuple(spans))
               for d in [math.lcm(*[x.denominator for x in u.values()])]]
    cliques = stacks(spans)
    if any(w > COLS or h > top for w, h in its) or sum(w * h for w, h in its) > COLS * top \
            or _bounded_out(its, top, weights, cliques):
        return False, (), 0
    seen: set = set()
    count = [0]

    def go(sky: tuple, left: tuple) -> bool | None:
        if not left:
            return True
        key = (min(sky, sky[::-1]), left)            # (a placement's mirror is one)
        if key in seen:
            return False
        count[0] += 1
        if count[0] > nodes:
            return None
        # (every panel left starts no lower than the lowest of the skyline, so all of them in the band above it)
        if sum(w * h for w, h in left) > sum(top - s for s in sky) or _bounded_out(left, top - min(sky), weights,
                                                                                    cliques):
            seen.add(key)
            return False
        if any(all(max(sky[x:x + w]) + h > top for x in range(COLS - w + 1)) for w, h in set(left)):
            seen.add(key)                           # (a panel left with no columns it fits under the fold)
            return False
        undecided = False
        for k, (w, h) in enumerate(left):
            if k and left[k - 1] == (w, h):
                continue                            # (two panels of one size: one order of them)
            rest = left[:k] + left[k + 1:]
            for x in range(COLS - w + 1):
                y = max(sky[x:x + w])
                if y + h > top:
                    continue
                # (the skyline closed below y: no later panel starts lower)
                r = go(tuple(max(c, y) for c in sky[:x]) + (y + h,) * w + tuple(max(c, y) for c in sky[x + w:]), rest)
                if r:
                    found.append((w, h, x, y))
                    return True
                undecided = undecided or r is None
        if undecided:
            return None
        seen.add(key)
        return False

    r = go((0,) * COLS, its)
    return r, tuple(found), count[0]


def _lowest(sky: list, w: int) -> tuple[int, int]:
    best = None
    for x in range(0, COLS - w + 1):
        y = max(sky[x:x + w])
        if best is None or y < best[1]:
            best = (x, y)
    return best


def _family(rid: str) -> str:
    """A rendering id without its height: the steps of one rendering's height range share it."""
    return re.sub(r"height=[^,\]]*,?", "", rid).replace(",]", "]").replace("[]", "")


def read(M: Model, m, pos: dict | None = None, grown: dict | None = None) -> dict:
    """The placement a model gives: per section (group) its candidate, component, rendering, form, height option,
    span and place; their order (rows, then left to right); the sections left out."""
    import z3
    placed, out = {}, []
    ev = lambda e: m.eval(e, model_completion=True)                         # noqa: E731
    for p in M.P:
        v = M.V[p["id"]]
        if not z3.is_true(ev(v["included"])):
            continue
        o = next(o for o, b in zip(p["options"], v["at"]) if z3.is_true(ev(b)))
        x, y = pos[p["group"]] if pos is not None else (ev(v["x"]).as_long(), ev(v["y"]).as_long())
        h = int((grown or {}).get(p["group"], o["h"]))
        # (its height on the page: as tall as it draws (fit), or a height in its range, in px, the panel's own
        # height with its caption line: a step the master chose, or grown by the packer)
        hopt = o["options"].get("height", "fit")
        height = hopt if h == o["h"] and not isinstance(hopt, int) else h
        comp_opts = (cat.components().get(p["component"]) or {}).get("options") or {}
        full = {**{k: None for k in comp_opts if k != "height"}, **{k: x for k, x in o["options"].items() if k != "height"}}
        placed[p["group"]] = {"candidate": p["id"], "component": p["component"], "rid": o["rid"], "form": o["form"],
                              "options": full,      # (every option of its component: none where it is at its default)
                              "height": height, "x": x, "y": y, "w": o["w"], "h": h, "grew": h - o["h"],
                              # (its columns of one value in every row, said once in its caption)
                              "once": _once(p["chars"], o["options"], o["w"], M.inst.get("grid") or "wide"),
                              "grows_to": max(h, int(o.get("grow") or o["h"])),
                              "span": o["w"], "top": y + h <= M.F, "visible": y < M.F,
                              "data_ink": round(o["data_ink"] / max(1, o["data_ink"] + o["template_ink"]), 3),
                              "load": o["load"], "looks": o["looks"],
                              "conveys": [M.says_of.get(t, t) for t in o["conveys"]],
                              # (the propositions it conveys, by key, each with the takeaway id it holds it by: the
                              # ledger's, checked against what the page drew)
                              "keys": {k: tid for k, x in M.TK.items() for pid, tid in x["holders"]
                                       if pid == p["id"] and tid in o["conveys"]},
                              # (the model's parts what it conveys is about: what the page review reads as drawn)
                              # (the most important first, ergostat's own upkeep never: the caption leads with them,
                              # "model-fits, pages-converge, ...: the loop holding unsolved-held is stuck" led with the
                              # upkeep's goals because they sort first)
                              "about": list(dict.fromkeys(a for t in sorted(
                                  (t for t in p["takeaways"] if t["id"] in o["conveys"]
                                   and t.get("content") != "upkeep"), key=lambda t: (-t["imp"], t["id"]))
                                  for a in t.get("about") or [])),
                              "takeaways": sorted(([x["says"], x["imp"]] for x in M.TK.values()
                                                   if any(tid in o["conveys"] for _, tid in x["holders"])),
                                                  key=lambda z: -z[1]),
                              # (its caption under it: the most important takeaway it conveys worth one, none else)
                              # (never one its columns said once say: "every row: rung n 4" is said, not again)
                              "caption": next((x["says"] for x in sorted(M.TK.values(), key=lambda z: -z["imp"])
                                               if x.get("caption") and x["imp"] >= M.th["imp_page"]
                                               and not _on_once(x, _once(p["chars"], o["options"], o["w"],
                                                                         M.inst.get("grid") or "wide"))
                                               and any(tid in o["conveys"] for _, tid in x["holders"])), None),
                              # (what it is worth: the importance of the takeaways it conveys, from takeaways.py alone)
                              "importance": round(sum(x["imp"] for x in M.TK.values()
                                                      if any(tid in o["conveys"] for _, tid in x["holders"])), 2)}
    order = sorted(placed, key=lambda g: (placed[g]["y"], placed[g]["x"]))
    groups = list(dict.fromkeys(p["group"] for p in M.P))
    left_out = [g for g in groups if g not in placed]
    ld = 0
    if m is not None:
        try:
            ld = ev(M.load_first).as_long()
        except Exception:
            ld = 0
    return {"placed": placed, "order": order, "left": left_out, "load_first": ld, **measures(placed, M.F, M),
            "conveyed": [t for t in M.TK if z3.is_true(ev(M.conveyed[t]))],
            "conveyed_first": [t for t in M.TK if z3.is_true(ev(M.conveyed_first[t]))]}


def measures(placed: dict, F: int, M: Model | None = None) -> dict:
    """What a placement leaves empty and how much of its ink is data: the first screen's cover (columns x px, each
    panel cut at the fold, over 12 x F), the page's (over 12 x its bottom), the page's data-ink (each panel by its ink)."""
    cov = sum(q["w"] * max(0, min(q["y"] + q["h"], F) - q["y"]) for q in placed.values() if q["y"] < F)
    bottom = max((q["y"] + q["h"] for q in placed.values()), default=0)
    area = sum(q["w"] * q["h"] for q in placed.values())
    di = ti = 0
    if M is not None:
        for q in placed.values():
            o = next((o for p in M.P if p["id"] == q["candidate"] for o in p["options"] if o["rid"] == q["rid"]
                      and o["w"] == q["w"]), None)
            if o:
                di, ti = di + o["data_ink"], ti + o["template_ink"]
    return {"fill_first": round(cov / (COLS * F), 3) if F else 0, "fill_page": round(area / (COLS * bottom), 3) if bottom else 0,
            "bottom": bottom, "data_ink_page": round(di / (di + ti), 3) if di + ti else None}


def _witness_together(M: Model, base: list, asks: list, left, per: float = 1.0) -> None:
    """Witnesses for many "can it be" questions at once: a page under ``base`` with any one of those not yet
    witnessed, asked again until none is left or none can be (then each alone cannot: it is one of the disjuncts) or
    the search runs out (then each is asked alone, as before). Each page found is kept (``Model.pages``). Its work is
    aside: no budget counts it."""
    import z3
    while left() > 5:
        open_ = [q for q in asks if not M.witness(base, q)]
        if not open_:
            return
        M.counter += 1
        a = z3.Bool(f"assume:{M.counter}")
        M.s.add(z3.Implies(a, z3.Or(open_)))
        if M.check(list(base) + [a], per, aside=True) != z3.sat:
            return


def _family_core(M: Model, base: list, ask, timeout: float, free: set | None = None) -> list[str] | None:
    """Why ``ask`` cannot be (None: it can): the families (and aspiration levels) in a core, minimised by deletion.
    A check a page already found answers (``Model.witness``: it satisfies the formula, the literals and ``ask``), or a
    page found near the page solved with the sections ``free`` free (``Model.nearby``), is sat without being asked: the
    same answer (a sat check and one that runs out are both "it can": no core)."""
    import z3
    w0 = M.spent()
    M.counter += 1
    a = z3.Bool(f"assume:{M.counter}")
    if ask is not None:
        M.s.add(z3.Implies(a, ask))
    asm = list(base) + ([a] if ask is not None else [])
    per = max(5.0, timeout / 3)
    near = lambda lits: ask is not None and free is not None and M.nearby(lits, ask, free, M.centre)   # noqa: E731
    if M.witness(base, ask) or near(base):
        return None
    r = M.check(asm, per)
    if r != z3.unsat:
        return None
    core = set(str(x) for x in M.s.unsat_core())
    keep = [b for b in base if str(b) in core]
    for b in list(keep):
        if M.spent() - w0 > timeout:
            break
        if not any(x is b for x in keep):               # (left out by a core on the way)
            continue
        trial = [x for x in keep if x is not b]
        if M.witness(trial, ask) or near(trial):
            continue
        if M.check(trial + ([a] if ask is not None else []), per) == z3.unsat:
            # (its own core may leave out more of them: those go too, unasked; what is left is still a core, and the
            # deletion goes on through it, so the core found is minimal as before)
            sub = set(str(x) for x in M.s.unsat_core())
            keep = [x for x in trial if str(x) in sub] if CORE_REFINE else trial
    return [str(b).removeprefix("family:") for b in keep] or ["the facts alone (no rendering can)"]


def _explained(M: Model, core: list[str], ps: list[dict]) -> dict:
    """A core in words: each family with its rule, and the panel's own facts that make it bind."""
    out = []
    for f in core:
        if f.startswith("aspire:"):
            out.append({"id": f, "says": f"the aspiration kept: {f.removeprefix('aspire:')}%", "kind": "preference"})
            continue
        says = M.says.get(f, f)
        opts = [o for p in ps for o in p["options"]]
        if f == "legible":
            n = sum(1 for o in opts if o["legible"])
            why = next((o["why"] for o in opts if o["why"]), "")
            says += f" (it is legible in {n} of its {len(opts)} renderings and spans{': ' + why if why and not n else ''})"
        elif f == "dense":
            best = max((round(100 * o["data_ink"] / max(1, o["data_ink"] + o["template_ink"])) for o in opts), default=0)
            says += f" (its best data-ink {best}%)"
        elif f == "conveys something":
            n = sum(1 for o in opts if o["conveys"])
            says += f" (it conveys a takeaway in {n} of its {len(opts)} renderings and spans)"
        elif f == "first-screen load":
            says += f" (its lightest rendering asks {min((o['load'] for o in opts), default=0)} chunks)"
        out.append({"id": f, "says": says, "kind": "hard"})
    return {"constraints": out}


def _measure_after(M: Model, base: list, lay: dict, timeout: float, K: int = 4) -> dict:  # noqa: C901
    """OFF by default (settings measure-after): the research's experiment. List K diverse pages, measure the top
    takeaway's looks on each whole first screen with the element eye model, and say which passes. Advisory only: it
    changes nothing in the solve (the owner, 2026-12-06: the eye models are a characterisation, not a loop)."""
    import z3
    t0, w0 = time.perf_counter(), M.spent()
    out = []
    M.s.push()
    try:
        for _ in range(K):
            if M.spent() - w0 > timeout or M.check(base, timeout) != z3.sat:
                break
            m = M.s.model()
            pos = pack(M, m)[0] if M.master else None
            if M.master and pos is None:
                break
            L = read(M, m, pos)
            els, W = [], cat.grid_px(12, M.inst.get("grid", M.inst["band"]))
            for g, q in L["placed"].items():
                c = next(p for p in M.P if p["id"] == q["candidate"])
                r = {"component": c["component"], "options": q.get("rid") and next(
                    o["options"] for o in c["options"] if o["rid"] == q["rid"]), "form": q["form"]}
                pr = E.predict(r["component"], r["options"], r["form"], c["chars"], cat.grid_px(q["w"], M.inst.get("grid", M.inst["band"])),
                               c["title"])
                x0 = cat.grid_px(q["x"], M.inst.get("grid", M.inst["band"])) + (24 if q["x"] else 0)
                for e in pr["els"]:
                    els.append({**e, "box": [e["box"][0] + x0, e["box"][1] + q["y"], e["box"][2], e["box"][3]],
                                "answer": e["answer"] and M.top_t in [t.get("key") for t in c["takeaways"]]})
            eye = E.eyes(els, W, M.F, most=120)
            out.append({"order": L["order"], "looks": eye["looks"]})
            M.s.add(z3.Not(z3.And([M.V[q["candidate"]]["included"] for q in L["placed"].values()])))
    finally:
        M.s.pop()
        M.version += 1
    return {"pages": out, "seconds": round(time.perf_counter() - t0, 3)}


def profile_families(inst: dict, settings: dict | None = None, timeout: float = 60) -> dict:
    """Where the time goes, by family: the first check of the rules on a fresh formula with every family, then with
    each one switched off (a fresh formula each time: an incremental solver's learnt clauses would hide the cost)."""
    S = settings or settings_of(None)
    out: dict = {}
    for f in [None, *[f for f in FAMILIES if S["families"].get(f)]]:
        fam = {**S["families"], **({f: False} if f else {})}
        t = time.perf_counter()
        M = Model(inst, {**S, "families": fam})
        g = time.perf_counter() - t
        r = M.check(M.active(), timeout)
        out["all" if f is None else f"without {f}"] = {"result": str(r), "grounding": round(g, 3),
                                                       "check": round(time.perf_counter() - t - g, 3)}
    return out
