"""The drafter (SPEC §12e, *Unexplained events*): an AI agent of the modelling subsystem, on with ``ai: true``, given
the open event requests (``unexplained.py``: events no materialization takes, grouped) and a prompt built from
AGENT-GUIDE §3o's recipe (``library/templates/modelling/drafter.md``). It looks at the events with ergostat's own
commands (``events shape``, ``events query``, ``events kinds``), drafts, tries and reviews (``materialization try``,
``materialization review``) until the review leaves nothing it targets unexplained, and answers with ``draft`` lines: a new
materialization, or an existing one with new kinds of event. Each becomes an ordinary change to the model
(``unexplained.proposal_of``), checked and judged like any (``judge.py``: by what it takes); a change to the
materializations is structure, written by the owner (the review queue, the inbox) unless the policy says otherwise.

Its session may run only those commands, and read and write only its own scratch folder; it changes no file of the
model. Its cost counts against the template's one daily cap, ``ai-daily``, with every other modelling AI call
(``modeller_spend``): a session starts only when its whole budget (``draft-budget``, the most one session may spend: a
per-session ceiling, not a daily one) fits in what is left of it."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

GUIDE = Path(__file__).resolve().parent.parent / "library" / "templates" / "modelling" / "drafter.md"
MOST = 4                    # requests given to one session
TRIES = 2                   # sessions on one request before it waits for the owner


def command_prefix() -> str:
    return f"{sys.executable} -m ergostat"


def tools(scratch: Path) -> list[str]:
    erg = command_prefix()
    return [f"Bash({erg} events:*)", f"Bash({erg} materialization:*)", f"Bash({erg} help:*)", f"Write({scratch}/**)", f"Read({scratch}/**)",
            f"Edit({scratch}/**)"]


def prompt(p, spec, reqs: list[dict], scratch: Path) -> str:
    erg = command_prefix()
    lines = [GUIDE.read_text(encoding="utf-8"), "", "## How you run ergostat here", "",
             f"Every command is `{erg} ...`, run in the model's folder: `{erg} events shape`, "
             f"`{erg} events query \"QUERY\"`, `{erg} events kinds \"QUERY\"`, `{erg} materialization try FILE --name NAME`, "
             f"`{erg} materialization review FILE --name NAME` (each with `--json` for the whole answer). Write your drafts "
             f"in {scratch} (nowhere else).", "", "## The model's materializations", ""]
    own = {n: k for n, k in (spec.items or {}).items() if not n.startswith("ergostat.")}
    for n, k in own.items():
        try:
            d = k.definition()
        except Exception:
            d = {}
        lines.append(json.dumps({"name": n, "query": d.get("query"), "key": d.get("key"),
                                 "kinds": [x.get("name") if isinstance(x, dict) else x for x in (d.get("kinds") or [])][:30]},
                                default=str, ensure_ascii=False))
    if not own:
        lines.append("(none yet)")
    lines += ["", "## The requests (each a group of events no materialization takes)", ""]
    for r in reqs:
        u = r.get("unexplained") or {}
        lines.append(json.dumps({"id": r["id"], "group": r.get("group"), "count": u.get("count"),
                                 "first": u.get("first"), "last": u.get("last"), "examples": u.get("examples"),
                                 "why": u.get("by"), **({"why held": r["why"]} if r.get("why") else {})},
                                default=str, ensure_ascii=False))
    back = sent_back(p, reqs)
    if back:
        lines += ["", "## Your earlier drafts for these requests, sent back (revise each: answer every finding, keep "
                  "what was right; a second send-back is a reject)", ""]
        for b in back:
            lines += [f"### {b['title']} (requests {', '.join(b['requests'])}): {b['how']}", ""]
            lines += [f"- {f}" for f in b["findings"]]
            for n, body in (b.get("drafted") or {}).items():
                lines += ["", f"Its {n}, as you drafted it:", "", "```yaml", str(body)[:6000], "```"]
            lines.append("")
    return "\n".join(lines)


def sent_back(p, reqs: list[dict]) -> list[dict]:
    """The latest change citing each of these requests that did not get through, when the reviewer sent it back or
    rejected it, or the judge failed it, or passed it with findings: ``{id, title, requests, how, findings, drafted,
    found, judged, said}``. What the drafter's next draft answers. ``found``: the same findings as fields (``by``: the
    reviewer or the judge; ``check``; ``part``: the kind of event, field or materialization it is about; ``says``, whole);
    ``judged``: the judge's mechanical checks passed it (the owner may accept it as written); ``said``: why it did
    not get through, in a few words."""
    from . import proposals as pr
    ids = {r["id"] for r in reqs}
    latest: dict[str, tuple[str, str, dict]] = {}
    for pid, (st, f) in pr.changes(p).items():
        for i in set(f.get("explains") or []) & ids:
            at = float(f.get("made") or f.get("created") or 0)
            if i not in latest or at > float(latest[i][2].get("made") or latest[i][2].get("created") or 0):
                latest[i] = (pid, st, f)
    out, seen = [], set()
    for i, (pid, st, f) in latest.items():
        if pid in seen:
            continue
        review = f.get("review") or {}
        v = f.get("verdict") or {}
        jv = v.get("judged") or v
        gs = (jv.get("evidence") or {}).get("findings") or []
        judged = [f"{g.get('materialization')}: {g.get('check')}: {g.get('says')}" for g in gs]
        found = [{"by": "judge", "check": g.get("check") or "", "part": g.get("part") or g.get("materialization") or "",
                  "says": str(g.get("says") or "")} for g in gs]
        name = next(iter(f.get("drafted") or {}), None) or (f.get("title") or pid)
        if review.get("verdict") in ("revise", "reject"):
            how = f"the reviewer said {review['verdict']}" + (f" ({review['summary']})" if review.get("summary") else "")
            findings = [f"{g.get('check')}: {g.get('says')}" for g in review.get("findings") or []] + \
                [f"(the judge's) {x}" for x in judged]
            found = [{"by": "reviewer", "check": g.get("check") or "", "part": g.get("part") or "",
                      "says": str(g.get("says") or "")} for g in review.get("findings") or []] + found
            said = f"the reviewer {'rejected' if review['verdict'] == 'reject' else 'sent back'} the drafter's {name}"
        elif st in ("failed", "rejected"):
            how, findings = "the judge failed it", [str(v.get("why") or "")] + judged
            found = [{"by": "judge", "check": "verdict", "part": name, "says": str(v.get("why") or "")}] + found
            said = f"the judge failed the drafter's {name}"
        elif st in ("refused", "superseded", "sent-back") and (f.get("why") or v.get("why")):
            how, findings = st, [str(f.get("why") or v.get("why"))]
            found = [{"by": "ergostat", "check": st, "part": name, "says": findings[0]}]
            said = f"the drafter's {name} was {st}"
        else:
            continue
        seen.add(pid)
        out.append({"id": pid, "title": f.get("title") or pid, "requests": sorted(set(f.get("explains") or []) & ids),
                    "how": how, "findings": [x for x in findings if x][:10], "drafted": f.get("drafted") or {},
                    "found": [g for g in found if g["says"]], "said": said, "state": st,
                    "judged": jv.get("verdict") == "passed" and bool(f.get("drafted"))})
    return out


def idle(p) -> str:
    """Why a run has nothing to draft, in one line: no events wait for a materialization, or each group's draft waits for the
    judge, the reviewer or the owner, or the group waits for the owner (tried out, or held)."""
    from . import proposals as pr
    from . import requests as rq
    from . import reviewer as rv
    from . import unexplained as ux
    spec = p.model.spec
    mine = [r for r in rq.current(p, ("open", "proposed", "held")) if r.get("source") == ux.SOURCE]
    if not mine:
        return "drafter: nothing to draft: no events wait for a materialization"
    live = {pid: (st, f) for pid, (st, f) in pr.changes(p).items() if st in rq.LIVE}
    where: dict[str, int] = {}
    for r in mine:
        cites = [(st, f) for st, f in live.values() if r["id"] in (f.get("explains") or [])]
        if cites:
            st, f = cites[-1]
            w = ("the judge" if st in ("checked", "testing") else "the reviewer" if rv.unread(spec, f)
                 else "the owner (ergostat inbox)")
            w = f"has a draft waiting for {w}"
            where[w] = where.get(w, 0) + 1
        elif r["state"] == "held":
            n = int((r.get("tried") or {}).get("ai") or 0)
            w = f"is held for the owner (tried {n} times)" if n >= TRIES else "is held for the owner" if r.get("owner") \
                else "is held"
            where[w] = where.get(w, 0) + 1
        else:
            w = f"is {r['state']}"
            where[w] = where.get(w, 0) + 1
    plural = {"has ": "have ", "is ": "are "}
    return "drafter: nothing to draft: " + "; ".join(
        f"{n} group{'s' if n > 1 else ''} " + (next((plural[k] + w[len(k):] for k in plural if w.startswith(k)), w)
                                               if n > 1 else w) for w, n in where.items())


def parse(text: str) -> tuple[list[dict], list[dict]]:
    """The draft lines and the cannot lines of an answer."""
    drafts, cannot = [], []
    for line in str(text or "").splitlines():
        line = line.strip().strip("`").strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("draft"), dict):
            drafts.append(obj["draft"])
        elif isinstance(obj, dict) and obj.get("cannot"):
            cannot.append(obj)
    return drafts, cannot


def run(p, model: str = "haiku", budget: float = 0.5, daily: float = 10.0, most: int = MOST,
        timeout: float = 900.0, on_call=None, by: str = "drafter") -> dict:
    """One run: the open event requests (``most`` at most, the largest first) given to one session within the day's
    cap; its drafts proposed. Returns ``{"proposed", "not_proposed", "cannot", "cost", "requests", "said"}``."""
    from . import improve as im
    from . import modeller as md
    from . import modeller_spend as sp
    from . import requests as rq
    from . import unexplained as ux
    spec = p.model.spec
    for r in ux.open_requests(p):                       # tried out: the owner's, said so in the inbox
        n = int((r.get("tried") or {}).get("ai") or 0)
        if n >= TRIES and (r["state"] != "held" or not r.get("owner")):
            last = sent_back(p, [r])                    # why, in a few words; what was found, whole, as fields
            rq.mark(p, r, "held", (f"{last[0]['said']}, {n} tries" if last else f"the drafter tried it {n} times"),
                    owner=True, findings=last[0]["found"] if last else [], draft=last[0]["id"] if last else None)
    reqs = [r for r in ux.open_requests(p) if int((r.get("tried") or {}).get("ai") or 0) < TRIES]
    reqs = sorted(reqs, key=lambda r: -int((r.get("unexplained") or {}).get("count") or 0))[:most]
    out = {"proposed": [], "not_proposed": [], "cannot": [], "cost": {"usd": 0.0, "calls": 0}, "requests": len(reqs)}
    if not reqs:
        out["said"] = idle(p)
        return out
    scratch = Path(p.dir) / "modelling" / "drafts" / time.strftime("%Y%m%dT%H%M%S")
    scratch.mkdir(parents=True, exist_ok=True)
    text = prompt(p, spec, reqs, scratch)
    try:
        with sp.held(p, budget, daily, by=by) as box:
            got = md.call(text, model, timeout, tools=tools(scratch), budget=budget, cwd=str(spec.root))
            if got.get("error"):                        # a session that failed may have spent its whole budget
                got["usd"] = max(float(got.get("usd") or 0), budget)
            box.append(got)
    except sp.Capped as e:
        out["said"] = f"drafter ({model}): {e}"
        out["capped"] = str(e)
        return out
    out["cost"] = {"usd": float(got.get("usd") or 0), "calls": 1, "tokens_in": got.get("tokens_in") or 0,
                   "tokens_out": got.get("tokens_out") or 0}
    if on_call is not None:
        on_call(got)
    share = round(out["cost"]["usd"] / max(1, len(reqs)), 6)
    if got.get("error"):
        for r in reqs:
            rq.mark(p, r, r["state"], error=got["error"][:500], cost_usd=round(float(r.get("cost_usd") or 0) + share, 6))
        out["said"] = f"drafter ({model}): {got['error']}"[:400]
        return out
    drafts, cannot = parse(got["result"])
    answered: set[str] = set()
    env_by = os.environ.get("ERGOSTAT_BLOCK") or by
    run_id = os.environ.get("ERGOSTAT_RUN") or None
    for d in drafts:
        try:
            raw = ux.proposal_of(p, spec, d)
            r = im.submit(p, env_by, raw, run=run_id)
        except Exception as e:                          # a draft that cannot even be placed: said, the rest proposed
            r = {"status": "not-proposed", "why": f"{type(e).__name__}: {e}", "title": d.get("title") or d.get("name")}
        if r["status"] == "proposed":
            out["proposed"].append(r["id"])
            answered |= {str(i).removeprefix("ergostat.modelling-request/") for i in d.get("requests") or []}
        else:
            out["not_proposed"].append({"title": r.get("title"), "why": r.get("why")})
    gone = {str(c.get("cannot")): str(c.get("why") or "") for c in cannot}
    out["cannot"] = list(gone)
    for r in reqs:
        tried = {**(r.get("tried") or {}), "ai": int((r.get("tried") or {}).get("ai") or 0) + 1}
        cost = round(float(r.get("cost_usd") or 0) + share, 6)
        if r["id"] in answered:
            rq.mark(p, r, r["state"], tried=tried, error=None, cost_usd=cost)
            continue
        if r["id"] in gone:
            why, found = "the drafter cannot answer it", [{"by": "drafter", "check": "cannot", "part": "",
                                                           "says": gone[r["id"]]}]
        elif out["not_proposed"]:
            why, found = "its drafts were not proposed", [{"by": "ergostat", "check": "not-proposed",
                                                           "part": str(x["title"] or ""), "says": str(x["why"] or "")}
                                                          for x in out["not_proposed"]]
        else:
            why, found = "the drafter drafted nothing for it", []
        rq.mark(p, r, "held", f"{why} ({model})", tried=tried, cost_usd=cost, findings=found, draft=None)
    out["said"] = (f"drafter ({model}): {len(out['proposed'])} proposed for {len(reqs)} requests, "
                   f"{len(out['not_proposed'])} not proposed, {len(gone)} it cannot; ${out['cost']['usd']:.4f}")
    return out
