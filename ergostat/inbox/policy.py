"""``accept: all`` answers the Inbox (the owner, 2026-11-30: "I always do the same thing: I just pick the easiest option
that would make it change things. I don't want to approve anything, man."). Under the modelling template's
``accept: all`` (the judge's ``everything``), each decision ergostat would ask the owner about its own model and pages is
answered by policy with the option that makes the change, by the judge, after each of its passes (``run``):

- a model change the judge left waiting (the reviewer left it to the owner, or the judge has not written it within
  ``AFTER``), a loop's process or gain on offer, and a page promoted for every such page (a display change): accepted;
- a role's move or return down the ladder (``ladder/ROLE``): made;
- a request modelling holds (``request/ID``): handed back to modelling ("Try again"), or, for a group of events whose
  latest draft the judge's checks passed, that draft accepted as written;
- a block's tripped breaker (``breaker/BLOCK@SEQ``; the owner, 2026-12-01: "accept: all should reset tripped
  breakers"): reset after a cool-down, its own trip window (a minute) doubled for each reset by policy before it (1, 2,
  4, 8, 16, 32 minutes), at most ``RESETS`` (6) times in 24 hours: the doubling backs off a fan-out that keeps coming,
  and 6 is about an hour of cool-downs and at most 6 more minutes of ``most:`` runs a day. Past that it is held for the
  owner and says so. The owner's own reset starts the count afresh. Each reset is a ``trigger.reset`` recorded by policy
  (``data.policy``, which reset of how many, the cool-down it waited).

Each answer is recorded as ``by policy (accept: all)`` (the note on its ``ergostat.inbox`` item, and on a change its
``applied.policy``), so the Inbox's answered history shows it and it can be undone like any other answer. Each try is an
``ergostat.inbox.tried`` event on the entry's item, and an entry is tried at most ``TRIES`` times: past that it is left
waiting and said as a fault (``accept-all/KIND/KEY``), never tried in a loop. A request handed back to modelling's AI
spends nothing here, and is not handed back while ``ai-daily`` is spent for the day.

Never answered by policy (invariants 2 and 6): what acts on the world outside ergostat (a held action, an advised
command, a step test, an action held for a role's incumbent): ``WORLD`` says so on each. Nor what only the owner can
say: a person's report, a request no tier of modelling takes (a fact or a setting only the owner knows, or one waiting
for an AI tier that is off), and the breaker of a block whose runs ask for actions on the world (``actions:``): its
runs would ask for more of what only the owner lets through."""

from __future__ import annotations

import time

from ..spec.ir import INBOX

TRIES = 3                       # an entry answered by policy at most this many times, then a fault
AFTER = 600.0                   # a passed change the judge has not written in this long: accepted by policy
POLICY = "by policy (accept: all)"
WORLD = "accept: all does not answer actions on the world; `actions: {CLASS: allow}` or `ergostat bypass` does."
TRIED = f"{INBOX}.tried"
RESETS = 6                      # a block's breaker reset by policy at most this many times in DAY, then the owner's
DAY = 86400.0
WINDOW = 60.0                   # a breaker's trip window (spec/triggers.py): the first cool-down, doubled each reset


def on(spec) -> bool:
    """Whether the model's judge writes under ``accept: all``."""
    return bool(getattr(getattr(spec, "improve", None), "everything", False))


def world(e: dict) -> bool:
    """An entry that acts on the world outside ergostat when approved: never answered by policy."""
    k = e.get("kind")
    return (k in ("action", "advise", "steptest") or (k == "ladder" and "~" in e["id"])
            or e.get("class") == "change:step-test")


def _daily(spec) -> float | None:
    """``ai-daily`` as the modelling blocks are given it (``--daily N``); None when no block is."""
    for b in spec.blocks.values():
        w = str(b.params.get("run") or "").split()
        if "--daily" in w and w.index("--daily") + 1 < len(w):
            try:
                return float(w[w.index("--daily") + 1])
            except ValueError:
                continue
    return None


def _spent(p, spec) -> bool:
    """Whether today's ``ai-daily`` is spent: a request is not handed back to modelling's AI until there is room."""
    daily = _daily(spec)
    if daily is None:
        return False
    from ..numbers import modeller_spend as ms
    try:
        return ms.total(p) >= daily
    except Exception:                                   # a spend that cannot be read: nothing handed to AI on it
        return True


def said(p, spec, got: list[dict]) -> None:
    """Under ``accept: all``, each entry it leaves to the owner says why in its ``waits`` (``owners``)."""
    if not on(spec):
        return
    for e in got:
        why = owners(p, spec, e)
        if why is None and (at := cooling(p, spec, e, time.time())) is not None:
            n, _ = resets(p, e["block"], float(e.get("time") or time.time()))
            why = (f"accept: all resets it at {time.strftime('%H:%M', time.localtime(at))}, after a cool-down of "
                   f"{(at - float(e['time'])) / 60:g} min (reset {n + 1} of at most {RESETS} in 24 hours)")
        if why:
            e["waits"] = why + (f" ({e['waits']})" if e.get("waits") else "")


def owners(p, spec, e: dict) -> str | None:
    """Why ``accept: all`` leaves this entry to the owner, in their words; None when it answers it."""
    k = e.get("kind")
    if world(e):
        return WORLD
    if e.get("owners"):                                 # the entry's own: the owner keeps it (drafted-programs: owner)
        return str(e["owners"])
    if k == "person":
        return "accept: all leaves it to you: only you know what was done"
    if k == "resident":
        return "accept: all leaves it to you: a resident agent asked it of you"
    if k == "ai":
        return "accept: all leaves it to you: only you know whether the limit still applies; it lifts by itself at the reset"
    if k == "breaker":
        b = spec.blocks.get(e.get("block") or "")
        if b is not None and b.params.get("actions"):
            return (f"accept: all leaves it to you: {b.name}'s runs ask for actions on the world "
                    f"({', '.join(map(str, b.params['actions']))})")
        n, _ = resets(p, e["block"], float(e.get("time") or time.time()))
        if n >= RESETS:
            return (f"accept: all reset it {RESETS} times in 24 hours and it tripped again: it is left to you "
                    f"(your reset starts the count afresh)")
    if k == "request" and not ({"approve", "accept"} & set(e.get("verbs") or [])):
        from ..numbers import requests as rq
        r = rq.stored(p).get(e["id"].split("/", 1)[1]) or {}
        if r.get("code") in rq.OWNER:
            return f"accept: all leaves it to you: {rq.OWNER[r['code']]}"
        if r.get("code") in rq.NOT_MODELLING:
            return "accept: all leaves it to you: no change to the model answers it; only you can"
        return ("accept: all leaves it to you: no tier of modelling takes it up (with ai: true, its AI tier would, "
                "and accept: all hands it back)")
    return None


def resets(p, block: str, now: float) -> tuple[int, float]:
    """How many times policy reset ``block``'s breaker in the 24 hours before ``now``, since the owner's own last reset,
    and the cool-down its next reset waits (``WINDOW`` doubled for each); read from its newest ``RESETS`` resets alone."""
    from ..spec.materializations import query
    n = 0
    for x in reversed(query(p, "trigger.reset", n=RESETS, item=block)):     # (newest first)
        if not (x.get("data") or {}).get("policy") or x["time"] < now - DAY:
            break
        n += 1
    return n, WINDOW * 2 ** n


def cooling(p, spec, e: dict, now: float) -> float | None:
    """When accept: all resets a tripped breaker (its trip, then its cool-down); None when it leaves it to the owner."""
    if e.get("kind") != "breaker" or not on(spec) or owners(p, spec, e) is not None:
        return None
    _, cool = resets(p, e["block"], float(e.get("time") or now))
    return float(e.get("time") or now) + cool


def tried(p, eid: str) -> int:
    from ..spec.materializations import query
    from .history import item_of
    return len(query(p, TRIED, n=TRIES + 1, item=item_of(eid)))


def choose(p, spec, e: dict, now: float) -> str | None:
    """The verb that makes the change, for an entry ``accept: all`` answers; None when it waits (for now)."""
    k, verbs = e.get("kind"), e.get("verbs") or []
    if owners(p, spec, e) is not None:
        return None
    if k == "change":
        if e.get("control"):
            return "approve"
        from ..numbers import proposals as pr
        from ..numbers import reviewer as rv
        x = pr.stored(p).get(e["id"].split("/", 1)[1])
        if x is None:
            return None
        left = rv.read_for_owner(spec, x) or now - float(e.get("time") or now) >= AFTER   # else: the judge's to write
        return "approve" if left else None
    if k == "request":
        if "accept" in verbs:                           # its draft the judge's checks passed: written as drafted
            return "accept"
        return "approve" if "approve" in verbs and not _spent(p, spec) else None
    if k == "ladder":
        return "approve" if "approve" in verbs else None
    if k == "ask":                                      # modelling's question: the reading the record leans to
        v = e.get("policy_verb")                        # (numbers/assumptions.py ``policy_verb``, by ``asks``)
        return v if v in verbs else None
    if k == "breaker":
        at = cooling(p, spec, e, now)
        return "approve" if at is not None and now >= at and "approve" in verbs else None
    return None


def run(p, spec=None, by: str = "judge", now: float | None = None, faults=None) -> dict:
    """One pass: each entry ``accept: all`` answers, answered by policy (at most ``TRIES`` times each); returns
    ``{"answered": [{id, verb, said}], "gave_up": {id: why}}``. ``faults``: the engine's (faults.py), told of each
    entry given up on and of each since answered."""
    from . import entries as en
    from . import history
    spec = spec if spec is not None else p.model.spec
    out: dict = {"answered": [], "gave_up": {}}
    about: dict[str, dict] = {}                          # (each given up on: the entry it is about, in its own words)
    if not on(spec):
        return out
    now = time.time() if now is None else now
    for e in en.entries(p, spec):
        verb = choose(p, spec, e, now)
        if verb is None:
            continue
        n = tried(p, e["id"])
        about[e["id"]] = about_of(e)
        if n >= TRIES:
            out["gave_up"][e["id"]] = (f"accept: all tried {e['id']} {TRIES} times and it still waits; it is left "
                                       f"for you in the Inbox")
            continue
        p.events.add(TRIED, item=history.item_of(e["id"]), source=by,
                     data={"tried": n + 1, "verb": verb, "policy": POLICY})
        try:
            said = _answer(p, spec, e, verb, by)
        except Exception as x:                          # noqa: BLE001  (one answer refused never stops the rest)
            if n + 1 >= TRIES:
                out["gave_up"][e["id"]] = f"accept: all tried {e['id']} {TRIES} times: {x}"
            continue
        out["answered"].append({"id": e["id"], "verb": verb, "said": said})
    if faults is not None:
        for eid, why in out["gave_up"].items():
            faults.failed(f"accept-all/{eid}", why, f"accept: all's answer to {eid}", about.get(eid))
        for part in [x for x in list(getattr(faults, "open", {}) or {}) if x.startswith("accept-all/")]:
            if part.removeprefix("accept-all/") not in out["gave_up"]:
                faults.ok(part)
    return out


def about_of(e: dict) -> dict:
    """What a fault on an entry accept: all gave up on says of it (faults.py ``about``): ``about``, the item the entry
    is about (its link's: a request's ``ergostat.modelling-request``, a group's ``ergostat.unexplained``), else its
    Inbox entry; ``entry``, its Inbox entry's item; ``asked``, its title (what it asks); ``waits``, why it waits."""
    from . import history
    link = str(e.get("link") or "").split("?")[0]
    entry = history.item_of(e["id"])
    return {"about": link.removeprefix("/item/") if link.startswith("/item/") else entry, "entry": entry,
            "asked": str(e.get("title") or e.get("summary") or ""), "waits": str(e.get("waits") or e.get("why") or "")}


def _answer(p, spec, e: dict, verb: str, by: str) -> str:
    """The answer, through its kind's own path; a model change written with its policy named."""
    from . import answer as an
    from . import history
    if e["kind"] == "breaker":                          # its reset, saying which of how many and the cool-down
        n, cool = resets(p, e["block"], float(e["time"]))
        p.events.add("trigger.reset", item=e["block"], source=by,
                     data={"note": POLICY, "tripped": e["seq"], "policy": POLICY, "reset": n + 1, "most": RESETS,
                           "cooldown": cool})
        history.answered(p, spec, e["id"], verb, by, POLICY)
        return f"reset after {cool / 60:g} min (reset {n + 1} of at most {RESETS} in 24 hours): its events start it again"
    if e["kind"] == "change" and not e.get("control"):
        from ..numbers import judge as jd
        from ..numbers import proposals as pr
        key = e["id"].split("/", 1)[1]
        x = pr.stored(p).get(key) or {}
        snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
        try:
            said = pr.accept(p, key, snap, by=by, why=f"{POLICY}: the change it makes",
                             policy=jd.policy(by, str(x.get("kind")), True))["status"]
        except pr.ProposalError as err:
            raise an.AnswerError(str(err)) from None
        history.answered(p, spec, e["id"], verb, by, POLICY)
        return said
    return an.answer(p, spec, e["id"], verb, note=POLICY, by=by)["said"]
