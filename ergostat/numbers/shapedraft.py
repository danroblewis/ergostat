"""modelling3's per-object loop shapes as drafts the model can express today (``numbers/dyninfer/shapes.py`` finds
them; docs/proposals/per-object-loops.md says what the model cannot say yet). Each draft has dyndraft's form (``key``,
``what``, ``says``, ``raw`` with its ``edit`` for ``improve.edits``, or ``unexpressed`` with why), and the materializations
it reads come first as ``{"name", "yaml"}``, as the structure finder's proposals carry them.

- **a reaction** ("B follows A on the same object within w"): a materialization of the objects A happens to, ``waiting``
  when A happens and ``answered`` when B does; a stock of those waiting, the flow answering them, a goal holding the
  waiting at 0, and an ``external`` block (the agent that answers, its rung by how regular its lag is) acting through
  the flow, which is ``driven-by`` the stock (more waiting, more answered: a balancing loop).
- **a convergence** (live children per parent reach the parent's field): the children's materialization (live until a
  record says they ended, each naming its parent) and the parents' (their field); a stock of the children missing,
  summed over the parents (SQL over the two materializations' views: a sensor on a per-object quantity), the children made
  as the valve, a goal holding the missing at 0. The surplus (children removed) is the same controller's second loop,
  drafted as a second block on the same agent.
- **a scaler law**: the deciding objects' materialization (the decision, the reading, the target, the count); the reading
  averaged over the objects as the sensed stock (SQL), the decision summed as a stock and its rises as the valve, a
  goal at the target's median. The law is said on the block; the model has no form for it (each object's own
  target: the proposal's section 3).

Everything drafted is said to be inferred, with its evidence (invariant 11); a path the materialization language cannot
read (a list's elements past the first that matter, a key that is no word) leaves the draft unexpressed, said why."""

from __future__ import annotations

import re

from .dyninfer import shapes as sh

BY = "inferred by modelling3's shapes"
WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def name_of(*parts) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", "-".join(str(p) for p in parts if p not in (None, "")).lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s if s and s[0].isalpha() else f"x-{s}"


def expr(path: str) -> str | None:
    """A leaf's path as the materialization language reads it: ``data.a.b``, a list's first element ``[0]``, a key that is
    no word ``["a-b"]``; None when it cannot be said."""
    parts = path.split(".")
    if parts[0] != "data":
        return None
    out = "data"
    i = 1
    while i < len(parts):
        p = parts[i]
        lst = p.endswith("[]")
        p = p[:-2] if lst else p
        if WORD.match(p):
            out += f".{p}"
        elif p and '"' not in p:
            out += f'["{p}"]'
        else:
            return None
        if lst:
            out += "[0]"
        i += 1
    return out


def lit(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return f"{v:g}" if isinstance(v, float) else str(v)
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def family_when(ix: sh.Index, fam: str) -> str | None:
    """The condition that holds of a family's events: its source and type, and its discriminator's value."""
    m = re.match(r"^([^/]*)/([^{]*)(?:\{(.*)\})?$", fam)
    if not m:
        return None
    src, typ, kind = m.groups()
    w = f"source == {lit(src)} and type == {lit(typ)}"
    if kind is not None:
        p = ix.split.get(f"{src}/{typ}")
        e = expr(p) if p else None
        if e is None:
            return None
        w += f" and {e} == {lit(kind)}"
    return w


def kind_of(fam: str) -> str:
    m = re.match(r"^[^/]*/([^{]*)(?:\{(.*)\})?$", fam)
    return (m.group(2) or m.group(1).split(".")[-1]) if m else fam


def decides_of(fam: str) -> str:
    """How a family is named as what decides (``source/type/kind``)."""
    m = re.match(r"^([^/]*)/([^{]*)(?:\{(.*)\})?$", fam)
    return "/".join(x for x in m.groups() if x) if m else fam


def _pj(desc: str, query: str, key: str, fields: dict, events: dict) -> dict:
    return {"description": f"{desc} ({BY})", "query": query, "key": key, "fields": fields, "events": events}


def _view(name: str) -> str:
    return name.replace("-", "_")


def _says(d: dict) -> dict:
    return {"decides": d.get("decides"), "sign": d.get("sign"), "lag_s": d.get("lag_s"), "every_s": d.get("every_s"),
            **({"evidence": d["evidence"]} if d.get("evidence") else {})}


def _loop_parts(ns: str, decides: str, sensor: str, sensor_set: dict, flow: str, flow_set: dict, hold: str,
                tol: float, lag: float, says: str, rung: str, sign: int, affects: bool,
                aux: bool = False) -> list[dict]:
    """A loop's parts; ``aux``: what it senses is a quantity read, not a level any flow fills or drains (a sum over
    objects by SQL), so an auxiliary (a stock no flow moves is check's stock-without-flows, and the judge fails a
    change that adds a finding)."""
    goal, block, agent = f"{sensor}-held", f"observed-{ns}", f"{ns}-agent"
    sec, ref = ("auxiliaries", "auxiliary") if aux else ("stocks", "stock")
    flow_set = {**flow_set, "driven-by": f"{'+' if sign > 0 else '-'}{ref}.{sensor}"}
    b = {"type": "external", "agent": agent,
         "description": f"{decides}, observed: ergostat never runs or sets it; its decisions follow {sensor} at a lag "
                        f"of {lag:.0f}s ({BY}: {says})",
         "in": f"goal.{goal}", "out": f"flow.{flow}", "identify": {"input": f"{ref}.{sensor}", "output": f"flow.{flow}"}}
    if affects and not aux:
        b["affects"] = f"stock.{sensor}"
    return [{"add": sec, "name": sensor, "set": sensor_set},
            {"add": "flows", "name": flow, "set": flow_set},
            {"add": "goals", "name": goal, "set": {ref: sensor, "hold": hold, "tolerance": tol,
                                                   "description": f"what {decides} holds {sensor} at ({BY})"}},
            {"add": "agents", "name": agent, "set": {"kind": rung, "external": True,
                                                     "description": f"what decides in {decides}'s records: a {rung} "
                                                                    f"({BY})"}},
            {"add": "blocks", "name": block, "set": b}]


def atom_when(a: tuple) -> str | None:
    """The condition an atom holds on (``path == value``; a flag in a named series, ``name == n and path == x``)."""
    _fm, p, v = a
    if ":" in p and "=" in p.split(":")[0]:
        name, q = p.split(":", 1)
        np_, nv = name.split("=", 1)
        e1, e2 = expr(np_), expr(q)
        return None if None in (e1, e2) else f"{e1} == {lit(nv)} and {e2} == {lit(v)}"
    e = expr(p)
    return None if e is None else f"{e} == {lit(v)}"


def _atom_name(a: tuple) -> str:
    _fm, p, v = a
    if ":" in p and "=" in p.split(":")[0]:
        return p.split(":")[0].split("=", 1)[1]
    return str(v)


def grouped(edit: list[dict]) -> list[dict]:
    """The edit with each section's new entries in one ``add`` (its ``more``), so a section the model does not have
    yet is written once."""
    out, by = [], {}
    for e in edit:
        sec = e.get("add")
        if not sec:
            out.append(e)
        elif sec in by:
            by[sec].setdefault("more", []).append({"name": e["name"], "set": e["set"]})
        else:
            by[sec] = dict(e)
            out.append(by[sec])
    return out


def reaction_drafts(ix: sh.Index, found: list[dict]) -> tuple[list[dict], list[dict]]:
    pjs, out = [], []
    for lp in found:
        a, b = lp["trigger"], lp["acts"]
        key = f"shape:reaction:{a[0]}:{a[1]}={a[2]}->{b[0]}:{b[1]}={b[2]}"
        says = lp["says"]
        base = {"key": key, "what": "loop", "says": says, "raw": None, "unexpressed": None,
                "decides": decides_of(b[0]), "sign": +1, "lag_s": lp["lag_s"], "every_s": None}
        if not lp.get("strong"):
            out.append({**base, "unexpressed": "a candidate, not drafted: too few triggers, too weak against its "
                                               "shifted triggers, or on too many of its objects (asked, not written)"})
            continue
        wa, wb = family_when(ix, a[0]), family_when(ix, b[0])
        ca, cb = atom_when(a), atom_when(b)
        ka = expr(ix.about.get(a[0]) or "")
        kb = expr(ix.about.get(b[0]) or "")
        if None in (wa, wb, ca, cb, ka, kb):
            out.append({**base, "unexpressed": "a path the materialization language cannot read (a list's later "
                                               "elements, or an event about no one object)"})
            continue
        if not lp.get("direct", True):
            out.append({**base, "unexpressed": "the reaction lands on an object the trigger's object references (a "
                                               "node's pods): a materialization keyed by both is the proposal's section 4"})
            continue
        ns = name_of(kind_of(a[0]), _atom_name(a)[:32], "reaction")
        pname = ns
        q = f"({wa}) or ({wb})"
        pj = _pj(f"the objects {sh._atom_words(a)} happens to, waiting until {sh._atom_words(b)}",
                 q, "oid", {"oid": None, "state": {"values": ["waiting", "answered"]}},
                 {"trigger": {"when": f"{wa} and {ca}", "oid": ka, "state": "set('waiting')"},
                  "reaction": {"when": f"{wb} and {cb}", "oid": kb, "state": "set('answered')"}})
        pjs.append({"name": pname, "yaml": pj})
        sensor, flow = f"{ns}-waiting", f"{ns}-answered"
        rung = "program" if lp.get("regular") else "person"
        edit = _loop_parts(ns, base["decides"], sensor,
                           {"unit": "objects", "description": f"objects waiting for their reaction ({BY})",
                            "sensor": {"materialization": pname, "state": "waiting"}},
                           flow, {"from": sensor, "unit": "objects",
                                  "description": f"objects answered ({BY})",
                                  "sensor": {"materialization": pname, "entering": "answered", "from": "waiting",
                                             "over": "1h"}},
                           "<= 0", 1.0, lp["lag_s"], says, rung, +1, False)
        raw = {"kind": "control", "parts": [f"stock.{sensor}", f"flow.{flow}"], "edit": grouped(edit), "confidence": 0.5,
               "title": f"{base['decides']}: a reaction on {pname}",
               "reasons": [{"says": says, "evidence": f"shapes:{key}"}],
               "loop": {"by": "modelling3-shapes", "shape": "reaction", "key": key, "families": [a[0], b[0]],
                        "lag_s": lp["lag_s"], "share": lp["share"], "shuffled": lp["shuffled"], "p": lp["p"],
                        "n": lp["n"], **({"labelled": lp["labelled"]} if lp.get("labelled") else {})}}
        out.append({**base, "raw": raw, "block": f"observed-{ns}", "materializations": [pname]})
    return pjs, out


def _key_path_for(ix: sh.Index, fam: str, values: set) -> str | None:
    """The path of a family's records whose values are these (its id, or an alias of it)."""
    for p in [ix.idpath.get(fam)] + list(ix.alias.get(fam, ())):
        if not p:
            continue
        vs = {ix.flats[i].get(p) for i in ix.members[fam]}
        if values and len(values & vs) >= 0.5 * len(values):
            return p
    return None


def convergence_drafts(ix: sh.Index, found: list[dict]) -> tuple[list[dict], list[dict]]:
    pjs, out = [], []
    for x in found:
        c, P, via, field = x["child"], x["parent"], x["via"], x["field"]
        key = f"shape:convergence:{c}->{P}:{field}"
        base = {"key": key, "what": "loop", "says": x["says"], "raw": None, "unexpressed": None,
                "decides": decides_of(P), "sign": -1, "lag_s": x["lag_s"], "every_s": None}
        vals = {ix.flats[i].get(via) for r in ix.recs[c].values() for i in r}
        pkey = _key_path_for(ix, P, {v for v in vals if isinstance(v, str)})
        wc, wp = family_when(ix, c), family_when(ix, P)
        ck, cv, pk, pf = expr(ix.idpath[c]), expr(via), expr(pkey or ""), expr(field)
        endv = sh._end_values(ix, ix.recs[c])
        pend = sh._end_values(ix, ix.recs[P])
        if None in (wc, wp, ck, cv, pk, pf) or not endv:
            out.append({**base, "unexpressed": "a path the materialization language cannot read, or no record saying a "
                                               "child ended"})
            continue
        ends = [f"{expr(q)} == {lit(v)}" for q, v in endv if expr(q)]
        pends = [f"{expr(q)} == {lit(v)}" for q, v in pend if expr(q)]
        cn, pn = name_of(kind_of(c), "life"), name_of(kind_of(P), "desired")
        pjs.append({"name": cn, "yaml": _pj(
            f"each {kind_of(c)} while it lives, and the {kind_of(P)} it belongs to", wc, "oid",
            {"oid": None, "parent": None, "state": {"values": ["live", "ended"]}},
            {"ended": {"when": f"{wc} and ({' or '.join(ends)})", "oid": ck, "state": "set('ended')"},
             "seen": {"when": wc, "oid": ck, "parent": cv, "state": "set('live')"}})})
        pev = {}
        if pends:
            pev["ended"] = {"when": f"{wp} and ({' or '.join(pends)})", "oid": pk, "state": "set('ended')"}
        pev["seen"] = {"when": wp, "oid": pk, "desired": pf, "state": "set('live')"}
        pjs.append({"name": pn, "yaml": _pj(f"each {kind_of(P)} and its {field.split('.')[-1]}", wp, "oid",
                                            {"oid": None, "desired": None,
                                             "state": {"values": ["live", "ended"]}}, pev)})
        cvw, pvw = _view(cn), _view(pn)
        live = f"(SELECT COUNT(*) FROM {cvw} c WHERE c.parent = p.id AND c.state = 'live')"
        short = (f"SELECT COALESCE(SUM(MAX(COALESCE(p.desired, 0) - {live}, 0)), 0) FROM {pvw} p "
                 f"WHERE p.state = 'live'")
        over = (f"SELECT COALESCE(SUM(MAX({live} - COALESCE(p.desired, 0), 0)), 0) FROM {pvw} p "
                f"WHERE p.state = 'live'")
        ns = name_of(kind_of(c), "per", kind_of(P))
        s1, s2 = f"{ns}-missing", f"{ns}-surplus"
        made, ended = f"{name_of(kind_of(c))}-made", f"{name_of(kind_of(c))}-ended"
        says = x["says"]
        live_s = f"{name_of(kind_of(c))}-live"
        edit = [{"add": "stocks", "name": live_s, "set": {
            "unit": "objects", "description": f"live {kind_of(c)} ({BY})", "sensor": {"materialization": cn, "state": "live"}}}]
        edit += _loop_parts(f"{ns}-make", base["decides"], s1,
                           {"unit": "objects", "description": f"{kind_of(c)} missing: each {kind_of(P)}'s "
                                                             f"{field.split('.')[-1]} less its live {kind_of(c)}, "
                                                             f"summed ({BY})",
                            "sensor": {"query": {"source": "sql", "sql": short}, "every": "1m"},
                            "driven-by": f"-stock.{live_s}"},
                           made, {"to": live_s, "unit": "objects", "description": f"{kind_of(c)} made ({BY})",
                                  "sensor": {"materialization": cn, "entering": "live", "from": "outside", "over": "1h"}},
                           "<= 0", 1.0, x["lag_s"], says, "program", +1, True, aux=True)
        edit2 = _loop_parts(f"{ns}-remove", base["decides"], s2,
                            {"unit": "objects", "description": f"{kind_of(c)} beyond each {kind_of(P)}'s "
                                                              f"{field.split('.')[-1]}, summed ({BY})",
                             "sensor": {"query": {"source": "sql", "sql": over}, "every": "1m"},
                             "driven-by": f"+stock.{live_s}"},
                            ended, {"from": live_s, "unit": "objects", "description": f"{kind_of(c)} ended ({BY})",
                                    "sensor": {"materialization": cn, "entering": "ended", "from": "live", "over": "1h"}},
                            "<= 0", 1.0, x["lag_s"], says, "program", +1, True, aux=True)
        # (one agent fills both roles: the second loop's agent is the first's)
        edit2 = [e for e in edit2 if e.get("add") != "agents"]
        for e in edit2:
            if e.get("add") == "blocks":
                e["set"]["agent"] = f"{ns}-make-agent"
        raw = {"kind": "control", "parts": [f"stock.{live_s}", f"auxiliary.{s1}", f"flow.{made}", f"auxiliary.{s2}",
                                            f"flow.{ended}"],
               "edit": grouped(edit + edit2), "confidence": 0.5,
               "title": f"{base['decides']}: live {kind_of(c)} per {kind_of(P)} held at its {field.split('.')[-1]}",
               "reasons": [{"says": says, "evidence": f"shapes:{key}"}],
               "loop": {"by": "modelling3-shapes", "shape": "convergence", "key": key, "families": [c, P],
                        "lag_s": x["lag_s"], "share": x["share"],
                        "null": x["null"], "class": x.get("class")}}
        out.append({**base, "raw": raw, "block": f"observed-{ns}-make", "blocks": [f"observed-{ns}-make",
                                                                                    f"observed-{ns}-remove"],
                    "materializations": [cn, pn],
                    "partly": "each parent's own setpoint is summed into one stock: the model holds no goal per "
                              "object at its own field yet (docs/proposals/per-object-loops.md, section 2)"})
    return pjs, out


def scaler_drafts(ix: sh.Index, found: list[dict]) -> tuple[list[dict], list[dict]]:
    pjs, out = [], []
    for x in found:
        fam = x["family"]
        key = f"shape:scaler:{fam}:{x['decision']}"
        base = {"key": key, "what": "loop", "says": x["says"], "raw": None, "unexpressed": None,
                "decides": decides_of(fam), "sign": +1, "lag_s": x["lag_s"], "every_s": x["every_s"]}
        w = family_when(ix, fam)
        k = expr(ix.idpath[fam])
        paths = {"decision": expr(x["decision"]), "reading": expr(x["reading"]), "target": expr(x["target"]),
                 "count": expr(x["count"])}
        if w is None or k is None or None in paths.values():
            out.append({**base, "unexpressed": "a path the materialization language cannot read"})
            continue
        pn = name_of(kind_of(fam), "scaling")
        pjs.append({"name": pn, "yaml": _pj(f"each {kind_of(fam)}'s decision, the reading it acts on, its target",
                                            w, "oid", {"oid": None, **{f: None for f in paths},
                                                       "state": {"values": ["seen"]}},
                                            {"seen": {"when": w, "oid": k, **paths, "state": "set('seen')"}})})
        v = _view(pn)
        s_read, s_dec = f"{pn}-reading", f"{pn}-decided"
        flow = f"{pn}-raised"
        setp = x.get("setpoint")
        hold = f"<= {setp:g}" if isinstance(setp, int | float) else "<= 0"
        edit = _loop_parts(pn, base["decides"], s_read,
                           {"unit": "reading", "description": f"the reading {kind_of(fam)} acts on, averaged over its "
                                                              f"objects ({BY})",
                            "sensor": {"query": {"source": "sql",
                                                 "sql": f"SELECT COALESCE(AVG(reading), 0) FROM {v}"}, "every": "1m"},
                            "driven-by": f"-stock.{s_dec}"},
                           flow, {"to": s_dec, "unit": "count", "description": f"{kind_of(fam)}'s decision raised "
                                                                              f"({BY})",
                                  "sensor": {"changes": "rises", "over": "1h"}},
                           hold, max(1.0, abs(setp or 0) * 0.1), x["lag_s"], x["says"], "program", +1, True, aux=True)
        edit.insert(0, {"add": "stocks", "name": s_dec, "set": {
            "unit": "count", "description": f"{kind_of(fam)}'s decisions, summed over its objects ({BY})",
            "sensor": {"query": {"source": "sql", "sql": f"SELECT COALESCE(SUM(decision), 0) FROM {v}"},
                       "every": "1m"}}})
        edit.append({"add": "flows", "name": f"{pn}-lowered", "set": {
            "from": s_dec, "unit": "count", "description": f"{kind_of(fam)}'s decision lowered ({BY})",
            "sensor": {"changes": "falls", "over": "1h"}}})
        raw = {"kind": "control", "parts": [f"auxiliary.{s_read}", f"stock.{s_dec}", f"flow.{flow}", f"flow.{pn}-lowered"],
               "edit": grouped(edit), "confidence": 0.5,
               "title": f"{base['decides']}: a scaler law on {pn}",
               "reasons": [{"says": x["says"], "evidence": f"shapes:{key}"}],
               "loop": {"by": "modelling3-shapes", "shape": "scaler", "key": key, "families": [fam],
                        "exact": x["exact"], "copy": x["copy"],
                        "law": {"decision": x["decision"], "count": x["count"], "reading": x["reading"],
                                "reading_from": x["reading_from"], "target": x["target"]}}}
        out.append({**base, "raw": raw, "block": f"observed-{pn}", "materializations": [pn],
                    "partly": "the law (each object's own count, reading and target) is said on the block; the model "
                              "has no form for it (docs/proposals/per-object-loops.md, section 3)"})
    return pjs, out


def law_drafts(ix: sh.Index, found: list[dict]) -> tuple[list[dict], list[dict]]:
    """A per-object law (``shapes.object_laws``) as a loop the model can say: the deciding family's materialization (each
    object's reading, and its setpoint field when its law reads one) with the reading averaged over the objects as the
    sensed auxiliary; the decision a field of the object (its level summed as a stock, its rises the valve) or the
    objects that name it (their materialization, live until an end mark: the live ones the stock, those made the valve).
    Each carries its evidence in record terms (``evidence``: where its decisions show, its sensor, its valves, its
    setpoint field)."""
    pjs, out = [], []
    for x in found:
        P, D, S = x["family"], x["decision"], x["reading"]
        key = f"shape:law:{P}:{D}"
        child = x.get("child")
        fam_dec = child or P
        base = {"key": key, "what": "loop", "says": x["says"], "raw": None, "unexpressed": None,
                "decides": decides_of(fam_dec), "sign": x["sign"], "lag_s": x["lag_s"], "every_s": x["every_s"]}
        dpath = D.split(":", 1)[1] if D.startswith("own:") else None
        spath = S.split(":", 1)[1] if S.startswith("own:") else None
        base["evidence"] = {"decides": {"family": fam_dec, "path": dpath}, "sensor": {"family": P, "path": spath},
                            "valves": [fam_dec] + ([f for f in (x.get("ends") or [])] if child else []),
                            "setpoint": {"field": x["setpoint_field"]} if x.get("setpoint_field") else None}
        w = family_when(ix, P)
        k = expr(ix.idpath[P])
        tgt = x.get("setpoint_field")
        paths = {"reading": expr(spath) if spath else None, **({"target": expr(tgt)} if tgt else {})}
        if dpath:
            paths["decision"] = expr(dpath)
        if w is None or k is None or None in paths.values():
            out.append({**base, "unexpressed": "a path the materialization language cannot read, or a reading that is a "
                                               "count of other objects (not yet said as a materialization's field)"})
            continue
        pn = name_of(kind_of(P), "law")
        pjs.append({"name": pn, "yaml": _pj(f"each {kind_of(P)}'s reading" + (", its target" if tgt else "") +
                                            (" and its decision" if dpath else ""), w, "oid",
                                            {"oid": None, **{f: None for f in paths}, "state": {"values": ["seen"]}},
                                            {"seen": {"when": w, "oid": k, **paths, "state": "set('seen')"}})})
        v = _view(pn)
        s_read = f"{pn}-reading"
        hold = f"<= {x['setpoint']:g}" if isinstance(x.get("setpoint"), int | float) else "<= 0"
        rung = "program" if (x.get("eps") or 0.0) < 0.2 else "person"
        read_set = {"unit": "reading", "description": f"the reading {kind_of(P)} acts on, averaged over its objects "
                                                      f"({BY})",
                    "sensor": {"query": {"source": "sql", "sql": f"SELECT COALESCE(AVG(reading), 0) FROM {v}"},
                               "every": "1m"}}
        projs = [pn]
        if dpath:
            s_dec, flow = f"{pn}-decided", f"{pn}-raised"
            read_set["driven-by"] = f"{'-' if x['sign'] > 0 else '+'}stock.{s_dec}"
            edit = _loop_parts(pn, base["decides"], s_read, read_set, flow,
                               {"to": s_dec, "unit": "count", "description": f"{kind_of(P)}'s decision raised ({BY})",
                                "sensor": {"changes": "rises", "over": "1h"}},
                               hold, max(1.0, abs(x.get("setpoint") or 0) * 0.1), x["lag_s"], x["says"], rung,
                               x["sign"], True, aux=True)
            edit.insert(0, {"add": "stocks", "name": s_dec, "set": {
                "unit": "count", "description": f"{kind_of(P)}'s decisions, summed over its objects ({BY})",
                "sensor": {"query": {"source": "sql", "sql": f"SELECT COALESCE(SUM(decision), 0) FROM {v}"},
                           "every": "1m"}}})
            edit.append({"add": "flows", "name": f"{pn}-lowered", "set": {
                "from": s_dec, "unit": "count", "description": f"{kind_of(P)}'s decision lowered ({BY})",
                "sensor": {"changes": "falls", "over": "1h"}}})
            parts = [f"auxiliary.{s_read}", f"stock.{s_dec}", f"flow.{flow}", f"flow.{pn}-lowered"]
        else:
            ck, via = expr(ix.idpath[child]), expr(x.get("via") or "")
            wc = family_when(ix, child)
            ends = []
            for q, val in x.get("marks") or []:
                if q == "@family":
                    we, ke = family_when(ix, val), expr(ix.about.get(val) or "")
                    if we is None or ke is None:
                        ends = None
                        break
                    ends.append((val, we, ke))
                elif expr(q) is not None and wc is not None:
                    ends.append((child, f"{wc} and {expr(q)} == {lit(val)}", ck))
            if None in (ck, via, wc) or not ends:
                out.append({**base, "unexpressed": "the objects it makes have no record saying they ended, or a path "
                                                   "the materialization language cannot read"})
                continue
            cn = name_of(kind_of(child), "made")
            evs = {"made": {"when": wc, "oid": ck, "parent": via, "state": "set('live')"}}
            for j, (_f, we, ke) in enumerate(ends):
                evs[f"ended{j or ''}"] = {"when": we, "oid": ke, "state": "set('ended')"}
            q = " or ".join(f"({c})" for c in [wc] + [e[1] for e in ends])
            pjs.append({"name": cn, "yaml": _pj(f"each {kind_of(child)} {kind_of(P)}'s controller makes, while it "
                                                f"lives", q, "oid", {"oid": None, "parent": None,
                                                                     "state": {"values": ["live", "ended"]}}, evs)})
            projs.append(cn)
            s_live, made, gone = f"{cn}-live", f"{cn}-made", f"{cn}-ended"
            read_set["driven-by"] = f"{'-' if x['sign'] > 0 else '+'}stock.{s_live}"
            edit = [{"add": "stocks", "name": s_live, "set": {
                "unit": "objects", "description": f"live {kind_of(child)} ({BY})",
                "sensor": {"materialization": cn, "state": "live"}}}]
            edit += _loop_parts(pn, base["decides"], s_read, read_set, made,
                                {"to": s_live, "unit": "objects", "description": f"{kind_of(child)} made ({BY})",
                                 "sensor": {"materialization": cn, "entering": "live", "from": "outside", "over": "1h"}},
                                hold, max(1.0, abs(x.get("setpoint") or 0) * 0.1), x["lag_s"], x["says"], rung,
                                x["sign"], True, aux=True)
            edit.append({"add": "flows", "name": gone, "set": {
                "from": s_live, "unit": "objects", "description": f"{kind_of(child)} ended ({BY})",
                "sensor": {"materialization": cn, "entering": "ended", "from": "live", "over": "1h"}}})
            parts = [f"auxiliary.{s_read}", f"stock.{s_live}", f"flow.{made}", f"flow.{gone}"]
        raw = {"kind": "control", "parts": parts, "edit": grouped(edit), "confidence": 0.5,
               "title": f"{base['decides']}: a law per {kind_of(P)} on {pn}",
               "reasons": [{"says": x["says"], "evidence": f"shapes:{key}"}],
               "loop": {"by": "modelling3-shapes", "shape": "law", "key": key,
                        "families": [P] + ([child] + [e[0] for e in ends] if child else []),
                        "form": x["form"], "bits": x["bits"], "p": x["p"], "closed": x.get("closed"),
                        "closure_p": x.get("closure_p"),
                        "law": {"decision": D, "reading": S, "reading_from": x["reading_from"],
                                "setpoint_field": tgt}}}
        out.append({**base, "raw": raw, "block": f"observed-{pn}", "materializations": projs,
                    "partly": "each object's own law and setpoint are said on the block; the model holds one goal over "
                              "the objects' average (docs/proposals/per-object-loops.md, sections 2-3)"})
    return pjs, out


def drafts(found: dict) -> dict:
    """``{"materializations": [{"name", "yaml"}], "dynamics": [draft]}`` from ``shapes.find``'s result (its ``_index``)."""
    ix = found["_index"]
    pjs, ds = [], []
    for fn, key in ((convergence_drafts, "convergence"), (scaler_drafts, "scalers"), (law_drafts, "laws"),
                    (reaction_drafts, "reactions")):
        p, d = fn(ix, found.get(key) or [])
        pjs += p
        ds += d
    seen, uniq = set(), []
    for p in pjs:
        if p["name"] not in seen:
            seen.add(p["name"])
            uniq.append(p)
    return {"materializations": uniq, "dynamics": ds}


def says_of(d: dict) -> dict:
    return _says(d)



def engine(found: dict, spec, span_s: float) -> list[dict]:
    """The shapes' drafts as the structure finder's (``modelling3.find``) carry them: a loop whose materializations the
    model has is a draft ready (its ``raw.loop`` the shape's key, families and the record's span it was found on, for
    the judge to find it again on the record held out: ``loopjudge``); one whose materializations the model lacks waits for
    them, each drafted as a materialization (``what: materialization``, proposed through modelling2's path) once; one the model
    cannot say is unexpressed, said why."""
    import yaml as _yaml
    props = drafts(found)
    pmap = {x["name"]: x for x in props["materializations"]}
    have = set(getattr(spec, "items", None) or {})
    out, asked = [], set()
    for d in props["dynamics"]:
        if d.get("raw") is None:
            out.append({k: v for k, v in d.items() if k != "raw"} | {"raw": None})
            continue
        missing = [n for n in d.get("materializations") or [] if n not in have]
        if missing:
            for n in missing:
                if n in asked or n not in pmap:
                    continue
                asked.add(n)
                text = _yaml.safe_dump(pmap[n]["yaml"], sort_keys=False, width=200, allow_unicode=True)
                says = (f"a materialization {n} for the {d['decides']} loop the shapes found ({BY}): "
                        f"{str(pmap[n]['yaml'].get('description') or '')}").strip()
                out.append({"key": f"shape:projection:{n}",   # (the old word: the id as recorded)
                            "what": "materialization", "says": says[:600], "materialization": n,
                            "supersedes": None, "proj": {"name": n, "yaml": text, "supersedes": None, "saved": None},
                            "raw": {"several": True}, "unexpressed": None})
            out.append({**d, "raw": None, "waits": [f"materialization {n}" for n in missing]})
            continue
        raw = dict(d["raw"])
        raw["loop"] = {**raw["loop"], "span_s": round(float(span_s), 1)}
        # (the change cites the structure object the pass keeps for it, as dyndraft's drafts do: evidence the change
        # pipeline checks stands; the shape's own key is no evidence it can read)
        raw["reasons"] = [{"says": r.get("says"), "evidence": f"structure:ergostat.structure/{d['key']}"}
                          for r in raw.get("reasons") or [{"says": d.get("says")}]]
        out.append({**d, "raw": raw})
    return out
