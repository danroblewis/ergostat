"""The notes in a conversation's margin (the Transcript's ``notes``, the Design Bible C18; the owner, 2026-12-05:
"associate message events from the jsonl to which lease they are acting on ... show a link to the materialization item
... what fields were changed by the message", drawn "as a margin to the right or left of the message, they are
annotations on the message"). Each note names an item and says how it was linked (``how``), so what is exact and
what is inferred stay apart (invariant 11):

- ``id`` (exact): an id in the record joins them. A tool call that asked for an action (the action's ``tool_use``,
  the id Claude Code sends in the call's ``_meta``) and the events its command recorded (``causedby`` the action's
  request, ``$ERGOSTAT_CAUSE``), with the fields they changed, folded; a Bash, Edit or Write call whose object
  (``claude_objects.py``: the file, test, commit, branch or pull request it touched, keyed by the call's id) is an
  item, or is what an item's field names, or whose command or path names an item's id (``via`` says which).

Each note: ``{item, how, via, changes?, outcome?, action?}``; ``changes``: ``[{field, from, to}]``. Read from ids and
the record only, never from what the words say. The record's own events are never changed: a copy of each one noted."""

from __future__ import annotations

import json
import os
import re
import threading

SHOWN = 8                          # the notes one call or line lists at most, and the fields each
ID = re.compile(r"(?<![\w./-])([a-z][a-z0-9_.-]*/[A-Za-z0-9_.:@-]+(?:/[A-Za-z0-9_.:@-]+)*)")
OBJECT_FIELDS = ("path", "suite", "branch", "sha", "number")
_VALUES: dict = {}                 # (record, its last seq): value -> [(item, field)]
_LOCK = threading.Lock()


def annotate(p, evs: list[dict]) -> list[dict]:
    """``evs`` (a session's events, oldest first) with each tool call given its ``notes``, and each line of a
    resident's reply (read already: ``reply``, its claims found) its own."""
    replied(p, evs)
    evs = referred(p, evs)
    calls = {str(c["id"]): (i, c) for i, e in enumerate(evs) if e.get("type") == "claude.tool-use"
             for c in (e.get("data") or {}).get("tool_calls") or () if isinstance(c, dict) and c.get("id")}
    if not calls:
        return evs
    spec = getattr(getattr(p, "model", None), "spec", None)
    got: dict[str, list[dict]] = {}
    for cid, notes in acted(p, spec, evs, calls).items():
        got.setdefault(cid, []).extend(notes)
    for cid, notes in touched(p, spec, evs, calls).items():
        have = {n["item"] for n in got.get(cid, ())}
        got.setdefault(cid, []).extend(n for n in notes if n["item"] not in have)
    if not got:
        return evs
    for cid, notes in list(got.items()):                  # what was seen of its items afterwards (inferred)
        at = evs[calls[cid][0]].get("time")
        if isinstance(at, (int, float)):
            notes.extend(seen(p, spec, notes, at))
    evs = list(evs)
    for cid, notes in got.items():
        i = calls[cid][0]
        e = evs[i]
        d = dict(e.get("data") or {})
        d["tool_calls"] = [{**c, "notes": notes[:SHOWN]} if isinstance(c, dict) and str(c.get("id")) == cid else c
                           for c in d.get("tool_calls") or ()]
        evs[i] = {**e, "data": d}
    return evs


# --- what a message's words refer to: another's linker, drawn as inferred -----------------------------------------

def referred(p, evs: list[dict]) -> list[dict]:
    """Each message and thinking given the items its words refer to, as inferred notes (``how: refers``), from the text
    linker (``ergostat/chatlink``, p-textlink's, 2026-12-05; none here: nothing). Its contract: ``chatlink.refers(p,
    evs)`` returns ``{event id: [{"item", "method", "confidence", "message", "thinking"?, "span", "methods"}]}``:
    ``message`` the index of the message in that event's ``messages`` (none: each of them; -1: none, a thinking's),
    ``thinking`` the index in its ``thinking``, ``span`` ``[start, end)`` in the text (null: all of it). This never
    links words itself."""
    try:
        from . import chatlink                           # type: ignore[attr-defined]
    except ImportError:
        return evs
    try:
        got = chatlink.refers(p, evs) or {}
    except Exception:                                    # noqa: BLE001 - a linker that fails adds nothing
        return evs
    if not isinstance(got, dict):
        return evs

    def note(x: dict) -> dict:
        return {"item": str(x["item"]), "how": "refers", "via": str(x.get("method") or ""),
                **({"confidence": x["confidence"]} if isinstance(x.get("confidence"), (int, float)) else {}),
                **({"span": x["span"]} if isinstance(x.get("span"), list) else {})}

    def given(part: list, key: str, links: list) -> list | None:
        if not isinstance(part, list):
            return None
        out, changed = [], False
        for i, m in enumerate(part):
            mine = [note(x) for x in links if isinstance(x, dict) and x.get("item") and (
                x.get(key) == i if key == "thinking" else (x.get("thinking") is None and x.get(key) in (None, i)))]
            if mine and isinstance(m, dict):
                out.append({**m, "notes": [*(m.get("notes") or []), *mine][:SHOWN]})
                changed = True
            else:
                out.append(m)
        return out if changed else None

    out = []
    for e in evs:
        links = got.get(e.get("id"))
        d = e.get("data") or {}
        if not links or not isinstance(d, dict):
            out.append(e)
            continue
        d2 = dict(d)
        for key, field in (("message", "messages"), ("thinking", "thinking")):
            got_part = given(d.get(field), key, links)
            if got_part is not None:
                d2[field] = got_part
        out.append({**e, "data": d2} if d2 != d else e)
    return out


# --- seen afterwards: what the record says of a call's items soon after it (inferred) ---------------------------

WINDOW = 120.0                     # seconds after a call in which a change to its item is said to be seen after it


def seen(p, spec, notes: list[dict], at: float) -> list[dict]:
    """Each item a call is noted with by id, changed in the ``WINDOW`` seconds after the call by an event no id joins
    to the call (not its action's: a sensor's reading, a feed's, a person's): ``how: seen``, with the fields those
    events changed. Inferred from time and item, never exact (invariant 11): a change seen afterwards, not caused."""
    from .spec import items as its
    out = []
    for n in notes:
        if n.get("how") != "id" or n["item"].startswith("ergostat."):
            continue
        mine = {e["id"] for e in p.events.query(n=None, item=n["action"])} if n.get("action") else set()
        made = [e for e in p.events.query(n=None, item=n["item"], since=at, until=at + WINDOW)
                if e.get("time", 0) > at and not str(e.get("type") or "").startswith(("ergostat.", "claude."))
                and e.get("causedby") not in mine and not acts(p, e.get("causedby"))]
        if made:
            ch = changed(p, spec, its, n["item"], made)
            if ch:
                out.append({"item": n["item"], "how": "seen", "via": "seen afterwards",
                            "after": round(made[0]["time"] - at, 1), "changes": ch})
    return out


def acts(p, cause) -> bool:
    """Whether ``cause`` is an action's event: what it caused is that act's, known by id, never seen afterwards."""
    if not cause:
        return False
    try:
        e = p.events.get(cause)
    except Exception:                                    # noqa: BLE001
        return False
    return bool(e) and str(e.get("type") or "").startswith("ergostat.action.")


# --- a resident's reply: each line's item, held by the run its claim names ------------------------------------

def replied(p, evs: list[dict]) -> None:
    """Each protocol line of a resident's reply given its ``notes``, by ids: a status whose claim is known (by the
    message that made it, ``said_in``) names the run that made it, so the item's hold in that run: the lease taken on it
    for that run (``ergostat.lease.taken``, its ``run``), else the resident's turn of that run that held it
    (``ergostat.resident.turn``: each block's run and items); an answer names the message it answers. The reply's
    lines are copies (``_replied``): changed in place."""
    lines = [ln for e in evs for m in (e.get("data") or {}).get("messages") or () if isinstance(m, dict)
             for ln in ((m.get("reply") or {}).get("lines") or ())]
    if not lines:
        return
    times = [e["time"] for e in evs if isinstance(e.get("time"), (int, float))]
    runs = {ln["run"] for ln in lines if ln.get("run")}
    held: dict[tuple[str, str], str] = {}                # (run, item) -> how it was held
    if runs and times:
        since = min(times) - 3600
        from .resident import TURN
        for t in p.events.query(n=None, type=TURN, since=since):
            d = t.get("data") or {}
            for b, x in (d.get("blocks") or {}).items():
                if isinstance(x, dict) and x.get("run") in runs:
                    for i in x.get("items") or ():
                        held[(x["run"], i)] = f"held this turn, by {b}"
        from .leases import TAKEN
        for t in p.events.query(n=None, type=TAKEN, since=since):
            d = t.get("data") or {}
            if d.get("run") in runs and t.get("item"):
                held[(d["run"], t["item"])] = f"lease taken on it, by {d.get('block') or 'its block'}"
    for ln in lines:
        notes = []
        if ln.get("kind") == "status" and ln.get("run") and (ln["run"], ln.get("item")) in held:
            notes.append({"item": ln["item"], "how": "id", "via": held[(ln["run"], ln["item"])]})
        elif ln.get("kind") == "answer" and ln.get("message"):
            notes.append({"item": ln["message"], "how": "id", "via": "the message it answers"})
        if notes:
            ln["notes"] = notes


# --- a call that asked for an action: the items its events changed ------------------------------------------------

def acted(p, spec, evs: list[dict], calls: dict) -> dict[str, list[dict]]:
    times = [e["time"] for e in evs if isinstance(e.get("time"), (int, float))]
    if not times:
        return {}
    from .spec import items as its
    from .spec.ir import ACTION
    asked = [a for a in p.events.query(n=None, type=f"{ACTION}.requested", since=min(times) - 60)
             if str((a.get("data") or {}).get("tool_use") or "") in calls]
    out: dict[str, list[dict]] = {}
    for a in asked:
        mine = p.events.query(n=None, item=a["item"])
        caused: dict[str, list[dict]] = {}
        for x in mine:
            for c in p.events.caused_by(x["id"]):
                if c.get("item") and c["item"] != a["item"]:
                    caused.setdefault(c["item"], []).append(c)
        notes = [{"item": item, "how": "id", "via": "its action", "action": a["item"],
                  "changes": changed(p, spec, its, item, made)} for item, made in list(caused.items())[:SHOWN]]
        if not notes:
            state = next((x["type"].rsplit(".", 1)[1] for x in reversed(mine)
                          if x["type"].rsplit(".", 1)[1] in ("ran", "failed", "denied", "approved", "requested")), None)
            notes.append({"item": a["item"], "how": "id", "via": "its action", "action": a["item"], "outcome": state,
                          "changes": []})
        out[str(a["data"]["tool_use"])] = notes
    return out


def changed(p, spec, its, item: str, made: list[dict]) -> list[dict]:
    """The fields of ``item`` the events ``made`` changed: the item folded from its events before the first of them,
    and folded again with them (and only them) added; each field whose value differs, its state first."""
    ids = {e["id"] for e in made}
    k = its.materialization(spec, item) if spec is not None else None
    try:
        all_ = its.events_for(p.events, k, item, spec=spec) if spec is not None else p.events.query(n=None, item=item)
    except Exception:                                    # noqa: BLE001 - a fold that cannot be read: no changes said
        return []
    first = next((i for i, e in enumerate(all_) if e["id"] in ids), None)
    if first is None:                                    # (rolled up into its snapshot since: not said)
        return []
    before = its.fold(item, all_[:first], k)
    after = its.fold(item, all_[:first] + [e for e in all_[first:] if e["id"] in ids], k)
    a, b = {**before.fields, "state": before.state}, {**after.fields, "state": after.state}
    out = [{"field": f, "from": short(a.get(f)), "to": short(b.get(f))} for f in ["state", *[f for f in b if f != "state"]]
           if f in b and (f not in a or a[f] != b[f]) and not (f == "state" and b[f] is None)]
    return out[:SHOWN]


def short(v):
    if v is None or isinstance(v, (bool, int, float)):
        return v
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= 80 else s[:79] + "…"


# --- a Bash, Edit or Write call: the items its objects are, or name --------------------------------------------

def touched(p, spec, evs: list[dict], calls: dict) -> dict[str, list[dict]]:
    """Each Bash, Edit or Write call's items, by id: its objects (claude_objects.py, read again from the session's
    calls and results, each object's news kept by the call's id) when an object is an item of the record, or is what
    an item's field names (a file's path, a test's command, a commit's sha, a branch, a pull request's number); and
    each item whose id its command or path names."""
    from . import claude_objects as co
    wanted = {cid for cid, (_, c) in calls.items() if c.get("name") in ("Bash", *co.EDITS)}
    if not wanted:
        return {}
    session = next((str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")), "")
    cwd = next((str((e.get("data") or {}).get("workdir") or "") for e in evs if e.get("type") == "session.started"), "")
    st = {**co.fresh(), "by_use": {}, "cwd": cwd}
    for e in evs:                                          # the session's calls and results, as Claude Code wrote them
        d = e.get("data") or {}
        if e.get("type") == "claude.tool-use":
            content = [{"type": "tool_use", "id": c.get("id"), "name": c.get("name"), "input": c.get("input") or {}}
                       for c in d.get("tool_calls") or () if isinstance(c, dict)]
            co.label({"type": "assistant", "message": {"content": content}}, st)
        elif e.get("type") == "claude.tool-result":
            content = [{"type": "tool_result", "tool_use_id": r.get("tool_use_id"), "is_error": bool(r.get("error")),
                        "content": str(r.get("text") or "")} for r in d.get("tool_results") or () if isinstance(r, dict)]
            co.label({"type": "user", "message": {"content": content}}, st)
    owner = session.split("/", 1)[-1]
    roots = [r for r in (cwd, str(getattr(p, "repo", "") or "")) if r]
    values = value_index(p, spec)
    out: dict[str, list[dict]] = {}
    for cid in wanted:
        call = calls[cid][1]
        notes: dict[str, dict] = {}

        def add(item: str, via: str) -> None:
            if item and item != session and item not in notes and len(notes) < SHOWN:
                notes[item] = {"item": item, "how": "id", "via": via, "changes": []}
        keys: list[tuple[str, str]] = []                   # (what it is, its value)
        for event, it, data in st["by_use"].get(cid, ()):
            if event.startswith("process."):
                continue
            obj = it.replace("{owner}", owner)
            if known(p, obj):
                add(obj, f"its {event.split('.', 1)[0]}")
            for f in OBJECT_FIELDS:
                if data.get(f) not in (None, ""):
                    keys.append((f, str(data[f])))
        inp = call.get("input") if isinstance(call.get("input"), dict) else {}
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        if path:
            keys.append(("path", path))
        for k, v in list(keys):                            # a path as the call gave it, and from each root
            if k == "path":
                for r in roots:
                    full = v if os.path.isabs(v) else os.path.join(r, v)
                    keys += [("path", full), ("path", os.path.relpath(full, r))]
        for k, v in keys:
            for item, field in values.get(v, ()):
                add(item, f"its {field}")
        text = " ".join([str(inp.get("command") or ""), path])
        for m in ID.finditer(text):
            if known(p, m.group(1).rstrip(".:")):
                add(m.group(1).rstrip(".:"), "named in it")
        if notes:
            out[cid] = list(notes.values())
    return out


def known(p, item: str) -> bool:
    """Whether the record says anything about ``item`` (an id with a /)."""
    return "/" in item and len(item) <= 200 and bool(p.events.query(n=1, item=item))


def value_index(p, spec) -> dict[str, list[tuple[str, str]]]:
    """Each text an item's field holds (of the model's own materializations; a list's texts each), the items and fields
    holding it: kept for the record as it is (its last seq), so a chat asked live reads it once a change."""
    if spec is None or not getattr(spec, "items", None):
        return {}
    try:
        key = (str(p.dir), p.events.last_seq())
    except Exception:                                    # noqa: BLE001
        return {}
    with _LOCK:
        if key in _VALUES:
            return _VALUES[key]
    from .spec import items as its
    out: dict[str, list[tuple[str, str]]] = {}
    for name in spec.items:
        if name.startswith("ergostat") or name in ("session", "run"):
            continue
        try:
            got = its.project(p.events, spec, name)
        except Exception:                                # noqa: BLE001 - a materialization that cannot be read adds nothing
            continue
        for it in got:
            for f, v in (it.fields or {}).items():
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, (str, int)) and not isinstance(x, bool) and 3 <= len(str(x)) <= 400:
                        if isinstance(x, int) and f not in ("number", "pr"):
                            continue
                        out.setdefault(str(x), []).append((it.id, f))
    with _LOCK:
        _VALUES.clear()                                  # (one record's, the latest)
        _VALUES[key] = out
    return out


# --- what the session held while it spoke: a frame over the stretch of turns ------------------------------------

def frames(p, evs: list[dict], turns: list[dict]) -> None:
    """Each turn given its ``frames``: the items the session held while the turn ran (``how: lease``, a frame, not a
    change: the owner's "a very good heuristic"). A resident's turn names its session and, per block, the items it held
    (``ergostat.resident.turn``, to its ``turned``); a run's session (its ``session.started`` caused by the run) holds
    what that run's leases took (``ergostat.lease.taken`` to its ``ended`` or ``expired``). A transcript turn is in a
    stretch when its time falls in it; ``first`` and ``last`` mark where a stretch begins and ends."""
    session = next((str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")), "")
    times = [e["time"] for e in evs if isinstance(e.get("time"), (int, float))]
    if not session or not times or not turns:
        return
    since = min(times) - 3600
    spans: list[tuple[float, float, str, str]] = []         # (from, to, item, words)
    from .resident import TURN, TURNED
    began: dict[str, tuple[float, dict]] = {}
    for t in p.events.query(n=None, type=f"{TURN},{TURNED}", since=since):
        d = t.get("data") or {}
        if d.get("session") != session:
            continue
        if t["type"] == TURN:
            began[str(d.get("run"))] = (t["time"], d)
        elif str(d.get("run")) in began:
            at, d0 = began.pop(str(d.get("run")))
            for b, x in (d0.get("blocks") or {}).items():
                for i in (x.get("items") or ()) if isinstance(x, dict) else ():
                    spans.append((at, t["time"], i, f"held, by {b}"))
    for at, d0 in began.values():                           # a turn still running
        for b, x in (d0.get("blocks") or {}).items():
            for i in (x.get("items") or ()) if isinstance(x, dict) else ():
                spans.append((at, float("inf"), i, f"held, by {b}"))
    runs = {e.get("causedby") for e in evs if e.get("type") == "session.started" and e.get("causedby")}
    if runs:
        from .leases import ENDED, EXPIRED, TAKEN
        taken: dict[tuple[str, str], tuple[float, str]] = {}
        for t in p.events.query(n=None, type=f"{TAKEN},{ENDED},{EXPIRED}", since=since):
            d = t.get("data") or {}
            key = (str(d.get("run")), str(t.get("item")))
            if t["type"] == TAKEN and d.get("run") in runs:
                taken[key] = (t["time"], str(d.get("block") or "its block"))
            elif key in taken:
                at, b = taken.pop(key)
                spans.append((at, t["time"], key[1], f"lease, by {b}"))
        for (_, item), (at, b) in taken.items():
            spans.append((at, float("inf"), item, f"lease, by {b}"))
    if not spans:
        return
    when: dict[int, list[float]] = {}
    for e in evs:
        if e.get("turn") and isinstance(e.get("time"), (int, float)):
            when.setdefault(e["turn"], []).append(e["time"])
    prev: set[str] = set()
    for t in turns:
        ts = when.get(t["turn"])
        if not ts:
            prev = set()
            continue
        lo, hi = min(ts), max(ts)
        got: dict[str, str] = {}
        for a, b, item, words in spans:
            if a <= hi + 1 and b >= lo - 1:
                got.setdefault(item, words)
        t["frames"] = [{"item": i, "how": "lease", "via": w, "first": (i, w) not in prev} for i, w in sorted(got.items())]
        prev = set(got.items())
    for i, t in enumerate(turns):                           # where each stretch ends
        nxt = {(f["item"], f["via"]) for f in turns[i + 1].get("frames") or ()} if i + 1 < len(turns) else set()
        for f in t.get("frames") or ():
            f["last"] = (f["item"], f["via"]) not in nxt
