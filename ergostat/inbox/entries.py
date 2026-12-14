"""Everything waiting on a person now, in one list (SPEC §12o): gated actions held for the owner, a person block's
request not yet reported, an advised command not yet approved or denied, a step test offered and not decided, the
model changes awaiting the owner, and what check finds that modelling holds (no tier has a change for it). Each entry:
``id`` (``KIND/KEY``), ``kind``, ``summary``, ``time`` (asked) and ``age``, ``link`` (its item's or block's page),
``verbs`` (how it is answered), ``class`` (what it is counted with toward graduation) and ``why`` (an action about an
item: the item's impact sentence and tests, when it has them).

And its card, as fields, never one run-on sentence (``shaped``): ``title`` (one short line), ``waits`` (why it waits,
one short line), ``details`` (each ``{check, part, says}``, ``says`` whole), ``links`` (each ``{label, link}``; a
drafted materialization's also its ``materialization``) and ``buttons`` (each verb ``{verb, label}``, labelled with what it
does). The CLI prints them as indented lines and the Inbox draws them; neither cuts what is stored."""

from __future__ import annotations

import re
import time

from ..spec.ir import MODELLING_REQUEST

KINDS = ("action", "person", "advise", "steptest", "change", "request", "breaker", "ladder", "ai", "resident", "setpoint",
         "ask")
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


LABELS = {                                       # what each verb does, by kind: its button's words (and the CLI's)
    "breaker": {"approve": "Reset its breaker"},
    "ai": {"approve": "Resume the AI now"},
    "change": {"approve": "Accept the change", "deny": "Dismiss it"},
    "request": {"approve": "Hand it back to modelling", "deny": "Stop asking"},
    "person": {"done": "Done"},
    "resident": {"approve": "Yes", "deny": "No"},
    "setpoint": {"approve": "Keep it", "done": "Set it"},
}


def shaped(e: dict) -> dict:
    """An entry with its card's fields (see the module's words): those its kind did not give, from what it has."""
    words = LABELS.get(e["kind"], {})
    return structured({**e, "title": e.get("title") or e["summary"], "waits": e.get("waits") or "",
                       "details": e.get("details") or [], "links": e.get("links") or [],
                       "buttons": e.get("buttons") or [{"verb": v, "label": words.get(v) or v.capitalize()}
                                                       for v in e["verbs"]]})


# what kind of decision each entry is, in the owner's words (2026-11-29): a change to the model, an action to let
# through, a question only a person answers, a step of a loop's identification
TYPE = {"change": "change", "action": "action", "advise": "action", "breaker": "action", "ai": "action", "person": "question",
        "request": "question", "resident": "question", "steptest": "step", "setpoint": "question", "ask": "question"}
MOST_DIFF = 20_000              # characters of a change's diff kept on its entry (the rest: on its item's page)


def structured(e: dict) -> dict:
    """The decision as the owner reads it (the Design Bible C12; the owner, 2026-11-29: "what am I approving? what is
    the change that's being suggested? is there a diff?"): ``type`` (TYPE), ``subject`` (the part it is about),
    ``verb`` (exactly what its first button does), ``change`` (``summary``, and a model change's ``diff`` or an
    action's ``command``), ``evidence`` (the judge's verdict and the fit before and after, the reviewer's verdict,
    the findings) and ``from`` (who asks, ``name`` and ``rung``), each kind's own where it gave them."""
    return {**e, "type": e.get("type") or TYPE.get(e["kind"], e["kind"]),
            "subject": e.get("subject") or e.get("block") or e.get("about") or "",
            "verb": e.get("verb") or (e["buttons"][0]["label"] if e.get("buttons") else ""),
            "change": e.get("change") or {"summary": e["summary"], **({"command": e["run"]} if e.get("run") else {})},
            "evidence": e.get("evidence") or {"why": e.get("why") or "", "findings": e.get("details") or []},
            "from": e.get("from") or {"name": e.get("block") or "ergostat", "rung": None}}


def _change_evidence(x: dict) -> dict:
    """What decided a model change: the judge's verdict and why, the fit before and after (review._benefit's words),
    the reviewer's verdict and summary, and the findings (each ``{check, part, says}``)."""
    from ..numbers.review import _benefit
    v = x.get("verdict") or {}
    r = x.get("review") or {}
    try:
        fit = _benefit(x)
    except Exception:                                   # (a change whose fits cannot be read: none said)
        fit = {}
    if fit and fit.get("nmse_before") is None and fit.get("nmse_after") is None and not (x.get("gate") or {}).get("said"):
        # neither number recorded: say so, never "whole model – → –" (the owner read dashes as evidence)
        fit = {**fit, "said": "none recorded: the whole model's fit was not measured before or after this change"}
    return {"judge": {"verdict": v.get("verdict"), "why": str(v.get("why") or "")} if v else None,
            "fit": {"said": fit.get("said"), "before": fit.get("nmse_before"), "after": fit.get("nmse_after"),
                    "better": fit.get("better")} if fit.get("said") else None,
            "reviewer": {"verdict": r.get("verdict"), "summary": str(r.get("summary") or ""), "by": r.get("by")}
            if r.get("verdict") else None,
            "why": str(x.get("reason") or ""), "findings": _change_details(x), "level": _suggested_level(x)}


def _suggested_level(x: dict) -> dict | None:
    """A goal suggested from the record: the level it read (its part, the state, its points over the span) with what
    it found (p90, max, now) and the setpoint suggested, drawn on the card so the owner checks the max before accepting
    (the morning's owner: the items in pending now said "Nothing to show", not the record it was read from)."""
    g = x.get("goal") or {}
    lv = g.get("level") or {}
    if not isinstance(lv, dict) or not lv.get("points"):
        return None
    m = re.match(r"\s*<=?\s*([0-9.]+)", str(g.get("hold") or ""))
    sug = g.get("suggested") or {}
    return {"part": g.get("part"), "state": lv.get("state"), "points": lv["points"],
            "hold": float(m.group(1)) if m else None,
            **{k: sug.get(k) for k in ("p90", "max", "now", "over_h") if sug.get(k) is not None}}


def _diff(p, x: dict) -> dict:
    """Exactly what accepting the change writes, as a unified diff (``review.diff_of``), cut at MOST_DIFF, and the
    hash of the whole (Approve sends it back: what is written is exactly what was shown, or nothing)."""
    from ..numbers.review import diff_of
    try:
        root = p.model.path.parent if getattr(p.model, "path", None) else None
        d = diff_of(x, root)
    except Exception:                                   # (an edit that cannot be tried now: none shown)
        return {}
    text = d.get("unified")
    if not text:
        return {}
    return {"diff": text if len(text) <= MOST_DIFF else text[:MOST_DIFF] + "\n… (cut: the whole on its page)\n",
            "hash": d.get("hash")}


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
    from ..claims.record import rung_of
    return [{"id": f"action/{record.short(a['id'])}", "kind": "action", "time": a["time"], "link": f"/item/{a['id']}",
             "verbs": ["approve", "deny"], "class": a.get("class") or a.get("action"), "action": a.get("action"),
             "subject": a.get("item") or a.get("action") or "",
             "buttons": [{"verb": "approve", "label": f"Approve the {a.get('action') or 'action'}"},
                         {"verb": "deny", "label": f"Deny the {a.get('action') or 'action'}"}],
             "change": {"summary": sentence(a), **({"command": a["command"]} if a.get("command") else {})},
             "from": {"name": a.get("block") or "a session", "rung": rung_of(spec, a["block"]) if a.get("block") else None},
             **({"warn": w} if (w := warning(p, spec, a)) else {}), "run": a.get("command"),
             "summary": sentence(a), "why": w if a.get("action") == "revert-fix" else _why(a.get("item"), got)}
            for a in held]


def asks(p, b, since: float | None = None, until: float | None = None) -> list[dict]:
    """Each time a person block was asked (``person.asked``) or an advised block advised (``block.advised``): its
    ``seq``, time and data, and when and how it was answered (a person's report; an approval or a denial), by whom. An
    ask a newer one replaced before any answer is ``superseded``: one waits at a time, the newest. Read from the item
    index's ``asks`` (``materializations.asks``)."""
    from ..spec import materializations
    return materializations.asks(p, b.name, b.type == "person", since, until)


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
        from ..claims.record import rung_of
        out.append({"id": f"{kind}/{b.name}@{x['seq']}", "kind": kind, "block": b.name, "seq": x["seq"],
                    "from": {"name": b.name, "rung": "person" if person else rung_of(spec, b.name)},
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
    from ..spec.materializations import query
    out = []
    for b in spec.blocks.values():
        last = query(p, "trigger.tripped,trigger.reset", n=1, item=b.name) if b.on is not None else []
        if last and last[0]["type"] == "trigger.tripped":
            x = last[0]
            out.append({"id": f"breaker/{b.name}@{x['seq']}", "kind": "breaker", "block": b.name, "seq": x["seq"],
                        "from": {"name": "its breaker", "rung": "rule"},
                        "time": x["time"], "link": f"/diagram?view=blocks&around=block/{b.name}", "verbs": ["approve"],
                        "class": f"breaker:{b.name}", "why": "",
                        "summary": f"{b.name}'s runs from events stopped: {x['data'].get('runs')} in a minute (the most "
                                   f"{x['data'].get('most')}); approve to reset its breaker"})
    return out


def _aihold(p, spec, now: float) -> list[dict]:
    """The AI hold (the provider's usage limit, aihold.py) while it stands: the owner may resume it now (``ergostat ai
    resume``), when the limit no longer applies, as after changing the sign-in; the next AI call tests it."""
    from .. import aihold
    h = aihold.held(p.dir, now)
    if not h:
        return []
    last = p.events.query(n=1, item=aihold.ITEM, type=aihold.HELD)
    seq = last[-1]["seq"] if last else 0
    return [{"id": f"ai/held@{seq}", "kind": "ai", "seq": seq, "time": float(h.get("at") or (last[-1]["time"] if last
             else now)), "link": f"/item/{aihold.ITEM}", "verbs": ["approve"], "class": "ai:hold",
             "from": {"name": "the provider's usage limit", "rung": "rule"}, "subject": "the AI",
             "why": "", "summary": f"{aihold.words(h)}; it lifts by itself then",
             "waits": ("resume it now only if the limit no longer applies: you changed the sign-in (claude setup-token, "
                       "then CLAUDE_CODE_OAUTH_TOKEN where ergostat runs) or the provider lifted it; the next AI call "
                       "tests it, and holds it again if it meets the limit")}]


def offers(p, now: float | None = None) -> dict[str, dict]:
    """Step tests offered, by id: the proposal as the loop's analysis made it (its ``ergostat.steptest`` object's
    offer), with when it was offered; and those offered before tests were objects (``steptest.offered`` on the goal)."""
    from ..control import proposals as cp
    from ..spec.ir import STEPTEST
    from ..spec.materializations import query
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
                    "subject": f"goal.{x['goal']}", "from": {"name": f"goal {x['goal']}'s loop analysis", "rung": "program"},
                    "buttons": [{"verb": "approve", "label": "Run the step test"}, {"verb": "deny", "label": "Dismiss it"}],
                    "link": f"/item/{STEPTEST}/{pid}" if "state" in x else f"/diagram?around=loop/{x['goal']}",
                    "class": "steptest", "summary": x.get("title") or pid, "why": x.get("reason") or ""})
    return out


def workbench_link(materialization: str, change: str) -> str:
    """The page's workbench with a drafted materialization loaded (``?workbench=NAME&proposal=ID``): the owner may edit it
    there before saving, or accept the change as it is."""
    from urllib.parse import quote
    return f"/?workbench={quote(materialization)}&proposal={quote(change)}"


def _changes(p, spec, now: float) -> list[dict]:
    from ..numbers import proposals as pr
    from ..numbers.review import control_pending
    judged = any(b.type == "judge" for b in spec.blocks.values())      # with a judge, what it passed waits for the owner
    from ..numbers import reviewer as rv
    xs = [x for x in pr.pending(p, spec) if (not judged or x.get("state") == "passed") and not rv.unread(spec, x)]
    return [{"id": f"change/{x['id']}", "kind": "change", "time": x.get("created") or now, "verbs": ["approve", "deny"],
             "link": f"/item/ergostat.model-change/{x['id']}", "class": f"change:{x.get('kind')}",
             "summary": f"model change: {x.get('title') or x['id']}", "why": x.get("reason") or "",
             "title": x.get("title") or x["id"], "details": _change_details(x),
             "subject": x.get("target") or ", ".join(x.get("parts") or []) or (f"goal.{x['goal']}" if x.get("goal") else ""),
             "change": {"summary": x.get("title") or x["id"], **_diff(p, x)}, "evidence": _change_evidence(x),
             "from": {"name": x.get("made_by") or "ergostat", "rung": x.get("made_by_rung")},
             **({"control": True} if x.get("kind") in ("process", "tuning") else {}),
             **_unserved(spec, x),
             **({"links": [{"label": f"Open {n} in the workbench", "link": workbench_link(n, x["id"]), "materialization": n}
                           for n in x["drafted"]]} if x.get("drafted") else {})}
            for x in xs + control_pending(p, spec)]


def _unserved(spec, x: dict) -> dict:
    """A change that adds a goal no block serves, said on its card before it is accepted (the owner learned it only
    after: "cannot close: none of its valves acts on ..."): accepted, the goal is watched, met or missed, never held.
    Its ``warn`` and, for its reading's history, a link to the items it counts; else nothing."""
    if x.get("kind") != "control":
        return {}
    parts = [str(r) for r in (x.get("parts") or [])]
    names = [r.split(".", 1)[1] for r in parts if r.startswith("goal.")] or \
        ([str((x.get("goal") or {}).get("name"))] if (x.get("goal") or {}).get("name") else [])
    new = [g for g in names if g not in spec.goals]
    if not new or any(r.startswith("block.") for r in parts):
        return {}
    if any(b.goal in new for b in spec.blocks.values()):
        return {}
    held = next((r.split(".", 1)[1] for r in parts if r.startswith("stock.")), None) or \
        str((x.get("goal") or {}).get("part") or "").partition(".")[2] or "it"
    out = {"warn": f"nothing would act on it: no block serves {', '.join(new)}, so its loop cannot close (none of its "
                   f"valves acts on a flow of {held}); accepted, it is watched, met or missed, not held"}
    st = spec.stocks.get(held)
    q = next((s.items for s in (st.sensors.values() if st is not None else []) if s.items), None) or {}
    state = q.get("state")
    state = state[0] if isinstance(state, list) and len(state) == 1 else state
    if q.get("kind") and isinstance(state, str):
        from urllib.parse import quote
        out["links"] = [{"label": f"The {q['kind']} items in {state} now" + (" (the record it is suggested from is drawn above)"
                                                                if (x.get("goal") or {}).get("level") else ""),
                         "link": f"/{quote(q['kind'])}?state={quote(state)}"}]
    return out


def _change_details(x: dict) -> list[dict]:
    """What the reviewer and the judge found of a change (each ``{check, part, says}``, whole)."""
    v = x.get("verdict") or {}
    gs = [{"check": g.get("check") or "", "part": g.get("part") or "", "says": str(g.get("says") or "")}
          for g in (x.get("review") or {}).get("findings") or []]
    gs += [{"check": g.get("check") or "", "part": g.get("part") or g.get("materialization") or "",
            "says": str(g.get("says") or "")}
           for g in ((v.get("judged") or v).get("evidence") or {}).get("findings") or [] if g.get("level") != "note"]
    return [g for g in gs if g["says"]]


def _requests(p, spec, now: float) -> list[dict]:
    """What check finds that modelling holds (``ergostat.modelling-request``, held: no tier has a change for it): read
    on its item's page. Approved, it goes back to the modelling loop; denied (with why), it is dismissed until its part
    changes; and answered of itself when check no longer finds it."""
    from ..numbers import requests as rq
    from ..spec.ir import Ref
    if MODELLING_REQUEST not in spec.items:
        return []
    # ``fold``: alike requests (one code, one asker) answered together on the page; ``system``: their part's
    out = []
    held = [r for r in rq.stored(p).values() if r["state"] == "held"]
    try:                                                # the changes modelling tried for them, read once
        from ..numbers import proposals as pr
        cs = pr.changes(p) if any(r.get("change") for r in held) else {}
    except Exception:                                   # a record that cannot be read now: said as each was held
        cs = {}
    for r in held:
        e = {"id": f"request/{r['id']}", "kind": "request", "time": r.get("raised") or now, "link": _request_link(r),
             "subject": str(r.get("about") or ""),
             "from": {"name": f"modelling ({r['source']})" if r.get("source") else "modelling", "rung": None},
             "class": f"request:{r.get('code')}", "why": "", "fold": f"{r.get('code')}|{r.get('source')}",
             "about": r.get("about"), "system": spec.owner(ref) if (ref := Ref.parse(r.get("about"))) else None,
             **(_events_card(p, spec, r) if r.get("source") == "events" else _request_card(cs, spec, r))}
        out.append({**e, "summary": e["title"]})
    return out


def _events_card(p, spec, r: dict) -> dict:
    """A held group of events no materialization takes: what it is, why it waits (who turned the drafter's draft away, and
    how often it tried), what was found (stored on the request; else its latest draft's), where to look (its draft in
    the workbench, the group's events) and the answers: accept the draft as written (the owner overruling the
    reviewer: only one the judge's checks passed), try again, ignore."""
    from ..numbers import requests as rq
    g, n = r.get("group") or {}, int((r.get("unexplained") or {}).get("count") or 0)
    title = (f"{g['source']}: " if g.get("source") else "") + f"{n:,} {g.get('type') or '?'} events no materialization takes"
    d = rq.latest_draft(p, r)
    ok = rq.acceptable(p, r)
    found = r.get("findings") or (d or {}).get("found") or []
    verbs = (["accept"] if ok else []) + (["approve"] if rq.approvable(spec, r) else []) + ["deny"]
    words = {"accept": f"Accept {ok['name']}" if ok else "", "approve": "Try again", "deny": "Ignore"}
    links = ([{"label": f"Open {d['name']} in the workbench", "link": workbench_link(d["name"], d["id"]),
               "materialization": d["name"]}] if d and d.get("name") else []) + [
        {"label": "The group's events", "link": _request_link(r)}]
    return {"title": title, "waits": str(r.get("why") or "held for the owner"),
            "details": [{"check": str(x.get("check") or ""), "part": str(x.get("part") or ""),
                         "says": str(x.get("says") or ""), **({"by": x["by"]} if x.get("by") else {})}
                        for x in found if isinstance(x, dict) and x.get("says")],
            "links": links, "verbs": verbs, "buttons": [{"verb": v, "label": words[v]} for v in verbs]}


def _found(r: dict) -> str | None:
    """What a request found, in plain words, from its facts (``coherence``'s, as values); None when it has none."""
    from ..spec import craft
    f = r.get("facts") or {}
    if r.get("code") == "arrival-not-modelled" and f.get("state") and f.get("stock"):
        n, one = int(f.get("items") or 0), str(f.get("materialization") or "item").split(".")[-1]
        return (f"{n} {one if n == 1 else craft.plural(one)} first seen in {f['state']}, but the diagram has no flow "
                f"into {f['stock']}")
    return None


def _tried(cs: dict, r: dict) -> str | None:
    """What modelling tried for a request and what became of it, in plain words: its change (``change``) and the
    judge's verdict on it (the scaled error before and after, when the replay judged it); None when nothing was tried."""
    got = cs.get(str(r.get("change") or "")) if r.get("change") else None
    if got is None:
        return None
    state, c = got
    new = [x.split(".", 1) for x in c.get("new_parts") or [] if "." in x]
    kinds = sorted({k for k, _ in new})
    what = (f"changed {c.get('target') or 'the model'}" if not new else
            f"added {'a' if len(new) == 1 else len(new)} {kinds[0]}{'s' if len(new) > 1 else ''}" if len(kinds) == 1
            else f"added {', '.join(f'{k} {n}' for k, n in new)}")
    s = (c.get("verdict") or {}).get("pooled") or {}
    b, a = s.get("before"), s.get("after")
    if state == "failed" and isinstance(b, (int, float)) and isinstance(a, (int, float)) and a > b:
        return f"modelling {what}; the model got worse (error {b:.2g} → {a:.2g}), so the judge refused it"
    if state == "failed":
        return f"modelling {what}; the judge refused it"
    if state in ("rejected", "dismissed"):
        return f"modelling {what}; it was turned away"
    return f"modelling {what}; the change was {state}"


def _request_card(cs: dict, spec, r: dict) -> dict:
    """A held finding of check's (or a craft note, a mismatch): what was found (in plain words, when its facts say it),
    what modelling tried and what became of it (else why modelling cannot decide it: the first clause of why it was
    held), the finding and the rest of why, whole, and buttons that say what they do."""
    from ..numbers import requests as rq
    why = str(r.get("why") or "")
    head, _, rest = why.partition(": ")
    details = [{"check": str(r.get("code") or ""), "part": str(r.get("about") or ""), "says": str(r.get("says") or "")}]
    if rest:
        details.append({"check": "why held", "part": "", "says": rest})
    tried = _tried(cs, r)
    verbs = ["approve", "deny"] if rq.approvable(spec, r) else ["deny"]
    again = ("modelling's rule tier drafts it again from the record" if rq.rule_own(r)
             else "modelling's AI tier tries another change")
    words = {"approve": f"Try again: {again}",
             "deny": f"Stop asking: dismissed until {r.get('about') or 'the model'} changes"}
    return {"title": _found(r) or f"{r.get('about') or 'model'}: {r.get('code')}",
            "waits": tried or (f"modelling cannot decide it: {head}" if head else "modelling cannot decide it"),
            "details": [x for x in details if x["says"]], "verbs": verbs,
            "buttons": [{"verb": v, "label": words[v]} for v in verbs]}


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


def _asks(p, spec, now: float) -> list[dict]:
    """What modelling could not settle, asked (numbers/assumptions.py, story 21): the most valuable open questions."""
    from ..numbers import assumptions as asm
    return asm.entries(p, spec, now)


def _ladder(p, spec, now: float) -> list[dict]:
    """A role's move or return proposed, and the actions held for its incumbent (ladder/inbox.py)."""
    from ..ladder import inbox as ladder
    return ladder.entries(p, spec, now)


def _setpoints(p, spec, now: float) -> list[dict]:
    """Goals whose setpoint modelling3 assumed (the median level a loop kept; SPEC §8, *An assumed setpoint*): is it the
    level it holds? (numbers/assumed.py)"""
    from ..numbers import assumed
    return assumed.entries(p, spec, now)


def _residents(p, spec, now: float) -> list[dict]:
    """A resident agent's questions for the owner (resident/inbox.py)."""
    from ..resident import inbox as resident
    return resident.entries(p, spec, now)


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
        for part in (_actions, _blocks, _steptests, _changes, _requests, _breakers, _ladder, _aihold, _residents,
                     _setpoints, _asks):
            try:
                got += part(p, spec, now)
            except Exception:                               # one kind that cannot be read leaves the others
                continue
        try:                                                # under accept: all, what it leaves to you says why
            from . import policy
            policy.said(p, spec, got)
        except Exception:
            pass
        got = [shaped(e) for e in got]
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
