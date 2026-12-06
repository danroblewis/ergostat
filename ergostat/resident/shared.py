"""One resident agent filling several blocks (owner, 2026-12-05: "treat resident agents like daemons ... they fill
multiple roles, which means they receive events from multiple sources and emit events to multiple places").

``resident:`` on an agent (``agents: NAME: {kind: ai, resident: {...}}``) makes one long-lived Claude Code session fill
every ``ai`` block naming that agent. Its wrapper is one daemon, ``resident.AGENT`` (``python -m
ergostat.resident.wrapper AGENT``), which takes the runs of all its blocks:

- **Woken by any of them.** Each block keeps its own triggers; a run of any of them is handed to the wrapper. Runs that
  arrive together, or while a turn is under way, are taken up together in the next turn: one turn, several runs.
- **One batch, grouped by block.** The turn is given, for each block, what that block alone would be given (``batch.py``:
  its owner's messages, the Inbox's answers to its questions, its goals, its items with what is new for them), under
  the block's name, its role and its valves. A block that was not woken is given too (its items, unwoken): the session
  sees all the work it is responsible for.
- **Its valves are the union of its blocks'**, each attributed to the block that grants it: an action of block B is
  recorded as asked by B (its run this turn, or the turn's first when B was not woken), so every block's actions stay
  its own (invariant 6: measured, bounded, acting only through valves the owner granted).
- **Its claims, answers and cost go to each block's own run**: a status line about an item goes to the run of the block
  whose item it is, an answer to the run whose message it answers, and the turn's cost is shared between the turn's
  runs by what each block was given.
- **It lives on**: its object (``ergostat.resident/AGENT``) holds the session; past ``handoff`` tokens it writes its
  state and a fresh session takes over; a wrapper started again resumes the same conversation (``wrapper.py``)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from . import ASKED, TURN, TURNED, group
from . import batch as bt
from . import inbox as ask_inbox
from .wrapper import HEARTBEATS, PROTOCOL, RESUMED_NOTE, Wrapper, log, say, translate

GATHER = 0.5                # seconds a turn waits for the runs woken with the first (one turn for them all)

SHARED = """
---
You are {name}: one resident session filling {n} blocks of an ergostat control system ({names}). Each block is a role
with its own items, goals and valves; you fill them all, so what one block learns is yours for the others. Each turn
gives you every block's work under its name. Act on a block's items only through that block's valves (named under it);
an action is recorded as that block's.
"""


def role_words(spec, b) -> str:
    try:
        return spec.role(b)
    except Exception:
        return "a block"


def text(batches: dict, runs: dict, name: str, spec) -> str:
    """The merged batch as the session reads it: one message, a section per block (``batch.text``'s body for each)."""
    first = next(iter(batches.values()))
    woke = [f"{n} ({batches[n].why or 'its schedule'})" for n in batches if n in runs]
    lines = [f"Turn {first.turn} of {name}, one session filling {len(batches)} blocks "
             f"(woken by: {', '.join(woke) or 'its schedule'})."]
    for n, batch in batches.items():
        b = spec.blocks[n]
        acts = [f"mcp__actions__{a}" for a in b.params.get("actions") or []]
        lines += ["", f"# Block {n}: {role_words(spec, b)}" + ("" if n in runs else ", not woken this turn")
                  + f"; its valves: {', '.join(acts) or 'none'}"]
        body = bt.text(batch, n).splitlines()[1:-1]          # (its own heading and closing line, said once for all)
        lines += [("#" + x) if x.startswith("## ") else x for x in body]
    lines += ["", "End with one status line for every item above, in any block (done, waiting or declined), as your "
                  "instructions say."]
    return "\n".join(lines)


def shares(total: float | None, weights: dict[str, int]) -> dict[str, float]:
    """A turn's cost shared between its runs by what each block was given (each at least one part)."""
    if not weights:
        return {}
    w = {k: max(1, int(v)) for k, v in weights.items()}
    s = sum(w.values())
    return {k: round(float(total or 0.0) * v / s, 6) for k, v in w.items()}


class Shared(Wrapper):
    """The wrapper of a resident agent: one session, every block naming the agent."""

    def __init__(self, name: str, p=None, now=None):
        super().__init__(name, p, now)
        self.cond = threading.Condition()
        self.waiting_runs: dict[str, dict] = {}      # block → its run's line, waiting for the next turn
        self.turn_runs: dict[str, dict] = {}         # block → its run's line, in the turn under way
        self.stopping = threading.Event()

    # ---- the model

    def blocks(self) -> list:
        bs = group(self.spec, self.name)
        if not bs:
            raise RuntimeError(f"no block filled by resident agent {self.name} in the model")
        return bs

    def block(self):
        return self.blocks()[0]

    def model_of(self, b) -> str:
        a = self.spec.agents.get(self.name)
        return str((a.model if a is not None else None) or b.params.get("model") or "sonnet")

    def system_prompt(self, b, note: str | None) -> str:
        bs = self.blocks()
        parts = [SHARED.format(name=self.name, n=len(bs), names=", ".join(x.name for x in bs)).strip()]
        for x in bs:
            prompt = str(x.params.get("prompt") or "")
            path = self.spec.root / prompt
            if prompt and "\n" not in prompt and path.is_file():
                prompt = path.read_text(encoding="utf-8")
            acts = ", ".join(f"mcp__actions__{a}" for a in x.params.get("actions") or []) or "none"
            parts.append(f"## Block {x.name} ({role_words(self.spec, x)}; its valves: {acts})"
                         + (f"\n{x.description}" if getattr(x, "description", "") else "") + (f"\n\n{prompt}" if prompt else ""))
        return "\n\n".join(parts) + PROTOCOL.format(name=self.name) + (RESUMED_NOTE.format(note=note) if note else "")

    def sandbox_of(self, runs: dict) -> dict | None:
        """The session's sandbox: the first run's, with the valves of every block it fills, each routed to the block
        that grants it (its run this turn, else the turn's first), and its tools and read tools the union of theirs."""
        from ..actions import sandbox as sb
        cfgs = {}
        for n, m in runs.items():
            f = (m.get("env") or {}).get("ERGOSTAT_SANDBOX")
            if f and Path(f).is_file():
                cfgs[n] = sb.load(f)
        if not cfgs:
            return None
        bs = self.blocks()
        lead = next(n for n in (x.name for x in bs) if n in runs)
        base = cfgs.get(lead) or next(iter(cfgs.values()))
        routes, tools, sees = {}, None, []
        for x in sorted(bs, key=lambda x: x.name not in runs):          # (a block woken now first: its run asks)
            for a in x.params.get("actions") or []:
                if a in self.spec.actions and a not in routes:
                    m = runs.get(x.name)
                    routes[a] = {"block": x.name, "run": (m or {}).get("run") or runs[lead].get("run"),
                                 "item": (cfgs.get(x.name) or {}).get("item")}
            t = x.params.get("tools")
            if t is not None:
                tools = list(dict.fromkeys([*(tools or []), *t]))
            from ..actions import sees as sees_
            sees += [s for s in sees_.names(x.params.get("sees")) if s not in sees]
        acts = [self.spec.actions[a] for a in routes]
        cfg = {**base, "block": lead, "run": runs[lead].get("run"), "actions": list(routes), "routes": routes,
               "blocks": [x.name for x in bs], "tools": tools, "sees": sees,
               "waits": [a.wait + a.timeout for a in acts], "resident": self.name}
        stable = self.p.dir / "sandbox" / f"resident-{self.name}.json"
        stable.parent.mkdir(parents=True, exist_ok=True)
        tmp = stable.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=1))
        tmp.replace(stable)
        return {**cfg, "file": str(stable)}

    # ---- the daemon's lines: runs of any of its blocks, taken up together

    def serve_lines(self, inp, worker) -> None:
        loop = threading.Thread(target=self.loop, daemon=True, name="resident-shared")
        loop.start()
        for line in inp:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            op = m.get("op") if isinstance(m, dict) else None
            if op == "item":
                n = self.block_of_run(m)
                with self.cond:
                    if n in self.waiting_runs or n is None:  # (the engine runs a block once at a time: never two)
                        say(decision="no turn: a run of this block waits already", why="one at a time", run=m.get("run"))
                        say(done=1, run=m.get("run"))
                        continue
                    self.waiting_runs[n] = m
                    self.cond.notify_all()
            elif op == "cancel":
                run = m.get("run")
                with self.cond:
                    gone = [n for n, x in self.waiting_runs.items() if x.get("run") == run]
                    for n in gone:
                        self.waiting_runs.pop(n)
                for _ in gone:
                    say(decision="no turn: cancelled before its turn", why="cancelled", run=run)
                    say(done=1, run=run)
                if any(x.get("run") == run for x in self.turn_runs.values()):
                    self.cancel.set()
                    if self.claude is not None:
                        self.claude.kill()
            elif op == "stop":
                break
        self.stopping.set()
        with self.cond:
            self.cond.notify_all()
        loop.join(30)

    def block_of_run(self, m: dict) -> str | None:
        """The block whose run this is: the engine says it in the run's environment (``ERGOSTAT_BLOCK``)."""
        names = {x.name for x in self.blocks()}
        n = (m.get("env") or {}).get("ERGOSTAT_BLOCK")
        return n if n in names else None

    def loop(self) -> None:
        while not self.stopping.is_set():
            with self.cond:
                while not self.waiting_runs and not self.stopping.is_set():
                    self.cond.wait(1.0)
            if self.stopping.is_set():
                break
            gap = self.block().resident.gap
            wait = max(GATHER, gap - (time.time() - self.last_end) if self.last_end else GATHER)
            if wait > GATHER:
                self.live("ready", waiting=round(wait, 1))
            if self.stopping.wait(wait):                  # (the runs woken with it, and those of its gap, join it)
                break
            order = [x.name for x in self.blocks()]
            with self.cond:
                runs = {n: self.waiting_runs.pop(n) for n in order if n in self.waiting_runs}
                for n in list(self.waiting_runs):         # (a block no longer its: given back)
                    say(decision=f"no turn: {n} is no longer filled by {self.name}", why="its model changed",
                        run=self.waiting_runs[n].get("run"))
                    say(done=1, run=self.waiting_runs.pop(n).get("run"))
                self.turn_runs = runs
            if not runs:
                continue
            self.cancel.clear()
            self.run = next(iter(runs.values())).get("run")
            try:
                codes = self.joint(runs)
            except Exception as e:
                import traceback
                log(f"turn {str(self.run)[:8]}: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                for m in runs.values():
                    say(decision=f"the turn failed: {type(e).__name__}: {e}"[:500], why="its wrapper", run=m.get("run"))
                codes = {n: 1 for n in runs}
                self.live("ready", why_not=str(e)[:300])
            for n, m in runs.items():
                say(done=int(codes.get(n, 1)), run=m.get("run"))
            self.run, self.turn_runs = None, {}

    # ---- a turn: every block's batch, one message

    def joint(self, runs: dict) -> dict:
        bs = self.blocks()
        r = bs[0].resident
        now = time.time()
        while self.recent and self.recent[0] < now - 3600:
            self.recent.popleft()
        if len(self.recent) >= r.turns_an_hour:
            for m in runs.values():
                say(decision=f"no turn: {len(self.recent)} turns in the last hour (turns-an-hour: {r.turns_an_hour})",
                    why="its breaker: what waits is given to its next turn", run=m.get("run"))
            return {n: 0 for n in runs}
        before = self._before()
        batches = {b.name: bt.compose(self.p, b, (runs.get(b.name) or {}).get("input") or {}, before) for b in bs}
        news = any(x.news for x in batches.values()) or any(
            batches[n].why in HEARTBEATS and batches[n].items for n in runs)
        if not news:
            first = next(iter(batches.values()))
            for n, m in runs.items():
                say(decision=f"no turn: nothing new since turn {first.turn - 1}",
                    why=f"woken by {batches[n].why or 'its schedule'}; nothing it has not been given", run=m.get("run"))
            return {n: 0 for n in runs}
        cfg = self.sandbox_of(runs)
        words = text(batches, runs, self.name, self.spec)
        lead = next(iter(runs.values())).get("run")
        first = next(iter(batches.values()))
        summary = {"turn": first.turn, "why": ", ".join(f"{n}: {batches[n].why or 'its schedule'}" for n in runs),
                   "seq": max(x.seq for x in batches.values()),
                   "items": [i["id"] for x in batches.values() for i in x.items],
                   "new": sum(x.summary()["new"] for x in batches.values()),
                   "messages": [mid for x in batches.values() for mid in x.summary()["messages"]],
                   "answers": [a for x in batches.values() for a in x.summary()["answers"]],
                   "blocks": {n: {"run": (runs.get(n) or {}).get("run"), "items": [i["id"] for i in x.items]}
                              for n, x in batches.items()}}
        b = bs[0]
        res = None
        for attempt in (0, 1):
            if self.claude is None or not self.claude.alive():
                self.start(b, cfg, lead, resume=attempt == 0 and bool(self._before().get("session_id")))
            self.add(TURN, {**summary, "run": lead, "chars": len(words), "session": self.kept.item}, causedby=lead)
            self.live("busy", run=lead, since=time.time(), batch=summary, turn=first.turn,
                      runs={n: m.get("run") for n, m in runs.items()})
            res = self.claude.turn(words, self.cancel, max(x.timeout or 3600.0 for x in bs))
            if res is not None or self.cancel.is_set() or self.turns_here or attempt:
                break
            why = " | ".join(list(self.claude.err)[-3:]) or "it ended before its first answer"
            log(f"session {self.sid and self.sid[:8]} could not be taken up ({why}): a fresh one from its last state")
            self.drop()
            self.add(TURNED, {"run": lead, "turn": first.turn, "error": f"its session ended: {why}"[:500],
                              "session_id": "", "session": ""}, causedby=lead)
        if res is None:
            why = "cancelled" if self.cancel.is_set() else ("its session ended: " + " | ".join(
                list(self.claude.err)[-3:]) if self.claude else "its session ended")
            self.drop()
            self.add(TURNED, {"run": lead, "turn": first.turn, "error": why[:500],
                              "blocks": summary["blocks"]}, causedby=lead)
            self.live("ready", why_not=why[:300])
            self.last_end = time.time()
            return {n: 1 for n in runs}
        self.turns_here += 1
        return self.ended_joint(runs, batches, summary, res)

    def ended_joint(self, runs: dict, batches: dict, summary: dict, res: dict) -> dict:
        from ..spec import items as its
        bs = self.blocks()
        b = bs[0]
        model = self.model_of(b)
        lead_block = next(iter(runs))
        owner: dict[str, str] = {}                       # an item → the block that was given it
        for n, x in batches.items():
            for i in x.items:
                owner.setdefault(i["id"], n)
        said_to = {m.get("id"): n for n, x in batches.items() for m in x.messages}
        ids = set(owner)
        lines, statuses, asks = translate(str(res.get("result") or ""), ids, self.kept.item if self.kept else None,
                                          model, res.get("_said_in"))
        per: dict[str, list] = {n: [] for n in runs}

        def to(n: str | None) -> str:
            return n if n in runs else lead_block

        for line in lines:
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            if not isinstance(obj, dict):
                per[lead_block].append(line)
                continue
            if isinstance(obj.get("claim"), dict):
                per[to(owner.get(str(obj["claim"].get("about"))))].append(line)
            elif isinstance(obj.get("answer"), dict):
                per[to(said_to.get(obj["answer"].get("message")))].append(line)
            elif isinstance(obj.get("decision"), str):
                head = obj["decision"].split(":", 1)[0].strip()
                per[to(owner.get(head))].append(line)
            else:
                per[lead_block].append(line)
        delta = self.spent(res)
        weights = {n: len(batches[n].items) + len(batches[n].messages) for n in runs}
        cost = shares(delta, weights)
        whole = {k: v for k, v in res.items() if not k.startswith("_")}
        if self.session_usage is not None:
            self.session_usage.add_result({**whole, "total_cost_usd": delta, "num_turns": res.get("num_turns") or 1})
        for n, m in runs.items():
            say(**{**whole, "result": "\n".join(per[n]), "total_cost_usd": cost.get(n, 0.0),
                   "num_turns": res.get("num_turns") or 1}, run=m.get("run"))
        again = []
        for n0, x in batches.items():                    # (each block's questions, its own Inbox entries)
            mine = [a for a in asks if (owner.get(a.get("item") or "") or lead_block) == n0]
            if not mine:
                continue
            for a, was in ask_inbox.sort(self.p, self.spec, self.spec.blocks[n0], mine):
                if was:
                    again.append(was)
                    continue
                run = (runs.get(n0) or runs[lead_block]).get("run")
                self.add(ASKED, {"ask": f"q-{uuid.uuid4().hex[:8]}", "item": a.get("item"), "question": a["question"],
                                 "run": run, "turn": summary["turn"], "block": n0}, causedby=run)
        before = self._before()
        unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
        still, waiting = {}, {}
        for n, x in batches.items():
            r = self.spec.blocks[n].resident
            for i in x.items:
                it = its.one(self.p.events, self.spec, i["id"])
                if it is not None and (not r.states or it.state in r.states):
                    still[i["id"]] = int(unhandled.get(i["id"]) or 0) + 1
                    if i["id"] in statuses:
                        waiting[i["id"]] = statuses[i["id"]]
        missing = sorted(ids - set(statuses))
        context = int(res.get("_context") or 0)
        lead = runs[lead_block].get("run")
        blocks = {n: {**v, "cost_usd": cost.get(n, 0.0)} for n, v in summary["blocks"].items()}
        self.add(TURNED, {"run": lead, "turn": summary["turn"], "turns": 1, "cost_usd": round(delta or 0.0, 6),
                          "tokens": res.get("usage"), "context": context, "statuses": statuses,
                          "unhandled": still, "waiting": waiting, "blocks": blocks,
                          "seconds": round((res.get("duration_ms") or 0) / 1000, 1),
                          **({"unsaid": missing} if missing else {}), **({"asked_again": again} if again else {}),
                          "error": bool(res.get("is_error")),
                          "session": self.kept.item if self.kept else None, "session_id": self.sid}, causedby=lead)
        self.last_end = time.time()
        self.recent.append(self.last_end)
        if context >= b.resident.handoff and not res.get("is_error"):
            self.handoff(lead, b, context)
        self.live("ready", turn=summary["turn"], context=context,
                  last={"run": lead, "turn": summary["turn"], "cost_usd": delta, "statuses": len(statuses),
                        "at": self.last_end, "blocks": list(runs)})
        code = 1 if res.get("is_error") else 0
        return {n: code for n in runs}

    def close(self, why: str) -> None:
        self.stopping.set()
        super().close(why)
