"""A change to the materializations judged by simulating it (SPEC §12e, *A change to the materializations, simulated*): the same
events replayed through the materializations as they are and as the change leaves them, side by side, and their objects
compared. A change that touches no stock (the model's replay reads the same stocks, flows, auxiliaries and
parameters with it: ``judge.replayed``) cannot be told by the replay; before this it was judged on structure alone.

The events are the newest of the record (at most ``EVENTS``, ergostat's own left out: ``trying.SKIP``), folded by the
item index's own fold (``workbench.fold_all``, as ``trying.py`` tries a materialization), never the whole record. Those
recorded at or after the change was made are **held out**: neither its maker nor anything it rests on has seen them,
and the judge waits for them (its ``hold_out``, as for any change) before it says anything.

What it compares, over the materializations the change adds, changes or removes (the old side: those it changes or
removes, as they are; the new side: those it adds or changes, as it leaves them):

- **objects split or merged**: an old object whose events several new objects now hold (split), a new object holding
  events of several old ones (merged); and, of those that map one to one, the ones whose **state** or fields changed;
- **events no longer taken** (by the new side, nor by any other materialization of the model) and **newly taken**;
- the **keyed share**: of the events each side reads, the share an object takes;
- **invariant breaks**: events refused (a changeset that did not apply), an object moved out of a finished state;
- **held-out prediction**: on the events held out, the keyed share and the transitions between states never seen
  before the change, each side;
- **what each dependent would now read** (``dependents``): a stock's, flow's or auxiliary's sensor counting its
  objects (and the goals on them), a block that takes them, a relation naming them, a dashboard or page naming the
  materialization: its reading on each side, and a state it names that is no longer there.

The verdict, with its reasons (``verdict``): **failed** when it breaks more invariants, takes fewer events with a key,
loses events no materialization takes, predicts the held-out events worse, or leaves a dependent reading nothing (or
naming a state or a materialization no longer there); **passed** when none of that and it takes more, keys more, breaks
less, is a removal whose events others take, or changes what objects are (split, merged, states) with nothing
worse; **inconclusive** when it changes nothing the events show, or the record held no event of it at all. One that
moves what a dependent reads (a count, a state) is passed for the owner to write (``moves_dependents``,
``judge.owners``), whatever the policy short of ``accept: all``."""

from __future__ import annotations

import re

from ..durations import human as dur

EVENTS = 20_000          # the newest events of the record the change is simulated on (never the whole record)
HELD_MOST = 5            # fewer events held out than this read by either side: the held-out prediction says nothing
TOL = 0.02               # shares within this of each other count neither way
BREAK_TOL = 0.01         # invariant breaks more than this share of the events read (and at least one) more: worse
LOST_CHECKED = 2000      # the events no longer taken checked against the model's other materializations, at most
SAMPLES = 3
DEPENDENTS_KEPT = 20     # the dependents a verdict keeps


# ---- which change this is

def materialization_change(spec, after) -> dict | None:
    """The materializations a change adds, changes and removes, when it changes materializations and nothing the model's
    replay reads (its stocks, flows, auxiliaries and parameters, with their sensors and numbers: ``judge.replayed``);
    else None."""
    from . import judge as jd
    from .unexplained import _definition
    b = {n: k for n, k in (getattr(spec, "items", None) or {}).items() if not n.startswith("ergostat.")}
    a = {n: k for n, k in (getattr(after, "items", None) or {}).items() if not n.startswith("ergostat.")}
    added = sorted(set(a) - set(b))
    removed = sorted(set(b) - set(a))
    changed = sorted(n for n in set(a) & set(b) if _definition(a[n]) != _definition(b[n]))
    if not (added or removed or changed):
        return None
    if jd.replayed(spec) != jd.replayed(after):
        return None
    return {"added": added, "changed": changed, "removed": removed}


# ---- one side, folded

def _finished(kind) -> set:
    return set(getattr(kind, "finished", None) or []) | set((getattr(kind, "final", None) or {}).keys())


def fold_side(kind, evs: list[dict], since: float) -> dict:
    """One materialization over the events: its objects, the events each holds, and what it reads, takes, refuses."""
    from ..spec import workbench as wb
    items, by_key, _took, remainder, unkeyed = wb.fold_all(kind, evs, history=False)
    read = [e for e in evs if kind.reads(e)]
    held = [e for e in read if e["time"] >= since]
    taken = {e["id"] for es in by_key.values() for e in es}
    fin = _finished(kind)
    refused = sum(len(it.refused) for it in items.values())
    after_finished = sum(1 for it in items.values() for m in it.moves if m.get("from") in fin)
    seen = {(m.get("from"), m.get("to")) for it in items.values() for m in it.moves if (m.get("time") or 0) < since}
    novel = sum(1 for it in items.values() for m in it.moves
                if (m.get("time") or 0) >= since and (m.get("from"), m.get("to")) not in seen)
    return {"items": items, "events": {k: [e["id"] for e in es] for k, es in by_key.items()},
            "read": len(read), "taken": taken, "held_read": len(held),
            "held_taken": sum(1 for e in held if e["id"] in taken), "refused": refused,
            "after_finished": after_finished, "novel": novel, "unkeyed": len(unkeyed), "remainder": len(remainder)}


def _sum(sides: dict, k: str) -> int:
    return sum(s[k] for s in sides.values())


def _share(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


# ---- what reads a materialization

def dependents(spec, name: str) -> list[dict]:
    """What reads materialization ``name``: each stock's, flow's and auxiliary's sensor counting its objects (``sensor``),
    the goals on those (``goal``), each block that takes its objects (``block``), each relation of another materialization
    naming it (``relation``), each dashboard and page naming it (``dashboard``, ``page``)."""
    out: list[dict] = []
    sensed: dict[str, dict] = {}
    for what, table in (("stock", spec.stocks), ("flow", spec.flows), ("auxiliary", spec.auxiliaries)):
        for n, x in (table or {}).items():
            for s in (getattr(x, "sensors", None) or {}).values():
                it = getattr(s, "items", None)
                if it and it.get("kind") == name:
                    d = {"ref": f"{what}.{n}", "what": "sensor", "state": _states(it.get("state")),
                         "entering": _states(it.get("entering")), "leaving": _states(it.get("leaving")),
                         "where": it.get("where") if isinstance(it.get("where"), dict) else {}}
                    out.append(d)
                    sensed[f"{what}.{n}"] = d
                    break
    for g, x in (spec.goals or {}).items():
        of = getattr(x, "of", None)
        ref = f"{getattr(of, 'kind', '')}.{getattr(of, 'name', '')}"
        if ref in sensed:
            out.append({**sensed[ref], "ref": f"goal.{g}", "what": "goal", "of": ref})
    for n, b in (spec.blocks or {}).items():
        t = getattr(b, "takes", None)
        if t is not None and t.kind == name:
            out.append({"ref": f"block.{n}", "what": "block", "state": list(t.at), "entering": [], "leaving": [],
                        "where": t.where if isinstance(t.where, dict) else {}})
    for pn, k in (spec.items or {}).items():
        for rn, r in (getattr(k, "relations", None) or {}).items():
            if name in (r.kinds or []) and pn != name:
                out.append({"ref": f"materialization.{pn}.{rn}", "what": "relation", "state": [], "entering": [],
                            "leaving": [], "where": {}})
    for what, table in (("dashboard", getattr(spec, "dashboards", None) or {}),
                        ("page", getattr(spec, "pages", None) or {})):
        for n, d in table.items():
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", repr(d)):
                out.append({"ref": f"{what}.{n}", "what": what, "state": [], "entering": [], "leaving": [],
                            "where": {}})
    return out


def _states(v) -> list[str]:
    if v is None:
        return []
    return [str(x) for x in v] if isinstance(v, (list, tuple, set)) else [str(v)]


def _matches(it, where: dict) -> bool:
    for f, want in (where or {}).items():
        got = it.state if f == "state" else it.fields.get(f)
        if isinstance(want, (list, tuple)):
            if got not in want:
                return False
        elif got != want and str(got) != str(want):
            return False
    return True


def reading(d: dict, items: dict | None) -> int | None:
    """What a dependent reads of a side's objects (None: the materialization is not there): a count of the objects in its
    states (a flow: the moves into or out of them), matching its ``where``."""
    if items is None:
        return None
    objs = [it for it in items.values() if _matches(it, d.get("where") or {})]
    if d.get("entering") or d.get("leaving"):
        en, le = set(d.get("entering") or []), set(d.get("leaving") or [])
        return sum(1 for it in objs for m in it.moves if (en and m.get("to") in en) or (le and m.get("from") in le))
    st = set(d.get("state") or [])
    return sum(1 for it in objs if not st or it.state in st)


def _known_states(kind, items: dict) -> set:
    got = set(getattr(kind, "states", None) or [])
    decl = (getattr(kind, "declared", None) or {}).get("state")
    vals = getattr(decl, "values", None) if decl is not None else None
    if vals:
        got |= {str(v) for v in vals}
    got |= {str(it.state) for it in items.values() if it.state is not None}
    got |= {str(m.get(k)) for it in items.values() for m in it.moves for k in ("from", "to") if m.get(k) is not None}
    return got


# ---- the two sides compared

def _events(p, until: float, most: int) -> list[dict]:
    from ..spec import trying
    return p.events.query(n=max(1, int(most)), until=until, skip=trying.SKIP)


def simulate(p, spec, after, since: float, until: float, change: dict | None = None, most: int = EVENTS,
             events: list[dict] | None = None) -> dict:
    """The old and the new materializations over the same events (the record's newest ``most`` up to ``until``, or those
    given), compared (see the module's words). Plain data, for the verdict and its reader."""
    change = change or materialization_change(spec, after) or {"added": [], "changed": [], "removed": []}
    evs = events if events is not None else _events(p, until, most)
    old_names = [*change["changed"], *change["removed"]]
    new_names = [*change["changed"], *change["added"]]
    old = {n: fold_side(spec.items[n], evs, since) for n in old_names}
    new = {n: fold_side(after.items[n], evs, since) for n in new_names}
    ev: dict = {"events": len(evs), "held_out": sum(1 for e in evs if e["time"] >= since), "since": since,
                "until": until, "change": change, "capped": events is None and len(evs) >= most}
    # objects split or merged; of those one to one, states and fields changed
    owner: dict[str, list] = {}
    for n, s in new.items():
        for k, ids in s["events"].items():
            for i in ids:
                owner.setdefault(i, []).append((n, k))
    olds_of: dict[tuple, set] = {}
    splits, one_to_one = [], []
    for n, s in old.items():
        for k, ids in s["events"].items():
            to = {o for i in ids for o in owner.get(i, ())}
            for o in to:
                olds_of.setdefault(o, set()).add((n, k))
            if len(to) > 1:
                splits.append(((n, k), sorted(to)))
            elif len(to) == 1:
                one_to_one.append(((n, k), next(iter(to))))
    merges = [(o, sorted(src)) for o, src in olds_of.items() if len(src) > 1]
    state_moved, field_moved, fields_seen = [], 0, {}
    for (on, ok), (nn, nk) in one_to_one:
        if len(olds_of.get((nn, nk), ())) != 1:
            continue
        a, b = old[on]["items"][ok], new[nn]["items"][nk]
        if a.state != b.state:
            state_moved.append({"old": f"{on}/{ok}", "new": f"{nn}/{nk}", "was": a.state, "now": b.state})
        diff = [f for f in set(a.fields) | set(b.fields) if f != "state" and
                repr(a.fields.get(f)) != repr(b.fields.get(f))]
        if diff:
            field_moved += 1
            for f in diff:
                fields_seen[f] = fields_seen.get(f, 0) + 1
    ev["objects"] = {"before": sum(len(s["items"]) for s in old.values()),
                     "after": sum(len(s["items"]) for s in new.values()),
                     "split": len(splits), "split_sample": [f"{a[0]}/{a[1]} -> {len(b)}" for a, b in splits[:SAMPLES]],
                     "merged": len(merges), "merged_sample": [f"{o[0]}/{o[1]} <- {len(src)}" for o, src in merges[:SAMPLES]],
                     "state_changed": len(state_moved), "state_sample": state_moved[:SAMPLES],
                     "fields_changed": field_moved,
                     "fields": [f for f, _ in sorted(fields_seen.items(), key=lambda kv: -kv[1])[:SAMPLES * 2]]}
    # events no longer taken, newly taken
    tb = set().union(*(s["taken"] for s in old.values())) if old else set()
    ta = set().union(*(s["taken"] for s in new.values())) if new else set()
    lost = tb - ta
    elsewhere = 0
    if lost:
        others = [k for n, k in (after.items or {}).items() if n not in new and not n.startswith("ergostat.")
                  and getattr(k, "where", None) is not None]
        byid = {e["id"]: e for e in evs}
        checked = sorted(lost)[:LOST_CHECKED]
        for i in checked:
            e = byid.get(i)
            if e is not None and any(k.reads(e) and k.keys_of(e) for k in others):
                elsewhere += 1
        if len(lost) > len(checked):            # the rest counted at the rate of those checked
            elsewhere = round(elsewhere * len(lost) / len(checked))
    ev["taken"] = {"before": len(tb), "after": len(ta), "lost": len(lost), "lost_elsewhere": elsewhere,
                   "lost_nowhere": len(lost) - elsewhere, "gained": len(ta - tb)}
    # the keyed share; invariant breaks; the held-out prediction
    def summary(sides: dict) -> dict:
        read, taken = _sum(sides, "read"), sum(len(s["taken"]) for s in sides.values())
        return {"read": read, "keyed": taken, "keyed_share": _share(taken, read),
                "refused": _sum(sides, "refused"), "after_finished": _sum(sides, "after_finished"),
                "held_read": _sum(sides, "held_read"), "held_keyed": _sum(sides, "held_taken"),
                "held_share": _share(_sum(sides, "held_taken"), _sum(sides, "held_read")),
                "novel_transitions": _sum(sides, "novel"),
                "materializations": {n: {"read": s["read"], "keyed": len(s["taken"]), "objects": len(s["items"]),
                                    "refused": s["refused"]} for n, s in sides.items()}}
    ev["before"], ev["after"] = summary(old), summary(new)
    before_share = None
    if new and not old:          # a materialization with nothing before it: held against its own record before the change
        pre_read = sum(s["read"] - s["held_read"] for s in new.values())
        pre_taken = sum(len(s["taken"]) - s["held_taken"] for s in new.values())
        before_share = _share(pre_taken, pre_read)
    ev["after"]["pre_share"] = before_share
    # what each dependent would now read
    deps = []
    for n in old_names:
        for d in dependents(spec, n):
            target = n if n in new else None
            was = reading(d, old[n]["items"])
            now = reading(d, new[target]["items"]) if target else None
            row = {"ref": d["ref"], "what": d["what"], "materialization": n, "was": was, "now": now}
            if target is None:
                row["breaks"] = f"names materialization {n}, which the change removes"
            else:
                known = _known_states(after.items[n], new[n]["items"])
                gone = [s for s in [*d["state"], *d["entering"], *d["leaving"]] if s not in known]
                if gone:
                    row["breaks"] = f"names state {gone[0]}, which {n} no longer has"
                elif d["what"] in ("sensor", "goal", "block") and (was or 0) > 0 and not now:
                    row["breaks"] = f"would read nothing (it read {was})"
            deps.append(row)
    ev["dependents"] = deps
    return ev


# ---- the verdict

def _pct(v: float | None) -> str:
    return "-" if v is None else f"{100 * v:.0f}%"


def verdict(ev: dict, held_enough: bool) -> tuple[str, str, bool]:
    """``(verdict, why, moves_dependents)`` from the evidence: passed, failed or inconclusive."""
    b, a, t, o = ev["before"], ev["after"], ev["taken"], ev["objects"]
    ch = ev["change"]
    removal = bool(ch["removed"]) and not ch["added"] and not ch["changed"]
    worse, better, notes = [], [], []
    n = max(a["read"], b["read"], 1)
    for k, said in (("refused", "events refused"), ("after_finished", "moves out of a finished state")):
        if a[k] > b[k] and a[k] - b[k] >= max(1, BREAK_TOL * n):
            worse.append(f"{a[k]} {said} (was {b[k]})")
        elif a[k] < b[k]:
            better.append(f"{a[k]} {said} (was {b[k]})")
    releases = ev.get("releases") if removal else None
    if releases and t["lost_nowhere"]:
        # (modelling2's cleanup: a materialization that explains nothing, or whose events are history, gives them back:
        # the record keeps every event; SPEC §12e2, *Cleanup*)
        notes.append(f"{t['lost_nowhere']} events it took go back to no materialization ({releases})")
    elif t["lost_nowhere"] > max(0, TOL * max(t["before"], 1)):
        worse.append(f"{t['lost_nowhere']} of the {t['before']} events it took would be taken by no materialization")
    if b["keyed_share"] is not None and a["keyed_share"] is not None and not removal:
        if a["keyed_share"] < b["keyed_share"] - TOL:
            worse.append(f"it keys {_pct(a['keyed_share'])} of the events it reads (was {_pct(b['keyed_share'])})")
        elif a["keyed_share"] > b["keyed_share"] + TOL:
            better.append(f"it keys {_pct(a['keyed_share'])} of the events it reads (was {_pct(b['keyed_share'])})")
    if held_enough and not removal:
        if b["held_share"] is not None and a["held_share"] is not None:
            if a["held_share"] < b["held_share"] - TOL:
                worse.append(f"on the {a['held_read']} events held out it keys {_pct(a['held_share'])} "
                             f"(the materializations as they are: {_pct(b['held_share'])})")
        elif a["held_share"] is not None and a.get("pre_share") is not None and a["held_share"] < a["pre_share"] - 5 * TOL:
            worse.append(f"on the {a['held_read']} events held out it keys {_pct(a['held_share'])}, "
                         f"{_pct(a['pre_share'])} before them: it does not predict them")
        if a["novel_transitions"] > b["novel_transitions"] and \
                a["novel_transitions"] - b["novel_transitions"] >= max(1, BREAK_TOL * max(a["held_read"], 1)):
            worse.append(f"{a['novel_transitions']} moves between states on the events held out never seen before "
                         f"them (was {b['novel_transitions']})")
    breaks = [d for d in ev["dependents"] if d.get("breaks")]
    for d in breaks[:SAMPLES]:
        worse.append(f"{d['ref']} {d['breaks']}")
    moved = [d for d in ev["dependents"] if not d.get("breaks") and d["was"] != d["now"]]
    if t["gained"]:
        better.append(f"it takes {t['gained']} events the materializations as they are do not")
    if removal and not t["lost_nowhere"]:
        better.append("its events are all taken by other materializations, or it took none" if t["before"] else
                      "it took no event of the record read")
    elif releases:
        better.append(f"it removes a materialization the cleanup found: {releases}")
    if ch["added"] and not ch["changed"] and not ch["removed"] and a["keyed"]:
        better.append(f"it keys {a['keyed']} of the {a['read']} events it reads ({_pct(a['keyed_share'])})")
    for k, said in (("split", "objects split"), ("merged", "objects merged"), ("state_changed", "objects in another state"),
                    ("fields_changed", "objects with other fields")):
        if o[k]:
            notes.append(f"{o[k]} {said}")
    head = (f"simulated on the newest {ev['events']} events ({ev['held_out']} held out, after it was made): "
            f"{b['keyed']} of {b['read']} keyed before, {a['keyed']} of {a['read']} with it")
    reads = "; ".join(f"{d['ref']} {d['was']} -> {d['now']}" for d in moved[:SAMPLES])
    moves = f"; what its dependents read moves ({reads}): the owner's to write" if moved else ""
    if worse:
        return "failed", f"{head}; but " + "; ".join(worse[:4]) + (f"; {', '.join(notes)}" if notes else ""), bool(moved)
    if not (b["read"] or a["read"]) and not removal:
        return "inconclusive", f"{head}: no event of the record read is one it reads", False
    if not held_enough and not removal:
        return "inconclusive", f"{head}: too few events held out to tell how it predicts", bool(moved)
    if better or notes:
        return "passed", f"{head}: " + "; ".join([*better, *notes][:4]) + moves, bool(moved)
    return "inconclusive", f"{head}: it changes nothing the events show", False


def judged(p, x: dict, spec, after, change: dict, since: float, now: float, hold_out: float,
           horizon: float) -> tuple[str | None, str, dict]:
    """The verdict on a change to the materializations (None: under test, waiting for events held out), why, and the
    evidence. It waits until ``hold_out`` of record has come after it was made, and for ``HELD_MOST`` events held
    out that either side reads, at most until ``horizon``; a removal needs none (it predicts nothing)."""
    ev = simulate(p, spec, after, since, now, change)
    rel = (x.get("cleanup") or {}).get("releases")
    if rel:
        ev["releases"] = str(rel)
    held = max(ev["before"]["held_read"], ev["after"]["held_read"])
    removal = bool(change["removed"]) and not change["added"] and not change["changed"]
    enough = held >= HELD_MOST
    if not enough and not removal and now - since < horizon:
        return None, (f"{held} events held out read so far (it waits for {HELD_MOST}, or {dur(horizon)} after it was "
                      "made)"), ev
    v, why, moved = verdict(ev, enough)
    ev["moves_dependents"] = moved
    return v, why, ev
