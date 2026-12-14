"""The modelling template's programs (SPEC §12e): the request collector and the tiers that answer the requests.

    modelling requests [--no-coherence] [--no-extremes]
        the collector: what check finds raised as requests (ergostat.modelling-request), what it no longer finds answered;
        prints how many are open (the sensor's reading)
    modelling rules [--most N]
        the rule tier: a mechanical change for each open request it can answer, recorded as made and checked here
        (``submitted``), as the engine does a propose line; the rest handed to the ai tier
    modelling ai --daily D [--model haiku] [--most N] [--tries N]
        the ai tier: the requests the rule tier could not answer, given to claude -p with the modelling guides; what it
        proposes, tried first, recorded as made and checked here; its cost recorded on the requests it was given
    modelling redesign [--when ask|off] [--model haiku] [--budget 0.5] [--rounds 3] [--daily 10] [--redesign-daily D]
        the redesigner: what the owner asked for, one change set for a whole system, made on a scratch copy over a few
        rounds and proposed as one change (redesign.py), within the day's cap; its cost printed as a result line
    modelling events [--json]
        the unexplained events' sensor: the events no materialization takes, kept incrementally and grouped, each group a
        request (unexplained.py); prints how many are unexplained
    modelling draft --daily D [--model haiku] [--budget 0.5] [--most N]
        the drafter: the open event requests given to one AI session with ergostat's workbench commands; its drafts
        proposed as changes to the materializations (drafter.py), within the AI tier's daily cap
    modelling review [--model haiku] [--most N] [--daily 10] [--redesign-daily D]
        the reviewer: each change the judge passed of a reviewed kind, read as a senior modeller would; its verdict
        (pass, revise, reject) recorded on the change (reviewer.py), within the same daily cap
    modelling query --daily D [--model haiku] [--system S]
        the query drafter (query/drafter.py): the `# ... !!make` text on standard input drafted, printed as JSON. The page
        asks it in the web server's process (POST /api/query/draft); no schedule runs it
    modelling page [--rung rule|program|narrow-ai|ai] [--daily D] [--model haiku] [--investigate ID]
        a question answered with a page (query/pagedrafter.py), at that rung or the ladder's lowest that answers,
        printed as JSON. The page asks it in the web server's process (POST /api/page/draft); no schedule runs it
    modelling assistant [--conversation ID] [--query Q] [--system S]
        the Query page's assistant (query/assistant.py): the words on standard input asked as on the page (an ask, its
        preview and its change proposed), answered at once, its answer printed. The page asks it in the web server's
        process (POST /api/assistant/ask); no schedule runs it
    modelling promote-pages
        the page promoter: a page kept for one item and re-asked at its place proposed for every such page (a display
        change waiting in the Inbox); its log says what it proposed
    modelling design-pages [--daily D] [--most N]
        the page designer unasked (pages: auto, query/pagedesigner.py): pages drafted where there are none, investigations,
        questions asked again; saved by policy under accept: all, else proposed; its log says what it drafted
    modelling draft-roles --daily D [--ai] [--model haiku] [--programs ask|owner] [--most 1]
        the role drafter (ladder: draft; ladder/draft/run.py): for each AI role the owner wrote with enough runs kept, a
        rule distilled with no AI, else (with --ai, for a decision-like role) a program written by the AI tier, each
        replayed on the kept runs before it is offered in the Inbox; its log says what it drafted
    modelling discover-readings [--points N]
        the structure finder's sensor: the readings of the model's own stocks since the last search, on average a stock
        (discovery.py: never further back than the window a search reads); prints it
    modelling discover [--points N] [--most N] [--free N] [--budget S] [--search COMMAND ...]
        the structure finder (discovery.py): the stocks' readings and the free series sent to the vendored search
        (sdlab's kalman_lna, discover/run.py, with ergostat's interpreter and the discover extra), what it finds recorded as items of the materialization ergostat.discovery,
        each inferred; --search, last, names another command (a test's stand-in)

Each prints a line for the block's log on standard error, and nothing else on standard output but its readings (and
the ai tier's and the redesigner's result lines, and the redesigner's report lines)."""

from __future__ import annotations

import argparse
import sys

from .common import kept, note, now, project


def keeping(role: str):
    """The project, every ``claude -p`` call of this tier kept as a session of it (``session/ROLE-RUN-N``: its
    conversation on the run's and the agent's page, sessionlog.py)."""
    from ...numbers import modeller as md
    p = project()
    md.keep_sessions(p, role)
    return p


def submitted(p, raws: list[dict], by: str) -> int:
    """The tier's changes recorded as made and checked here, in the tier's own process, as the engine does a propose
    line: checking one runs the model it leaves through check (seconds on a large model), which in the engine's process
    would hold up the page and the sensors. Returns how many were proposed; each one turned away is said in the log."""
    import os

    from ...numbers import improve as im
    by, run, n = os.environ.get("ERGOSTAT_BLOCK") or by, os.environ.get("ERGOSTAT_RUN") or None, 0
    for raw in raws:
        try:
            got = im.submit(p, by, raw, run=run)
        except Exception as err:                      # one that cannot even be judged: said, the rest still made
            got = {"status": "not-proposed", "why": f"{type(err).__name__}: {err}", "title": raw.get("title") or ""}
        if got["status"] == "not-proposed":
            note(f"not proposed: {got.get('title') or raw.get('title')}: {got['why']}"[:400])
        else:
            n += 1
    return n


def requests(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling requests")
    ap.add_argument("--no-coherence", action="store_true")
    ap.add_argument("--no-extremes", action="store_true")
    ap.add_argument("--window", type=float, default=600.0, help="seconds the arrivals are averaged over")
    a = ap.parse_args(argv)
    from ...numbers import requests as rq
    p = project()
    got = rq.sync(p, coherence=not a.no_coherence, extremes=not a.no_extremes)
    moved = ", ".join(f"{k} {v}" for k, v in got.items() if k not in ("open", "waiting") and v)
    note(f"requests: {got['open']} not answered, {got['waiting']} held" + (f" ({moved})" if moved else ""))
    t = now()
    with kept("modelling", "requests") as mem:          # the arrivals an hour, as the collect template's sensor says them
        arrivals = [x for x in mem.get("arrivals", []) if x > t - a.window]
        arrivals += [t] * int(got["raised"] + got["reopened"])
        mem["arrivals"] = arrivals
    print(round(len(arrivals) * 3600.0 / a.window, 6))
    return 0


def rules(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling rules")
    ap.add_argument("--most", type=int, default=6)
    a = ap.parse_args(argv)
    sys.stdin.read()                                     # the block's input: the goal; the requests are in the record
    from ...numbers import requests as rq
    from ...numbers import rules as ru
    p = project()
    mine = [r for r in rq.waiting(p, ("open",)) if r.get("tier") == "rule"] + ru.unitless(p)   # (check's, no request)
    if not mine:
        note("rules: no open request the rule tier answers")
        return 0
    made, none = ru.propose(p, mine, most=a.most)
    for r, why in none:
        if r.get("wait"):                                 # a materialization whose group's change is waiting: open still
            continue
        if rq.rule_own(r):                               # the chain and its goals: the rule tier's, again with more record
            rq.mark(p, r, "held", f"the rule tier has no change for it yet: {why}", tier="rule", held_at=now())
        elif not r.get("check"):                         # a check finding with no change sure: check goes on saying it
            rq.mark(p, r, "held", f"the rule tier has no certain change for it: {why}", tier="ai")
    got, by = 0, {}
    for r, raw in made:
        n = submitted(p, [raw], "fixer")
        got += n
        by[r["id"]] = (r, by.get(r["id"], (r, 0))[1] + n)
    for r, n in by.values():                             # a chain or goals none of whose changes was proposed: held a
        if not n and rq.rule_own(r):                     # while, not made again each run (SPEC §12e)
            rq.mark(p, r, "held", "the rule tier's change for it was not proposed (the block's log says why)",
                    tier="rule", held_at=now())
    note(f"rules: {got} proposed, {len(none)} handed on (of {len(mine)} open)")
    return 0


def ai(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling ai")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--most", type=_between(int, 1, 16), default=8, help="requests given to one call (1 to 16)")
    ap.add_argument("--tries", type=_between(int, 1, 3), default=2,
                    help="calls on one request before it waits for the owner (1 to 3)")
    ap.add_argument("--daily", type=_between(float, 0, 1000), required=True,
                    help="ai-daily, dollars a day (0 to 1000): modelling's one cap for all its AI; a call starts only if "
                         "its reservation fits in what is left of it")
    ap.add_argument("--timeout", type=float, default=None, help="the block's timeout, in seconds: its calls fit in it")
    a = ap.parse_args(argv)
    sys.stdin.read()

    from ...numbers import modeller as md
    from ...numbers import modeller_spend as sp
    from ...numbers import requests as rq
    p = keeping("modeller")
    def fails(r) -> int:                          # its failed calls: counted apart from its tries, and bounded
        return int((r.get("failed") or {}).get("ai") or 0)
    mine = [r for r in rq.for_ai(p, a.tries) if fails(r) < md.FAILS]
    from ...numbers import systemdraft as sd
    tops = [r for r in mine if r.get("code") == sd.CODE]
    if tops:                                      # materializations the rule could not group surely: one call, the brief
        grouped(p, tops[:16], a)                  # and the evidence, its answer held to the rule's checks
        mine = [r for r in mine if r.get("code") != sd.CODE]
        if not mine:
            return 0
    if not mine:
        note("modeller: no request waiting for the ai tier")
        return 0
    near = sorted(_near(p, mine), key=fails)      # those that failed least first; one that failed before goes alone
    group = [r for r in near if not fails(r)][:a.most] or near[:1]   # never one that failed with fresh ones
    got = md.answer(p, group, a.model, timeout=md.per_call(a.timeout, 2), on_call=_said,
                    within=lambda text: sp.held(p, md.unsaid(text, a.model)["usd"], a.daily))
    c = got["cost"]
    said = "".join(f"; a call cost ${o:.4f} over its ${r:.4f} reservation" for o, r in c.get("over") or [])
    said += f"; {c['capped']}" if c.get("capped") else ""
    if not c.get("calls"):                       # no call made: the requests are left as they were (no try counted)
        note(f"modeller ({a.model}): no call for {len(group)} requests{said}")
        return 0
    answered = {e for raw in got["proposals"] for r in raw.get("reasons") or []
                for e in ([r.get("evidence")] if not isinstance(r.get("evidence"), list) else r.get("evidence"))}
    cannot = {x.get("cannot"): x.get("why") for x in got["cannot"]}
    share = round(c["usd"] / max(len(group), 1), 6)
    if c.get("error") and not got["tried"]:      # its first call failed: charged, the error said, no try used
        for r in group:                          # past FAILS failed calls it is held for the owner
            n = fails(r) + 1
            gone = f" {n} times; it waits for the owner" if n >= md.FAILS else ""
            rq.mark(p, r, "held" if gone else r["state"], f"the ai tier's call failed{gone}: {c['error']}"[:500],
                    error=c["error"][:500], failed={**(r.get("failed") or {}), "ai": n},
                    cost_usd=round(float(r.get("cost_usd") or 0) + share, 6))
        note(f"modeller ({a.model}): {c['error']}; ${c['usd']:.4f} charged, no try used for {len(group)} requests{said}")
        return 0
    for r in group:                              # its first call answered: its failed calls in a row start again
        tried = {**(r.get("tried") or {}), "ai": int((r.get("tried") or {}).get("ai") or 0) + 1}
        ok = {"failed": {**(r.get("failed") or {}), "ai": 0}} if fails(r) else {}
        if rq.evidence_of(r) in answered:
            rq.mark(p, r, r["state"], tried=tried, error=None, **ok, cost_usd=round(float(r.get("cost_usd") or 0) + share, 6))
            continue                                     # (each mark refused if the owner answered it meanwhile)
        why = cannot.get(r["id"]) or (f"its second call failed: {c['error']}"[:500] if c.get("error")
                                      else "the ai tier proposed nothing that would be proposed")
        rq.mark(p, r, "held", f"the ai tier ({a.model}): {why}", tried=tried, error=c.get("error"), **ok,
                cost_usd=round(float(r.get("cost_usd") or 0) + share, 6))
    n = submitted(p, got["proposals"], "modeller")
    note(f"modeller ({a.model}): {n} proposed for {len(group)} requests, {len(cannot)} it cannot; "
         f"${c['usd']:.4f}, {c['tokens_in']} tokens in, {c['tokens_out']} out, {c['calls']} call(s)"
         + (f"; {c['error']}" if c.get("error") else "") + said)
    return 0


def grouped(p, reqs: list[dict], a) -> None:
    """The AI tier on materializations at the top level whose evidence was weak (systemdraft.ask): one call, its systems
    checked as the rule's are, each proposed; each request's try and its share of the cost recorded, one it did not
    place held with why (back to it while tries are left, then the owner's)."""
    from ...numbers import modeller as md
    from ...numbers import modeller_spend as sp
    from ...numbers import requests as rq
    from ...numbers import systemdraft as sd
    got = sd.ask(p, reqs, a.model, timeout=md.per_call(a.timeout, 1),
                 within=lambda text: sp.held(p, md.unsaid(text, a.model)["usd"], a.daily))
    c = got["cost"]
    if not c.get("calls"):
        note(f"modeller ({a.model}): no call to group {len(reqs)} materializations" + (f"; {c['capped']}" if c.get("capped") else ""))
        return
    _said(c)
    share = round(c["usd"] / max(len(reqs), 1), 6)
    cannot = {x["cannot"]: x["why"] for x in got["cannot"]}
    for r in reqs:
        tried = {**(r.get("tried") or {}), "ai": int((r.get("tried") or {}).get("ai") or 0) + 1}
        cost = round(float(r.get("cost_usd") or 0) + share, 6)
        if c.get("error"):
            rq.mark(p, r, r["state"], f"the ai tier's call failed: {c['error']}"[:500], error=c["error"][:500], cost_usd=cost,
                    failed={**(r.get("failed") or {}), "ai": int((r.get("failed") or {}).get("ai") or 0) + 1})
        elif r["id"] in cannot:
            rq.mark(p, r, "held", f"the ai tier ({a.model}): {cannot[r['id']]}"[:500], tried=tried, cost_usd=cost)
        else:
            rq.mark(p, r, r["state"], tried=tried, cost_usd=cost, error=None)
    n = submitted(p, got["proposals"], "modeller")
    note(f"modeller ({a.model}): {n} systems proposed for {len(reqs)} materializations, {len(cannot)} not placed; "
         f"${c['usd']:.4f}" + (f"; {c['error']}" if c.get("error") else ""))


def _between(kind, lo, hi):
    """An argparse type: a ``kind`` from ``lo`` to ``hi`` (a count or an amount that multiplies calls or money)."""
    def one(s: str):
        try:
            x = kind(s)
        except ValueError:
            raise argparse.ArgumentTypeError(f"not a {kind.__name__}: {s!r}") from None
        if not lo <= x <= hi:                      # (NaN fails this too)
            raise argparse.ArgumentTypeError(f"{s} is outside {lo} to {hi}")
        return x
    return one


def _optional_amount(s: str) -> float | None:
    """An argparse type: dollars from 0 to 1000, or ``none`` (or empty): unset (the template's ``redesign.daily``)."""
    if s.strip().lower() in ("", "none", "null"):
        return None
    return _between(float, 0, 1000)(s)


def _model_name(s: str) -> str:
    """A model's name as claude takes it (``sonnet``, ``claude-sonnet-5-5``), or ``off``: never anything else. ``false``
    is ``off`` (an unquoted ``review: off`` is YAML 1.1's false, and the template renders it so); ``true`` is no name."""
    import re
    if s == "false":
        return "off"
    if s == "":                                    # (the template's unset override: the default is taken)
        return ""
    if s == "true" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,63}", s or ""):
        raise argparse.ArgumentTypeError(f"not a model name: {s!r}")
    return s


def redesign(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling redesign")
    ap.add_argument("--when", default="auto", choices=("auto", "ask", "off"))
    ap.add_argument("--model", default="haiku", help="the template's one model for its AI (model:, else haiku)")
    ap.add_argument("--part-model", type=_model_name, default="",
                    help="redesign.model: an optional override of --model for the redesigner (empty: none)")
    ap.add_argument("--budget", type=float, default=0.5)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--daily", type=_between(float, 0, 1000), default=10.0,
                    help="ai-daily: modelling's one daily cap, shared with every AI call of the template")
    ap.add_argument("--redesign-daily", type=_optional_amount, default=None,
                    help="redesign.daily: an optional limit within ai-daily on the redesigner and the reviewer (none: unset)")
    ap.add_argument("--timeout", type=float, default=None, help="the block's timeout, in seconds: its rounds fit in it")
    ap.add_argument("--review", type=_model_name, default="",
                    help="redesign.review: the daily architecture review's model, or off (empty: --review-default)")
    ap.add_argument("--review-default", type=_model_name, default="off",
                    help="the review's model when --review is empty (the template passes its model, else sonnet)")
    a = ap.parse_args(argv)
    a.model = a.part_model or a.model
    a.review = a.review or a.review_default or "off"
    sys.stdin.read()
    import json

    from ...numbers import redesign as rd
    from ...numbers import redesigner as rdr
    p = keeping("redesigner")
    if a.when == "off":
        note("redesigner: off")
        return 0
    keep = True                                   # (the reviewer's quarter, kept from the redesigner as before)
    def room():                                   # read again before each call: anyone else may spend meanwhile
        return rd.room(p, a.daily, sub=a.redesign_daily, keep=keep, why=True)   # (the reviewer's share kept for it)
    left, words = room()
    if left <= 0:                                # the daily cap, before anything is planned: nothing runs past it
        note(f"redesigner: {words}; nothing is reviewed until tomorrow's allowance")
        return 0
    from ...numbers import archreview as arv
    timeout = a.timeout
    if a.when == "auto" and a.review != "off":    # the daily architecture review: it may set the unit taken next
        limit, rest = arv.timeouts(a.timeout, a.rounds)
        got = arv.run(p, a.review, a.daily, timeout=limit, on_call=_said, sub=a.redesign_daily, keep=keep)
        note(got["said"])
        if got["result"] not in (None, "capped"):  # it called: the rounds get what its share leaves of the timeout
            timeout = rest
        left, words = room()                      # read again: the review spent from the same cap
        if left <= 0:
            note(f"redesigner: {words}; nothing is redesigned until tomorrow's allowance")
            return 0
    plan = rd.plan(p, a.when)
    if plan["system"] is None:
        note(f"redesigner: nothing to do ({'; '.join(plan['why'])})")
        return 0
    from ...numbers import redesign_due as due
    sig = plan.get("unit_sig") or due.signature(p.model.spec, plan["system"])
    rd.ran(p, plan["system"], {"by": "redesigner", "result": "started", "why": plan["why"],
                               "version": rd.ver.version(p.model.spec), "unit_sig": sig})
    req = due.hold(p, plan["system"], "redesign-due", "; ".join(plan["why"]), state="open")   # its trigger, said

    def charged(got: dict) -> None:               # each call charged as it is spent, so a run cut short still counts
        _said(got)
        rd.charge(p, plan["system"], got)
    out = rdr.run(p, plan["system"], plan["why"], model=a.model, budget=max(0.0, min(a.budget, left)), rounds=a.rounds, by="redesigner",
                  timeout=timeout, on_call=charged, room=room)
    rd.ran(p, plan["system"], {"by": "redesigner", "result": out.get("result"), "id": out.get("id"), "total": out["cost"],
                               "version": out["version"], "rounds": len(out["rounds"]), "why": plan["why"], "unit_sig": sig,
                               **({"why_not": out["why_not"]} if out.get("why_not") else {})})
    from ...numbers import requests as rq
    run = ("open", "answered")                     # (as it was opened, or answered as never ended meanwhile)
    if out.get("result") == "proposed":
        rq.move(p, req, "proposed", {"change": out.get("id"), "why": None}, run)
    elif out.get("result") in ("error", "no budget"):   # its call failed, or was refused: the request stays open
        said = "failed" if out["result"] == "error" else "was refused"
        rq.move(p, req, "open", {"why": f"the redesigner's call {said}: {out['why_not']}"[:500]}, run)
    else:
        rq.move(p, req, "answered", {"why": f"{out.get('result')}" + (f": {out['why_not']}" if out.get("why_not") else "")},
                run)
    if plan.get("review"):                        # the review's request it took up: marked if still the one read
        note(f"redesigner: {arv.mark(p, plan['review'], out)}")
    for r in out.get("reports") or []:                       # what ergostat could not express: drafted for the owner
        print(json.dumps({"report": r}), flush=True)
    c = out["cost"]
    note(f"redesigner ({a.model}): {plan['system']}: {out.get('result')}" + (f" ({out.get('why_not')})" if out.get("why_not") else "")
         + (f", {out['scorecard']['verdict']}" if out.get("scorecard") else "")
         + f"; {len(out['rounds'])} round(s), ${c['usd']:.4f}, {c['calls']} call(s)")
    return 0


def review(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling review")
    ap.add_argument("--model", default="haiku", help="the template's one model for its AI (model:, else haiku)")
    ap.add_argument("--part-model", type=_model_name, default="",
                    help="review.model: an optional override of --model for the reviewer (empty: none)")
    ap.add_argument("--most", type=int, default=3, help="changes read in one run")
    ap.add_argument("--daily", type=_between(float, 0, 1000), default=10.0,
                    help="ai-daily: modelling's one daily cap, shared with every AI call of the template")
    ap.add_argument("--redesign-daily", type=_optional_amount, default=None,
                    help="redesign.daily: an optional limit within ai-daily on the redesigner and the reviewer (none: unset)")
    ap.add_argument("--timeout", type=float, default=None)
    a = ap.parse_args(argv)
    a.model = a.part_model or a.model
    sys.stdin.read()
    from ...numbers import modeller as md
    from ...numbers import redesign as rd
    from ...numbers import reviewer as rv
    p = keeping("reviewer")
    def room():                                   # read again before each call: anyone else may spend meanwhile
        return rd.room(p, a.daily, sub=a.redesign_daily, by="reviewer", why=True)
    left, words = room()
    if left <= 0:                                 # the cap, before any call: what waits for review stays unwritten
        note(f"reviewer: {words}; nothing is reviewed until tomorrow's allowance")
        return 0
    out = rv.run(p, a.model, a.most, left, md.per_call(a.timeout, a.most), on_call=_said, room=room)
    said = ", ".join(f"{v['id']} {v['verdict'] or 'no verdict: ' + v['why']}" for v in out["verdicts"]) or "nothing waits"
    note(f"reviewer ({a.model}): {said}; ${out['cost']['usd']:.4f}, {out['cost']['calls']} call(s)")
    return 0


def _said(got: dict) -> None:
    """One call's cost, printed as a Claude Code result line as it is spent: the engine adds each to the run's
    (``ergostat.cost.*``), so a run the block's timeout cuts short still says what it spent."""
    import json

    from ...numbers import modeller as md
    print(json.dumps(md.result_line({**got, "calls": 1})), flush=True)


def _near(p, reqs: list[dict]) -> list[dict]:
    """The requests in an order that keeps those about one part, or one file, together: one call sees one
    neighbourhood."""
    def key(r):
        about = str(r.get("about") or "")
        return (str(r.get("where") or "").split(":")[0], about.split(".")[0], about, r.get("raised") or 0.0)
    return sorted(reqs, key=key)


def events(argv: list[str]) -> int:
    """The unexplained events' sensor (unexplained.py): the tally brought up to the record (only what is new read),
    its groups raised or answered as requests; prints the unexplained events now (the ignored left out)."""
    ap = argparse.ArgumentParser(prog="modelling events")
    ap.add_argument("--json", action="store_true", help="the groups, whole, instead of the count")
    a = ap.parse_args(argv)
    from ...numbers import unexplained as ux
    p = project()
    got = ux.sync(p)
    moved = ", ".join(f"{k} {v}" for k, v in got.items() if k in ("raised", "answered", "reopened", "held") and v)
    note(f"events: {got['events']} unexplained in {got['groups']} groups"
         + (f", {got['ignored']} ignored" if got["ignored"] else "") + (f" ({moved})" if moved else ""))
    if a.json:
        import json
        print(json.dumps({"events": got["events"], "groups": ux.groups(p)}, default=str))
    else:
        print(got["events"])
    return 0


def draft(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling draft")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--budget", type=_between(float, 0.01, 50), default=0.5, help="dollars one session may spend")
    ap.add_argument("--most", type=_between(int, 1, 16), default=4, help="event requests given to one session")
    ap.add_argument("--daily", type=_between(float, 0, 1000), required=True,
                    help="ai-daily, dollars a day: modelling's one cap for all its AI")
    ap.add_argument("--timeout", type=float, default=None, help="the block's timeout, in seconds")
    a = ap.parse_args(argv)
    sys.stdin.read()
    from ...numbers import drafter as dr
    p = keeping("drafter")
    out = dr.run(p, a.model, a.budget, a.daily, a.most, max(30.0, 0.9 * a.timeout) if a.timeout else 900.0,
                 on_call=_said)
    note(out["said"])
    return 0


def query(argv: list[str]) -> int:
    """The query drafter from the command line, as the page asks it (POST /api/query/draft): the text on standard input
    (a ``# ... !!make`` line), its draft printed as JSON."""
    ap = argparse.ArgumentParser(prog="modelling query")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--daily", type=_between(float, 0, 1000), required=True)
    ap.add_argument("--system", default="")
    a = ap.parse_args(argv)
    import json

    from ...query import drafter as qd
    from ...web.server import Live
    p = project()
    try:
        out = qd.draft(Live(p), p, {"text": sys.stdin.read(), "system": a.system}, by="cli")
    except (qd.Off, qd.Refused) as e:
        note(str(e))
        return 1
    print(json.dumps(out, default=str))
    return 0 if out.get("ok") else 1


def page(argv: list[str]) -> int:
    """A question answered with a page from the command line, as the page asks it (POST /api/page/draft): the question
    on standard input, answered by ``--rung``'s block alone (else the ladder, lowest first), printed as JSON."""
    ap = argparse.ArgumentParser(prog="modelling page")
    ap.add_argument("--rung", choices=("rule", "program", "narrow-ai", "ai"), default=None)
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--daily", type=_between(float, 0, 1000), default=None)
    ap.add_argument("--system", default="")
    ap.add_argument("--investigate", default="")
    a = ap.parse_args(argv)
    import json

    from ...query import drafter as qd
    from ...query import pagedrafter as pd
    from ...web.server import Live
    p = project()
    ask = {"investigate": a.investigate} if a.investigate else {"question": sys.stdin.read()}
    try:
        out = pd.answer(Live(p), p, {**ask, "system": a.system, "rung": a.rung, "place": "cli"}, by="cli")
    except (qd.Off, qd.Refused) as e:
        note(str(e))
        return 1
    print(json.dumps(out, default=str))
    return 0 if out.get("ok") else 1


def assistant(argv: list[str]) -> int:
    """An ask of the Query page's assistant from the command line, as the page asks it (POST /api/assistant/ask): the
    words on standard input, the page's query in ``--query``; answered at once, its answer printed as JSON."""
    ap = argparse.ArgumentParser(prog="modelling assistant")
    ap.add_argument("--conversation", default="cli000")
    ap.add_argument("--query", default="$system")
    ap.add_argument("--system", default="")
    ap.add_argument("--window", type=float, default=3600.0)
    a = ap.parse_args(argv)
    import json

    from ...query import assistant as qa
    from ...web.server import Live
    p = project()
    ask, code, out = qa.begin(Live(p), p, {"text": sys.stdin.read(), "conversation": a.conversation,
                                           "context": {"query": a.query, "system": a.system}}, a.window, "cli")
    if ask is None:
        note(out.get("error") or "not asked")
        return 1
    qa.work(ask)
    got = next((x for x in qa.asks_of(p, p.model.spec, a.conversation) if x["id"] == out["id"]), {})
    print(json.dumps({**out, "state": got.get("state"), "answer": got.get("answer"), "change": got.get("change")},
                     default=str))
    return 0 if got.get("state") not in (None, "failed") else 1


def promote_pages(argv: list[str]) -> int:
    """The page promoter (query/pagedrafter.py ``promote``): a page kept for one item, re-asked for alike questions at
    its place, proposed for every such page; its log says what it proposed (a program block's lines are events)."""
    argparse.ArgumentParser(prog="modelling promote-pages").parse_args(argv)
    from ...query import pagedrafter as pd
    from ...web.server import Live
    p = project()
    got = pd.promote(Live(p), p)
    for x in got["said"]:
        note(x)
    return 0


def design_pages(argv: list[str]) -> int:
    """The page designer unasked (``pages: auto``, query/pagedesigner.py ``design``): what is due drafted down the ladder,
    at most ``--most`` a day, saved by policy under accept: all or proposed; its log says what it drafted."""
    ap = argparse.ArgumentParser(prog="modelling design-pages")
    ap.add_argument("--daily", type=_between(float, 0, 1000), default=None)
    ap.add_argument("--most", type=_between(int, 0, 1000), default=10)
    a = ap.parse_args(argv)
    from ...query import pagedesigner as pg
    from ...web.server import Live
    p = project()
    got = pg.design(Live(p), p, a.most)
    for x in got["said"]:
        note(x)
    for x in got["drafted"]:
        note(f"{x['trigger']}: {x['of']} ({x.get('rung')})" + (f", saved at /{x['at']}" if x.get("saved") else
             f", proposed ({x['id']})" if x.get("proposed") else f", not saved: {x['not_saved']}" if x.get("not_saved")
             else ""))
    return 0


def draft_roles(argv: list[str]) -> int:
    """The role drafter (``ladder: draft``, ladder/draft/run.py): candidates drafted for the AI roles, replayed, offered;
    prints how many it drafted."""
    ap = argparse.ArgumentParser(prog="modelling draft-roles")
    ap.add_argument("--daily", type=_between(float, 0, 1000), required=True)
    ap.add_argument("--ai", default="false", help="true: programs are drafted by the AI tier (modelling's ai:)")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--programs", choices=("ask", "owner"), default="ask")
    ap.add_argument("--most", type=_between(int, 0, 16), default=1, help="programs drafted a run, at most")
    a = ap.parse_args(argv)
    sys.stdin.read()
    from ...ladder.draft import run as dr
    p = keeping("role-drafter")
    got = dr.run(p, ai=str(a.ai).lower() in ("true", "1", "yes", "on"), model=a.model, daily=a.daily,
                 programs=a.programs, most=a.most, on_call=_said)
    for x in got["drafted"]:
        note(f"role-drafter: {x['role']}: a {x['rung']} drafted ({x['candidate']}): {x['said']}; offered in the Inbox")
    for x in got["tried"]:
        note(f"role-drafter: {x['role']}: not drafted: {x['why']}")
    for x in got["said"]:
        note(f"role-drafter: {x}")
    return 0                                       # (no output: what it drafts is in the record and the Inbox)


def discover_readings(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="modelling discover-readings")
    ap.add_argument("--points", type=_between(int, 12, 5000), default=240)
    a = ap.parse_args(argv)
    from ...numbers import discovery as dv
    p = project()
    with kept("modelling", "discovery") as mem:
        since = mem.get("at")
    print(dv.new_readings(p, p.model.spec, a.points, since, now()))
    return 0


def discover(argv: list[str]) -> int:
    import os
    ap = argparse.ArgumentParser(prog="modelling discover")
    ap.add_argument("--points", type=_between(int, 12, 5000), default=240, help="the steps of the window searched")
    ap.add_argument("--most", type=_between(int, 1, 32), default=4, help="the stocks one search reads, at most")
    ap.add_argument("--free", type=_between(int, 0, 16), default=4, help="the free series given, at most")
    ap.add_argument("--budget", type=_between(float, 1, 3600), default=100.0, help="the seconds of one run's searches")
    ap.add_argument("--search", nargs=argparse.REMAINDER, default=[], help="the search's command (last; else the vendored one)")
    a = ap.parse_args(argv)
    sys.stdin.read()
    from ...numbers import discovery as dv
    p = project()
    search = [x for x in a.search if x] or None
    if search is None and (said := dv.needs_extra()):     # the vendored search lacks its extra: said, nothing installed
        note(f"structure finder: not run: {said}")
        return 1
    todo, why = dv.searches(p, a.points, a.most, a.free, a.budget, now=now())
    for x in why:
        note(f"structure finder: not searched: {x}")
    if not todo:
        note("structure finder: nothing searched" + ("" if why else ": nothing to search"))
        return 0
    with kept("modelling", "discovery") as mem:
        after = mem.get("last")
    run = os.environ.get("ERGOSTAT_RUN") or None
    # One run makes the searches in turn (each system on its own, leaves first), from the one after the last the
    # previous run made, all within the run's budget: each search is given what is left of it; a later one starts
    # only with a quarter of the budget left, else it waits for the next run (at most every discover-every).
    deadline, done, failed, last, until = now() + a.budget, 0, 0, after, None
    order = dv.turn(todo, after)
    for n, (req, info) in enumerate(order):
        left = deadline - now()
        if n and left < a.budget / 4:
            note(f"structure finder: {len(order) - n} search(es) wait for the next run (the budget's "
                 f"{a.budget:g} s is spent): {', '.join(i['key'] for _, i in order[n:])}")
            break
        req["budget"] = round(max(1.0, left), 1)
        where = f"system {info['system']}" if info.get("system") else "the top level"
        began = now()
        answer = dv.search(req, search)
        took = round(now() - began, 1)
        last, until = info["key"], info["until"]
        if answer.get("error"):
            failed += 1
            note(f"structure finder: {where}: the search failed after {took} s ({len(info['stocks'])} stocks, "
                 f"{len(info['free'])} free series): {answer['error']}"[:600])
            continue
        done += 1
        doubted: list[str] = []
        found = dv.findings(answer, info, p.model.spec, why=doubted)
        moved = dv.record(p, found, info, run=run, source=os.environ.get("ERGOSTAT_BLOCK") or dv.BLOCK, now=now())
        note(f"structure finder: {where}: {len(info['stocks'])} stocks ({', '.join(info['stocks'])}); free series: "
             f"{info['free_said']}; {info['steps']} steps of {info['width']:g} s, searched in {took} s: {len(found)} "
             f"found ({moved['found']} new, {moved['still']} again, {moved['gone']} gone)"
             + (f"; not recorded: {'; '.join(doubted)}" if doubted else ""))
    with kept("modelling", "discovery") as mem:          # the sensor counts the readings since this run's window
        mem.update(at=until, run=run, last=last, searched=done, failed=failed)
    return 1 if failed and not done else 0


def main(argv: list[str]) -> int:
    subs = {"requests": requests, "rules": rules, "ai": ai, "redesign": redesign, "review": review, "events": events,
            "draft": draft, "query": query, "page": page, "assistant": assistant, "promote-pages": promote_pages,
            "design-pages": design_pages, "discover": discover, "discover-readings": discover_readings,
            "draft-roles": draft_roles}
    if not argv or argv[0] not in subs:
        print(f"usage: ... modelling {{{','.join(subs)}}} ...", file=sys.stderr)
        return 2
    return subs[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

