"""The modelling2 template's programs (SPEC §12e2): materializations inferred from the raw event record with programs only,
no AI, in many small, frequent steps, each a loop with a goal. Every step reads the incremental state kept by
``numbers/projinfer/store.py`` (a cursor, counters, a bounded sample), never the whole record.

    modelling2 fold [--backfill N] [--chunk N]
        the sensor of fields-waiting: the record's new events folded into the counters and the sample (the first run
        starts --backfill events from the record's end); prints the fields with new evidence not yet profiled
    modelling2 profile
        the profiler: each field with new evidence classified (new, profiled, identifier, value, constant) and written
        as an item of ergostat.field when its class changed or its evidence grew by a quarter
    modelling2 keys-due
        the sensor of keys-due: the families (source and type) new or grown by a quarter since their key was searched
    modelling2 keys
        the key finder: the inference over the sample (classes, subjects, joins, folds), each class's key written as an
        item of ergostat.key, each inferred materialization drafted and kept for the candidate finder
    modelling2 candidates
        the candidate finder: each draft an item of ergostat.candidate (suspected, keyed, folded), or rejected (metric
        readings, one-event records, a duplicate of a materialization the model has)
    modelling2 validate --fitness F
        the validator: each folded (or drifting) candidate held against the sample: validated at fitness >= F with no
        violation, else tried again without its state, then its main class alone, else rejected
    modelling2 write
        the writer: each validated candidate proposed as a change to the materializations citing the unexplained events it
        takes (the judge judges it and writes it as accept: allows); written when its change is accepted
    modelling2 drift --fitness F [--by-goal]
        the drift checker: each written candidate held again against the newest sample: drifting when it falls short
        (its own CUSUM); with --by-goal (the modelling2 template's), drifting once goal materializations-hold drifted (its
        drift: section's CUSUM), repaired through the judge
    modelling2 health
        the sensor of materialization-shortfall: each written candidate scored on its new window of the sample (no
        detection: the goal decides), its violations counted; ergostat.heal.scored once a pass that scored one
    modelling2 unexplained [--backfill N]
        the sensor of unexplained-events: the events no materialization takes (numbers/unexplained.py, the same tally as
        modelling's), its first read --backfill events from the record's end
    modelling2 coverage
        the sensor of unexplained-share: the unexplained events' share of the events read
    modelling2 violations
        the sensor of violations: the violations the written candidates have on the newest sample
    modelling2 changes
        the change pipeline (numbers/changepipe.py, SPEC §12e3): each change the judge passed moved through shadow
        (live events folded beside the materializations as they are, window by window) and the dry run to ready; each
        written one verified once its record is long enough, a regressed one reverted (or held for the owner);
        prints the changes in shadow
    modelling2 churn
        the sensor of churn: the cost of the structural changes written (and undone) in the last day

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import hashlib
import re
import json
import sys
import time
from pathlib import Path

from .common import note, project

REDRAFT = True              # a validated candidate not yet proposed, its draft now of other kinds of event: drafted again
LEAST = 8                   # sampled events a candidate needs before it is validated
GROW = 1.25                 # its evidence grown by a quarter: a rejected one drafted again
FIELD = "ergostat.field"
KEY = "ergostat.key"
CANDIDATE = "ergostat.candidate"
BY = "modelling2"


def _store():
    from ...numbers.projinfer import store
    return store


def put(p, proj: str, iid: str, state: str, data: dict) -> None:
    if p is None:                                   # (a measurement run outside a project: nothing recorded)
        return
    p.events.add(f"{proj}.{state}", item=f"{proj}/{iid}", source="ergostat", data=data)


def drain() -> None:
    """The block's input read and left (the goal it serves; the work is in the state), when there is one."""
    try:
        if sys.stdin is not None and not sys.stdin.isatty():
            sys.stdin.read()
    except (OSError, ValueError):
        pass


def given() -> dict:
    """The block's input read and left, as drain() does, and returned (its goals, and its inputs: a setting it reads,
    such as the validator's validate-batch); {} when there is none or it is not JSON."""
    try:
        if sys.stdin is not None and not sys.stdin.isatty():
            raw = sys.stdin.read()
            got = json.loads(raw) if raw.strip() else {}
            return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def regrow_arg(ap) -> None:
    ap.add_argument("--regrow", type=float, default=None,
                    help="a decision made again only once its evidence grew by this factor (the template's regrow)")


def regrown(a) -> None:
    """The template's ``regrow`` (its hysteresis on every decision) for this run: the store's and this module's."""
    global GROW
    if getattr(a, "regrow", None):
        GROW = _store().GROW = max(1.0, float(a.regrow))


def hid(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:10]


# ---- the fold and the profile


def fold(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 fold")
    ap.add_argument("--backfill", type=int, default=100_000)
    ap.add_argument("--chunk", type=int, default=25_000)
    regrow_arg(ap)
    a = ap.parse_args(argv)
    regrown(a)
    st = _store()
    p = project()
    got = st.fold(p, chunk=a.chunk, backfill=a.backfill)
    note(f"fold: {got['read']} events read ({got['own']} ergostat's own) in {got['seconds']:.2f}s; "
         f"{got['fields_waiting']} fields waiting")
    print(got["fields_waiting"])
    return 0


def classify(r: dict) -> tuple[str, dict]:
    """A field's class from its counters: constant (one value), identifier (an id-shaped value that recurs and names
    something: few values a field never a word, many seen more than once; a number only when its values come and go,
    as an object's do, rather than recur all through the record, as a measurement's do), value (anything else),
    profiled (enough events, not yet telling), and its profile. Never from the field's name."""
    import json as _j
    n, keyable, numeric, tokens = r["n"], r["keyable"], r["numeric"], r["tokens"]
    vals = _j.loads(r["vals"])
    distinct = len(vals) + (1 if r["many"] else 0)
    many = bool(r["many"])
    span = max(1e-9, r["last"] - r["first"])
    recur = [v for v in vals.values() if v[2] >= 2]
    lifetime = (sum(v[1] - v[0] for v in recur) / len(recur) / span) if recur else 0.0
    types = _j.loads(r["types"])
    fam_n = sum(types.values())
    prof = {"path": r["path"], "events": n, "distinct": f"{distinct}+" if many else distinct,
            "empty": None, "lifetime": round(lifetime, 4), "recurring": round(len(recur) / max(1, len(vals)), 4),
            "types": sorted(types)[:20], "type_count": len(types), "keyable": round(keyable / max(1, fam_n), 4)}
    if distinct <= 1:
        return "constant", prof
    word = tokens >= 0.9 * n and distinct <= 24 and not many
    if keyable >= 0.9 * n and numeric < 0.5 * n and not word and distinct >= 3 and len(recur) >= 0.3 * len(vals):
        return "identifier", prof
    if keyable >= 0.9 * n and numeric >= 0.5 * n and distinct >= 3 and len(recur) >= 0.3 * len(vals) and \
            lifetime <= 0.5:
        return "identifier", prof
    if keyable >= 0.9 * n and not word and distinct >= 3 and not recur:
        return "profiled", prof                        # ids seen once so far: an event's own, or not yet recurring
    return "value", prof


def profile(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 profile")
    ap.add_argument("--most", type=int, default=2000)
    regrow_arg(ap)
    a = ap.parse_args(argv)
    regrown(a)
    drain()
    profile_all(project(), a.most)
    return 0


def profile_all(p, most: int = 2000, path=None) -> dict:
    """The profiler's pass over the fields with new evidence (``path``: the store's file, modelling2's by default)."""
    st = _store()
    wrote = 0
    with st.opened(p, path) as c:
        c.row_factory = __import__("sqlite3").Row
        rows = c.execute("select * from field where n >= ? and (profiled = 0 or n >= ? * profiled) limit ?",
                         (st.FIELD_MIN, st.GROW, most)).fetchall()
        for r in rows:
            state, prof = classify(dict(r))
            fam_n = 0
            for f, k in json.loads(r["types"]).items():
                got = c.execute("select n from fam where fam = ?", (f,)).fetchone()
                fam_n += got[0] if got else k
            prof["empty"] = round(1 - r["n"] / max(1, fam_n), 4)
            if state != r["state"] or not r["profiled"] or r["n"] >= st.GROW * r["profiled"]:
                if r["state"] is None:
                    put(p, FIELD, hid(r["path"]), "new", {"path": r["path"], "name": r["path"]})
                put(p, FIELD, hid(r["path"]), state, {**prof, "name": r["path"], "rung": "program", "by": "profiler"})
                wrote += 1
            c.execute("update field set profiled = ?, state = ? where path = ?", (r["n"], state, r["path"]))
    note(f"profile: {len(rows)} fields profiled, {wrote} written")
    return {"profiled": len(rows), "written": wrote}


# ---- keys and candidates


def keys_due(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 keys-due")
    regrow_arg(ap)
    regrown(ap.parse_args(argv))
    st = _store()
    p = project()
    with st.opened(p) as c:
        print(len(st.families_due(c)))
    return 0


def keys(argv: list[str]) -> int:
    """The inference over the sample: key items written, drafts kept for the candidate finder."""
    ap = argparse.ArgumentParser(prog="modelling2 keys")
    ap.add_argument("--fitness", type=float, default=0.95)
    regrow_arg(ap)
    a = ap.parse_args(argv)
    regrown(a)
    drain()
    p = project()
    got = search(p)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    onward(p, a.fitness)
    return 0


def onward(p, fitness: float, path=None, validate=None) -> dict:
    """The steps that hand work to each other run back to back in one pass (the owner, 2026-12-02: "It takes a
    while"): what the key search drafted is made candidates, validated, proposed, judged and written now, not each a
    sensor's reading and a block's start later. Each step's own block still runs on its goal, for what this pass
    leaves (a candidate drafted while the record was too thin, a change the judge could not decide yet)."""
    t = time.perf_counter()
    said = {}
    said["candidates"] = draft_candidates(p, path)
    said["validated"] = (validate or validate_all)(p, fitness, most=50, path=path)
    said["write"] = write_all(p, path)
    proposed = said["write"]["proposed"]
    for n in range(3):                                # judged at once; a change of several that failed, each alone
        if not proposed:
            break
        from ...numbers import judge as jd
        said[f"judge{n or ''}"] = {k: v for k, v in jd.run(p, "judge").items() if k in ("passed", "failed", "accepted")}
        if path is None:
            p = project()                             # the model as the judge left it: what is proposed next is
        said[f"written{n or ''}"] = got = write_all(p, path)   # made against it
        proposed = got["proposed"]
    note("onward: " + "; ".join(f"{k} {v}" for k, v in said.items()) + f" ({time.perf_counter() - t:.1f}s)")
    return said


LABEL_EVENTS = 3            # a kind with no lifecycle, each object in this many events of one family or more: a label
                            # its records carry (a host, an image), its families the key search's
FRONT = "objects"           # the front end drafting from the sample: "objects" (projinfer/objects.py: kinds of object
                            # extracted from identifier values, in one batch) or "infer" (infer.infer's key search, the
                            # research templates' base)


def search(p, path=None, infer_=None, front: str | None = None, only: set | None = None) -> dict:
    """The key search over the sample; ``infer_``: the inference in place of ``infer.infer`` (a template's own search);
    ``front``: ``objects`` or ``infer`` (``FRONT`` when neither is given); ``only``: these families' events alone
    searched (``(source, type)``), its drafts returned (``found``) and kept nowhere (the object front end's fallback)."""
    if infer_ is None and only is None and (front or FRONT) == "objects":
        return search_objects(p, path)
    from ...numbers.projinfer import draft as dr
    from ...numbers.projinfer import flat
    from ...numbers.projinfer import infer as inf
    st = _store()
    t0 = time.perf_counter()
    with st.opened(p, path) as c:
        due = st.families_due(c)
        evs = st.sample_events(c)
        vc = st.value_index(c)
        profs = st.profiles(c)
        kept = st.meta(c, "keys", {})
        window = st.span(c)
        msgs = st.miner(c).messages()
    evs = [e for e in evs if not str(e.get("type") or "").startswith("ergostat.")]
    if only is not None:
        evs = [e for e in evs if (e.get("source"), e.get("type")) in only]
    evs = inherit(evs)
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)                          # (the ids inside messages: derived fields, as the fold made them)
    rows = [tp.derive(flat.flatten(e), msgs) for e in evs]
    times = [float(e.get("time") or 0.0) for e in evs]
    res = (infer_ or inf.infer)(times, rows, vc, profs or None, window)
    vc = res["vc"]
    wrote = 0
    now_keys = {}
    for cname, s in res["subjects"].items():
        fam = inf.LABELS.get(cname, (cname,))[0]
        chosen = "+".join(s["key"])
        for cnd in s.get("tried") or []:
            path_ = cnd["path"]
            is_key = path_ == chosen or (not inf.composite_key(s) and path_ == s["key"][0])
            state = "keyed" if is_key else ("grouped" if cnd.get("passed") else "rejected")
            k = hid(cname, path_)
            data = {"name": f"{path_} in {cname}", "key": chosen if is_key else path_,
                    "fields": s["key"] if is_key else (cnd.get("fields") or [path_]), "class": cname, "family": fam,
                    "groups": cnd["card"], "group_size": round(cnd.get("rows", 0) / max(1, cnd["card"]), 2),
                    "consistency": round(cnd.get("det", 0.0), 4), "chance": round(cnd.get("base", 0.0), 4),
                    "lifetime": cnd.get("lifetime"), "types": [fam], "rung": "program", "by": "key-finder",
                    "why": cnd.get("why")}
            now_keys[k] = (state, cnd["card"])
            old = kept.get(k)
            if old is None or old[0] != state or cnd["card"] >= GROW * max(1, old[1]):
                if old is None:
                    put(p, KEY, k, "proposed", {"name": data["name"], "class": cname, "family": fam})
                put(p, KEY, k, state, data)
                wrote += 1
    drafts = {}
    pres = dr.presence(rows, inf.cls_of_row)
    allc = list(res["classes"])
    parts = [{**x, "_group": g} for g, pj in enumerate(res["materializations"]) for x in split(pj, rows)]
    for n, pj in enumerate(parts):
        ident, entry = draft_of(pj, n, evs, rows, pres, allc, vc)
        if ident in drafts:                                # two of one family keyed alike: the larger keeps the name
            if drafts[ident]["events"] >= entry["events"]:
                ident = hid(ident, n)
            else:
                drafts[hid(ident, "was")] = {**drafts.pop(ident), "id": hid(ident, "was")}
        drafts[ident] = {**entry, "id": ident}
    # the links between them (joins.py: a relation, a parent, a reference): the field of its own holding the other's ids,
    # and the draft of the other kind of object (the largest drafted from its group)
    of = {}
    for ident, d in sorted(drafts.items(), key=lambda kv: kv[1]["events"]):
        if not d["why"]:
            of[d["_of"]] = ident
    for ident, d in drafts.items():
        links = []
        for x in d.pop("_links"):
            at = x["field"] or (d["key"][0] if d["key"] else None)
            name = d["_paths"].get(at)
            to = of.get(x["to"])
            if name and to and to != ident and (name, to) not in {(y["field"], y["to"]) for y in links}:
                links.append({"field": name, "path": at, "to": to, "relation": x["relation"], "why": x.get("why")})
        d["links"] = links
    overlap_links(drafts)
    for d in drafts.values():
        for k in ("_of", "_paths", "_own", "_via"):
            d.pop(k, None)
    if only is not None:
        return {"found": drafts, "keys_found": now_keys, "keys": wrote, "seconds": time.perf_counter() - t0}
    with st.opened(p, path) as c:
        st.set_meta(c, "keys", now_keys)
        st.set_meta(c, "drafts", drafts)
        for f in due:
            c.execute("update fam set searched = n where fam = ?", (f,))
        c.execute("update fam set searched = n where searched = 0 and n >= ?", (st.FAMILY_MIN,))
    return {"classes": len(res["classes"]), "keys": wrote, "drafts": len(drafts),
            "seconds": time.perf_counter() - t0, "result": res,
            # (what the search drafted from, for another way of choosing among the drafts: modelling_genetic's)
            "context": {"evs": evs, "rows": rows, "pres": pres, "allc": allc, "vc": vc, "parts": parts}}


def search_objects(p, path=None) -> dict:
    """The object-centric front end over the sample (``projinfer/objects.py``): the kinds of object its identifier
    values show, each drafted as a materialization with its key, states, end states, typed fields and relations, and the
    families no kind owns said as records or readings; each kind's key per family written as an item of
    ergostat.key; the drafts kept for the candidate finder (the same form as ``search``'s)."""
    from ...numbers.projinfer import objects as ob
    st = _store()
    t0 = time.perf_counter()
    from ...numbers.projinfer import flat
    from ...numbers.projinfer import templates as tp
    with st.opened(p, path) as c:
        due = st.families_due(c)
        evs = st.sample_events(c)
        kept = st.meta(c, "keys", {})
        msgs = st.miner(c).messages()
    evs = inherit([e for e in evs if not str(e.get("type") or "").startswith("ergostat.")])
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)                          # (a message's template and the ids inside it: derived fields)
    extra = {}
    if msgs:
        for e in evs:
            d = {k: v for k, v in tp.derive(flat.flatten(e), msgs).items() if "~tpl" in k}
            if d:
                extra[e.get("id")] = d
    oc = ob.extract(evs, extra)
    drafts = ob.drafts(evs, oc)
    # what no identifier names (records), and kinds that are only a label their events carry (a host, a few of them,
    # each in many events, no lifecycle): the key search's, which finds keys of several fields (a job named by its
    # region, cluster and sequence together); its drafts in place of these
    weak = {i for i, d in drafts.items() if not d["_lifecycle"] and (
        "records, not objects" in str(d["why"] or "") or
        (d["why"] is None and d["events"] >= LABEL_EVENTS * max(1, d["items"]) * max(1, len(d["families"]))))}
    fams = {(f[0], f[1]) for i in weak for f in drafts[i]["families"]}
    if fams:
        got = search(p, path, front="infer", only=fams)
        better = {i: d for i, d in got["found"].items() if d["why"] is None and len(d.get("key") or []) >= 1
                  and {tuple(f) for f in d["families"]} <= fams}
        if better:
            taken = {tuple(f) for d in better.values() for f in d["families"]}
            for i in list(drafts):                    # (and any kind with no lifecycle whose families it takes)
                fs = {tuple(f) for f in drafts[i]["families"]}
                if i in weak and fs & taken or not drafts[i]["_lifecycle"] and fs and fs <= taken:
                    drafts.pop(i)
            drafts.update({i: {**d, "_lifecycle": True, "_keypaths": {}} for i, d in better.items()})
    wrote = 0
    now_keys = {}
    for d in drafts.values():
        if not d["key"]:
            continue
        for fam, chosen in (d.get("_keypaths") or {}).items():
            k = hid(fam, chosen, d["name"])
            data = {"name": f"{chosen} in {fam}", "key": chosen, "fields": d["key"], "class": fam, "family": fam,
                    "groups": d["items"], "types": [fam], "rung": "program", "by": "key-finder",
                    "why": f"objects of {d['name']}: identifiers born in their own records, named by the others"}
            now_keys[k] = ("keyed", d["items"])
            old = kept.get(k)
            if old is None or old[0] != "keyed" or d["items"] >= GROW * max(1, old[1]):
                if old is None:
                    put(p, KEY, k, "proposed", {"name": data["name"], "class": fam, "family": fam})
                put(p, KEY, k, "keyed", data)
                wrote += 1
    out = {}
    for ident, d in drafts.items():
        out[ident] = {k: v for k, v in d.items() if not k.startswith("_")}
    with st.opened(p, path) as c:
        st.set_meta(c, "keys", now_keys)
        st.set_meta(c, "drafts", out)
        st.set_meta(c, "objects", ob.report(oc))
        for f in due:
            c.execute("update fam set searched = n where fam = ?", (f,))
        c.execute("update fam set searched = n where searched = 0 and n >= ?", (st.FAMILY_MIN,))
    return {"classes": len(oc["types"]) + len(oc["entities"]), "keys": wrote, "drafts": len(out),
            "seconds": time.perf_counter() - t0, "result": None, "context": None}


def draft_of(pj: dict, n: int, evs: list[dict], rows: list[dict], pres: dict, allc: list, vc) -> tuple[str, dict]:
    """One inferred materialization (a part of one, ``split``) drafted: its id and its draft (its variants, key, families,
    the events it targets, ...; or why it is no candidate)."""
    from ...numbers.projinfer import draft as dr
    from ...numbers.projinfer import infer as inf
    target = {evs[i]["id"] for ix in pj["_item_rows"].values() for i in ix
              if not pj["classes"].get(inf.cls_of_row[i], {}).get("reading")}
    life = [c for c, v in pj["classes"].items() if not v["reading"]]
    why = None
    named = sum(1 for k in pj["_item_rows"] if vc.get(k[0], 0) >= 2) / max(1, len(pj["_item_rows"]))
    if not life:
        why = "readings: a metric series (its events recur at a steady interval), not objects with a lifecycle"
    elif pj["items"] < 2:
        why = "one object only: its key is a constant of these events, not an object's identity"
    elif measured(pj, rows):
        why = ("readings: its events carry measurements (most of their values numbers) and nothing that changes "
               "state: a metric series, not objects with a lifecycle")
    elif pj["items"] >= 20 and pj["items"] >= 0.95 * max(1, len(target)) and named < 0.5:
        why = "one event each, named nowhere else: records, not objects"
    d = None
    for v in ("full", "nostate", "main"):
        d = dr.candidate(pj, rows, pres, allc, v)
        if d is not None:
            break
    if d is None and why is None:
        why = "its key cannot be said in the expression language"
    ident = d["id"] if d else hid("p", n, sorted(pj["classes"]))
    name = d["name"] if d else "unkeyed"
    variants, state_path, ended, watch = {}, None, False, False
    for v in ("full", "kinds", "nostate", "main"):
        x = dr.candidate(pj, rows, pres, allc, v)
        if x is not None:
            variants[v] = x["yaml"]
            if v == "full":
                state_path = x.get("state_field")
                ended = bool(x.get("ended"))
                watch = bool(x.get("watch"))
    # (a candidate turned away keeps its families too: what it was turned away as is said of them, ``verdicts``)
    fams = [list(inf.FAM_ST.get(f, (None, f))) for f in (d["families"] if d else
                                                         sorted({inf.LABELS.get(c, (c, ()))[0] for c in pj["classes"]}))]
    return ident, {"id": ident, "name": name, "why": why, "variants": variants, "key": d["key"] if d else [],
                   "families": fams, "kinds": d["kinds"] if d else [], "states": d["states"] if d else [],
                   "fields": d["fields"] if d else [], "items": pj["items"], "events": len(target),
                   "state_path": state_path, "ended": ended, "watch": watch,
                   "target": sorted(target)[:5000], "classes": sorted(pj["classes"])[:20],
                   "group": pj["_group"],
                   "keys": sorted({str(k[0]) if inf.SEP2 in str(k[0]) else str(k[0]).split(inf.SEP, 1)[-1]
                                   for k in pj["_item_rows"]})[:3000],
                   "_of": pj["id"], "_links": pj.get("links") or [], "_paths": d.get("paths", {}) if d else {},
                   # (its classes by how their events are its: by its key, or as the other objects they name)
                   "_own": [c for c, x in (pj.get("classes") or {}).items() if x.get("via") != "reference"],
                   "_via": [c for c, x in (pj.get("classes") or {}).items() if x.get("via") == "reference"]}


def overlap_links(drafts: dict) -> None:
    """The events about objects of two kinds (step 4's overlap: an order, its courier and its vehicle), each an
    association made from those events (docs/proposals/associations.md section 4): a link on the draft whose own events
    they are (``_own``: by its key), to each draft they are also about (``_via``: as the objects they name), its kind
    of event the events' type (``relation: overlap``, ``from: TYPE``); drafted as a relation by draft.related."""
    from ...numbers.projinfer import infer as inf
    own = {c: ident for ident, d in drafts.items() if not d["why"] for c in d.get("_own") or ()}
    for ident, d in drafts.items():
        for c in d.get("_via") or ():
            mine = own.get(c)
            typ = (inf.FAM_ST.get((inf.LABELS.get(c) or (c,))[0]) or (None, None))[1]
            if not mine or mine == ident or not typ or d["why"]:
                continue
            ls = drafts[mine].setdefault("links", [])
            if not any(x["to"] == ident and x.get("from") == typ for x in ls):
                ls.append({"field": None, "path": None, "to": ident, "relation": "overlap", "from": typ,
                           "why": "its events are about the other's objects too"})


def measured(pj: dict, rows: list[dict]) -> bool:
    """A materialization whose events are measurements (the spike's improvement 4, as a live record shows it before any
    cadence can): most of their values numbers (a count, a CPU share, a latency), no word field changing within an
    object, and several events an object."""
    from ...numbers.projinfer import infer as inf
    keys = {k for v in pj["classes"].values() for k in v["key"]}
    sel = inf.spread(pj["_item_rows"].values(), 500)          # whole objects, spread over the sample
    ix = [i for v in sel for i in v]
    if not ix:
        return False
    share = []
    for i in ix:
        vals = [x for p_, x in rows[i].items() if p_ not in keys and p_.startswith("data.") and not p_.endswith("~last")]
        if vals:
            share.append(sum(1 for x in vals if (inf.numeric(x) or (isinstance(x, str) and inf.QTY_RE.match(x)))
                             and not isinstance(x, bool)) / len(vals))
    if not share or sum(share) / len(share) < (0.4 if len(ix) >= 2 * max(1, len(sel)) else 0.6):
        return False
    cs = pj.get("class_states") or {}
    kinds = sum(1 for v in pj["classes"].values() if not v["reading"])
    if kinds >= 2 and cs.get("moved", 0) >= 0.5 and (cs.get("finished") or kinds >= 3):
        return False                     # its objects move through its kinds of event, to an end or through three or
                                         # more of them (an account opened, frozen, closed, its transfers): a lifecycle
    return not pj.get("state_field")


def split(pj: dict, rows: list[dict]) -> list[dict]:
    """One inferred materialization, or its families of event types apart where they are other objects named by one id (the
    spike's improvement 3: a CI run and the rollout named by its run). Families are kept together as steps of one
    lifecycle (flag.created, then flag.done, whatever fields each carries): a family is put apart only when it is a
    1:N relation (its events name several objects of their own a key: an id of theirs, recurring, more than one a
    key) or has a multi-event lifecycle of its own (several events a key, a word changing state among them). How alike
    their fields are never decides (2026-12-02: created and done events share few fields, and were cut apart by it),
    nor what their types are called."""
    from ...numbers.projinfer import infer as inf
    by: dict[str, list[str]] = {}
    for c, v in pj["classes"].items():
        if not v["reading"] and v.get("via") != "reference":    # (the kinds naming its objects beside their own: its)
            by.setdefault(inf.LABELS.get(c, (c,))[0], []).append(c)
    if len(by) < 2:
        return [pj]
    keys = {k for v in pj["classes"].values() for k in v["key"]}
    rows_of, size = {}, {}
    for fam, cs in by.items():
        cset = set(cs)
        rows_of[fam] = {k: [i for i in v if inf.cls_of_row[i] in cset] for k, v in pj["_item_rows"].items()}
        rows_of[fam] = {k: v for k, v in rows_of[fam].items() if v}
        size[fam] = sum(len(v) for v in rows_of[fam].values())
    main = max(size, key=size.get)
    # a family keyed by the key of several fields its main family is keyed by, found over both together by the order
    # of their events (keys.py), is a step of the same objects' lives: never put apart
    comp = {tuple(pj["classes"][c]["key"]) for c in by[main] if (pj["classes"][c].get("refined") or {}).get("composite")}
    same = {f for f in by if comp and all((pj["classes"][c].get("refined") or {}).get("composite")
                                          and tuple(pj["classes"][c]["key"]) in comp for c in by[f])}
    apart = [f for f in by if f != main and f not in same and size[f] >= LEAST
             and (relation(rows_of[f], rows, keys) or own_lifecycle(rows_of[f], rows, keys))]
    if not apart:
        return [pj]
    out = []
    for group in [[f for f in by if f not in apart], *[[f] for f in apart]]:
        cset = {c for f in group for c in by[f]} | ({c for c, v in pj["classes"].items()
                                                     if v["reading"] or v.get("via") == "reference"}
                                                    if main in group else set())
        items = {k: [i for i in v if inf.cls_of_row[i] in cset] for k, v in pj["_item_rows"].items()}
        items = {k: v for k, v in items.items() if v}
        out.append({**pj, "classes": {c: v for c, v in pj["classes"].items() if c in cset}, "_item_rows": items,
                    "items": len(items)})
    return out


def own_lifecycle(items: dict, rows: list[dict], keys: set) -> bool:
    """Several events a key, and a word among their fields changing within most keys that have several, as a state
    does: each value, once left, not coming back (a field that changes at random, a host each event, is no state)."""
    multi = [v for v in items.values() if len(v) >= 2]
    if not items or sum(len(v) for v in items.values()) < 1.5 * len(items) or not multi:
        return False
    from ...numbers.projinfer import infer as inf
    paths = {p_ for v in inf.spread(multi, 50) for i in v for p_, x in rows[i].items()
             if p_.startswith("data.") and p_ not in keys and isinstance(x, str) and inf.token_like(x)}
    for p_ in paths:
        moved = [v for v in multi if len({str(rows[i].get(p_)) for i in v}) > 1]
        if len(moved) >= 0.5 * len(multi) and \
                sum(inf.runs_no_return([str(rows[i].get(p_)) for i in sorted(v)]) for v in moved) >= 0.7 * len(moved):
            return True
    return False


def relation(items: dict, rows: list[dict], keys: set) -> bool:
    """A 1:N relation: the family's events name objects of their own, by a field (not the key) whose values recur and
    take more than one value a key, on average half again as many as the keys."""
    from collections import Counter

    from ...numbers.projinfer import infer as inf
    n = len(items)
    if n < 3:
        return False
    for p_ in {p_ for v in inf.spread(items.values(), 50) for i in v for p_ in rows[i] if p_.startswith("data.")
               and p_ not in keys and "[" not in p_ and not p_.endswith("~last")}:
        vals = Counter(str(inf.scalar(rows[i].get(p_))) for v in items.values() for i in v if rows[i].get(p_) is not None)
        if not vals or not all(inf.keyable(x) for x in list(vals)[:100]) or all(inf.NUM_RE.match(x) for x in vals):
            continue
        per = sum(len({str(rows[i].get(p_)) for i in v}) for v in items.values()) / n
        if per >= 1.5 and sum(1 for k in vals.values() if k >= 2) >= 0.5 * len(vals) and len(vals) >= 1.5 * n:
            return True
    return False


def inherit(evs: list[dict]) -> list[dict]:
    """An event with no item and nothing id-shaped of its own takes its object from the event that caused it
    (``causedby``), when that is in the sample: its ``item`` is the cause's."""
    by = {e.get("id"): e for e in evs}
    out = []
    for e in evs:
        if not e.get("item") and e.get("causedby") in by:
            cause = by[e["causedby"]]
            if cause.get("item"):
                e = {**e, "item": cause["item"]}
        out.append(e)
    return out


def keys_text(keys) -> set | None:
    """A candidate's object keys (``keys``: its search's, a key of several fields its values joined by the inference's
    separators) as a materialization's ``keys_of`` says them (``a/b``); None when it has none."""
    from ...numbers.projinfer import infer as inf
    if not keys:
        return None
    return {"/".join(x.split(inf.SEP, 1)[-1] for x in str(k).split(inf.SEP2)) for k in keys}


def names_one(k, e: dict, keys: set | None) -> bool:
    """Whether materialization ``k`` takes event ``e`` with a key naming one of ``keys`` (any key when None): one event
    may be about several objects, each its own materialization's (an assignment's order, courier and vehicle), so a
    materialization taking it names the candidate's objects only when its keys are theirs."""
    got = k.reads(e) and k.keys_of(e)
    if not got or keys is None:
        return bool(got)
    return any(x in keys or x.split("/", 1)[0] in keys for x in got)


def takers(spec, evs: list[dict], families: list, keys=None) -> dict:
    """The model's own materializations that take (read, with a key naming the candidate's objects, ``keys``) most of the
    candidate's sampled events of one of its families: each with the families it takes."""
    from ...numbers.projinfer import infer as inf
    keys = keys_text(keys)
    out: dict = {}
    for s_, t in families:
        mine = inf.spread([e for e in evs if e.get("source") == s_ and e.get("type") == t], 300)
        if not mine:
            continue
        for name, k in (spec.items or {}).items():
            if name.startswith("ergostat.") or getattr(k, "where", None) is None:
                continue
            n = 0
            for e in mine:
                try:
                    n += names_one(k, e, keys)
                except Exception:                    # noqa: BLE001
                    continue
            if n >= 0.5 * len(mine):
                out.setdefault(name, set()).add((s_, t))
    return out


def widening(spec, evs: list[dict], x: dict) -> dict | None:
    """A candidate that takes what materializations of the model take, and more of one lifecycle (their families all its
    own, and it more than any one of them): ``{keep, remove}``, the materialization it is written over (the one of its
    name, else the one taking most) and the others it supersedes. None when it widens none."""
    fams = {tuple(f) for f in x.get("families") or []}
    got = takers(spec, evs, list(fams), x.get("keys"))
    if not got or any(not v <= fams for v in got.values()) or max(len(v) for v in got.values()) >= len(fams):
        return None
    keep = x["name"] if x["name"] in got else max(got, key=lambda n: (len(got[n]), n))
    return {"keep": keep, "remove": sorted(n for n in got if n != keep)}


def widened(p, spec, x: dict, w: dict, ids: list[str]) -> dict:
    """The change that writes the widened materialization over the one it keeps and takes the others away: one edit,
    stamped inferred, citing the unexplained groups it takes (``widens`` lets the judge pass it on what it keeps
    explained, when none is unexplained)."""
    from ...numbers import display
    from ...numbers import yamledit as ye
    from ...numbers.structural import PENDING
    from ...spec import trying
    name, body = trying.body_of(w["keep"], x["yaml"])
    said = f"# inferred: {PENDING} (widened by modelling2's programs: {', '.join(['the kinds of event of ' + n for n in w['remove']] or ['more kinds of event'])})\n"
    edit, _, _ = trying.placed(p, spec, w["keep"], said + body)
    edits = [edit]
    for n in w["remove"]:
        f, at = display._materialization_line(spec, n)
        edits.append(ye.remove_entry(f, at))
    files: dict = {}
    for e in edits:
        files.setdefault(e.file, []).append(e)
    merged = [ye.merge(es).as_dict() for es in files.values()]
    says = (f"materialization {w['keep']} widened to every kind of event of its objects' lifecycle"
            + (f", superseding {', '.join(w['remove'])}" if w["remove"] else "")
            + f": validated on {x.get('events')} sampled events, fitness {x.get('fitness')}, no violation")
    return {"kind": "structure", "parts": [f"items.{w['keep']}", *(f"items.{n}" for n in w["remove"])],
            "title": f"materialization {w['keep']} widened" + (f" (superseding {', '.join(w['remove'])})" if w["remove"] else ""),
            "edit": {"files": merged}, "drafted": {w["keep"]: said + body}, "confidence": 0.7,
            "widens": {"keep": w["keep"], "remove": w["remove"]},
            "reasons": [{"says": says, "evidence": f"request:{i}"} for i in ids] or [{"says": says, "evidence": "none"}]}


def _model_overlap(p, spec, evs: list[dict], target: set, own=None, keys=None, only: set | None = None) -> str | None:
    """A materialization of the model that already takes half the candidate's events with a key naming its objects
    (``keys``: the candidate's; any key when None): its name. ``own``: a name (or a set of them) never counted;
    ``only``: these alone looked at."""
    from ...numbers.projinfer import infer as inf
    keys = keys_text(keys)
    own = own if isinstance(own, set) else {own}
    mine = inf.spread([e for e in evs if e["id"] in target], 2000)
    if not mine:
        return None
    for name, k in (spec.items or {}).items():
        if name.startswith("ergostat.") or getattr(k, "where", None) is None or name in own or \
                (only is not None and name not in only):
            continue
        n = 0
        for e in mine:
            try:
                if names_one(k, e, keys):
                    n += 1
            except Exception:                        # noqa: BLE001 - an event a query cannot read is not taken
                continue
        if n >= 0.5 * len(mine):
            return name
    return None


def in_shadow(spec, cands: dict) -> dict:
    """The model's materializations drafted again in shadow (``reinfer``: drifting, no repair found; or keying too small a
    share of what it reads, ``thin``): ``{name: candidate}``. A draft taking their events is no duplicate of them but
    their redraft, from the larger record they have now (a new version beside, the old retired once it is verified)."""
    return {x["name"]: x for x in cands.values() if x["state"] == "drifting" and x.get("reinfer")
            and x["name"] in (spec.items or {})}


def _keyed(x: dict) -> str:
    f = (x.get("drift") or {}).get("fitness")
    return f"{f:.0%}" if isinstance(f, int | float) else "too few"


def _dup_of(why) -> str | None:
    m = re.match(r"duplicates materialization (\S+?):", str(why or ""))
    return m.group(1) if m else None


def candidates(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 candidates")
    regrow_arg(ap)
    regrown(ap.parse_args(argv))
    drain()
    p = project()
    got = draft_candidates(p)
    note(f"candidates: {got['new']} new, {got['changed']} changed, {got['rejected']} rejected")
    return 0


def draft_candidates(p, path=None) -> dict:
    st = _store()
    spec = p.model.spec
    out = {"new": 0, "changed": 0, "rejected": 0}
    with st.opened(p, path) as c:
        drafts = st.meta(c, "drafts", {})
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    names = {x["name"] for x in cands.values()}
    shadow = in_shadow(spec, cands)
    from ...numbers.projinfer import draft as dr
    for ident, d in drafts.items():
        old = cands.get(ident)
        if old and old["state"] == "drifting" and not old.get("reinfer"):
            continue                                       # the healer has it: the cheapest repair first
        if old and old["state"] in ("written", "validated") and not (
                REDRAFT and old["state"] == "validated" and not old.get("change") and old.get("classes") is not None
                and not set(old["classes"]) & set(d["classes"])):
            continue                                       # the writer and the drift checker have it (one validated,
            #                                                not yet proposed, whose draft now holds none of its kinds of
            #                                                event: another object drafted under its family and key, is
            #                                                drafted again)
        # its links to the kinds of object the model holds already, as relations (to one drafted beside it: said on the
        # candidate only, until that one is written)
        links = [{**x, "to": cands[x["to"]]["name"] if x["to"] in cands else x["to"]} for x in d.get("links") or []]
        written = [x for x, y in zip(links, d.get("links") or []) if (cands.get(y["to"]) or {}).get("state") == "written"
                   and x["to"] in (spec.items or {})]
        d = {**d, "variants": {v: dr.related(t, written) for v, t in d["variants"].items()}}
        if old and old.get("variants") == d["variants"] and old.get("why") == d["why"] and \
                old["state"] != "retired" and (d["events"] < GROW * max(1, old.get("events") or 0) or old["state"] != "rejected") \
                and not (old["state"] == "rejected" and _dup_of(old.get("why")) in shadow):
            continue                                       # nothing new since it was drafted (or a quarter more; or the
            #                                                materialization it duplicated is drafted again in shadow now)
        other = REDRAFT and bool(old and old["state"] not in ("written", "drifting") and not old.get("change")
                     and not old.get("was_written") and old.get("classes") is not None and not set(old["classes"]) & set(d["classes"]))
        redraft = None
        if shadow and d["why"] is None and not (old and old["state"] in ("written", "drifting")):
            redraft = _model_overlap(p, spec, evs, set(d["target"]), None, d.get("keys"), only=set(shadow))
        name = old["name"] if old and not other and not redraft else d["name"]   # (another object under its id, or a
        if not old or (other or redraft) and name != old["name"]:              # drifting one's redraft: as drafted)
            names.discard(old["name"] if old else None)
            base, i = name, 2
            while name in names or name in (spec.items or {}):
                name, i = f"{base}-{i}", i + 1
            names.add(name)
        why = d["why"] or (f"too little evidence yet: {d['events']} of its events sampled (it needs {LEAST})"
                           if d["events"] < LEAST else None)
        if why is None:
            dup = _model_overlap(p, spec, evs, set(d["target"]),
                                 {old["name"] if old and old.get("was_written") else None, redraft} | set(shadow),
                                 d.get("keys"))
            if dup and old and dup == old["name"] and old.get("change"):
                continue                                   # its own, written: the writer marks it so
            if dup and not widening(spec, evs, {"name": name, "families": d["families"], "keys": d.get("keys")}):
                why = f"duplicates materialization {dup}: it takes {ident}'s events with a key already"
        if redraft and why is None:
            info_r = {"redrafts": redraft, "drift_item": shadow[redraft]["item"]}
        else:
            info_r = {}
        info = {"name": name, "key": d["key"], "event_types": [f"{s} {t}" for s, t in d["families"]],
                "states": d["states"], "fields": d["fields"], "items": d["items"], "events": d["events"],
                "kinds": d["kinds"], "drafted_by": "candidate-finder", "rung": "program", "why": why,
                **({"finished": d["finished"]} if d.get("finished") else {}),
                "links": [{k: x.get(k) for k in ("field", "to", "relation", "why", "from")} for x in links]}
        iid = old["item"] if old and old.get("item") else f"{name}-{ident[:6]}"
        if not old:
            put(p, CANDIDATE, iid, "suspected", info)
            if d["key"]:
                put(p, CANDIDATE, iid, "keyed", info)
            out["new"] += 1
        else:
            out["changed"] += 1
        state = "rejected" if why else "folded"
        if why:
            out["rejected"] += 1
        if not (old and old["state"] == state and old.get("why") == why):   # said once, not on every search
            put(p, CANDIDATE, iid, state, {**info, "yaml": next(iter(d["variants"].values()), None)})
        cands[ident] = {**info, "id": ident, "item": iid, "state": state, "variants": d["variants"],
                        "target": d["target"], "families": d["families"], "tries": 0,
                        "keys": d.get("keys") or [], "group": d.get("group"), "state_path": d.get("state_path"), "ended": d.get("ended"), "watch": d.get("watch"),
                        "classes": d.get("classes"), **info_r,
                        "was_written": bool(old and old.get("was_written")) and not info_r}
    for ident, x in cands.items():                          # what the newest search no longer finds: retired
        if ident not in drafts and x["state"] in ("suspected", "keyed", "folded", "rejected") or \
                ident not in drafts and x["state"] == "validated" and not x.get("change"):
            x["state"] = "retired"
            put(p, CANDIDATE, x["item"], "retired", {"why": "the newest search over the sample no longer finds it"})
            out["retired"] = out.get("retired", 0) + 1
    saved(p, path, cands, before)
    return out


def snapshot(cands: dict) -> dict:
    return {k: json.dumps(x, sort_keys=True, default=str) for k, x in cands.items()}


def saved(p, path, cands: dict, before: dict) -> None:
    """The candidates this step changed written back over the state as it is now: the steps run at once (each a block
    of its own), and one never writes back another's change it read before it was made."""
    st = _store()
    with st.opened(p, path) as c:
        cur = st.meta(c, "candidates", {})
        for k, x in cands.items():
            if before.get(k) != json.dumps(x, sort_keys=True, default=str):
                cur[k] = x
        st.set_meta(c, "candidates", cur)


# ---- quality, writing, drift


def _validate_one(p, x: dict, evs: list[dict], fitness: float) -> tuple[str, dict]:
    """The candidate's variants (full; its states its kinds of event; without states; its main kind of event alone)
    each folded over the sample's events of its families and scored on held-out time (``draft.held_out``): of those that
    compile, take ``fitness`` of its events with a key with no violation and keep the constraints (``broken``), the one
    of fewest bits (its prior and its held-out code) is validated, with its posterior against the others and against
    the same events left unexplained (``confidence``; rejected when that null wins only under ``NULL``)."""
    from ...numbers.projinfer import draft as dr
    from ...numbers.projinfer import score as sc
    from ...spec import trying
    target = set(x["target"])
    mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
    tried, texts, flat_of = {}, {}, {}
    for v, text in x["variants"].items():
        if text in texts.values():
            continue                                  # (a variant the same as one before it: not two alternatives)
        after, _, errors = trying.compiled(p, x["name"], text)
        if errors or after is None or x["name"] not in after.items:
            got = {"variant": v, "fitness": 0.0, "violations": None, "errors": [e["message"] for e in errors][:3]}
        else:
            got = {"variant": v, **dr.validate(after.items[x["name"]], mine, target,
                                               x.get("state_path") if v == "full" else None, held=True,
                                               flat_of=flat_of)}
        tried[v], texts[v] = got, text
    ok = {v: g for v, g in tried.items() if g["violations"] == 0 and g["fitness"] >= fitness}
    kept = {v: g for v, g in ok.items() if broken(g["score"]) is None}
    lengths = {v: g["score"]["prior"] + g["score"]["bits"] for v, g in kept.items() if g["score"]["events"]}
    if kept and not lengths:                          # (too few events after the fit to score: the first that passed)
        v = next(iter(kept))
        return "validated", {**kept[v], "yaml": texts[v], "confidence": None}
    if lengths:
        order = list(lengths)                         # (full, kinds, nostate, main: an equal score keeps the fuller)
        v = min(order, key=lambda k: (round(lengths[k], 6), order.index(k)))
        # (a state field its own lifecycle ends, equal within a bit an object held out, no more than the code of one
        #  yes-or-no about each object, the noise of the held-out sample: kept. aws-sim's pods, their phase as their
        #  state and DELETED their end, 0.6 bits over 65 pods behind their own kinds of event as their states)
        if x.get("ended") and "full" in lengths and v != "full" and \
                lengths["full"] <= lengths[v] + max(1, kept["full"]["score"].get("objects") or 0) * TIE_BITS:
            v = "full"
        # (a watch of objects' lifecycle, its end said from its verbs before any object has ended (infer.watch_of):
        #  kept whenever it holds, since no sample before the first end can show what the end is worth)
        if x.get("watch") and "full" in lengths and v != "full":
            v = "full"
        lengths[None] = next(iter(kept.values()))["score"]["raw"]     # (the null: its events left unexplained)
        post = sc.posterior(lengths)
        if NULL and lengths[None] < lengths[v]:
            v = None
        ob = sc.objectness((kept[v]["score"] or {}).get("evidence"), kept[v]["score"].get("saved")) \
            if v is not None else None
        if v is not None and REJECT is not None and ob is not None and ob["confidence"] < REJECT:
            return "rejected", {**kept[v], "objectness": ob, "confidence": ob["confidence"],
                                "why": f"its objects are not objects beyond chance: confidence {ob['confidence']:.2f} "
                                       f"({ob['bits']:+.1f} bits; " + ", ".join(
                                           f"{k} {b:+.1f}" for k, b in ob["parts"].items() if abs(b) >= 0.5) + ")"}
        if v is not None:
            return "validated", {**kept[v], "yaml": texts[v],
                                 "confidence": ob["confidence"] if ob is not None else round(post[v], 4),
                                 "objectness": ob, "posterior": {str(k): round(q, 4) for k, q in post.items()}}
        best = min(kept.values(), key=lambda g: g["score"]["prior"] + g["score"]["bits"])
        return "rejected", {**best, "why": f"it predicts its events no better than leaving them unexplained (held out: "
                                           f"{best['score']['per_event']} bits an event, "
                                           f"{-best['score']['saved']:+.2f} over raw)"}
    if ok:
        best = min(ok.values(), key=lambda g: g["score"]["prior"] + g["score"]["bits"])
        return "rejected", {**best, "why": broken(best["score"])}
    best = None
    for got in tried.values():
        if best is None or (got["violations"] is not None and (best["violations"] is None or
                                                               (got["violations"], -got["fitness"]) < (best["violations"], -best["fitness"]))):
            best = got
    return "rejected", best or {}


TIE_BITS = 1.0               # a state field its lifecycle ends, within this many bits an object held out: kept
TOLERANCE = 0.5              # the share of held-out objects breaking a constraint that breaks the candidate
REJECT = None                # a candidate whose object-ness confidence (score.objectness) is under this rejected (off:
                             # measured at 0.5, 2026-12-02, it turned away couriers, true kinds living as long as the
                             # record with no bounded life: tuning -2 and -9 kinds)
NULL = False                 # a candidate predicting its events no better than leaving them unexplained rejected (off:
                             # measured, it turned away true kinds whose events carry little beyond their ids, accounts)


def broken(s: dict) -> str | None:
    """The hard constraints on held-out time: objects born where none starts (away from the read's edge: one object
    cut in two), born twice (two merged), moved out of a finished state, or an attribute changed within one (merged):
    broken when ``TOLERANCE`` of the objects scored or more do it, three at least (a guard against the noise of a few
    objects: a sample's held-out objects are often few, and the fit's start and finished states are read from it)."""
    c = s.get("constraints") or {}
    n = max(1, s.get("objects") or 0)
    bad = {k: v for k, v in c.items() if v >= max(3, TOLERANCE * n)}
    if not bad:
        return None
    return "breaks " + ", ".join(f"{k} ({v} of {n} objects held out)" for k, v in bad.items())


def validate(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 validate")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--most", type=int, default=6)
    a = ap.parse_args(argv)
    batch = (given().get("inputs") or {}).get("stock.validate-batch")   # the setting candidates-checked's adapt: steps
    most = max(1, int(round(batch))) if isinstance(batch, int | float) and batch == batch and batch > 0 else a.most
    p = project()
    got = validate_all(p, a.fitness, most)
    note(f"validate: {got['validated']} validated, {got['rejected']} rejected (a batch of at most {most})")
    return 0


def validate_all(p, fitness: float, most: int = 6, path=None) -> dict:
    st = _store()
    out = {"validated": 0, "rejected": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    todo = [x for x in cands.values() if x["state"] in ("folded",)][:most]
    for x in todo:
        state, got = _validate_one(p, x, evs, fitness)
        verdict(p, x, state, got, fitness)
        out[state] += 1
    settle(p, path, todo, cands, out)
    return out


def verdict(p, x: dict, state: str, got: dict, fitness: float, extra: dict | None = None) -> None:
    """The validator's verdict on one candidate kept on it and said as its event (``extra``: more for the event)."""
    s = got.get("score") or {}
    x.update(state=state, fitness=got.get("fitness"), violations=got.get("violations"), yaml=got.get("yaml"),
             checked=time.time(), confidence=got.get("confidence"), score=s or None, variant=got.get("variant"),
             posterior=got.get("posterior"), objectness=got.get("objectness"))
    why = None if state == "validated" else got.get("why") or (
        f"fitness {got.get('fitness')} under {fitness}" if (got.get("violations") or 0) == 0 else
        f"{got.get('violations')} violations ({', '.join(f'{k} {v}' for k, v in (got.get('by') or {}).items() if v)})"
        if got.get("violations") is not None else "it does not compile: " + "; ".join(got.get("errors") or []))
    x["why"] = why
    put(p, CANDIDATE, x["item"], state, {"fitness": got.get("fitness"), "violations": got.get("violations"),
                                         "violations_by": got.get("by"), "variant": got.get("variant"),
                                         "objects": got.get("items"), "yaml": got.get("yaml"), "why": why,
                                         "confidence": got.get("confidence"),
                                         "objectness": got.get("objectness"),
                                         "bits_per_event": s.get("per_event"), "saved_per_event": s.get("saved"),
                                         "held_out": {k: s.get(k) for k in ("events", "objects", "constraints")}
                                         if s else None, **(extra or {})})


def settle(p, path, todo: list[dict], cands: dict, out: dict) -> None:
    """The cross-candidate check over the candidates just judged (``todo``), and they kept over the state as it is now."""
    st = _store()
    # the cross-candidate check: two validated candidates taking the same events with the same keys are one materialization
    # (``duplicate``): the one predicting its held-out events less well turned away
    for x in todo:
        if x["state"] != "validated":
            continue
        same = duplicate(x, cands.values())
        if same is not None:
            x.update(state="rejected", why=f"it is candidate {same['name']} again: {same['_overlap']:.0%} of the fewer's "
                                           f"events taken by both with the same keys, and it predicts them less well")
            put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["validated"] -= 1
            out["rejected"] += 1
    with st.opened(p, path) as c:
        cur = st.meta(c, "candidates", {})
        for x in todo:
            cur[x["id"]] = x
        st.set_meta(c, "candidates", cur)


def write(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 write")
    ap.parse_args(argv)
    drain()
    p = project()
    got = write_all(p)
    note(f"write: {got['proposed']} proposed, {got['written']} written, {got['rejected']} rejected")
    return 0


def write_all(p, path=None) -> dict:
    import os

    from ...numbers import improve as im
    from ...numbers import proposals as pr
    from ...numbers import requests as rq
    from ...numbers import unexplained as ux
    st = _store()
    spec = p.model.spec
    out = {"proposed": 0, "written": 0, "rejected": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    changes = pr.stored(p) if any(x.get("change") for x in cands.values()) else {}
    shadow = in_shadow(spec, cands)
    reqs = None
    ready: list = []
    folds = None
    for x in cands.values():
        if x["state"] != "validated":
            continue
        if x.get("change") and x["change"] not in changes:   # batched with other small changes to its materialization
            folds = pr.changes(p) if folds is None else folds
            nxt = pr.batched_into(p, x["change"], folds)
            if nxt:
                x["change"] = nxt
        ch = changes.get(x["change"]) or {} if x.get("change") else {}
        if x.get("change") and ch.get("state") in ("failed", "superseded", "inconclusive") and int(x.get("batch") or 1) > 1:
            # a change of several that failed: when the judge named the materializations that failed it, the rest are made
            # one change again at once, without them, and those tried alone; else each tried alone, now
            blamed = _blamed(ch)
            if blamed and x["name"] not in blamed:
                x.update(change=None, alone=False, batch=None)
            else:
                x.update(change=None, alone=True, batch=None, blamed=bool(blamed))
        if x.get("change"):                                   # proposed: follow its change
            s = ch.get("state")
            if s in ("accepted", "verified"):
                x["state"] = "written"
                x["written_key"], x["reinfer"] = x.get("key"), None
                if x.get("breaking_of"):                      # a new version beside the old: the old removed once
                    superseded(p, path, x["breaking_of"], x["name"], x["change"])   # this one is verified (cleanup)
                put(p, CANDIDATE, x["item"], "written", {"change": pr.item_of(x["change"]), "why": None})
                out["written"] += 1
            elif s in ("failed", "refused", "superseded", "inconclusive", "dismissed", "rejected", "regressed"):
                why = (ch.get("verdict") or {}).get("why") or ch.get("why") or s
                x.update(state="rejected", why=f"its change was {s}: {why}"[:400], change=None)
                put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
                out["rejected"] += 1
            continue
        w = widening(spec, evs, x)
        if w is not None:
            if reqs is None:
                ux.sync(p, spec)
                reqs = [r for r in rq.stored(p).values() if r.get("source") == ux.SOURCE
                        and r.get("state") in ("open", "held", "proposed")]
            fams = {(s_, t) for s_, t in x["families"]}
            ids = [r["id"] for r in reqs if ((r.get("group") or {}).get("source"), (r.get("group") or {}).get("type")) in fams]
            try:
                raw = widened(p, spec, x, w, ids)
                got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "candidate-writer", raw,
                                run=os.environ.get("ERGOSTAT_RUN") or None)
            except Exception as e:                   # noqa: BLE001 - one that cannot be made is said, the rest go on
                got = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}"}
            if got["status"] == "not-proposed":
                x.update(state="rejected", why=f"its widening of {w['keep']} not proposed: {got['why']}"[:400])
                put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
                out["rejected"] += 1
                continue
            x.update(change=got["id"], batch=1, name=w["keep"], was_written=True)
            put(p, CANDIDATE, x["item"], "validated", {"change": pr.item_of(got["id"]), "widens": w,
                                                       "why": f"widens {w['keep']}" + (f", superseding {', '.join(w['remove'])}" if w["remove"] else "")})
            out["proposed"] += 1
            continue
        mine = x["name"] if x.get("was_written") else None    # drifting: drafted again, in place of its own
        if x.get("redrafts") and x["redrafts"] not in shadow:
            x.update(state="rejected", why=f"the materialization it drafts again, {x['redrafts']}, is not drifting now")
            put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["rejected"] += 1
            continue
        dup = _model_overlap(p, spec, evs, set(x["target"]), {mine, x.get("redrafts")} | set(shadow), x.get("keys"))
        if dup or (x["name"] in (spec.items or {}) and not mine):
            x.update(state="rejected", why=f"duplicates materialization {dup or x['name']} of the model")
            put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["rejected"] += 1
            continue
        if reqs is None:
            ux.sync(p, spec)
            reqs = [r for r in rq.stored(p).values() if r.get("source") == ux.SOURCE
                    and r.get("state") in ("open", "held", "proposed")]
        fams = {(s, t) for s, t in x["families"]}
        mine = [r["id"] for r in reqs if ((r.get("group") or {}).get("source"), (r.get("group") or {}).get("type")) in fams]
        if x.get("redrafts"):                              # a drifting materialization drafted again from the larger record:
            x["breaking_of"], x["alone"] = x["redrafts"], True   # a new version beside it, cited by its drift (its
            ready.append((x, []))                              # events are explained: by the one it replaces)
            continue
        if not mine:
            x.update(state="rejected", why="none of its events is unexplained now: another materialization takes them")
            put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["rejected"] += 1
            continue
        same = alike(x, cands.values())
        if same is not None:                               # one object's ids under two candidates: never two materializations
            x.update(state="rejected", why=f"its objects are candidate {same['name']}'s: {same['_overlap']:.0%} of the "
                                           f"fewer's key values are both's (one materialization, not two)")
            put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["rejected"] += 1
            continue
        if x.get("reinfer") and x.get("written_key") is not None and x.get("key") != x["written_key"] \
                and not x.get("breaking_of"):
            # drafted again in shadow after healing found no repair, with another key: breaking, a new version beside
            x["breaking_of"], x["name"] = x["name"], _version(spec, x["name"])
        if not x.get("alone") and any(y is not x and y.get("blamed") and y.get("yaml") == x.get("yaml")
                                      for y in cands.values()):
            x["alone"] = True                             # drafted again as it was when it failed a change of several
        ready.append((x, mine))
    together = [r for r in ready if not r[0].get("alone")]
    groups = ([together] if len(together) > 1 else [[r] for r in together]) + [[r] for r in ready if r[0].get("alone")]
    by = os.environ.get("ERGOSTAT_BLOCK") or "candidate-writer"
    for group in groups:
        if len(group) == 1:
            x, mine = group[0]
            raw = ux.proposal_of(p, spec, {"name": x["name"], "yaml": x["yaml"], "requests": mine,
                                           "title": f"materialization {x['name']} inferred from the record",
                                           "says": f"a materialization {x['name']} inferred by modelling2's programs (no "
                                                   f"AI): fitness {x.get('fitness')} on {x.get('events')} sampled "
                                                   f"events, no violation", "confidence": 0.7})
            if x.get("redrafts"):
                was = shadow[x["redrafts"]]
                why = (f"{x['redrafts']} drafted again from the larger record ({x.get('events')} sampled events, "
                       f"fitness {x.get('fitness')}): it keys {_keyed(was)} of the events it reads")
                put(p, CANDIDATE, x["drift_item"], "drifting", {"why": why[:500], "materialization": x["redrafts"],
                                                                "version": x["name"]})
                raw["reasons"] = [{"says": why, "evidence": f"drift:{CANDIDATE}/{x['drift_item']}"}]
                raw["parts"] = [f"items.{x['name']}"]
            if x.get("breaking_of"):
                deps = dependents(spec, x["breaking_of"])
                own = declared(spec, deps)
                owner = (f"{', '.join(own[:5])} read{'s' if len(own) == 1 else ''} {x['breaking_of']}'s shape" if own else
                         None if _accept_all(spec) else "a breaking change waits for the owner")
                raw["heals"] = {"what": "re-inferred", "kind": "breaking", "materialization": x["breaking_of"],
                                "version": x["name"], "dependents": deps, "why": "no additive repair restored it",
                                **({"owner": owner} if owner else {})}
        else:
            raw = several(p, [g[0] for g in group], sorted({i for g in group for i in g[1]}))
        got = im.submit(p, by, raw, run=os.environ.get("ERGOSTAT_RUN") or None)
        for x, _ in group:
            waiting = re.search(r"the same change is (?:waiting|passed|testing|checked|accepted)[^:]*: ergostat\.model-change/(\w+)",
                                str(got.get("why") or ""))
            if got["status"] == "not-proposed" and waiting:  # proposed already (by the writer's block, or this pass):
                got = {"status": "proposed", "id": waiting.group(1)}   # followed, never turned away
            if got["status"] == "not-proposed":
                if len(group) > 1:                          # tried alone next time
                    x["alone"] = True
                    continue
                x.update(state="rejected", why=f"not proposed: {got['why']}"[:400])
                put(p, CANDIDATE, x["item"], "rejected", {"why": x["why"]})
                out["rejected"] += 1
                continue
            x["change"], x["batch"] = got["id"], len(group)
            put(p, CANDIDATE, x["item"], "validated", {"change": pr.item_of(got["id"]), "why": "with the judge"})
            out["proposed"] += 1
    saved(p, path, cands, before)
    return out


DECIDED = ("accepted", "verified", "failed", "refused", "superseded", "inconclusive", "dismissed", "rejected", "regressed")


def to_write(p, path=None) -> int:
    """The validated candidates the writer has something to do for (``write_all``'s work, counted, nothing changed):
    one not proposed yet, or one whose change the judge has decided (written, or turned away). One whose change waits
    for the judge (held out ten minutes, folded in shadow) is the judge's, not the writer's: counting it would start the
    writer every minute to find nothing to do."""
    from ...numbers import proposals as pr
    st = _store()
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
    vs = [x for x in cands.values() if x.get("state") == "validated"]
    if not any(x.get("change") for x in vs):
        return len(vs)
    changes = pr.stored(p)
    folds = None
    n = 0
    for x in vs:
        cid = x.get("change")
        if cid and cid not in changes:                       # batched with other small changes: the one it joined
            folds = pr.changes(p) if folds is None else folds
            cid = pr.batched_into(p, cid, folds) or cid
        if not cid or (changes.get(cid) or {}).get("state") in DECIDED:
            n += 1
    return n


def to_write_cmd(argv: list[str]) -> int:
    """The sensor of candidates-to-write (``to_write``): no flags."""
    if argv:
        raise SystemExit(f"modelling2 to-write: no flags (given {' '.join(argv)})")
    print(to_write(project()))
    return 0


def _blamed(ch: dict) -> set | None:
    """The materializations a failed change of several was turned away for, when the judge's reasons are each one
    materialization's own (a field none of its events gives, keys it loses: unexplained.judged); None when they are not
    (it explains none of what it targets, it adds a finding of check's) or it was not judged."""
    v = ch.get("verdict") or {}
    ev = v.get("evidence") or {} if isinstance(v, dict) else {}
    if ch.get("state") != "failed" or not ev.get("local") or not ev.get("blamed"):
        return None
    return set(ev["blamed"])


def alike(x: dict, cands) -> dict | None:
    """Another candidate, written or validated, whose key values are mostly this one's (half of the fewer's, five at
    least), and not its sibling from one search's split (a CI run and its rollout share ids on purpose): the larger
    is kept, so this one is turned away only when the other holds as many objects or more."""
    mine = set(x.get("keys") or [])
    if len(mine) < 5:
        return None
    for y in cands:
        if y is x or y["state"] not in ("validated", "written") or y.get("id") == x.get("id"):
            continue
        if y.get("group") is not None and y.get("group") == x.get("group"):
            continue
        theirs = set(y.get("keys") or [])
        if len(theirs) < 5:
            continue
        both = len(mine & theirs) / min(len(mine), len(theirs))
        if both >= 0.5 and (len(theirs) > len(mine) or (len(theirs) == len(mine) and y["state"] == "written")):
            return {**y, "_overlap": both}
    return None


def duplicate(x: dict, cands) -> dict | None:
    """Another candidate, validated or written, that takes most of the same events (half of the fewer's) with mostly
    the same key values (half of the fewer's), and predicts its held-out events as well or better (more bits saved an
    event; a written one always): this one is the same materialization again. Two candidates naming one id but taking
    other events (a CI run and the rollout named by it) are two kinds of object, never duplicates."""
    mine, ev = set(x.get("keys") or []), set(x.get("target") or [])
    if not mine or not ev:
        return None
    for y in cands:
        if y is x or y["state"] not in ("validated", "written") or y.get("id") == x.get("id"):
            continue
        theirs, tev = set(y.get("keys") or []), set(y.get("target") or [])
        if not theirs or not tev:
            continue
        both = len(ev & tev) / min(len(ev), len(tev))
        if both < 0.5 or len(mine & theirs) < 0.5 * min(len(mine), len(theirs)):
            continue
        a, b = (x.get("score") or {}).get("saved"), (y.get("score") or {}).get("saved")
        if y["state"] == "written" or (a is not None and b is not None and (b, len(tev)) >= (a, len(ev))) or \
                ((a is None or b is None) and len(tev) >= len(ev)):
            return {**y, "_overlap": both}
    return None


def several(p, xs: list[dict], ids: list[str]) -> dict:
    """Several validated candidates as one change to the materializations: each added at the end of ``materializations:`` in
    the main file, stamped inferred (invariant 11), citing every unexplained group they take; judged as one (each
    materialization reviewed as the workbench reviews it), written as one, the model reloaded once."""
    from pathlib import Path

    from ...numbers import yamledit as ye
    from ...numbers.structural import PENDING
    from ...spec import trying
    said = f"# inferred: {PENDING} (drafted by modelling2's programs for events no materialization took)"
    entries, drafted = [], {}
    for x in xs:
        name, body = trying.body_of(x["name"], x["yaml"])
        lines = [x_.rstrip() for x_ in body.strip("\n").splitlines()]
        entries.append([f"  {name}:", f"    {said}", *(("    " + y) if y else "" for y in lines)])
        drafted[name] = said + "\n" + body
    edit = ye.add_entries(Path(p.model.path), "materializations", entries)
    names = ", ".join(x["name"] for x in xs)
    return {"kind": "structure", "parts": [], "title": f"{len(xs)} materializations inferred from the record ({names})"[:200],
            "edit": {"files": [edit.as_dict()]}, "drafted": drafted, "confidence": 0.7,
            "reasons": [{"says": f"materializations {names} inferred by modelling2's programs (no AI), each validated on its "
                                 f"sampled events with no violation", "evidence": f"request:{i}"} for i in ids]}


def drift(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 drift")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--by-goal", action="store_true",
                    help="the modelling2 template's healer: its drift decided by goal materializations-hold (heal_by_goal)")
    a = ap.parse_args(argv)
    if a.by_goal:
        p = project()
        got = heal_by_goal(p, goals=given().get("goals") or {})
        got["cleanup"] = cleanup_all(p)                   # then the cleanup, as drift_all's (paced by the sample)
        note(f"drift: {got['marked']} marked drifting, {got['drifting']} drifting, {got['back']} back at their level, "
             f"{got['proposed']} repairs proposed, {got['healed']} healed; cleanup {got['cleanup']}")
        return 0
    drain()
    p = project()
    got = drift_all(p, a.fitness)
    note(f"drift: {got['checked']} checked, {got['drifting']} drifting, {got['violations']} violations")
    return 0


def drift_all(p, fitness: float, path=None) -> dict:
    """Each written candidate held against the newest sample, as the model has it now (its violations, the sensor of
    no-drift), then healed (``heal_all``): re-scored on the newest window, watched for a change, repaired."""
    from ...numbers.projinfer import draft as dr
    st = _store()
    spec = p.model.spec
    out = {"checked": 0, "drifting": 0, "violations": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    for x in cands.values():
        if x["state"] not in ("written", "drifting") or x["name"] not in (spec.items or {}):
            continue
        mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
        got = dr.validate(spec.items[x["name"]], mine, {e["id"] for e in mine})
        out["checked"] += 1
        out["violations"] += got["violations"]
        x["drift"] = got
    saved(p, path, cands, before)
    got = heal_all(p, path)
    out["drifting"] = got["drifting"]
    out["healing"] = got
    out["cleanup"] = cleanup_all(p, path)
    with st.opened(p, path) as c:
        st.set_meta(c, "violations", out["violations"])
    return out


WINDOW_LEAST = 50            # new sampled events a healing window needs (fewer: it waits for more)
REINFER = 2                  # windows drifting with no repair before the materialization is drafted again (in shadow)


def dependents(spec, name: str) -> list[str]:
    """What reads materialization ``name``'s shape: the stocks, flows and auxiliaries counting its items, the goals on them,
    and the dashboards and pages naming it (and its own dashboards). A breaking change of it waits for the owner while
    any does."""
    out = []
    parts = []
    for kind, table in (("stock", spec.stocks), ("flow", spec.flows), ("auxiliary", spec.auxiliaries)):
        for n, x in (table or {}).items():
            if any(s.items and s.items.get("kind") == name for s in x.sensors.values()):
                parts.append(f"{kind}.{n}")
                out.append(f"{kind}.{n}")
    for g, x in (spec.goals or {}).items():
        if any(str(r) in parts or str(r).endswith(tuple("." + q.split(".", 1)[1] for q in parts))
               for r in [getattr(x, "of", None)] if r is not None):
            out.append(f"goal.{g}")
    for what, table in (("dashboard", getattr(spec, "dashboards", None) or {}),
                        ("page", getattr(spec, "pages", None) or {})):
        for n, d in table.items():
            if re.search(rf"\b{re.escape(name)}\b", repr(d)):
                out.append(f"{what}.{n}")
    k = (spec.items or {}).get(name)
    if k is not None and getattr(k, "dashboards", None):
        out.append(f"materialization.{name}.dashboards")
    return out


def declared(spec, deps: list[str]) -> list[str]:
    """Of a materialization's dependents, those the owner declared: a stock, flow or goal modelling inferred on it (marked
    ``inferred:``) is modelling's own, drafted again on the new version, never a reason to wait for the owner. A
    dashboard or a page is the owner's."""
    from ...numbers import exercised as ex
    tables = {"stock": spec.stocks, "flow": spec.flows, "auxiliary": spec.auxiliaries, "goal": spec.goals}
    out = []
    for d in deps:
        kind, _, name = d.partition(".")
        x = (tables.get(kind) or {}).get(name)
        if x is None or not ex.inferred(x):
            out.append(d)
    return out


def _version(spec, name: str) -> str:
    base = re.sub(r"-v\d+$", "", name)
    n = 2
    while f"{base}-v{n}" in (spec.items or {}):
        n += 1
    return f"{base}-v{n}"


def _heal_change(p, spec, x: dict, r: dict, accept_all: bool) -> dict:
    """The repair as a change to the materializations, through the judge: an additive one written over the materialization in
    place (``widens`` it: judged on what it keeps explained); a breaking one a new version beside it, the old kept (and
    retired later), waiting for the owner unless ``accept: all`` and nothing reads the old shape."""
    from ...numbers.structural import PENDING
    from ...spec import trying
    name = x["name"]
    if r["kind"] == "additive":
        said = f"# inferred: {PENDING} (healed by modelling2's programs: {r['what']})\n"
        edit, _, _ = trying.placed(p, spec, name, said + r["text"])
        says = (f"materialization {name} does not read a kind of event of its objects, however rare: {r['why']}"
                if r.get("evidence") else
                f"materialization {name} drifted on the newest events (its score {r['before']} -> {r['after']} with this "
                f"repair): {r['why']}")
        return {"kind": "structure", "parts": [f"items.{name}"],
                "title": f"materialization {name} healed ({r['what']})"[:200],
                "edit": {"files": [edit.as_dict()]}, "drafted": {name: said + r["text"]}, "confidence": 0.7,
                "widens": {"keep": name, "remove": []},
                "heals": {"what": r["what"], "kind": "additive", "materialization": name, "why": r["why"][:400]},
                "reasons": [{"says": says[:600], "evidence": f"drift:{CANDIDATE}/{x['item']}"}]}
    new = _version(spec, name)
    deps = dependents(spec, name)
    own = declared(spec, deps)
    said = (f"# inferred: {PENDING} (a new version of {name} by modelling2's programs: {r['what']}; {name} retired "
            f"later)\n")
    edit, _, _ = trying.placed(p, spec, new, said + r["text"])
    owner = (f"{', '.join(own[:5])} read{'s' if len(own) == 1 else ''} {name}'s shape" if own else
             None if accept_all else "a breaking change waits for the owner")
    return {"kind": "structure", "parts": [f"items.{new}"],
            "title": f"materialization {new}: a new version of {name} ({r['what']})"[:200],
            "edit": {"files": [edit.as_dict()]}, "drafted": {new: said + r["text"]}, "confidence": 0.6,
            "widens": {"keep": new, "remove": []},
            "heals": {"what": r["what"], "kind": "breaking", "materialization": name, "version": new,
                      "why": r["why"][:400], "dependents": deps, **({"owner": owner} if owner else {})},
            "reasons": [{"says": f"materialization {name} drifted on the newest events and no additive repair restores it "
                                 f"(score {r['before']} -> {r['after']} as {new}): {r['why']}"[:600],
                         "evidence": f"drift:{CANDIDATE}/{x['item']}"}]}


def heal_all(p, path=None) -> dict:
    """Self-healing (projinfer/heal.py): each written materialization re-scored on the newest window of the sample (the
    events sampled since its last window), its score watched (a CUSUM, with hysteresis), and, drifting, the cheapest
    compatible repair proposed through the judge: additive (a new kind of event, a renamed field, a new state) in
    place; breaking (a key whose format changed) as a new version beside it. Each healing recorded on the candidate
    (``healed``: what and why) when its change is written. Drifting with no repair for ``REINFER`` windows: drafted
    again in shadow (``reinfer``)."""
    from ...numbers import proposals as pr
    from ...numbers.projinfer import heal as hl
    from ...spec import trying
    st = _store()
    spec = p.model.spec
    out = {"windows": 0, "drifting": 0, "proposed": 0, "healed": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        mems = st.meta(c, "heal", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    changes = pr.stored(p) if any((x.get("healing") or {}).get("change") for x in cands.values()) else {}
    accept_all = _accept_all(spec)
    for x in cands.values():
        if x["state"] not in ("written", "drifting") or x["name"] not in (spec.items or {}):
            continue
        name = x["name"]
        mem = mems.setdefault(x["id"], {})
        if _follow(p, x, mem, changes, out, path):
            continue
        text = x.get("yaml")
        if not text:
            continue

        def comp(t, name=name):
            after, _, errors = trying.compiled(p, name, t)
            return None if errors or after is None else after.items.get(name)
        if "ref" not in mem:                                  # its reference: the sample as it was when written
            hl.begin(mem, text, spec.items[name], evs)
            mem["seq"] = max((int(e.get("seq") or 0) for e in evs), default=0)
            continue
        _kin_begun(mem, spec.items[name], evs)
        win = [e for e in evs if int(e.get("seq") or 0) > int(mem.get("seq") or 0)]
        if len(win) < WINDOW_LEAST:
            continue
        mem["t"] = t = int(mem.get("t", 0)) + 1
        mem["seq"] = max(int(e.get("seq") or 0) for e in win)
        got = hl.step(mem, text, comp, win, t)
        out["windows"] += 1
        h = got["health"] or {}
        if got["event"] == "drift":
            x["state"] = "drifting"
            put(p, CANDIDATE, x["item"], "drifting", {"why": "its score fell on the newest events (a change found: "
                                                             f"CUSUM {mem['watch']['cusum']:.2f})",
                                                      "score": h.get("score"), "parts": h.get("parts"),
                                                      "materialization": name})
        elif got["event"] == "healed" and x["state"] == "drifting":
            x["state"] = "written"
            put(p, CANDIDATE, x["item"], "written", {"why": "back at its level on the newest events"})
        if x["state"] == "drifting":
            out["drifting"] += 1
        r = got["repair"]
        if r is None:
            if x["state"] == "drifting" and t - int(mem["watch"].get("since") or t) >= REINFER:
                x["reinfer"] = x["was_written"] = True        # no repair: drafted again in shadow
            _rare(p, spec, x, mem, accept_all, out)
            continue
        _propose(p, spec, x, r, accept_all, out)
    saved(p, path, cands, before)
    with st.opened(p, path) as c:
        st.set_meta(c, "heal", mems)
    return out


def _follow(p, x: dict, mem: dict, changes: dict, out: dict, path=None) -> bool:
    """A repair of ``x`` with the judge followed (True: it has one, nothing else to do this pass): written (healed:
    additive, kept in place and its watch told; breaking, this one retired beside its new version), or turned away."""
    from ...numbers import proposals as pr
    from ...numbers.projinfer import heal as hl
    hg = x.get("healing") or {}
    if hg.get("change") and hg["change"] not in changes:   # batched with other small changes to it
        nxt = pr.batched_into(p, hg["change"])
        if nxt:
            hg["change"] = nxt
    if not hg.get("change"):
        return False
    s = (changes.get(hg["change"]) or {}).get("state")      # a repair with the judge: followed
    if s is None:                                     # (superseded, the model moved before it was written: not in
        s = (pr.changes(p).get(hg["change"]) or (None, None))[0]   # the queue, as if never made: made again)
    if s in ("accepted", "verified"):
        put(p, CANDIDATE, x["item"], "healed", {"what": hg["what"], "kind": hg["kind"], "why": hg["why"],
                                                "change": pr.item_of(hg["change"]),
                                                "version": hg.get("version"), "score": [hg.get("before"),
                                                                                        hg.get("after")]})
        if hg["kind"] == "additive":
            x["yaml"] = hg["text"]
            for fam in hg.get("families") or []:      # (the families it reads now are the candidate's)
                if list(fam) not in [list(f) for f in x.get("families") or []]:
                    x["families"] = [*(x.get("families") or []), list(fam)]
            hl.adopt(mem, int(mem.get("t", 0)), hg, hg["text"], lambda t: None, [])
            x["state"] = "written"
            put(p, CANDIDATE, x["item"], "written", {"why": f"healed: {hg['what']}"})
        else:                                         # its new version written beside it: this one retired
            x["state"] = "retired"
            if hg.get("version"):                     # (removed once its new version is verified: cleanup)
                superseded(p, path, x["name"], hg["version"], hg["change"])
            put(p, CANDIDATE, x["item"], "retired", {"why": f"superseded by its new version "
                                                            f"{hg.get('version')} ({hg['what']})"})
        x["healing"] = None
        out["healed"] += 1
    elif s in ("failed", "refused", "superseded", "inconclusive", "dismissed", "rejected", "regressed"):
        x["healing"] = {**hg, "change": None, "refused": s}
        if s == "superseded" and x.get("kin_tried"):     # (not turned away on its merits: a rare kind proposed again)
            x["kin_tried"] = {k: v for k, v in x["kin_tried"].items()
                              if k.split("\x1f", 1) not in [[str(a), str(b)] for a, b in hg.get("families") or []]}
    return True


def _propose(p, spec, x: dict, r: dict, accept_all: bool, out: dict) -> None:
    """A repair found for drifting ``x`` (or a rare kind for written ``x``, ``_rare``) proposed through the judge
    (``_heal_change``), and kept on it as its healing."""
    import os

    from ...numbers import improve as im
    from ...numbers import proposals as pr
    from ...numbers.projinfer import heal as hl
    name = x["name"]
    if r.get("evidence"):                             # (a rare kind turned away: not again until its evidence grows)
        x["kin_tried"] = hl.kin_tried(dict(x.get("kin_tried") or {}), r)
    try:
        raw = _heal_change(p, spec, x, r, accept_all)
        put(p, CANDIDATE, x["item"], "drifting", {"why": f"a repair found: {r['what']} ({r['kind']}): {r['why']}"[:500],
                                                  "materialization": name, "version": raw["heals"].get("version"),
                                                  "score": [r["before"], r["after"]]})
        got_ = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "drift-checker", raw,
                         run=os.environ.get("ERGOSTAT_RUN") or None)
    except Exception as e:                                # noqa: BLE001 - one that cannot be made is said
        got_ = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}"}
    if got_["status"] == "not-proposed":
        note(f"heal: {name}: {r['what']} not proposed: {got_['why']}")
        return
    x["healing"] = {"change": got_["id"], "what": r["what"], "kind": r["kind"], "why": r["why"][:400],
                    "families": r.get("families"),
                    "text": r["text"] if r["kind"] == "additive" else None, "norm": r.get("norm"),
                    "version": raw["heals"].get("version"), "before": r["before"], "after": r["after"],
                    "owner": raw["heals"].get("owner")}
    put(p, CANDIDATE, x["item"], "drifting", {"why": f"a repair proposed: {r['what']} ({r['kind']})",
                                              "change": pr.item_of(got_["id"]), "repair": r["why"][:400],
                                              "materialization": name, "version": raw["heals"].get("version"),
                                              "for_owner": raw["heals"].get("owner")})
    out["proposed"] += 1


def _kin_begun(mem: dict, kind, evs: list[dict]) -> None:
    """A healer's memory from before rare kinds were looked for (heal.kin_see): its evidence read from the sample up to
    its last window, once."""
    from ...numbers.projinfer import heal as hl
    if "ref" in mem and "kin" not in mem:
        hl.kin_see(mem, kind, [e for e in evs if int(e.get("seq") or 0) <= int(mem.get("seq") or 0)])


def _rare(p, spec, x: dict, mem: dict, accept_all: bool, out: dict) -> bool:
    """A rare kind of event of written ``x``'s objects (``heal.rare_kind``: key evidence across windows, beyond
    chance), proposed through the judge with no drift needed: True when one was."""
    from ...numbers.projinfer import heal as hl
    from ...spec import trying
    text = x.get("yaml")
    if not text or not mem.get("kin") or (x.get("healing") or {}).get("change"):
        return False
    r = hl.rare_kind(hl.body_of(text), mem, x.get("kin_tried"))
    if r is None:
        return False
    after, _, errors = trying.compiled(p, x["name"], r["text"])
    if errors or after is None or after.items.get(x["name"]) is None:
        x["kin_tried"] = hl.kin_tried(dict(x.get("kin_tried") or {}), r)   # (not said: not again until it grows)
        note(f"heal: {x['name']}: rare kinds {r['families']} do not compile: {errors}")
        return False
    score = (mem.get("last") or {}).get("score")
    _propose(p, spec, x, {**r, "before": score, "after": score}, accept_all, out)
    return True


def kin_count(mem: dict, x: dict) -> int:
    """The families of events naming written ``x``'s objects beyond chance that it does not read (a violation of its
    holding: goal no-drift, so the healer runs)."""
    from ...numbers.projinfer import heal as hl
    text = x.get("yaml")
    return len(hl.kin_found(mem, hl.body_of(text))) if text and mem.get("kin") else 0


# ---- the healing loop with its detection in the model (the modelling2 template: SPEC §12e2, *Healing*)

SCORED = "ergostat.heal.scored"      # one a pass of the health sensor that scored a window: the drift: goal's step
HOLD = "materializations-hold"            # the goal whose drift: section decides when the written materializations have drifted


def health(argv: list[str]) -> int:
    """The sensor of materialization-shortfall: each written materialization scored on its new window, its violations counted."""
    ap = argparse.ArgumentParser(prog="modelling2 health")
    ap.parse_args(argv)
    p = project()
    got = health_all(p)
    note(f"health: {got['checked']} checked, {got['windows']} windows scored, {got['violations']} violations; "
         f"the worst {got['shortfall']:+.3f} under its level")
    print(got["shortfall"])
    return 0


def health_all(p, path=None) -> dict:
    """Each written materialization held against the newest sample (its violations: the stock violations), and scored on
    the sample's events since its last window when there are ``WINDOW_LEAST`` or more (``heal.scored``: no detection
    here). ``shortfall``: how far the worst of them is under its level on its newest window (0 with none written).
    One ``ergostat.heal.scored`` event a pass that scored a window: goal materializations-hold's ``drift:`` steps its CUSUM
    once on it, so the clock reading the same window again never adds to the sum."""
    from ...numbers.projinfer import draft as dr
    from ...numbers.projinfer import heal as hl
    from ...spec import trying
    st = _store()
    spec = p.model.spec
    out = {"checked": 0, "violations": 0, "windows": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        mems = st.meta(c, "heal", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    scored, worst = {}, None
    for x in cands.values():
        if x["state"] not in ("written", "drifting") or x["name"] not in (spec.items or {}):
            continue
        name = x["name"]
        mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
        got = dr.validate(spec.items[name], mine, {e["id"] for e in mine})
        out["checked"] += 1
        out["violations"] += got["violations"]
        x["drift"] = got
        mem = mems.setdefault(x["id"], {})
        text = x.get("yaml")
        if text and not (x.get("healing") or {}).get("change"):    # (a repair with the judge: scored once written)

            def comp(t, name=name):
                after, _, errors = trying.compiled(p, name, t)
                return None if errors or after is None else after.items.get(name)
            if "ref" not in mem:                              # its reference: the sample as it was when written
                hl.begin(mem, text, spec.items[name], evs)
                mem["seq"] = max((int(e.get("seq") or 0) for e in evs), default=0)
            else:
                _kin_begun(mem, spec.items[name], evs)
                win = [e for e in evs if int(e.get("seq") or 0) > int(mem.get("seq") or 0)]
                if len(win) >= WINDOW_LEAST:
                    mem["t"] = t = int(mem.get("t", 0)) + 1
                    top = max(int(e.get("seq") or 0) for e in win)
                    mem["win"], mem["seq"] = [int(mem.get("seq") or 0), top], top
                    if hl.scored(mem, text, comp, win, t) is not None:
                        out["windows"] += 1
                        scored[name] = mem["last"]["score"]
        kc = kin_count(mem, x)
        out["violations"] += kc                                # (a kind of its objects' events it does not read)
        x["drift"] = {**got, "kinds_unread": kc}
        last = mem.get("last")
        if last and (worst is None or last["shortfall"] > worst):
            worst = last["shortfall"]
    saved(p, path, cands, before)
    with st.opened(p, path) as c:
        st.set_meta(c, "heal", mems)
        st.set_meta(c, "violations", out["violations"])
    out["shortfall"] = round(worst, 4) if worst is not None else 0.0
    if out["windows"] and p is not None:
        p.events.add(SCORED, source="ergostat", data={"windows": out["windows"], "scores": scored,
                                                       "shortfall": out["shortfall"]})
    return out


def heal_by_goal(p, path=None, goals: dict | None = None) -> dict:
    """The drift checker of the modelling2 template, acting while its gate is open (goal materializations-hold drifted, a
    materialization still drifting, or violations waiting): each written materialization whose newest window fell past the slack
    marked drifting, only while materializations-hold is off (its ``drift:`` CUSUM decided: ``goals``, from the block's
    input); each drifting one back to written after ``SETTLE`` windows at its level, else its cheapest repair proposed
    through the judge once a window (``heal.repair_of``), and drafted again in shadow after ``REINFER`` windows with
    none. The repairs with the judge are followed as ``heal_all`` follows them."""
    from ...numbers import proposals as pr
    from ...numbers.projinfer import heal as hl
    from ...spec import trying
    st = _store()
    spec = p.model.spec
    out = {"drifting": 0, "proposed": 0, "healed": 0, "marked": 0, "back": 0}
    drifted = ((goals or {}).get(HOLD) or {}).get("status") == "off"
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        mems = st.meta(c, "heal", {})
        evs = st.sample_events(c)
    before = snapshot(cands)
    changes = pr.stored(p) if any((x.get("healing") or {}).get("change") for x in cands.values()) else {}
    accept_all = _accept_all(spec)
    for x in cands.values():
        if x["state"] not in ("written", "drifting") or x["name"] not in (spec.items or {}):
            continue
        name = x["name"]
        mem = mems.setdefault(x["id"], {})
        if _follow(p, x, mem, changes, out, path):
            if x["state"] == "written" and mem.get("watch"):
                mem["watch"].update(mode="healthy", since=None)
            continue
        last, w, text = mem.get("last"), mem.get("watch"), x.get("yaml")
        if x["state"] == "written" and _rare(p, spec, x, mem, accept_all, out):
            continue                                          # (a rare kind of its objects' events: no drift needed)
        if not last or not w or not text:
            continue
        t = int(mem.get("t", 0))
        if x["state"] == "written":
            if not (drifted and last["shortfall"] > hl.SLACK):
                continue
            x["state"] = "drifting"
            w.update(mode="drifting", since=t, good=0)
            put(p, CANDIDATE, x["item"], "drifting", {"why": f"its score fell on the newest events: {last['score']} "
                                                             f"against its level {last['level']} (goal {HOLD} drifted: "
                                                             f"its CUSUM passed its threshold)",
                                                      "score": last["score"], "parts": last.get("parts"),
                                                      "materialization": name})
            out["marked"] += 1
        elif w.get("good", 0) >= hl.SETTLE:                   # back at its level for SETTLE windows: healthy again
            x["state"] = "written"
            w.update(mode="healthy", since=None, good=0)
            put(p, CANDIDATE, x["item"], "written", {"why": "back at its level on the newest events"})
            out["back"] += 1
            continue
        out["drifting"] += 1
        if mem.get("looked") == t:
            continue                                          # its newest window looked at already: wait for the next
        mem["looked"] = t
        lo, hi = mem.get("win") or [0, 0]
        win = [e for e in evs if lo < int(e.get("seq") or 0) <= hi]

        def comp(t_, name=name):
            after, _, errors = trying.compiled(p, name, t_)
            return None if errors or after is None else after.items.get(name)
        r = hl.repair_of(mem, text, comp, win, t)["repair"] if len(win) >= hl.LEAST else None
        if r is None:
            if t - int(w.get("since") or t) >= REINFER:
                x["reinfer"] = x["was_written"] = True        # no repair: drafted again in shadow
            continue
        _propose(p, spec, x, r, accept_all, out)
    saved(p, path, cands, before)
    with st.opened(p, path) as c:
        st.set_meta(c, "heal", mems)
    return out


# ---- cleanup: the written materializations held to fixed bars, retired for real, and similar pairs joined
# (numbers/projinfer/cleanup.py; SPEC §12e2, *Cleanup*)

CLEANUP_LOOK = 50            # new sampled events before the written materializations are looked at again
CLEANUP_EVERY = 300.0        # ... and seconds at least (each look folds every written materialization over the sample)
POOR_LOOKS = 3               # looks under a bar in a row before a cleanup is proposed
VERIFY_LOOKS = 3             # looks after a cleanup is written before it is verified (or reverted)
IDLE = 7 * 86400.0           # a materialization none of whose kinds of event came for this long (of record) is idle
COOL_LOOKS = 20              # looks before a materialization whose cleanup was turned away is tried again
CLEANUP_STALE_AGAIN = True   # a cleanup whose edit went stale while held out is looked for again at once
CLEANUP_NARROW = False       # a materialization's kinds naming other objects than its lifecycle's narrowed (cleanup.own_narrowed):
                             # off until a replay has shown it (round 13A: written and tested, not replayed)
CLEANUP_DUPLICATES = True    # a materialization holding another's objects again is removed (cleanup.duplicate)
MERGE_NARROWS = True         # a merge takes of the dropped materialization only what names the kept one's objects (cleanup.narrowed)
DAILY = 6                    # cleanup changes proposed a day, at most
WHAT = {"poor": "it explains nothing", "idle": "it takes no events", "superseded": "its new version holds",
        "merge": "one object in two materializations", "relation": "two objects sharing an id", "revert": "undone",
        "duplicate": "its objects held again", "narrow": "other objects in its first state"}


def inferred_materializations(spec) -> dict[str, str]:
    """Each materialization a model change wrote (stamped ``# inferred:``): its definition as written. A declared one is
    the owner's: never cleaned up."""
    from ...spec import trying
    out = {}
    for n, k in (spec.items or {}).items():
        if n.startswith("ergostat.") or getattr(k, "where", None) is None:
            continue
        try:
            t = trying.definition_text(spec, n)
        except Exception:                                   # noqa: BLE001 - one that cannot be read is left alone
            continue
        if t and "# inferred:" in t:
            out[n] = t
    return out


def readers(spec, name: str) -> list[str]:
    """Everything that reads materialization ``name`` (``dependents`` and the simulation's: sensors, goals, blocks taking
    its items, relations naming it, dashboards and pages)."""
    from ...numbers import projsim as ps
    return sorted(set(dependents(spec, name)) | {d["ref"] for d in ps.dependents(spec, name)})


def pending_readers(p, name: str) -> list[str]:
    """The changes not yet written (still at the judge or the pipeline) whose edit reads materialization ``name``: a loop
    modelling3 drafted on a materialization written for it (the pods' lives, for the pods per ReplicaSet), which a cleanup
    removing the materialization would leave with nothing to stand on (its change superseded, the materialization drafted
    again, removed again)."""
    from ...numbers import proposals as pr
    pat = re.compile(rf'"materialization":\s*"{re.escape(name)}"|\bitems\.{re.escape(name)}\b|'
                     rf'\bFROM {re.escape(name.replace("-", "_"))}\b')
    out = []
    try:
        got = pr.stored(p)
    except Exception:                                       # noqa: BLE001  (no change store: none pending)
        return out
    for y in got.values():
        if y.get("status") != "pending":
            continue
        if pat.search(json.dumps(y.get("edit"), default=str)):
            out.append(pr.item_of(y["id"]))
    return sorted(out)


def superseded(p, path, old: str, new: str, change: str) -> None:
    """A new version written beside ``old`` (the healer's breaking repair, or a re-inference): kept for the cleanup,
    which proposes removing ``old`` once ``new`` is verified."""
    st = _store()
    with st.opened(p, path) as c:
        got = st.meta(c, "superseded", {})
        got[old] = {"by": new, "change": change, "at": time.time()}
        st.set_meta(c, "superseded", got)


def _finding(p, what: str, names: list[str], says: str) -> str:
    """A cleanup found, as an event of ergostat's own the change cites (``cleanup:ID``, checked by improve's
    Evidence)."""
    fid = hid("cleanup", what, *names, time.time())
    p.events.add("ergostat.cleanup.found", source="ergostat",
                 data={"id": fid, "what": what, "materializations": names, "says": says[:800]})
    return fid


def _files(edits: list) -> list[dict]:
    from ...numbers import yamledit as ye
    files: dict = {}
    for e in edits:
        files.setdefault(e.file, []).append(e)
    return [ye.merge(es).as_dict() for es in files.values()]


def moved_parts(spec, old: str, new: str, deps: list[str]) -> tuple[list[str], str | None]:
    """Of what reads a superseded materialization ``old``, modelling's own parts on it (stocks, flows and auxiliaries
    counting its objects and the goals on them, each marked ``inferred:``) that go with it once its stocks have moved
    to ``new``: ``new`` has stocks of its own written (modelling3 drafts them again there), and nothing else reads the
    old's (no block, relation, dashboard, page or part the owner declared). ``([], why)`` when it cannot go yet."""
    if not deps:
        return [], None
    if declared(spec, deps):
        return [], None
    kinds = {d.partition(".")[0] for d in deps}
    if not kinds <= {"stock", "flow", "auxiliary", "goal"}:
        return [], None
    if not any(any(getattr(s, "items", None) and s.items.get("kind") == new for s in x.sensors.values())
               for x in (spec.stocks or {}).values()):
        return [], f"modelling's own parts read it, and {new} has no stocks of its own yet: they move first"
    refs = set(deps)

    def names(x) -> set:
        out = set()
        for v in (x if isinstance(x, list) else [x]):
            if hasattr(v, "kind") and hasattr(v, "name"):
                out.add(f"{v.kind}.{v.name}")
        return out
    for n, b in (spec.blocks or {}).items():
        said = set()
        for v in [*(b.inputs or {}).values(), *(b.outputs or {}).values()]:
            said |= names(v)
        said |= set(re.findall(r"\b(?:stock|flow|goal|auxiliary)\.[\w-]+", repr(b.params or {})))
        hit = sorted(said & refs)
        if hit:
            return [], f"block {n} reads {hit[0]}"
    for g, x in (spec.goals or {}).items():
        of = getattr(x, "of", None)
        ref = f"{getattr(of, 'kind', '')}.{getattr(of, 'name', '')}"
        if ref in refs and f"goal.{g}" not in refs:
            return [], f"goal {g} reads {ref}"
    for n, x in (spec.flows or {}).items():
        if f"flow.{n}" in refs:
            continue
        ends = {f"stock.{v}" for v in (x.source, x.target) if v} | names(list(x.driven_by or []))
        hit = sorted(ends & refs)
        if hit:
            return [], f"flow {n} reads {hit[0]}"
    return sorted(refs), None


def _part_line(spec, ref: str):
    from ...numbers import yamledit as ye
    kind, _, name = ref.partition(".")
    table = {"stock": spec.stocks, "flow": spec.flows, "auxiliary": spec.auxiliaries, "goal": spec.goals}[kind]
    x = table[name]
    ye.own(x.where, f"{kind} {name}")
    f = Path(x.where.file)
    return f, ye.name_line(f, x.where.line, name)


def _removal(p, spec, name: str, what: str, says: str, releases: str | None, also: list[str] | None = None) -> dict:
    from ...numbers import display
    from ...numbers import yamledit as ye
    f, at = display._materialization_line(spec, name)
    fid = _finding(p, what, [name], says)
    edits = [ye.remove_entry(f, at)] + [ye.remove_entry(*_part_line(spec, r)) for r in also or []]
    return {"kind": "structure", "parts": [f"items.{name}", *also] if also else [f"items.{name}"], "confidence": 0.6,
            "title": f"materialization {name} removed ({WHAT[what]})"[:200],
            "edit": {"files": _files(edits)},
            "cleanup": {"what": what, "materializations": [name], "removes": [name], "why": says[:600],
                        **({"releases": releases} if releases else {})},
            "reasons": [{"says": says[:600], "evidence": f"cleanup:{fid}"}]}


def _tried(p, spec, raw: dict, evs: list[dict]) -> tuple[bool, str]:
    """The change tried before it is proposed: the model it leaves compiled with no error, and the materialization
    simulation over the sample (``projsim``: the materializations as they are and as it leaves them, side by side), not
    failed. ``(ok, why)``."""
    from ...numbers import projsim as ps
    from ...numbers import trial as tr
    from ...numbers import yamledit as ye
    try:
        after = tr.spec_after(p, [ye.Edit.from_dict(d) for d in raw["edit"]["files"]])
    except Exception as e:                                  # noqa: BLE001 - one that cannot be made is said
        return False, f"it would not compile: {e}"
    ch = ps.materialization_change(spec, after)
    if ch is None:
        return False, "it changes no materialization"
    ev = ps.simulate(p, spec, after, float("inf"), time.time(), ch, events=evs)
    rel = (raw.get("cleanup") or {}).get("releases")
    if rel:
        ev["releases"] = rel
    v, why, _ = ps.verdict(ev, False)
    return v != "failed", why


def _merge_change(p, spec, keep: str, drop: str, body: dict, pair: dict, check: dict) -> dict:
    from ...numbers import display
    from ...numbers import yamledit as ye
    from ...numbers.projinfer import heal as hl
    from ...numbers.structural import PENDING
    from ...spec import trying
    says = (f"materializations {keep} and {drop} hold one object: {pair['why']}; merged, it breaks no more invariants "
            f"({check['merged']:g} events against {check['apart']:g} apart, of {check['events']})")
    fid = _finding(p, "merge", [keep, drop], says)
    said = f"# inferred: {PENDING} (merged by modelling2's programs: {drop} is the same object)\n"
    text = hl.dump(body)
    edit, _, _ = trying.placed(p, spec, keep, said + text)
    f, at = display._materialization_line(spec, drop)
    return {"kind": "structure", "parts": [f"items.{keep}", f"items.{drop}"], "confidence": 0.6,
            "title": f"materializations {keep} and {drop} merged into {keep}"[:200],
            "edit": {"files": _files([edit, ye.remove_entry(f, at)])},
            "cleanup": {"what": "merge", "materializations": [keep, drop], "keep": keep, "removes": [drop],
                        "why": says[:600], "text": text},
            "reasons": [{"says": says[:600], "evidence": f"cleanup:{fid}"}]}


def _narrow_change(p, spec, name: str, body: dict, says: str) -> dict:
    from ...numbers.projinfer import heal as hl
    from ...numbers.structural import PENDING
    from ...spec import trying
    fid = _finding(p, "narrow", [name], says)
    text = hl.dump(body)
    edit, _, _ = trying.placed(p, spec, name, f"# inferred: {PENDING} (narrowed by modelling2's programs)\n" + text)
    return {"kind": "structure", "parts": [f"items.{name}"], "confidence": 0.6,
            "title": f"materialization {name} narrowed to its own objects"[:200],
            "edit": {"files": _files([edit])},
            "cleanup": {"what": "narrow", "materializations": [name], "keep": name, "why": says[:600], "text": text},
            "reasons": [{"says": says[:600], "evidence": f"cleanup:{fid}"}]}


def _relation_change(p, spec, on: str, other: str, body: dict, pair: dict) -> dict:
    from ...numbers.projinfer import cleanup as cl
    from ...numbers.projinfer import heal as hl
    from ...numbers.structural import PENDING
    from ...spec import trying
    new, rel = cl.related(body, other, cl.cardinality({}, {}), PENDING)
    says = (f"materializations {on} and {other} are two kinds of object sharing an id: {pair['why']}; {on} names "
            f"{other}'s objects as {rel} (role: shares its id with, 1:1), never merged")
    fid = _finding(p, "relation", [on, other], says)
    text = hl.dump(new)
    said = f"# inferred: {PENDING} (a relation to {other} by modelling2's programs)\n"
    edit, _, _ = trying.placed(p, spec, on, said + text)
    return {"kind": "structure", "parts": [f"items.{on}"], "confidence": 0.6,
            "title": f"materialization {on} related to {other} ({rel}: the same id)"[:200],
            "edit": {"files": _files([edit])},
            "cleanup": {"what": "relation", "materializations": [on, other], "keep": on, "why": says[:600], "text": text,
                        "relation": rel},
            "reasons": [{"says": says[:600], "evidence": f"cleanup:{fid}"}]}


def _revert_change(p, x: dict, a: dict, why: str) -> dict | None:
    from ...numbers import verify as vf
    from ...numbers import yamledit as ye
    try:
        edits = vf.revert(x)
        ye.apply_together(edits)
    except ye.EditError as e:
        note(f"cleanup: {x.get('title')} cannot be undone ({e}): a later change rewrote its lines")
        return None
    says = f"{x.get('title')} regressed: {why}; undone (the record keeps every event)"
    fid = _finding(p, "revert", list(a["materializations"]), says)
    return {"kind": "structure", "parts": [f"items.{n}" for n in a["materializations"]], "confidence": 0.6,
            "title": f"undo: {x.get('title')}"[:200], "edit": {"files": [e.as_dict() for e in edits]},
            "cleanup": {"what": "revert", "materializations": list(a["materializations"]), "of": x["id"], "why": says[:600]},
            "reasons": [{"says": says[:600], "evidence": f"cleanup:{fid}"}]}


def _compiled_kind(p, name: str, body: dict):
    from ...numbers.projinfer import heal as hl
    from ...spec import trying
    after, _, errors = trying.compiled(p, name, hl.dump(body))
    return None if errors or after is None else after.items.get(name)


def cleanup_all(p, path=None) -> dict:
    """The cleanup of the written materializations (numbers/projinfer/cleanup.py), once the sample grew by
    ``CLEANUP_LOOK`` events: a cleanup written is verified (a merge or a relation whose materialization goes under a bar
    for ``POOR_LOOKS`` looks, or a removal whose kinds of event come back: its revert proposed); then, one change at
    a time and ``DAILY`` a day at most, the first of: a materialization superseded by its new version, verified
    (``VERIFY_LOOKS`` looks at the bars), and read by nothing: removed; one whose kinds of event came none for
    ``IDLE`` of record, read by nothing: removed; one under a bar for ``POOR_LOOKS`` looks: drafted again in shadow
    (its replacement), or, explaining nothing and read by nothing, removed; a similar pair: merged (one object: the
    blunt invariant check and the simulation passed) or related (two objects sharing an id). Each is tried before it
    is proposed (compiled, simulated over the sample), goes through the judge as any change (the whole-model dry
    run, the simulation on the record after it), and a materialization whose cleanup was turned away is left alone for
    ``COOL_LOOKS`` looks."""
    import os

    from ...numbers import improve as im
    from ...numbers import proposals as pr
    from ...numbers.projinfer import cleanup as cl
    from ...numbers.projinfer import heal as hl
    st = _store()
    spec = p.model.spec
    out = {"looked": False, "proposed": None, "written": 0, "turned": 0, "verified": 0, "found": []}
    with st.opened(p, path) as c:
        mem = st.meta(c, "cleanup", {}) or {}
        sup = st.meta(c, "superseded", {}) or {}
        cands = st.meta(c, "candidates", {})
        last = c.execute("select max(seq) from sample").fetchone()[0] or 0
        fams = dict(c.execute("select fam, n from fam").fetchall())
        span = st.span(c)
    before = snapshot(cands)
    for k in ("cool", "poor", "idle", "after", "made", "done", "said", "since"):
        mem.setdefault(k, [] if k in ("after", "made") else {})
    looks = int(mem.get("looks") or 0)
    by = os.environ.get("ERGOSTAT_BLOCK") or "drift-checker"
    changes = pr.stored(p) if mem.get("pending") or mem["after"] else {}
    by_name = {x["name"]: x for x in cands.values() if x["state"] in ("written", "drifting")}
    unheal: list[str] = []

    def submit(raw: dict, names: list[str]) -> bool:
        try:
            got = im.submit(p, by, raw, run=os.environ.get("ERGOSTAT_RUN") or None)
        except Exception as e:                              # noqa: BLE001 - one that cannot be made is said
            got = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}"}
        if got["status"] == "not-proposed":
            note(f"cleanup: {raw['title']} not proposed: {got['why']}")
            for n in names:
                mem["cool"][n] = looks + COOL_LOOKS
            out["turned"] += 1
            return False
        cu = raw["cleanup"]
        mem["pending"] = {"change": got["id"], "what": cu["what"], "materializations": cu["materializations"],
                          "keep": cu.get("keep"), "removes": cu.get("removes") or [], "text": cu.get("text"),
                          "title": raw["title"], "families": cu.get("families") or [], "of": cu.get("of")}
        mem["made"].append(time.time())
        out["proposed"] = {"id": got["id"], "title": raw["title"], "what": cu["what"]}
        note(f"cleanup: proposed {raw['title']}")
        return True

    def done() -> dict:
        saved(p, path, cands, before)
        with st.opened(p, path) as c:
            if unheal:
                hm = st.meta(c, "heal", {})
                for i in unheal:
                    hm.pop(i, None)
                st.set_meta(c, "heal", hm)
            st.set_meta(c, "cleanup", mem)
        return out

    # the change with the judge, followed
    pend = mem.get("pending")
    if pend:
        ch = changes.get(pend["change"])
        if ch is None:                                      # batched into another (never, for a cleanup), or gone
            nxt = pr.batched_into(p, pend["change"])
            ch = changes.get(nxt) if nxt else None
        s = (ch or {}).get("state")
        if s in ("accepted", "verified"):
            for n in pend["removes"]:
                x = by_name.get(n)
                if x is not None:
                    x["state"] = "retired"
                    put(p, CANDIDATE, x["item"], "retired", {"why": f"removed from the model: {pend['title']}"})
            if pend.get("keep") and pend.get("text") and by_name.get(pend["keep"]) is not None:
                x = by_name[pend["keep"]]
                x["yaml"] = pend["text"]
                unheal.append(x["id"])                       # (its healer's reference made again, on the new shape)
                put(p, CANDIDATE, x["item"], "written", {"why": f"cleanup written: {pend['title']}"})
            if pend["what"] != "revert":
                mem["after"].append({**pend, "looks": 0, "bad": 0,
                                     "n": sum(fams.get(f, 0) for f in pend.get("families") or [])})
            if pend["what"] == "superseded":
                mem["done"][pend["materializations"][0]] = pend["change"]
            out["written"] += 1
            mem["pending"] = None
        elif ch is None or s in ("failed", "refused", "superseded", "inconclusive", "dismissed", "rejected",
                                 "regressed"):
            why = ((ch or {}).get("verdict") or {}).get("why") or (ch or {}).get("why") or s or "gone"
            note(f"cleanup: {pend['title']} turned away ({s}): {str(why)[:300]}")
            if s not in (None, "superseded") or not CLEANUP_STALE_AGAIN:
                for n in pend["materializations"]:
                    mem["cool"][n] = looks + COOL_LOOKS
            # (one whose edit went stale while it was held out, another change having moved the lines it edits, or
            #  stocks drafted on it meanwhile, was not turned away on its merits: found again on the next look, with
            #  the parts on it now, never left for twenty)
            out["turned"] += 1
            mem["pending"] = None

    if last - int(mem.get("seq") or 0) < CLEANUP_LOOK or time.time() - float(mem.get("at") or 0.0) < CLEANUP_EVERY:
        return done()
    mem["seq"], mem["looks"], mem["at"] = last, looks + 1, time.time()
    looks += 1
    out["looked"] = True
    with st.opened(p, path) as c:
        evs = st.sample_events(c)
    now_rec = span[1] if span and span[1] else time.time()
    texts = inferred_materializations(spec)
    bodies = {n: hl.body_of(t) for n, t in texts.items()}
    folds = {n: cl.folded(spec.items[n], evs) for n in texts}
    healths = {n: cl.health(n, spec.items[n], evs, folds[n]) for n in texts}
    out["health"] = {n: {k: h.get(k) for k in ("read", "keyed_share", "breaks", "explained_share", "poor")}
                     for n, h in healths.items()}

    # a cleanup written, verified (or undone)
    for a in list(mem["after"]):
        a["looks"] += 1
        why = None
        if a["what"] in ("merge", "relation"):
            h = healths.get(a.get("keep") or "")
            if h is None:
                mem["after"].remove(a)                        # (taken away since, by the owner)
                continue
            a["bad"] = a["bad"] + 1 if h["poor"] else 0
            if a["bad"] >= POOR_LOOKS:
                why = f"{a['keep']} has been under a bar for {a['bad']} looks since: " + "; ".join(h["poor"])
        elif a["what"] == "idle":
            back = sum(fams.get(f, 0) for f in a.get("families") or []) - int(a.get("n") or 0)
            if back >= cl.LEAST_READ:
                why = f"its kinds of event came again ({back} events since it was removed)"
        if why:
            if mem.get("pending"):
                continue                                     # (one change at a time: next look)
            x = changes.get(a["change"]) or pr.stored(p).get(a["change"])
            raw = _revert_change(p, x, a, why) if x else None
            mem["after"].remove(a)
            if raw is not None:
                submit(raw, list(a["materializations"]))
            continue
        if a["looks"] >= VERIFY_LOOKS and not a["bad"] and a["what"] != "idle" or a["looks"] >= 4 * VERIFY_LOOKS:
            mem["after"].remove(a)
            p.events.add("ergostat.cleanup.verified", source="ergostat",
                         data={"change": a["change"], "title": a["title"], "looks": a["looks"]})
            out["verified"] += 1
    day = time.time() - 86400
    mem["made"] = [t for t in mem["made"] if t >= day]
    for n, h in healths.items():
        if h["enough"] and h["poor"]:
            mem["poor"][n] = int(mem["poor"].get(n) or 0) + 1
        else:
            mem["poor"].pop(n, None)
    if mem.get("pending") or len(mem["made"]) >= DAILY:
        return done()

    def cool(*names) -> bool:
        return any(int(mem["cool"].get(n) or 0) > looks for n in names)

    def found(what: str, names: list[str], says: str) -> None:
        k = f"{what}:{'+'.join(names)}"
        out["found"].append({"what": what, "materializations": names, "says": says})
        if mem["said"].get(k) != says:                      # said once, not every look
            mem["said"][k] = says
            note(f"cleanup: {what} {', '.join(names)}: {says}")

    from ...durations import human as dur

    # a materialization superseded by its new version, verified
    for old, s in sorted(sup.items()):
        new = s.get("by")
        if old not in texts or new not in (spec.items or {}) or mem["done"].get(old) or cool(old):
            continue
        st_ = (pr.stored(p).get(s.get("change")) or {}).get("state")
        hn = healths.get(new) or cl.health(new, spec.items[new], evs)
        settled = looks - int(mem["since"].setdefault(old, looks)) >= VERIFY_LOOKS
        if st_ not in ("accepted", "verified") or not (st_ == "verified" or (settled and hn["enough"] and not hn["poor"])):
            continue
        deps = readers(spec, old)
        own, why_kept = moved_parts(spec, old, new, deps)
        if deps and not own:
            found("superseded", [old], f"its new version {new} is verified, but {', '.join(deps[:4])} read it: "
                                       + (why_kept or "the owner moves them, then it can go"))
            continue
        says = (f"materialization {old} is superseded by its new version {new}, verified (" +
                ("by the prediction check" if st_ == "verified" else
                 f"it keys {cl._pct(hn.get('keyed_share') or 0)} of the {hn['read']} sampled events it reads, at the "
                 f"bars for {VERIFY_LOOKS} looks") + "), and nothing reads it" +
                (f" but modelling's own parts on it ({', '.join(own[:6])}), drafted again on {new}: removed with it"
                 if own else "") + ": removed (the record keeps every event)")
        raw = _removal(p, spec, old, "superseded", says, f"its new version {new} holds its objects", also=own)
        ok, why = _tried(p, spec, raw, evs)
        if not ok:
            found("superseded", [old], f"its removal fails the simulation: {why}")
            mem["cool"][old] = looks + COOL_LOOKS
            continue
        if submit(raw, [old]):
            return done()

    # a materialization whose kinds of event came none for IDLE of record
    for n in sorted(texts):
        f = folds[n]
        fs = sorted({cl.family(e) for e in f["read"]})
        if not fs:
            continue
        total = sum(fams.get(x, 0) for x in fs)
        rec = mem["idle"].get(n)
        if rec is None or rec.get("n") != total:
            newest = max(float(e.get("time") or 0.0) for e in f["read"])
            rec = mem["idle"][n] = {"n": total, "since": newest if rec is None else now_rec}
        if now_rec - float(rec["since"]) < IDLE or cool(n):
            continue
        quiet = dur(now_rec - float(rec["since"]))
        deps = readers(spec, n)
        if deps:
            found("idle", [n], f"none of its kinds of event came for {quiet}, but {', '.join(deps[:4])} read it")
            continue
        says = (f"materialization {n} takes no events: none of its kinds of event ({', '.join(fs[:3])}) came for {quiet} "
                f"of record (the bar: {dur(IDLE)}), and nothing reads it: removed (the record keeps every event; "
                f"it is restored if they come again)")
        raw = _removal(p, spec, n, "idle", says, f"none of its events came for {quiet}: its objects are history, "
                                                 f"the record keeps them")
        raw["cleanup"]["families"] = fs
        ok, why = _tried(p, spec, raw, evs)
        if not ok:
            found("idle", [n], f"its removal fails the simulation: {why}")
            mem["cool"][n] = looks + COOL_LOOKS
            continue
        if submit(raw, [n]):
            return done()

    # a materialization holding another's objects again (the pods keyed by their address, the running pods alone): removed,
    # with modelling's own parts on it once the other has stocks of its own (``moved_parts``)
    for x in sorted(texts) if CLEANUP_DUPLICATES else []:
        if cool(x) or not healths[x]["enough"]:
            continue
        for y in sorted(texts):
            if y == x or not healths[y]["enough"]:
                continue
            why = cl.duplicate({"name": x, "fold": folds[x]}, {"name": y, "fold": folds[y]})
            if why is None:
                continue
            deps = readers(spec, x)
            own, why_kept = moved_parts(spec, x, y, deps)
            waiting = pending_readers(p, x)
            if waiting:                              # (a change not yet written stands on it: kept while it is judged)
                found("duplicate", [x, y], f"{why}; but {', '.join(waiting[:4])}, not yet written, read it")
                break
            if deps and not own:
                found("duplicate", [x, y], f"{why}; but {', '.join(deps[:4])} read it" +
                      (f": {why_kept}" if why_kept else ""))
                break
            says = (f"materialization {x} holds {y}'s objects again: {why}" +
                    (f"; modelling's own parts on it ({', '.join(own[:6])}) go with it, {y} having stocks of its own"
                     if own else "") + ": removed (the record keeps every event)")
            raw = _removal(p, spec, x, "duplicate", says, f"{y} holds its objects", also=own)
            ok, why2 = _tried(p, spec, raw, evs)
            if not ok:
                found("duplicate", [x, y], f"its removal fails the simulation: {why2}")
                mem["cool"][x] = looks + COOL_LOOKS
                break
            if submit(raw, [x, y]):
                return done()
            break

    # a materialization whose kinds of event that set no state name other objects besides its lifecycle's (a pods
    # materialization's Events about its ReplicaSets and nodes, each entering its first state as a pod): narrowed
    for n in sorted(texts) if CLEANUP_NARROW else []:
        if cool(n) or not healths[n]["enough"]:
            continue
        got = cl.own_narrowed(bodies[n], folds[n])
        if got is None:
            continue
        body, said = got
        k2 = _compiled_kind(p, n, body)
        if k2 is None:
            found("narrow", [n], f"{'; '.join(said)}; but narrowed it does not compile")
            mem["cool"][n] = looks + COOL_LOOKS
            continue
        says = (f"materialization {n} takes events that name other objects besides its own lifecycle's, each of which "
                f"enters its first state as one of its objects: {'; '.join(said)}")
        raw = _narrow_change(p, spec, n, body, says)
        ok, why = _tried(p, spec, raw, evs)
        if not ok:
            found("narrow", [n], f"{says}; tried, it fails the simulation: {why}")
            mem["cool"][n] = looks + COOL_LOOKS
            continue
        if submit(raw, [n]):
            return done()

    # similar pairs
    names = sorted(texts)
    paired: set = set()
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if not (healths[a]["enough"] and healths[b]["enough"]):
                continue
            A = {"name": a, "body": bodies[a], "fold": folds[a]}
            B = {"name": b, "body": bodies[b], "fold": folds[b]}
            pair = cl.similar(A, B)
            if pair is None:
                continue
            if pair["same"]:
                paired |= {a, b}
            if cool(a, b):
                continue
            rels = [r.get("materialization") if isinstance(r, dict) else r
                    for x in (bodies[a], bodies[b]) for r in (x.get("relations") or {}).values()]
            if any(r in (a, b) or (isinstance(r, list) and set(r) & {a, b}) for r in rels):
                continue                                     # related already
            raw = None
            if pair["same"] and bodies[a].get("query") and bodies[b].get("query"):
                keep, drop = (a, b) if (len(folds[a]["items"]), b) >= (len(folds[b]["items"]), a) else (b, a)
                deps = readers(spec, drop)
                if deps:
                    found("merge", [keep, drop], f"{pair['why']}; but {', '.join(deps[:4])} read {drop}")
                    mem["cool"][drop] = looks + COOL_LOOKS
                    continue
                agree = pair["agree"] if keep == a else [(y, x, s) for x, y, s in pair["agree"]]
                taken, left, narrow = (cl.narrowed(folds[keep], bodies[drop], folds[drop]) if MERGE_NARROWS
                                       else (bodies[drop], set(), []))
                body = cl.merged(bodies[keep], taken, agree)
                if narrow:
                    pair = {**pair, "why": f"{pair['why']} ({'; '.join(narrow)})"}
                k2 = _compiled_kind(p, keep, body)
                if k2 is None:
                    found("merge", [keep, drop], f"{pair['why']}; the merged materialization does not compile")
                elif not any(isinstance(x, dict) for x in (taken.get("events") or {}).values()):
                    found("merge", [keep, drop], f"{pair['why']}; none of its kinds of event names the kept one's objects")
                else:
                    ev_m = [e for e in evs if e["id"] not in left]     # (what it leaves out is no part of the merge)
                    chk = cl.merge_check([(keep, spec.items[keep]), (drop, spec.items[drop])], k2, keep, ev_m)
                    if chk["ok"]:
                        raw = _merge_change(p, spec, keep, drop, body, pair, chk)
                    else:
                        found("merge", [keep, drop], f"{pair['why']}; but merged it breaks more invariants "
                                                     f"({chk['merged']:g} events against {chk['apart']:g} apart: "
                                                     f"{chk['parts']})")
                if raw is None and pair["families"]:
                    mem["cool"][a] = mem["cool"][b] = looks + COOL_LOOKS
                    continue
            if raw is None:
                on, other = (b, a) if cl.born_first(A, B) == "a" else (a, b)
                raw = _relation_change(p, spec, on, other, bodies[on], pair)
            ok, why = _tried(p, spec, raw, evs)
            if not ok:
                found(raw["cleanup"]["what"], [a, b], f"{pair['why']}; tried, it fails the simulation: {why}")
                mem["cool"][a] = mem["cool"][b] = looks + COOL_LOOKS
                continue
            if submit(raw, [a, b]):
                return done()

    # a materialization under a bar from the start (one half of a pair is the pair's: merged, never removed alone)
    for n in sorted(texts):
        h = healths[n]
        if int(mem["poor"].get(n) or 0) < POOR_LOOKS or cool(n) or n in paired:
            continue
        said = "; ".join(h["poor"])
        if h["nothing"] or not h["keyed"]:
            deps = readers(spec, n)
            if deps:
                found("poor", [n], f"{said}; but {', '.join(deps[:4])} read it")
                continue
            says = f"materialization {n} explains nothing: {said}; and nothing reads it: removed (its events left unexplained)"
            raw = _removal(p, spec, n, "poor", says, cl.NOTHING[h["nothing"]] if h["nothing"] else "it keys none of them")
            ok, why = _tried(p, spec, raw, evs)
            if not ok:
                found("poor", [n], f"{said}; its removal fails the simulation: {why}")
                mem["cool"][n] = looks + COOL_LOOKS
                continue
            if submit(raw, [n]):
                return done()
            continue
        x = by_name.get(n)
        if x is None or x.get("reinfer"):
            found("poor", [n], said + ("; drafted again in shadow" if x is not None else
                                       "; not one of modelling2's own candidates: said, not replaced"))
            continue
        x.update(state="drifting", reinfer=True, was_written=True)   # its replacement: drafted again in shadow
        put(p, CANDIDATE, x["item"], "drifting", {"why": f"under the fixed bars from the start: {said}; drafted "
                                                         "again in shadow, for a replacement", "materialization": n,
                                                  "score": h.get("explained_share"), "parts": h.get("parts")})
        mem["cool"][n] = looks + COOL_LOOKS
        out["found"].append({"what": "replace", "materializations": [n], "says": said})
        return done()
    return done()


def _accept_all(spec) -> bool:
    """Whether the judge writes every change it passes (``accept: all``)."""
    return bool(getattr(getattr(spec, "improve", None), "everything", False))


# ---- the sensors of coverage


def _ux_start(p, backfill: int) -> None:
    """The unexplained tally's first read starts ``backfill`` events from the record's end (a big record is never
    read from its start)."""
    from ...numbers import unexplained as ux
    with ux._kept(p) as st:
        if not st.get("seq") and not st.get("read"):
            st["seq"] = max(0, p.events.last_seq() - backfill)


def unexplained(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling2 unexplained")
    ap.add_argument("--backfill", type=int, default=100_000)
    a = ap.parse_args(argv)
    from ...numbers import unexplained as ux
    p = project()
    _ux_start(p, a.backfill)
    got = ux.sync(p)
    note(f"unexplained: {got['events']} events in {got['groups']} groups ({got['ignored']} ignored)")
    print(got["events"])
    return 0


def coverage(argv: list[str]) -> int:
    from ...numbers import unexplained as ux
    p = project()
    with ux._kept(p) as st:
        gs = st.get("groups") or {}
        read = max(1, int(st.get("read") or 0) - int(st.get("own") or 0))
    spec = p.model.spec
    rules = ux.ignores(spec)
    n = sum(ux.count_of(x) for x in gs.values() if not ux.ignored(spec, x, rules))
    print(round(min(1.0, n / read), 6))
    return 0


def violations(argv: list[str]) -> int:
    st = _store()
    p = project()
    with st.opened(p) as c:
        print(int(st.meta(c, "violations", 0) or 0))
    return 0


def changes(argv: list[str]) -> int:
    """The change pipeline's block: one pass (``changepipe.run``); prints the changes in shadow."""
    from ...numbers import changepipe as cp
    drain()
    p = project()
    got = cp.run(p)
    note("changes: " + ", ".join(f"{k} {v}" for k, v in got.items() if v))
    print(sum(1 for _ in _in_shadow(p)))
    return 0


def _in_shadow(p):
    from ...numbers import changepipe as cp
    seen = set()
    for e in reversed(p.events.query(n=cp.RECENT, type=f"{cp.PIPE}.shadow")):
        pid = str(e.get("item") or "").rsplit("/", 1)[-1]
        if pid not in seen:
            seen.add(pid)
            if cp.stage(p, pid)[0] == "shadow":
                yield pid


def churn(argv: list[str]) -> int:
    """The sensor of churn: the day's cost of structural changes written and undone."""
    from ...numbers import changepipe as cp
    print(cp.churn(project()))
    return 0


def main(argv: list[str]) -> int:
    cmds = {"fold": fold, "profile": profile, "keys-due": keys_due, "keys": keys, "candidates": candidates,
            "validate": validate, "write": write, "drift": drift, "unexplained": unexplained, "coverage": coverage,
            "violations": violations, "changes": changes, "churn": churn, "health": health,
            "to-write": to_write_cmd}
    if not argv or argv[0] not in cmds:
        print(f"usage: modelling2 {{{','.join(cmds)}}} ...", file=sys.stderr)
        return 2
    return cmds[argv[0]](argv[1:])
