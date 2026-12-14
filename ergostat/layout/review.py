"""The page review: an automated check of every page the constraint model solves (z3page.solve puts its findings in
the result as ``review``; scripts/page_review.py prints them for a running page; tests hold them). It never changes the
page: each finding names what is wrong and where it comes from, so a fact or a rule is fixed, never a threshold
nudged to make a panel appear (the owner, 2026-12-06).

The checks:
- **a. most important not first**: a takeaway at or above ``imp_first`` (a stuck goal, a fault, a failing block)
  that the first screen does not convey, with why (no legible rendering conveys it; or the rules that kept its
  panels off);
- **b. internal on the page**: ergostat's own materialization drawn on a system's page;
- **c. no data**: a panel drawn whose answer is empty;
- **d. header contradiction**: what the page's header counts (stuck goals, faults: ``header`` given by the caller)
  that no panel conveys (as a: the header says it, the page does not);
- **e. a hard rule against the important**: a panel rule (legible, dense, conveys something, relevant) that excludes
  every rendering of a candidate holding a takeaway at or above ``imp_first``: a modelling question for the owner
  (should that rule outrank that takeaway?), surfaced, never silently applied;
- **f. impossible facts**: a non-empty answer whose every rendering has 0 % data-ink, or whose words are under 3 px
  at every span (a size fact that is wrong, or a rendering missing: a wrapped or a part-by-part form);
- g (explain and eye-path anomalies) is the page's own (lib/layout/trace.ts); not checked here.

The TAKEAWAY LEDGER (``ledger``; the owner, 2026-12-07: "Is there a way we can check if the intended content gets
shown, or somehow determine the highest value content?"): every proposition the page's candidates hold, ranked by
importance (its kind, base and surprise, distance from the subject), each with where the model put it (the first
screen, below it, or not on the page) and the panel that holds it. ``drawn`` (from the browser: what each panel
actually drew) is set beside it by ``compare``, which also gives the agreement of predicted and drawn and the first
fail list; ``markdown`` writes it for the owner to correct (scripts/page_review.py --ledger).

Pure, standard library."""

from __future__ import annotations

import re

WORDS_PX = re.compile(r"words ([0-9.]+) px")


def review(inst: dict, result: dict, settings: dict, header: dict | None = None) -> list[dict]:
    th = settings["thresholds"]
    out: list[dict] = []
    first = set(result.get("conveyed_first") or [])
    placed = result.get("placed") or {}
    by_id = {c["id"]: c for c in inst["candidates"]}
    holders: dict = {}
    for c in inst["candidates"]:
        for t in c["takeaways"]:
            holders.setdefault(t.get("key") or t["id"], {"t": t, "cands": []})["cands"].append(c)
    why_of = {c["panel"]: c for c in result.get("conflicts") or []}

    # a. the most important takeaways, on the first screen
    for k, x in holders.items():
        t = x["t"]
        if t["imp"] < th["imp_first"] or k in first:
            continue
        groups = sorted({c["group"] for c in x["cands"]})
        reasons = []
        for g in groups:
            w = why_of.get(g)
            if w:
                reasons.append(f"{g}: {', '.join(c['id'] for c in w['constraints']) or w['what']}")
        conv = any(t["id"] in o["conveys"] for c in x["cands"] for o in c["options"])
        out.append({"check": "a", "severity": "high", "takeaway": k, "says": t["says"], "imp": t["imp"],
                    "finding": f"the first screen does not convey \"{t['says']}\" (importance {t['imp']:g})",
                    "because": ("no rendering of its panels conveys it at any size (a rendering is missing)" if not conv
                                else "; ".join(reasons) or "the rules chose other panels"),
                    "panels": groups})
    # b. ergostat's own materializations on a system's page
    for g, q in placed.items():
        c = by_id.get(q["candidate"]) or {}
        if c.get("internal"):
            out.append({"check": "b", "severity": "medium", "panel": g,
                        "finding": f"{g} is ergostat's own materialization, drawn on the system's page"})
    # c. a panel drawn with no data
    for g, q in placed.items():
        c = by_id.get(q["candidate"]) or {}
        if c.get("empty") or q.get("form") == "empty":
            out.append({"check": "c", "severity": "medium", "panel": g, "finding": f"{g} is drawn with nothing in it"})
    # d. the header says what no panel conveys
    drawn_first = [q for q in placed.values() if q.get("top")]
    for what, names in (header or {}).items():
        for name in (names if isinstance(names, list) else [what] * int(names or 0))[:20]:
            # (read from what the first screen's panels draw: the parts their conveyed takeaways are about, or the
            # name in what they say; never from a takeaway's key alone)
            if not any(any(a.split(".", 1)[-1] == name for a in q.get("about") or [])
                       or any(name in w for w in q.get("conveys") or []) for q in drawn_first):
                out.append({"check": "d", "severity": "high", "takeaway": f"{what}:{name}",
                            "finding": f"the header counts {name} {what}; no panel on the first screen conveys it"})
    # e. a hard panel rule excludes a candidate holding an important takeaway
    for c in inst["candidates"]:
        top = max((t["imp"] for t in c["takeaways"]), default=0)
        if top < th["imp_first"] or c["group"] in placed:
            continue
        w = why_of.get(c["group"])
        rules = [x["id"] for x in (w or {}).get("constraints", []) if x.get("kind") == "hard"]
        if w and rules and w.get("what") == "on the page":
            out.append({"check": "e", "severity": "high", "panel": c["group"], "imp": top,
                        "finding": f"{c['group']} holds a takeaway of importance {top:g} and the hard rule(s) "
                                   f"{', '.join(rules)} exclude it: should those rules outrank it? (the owner's call)"})
    # f. impossible facts
    for c in inst["candidates"]:
        if c.get("empty") or not c["options"]:
            continue
        # (a definition, the model's own text (yaml, code, json), is template ink by design (elements.py): its 0 % is
        # the fact, not a wrong one)
        own_text = (c.get("chars") or {}).get("format") in ("yaml", "code", "json")
        if all(o["data_ink"] == 0 for o in c["options"]) and not own_text:
            out.append({"check": "f", "severity": "medium", "panel": c["id"],
                        "finding": f"{c['id']}: 0 % data-ink in every rendering, for an answer with data (a size or "
                                   "ink fact is wrong)"})
        px = [float(m.group(1)) for o in c["options"] for m in [WORDS_PX.search(o.get("why") or "")] if m]
        if px and len(px) == len(c["options"]) and max(px) < 3:
            out.append({"check": "f", "severity": "medium", "panel": c["id"],
                        "finding": f"{c['id']}: its words at most {max(px):g} px at every span: no legible form (a "
                                   "wrapped or part-by-part rendering is missing)"})
    seen, uniq = set(), []
    for f in out:
        key = (f["check"], f.get("panel"), f.get("takeaway"))
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq


# ---- the takeaway ledger

def ledger(inst: dict, result: dict) -> list[dict]:
    """Every proposition (takeaway key) of the page's candidates, the most important first, with the panel the model
    shows it in and where (``first``, ``below`` or ``none``) and what it rests on there (the takeaway it holds it by)."""
    placed = result.get("placed") or {}
    by_key: dict = {}
    for c in inst["candidates"]:
        for t in c["takeaways"]:
            k = t.get("key") or t["id"]
            x = by_key.get(k)
            if x is None or t["imp"] > x["imp"]:
                by_key[k] = {"key": k, "kind": t["kind"], "says": t["says"], "truth": t.get("truth", True),
                             "imp": t["imp"], "base": t.get("base"), "surprise": t.get("surprise"),
                             "why": t.get("why"), "distance": t.get("distance"),
                             "content": t.get("content") or "data", "about": t.get("about") or [],
                             "rests_on": t.get("rests_on") or [], "where": "none", "panel": None,
                             "from": c.get("title") or c["id"],
                             # (ergostat's own bookkeeping on the system's page: listed, never a fail of the page)
                             "internal": bool(c.get("internal")) or t.get("content") == "upkeep"}
    for g, q in placed.items():
        held = q.get("keys") or {}
        for k, tid in held.items():
            x = by_key.get(k)
            if x is None:
                continue
            where = "first" if q.get("top") else "below"
            if x["where"] == "none" or (where == "first" and x["where"] == "below"):
                c = next((c for c in inst["candidates"] if c["id"] == q.get("candidate")), None)
                t = next((t for t in (c or {}).get("takeaways") or [] if t["id"] == tid), None)
                x.update(where=where, panel=g, rests_on=(t or {}).get("rests_on") or x["rests_on"],
                         **({"from": c.get("title") or c["id"]} if c else {}))
    return sorted(by_key.values(), key=lambda x: (-x["imp"], x["key"]))


LOW_VALUE = 3.0          # a first-screen panel whose most important drawn takeaway is under this spends space on little


def compare(rows: list[dict], drawn: dict, panels: dict | None = None, top_n: int = 10) -> dict:
    """The ledger against what the page drew: ``drawn`` maps a ledger key to ``{"where": "first" | "below" | "none",
    "why": str}`` (measured in the browser: the panel drew marks for the element the takeaway rests on). ``panels``:
    each first-screen panel's drawn box (``{group: {"area": px2, "first": bool}}``). Returns the rows with ``drawn``
    set, the agreement of predicted and drawn (over the rows the model placed or the page drew), the first fail list
    (the ``top_n`` most important not drawn on the first screen) and the first screen's space spent on little value."""
    out, agree, n = [], 0, 0
    for r in rows:
        d = drawn.get(r["key"]) or {"where": "none", "why": "not on the page"}
        out.append({**r, "drawn": d["where"], "drawn_why": d.get("why", ""), "drawn_panel": d.get("panel")})
        if r["where"] != "none" or d["where"] != "none":
            n += 1
            agree += r["where"] == d["where"]
    fails = [r for r in out if r["drawn"] != "first" and r["content"] not in ("existence",)
             and not r.get("internal")][:top_n]
    low = []
    for g, b in (panels or {}).items():
        if not b.get("first"):
            continue
        shown = [r["imp"] for r in out if r["drawn"] == "first" and r.get("drawn_panel") == g]
        if not shown or max(shown) < LOW_VALUE:
            low.append({"panel": g, "area": b.get("area", 0), "best": max(shown, default=0.0)})
    total = sum(b.get("area", 0) for b in (panels or {}).values() if b.get("first")) or 1
    return {"rows": out, "agreement": round(agree / n, 3) if n else None, "compared": n, "fails": fails,
            "low_value": sorted(low, key=lambda x: -x["area"]),
            "low_value_share": round(sum(x["area"] for x in low) / total, 3),
            "first_importance": round(sum(r["imp"] for r in out if r["drawn"] == "first"), 2)}


def markdown(page: str, cmp: dict, top: int = 60) -> str:
    """The ledger for the owner to correct: strike a line, reorder, or add "missing: I expected X"."""
    rows = cmp["rows"]
    lines = [f"# Takeaway ledger: {page}", "",
             "Every proposition the page could say, the most important first. *model* is where the solver put it, "
             "*drawn* where the browser actually drew it (first screen, below it, or not shown, and why). Correct it: "
             "strike (`~~...~~`) what should not count, move lines to reorder, add `missing: I expected ...` lines. "
             "Your corrections become tests that the page conveys them, and evidence for fixing importance facts.", "",
             f"- agreement of predicted and drawn: {cmp['agreement']} over {cmp['compared']} propositions",
             f"- importance drawn on the first screen: {cmp['first_importance']}",
             f"- first-screen space on panels of little value (best takeaway under {LOW_VALUE:g}): "
             f"{round(100 * cmp['low_value_share'])} %", "",
             "## First fails: the most important not drawn on the first screen", ""]
    for r in cmp["fails"]:
        lines.append(f"- **{r['imp']:g}** {r['says']} [{r.get('from') or '–'}] ({r['kind']}; model: {r['where']}; drawn: {r['drawn']}"
                     + (f", {r['drawn_why']}" if r.get("drawn_why") else "") + ")")
    if cmp["low_value"]:
        lines += ["", "## First-screen space spent on little", ""]
        for x in cmp["low_value"]:
            lines.append(f"- {x['panel']}: {x['area'] // 1000}k px², its best drawn takeaway {x['best']:g}")
    lines += ["", f"## The ledger (top {min(top, len(rows))} of {len(rows)})", "",
              "| # | importance (base + surprise) | kind | says | from | distance | model | drawn |",
              "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows[:top], 1):
        says = str(r["says"]).replace("|", "\\|").replace("\n", " ")
        imp = f"{r['imp']:g} ({r.get('base') or 0:g} + {r.get('surprise') or 0:g})"
        drawn = r["drawn"] + (f": {r['drawn_why']}" if r.get("drawn_why") and r["drawn"] != "first" else "")
        src = str(r.get("from") or r.get("panel") or "–").replace("|", "\\|").replace("\n", " ")[:60]
        lines.append(f"| {i} | {imp} | {r['kind']} | {says} | {src} | {r['distance'] if r['distance'] is not None else '–'} | "
                     f"{r['where']} | {drawn} |")
    lines += ["", "## Missing (add yours)", "", "- missing: ", ""]
    return "\n".join(lines)
