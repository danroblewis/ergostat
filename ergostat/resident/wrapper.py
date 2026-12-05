"""A resident's wrapper (``python -m ergostat.resident.wrapper NAME``): the daemon (SPEC §9.7) its block's runs are
handed to. It keeps one Claude Code session in streaming mode (``claude -p --input-format stream-json
--output-format stream-json --verbose``, ``--session-id`` when it starts one, ``--resume`` when it takes one up
again), and makes each run a **turn**:

- **Busy or ready.** A turn is a run, and a block never runs twice at once, so while a turn is under way what would
  wake it waits in the record (its events, a level moving, the owner's messages, the Inbox's answers); when the turn
  ends, the engine's next run takes all of it as one batch. The record is the queue: nothing waits in memory, and a
  wrapper killed loses nothing.
- **The batch** is worked out from the model (``batch.py``): the state of its work, not the events that woke it. A
  wake with nothing new is no turn (said as a decision; it costs nothing).
- **The turn's end**: its result is handed back as the run's (its cost and tokens counted as any AI run's, the cost
  this turn's alone: Claude Code reports the process's running total); its status lines are read into claims (a
  ``done`` or a ``state`` named: checked against the record after the run), decisions and asks (the Inbox).
- **Handoff**: once the session's context passes ``handoff:`` tokens, it is asked to write its state; the state is
  recorded on its object (``ergostat.resident.handoff``) and the next turn starts a fresh session from it. A wrapper
  started again (a crash, an engine restart, its block changed) resumes the same session (``--resume``); a session
  that cannot be resumed is started fresh from the last state written.
- **Its actions** are the block's ``actions:``, served to the session by ergostat's MCP server, which reads the file
  this wrapper rewrites for each turn (the run asking is the turn's)."""

from __future__ import annotations

import argparse
import collections
import json
import os
import queue
import shlex
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import inbox as ask_inbox
from . import ASKED, HANDOFF, STARTED, STOPPED, TURN, TURNED, item_of, write_live
from . import batch as bt
from . import protocol
from ..costs.meter import Meter
from .rounds import TICK, Rounds

HEARTBEATS = ("heartbeat", "schedule")   # a wake that gives again what stays unhandled, nothing new needed
INTERRUPT_GRACE = 5.0       # seconds a turn interrupted at its cap is given to end before it is killed
STARTUP = 120.0             # seconds a turn waits for the session's first line before it is taken for dead
MOST_NOTE = 12_000          # characters of a handoff's state kept

PROTOCOL = """

---
You are {name}, a resident agent in an ergostat control system: one long-lived session that fills a controller's role,
like a teammate who stays. Ergostat gives you each turn as one message: the state of the work you are responsible for,
worked out from the record (not a list of events), with what is new since your last turn. An item you leave unhandled
comes back in the next turn, with how many turns it has waited.

You change the world only through your tools: the valves the owner granted you (mcp__actions__NAME). Nothing else
acts. A valve that is refused or held is said in its answer: do not work round it.

End every turn with JSON lines, one per item in the turn, each on a line of its own:
{{"status": {{"item": "ID", "is": "done", "state": "the state it is in now", "says": "what you did"}}}}
{{"status": {{"item": "ID", "is": "waiting", "on": "who or what", "state": "its state now, when you moved it", "says": "why"}}}}
{{"status": {{"item": "ID", "is": "declined", "says": "why you will not act on it"}}}}
"done" and a "state" you name are checked against the record after your turn: say done only once a valve said it ran,
and name the state the item is in because of it.
A question only the owner can answer: {{"ask": {{"item": "ID", "question": "a yes or no question"}}}}. It goes to the
owner's Inbox (approve is yes, deny is no, with a note); the item then waits on the owner and the answer comes in a
later turn. Do not stop the other work for it. Ask a question once: each turn lists your questions still waiting, and
one asked again is not sent again.
A message from the owner: answer it with {{"answer": {{"message": "ergostat.message/ID", "says": "..."}}}}.
Nobody answers mid-turn: decide, act, say what you did, and end the turn.
"""

HANDOFF_PROMPT = """Your context has grown to about {tokens} tokens, so this session ends here and a fresh one takes over
from what you write now. Write your working state for your successor, plain text under 500 words, no JSON lines:
what you are tracking and why, decisions made and their reasons (canonical choices among duplicates, what you sent
back), what you promised to whom, what waits on whom, and what you have learned about how this factory behaves."""

RESUMED_NOTE = "\n\n## Where your predecessor left off\n\n{note}\n"


def say(**line) -> None:
    with _OUT:
        sys.stdout.write(json.dumps(line, default=str) + "\n")
        sys.stdout.flush()


_OUT = threading.Lock()


def log(text: str) -> None:
    sys.stderr.write(f"{time.strftime('%H:%M:%S')} {text}\n")
    sys.stderr.flush()


class Claude:
    """One Claude Code process in streaming mode: a user message in, its stream read until the turn's result."""

    def __init__(self, args: list[str], env: dict, cwd: str, model: str | None = None):
        self.model = model
        self.meter = Meter(model)             # this turn's spend so far (costs/meter.py): reset at each turn
        self.stopped: dict | None = None      # this turn's stop at its cap: {cap, metered, pending, killed}
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, env=env, cwd=cwd, start_new_session=True)
        self.lines: queue.Queue = queue.Queue()
        self.err: collections.deque = collections.deque(maxlen=40)
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._errors, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _errors(self) -> None:
        for line in self.proc.stderr:
            self.err.append(line.rstrip())
            log(f"claude: {line.rstrip()}")

    def alive(self) -> bool:
        return self.proc.poll() is None

    def turn(self, text: str, cancel: threading.Event, timeout: float, cap: float | None = None) -> dict | None:
        """The turn's result message, with ``_context`` (the tokens its last request held) and ``_assistant`` (how
        many assistant messages it had); None when the process ended, was cancelled or ran out of time first. Its
        streamed usage is metered (``self.meter``); at ``cap`` dollars it is interrupted, and killed when no result
        comes within ``INTERRUPT_GRACE`` seconds: ``self.stopped`` then says so, and the result (the interrupt's, or
        None after a kill) is returned with ``_stopped``."""
        self.meter, self.stopped = Meter(self.model), None
        try:
            self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            return None
        end, context, n, seen = time.monotonic() + timeout, 0, 0, False
        while True:
            if cancel.is_set():
                return None
            if self.stopped is not None and time.monotonic() > self.stopped["at"] + INTERRUPT_GRACE:
                self.kill()                      # (no result after the interrupt: its process group ended)
                self.stopped["killed"] = True
                return None
            left = end - time.monotonic()
            if left <= 0 or (not seen and time.monotonic() > end - timeout + STARTUP and not self.alive()):
                return None
            try:
                line = self.lines.get(timeout=min(0.5, left))
            except queue.Empty:
                continue
            if line is None:
                return None
            seen = True
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            self.meter.add(d)
            if d.get("type") == "assistant":
                n += 1
                u = (d.get("message") or {}).get("usage") or {}
                ctx = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                       "cache_creation_input_tokens", "output_tokens"))
                context = ctx or context
                if cap is not None and self.stopped is None:
                    spent = self.meter.usd()
                    if spent is not None and spent >= cap:
                        self.stopped = {"cap": round(float(cap), 6), "metered": spent, "pending": self.meter.pending(),
                                        "at": time.monotonic(), "killed": False}
                        self.interrupt()
            elif d.get("type") == "result":
                got = {**d, "_context": context, "_assistant": n}
                return {**got, "_stopped": "cap"} if self.stopped is not None else got

    def interrupt(self) -> None:
        """Claude Code's stream-json interrupt: the turn ends with a result and its conversation stays whole."""
        try:
            self.proc.stdin.write(json.dumps({"type": "control_request", "request_id": f"req_{uuid.uuid4().hex[:12]}",
                                              "request": {"subtype": "interrupt"}}) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass

    def close(self) -> None:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.kill()

    def kill(self) -> None:
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(5)
        except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def translate(text: str, items: set[str], session: str | None, model: str | None) -> tuple[list[str], dict, list]:
    """A turn's result text read: the lines the run gives the engine (its status lines as claims or decisions, its
    claims and answers marked with the session), what it said of each item, and its asks."""
    lines, statuses, asks = [], {}, []
    for raw in (text or "").splitlines():
        s = raw.strip()
        obj = protocol.read(raw)
        if obj is None:
            if s and not s.startswith("{"):       # (a line of JSON it quoted across lines, a tool's answer: its words,
                lines.append(raw)                 # never a line for the engine to refuse)
            continue
        if isinstance(obj.get("status"), dict):
            got = protocol.status(obj)
            if got is None:
                lines.append(json.dumps({"decision": f"a status not read: {s[:200]}",
                                         "why": 'a status names an item and is done, waiting or declined'}))
                continue
            it, rec = got
            how = rec["is"]
            statuses[it] = rec
            words = protocol.words(it, rec)
            if rec.get("state"):
                lines.append(json.dumps({"claim": {"says": words, "about": it, "check": {"state": rec["state"]},
                                                   **({"session": session} if session else {}),
                                                   **({"model": model} if model else {})}}))
            else:
                lines.append(json.dumps({"decision": words, "why": rec.get("says") or how}))
            if how == "waiting" and str(rec.get("on") or "").lower() in ("owner", "the owner", "you"):
                asks.append({"item": it, "question": rec.get("says") or f"{it}: what should I do?", "implied": True})
            continue
        if isinstance(obj.get("ask"), dict):
            a = obj["ask"]
            q = str(a.get("question") or "").strip()
            if q:
                asks.append({"item": str(a.get("item") or "") or None, "question": q[:1000]})
            continue
        if isinstance(obj.get("claim"), dict):
            obj["claim"] = {**obj["claim"], **({"session": session} if session else {}),
                            **({"model": model} if model else {})}
        elif isinstance(obj.get("answer"), dict) and session:
            obj["answer"] = {**obj["answer"], "session": session}
        lines.append(json.dumps(obj))
    explicit = {a["item"] for a in asks if not a.get("implied")}
    asks = [a for a in asks if not a.get("implied") or a["item"] not in explicit]
    for a in asks:                                   # an ask leaves its item waiting on the owner
        if a.get("item") and a["item"] not in statuses:
            statuses[a["item"]] = {"is": "waiting", "on": "owner", "says": a["question"][:500]}
    return lines, statuses, asks


class Wrapper(Rounds):
    def __init__(self, name: str, p=None, now=None):
        from ..session import open_project
        self.name = name
        self.p = p if p is not None else open_project()
        self.now = now or time.time             # its clock (a test moves it): warm, idle, keep, waits
        self.lanes: dict = {}                    # a resident of many: each session's process (rounds.Lane)
        self.lost: set[str] = set()              # sessions whose conversation could not be taken up
        self.put_off: set[str] = set()           # sessions whose turn was put off last round: first next round
        self.recent_slot: dict[str, list] = {}   # each key's turns (its share of turns-an-hour)
        self.processes_seen = 0                  # the most Claude processes it had open at once
        self.claude: Claude | None = None
        self.kept = None                         # its session's item (sessionlog.Kept)
        self.sid: str | None = None
        self.base = 0.0                          # what the process reported spent so far (its running total)
        self.cancel = threading.Event()
        self.run: str | None = None
        self.turns_here = 0                      # turns this process took on this session
        self.last_end = 0.0
        self.recent: collections.deque = collections.deque()
        self.lock = threading.Lock()
        self.session_usage = None
        self.stop_note = ""                      # what its next turn is told first, after one stopped at its cap
        self.live_now: dict = {}
        self.live("ready" if self._before().get("session_id") else "starting")

    # ---- the model and the record

    @property
    def spec(self):
        return self.p.model.spec

    def block(self):
        b = self.spec.blocks.get(self.name)
        if b is None or getattr(b, "resident", None) is None:
            raise RuntimeError(f"no resident block {self.name} in the model")
        return b

    def model_of(self, b) -> str:
        return str(b.params.get("model") or (self.spec.agents[b.agent].model if b.agent in self.spec.agents
                                             and self.spec.agents[b.agent].model else "") or "sonnet")

    def add(self, type: str, data: dict, causedby: str | None = None) -> dict:
        return self.p.events.add(type, item=item_of(self.name), source="ergostat", causedby=causedby, data=data)

    def _before(self) -> dict:
        try:
            return bt.prior(self.p, self.name)
        except Exception:
            return {}

    def live(self, state: str, **more) -> None:
        passing = ("why_not", "waiting", "handing_off") + (() if state == "busy" else ("run", "since", "batch"))
        kept = {k: v for k, v in self.live_now.items() if k not in passing}
        self.live_now = {**kept, "name": self.name, "pid": os.getpid(), "state": state,
                         "session": self.kept.item if self.kept else kept.get("session"),
                         "session_id": self.sid or kept.get("session_id"), **more}
        try:
            write_live(self.p.dir, self.name, self.live_now)
        except OSError as e:
            log(f"its live state: {e}")

    # ---- the session

    def system_prompt(self, b, note: str | None) -> str:
        prompt = str(b.params.get("prompt") or "")
        path = self.spec.root / prompt
        if prompt and "\n" not in prompt and path.is_file():
            prompt = path.read_text(encoding="utf-8")
        return prompt + PROTOCOL.format(name=self.name) + (RESUMED_NOTE.format(note=note) if note else "")

    def sandbox(self, env: dict) -> dict | None:
        """This turn's sandbox (what the engine made ready for the run) copied to the session's own file, which its
        actions server reads at each call: the run asking is this turn's."""
        f = env.get("ERGOSTAT_SANDBOX")
        if not f or not Path(f).is_file():
            return None
        from ..actions import sandbox as sb
        cfg = {**sb.load(f), "resident": self.name}
        stable = self.p.dir / "sandbox" / f"resident-{self.name}.json"
        stable.parent.mkdir(parents=True, exist_ok=True)
        tmp = stable.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=1))
        os.replace(tmp, stable)
        return {**cfg, "file": str(stable)}

    def start(self, b, cfg: dict | None, run: str, resume: bool) -> None:
        from .. import sessionlog
        from ..costs import ai as costs_ai
        from ..session import claude_command, transcript_of
        before = self._before()
        model = self.model_of(b)
        sid = before.get("session_id") if resume else None
        how = "resume" if sid else ("handoff" if before.get("note") else "fresh")
        sid = sid or str(uuid.uuid4())
        cmd, env = claude_command(self.p.dir)
        env = {k: v for k, v in env.items() if k not in ("ERGOSTAT_RUN", "ERGOSTAT_ITEM", "ERGOSTAT_LEASE",
                                                        "ERGOSTAT_EVENT", "ERGOSTAT_MAX_COST", "ERGOSTAT_JOURNAL")}
        cwd = (cfg or {}).get("workdir") or str(self.spec.root)
        item = before.get("session") if how == "resume" and before.get("session") else \
            f"session/{self.name}-{sid[:8]}"
        args = [*cmd, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--model", model]
        args += ["--resume", sid] if how == "resume" else ["--session-id", sid]
        args += ["--append-system-prompt", self.system_prompt(b, before.get("note") if how != "resume" else None)]
        if cfg:
            from ..actions import sandbox as sb
            args += sb.flags(cfg, item)
            env.update(sb.env(cfg))
            env["ERGOSTAT_SANDBOX"] = cfg["file"]
        env["ERGOSTAT_SESSION"] = item
        env["ERGOSTAT_SESSION_ROLE"] = self.name
        self.kept = sessionlog.Kept(self.p, item, self.name, model=model, run=run, block=self.name, cwd=cwd, env=env,
                                    sid=sid, keep=how == "resume")
        if how == "resume":
            self.kept._stop = self.kept.copy.follow()
        else:
            self.kept.started(resident=self.name, how=how)
        self.sid, self.base, self.turns_here = sid, 0.0, 0
        self.session_usage = costs_ai.Usage(model)
        log(f"session {sid[:8]} ({how}) in {cwd}: {shlex.join(args[:12])} ...")
        self.claude = Claude(args, env, cwd, model=model)
        self.add(STARTED, {"session": item, "session_id": sid, "how": how, "model": model,
                           "transcript": str(transcript_of(sid, cwd, env=env))}, causedby=run)

    def end_session(self, why: str, result: dict | None = None) -> None:
        if self.claude is not None:
            self.claude.close()
        if self.kept is not None:
            try:
                self.kept.ended(result, None if result else why, self.session_usage.record() if self.session_usage
                                else None)
            except Exception as e:
                log(f"its session's end: {e}")
        self.claude, self.kept = None, None

    def drop(self) -> None:
        """The process ended or was killed mid-turn: let it go, the session resumed at the next turn."""
        if self.claude is not None:
            self.claude.kill()
        if self.kept is not None and self.kept._stop is not None:
            self.kept._stop()
            self.kept._stop = None
        self.claude = None

    # ---- a turn

    def handle(self, m: dict) -> None:
        run = m.get("run")
        self.run = run
        self.cancel.clear()
        try:
            code = self.turn(run, m.get("input") or {}, m.get("env") or {})
        except Exception as e:
            import traceback
            log(f"turn {str(run)[:8]}: {type(e).__name__}: {e}\n{traceback.format_exc()}")
            say(decision=f"the turn failed: {type(e).__name__}: {e}"[:500], why="its wrapper", run=run)
            code = 1
            self.live("ready", why_not=str(e)[:300])
        self.run = None
        say(done=int(code), run=run)

    def turn(self, run: str, ctx: dict, env: dict) -> int:
        b = self.block()
        r = b.resident
        wait = r.gap - (time.time() - self.last_end)
        if wait > 0 and self.last_end:
            self.live("ready", waiting=round(wait, 1))
            if self.cancel.wait(wait):
                return 1
        if r.many:                                       # a resident of many sessions: a round (rounds.py)
            return self.round(run, ctx, env)
        now = time.time()
        while self.recent and self.recent[0] < now - 3600:
            self.recent.popleft()
        if len(self.recent) >= r.turns_an_hour:
            say(decision=f"no turn: {len(self.recent)} turns in the last hour (turns-an-hour: {r.turns_an_hour})",
                why="its breaker: what waits is given to its next turn", run=run)
            return 0
        before = self._before()
        batch = bt.compose(self.p, b, ctx, before)
        if not (batch.news or (batch.why in HEARTBEATS and batch.items)):
            say(decision=f"no turn: nothing new since turn {batch.turn - 1}",
                why=f"woken by {batch.why or 'its schedule'}; nothing it has not been given", run=run)
            return 0
        try:                                             # the run's reserve: this turn's share of it (the backstop)
            got = self.reserve(env, run, 0.0)
        except Exception as e:
            say(decision=f"no turn: {e}", why="the run's reserve (the backstop, T1)", run=run)
            return 0
        entry, cap = (got[0] if got else None), self.cap_of(b, None, got)
        cfg = self.sandbox(env)
        text = self.stop_note + bt.text(batch, self.name)
        self.stop_note = ""
        for attempt in (0, 1):
            if self.claude is None or not self.claude.alive():
                self.start(b, cfg, run, resume=attempt == 0 and bool(self._before().get("session_id")))
            self.add(TURN, {**batch.summary(), "run": run, "chars": len(text), "session": self.kept.item},
                     causedby=run)
            self.live("busy", run=run, since=time.time(), batch=batch.summary(), turn=batch.turn)
            res = self.claude.turn(text, self.cancel, b.timeout or 3600.0, cap=cap)
            if res is not None or self.cancel.is_set() or self.turns_here or attempt or self.claude.stopped:
                break
            why = " | ".join(list(self.claude.err)[-3:]) or "it ended before its first answer"
            log(f"session {self.sid and self.sid[:8]} could not be taken up ({why}): a fresh one from its last state")
            self.drop()
            self.add(TURNED, {"run": run, "turn": batch.turn, "error": f"its session ended: {why}"[:500],
                              "session_id": "", "session": ""}, causedby=run)
        if res is None:
            c = self.claude
            stopped = c.stopped if c is not None else None
            metered = c.meter.usd() if c is not None else None
            why = (f"stopped at its cost cap, {stopped['cap']:.2f} USD (killed: no result {INTERRUPT_GRACE:g} s after "
                   "its interrupt)" if stopped else "cancelled" if self.cancel.is_set() else
                   ("its session ended: " + " | ".join(list(c.err)[-3:]) if c else "its session ended"))
            session = self.kept.item if self.kept else None
            self.forward_dead(run, self.sid, metered, self.session_usage, bool(stopped))
            self.drop()
            self.add(TURNED, {"run": run, "turn": batch.turn, "turns": 1, "cost_usd": round(metered or 0.0, 6),
                              **({"estimated": True} if metered is not None else {"cost_unknown": True}),
                              **({"stopped": "cap", "cap": stopped["cap"], "said": why} if stopped
                                 else {"error": why[:500]}), "line": "", "session": session}, causedby=run)
            self.settle(env, run, entry, metered)
            self.measure(b, "", session, c, metered, len(batch.items), "cap" if stopped else None, time.time())
            self.live("ready", why_not=why[:300])
            self.last_end = time.time()
            if stopped:
                from .rounds import stop_note
                self.stop_note = stop_note(stopped)
                self.recent.append(self.last_end)
                return 0
            return 1
        self.turns_here += 1
        code, cost = self.ended(run, b, batch, res)
        self.settle(env, run, entry, cost)
        return code

    def spent(self, res: dict) -> float | None:
        total = res.get("total_cost_usd")
        if not isinstance(total, (int, float)):
            return None
        delta = max(0.0, float(total) - self.base)
        self.base = float(total)
        return delta

    def forward(self, run: str, res: dict, result: str) -> float | None:
        """The turn's result as the run's line: its cost this turn's alone, its text the lines the run gives."""
        delta = self.spent(res)
        line = {k: v for k, v in res.items() if not k.startswith("_")}
        line.update({"result": result, "total_cost_usd": delta, "num_turns": res.get("num_turns") or 1,
                     **({"stopped": "cap"} if res.get("_stopped") else {})})
        if self.session_usage is not None:
            self.session_usage.add_result(line)
        say(**line, run=run)
        return delta

    def ended(self, run: str, b, batch, res: dict) -> int:
        from ..spec import items as its
        model = self.model_of(b)
        ids = {i["id"] for i in batch.items}
        lines, statuses, asks = translate(str(res.get("result") or ""), ids, self.kept.item if self.kept else None,
                                          model)
        cost = self.forward(run, res, "\n".join(lines))
        from .rounds import metered_note, stop_note
        c = self.claude
        stopped = c.stopped if res.get("_stopped") and c is not None else None
        metered = c.meter.usd() if c is not None else None
        if cost is None:
            cost = metered
        if stopped:
            self.stop_note = stop_note(stopped)
        again = []
        for a, was in ask_inbox.sort(self.p, self.spec, b, asks):
            if was:                                  # (the same question waits already: linked to it, never again)
                again.append(was)
                continue
            aid = f"q-{uuid.uuid4().hex[:8]}"
            self.add(ASKED, {"ask": aid, "item": a.get("item"), "question": a["question"], "run": run,
                             "turn": batch.turn}, causedby=run)
        r = b.resident
        before = self._before()
        unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
        still, waiting = {}, {}
        for i in batch.items:
            it = its.one(self.p.events, self.spec, i["id"])
            if it is not None and (not r.states or it.state in r.states):
                still[i["id"]] = int(unhandled.get(i["id"]) or 0) + 1
                if i["id"] in statuses:
                    waiting[i["id"]] = statuses[i["id"]]
        missing = sorted(ids - set(statuses))
        context = int(res.get("_context") or 0)
        self.add(TURNED, {"run": run, "turn": batch.turn, "turns": 1, "cost_usd": round(cost or 0.0, 6),
                          "tokens": res.get("usage"), "context": context, "statuses": statuses,
                          "unhandled": still, "waiting": waiting, "seconds": round((res.get("duration_ms") or 0) / 1000, 1),
                          **({"unsaid": missing} if missing else {}), **({"asked_again": again} if again else {}),
                          "error": bool(res.get("is_error")) and not stopped, "line": "", **metered_note(cost, metered),
                          **({"stopped": "cap", "cap": stopped["cap"]} if stopped else {}),
                          "session": self.kept.item if self.kept else None, "session_id": self.sid}, causedby=run)
        self.measure(b, "", self.kept.item if self.kept else None, c, cost, len(batch.items),
                     "cap" if stopped else None, time.time())
        self.last_end = time.time()
        self.recent.append(self.last_end)
        if context >= r.handoff and not res.get("is_error"):
            self.handoff(run, b, context)
        self.live("ready", turn=batch.turn, context=context, last={"run": run, "turn": batch.turn, "cost_usd": cost,
                                                                    "statuses": len(statuses), "at": self.last_end})
        return (1 if res.get("is_error") and not stopped else 0), cost

    def handoff(self, run: str, b, context: int) -> None:
        """The session writes its state; a fresh one takes over from it at the next turn."""
        self.live("busy", run=run, since=time.time(), handing_off=True)
        res = self.claude.turn(HANDOFF_PROMPT.format(tokens=context), self.cancel, b.timeout or 3600.0) \
            if self.claude else None
        if res is None:
            log("its handoff got no answer: the session goes on")
            self.drop()
            return
        note = "\n".join(x for x in str(res.get("result") or "").splitlines()
                         if not x.strip().startswith("{")).strip()[:MOST_NOTE]
        cost = self.forward(run, res, "")
        old = self.kept.item if self.kept else None
        self.add(HANDOFF, {"note": note, "context": context, "from_session": old, "session": "", "session_id": "",
                           "handoffs": 1, "cost_usd": round(cost or 0.0, 6), "run": run}, causedby=run)
        self.end_session("handed off", {**res, "result": note})
        self.sid = None
        self.live_now.pop("session", None)
        self.live_now.pop("session_id", None)

    # ---- the daemon's lines

    def serve(self, inp=None) -> int:
        inp = inp or sys.stdin
        worker: threading.Thread | None = None
        ticking = threading.Event()

        def ticks():
            while not ticking.wait(TICK):
                try:
                    self.tick()
                except Exception as e:
                    log(f"its timer: {type(e).__name__}: {e}")
        threading.Thread(target=ticks, daemon=True, name="resident-tick").start()
        try:
            self.serve_lines(inp, worker)
        except KeyboardInterrupt:                       # (Ctrl-C reaches it with ergostat: it closes as on stop)
            pass
        ticking.set()
        self.close("its wrapper stopped (ergostat stopping, or its block changed)")
        return 0

    def serve_lines(self, inp, worker) -> None:
        for line in inp:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            op = m.get("op") if isinstance(m, dict) else None
            if op == "item":
                if worker is not None and worker.is_alive():      # (the engine gives one at a time: never two)
                    say(decision="no turn: a turn is under way", why="one at a time", run=m.get("run"))
                    say(done=1, run=m.get("run"))
                    continue
                worker = threading.Thread(target=self.handle, args=(m,), daemon=True)
                worker.start()
            elif op == "cancel" and m.get("run") == self.run:
                self.cancel.set()
                if self.claude is not None:
                    self.claude.kill()
                for lane in list(self.lanes.values()):
                    if lane.busy and lane.claude is not None:
                        lane.claude.kill()
            elif op == "stop":
                break
        if worker is not None:
            worker.join(30)

    def close(self, why: str) -> None:
        if self.claude is not None:                     # its session stays: resumed when it starts again
            self.claude.close()
        if self.kept is not None and self.kept._stop is not None:
            self.kept._stop()
        for lane in list(self.lanes.values()):          # its sessions stay: resumed when it starts again
            if lane.claude is not None:
                lane.claude.close()
            if lane.kept is not None and lane.kept._stop is not None:
                lane.kept._stop()
        try:                                            # a resident of many: its live sessions ended while it is
            self.stop_sessions(why)                     # stopped (never "running" with nothing to run them), each
        except Exception as e:                          # taken up again, with what it holds, when it starts
            log(f"its sessions' end could not be recorded: {type(e).__name__}: {e}")
        self.live("stopped", why=why)
        try:
            self.add(STOPPED, {"why": why})
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ergostat.resident.wrapper")
    ap.add_argument("name")
    ap.add_argument("--version", default="")
    a = ap.parse_args(argv)
    return Wrapper(a.name).serve()


if __name__ == "__main__":
    sys.exit(main())
