"""Everything waiting on a person now, in one list (SPEC §12o): gated actions held for the owner, a person block's
request not yet reported, an advised command not yet approved or denied, a step test offered and not decided, the
model changes awaiting the owner, and what check finds that modelling holds (no tier has a change for it). Each entry:
``id`` (``KIND/KEY``), ``kind``, ``summary``, ``time`` (asked) and ``age``, ``link`` (its item's or block's page),
``verbs`` (how it is answered), ``class`` (what it is counted with toward graduation) and ``why`` (an action about an
item: the item's impact sentence and tests, when it has them)."""

from __future__ import annotations

import time

from ..spec.ir import MODELLING_REQUEST

KINDS = ("action", "person", "advise", "steptest", "change", "request", "breaker")
_CACHE: dict = {}


MERGES = "Approving merges this code into your repository; it then runs with your rights, outside the sandbox."
REVERTS = ("Approving reverts the applied fix {commit} in your repository with one new commit (git revert); the program "
           "goes back to what it was before the fix.")


def warning(p, spec, a: dict) -> str | None:
    """What approving a repair's action does (SPEC §12r): ``revert-fix`` its own sentence, never MERGES."""
    if not str(a.get("item")).startswith("ergostat.failure/"):
        return None
    if a.get("action") != "revert-fix":
        return MERGES
    from ..spec import items as its
    it = its.one(p.events, spec, a["item"])
    return REVERTS.format(commit=str((it.fields if it else {}).get("commit") or "?")[:12])


def command(e: dict) -> str | None:
    """How an entry is answered, as a command (said by ``inbox``, the status and the notifications alike); None when it
    has no verb."""
    flags = {"done": "--done N", "deny": "--deny --note WHY" if e["kind"] == "request" else "--deny"}
    return f"ergostat inbox {e['id']} " + " | ".join(flags.get(v, f"--{v}") for v in e["verbs"]) if e["verbs"] else None


def sentence(a: dict) -> str:
    """A held action as a sentence: what it does, to what, for which item and who asks (its why stays the entry's)."""
    args = ", ".join(f"{k} {v}" for k, v in (a.get("args") or {}).items())
    return (f"{a.get('description') or a.get('action')}" + (f" ({args})" if args else "")
            + (f", for {a['item']}" if a.get("item") else "") + (f", asked by {a['block']}" if a.get("block") else ""))


WHY = ("impact", "tests", "test")              # the fields an action's why reads of its work item


def _why(item: str | None, got: dict | None) -> str:
    """The work item's impact sentence and its tests' result (the repair loop's failure, SPEC §12n), when it has them,
    from ``got`` (the items as they are now, by id: None when they could not be read)."""
    if got is None:
        return ""
    it = got.get(item) if item else None
    f = it.fields if it else {}
    imp = f.get("impact")
    imp = imp.get("said") if isinstance(imp, dict) else imp
    if str(item).startswith("ergostat.failure/"):              # the repair loop's fix (SPEC §12r): said plainly
        return (f"{MERGES} Diff: /item/{item}. The fixed program {(f.get('test') or {}).get('how') or 'was not tested'}. {imp or ''}")
    return "; ".join(x for x in (str(imp or ""), f"tests {f['tests']}" if f.get("tests") else "") if x)


def _actions(p, spec, now: float) -> list[dict]:
    from ..actions import record
    from ..spec import items as its
    if not spec.actions:
        return []
    held = list(record.stored(p, until=now, states=["requested"]).values())
    try:
        got = its.current(p.events, spec, [a.get("item") for a in held if a.get("action") != "revert-fix"], WHY)
    except Exception:
        got = None
    return [{"id": f"action/{record.short(a['id'])}", "kind": "action", "time": a["time"], "link": f"/item/{a['id']}",
             "verbs": ["approve", "deny"], "class": a.get("class") or a.get("action"), "action": a.get("action"),
             **({"warn": w} if (w := warning(p, spec, a)) else {}), "run": a.get("command"),
             "summary": sentence(a), "why": w if a.get("action") == "revert-fix" else _why(a.get("item"), got)}
            for a in held]


def asks(p, b, since: float | None = None, until: float | None = None) -> list[dict]:
    """Each time a person block was asked (``person.asked``) or an advised block advised (``block.advised``): its
    ``seq``, time and data, and when and how it was answered (a person's report; an approval or a denial), by whom. An
    ask a newer one replaced before any answer is ``superseded``: one waits at a time, the newest. Read from the item
    index's ``asks`` (``projections.asks``)."""
    from ..spec import projections
    return projections.asks(p, b.name, b.type == "person", since, until)


def _blocks(p, spec, now: float) -> list[dict]:
    out = []
    for b in spec.blocks.values():
        if b.type != "person" and b.mode != "advise":
            continue
        last = asks(p, b, now - 30 * 86400.0, now)[-1:]
        if not last or last[0]["answered"] is not None:
            continue
        x, person, ask = last[0], b.type == "person", str(b.params.get("ask") or "")
        kind, cmd = ("person" if person else "advise"), f"command {x['data'].get('command') or 0:g}"
        if x["data"].get("event_type"):                   # started by an event: asked about it (SPEC §9.3)
            cmd = f"run on {x['data']['event_type']} {str(x['data'].get('event'))[:8]}"
        out.append({"id": f"{kind}/{b.name}@{x['seq']}", "kind": kind, "block": b.name, "seq": x["seq"],
                    "time": x["time"], "link": f"/diagram?view=blocks&around=block/{b.name}",
                    "verbs": ["done"] if person else ["approve", "deny"], "class": f"{kind}:{b.name}", "why": "",
                    **(_done_in(spec, b) if person else {}),
                    "summary": f"{b.name} asks: {ask or cmd}" if person else f"{b.name} advises its {cmd}"})
    return out


def _done_in(spec, b) -> dict:
    """What a person's number means: the flow it moves (its first, as ``person_done`` records) and its unit (the
    flow's, else its stock's)."""
    f = next((spec.flows.get(t.name) for t in b.targets() if t.kind == "flow"), None)
    ends = [spec.stocks.get(s) for s in ((f.target, f.source) if f else ()) if s]
    unit = (f.unit if f else "") or next((s.unit for s in ends if s and s.unit), "")
    return {"flow": f.name if f else "", "unit": unit}

def _breakers(p, spec, now: float) -> list[dict]:
    """Blocks started by events whose breaker tripped (SPEC §9.3), each waiting for the owner to reset it."""
    from ..spec.projections import query
    out = []
    for b in spec.blocks.values():
        last = query(p, "trigger.tripped,trigger.reset", n=1, item=b.name) if b.on is not None else []
        if last and last[0]["type"] == "trigger.tripped":
            x = last[0]
            out.append({"id": f"breaker/{b.name}@{x['seq']}", "kind": "breaker", "block": b.name, "seq": x["seq"],
                        "time": x["time"], "link": f"/diagram?view=blocks&around=block/{b.name}", "verbs": ["approve"],
                        "class": f"breaker:{b.name}", "why": "",
                        "summary": f"{b.name}'s runs from events stopped: {x['data'].get('runs')} in a minute (the most "
                                   f"{x['data'].get('most')}); approve to reset its breaker"})
    return out


def offers(p, now: float | None = None) -> dict[str, dict]:
    """Step tests offered, by id: the proposal as the loop's analysis made it (its ``ergostat.steptest`` object's
    offer), with when it was offered; and those offered before tests were objects (``steptest.offered`` on the goal)."""
    from ..control import proposals as cp
    from ..spec.ir import STEPTEST
    from ..spec.projections import query
    out = {e["data"]["id"]: {**e["data"], "time": e["time"]} for e in query(p, "steptest.offered", n=50, until=now)
           if e["data"].get("id") and not str(e.get("item") or "").startswith(STEPTEST + "/")}
    for pid, x in cp.steptests(p).items():
        if now is None or (x.get("time") or 0) <= now:
            out[pid] = {**{k: x[k] for k in cp.OFFER_KEYS if k in x}, "time": x["time"], "state": x["state"]}
    return out


def _steptests(p, spec, now: float) -> list[dict]:
    """The step tests offered and not answered (their ``ergostat.steptest`` objects), while their loop is as offered."""
    from ..control import loop as lp
    from ..control import proposals as cp
    from ..spec.ir import STEPTEST
    done, out = cp.decisions(p), []
    for pid, x in offers(p, now).items():
        try:
            if (pid in done or x.get("state", "offered") != "offered" or x.get("goal") not in spec.goals
                    or lp.key(spec, x["goal"]) != x.get("key")):
                continue
        except Exception:
            continue
        out.append({"id": f"steptest/{pid}", "kind": "steptest", "time": x["time"], "verbs": ["approve", "deny"],
                    "link": f"/item/{STEPTEST}/{pid}" if "state" in x else f"/diagram?around=loop/{x['goal']}",
                    "class": "steptest", "summary": x.get("title") or pid, "why": x.get("reason") or ""})
    return out


def workbench_link(projection: str, change: str) -> str:
    """The page's workbench with a drafted projection loaded (``?workbench=NAME&proposal=ID``): the owner may edit it
    there before saving, or accept the change as it is."""
    from urllib.parse import quote
    return f"/?workbench={quote(projection)}&proposal={quote(change)}"


def _changes(p, spec, now: float) -> list[dict]:
    from ..numbers import proposals as pr
    from ..numbers.review import control_pending
    judged = any(b.type == "judge" for b in spec.blocks.values())      # with a judge, what it passed waits for the owner
    from ..numbers import reviewer as rv
    xs = [x for x in pr.pending(p, spec) if (not judged or x.get("state") == "passed") and not rv.unread(spec, x)]
    return [{"id": f"change/{x['id']}", "kind": "change", "time": x.get("created") or now, "verbs": ["approve", "deny"],
             "link": f"/item/ergostat.model-change/{x['id']}", "class": f"change:{x.get('kind')}",
             "summary": f"model change: {x.get('title') or x['id']}", "why": x.get("reason") or "",
             **({"control": True} if x.get("kind") in ("process", "tuning") else {}),
             **({"workbench": [{"projection": n, "link": workbench_link(n, x["id"])} for n in x["drafted"]]}
                if x.get("drafted") else {})}
            for x in xs + control_pending(p, spec)]


def _requests(p, spec, now: float) -> list[dict]:
    """What check finds that modelling holds (``ergostat.modelling-request``, held: no tier has a change for it): read
    on its item's page. Approved, it goes back to the modelling loop; denied (with why), it is dismissed until its part
    changes; and answered of itself when check no longer finds it."""
    from ..numbers import requests as rq
    from ..spec.ir import Ref
    if MODELLING_REQUEST not in spec.items:
        return []
    # ``fold``: alike requests (one code, one asker) answered together on the page; ``system``: their part's
    return [{"id": f"request/{r['id']}", "kind": "request", "time": r.get("raised") or now,
             "verbs": ["approve", "deny"] if rq.approvable(spec, r) else ["deny"],
             "link": _request_link(r), "class": f"request:{r.get('code')}",
             "summary": f"{str(r.get('says') or r.get('code')).rstrip('.')}. Modelling cannot decide it"
                        + (f": {r['why']}" if r.get("why") else "") + "."
                        + ((" Approve hands it back to the drafter." if r.get("source") == "events" else
                            " Approve hands it back to modelling's AI tier.") if rq.approvable(spec, r) else "")
                        + (" Deny dismisses it until the model changes; to leave these events unexplained for good, add"
                           " them to the modelling template's ignore-events." if r.get("source") == "events" else
                           f" Deny tells it to stop asking until {r.get('about')} changes; the change is yours to make"
                           " through the Supervisor."), "why": "",
             "fold": f"{r.get('code')}|{r.get('source')}", "about": r.get("about"),
             "system": spec.owner(ref) if (ref := Ref.parse(r.get("about"))) else None}
            for r in rq.stored(p).values() if r["state"] == "held"]


def _request_link(r: dict) -> str:
    """Where a held request is read: a group of unexplained events at its ``ergostat.unexplained`` object (the request
    is modelling's bookkeeping, the group the thing the owner watches), a finding of check's at its ``ergostat.finding``
    object, the same way; any other at its request."""
    from ..spec.ir import UNEXPLAINED
    if r.get("source") == "events" and str(r.get("about") or "").startswith("events:"):
        return f"/item/{UNEXPLAINED}/{r['about'].removeprefix('events:')}"
    if r.get("source") in ("check", "craft"):         # a finding of check's: at its ergostat.finding object
        from ..numbers.findingobjects import item_of, key
        return f"/item/{item_of(key(r.get('code'), r.get('about')))}"
    return f"/item/{MODELLING_REQUEST}/{r['id']}"


def entries(p, spec=None, now: float | None = None) -> list[dict]:
    """Everything waiting on a person, oldest first, each with its age. Worked out again when the record changes."""
    spec = spec if spec is not None else getattr(p.model, "spec", None)
    if spec is None:
        return []
    live = now is None
    now = time.time() if live else now
    key = (str(p.dir), id(spec), p.events.last_seq(), None if live else now)
    got = _CACHE.get(key)
    if got is None:
        got = []
        for part in (_actions, _blocks, _steptests, _changes, _requests, _breakers):
            try:
                got += part(p, spec, now)
            except Exception:                               # one kind that cannot be read leaves the others
                continue
        got.sort(key=lambda e: e["time"])
        from ..spec.routes import relinked
        try:
            got = relinked(spec, got)                        # each link at its address (spec/routes.py)
        except Exception:                                   # an unreadable table leaves the links as written
            pass
        if live:                                            # the inbox's history: what was asked, and answered
            from . import history
            try:
                wrote = history.sync(p, spec, got)
            except Exception:                               # (a record not written here: the inbox is still read)
                wrote = 0
            if wrote and p.events.last_seq() == key[2] + wrote:   # (only its own events since: still this answer)
                key = (*key[:2], key[2] + wrote, key[3])
        _CACHE.clear()
        _CACHE[key] = got
    return [{**e, "age": max(0.0, now - e["time"])} for e in got]


def find(p, spec, eid: str) -> dict | None:
    """An entry by its id, or a unique start of its key (``1a2b`` for ``action/1a2b3c...``)."""
    eid = eid.replace("ergostat.action/", "action/").replace("ergostat.model-change/", "change/")
    kind, key = (eid.split("/", 1) if "/" in eid and eid.split("/", 1)[0] in KINDS else ("", eid))
    es = entries(p, spec)
    hit = [e for e in es if e["id"] == eid] or [e for e in es if (not kind or e["kind"] == kind)
                                                 and e["id"].split("/", 1)[1].startswith(key)]
    return hit[0] if len(hit) == 1 else None
