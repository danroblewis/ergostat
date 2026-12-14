"""A genome (``evolve``) said two ways: as modelling2's drafts (each kind a materialization's YAML, in the form the candidate
finder, the validator, the writer and the judge already take: the plumbing is modelling2's), and as the benchmark's
materializations (each event's objects and their states, folded here)."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict

import yaml

from ..projinfer import draft as dr
from ..projinfer import infer as inf
from .evolve import Ctx, Scorer, kjson

BY = "modelling_oneplusone"


def _st(f: str, fam_st: dict, ctx: Ctx | None) -> tuple:
    if ctx is not None and f in ctx.st:
        return ctx.st[f]
    if f in fam_st:
        return tuple(fam_st[f])
    s, _, t = f.rpartition("/")
    return (s or None, t or None)


def _when(st: tuple) -> str:
    s, t = st
    return " and ".join([f"source == {dr.lit(s)}" if s else "source == null",
                         f"type == {dr.lit(t)}" if t else "type == null"])


def _word(t) -> str:
    w = [x for x in re.split(r"[^A-Za-z0-9]+", str(t or "")) if x]
    return dr.slug(w[0] if w else "kind", 30) or "kind"


def _fold(k: dict, ctx: Ctx):
    """The kind folded over the evaluation set: each object's events in time order, and each event's object and state
    after it (the state field's value, held until it changes, or the kind of event)."""
    sp = k.get("state")
    out, objs, last = [], defaultdict(list), {}
    for i in sorted(i for f in k["fams"] for i in ctx.by_fam.get(f, ())):
        v = tuple(inf.scalar(ctx.rows[i].get(p)) for p in k["fams"][ctx.fam[i]])
        if any(x is None for x in v):
            continue
        obj = "/".join(map(str, v))
        if sp is not None:
            s = inf.scalar(ctx.rows[i].get(sp))
            if s is not None:
                last[obj] = str(s)
            state = last.get(obj)
        else:
            state = ctx.typ[i]
        objs[obj].append(i)
        out.append((i, obj, state))
    return out, objs


def _ordered(steps: list, objs: dict) -> list:
    """States in the order objects reach them (the mean position of each in its objects' lives)."""
    pos = defaultdict(list)
    seen = {}
    for i, obj, state in steps:
        if state is None:
            continue
        n = seen.get(obj, 0)
        seen[obj] = n + 1
        pos[state].append(n / max(1, len(objs[obj]) - 1))
    return sorted(pos, key=lambda s: (sum(pos[s]) / len(pos[s]), s))


def kind_draft(k: dict, ctx: Ctx, fam_st: dict, scorer: Scorer | None = None, taken_names: set | None = None) -> dict:
    """One kind as a modelling2 draft: ``{id, name, why, variants, key, families, ...}``, its YAML a materialization keyed by
    its families' key paths (a key of several fields: each), its states its state field's values or its kinds of event."""
    taken_names = taken_names if taken_names is not None else set()
    fams = sorted(k["fams"], key=lambda f: (-len(ctx.by_fam.get(f, ())), f))
    arity = len(k["fams"][fams[0]])
    taken: set = set()
    key_names = [dr.field_name(p, taken) for p in k["fams"][fams[0]]]
    steps, objs = _fold(k, ctx)
    sp = k.get("state")
    sp_expr = dr.expr_of(sp) if sp else None
    kn_of, kinds_said, used = {}, set(), []
    for f in fams:
        w = _word(_st(f, fam_st, ctx)[1])
        kn, n = w, 2
        while kn in kinds_said:
            kn, n = f"{w}-{n}", n + 1
        kinds_said.add(kn)
        kn_of[f] = kn
    states = _ordered(steps, objs)
    variants = {}
    for variant in ("full", "nostate"):
        if variant == "full" and sp is None and not states:
            continue
        events = {}
        for f in fams:
            st = _st(f, fam_st, ctx)
            entry = {"when": _when(st)}
            for name, p in zip(key_names, k["fams"][f]):
                e = dr.expr_of(p)
                entry[name] = dr.texted(e) if e else "null"
            if variant == "full":
                if sp_expr is not None:
                    if sp in ctx.statep.get(f, ()):
                        entry["state"] = sp_expr
                else:
                    entry["state"] = f"set({dr.lit(kn_of[f])})"
            events[kn_of[f]] = entry
        fields: dict = {n: None for n in key_names}
        if variant == "full":
            vals = states if sp is not None else [kn_of[f] for f in sorted(fams, key=lambda f: (
                states.index(ctx.typ[ctx.by_fam[f][0]]) if ctx.by_fam.get(f) and ctx.typ[ctx.by_fam[f][0]] in states
                else len(states), f))]
            if vals:
                fields["state"] = {"values": vals}
        body = {"description": f"inferred from the record by modelling_oneplusone's (1+1) evolution strategy (no AI): "
                               f"objects keyed by {' + '.join(k['fams'][fams[0]])}",
                "query": " or ".join(f"({_when(_st(f, fam_st, ctx))})" for f in fams),
                "key": key_names if arity > 1 else key_names[0], "fields": fields, "events": events}
        variants[variant] = yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True)
    base = _word(_st(fams[0], fam_st, ctx)[1])
    name, n = base, 2
    while name in taken_names:
        name, n = f"{base}-{n}", n + 1
    taken_names.add(name)
    s = scorer.kind(k) if scorer is not None else {}
    return {"id": hashlib.sha256(f"{BY}|{kjson(k)}".encode()).hexdigest()[:10], "name": name, "why": s.get("why"),
            "variants": variants, "key": list(k["fams"][fams[0]]),
            "families": [list(_st(f, fam_st, ctx)) for f in fams], "kinds": [kn_of[f] for f in fams],
            "states": states if sp is not None else [kn_of[f] for f in fams], "fields": [],
            "items": len(objs), "events": len(steps), "state_path": sp,
            "target": sorted(str(ctx.ids[i]) for i, _, _ in steps)[:5000], "classes": fams, "group": None,
            "keys": sorted(objs)[:3000], "links": []}


def drafts(g: dict, ctx: Ctx, fam_st: dict, scorer: Scorer | None = None, theirs: dict | None = None,
           seeds: dict | None = None) -> dict:
    """The genome as modelling2's drafts. A kind the strategy has not changed since projinfer's search drafted it keeps
    that draft (``theirs``, by ``seeds``: its attributes and relations as modelling2 wrote them); every other kind is
    drafted here."""
    out, names = {}, set()
    theirs, seeds = theirs or {}, seeds or {}
    for k in g["kinds"]:
        if not k["fams"]:
            continue
        were = seeds.get(kjson(k))
        if were and were in theirs:
            d = dict(theirs[were])
            names.add(d["name"])
        else:
            d = kind_draft(k, ctx, fam_st, scorer, names)
        out[d["id"]] = d
    return out


def materializations(g: dict, ctx_train: Ctx, apply_ctx: Ctx, scorer: Scorer | None = None) -> list[dict]:
    """The genome as the benchmark's materializations: each kind folded over ``apply_ctx``'s events (event id -> {object:
    state after it}); its finished states the states no object of the training fold left."""
    out = []
    for n, k in enumerate(g["kinds"]):
        if not k["fams"] or (scorer is not None and scorer.kind(k)["why"]):
            continue                                # (records, or one object: not objects)
        steps, _ = _fold(k, ctx_train)
        left, reached, prev = set(), set(), {}
        for i, obj, state in steps:
            reached.add(state)
            if obj in prev and prev[obj] != state:
                left.add(prev[obj])
            prev[obj] = state
        fin = sorted(str(s) for s in reached - left if s is not None)
        members = {}
        steps2, _ = _fold(k, apply_ctx)
        for i, obj, state in steps2:
            members.setdefault(apply_ctx.ids[i], {})[obj] = state
        first = sorted(k["fams"])[0]
        out.append({"name": f"{_word(first.rpartition('/')[2])}-{n}", "members": members, "finished": fin,
                    "key": {f: list(ps) for f, ps in k["fams"].items()}, "attributes": [],
                    "states": sorted(Counter(s for _, _, s in steps2 if s is not None))})
    return out
