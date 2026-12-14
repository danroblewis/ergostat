"""The choices the genetic search makes, from projinfer's own parts: modelling2's key search and drafts, and two more
kinds of option on them; and each option's evaluation on the sample (``draft.held_out``: the Bayesian score), with its
invariant penalties.

- **Joined**: an inferred group that ``split`` cut into parts (a CI run and the rollout named by its id) drafted whole
  as well, a candidate of its own beside its parts. Choosing it with a part is a duplicate (``ga.overlap``): the search
  decides which joins hold.
- **Another key**: each draft's main kind of event under each other field that passed its key test (up to ``ALT_KEYS``,
  the most consistent first), as the options ``full@k1``, ``nostate@k1``, ...; only the kinds of event of the draft
  that carry that field."""

from __future__ import annotations

import zlib

ALT_KEYS = 2                 # other keys tried a draft, at most
COVER = 1.0                  # bits an event taken with a key is worth beside what it saves (events-covered's goal: a
                             # kind whose events carry little beyond their ids is still a kind, as modelling2 keeps it)
KEEP = 2000                  # event ids and object keys kept an evaluation (the smallest hashes: a consistent sample)


def h(x) -> int:
    return zlib.crc32(str(x).encode())


def bottom(xs, most: int = KEEP) -> list[int]:
    return sorted({h(x) for x in xs})[:most]


def text_id(text: str | None) -> str:
    return f"{zlib.crc32((text or '').encode()):08x}"


def augment(found: dict, drafts: dict) -> dict:
    """modelling2's drafts (``search``'s, in place) with the joined wholes of the split groups and the other keys of
    each draft; returns what was added: ``{"joined": n, "other_keys": n}``."""
    from ...library.run import modelling2 as m2
    from ..projinfer import draft as dr
    ctx = found.get("context") or {}
    res = found.get("result") or {}
    parts = ctx.get("parts") or []
    if not parts:
        return {"joined": 0, "other_keys": 0}
    evs, rows, pres, allc, vc = ctx["evs"], ctx["rows"], ctx["pres"], ctx["allc"], ctx["vc"]
    out = {"joined": 0, "other_keys": 0}
    # the other keys: each draft by its part (the same group and classes)
    by_part = {}
    for d in drafts.values():
        by_part.setdefault((d.get("group"), tuple(d.get("classes") or [])), d)
    subjects = res.get("subjects") or {}
    for pj in parts:
        d = by_part.get((pj["_group"], tuple(sorted(pj["classes"])[:20])))
        if d is None or d.get("why"):
            continue
        own = {c: v for c, v in pj["classes"].items() if not v["reading"] and v.get("via") != "reference"}
        if not own:
            continue
        main = max(own, key=lambda c: (own[c]["rows"], c))
        key = list(own[main]["key"])
        alts = [c for c in (subjects.get(main) or {}).get("tried") or []
                if c.get("passed") and c["path"] not in key and "+" not in c["path"] and "[]" not in c["path"]
                and c.get("card", 0) >= 2]
        alts.sort(key=lambda c: (-float(c.get("det") or 0.0), c["path"]))
        for i, a in enumerate(alts[:ALT_KEYS], 1):
            classes = {}
            for c, v in pj["classes"].items():
                if v["reading"]:
                    classes[c] = v
                elif (pres.get(c) or {}).get(a["path"], 0.0) >= 0.9:
                    classes[c] = {**v, "key": [a["path"]], "equivalent": [], "refined": None, "via": "key",
                                  "any": False}
            if not any(not v["reading"] for v in classes.values()):
                continue
            alt = {**pj, "classes": classes}
            for v in ("full", "nostate"):
                try:
                    x = dr.candidate(alt, rows, pres, allc, v)
                except Exception:                    # noqa: BLE001 - a key that cannot be drafted is no option
                    x = None
                if x is not None and x["yaml"] not in d["variants"].values():
                    d["variants"][f"{v}@k{i}"] = x["yaml"]
                    d.setdefault("alt_keys", {})[f"k{i}"] = a["path"]
                    out["other_keys"] += 1
    # the joined wholes
    split_groups = {}
    for pj in parts:
        split_groups.setdefault(pj["_group"], []).append(pj)
    for g, ps in split_groups.items():
        if len(ps) < 2 or g >= len(res.get("materializations") or []):
            continue
        whole = {**res["materializations"][g], "_group": g}
        try:
            _, entry = m2.draft_of(whole, 10_000 + g, evs, rows, pres, allc, vc)
        except Exception:                            # noqa: BLE001
            continue
        if entry.get("why") or not entry.get("variants"):
            continue
        ident = m2.hid("joined", entry["id"], g)
        for k in ("_of", "_paths", "_own", "_via", "_links"):
            entry.pop(k, None)
        drafts[ident] = {**entry, "id": ident, "name": f"{entry['name']}-whole", "links": [], "joined": True}
        out["joined"] += 1
    return out


def evaluate(p, x: dict, opt: str, evs: list[dict], fitness: float, flat_of: dict | None = None) -> dict:
    """One option of one candidate held against the sample, as modelling2's validator holds a variant: compiled, folded
    over its families' sampled events (fitness, violations), and scored on held-out time; with its ``net`` bits (saved
    over raw, less the invariant penalties) and whether it passes the hard checks (``hard``)."""
    from ...library.run import modelling2 as m2
    from ...spec import trying
    from ...spec import workbench as wb
    from ..projinfer import draft as dr
    from ..projinfer import score as sc
    text = (x.get("variants") or {}).get(opt)
    target = set(x.get("target") or [])
    rec = {"text": text_id(text), "net": -1.0, "hard": False, "events": [],
           "keys": [], "saved": None, "fitness": 0.0, "violations": None}
    if not text:
        return {**rec, "why": "no such option"}
    after, _, errors = trying.compiled(p, x["name"], text)
    if errors or after is None or x["name"] not in after.items:
        return {**rec, "why": "it does not compile: " + "; ".join(e["message"] for e in errors)[:300]}
    kind = after.items[x["name"]]
    fams = [list(f) for f in x.get("families") or []]
    mine = [e for e in evs if [e.get("source"), e.get("type")] in fams]
    items, by_key, took, remainder, unkeyed = wb.fold_all(kind, mine)
    lives = wb.lifecycles(kind, list(items.values()))
    res = wb.residual(kind, items, by_key, took, remainder, unkeyed, lives)
    keyed = {e["id"] for es in by_key.values() for e in es}
    v = {k: int(res[k]["count"]) for k in ("no_key", "refused", "contradictions", "splits", "merges")}
    fit = round(len(target & keyed) / max(1, len(target)), 4)
    viol = sum(v.values())
    state_path = x.get("state_path") if opt == "full" else None
    s = dr.held_out(kind, mine, by_key, took, items, state_path, flat_of)
    n = max(1, s["events"])
    per = s["raw"] / n if s["events"] else 8.0
    saved = (s["raw"] - s["bits"] - s["prior"]) if s["events"] else 0.5 * len(keyed)
    bad = m2.broken(s) if s["events"] else None
    cons = s.get("constraints") or {}
    pen = viol * per * 2 + max(0.0, fitness - fit) * len(target) * per * 4 + \
        (sum(cons.values()) * s["raw"] / max(1, s.get("objects") or 1) if bad else 0.0)
    ob = sc.objectness(s.get("evidence"), s.get("saved")) if s["events"] else None
    cover = COVER * len(target & keyed)
    return {"text": rec["text"], "net": round(saved - pen + cover, 2), "cover": round(cover, 2), "saved": round(saved, 2), "penalty": round(pen, 2),
            "hard": viol == 0 and fit >= fitness and bad is None, "fitness": fit, "violations": viol, "by": v,
            "items": len(items), "events": bottom(keyed), "keys": bottom(by_key), "why": bad,
            "score": {k: s.get(k) for k in ("events", "objects", "bits", "raw", "prior", "per_event", "saved",
                                            "constraints")},
            "confidence": ob["confidence"] if ob else None}
