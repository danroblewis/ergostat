"""The search's accepted changes as proposals the existing change path can take (docs/proposals/joint-structure-search.md
section 16, *What modelling3 calls*). Nothing here writes: it says what to propose, and the caller proposes it through
the path every structural change takes (``improve.submit`` -> the judge -> the change pipeline, ``changepipe.py``).

``proposals(model, spec=None)`` -> ``{"materializations": [...], "dynamics": [...], "changes": [...]}``:

- **materializations**: each materialization the search added or re-keyed, as a draft in modelling2's candidate form (``name``,
  ``yaml``: the body ``modelling2.several`` adds under ``materializations:``, ``key``, ``families``, ``kinds``, ``states``),
  with ``supersedes`` (a re-key: the materialization it replaces, retired through modelling2's cleanup once the new one is
  verified and nothing reads the old: the staged migration of section 8), ``saved`` (the bits the move saved on
  held-out time) and ``inferred: True``. A merge of states, a split or a merge of materializations the search judged is said
  the same way (its new materializations drafted, the old ones superseded).
- **dynamics**: ``dyndraft.drafts(model, spec)`` of the improved model when ``spec`` is given (stocks and flows of
  each materialization, carried quantities, observed loops and cascades: modelling3's own drafting, unchanged, on the model
  the search realised), else empty; **waiting**: those on a materialization the model does not have yet (the search's,
  proposed above), drafted again on the pass after it is written (modelling3 drafts on the model as it is).
- **changes**: every accepted change as data (``Change.to_dict``), its kind, size and class of cost, the bits it saved
  when it was taken, and its words (``label``): what the change pipeline's shadow and verify steps, and the owner's
  Inbox for anything that touches declared structure (never made by the search), would show.

Every draft is marked inferred with its evidence (invariant 11). Standard library and the model's own YAML (pyyaml,
ergostat's one dependency) only."""

from __future__ import annotations

import hashlib

from . import materializations as pj


def _cond(fam: str) -> str:
    from ...projinfer import draft as dr
    src, _, typ = fam.partition("/")
    return " and ".join([f"source == {dr.lit(src)}" if src not in ("", "None") else "source == null",
                         f"type == {dr.lit(typ)}" if typ not in ("", "None") else "type == null"])


def materialization_draft(spec: dict) -> dict | None:
    """A spec as modelling2's candidate: ``{name, yaml, key, families, kinds, states, state_field, ...}``; None when the
    model's language cannot say its key or its state field."""
    import yaml

    from ...projinfer import draft as dr
    key = spec["key"]
    paths = sorted(set(key.values()))
    if len(paths) != 1:
        kname = "id"
    else:
        kname = dr.slug(paths[0].split(".")[-1]) or "id"
    kinds: dict = {}
    states: list = []
    for fam, path in sorted(key.items()):
        kexpr = dr.expr_of(path)
        if kexpr is None:
            return None
        kexpr = dr.texted(kexpr)
        word = dr.slug(fam.split("/", 1)[-1]) or "event"
        if spec.get("rule") == "field":
            fexpr = dr.expr_of(spec["field"])
            if fexpr is None:
                return None
            for v, st in sorted(spec["values"].items()):
                name = dr.slug(f"{word}-{v}") or word
                kinds[name] = {"when": f"{_cond(fam)} and {fexpr} == {dr.lit(v)}", kname: kexpr,
                               "state": f"set({dr.lit(str(st))})"}
                if str(st) not in states:
                    states.append(str(st))
        else:
            st = (spec.get("states") or {}).get(fam) or fam.split("/", 1)[-1]
            st = (spec.get("rename") or {}).get(st, st)
            kinds[word] = {"when": _cond(fam), kname: kexpr, "state": f"set({dr.lit(str(st))})"}
            if str(st) not in states:
                states.append(str(st))
    name = dr.slug(spec["name"].replace("~", "-").replace("@", "-by-").replace("+", "-and-")) or "inferred"
    body = {"description": f"inferred by the joint structure search (no AI): objects keyed by {' + '.join(paths)}"
                           + (f", their state set by {spec['field']}" if spec.get("rule") == "field" else ""),
            "query": " or ".join(f"({_cond(f)})" for f in sorted(key)),
            "key": kname, "fields": {kname: None, "state": {"values": states}},
            "events": kinds}
    ident = hashlib.sha256(f"search|{sorted(key.items())}|{spec.get('rule')}|{spec.get('field')}".encode()).hexdigest()[:10]
    return {"id": ident, "name": name, "yaml": yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True),
            "key": paths, "families": sorted(key), "kinds": list(kinds), "states": states,
            "state_field": spec.get("field"), "variant": "search", "inferred": True}


def proposals(model: dict, spec=None) -> dict:
    """The accepted changes of ``model["search"]`` (``search.improve``'s result) as proposals (the module's words)."""
    got = model.get("search") or {}
    accepted = got.get("accepted") or []
    saved = {}
    for s in got.get("steps") or []:
        if s.get("took"):
            saved[s["took"]] = -float(s.get("delta") or 0.0)
    projs = {p["name"]: p for p in model.get("materializations") or []}
    out_p, out_c = [], []
    for c in accepted:
        d = {**c.to_dict(), "label": c.label(), "cost": c.cost, "saved": saved.get(c.label())}
        out_c.append(d)
        if c.layer != "materializations":
            continue
        made = []
        if c.kind in ("add a materialization", "re-key a materialization"):
            made = [c.kw["spec"]["name"]]
        elif c.kind == "split a materialization":
            made = [n for n in projs if n.startswith(f"{c.kw['target']}#")]
        elif c.kind == "merge materializations":
            made = [f"{c.kw['a']}+{c.kw['b']}"]
        elif c.kind in ("merge two states", "aggregate per object"):
            made = [c.kw["target"]]
        for n in made:
            p = projs.get(n)
            if p is None:
                continue
            sp = p if pj.is_spec(p) else None
            if sp is None:
                continue                         # (a given materialization, changed only by a rename it can not say)
            dr = materialization_draft(sp)
            if dr is None:
                continue
            dr.update(move=c.label(), saved=saved.get(c.label()),
                      supersedes=c.kw.get("target") if c.kind != "add a materialization" else None,
                      evidence={"bits_saved": saved.get(c.label()), "kind": c.kind,
                                "objects": (sp.get("evidence") or {}).get("objects")})
            out_p.append(dr)
    dyn, later = [], []
    if spec is not None:
        from ... import dyndraft
        have = set(dyndraft.theirs(spec))
        for d in dyndraft.drafts(model, spec):
            # (a draft on a materialization the model does not have yet waits for it: drafted again once it is written)
            (later if d.get("materialization") and d["materialization"] not in have else dyn).append(d)
    return {"materializations": out_p, "dynamics": dyn, "waiting": later, "changes": out_c}
