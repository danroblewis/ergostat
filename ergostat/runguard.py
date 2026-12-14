"""The run guard (SPEC §9.1, *Failed runs in a row*): what the engine does when a block's runs keep ending in an error.

**The back-off, every block.** After a run of a block the engine started (its goal's command, its schedule, its events)
ends in an error, the next run of it the engine would start waits ``FIRST`` (5 s), doubled for each error in a row, at
most ``MOST`` (15 min): 5 s, 10 s, 20 s ... 15 min, never a fixed second. A run that ends well starts the count afresh.
An item's runs are bounded as before by its attempts (``takes:``), each item's own.

**The AI guard.** An AI-spending block (``type: ai``, a block whose agent is ``kind: ai``, or one whose failed runs spent
AI, as the modelling tiers' and the page designer's do) is held after ``FAILS`` (3) runs in a row that end in an error:
exited non-zero, failed, or refused output (every line it printed refused, nothing taken). (A run that spent money and
changed nothing is not counted: an AI block that looks and finds nothing to do is common and healthy, and cannot be told
cheaply from one that is stuck.) While held no run of it starts, on any trigger, nor does it take an item; the hold is
an engine fault, ``block/NAME/guard`` (``ergostat.fault.started``: which block, how many failed runs, what they cost,
the last error), and it lifts when:

- its definition or prompt changes (a hash of the block as written, its agent and its prompt's text, kept with the
  hold): the change is what may fix it. A model reload that leaves the block as it was does not lift it (nor does the
  engine's restart): that would only spend ``FAILS`` more runs on what failed already;
- the owner resumes it (``ergostat block NAME --resume``: ``block.resumed``, by the owner): ``FAILS`` runs afresh;
- under ``accept: all``, by policy after a cool-down of ``COOL`` (15 min) doubled for each policy resume in the 24 hours
  before (15, 30, 60, 120 min), at most ``RESUMES`` (4) a day, as a tripped breaker is reset (inbox/policy.py): each a
  ``block.resumed`` by policy saying which of how many. A resume by policy is one run's trial: if it fails too the
  block is held again at once. Without ``accept: all`` no cool-down lifts it: an AI that fails three times in a row
  is the owner's to look at, and nothing more is spent until they do.

What an engine knows of the hold is the fault itself (read back from ``faults.json`` when it starts, so a hold outlives
the engine); the errors in a row are counted in memory."""

from __future__ import annotations

import hashlib
import json
import threading
import time

from . import oldwords

FAILS = 3                 # runs in a row ending in an error that hold an AI-spending block
FIRST, MOST = 5.0, 900.0  # the back-off between failed runs: the first wait, doubled each error, at most this
COOL = 900.0              # under accept: all, the first cool-down before a resume by policy, doubled for each
RESUMES = 4               # resumes by policy in DAY, then the owner's
DAY = 86400.0
RESUMED = "block.resumed"
POLICY = "by policy (accept: all)"


def part_of(name: str) -> str:
    return f"block/{name}/guard"


def wait(n: int) -> float:
    """The back-off after ``n`` errors in a row (0: none)."""
    return 0.0 if n <= 0 else min(FIRST * 2 ** (n - 1), MOST)


def human(s: float) -> str:
    return f"{s:g} s" if s < 60 else f"{s / 60:g} min" if s < 3600 else f"{s / 3600:g} h"


def definition(spec, b) -> str:
    """A short hash of the block as written, its agent, and its prompt's text: what a change to may fix it."""
    from .numbers.version import _plain
    prompt = str(b.params.get("prompt") or "")
    try:
        path = spec.root / prompt
        text = path.read_text(encoding="utf-8") if prompt and "\n" not in prompt and path.is_file() else prompt
    except (OSError, ValueError, TypeError):
        text = prompt
    agent = getattr(spec, "agents", {}).get(b.agent or "")
    data = [_plain(b), _plain(agent), text]
    return hashlib.sha256(oldwords.hashed_json(data).encode()).hexdigest()[:12]


def error_of(data: dict, failed: bool) -> str | None:
    """Why a run's end is an error, or None: failed (its note), or every line it printed refused."""
    if failed:
        return str(data.get("note") or f"exited {data.get('exit')}")
    taken = sum(int(data.get(k) or 0) for k in ("openings", "commands", "decisions", "events"))
    if int(data.get("refused") or 0) and not taken and not data.get("moved"):
        return f"its output refused ({data['refused']} line(s)), nothing taken"
    return None


def ai_spender(spec, b) -> bool:
    from . import aihold
    return aihold.rung_held(spec, b)


class Guard:
    """The engine's, one for its life: ``ended`` after each run, ``backoff`` and ``held`` before one starts."""

    def __init__(self, eng):
        self.e = eng
        self.lock = threading.Lock()
        self.rows: dict[str, dict] = {}       # block → its errors in a row: n, cost, last, ai, at, said
        self.looked: set[tuple] = set()       # (block, held_at) whose resume in the record was looked for

    # ---- a run's end

    def ended(self, b, spec, data: dict, failed: bool) -> None:
        """A run of ``b`` ended (its ``agent.ran`` or ``agent.failed`` written, ``data`` its end's): counted."""
        if data.get("held"):                                   # the provider's usage limit: neither (aihold.py)
            return
        why = error_of(data, failed)
        if why is None:
            with self.lock:
                self.rows.pop(b.name, None)
            return
        ai = data.get("ai") or {}
        with self.lock:
            r = self.rows.setdefault(b.name, {"n": 0, "cost": 0.0, "ai": False, "most": FAILS})
            r["n"] += 1
            r["cost"] += float(ai.get("cost_usd") or 0.0)
            r["ai"] = r["ai"] or bool(ai)
            r["last"], r["at"] = why[:300], time.time()
            r.pop("said", None)
            hold = (ai_spender(spec, b) or r["ai"]) and r["n"] >= r["most"]
            n, cost = r["n"], r["cost"]
        if hold:
            self.hold(b, spec, n, cost, why)

    def hold(self, b, spec, n: int, cost: float, last: str) -> None:
        from .inbox import policy
        now = time.time()
        words = (f"{b.name}: held after {n} failed run{'s' if n != 1 else ''} in a row, which cost ${cost:.2f}; the "
                 f"last: {last[:200]}. No run of it starts until its definition or prompt changes, or you resume it "
                 f"(ergostat block {b.name} --resume)")
        about = {"about": f"ergostat.agent/{b.name}", "block": b.name, "runs": n, "cost_usd": round(cost, 4),
                 "last": last[:300], "definition": definition(spec, b), "held_at": now}
        if policy.on(spec):
            k, cool = self.resumes(b.name, now)
            if k < RESUMES:
                at = now + cool
                about["retry_at"] = at
                words += (f"; accept: all resumes it at {time.strftime('%H:%M', time.localtime(at))}, after a "
                          f"cool-down of {human(cool)} (resume {k + 1} of at most {RESUMES} in 24 hours)")
            else:
                words += f"; accept: all resumed it {RESUMES} times in 24 hours: it is left to you"
        self.e.faults.failed(part_of(b.name), words, f"{b.name}'s runs", about)

    # ---- before a run starts

    def failing(self, name: str) -> int:
        """Its runs ended in an error in a row (0: its last ended well): an auto-paced block is paced by its clock again
        while it is failing (spec/pacing.py)."""
        with self.lock:
            r = self.rows.get(name)
            return int(r["n"]) if r else 0

    def backoff(self, name: str, now: float | None = None) -> float:
        """Seconds the next run of ``name`` the engine starts waits yet (0: none); said once a wait."""
        with self.lock:
            r = self.rows.get(name)
            if not r:
                return 0.0
            left = r["at"] + wait(r["n"]) - (time.time() if now is None else now)
            if left <= 0:
                return 0.0
            said = not r.get("said")
            r["said"] = True
        if said:
            self.e.say(f"{name}: {r['n']} failed run(s) in a row: the next waits {human(wait(r['n']))}")
        return left

    def held(self, b, spec, now: float | None = None) -> dict | None:
        """The hold standing on ``b`` (its fault), or None: lifted here when its definition changed, the owner resumed
        it while no engine followed, or accept: all's cool-down has passed."""
        f = self.e.faults.open.get(part_of(b.name))
        if not f or "held_at" not in f:
            return None
        now = time.time() if now is None else now
        if f.get("definition") != definition(spec, b):
            self.lift(b.name, "its definition or prompt changed")
            return None
        key = (b.name, f["held_at"])
        if key not in self.looked:
            self.looked.add(key)
            got = self.e.p.events.query(n=1, item=b.name, type=RESUMED)
            if got and got[-1]["time"] > float(f["held_at"]) and not (got[-1].get("data") or {}).get("policy"):
                self.lift(b.name, "resumed by the owner")
                return None
        from .inbox import policy
        if policy.on(spec):
            k, cool = self.resumes(b.name, now)
            if k < RESUMES and now >= float(f["held_at"]) + cool:
                self.e.p.events.add(RESUMED, item=b.name, source="ergostat",
                                    data={"policy": POLICY, "note": POLICY, "resume": k + 1, "most": RESUMES,
                                          "cooldown": cool, "runs": f.get("runs"), "cost_usd": f.get("cost_usd")})
                self.lift(b.name, f"resumed {POLICY} after {human(cool)} (resume {k + 1} of at most {RESUMES} in 24 "
                                  f"hours): its next run tries again", trial=f)
                return None
        return f

    def resumes(self, name: str, now: float) -> tuple[int, float]:
        """How many times policy resumed ``name`` in the DAY before ``now``, since the owner's own last resume, and the
        cool-down its next waits (``COOL`` doubled for each)."""
        n = 0
        for x in reversed(self.e.p.events.query(n=RESUMES, item=name, type=RESUMED)):   # (newest first)
            if not (x.get("data") or {}).get("policy") or x["time"] < now - DAY:
                break
            n += 1
        return n, COOL * 2 ** n

    # ---- lifted

    def resumed(self, name: str, e: dict) -> None:
        """``block.resumed`` followed in the record: the owner's lifts the hold (a policy's was lifted where written)."""
        if (e.get("data") or {}).get("policy"):
            return
        if part_of(name) in self.e.faults.open:
            self.lift(name, "resumed by the owner")
        else:
            with self.lock:
                self.rows.pop(name, None)                     # (and its back-off: the owner asked it to go on)

    def lift(self, name: str, why: str, trial: dict | None = None) -> None:
        """The hold ends: its fault cleared, said why. A trial (policy's resume; ``trial`` the hold it ends) is one run:
        failing, held again, its errors and their cost counted on from the hold's."""
        with self.lock:
            if trial is not None:
                n = int(trial.get("runs") or FAILS)
                self.rows[name] = {"n": n, "cost": float(trial.get("cost_usd") or 0.0), "ai": True, "most": n + 1,
                                   "last": "", "at": 0.0}
            else:
                self.rows.pop(name, None)
        self.e.say(f"{name}: no longer held: {why}")
        self.e.faults.ok(part_of(name))
