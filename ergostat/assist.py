"""The first move down the ladder: a person helped by an AI (the owner, 2026-11-30: "The first steps, human + AI
assistance, has obvious value ... because I will use it and it will help me"; the ladder's contract).

A role whose block is a person and whose YAML says ``moving: {to: CANDIDATE, phase: assist}`` is **assisted**: on each
Inbox entry it is asked to answer (``person/BLOCK@SEQ``), when the owner opens it, the candidate (a declared block of a
lower rung: never a built-in agent, invariant 12) is asked once, and gives

- **questions you might have**: three to five questions about the entry, shown at once, each opening a page drafted
  to answer it (with the modelling template's ``pages: ask``: the entry's own page, the question asked of the page
  designer, recorded as an ``ergostat.question`` naming who suggested it), else the Query page with it as a
  ``# ... !!make`` line (the query drafter drafts it when run);
- **what it would decide**: its decision and reasons, recorded at once as ``ladder.decided`` (about the role's object
  ``ergostat.ladder/ROLE``), and shown only after the person answers. Their answer (``ergostat block NAME --done N``,
  the Inbox, the MCP) records ``ladder.compared``: whether the two agree.

Held like any agent (invariants 3, 6): it never acts (it has no valve; the person's answer is what acts); it runs only
when an entry of a role in ``assist`` is opened, at most once an entry (its decision's id is the entry's); each call
is counted against modelling's ``ai-daily`` and refused past it; its run and its session are recorded with its rung.
With AI off (no modelling with ``ai: true``) nothing runs and the page says so. ``$ERGOSTAT_AI`` names the command
called in place of ``claude -p`` (the tests' scripted stand-in)."""

from __future__ import annotations

import json
import threading
import time
from urllib.parse import quote

LADDER = "ergostat.ladder"
PER_CALL = 0.25              # dollars one call may spend (its reservation of ai-daily)
SECONDS = 180.0
MOST_QUESTIONS, LEAST_QUESTIONS = 5, 3
AGREEMENT_N = 50             # agreement is said over the last N compared
RUNG_WORDS = {"person": "person", "ai": "AI", "narrow-ai": "narrow AI", "decision": "decision", "program": "program",
              "rule": "rule", "retired": "retired"}
PHASE_WORDS = {"assist": "assisting", "shadow": "shadowing", "approval": "acting, the incumbent approving",
               "check": "retired check"}
_busy: set[str] = set()
_lock = threading.Lock()


def role_item(role: str) -> str:
    return f"{LADDER}/{role}"


def _entry(item: str) -> tuple[str, str, int] | None:
    """An Inbox entry's (kind, block, seq), from its item id (``ergostat.inbox/person/triage@41``) or its own id."""
    key = item.split("ergostat.inbox/", 1)[1] if item.startswith("ergostat.inbox/") else item
    kind, _, rest = key.partition("/")
    block, _, seq = rest.rpartition("@")
    if kind not in ("person",) or not block or not seq.isdigit():
        return None
    return kind, block, int(seq)


def about_of(block: str, seq: int) -> str:
    return f"ergostat.inbox/person/{block}@{seq}"


def assisted(spec, item: str):
    """The person block an entry asks to answer, when its role is moving in ``assist`` to a block: (block, candidate),
    else None."""
    e = _entry(item)
    if e is None or spec is None:
        return None
    b = (getattr(spec, "blocks", None) or {}).get(e[1])
    mv = getattr(b, "moving", None) if b is not None else None
    if b is None or b.type != "person" or mv is None or mv.phase != "assist" or mv.to not in spec.blocks:
        return None
    return b, spec.blocks[mv.to]


def rung_of(spec, name: str) -> str:
    from .claims.record import rung_of as r
    return r(spec, name) or "ai"


def phase_words(spec, block) -> str | None:
    """A role's phase in words: "person, AI assisting"; None when it is not moving."""
    mv = getattr(block, "moving", None)
    if mv is None:
        return None
    mine = RUNG_WORDS.get(rung_of(spec, block.name), block.type)
    if mv.to == "retired":
        return f"{mine}, {PHASE_WORDS.get(mv.phase, mv.phase)}" if mv.phase == "check" else f"{mine}, moving to retired ({mv.phase})"
    theirs = RUNG_WORDS.get(rung_of(spec, mv.to), "AI")
    if mv.phase == "approval":
        return f"{theirs} acting, {mine} approving" + (f" 1 in {round(1 / mv.sample):g}" if mv.sample < 1 else "")
    return f"{mine}, {theirs} {PHASE_WORDS.get(mv.phase, mv.phase)}"


# ---- the record: the decision, the comparison (each one an entry's, by its id: read by id, never a scan)

def _id(kind: str, role: str, about: str) -> str:
    return f"ladder.{kind}:{role}:{about}"


def _get(p, eid: str) -> dict | None:
    e = p.events.get(eid)
    return e if e is not None and e.get("id") == eid else None


def decided(p, role: str, about: str) -> dict | None:
    """The candidate's decision about an entry (``ladder.decided``), or None."""
    return _get(p, _id("decided", role, about))


def compared(p, role: str, about: str) -> dict | None:
    return _get(p, _id("compared", role, about))


def agreement(p, role: str, n: int = AGREEMENT_N) -> tuple[int, int]:
    """(agreed, compared) over the role's last ``n`` comparisons: one indexed read of its object's events."""
    evs = p.events.query(n=n, item=role_item(role), type="ladder.compared")
    return sum(1 for e in evs if (e.get("data") or {}).get("agree")), len(evs)


def agreement_words(p, role: str, n: int = AGREEMENT_N) -> str | None:
    agreed, of = agreement(p, role, n)
    if not of:
        return None
    return f"matched {agreed} of the last {of}" + (f" ({round(100 * agreed / of)}%)" if of >= 5 else "")


def _within(mv, a: float, b: float) -> bool:
    """Whether two amounts agree: within the move's ``within`` (a share of the larger one, when written 10%)."""
    w = float(getattr(mv, "within", 0.0) or 0.0)
    return abs(a - b) <= (w * max(abs(a), abs(b)) if getattr(mv, "share", False) else w)


def compare(p, spec, block, seq: int | None, n: float, by: str = "owner") -> dict | None:
    """The person answered (``done N``): ``ladder.compared`` with the candidate's decision about that ask, when it made
    one. ``seq``: the ask answered (None: the one waiting now)."""
    mv = getattr(block, "moving", None)
    if mv is None or mv.to == "retired":
        return None
    if seq is None:
        from .inbox import entries as en
        last = en.asks(p, block)[-1:]
        if not last or last[0]["answered"] is not None:
            return None
        seq = last[0]["seq"]
    about = about_of(block.name, seq)
    d = decided(p, block.name, about)
    if d is None or compared(p, block.name, about) is not None:
        return None
    theirs = (d.get("data") or {}).get("decision") or {}
    try:
        agree = theirs.get("done") is not None and _within(mv, float(theirs["done"]), float(n))
    except (TypeError, ValueError):
        agree = False
    return p.events.add("ladder.compared", item=role_item(block.name), source="ergostat", id=_id("compared", block.name, about),
                        data={"role": block.name, "about": about, "agree": bool(agree), "phase": mv.phase,
                              "by": mv.to, "decision": theirs, "incumbent": {"decision": {"done": n}, "by": by}})


# ---- asking the candidate

def off_words(spec) -> str | None:
    """Why the candidate cannot be asked (AI off), or None."""
    from .query import drafter as qd
    try:
        qd.ai_of(spec)
    except qd.Off as e:
        return str(e)
    return None


def _brief(spec, block, cand, entry: dict, about: str) -> str:
    prompt = str(cand.params.get("prompt") or "")
    return f"""You are {cand.name}, learning the role "{block.name}" that a person fills now. You do not act: the person
answers. You help them, and your own decision is recorded and compared with theirs.

## Your role, as written
{prompt}

## What the person is asked now
{entry.get('summary') or block.params.get('ask') or ''}
They answer with a number: how much they moved{f" along {entry['flow']}" if entry.get('flow') else ''}{f" ({entry['unit']})" if entry.get('unit') else ''}.
{f"Why it is asked: {entry['why']}" if entry.get('why') else ''}

## What it is about
{about or '(nothing more is known)'}

## Answer
One JSON line, nothing after it:
{{"questions": ["3 to 5 short questions the person might have before answering, each one that a chart or table of
ergostat's record could answer"], "decision": {{"done": N, "why": "your reasons, in one or two sentences"}}}}
"""


def _said(text: str) -> dict | None:
    for raw in reversed((text or "").splitlines()):
        raw = raw.strip().strip("`").strip()
        if raw.startswith("{"):
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict) and isinstance(d.get("decision"), dict):
                return d
    return None


def run(live, p, item: str, by: str = "owner") -> dict:
    """The candidate asked about an entry, once (``POST /api/ladder/assist``): ``{assisted, off?, decided?, ran?, why?}``.
    Nothing runs for an entry of no role in assist, with AI off, or when it decided already."""
    spec = getattr(p.model, "spec", None)
    got = assisted(spec, item)
    if got is None:
        return {"assisted": False}
    block, cand = got
    _, _, seq = _entry(item)
    about = about_of(block.name, seq)
    if decided(p, block.name, about) is not None:
        return {"assisted": True, "decided": True}
    off = off_words(spec)
    if off:
        return {"assisted": True, "off": off}
    from .inbox import entries as en
    entry = next((e for e in en.entries(p) if e["id"] == about.split("/", 1)[1]), None)
    if entry is None:
        return {"assisted": True, "why": "the entry no longer waits"}
    key = f"{block.name}:{about}"
    with _lock:
        if key in _busy:
            return {"assisted": True, "busy": True}
        _busy.add(key)
    try:
        return _ask(live, p, spec, block, cand, entry, about, by)
    finally:
        with _lock:
            _busy.discard(key)


def _ask(live, p, spec, block, cand, entry: dict, about: str, by: str) -> dict:
    from .numbers import modeller, modeller_spend
    from .query import drafter as qd
    from .query.pagedrafter import investigation
    began = time.monotonic()
    model, daily = qd.ai_of(spec)
    model = str(cand.params.get("model") or getattr(spec.agents.get(cand.agent or ""), "model", None) or model)
    rung = rung_of(spec, cand.name)
    try:
        _, context = investigation(live, p, about, {}, block.system or "", 21600.0)
    except Exception:                                # (what it is about is help, never a reason not to ask)
        context = ""
    brief = _brief(spec, block, cand, entry, context)
    run_id = p.events.add("agent.started", item=cand.name, source="ergostat", data={
        "trigger": "assist", "by": by, "kind": "ai" if rung in ("ai", "narrow-ai") else rung, "rung": rung,
        "model": model, "asked": about, "role": block.name, "phase": "assist"})["id"]
    kept = qd.Kept(p, run_id, model, cand.name)
    kept.started(f"assist {block.name} on {about}")
    kept.line("user", brief)
    usd, said, why = 0.0, None, None
    try:
        held = modeller_spend.held(p, PER_CALL, daily, by=cand.name, keep=False) if daily is not None else None
        if held is not None:
            with held as box:
                r = modeller.call(brief, model, timeout=SECONDS, budget=PER_CALL)
                box.append({"usd": r.get("usd")})
        else:
            r = modeller.call(brief, model, timeout=SECONDS, budget=PER_CALL)
        usd = float(r.get("usd") or 0.0)
        if r.get("error"):
            why = f"the AI call failed: {r['error']}"
        else:
            text = str(r.get("result") or "")
            kept.line("assistant", text or "(nothing)", {"input_tokens": int(r.get("tokens_in") or 0),
                                                          "output_tokens": int(r.get("tokens_out") or 0)})
            said = _said(text)
            if said is None:
                why = "its answer was not one JSON line with a decision"
    except modeller_spend.Capped as e:
        why = f"no AI call: {e}"
    except Exception as e:                           # recorded as failed, never left open
        why = f"{type(e).__name__}: {e}"
    ok = said is not None
    decision, questions = {}, []
    if ok:
        d = said["decision"]
        try:
            decision = {"done": float(d.get("done")), "why": str(d.get("why") or "")[:600]}
        except (TypeError, ValueError):
            ok, why = False, "its decision has no number done"
        questions = [str(q).strip()[:200] for q in (said.get("questions") or []) if str(q).strip()][:MOST_QUESTIONS]
    kept.ended(ok, usd, 1, json.dumps({"decision": decision, "questions": questions}) if ok else (why or ""))
    p.events.add("agent.ran" if ok else "agent.failed", item=cand.name, source="ergostat", causedby=run_id, data={
        "exit": 0 if ok else 1, "seconds": round(time.monotonic() - began, 3), "note": None if ok else (why or "")[:300],
        "ai": {"cost_usd": round(usd, 6), "cost": "reported", "model": model, "turns": 1, "items": [kept.item]}})
    if not ok:
        return {"assisted": True, "ran": True, "why": why}
    p.events.add("ladder.decided", item=role_item(block.name), source="ergostat", causedby=run_id,
                 id=_id("decided", block.name, about), data={
                     "role": block.name, "by": cand.name, "rung": rung, "phase": "assist", "about": about,
                     "decision": decision, "run": run_id, "session": kept.item, "questions": questions,
                     "cost": round(usd, 6)})
    return {"assisted": True, "ran": True, "decided": True}


# ---- what the page reads (the model query's ``assist`` and ``questions`` steps)

def answered(p, about: str) -> dict | None:
    """The entry's answer (its ``ergostat.inbox`` item's newest event, once it is not ``asked``), or None."""
    last = p.events.query(n=1, item=about, type="ergostat.inbox.*")
    return last[0] if last and not last[0]["type"].endswith(".asked") else None


def pages_on(spec) -> bool:
    """Whether a question is answered with a page here (the modelling template's ``pages: ask``: its page-drafter)."""
    return "page-drafter" in (getattr(spec, "blocks", None) or {})


def question_link(q: str, system: str = "", about: str | None = None, by: str | None = None, pages: bool = False) -> str:
    """Where a proposed question opens: with pages on, the entry's own page, its page for the question drafted there
    (``?ask=``: the page designer, query/pagedrafter.py, unsaved); else the Query page with it as a ``# ... !!make`` line
    (the query drafter drafts it when run)."""
    if pages and about:
        return f"/{about}?ask=" + quote(q, safe="") + (f"&from={quote(by)}" if by else "")
    text = f"# {q} !!make"
    return "/query?source=model&q=" + quote(text, safe="") + (f"&system={quote(system)}" if system else "")


def rows(p, spec, about: str) -> dict | None:
    """The assist of one entry, as the page reads it: ``{role, candidate, rung, phase, state, said, decision, why, agree,
    agreement, questions, you}``; the decision, why and how the person's own answer compares only once they answered. None: no role in assist."""
    got = assisted(spec, about)
    if got is None:
        return None
    block, cand = got
    _, _, seq = _entry(about)
    about = about_of(block.name, seq)
    rung = rung_of(spec, cand.name)
    out = {"about": about, "role": block.name, "candidate": cand.name, "rung": rung, "phase": phase_words(spec, block),
           "agreement": agreement_words(p, block.name), "questions": []}
    d = decided(p, block.name, about)
    if d is None:
        off = off_words(spec)
        out.update(state="off" if off else "deciding",
                   said=off or f"{cand.name} ({RUNG_WORDS.get(rung, rung)}) is thinking about it…")
        return out
    data = d.get("data") or {}
    out["questions"] = list(data.get("questions") or [])
    ans = answered(p, about)
    if ans is None:
        out.update(state="decided", said=f"{cand.name} ({RUNG_WORDS.get(rung, rung)}) has decided; its decision is shown "
                                         "after you answer.")
        return out
    dec = data.get("decision") or {}
    c = compared(p, block.name, about)
    agree = (c.get("data") or {}).get("agree") if c else None
    mine = ((c.get("data") or {}).get("incumbent") or {}).get("decision", {}).get("done") if c else None
    out.update(state="revealed", decision=f"done {dec.get('done'):g}" if isinstance(dec.get("done"), int | float) else None,
               why=dec.get("why"), agree=agree,
               you=(f"done {mine:g}: {'agreed' if agree else 'not the same'}" if isinstance(mine, int | float) else None),
               said=(f"{cand.name} would have said done {dec.get('done'):g}" if isinstance(dec.get("done"), int | float)
                     else f"{cand.name} decided")
               + (f"; you said {mine:g}: {'agreed' if agree else 'not the same'}" if isinstance(mine, int | float) else ""))
    return out


def post(live, body: bytes) -> tuple[int, dict]:
    """``POST /api/ladder/assist`` ``{item}``: the candidate asked about the entry, once (``run``)."""
    from .webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict) or not isinstance(ask.get("item"), str):
        return 400, {"error": "the request is {item: an Inbox entry's id}"}
    return 200, run(live, live.get(), ask["item"], by=who())
